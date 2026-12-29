"""Host-Sicherungsdienst für einen fest konfigurierten Docker-Desktop-Stack."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import yaml
from filelock import FileLock

from ldi.backup import probe_restore, snapshot, verify_manifest
from ldi.backup_control import BackupControl
from ldi.db import database
from ldi.intake import atomic_write, digest
from ldi.stack_backup import copy_private


def execute(args, **kwargs):
    return subprocess.run(args, check=True, capture_output=True, timeout=1800, **kwargs)


def destination(root, job):
    identity = str(UUID(job["id"]))
    path = Path(job["destination"])
    if (
        path.name != "ldi-" + identity
        or path.parent.resolve() != root.resolve()
        or path.is_symlink()
    ):
        raise ValueError("Sicherungsziel außerhalb des freigegebenen Ordners")
    return path


def running(name):
    return json.loads(execute(["docker", "inspect", name]).stdout)[0]["State"]["Running"]


def save_backup(cfg, target):
    desktop = Path(cfg["desktop"])
    repo = Path(cfg["repo"])
    root = Path(cfg["backup_root"])
    if not root.is_dir() or target.exists():
        raise ValueError("Neues Ziel auf vorhandenem Sicherungsdatenträger erforderlich")
    container = "ldi-desktop-ldi-1"
    paperless = "ldi-paperless-1"
    uid = os.getuid()
    label = "de.ldi.desktop.ocr"
    agent = Path.home() / "Library/LaunchAgents" / f"{label}.plist"
    ocr_running = (
        subprocess.run(["launchctl", "print", f"gui/{uid}/{label}"], capture_output=True).returncode
        == 0
    )
    native = Path(cfg["native_data"])
    # Do not interrupt a remote job, including one whose caller has timed out.
    for p in (native / "apple-ocr-jobs").glob("*/status.json"):
        if json.loads(p.read_text()).get("state") in {"queued", "running"}:
            raise ValueError("Mac-OCR noch aktiv; nach Abschluss erneut sichern")
    ldi_running, paperless_running = running(container), running(paperless)
    ocr_stopped = False
    try:
        if ldi_running:
            execute(["docker", "stop", "-t", "1200", container])
            state = json.loads(execute(["docker", "inspect", container]).stdout)[0]["State"]
            if state["Running"] or state["ExitCode"] == 137:
                raise ValueError("LDI nicht geordnet beendet")
        # A final job could have begun before the container stopped.
        for p in (native / "apple-ocr-jobs").glob("*/status.json"):
            if json.loads(p.read_text()).get("state") in {"queued", "running"}:
                raise ValueError("Mac-Auftrag noch nicht abgeschlossen")
        if ocr_running:
            execute(["launchctl", "bootout", f"gui/{uid}/{label}"])
            ocr_stopped = True
        if paperless_running:
            execute(["docker", "stop", "-t", "120", paperless])
            state = json.loads(execute(["docker", "inspect", paperless]).stdout)[0]["State"]
            if state["Running"] or state["ExitCode"] == 137:
                raise ValueError("Paperless nicht geordnet beendet")
        target.mkdir(mode=0o700)
        engine, _ = database("sqlite:///" + str(desktop / "data/ldi.db"))
        try:
            snapshot(engine, desktop / "data", target / "ldi")
        finally:
            engine.dispose()
        copy_private(desktop, target / "desktop")
        copy_private(Path(cfg["mac_services"]), target / "mac-services")
        copy_private(Path(cfg["secrets"]), target / "compose-secrets")
        if (native / "apple-ocr-jobs").exists():
            copy_private(native / "apple-ocr-jobs", target / "mac-ocr-jobs")
        for filename in ("paperless.dump", "paperless-volumes.tar"):
            args = (
                [
                    "docker",
                    "exec",
                    "ldi-db-1",
                    "pg_dump",
                    "-U",
                    "postgres",
                    "-d",
                    "paperless",
                    "-Fc",
                ]
                if filename.endswith(".dump")
                else [
                    "docker",
                    "compose",
                    "-p",
                    "ldi",
                    "-f",
                    str(repo / "infra/compose.yaml"),
                    "run",
                    "--rm",
                    "--no-deps",
                    "--pull",
                    "never",
                    "-T",
                    "--entrypoint",
                    "tar",
                    "paperless",
                    "-C",
                    "/usr/src/paperless",
                    "-cf",
                    "-",
                    "data",
                    "media",
                    "consume",
                    "export",
                ]
            )
            with (target / filename).open("xb") as output:
                subprocess.run(
                    args,
                    check=True,
                    stdout=output,
                    stderr=subprocess.PIPE,
                    timeout=1800,
                    env={**os.environ, "LDI_SECRETS_DIR": cfg["secrets"]},
                )
        images = {
            name: json.loads(execute(["docker", "inspect", name]).stdout)[0]["Image"]
            for name in (container, paperless)
        }
        atomic_write(target / "images.json", json.dumps(images).encode())
        files = {str(p.relative_to(target)): digest(p) for p in target.rglob("*") if p.is_file()}
        atomic_write(target / "complete.json", json.dumps({"format": 2, "files": files}).encode())
        verify_manifest(target, "complete.json")
        probe = probe_restore(target / "ldi")
        return {"verified": True, "files": len(files), "restore_probe": probe}
    finally:
        # Only services that were running before this operation are restarted.
        if paperless_running:
            execute(["docker", "start", paperless])
        if ocr_stopped:
            execute(["launchctl", "bootstrap", f"gui/{uid}", str(agent)])
        if ldi_running:
            execute(["docker", "start", container])


def serve(cfg):
    os.umask(0o077)
    desktop = Path(cfg["desktop"])
    root = Path(cfg["backup_root"])
    if not root.is_absolute() or not root.is_dir():
        raise ValueError("Privater Sicherungsordner fehlt")
    for excluded in (
        desktop,
        Path(cfg["repo"]),
        Path(cfg["mac_services"]),
        Path(cfg["native_data"]),
        Path(cfg["secrets"]),
    ):
        if root.resolve().is_relative_to(excluded.resolve()):
            raise ValueError("Sicherungsziel liegt im Quellbestand")
    control = BackupControl(SimpleNamespace(data_root=desktop / "data"))
    host = control.root / "host"
    host.mkdir(exist_ok=True)
    commands = host / "commands"
    commands.mkdir(exist_ok=True)
    with FileLock(str(host / "worker.lock"), timeout=0):
        control.recover()
        while True:
            atomic_write(
                host / "status.json",
                json.dumps({"time": time.time(), "directory": str(root)}).encode(),
            )
            for job in control.history():
                if job.get("backend") != "host" or job["state"] != "queued":
                    continue
                job.update(state="running", message="Host-Sicherung wird vorbereitet")
                control.save(job)
                try:
                    result = save_backup(cfg, destination(root, job))
                    job.update(
                        state="completed",
                        message="Docker-Sicherung vollständig; Dateien und LDI-Restore geprüft",
                        result=result,
                        restore_probe={
                            "ok": True,
                            "time": time.time(),
                            "result": result["restore_probe"],
                        },
                    )
                except Exception:
                    job.update(
                        state="failed",
                        message="Host-Sicherung fehlgeschlagen; Dienste und Ziel prüfen. Kein automatischer Neuversuch.",
                    )
                control.save(job)
            for command in commands.glob("*.json"):
                request = json.loads(command.read_text())
                job = next((j for j in control.history() if j["id"] == request["id"]), None)
                field = "restore_probe" if request["operation"] == "probe" else "verification"
                try:
                    if not job or job["state"] != "completed":
                        raise ValueError("Unvollständig")
                    target = destination(root, job)
                    verify_manifest(target, "complete.json")
                    result = probe_restore(target / "ldi") if field == "restore_probe" else {}
                    job[field] = {"ok": True, "time": time.time(), "result": result}
                except Exception:
                    if job:
                        job[field] = {"ok": False, "time": time.time()}
                if job:
                    control.save(job)
                command.unlink()
            time.sleep(2)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, required=True)
    a = p.parse_args()
    if a.config.stat().st_mode & 0o077:
        raise SystemExit("Private Konfiguration erforderlich")
    serve(yaml.safe_load(a.config.read_text()))


if __name__ == "__main__":
    main()
