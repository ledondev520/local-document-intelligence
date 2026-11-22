"""Doppelklick-Betrieb ohne Codex; verwaltet nur eigene Kindprozesse."""

from __future__ import annotations

import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

import httpx
from filelock import FileLock, Timeout
from sqlalchemy import text

from ldi.config import load_settings
from ldi.db import database
from ldi.intake import atomic_write

PORTS = {"admin": 8093, "review": 8092, "ocr": 8091}


def port_busy(port):
    with socket.socket() as sock:
        return sock.connect_ex(("127.0.0.1", port)) == 0


def open_pages(state, open_browser=True):
    with httpx.Client(timeout=5, trust_env=False) as client:
        for name in ["admin", "review"]:
            response = client.get(f"http://127.0.0.1:{PORTS[name]}/login")
            response.raise_for_status()
    for name in ["review", "admin"] if open_browser else []:
        webbrowser.open(f"http://127.0.0.1:{PORTS[name]}/")


def serve(name, state_path, host="127.0.0.1"):
    import uvicorn

    from ldi.admin_ui import create_admin_app
    from ldi.ocr_ui import create_ocr_app
    from ldi.review_ui import create_review_app
    from ldi.worker_supervisor import WorkerSupervisor

    cfg = load_settings()
    _, sessions = database(cfg.database_url.get_secret_value())
    state = json.loads(Path(state_path).read_text())
    if name == "ocr":
        app = create_ocr_app(cfg)
    else:
        role = "operator" if name == "admin" else "review"
        principal = next(p for p in cfg.principals if p.role == role and p.actor == role)
        app = (
            create_admin_app(cfg, sessions, state[name], principal, WorkerSupervisor(cfg))
            if name == "admin"
            else create_review_app(cfg, sessions, state[name], principal)
        )
    from ldi.web_auth import install_auth

    install_auth(app, cfg, state.get(name))
    from ldi.runtime_guard import runtime_guard

    with runtime_guard(cfg.data_root):
        uvicorn.run(app, host=host, port=PORTS[name], access_log=False)


def perform_backup(cfg, control, job, children):
    from ldi.runtime_guard import runtime_guard
    from ldi.stack_backup import preflight, run

    job.update(state="running", message="Vorbereitung")
    control.save(job)
    stopping = False
    try:
        preflight(cfg, job.get("secrets_directory"))
        job["message"] = "Dienste beenden laufende Arbeit; anschließend Sicherung"
        control.save(job)
        stopping = True
        for child in children:
            if child.poll() is None:
                child.terminate()
        for child in children:
            child.wait(timeout=cfg.process_timeout + cfg.http_timeout + 60)
        with runtime_guard(cfg.data_root, exclusive=True):
            result = run(cfg, Path(job["destination"]), job.get("secrets_directory"))
        job.update(
            state="completed",
            message="Sicherung vollständig; Dateiprüfung bestanden",
            result=result,
        )
    except Exception as error:
        job.update(
            state="failed",
            message=str(error)
            if isinstance(error, ValueError)
            else "Sicherung oder Wiederanlauf fehlgeschlagen; lokale Dienste und freien Speicher prüfen. Teilziel bleibt erhalten.",
        )
    finally:
        job["finished"] = time.time()
        control.save(job)
    # Fehler vor dem Stoppen: vorhandene Prozesse weiterverwenden.
    # Teilweises Stoppen: kein zweiter Prozess und keine unbemerkte Restarbeit.
    if stopping and any(child.poll() is None for child in children):
        raise RuntimeError(
            "Backup nicht ausgeführt: Dienste noch aktiv. Kein zweiter Dienst gestartet; Protokoll und Sicherungsstatus prüfen."
        )

    return stopping


def launch(open_browser=True):
    os.umask(0o077)
    cfg = load_settings()
    folder = cfg.data_root / "launcher"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    state_path = folder / "session.json"
    lock = FileLock(str(folder / "launcher.lock"), timeout=0)
    try:
        lock.acquire()
    except Timeout:
        open_pages(json.loads(state_path.read_text()), open_browser)
        print("LDI läuft bereits. Die angemeldeten Seiten wurden erneut geöffnet.")
        return
    from ldi.backup_control import BackupControl

    backups = BackupControl(cfg)
    backups.recover()
    ready_marker = folder / "backup-ready"
    children = []
    stopped = False

    def stop(*_):
        nonlocal stopped
        stopped = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    try:
        occupied = [str(p) for p in PORTS.values() if port_busy(p)]
        if occupied:
            raise RuntimeError(
                "Schon laufende LDI-Oberflächen bitte zuerst in ihren Terminals mit Ctrl+C beenden. Belegte Ports: "
                + ", ".join(occupied)
            )
        print("Starte Docker Desktop und prüfe die bestehende Datenbank …", flush=True)
        subprocess.run(["open", "-a", "Docker"], check=True)
        engine, _ = database(cfg.database_url.get_secret_value())
        ready = False
        try:
            for _ in range(90):
                if stopped:
                    return
                try:
                    with engine.connect() as connection:
                        connection.execute(text("SELECT 1"))
                    ready = True
                    break
                except Exception:
                    time.sleep(2)
        finally:
            engine.dispose()
        if not ready:
            raise RuntimeError(
                "Datenbank nicht erreichbar. In Docker Desktop den bestehenden LDI-Stack starten; es werden keine neuen Container angelegt."
            )
        subprocess.run(
            [sys.executable, "-c", "from ldi.cli import main; main()", "db", "upgrade"], check=True
        )
        state = {name: secrets.token_urlsafe(32) for name in ["admin", "review"]}
        atomic_write(state_path, json.dumps(state).encode())
        commands = [
            (name, [sys.executable, "-m", "ldi.launcher", "--service", name, str(state_path)])
            for name in PORTS
        ]
        commands.append(
            (
                "scanner",
                [sys.executable, "-c", "from ldi.cli import main; main()", "scan", "--watch"],
            )
        )
        for name, command in commands:
            with (folder / (name + ".log")).open("ab") as log:
                children.append(
                    subprocess.Popen(command, stdout=log, stderr=log, start_new_session=True)
                )
        print(
            "Starte Administration, Worker, Dokumentprüfung, OCR-Labor und Inbox-Überwachung …",
            flush=True,
        )
        for _ in range(60):
            if stopped:
                return
            if any(p.poll() is not None for p in children):
                raise RuntimeError(
                    "Ein LDI-Dienst konnte nicht starten. Siehe Protokolle unter " + str(folder)
                )
            try:
                open_pages(state, open_browser)
                break
            except (httpx.HTTPError, OSError):
                time.sleep(1)
        else:
            raise RuntimeError("Start dauert zu lange. Siehe Protokolle unter " + str(folder))
        print(
            "LDI läuft unabhängig von Codex. Dieses Terminal geöffnet lassen.\nErneuter Doppelklick öffnet die Seiten wieder. Ctrl+C beendet LDI geordnet.\nProtokolle: "
            + str(folder),
            flush=True,
        )
        atomic_write(ready_marker, b"1")
        while not stopped:
            pending = next((j for j in backups.history() if j["state"] == "queued"), None)
            if pending and perform_backup(cfg, backups, pending, children):
                # Erst nach erfolgreichem Beenden sämtlicher eigener Prozesse neu starten.
                children.clear()
                for name, child_command in commands:
                    with (folder / (name + ".log")).open("ab") as log:
                        children.append(
                            subprocess.Popen(
                                child_command, stdout=log, stderr=log, start_new_session=True
                            )
                        )
            if any(p.poll() is not None for p in children):
                raise RuntimeError(
                    "Ein LDI-Dienst wurde beendet. Siehe Protokolle unter " + str(folder)
                )
            time.sleep(1)
    finally:
        ready_marker.unlink(missing_ok=True)
        for process in children:
            if process.poll() is None:
                process.terminate()
        for process in children:
            try:
                process.wait(timeout=cfg.process_timeout + cfg.http_timeout + 40)
            except subprocess.TimeoutExpired:
                print("Ein Dienst schließt noch Arbeit ab; kein erzwungenes Beenden.", flush=True)
        lock.release()


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--service" and sys.argv[2] in PORTS:
        serve(sys.argv[2], sys.argv[3])
    else:
        try:
            launch(open_browser="--no-browser" not in sys.argv)
        except Exception as error:
            print(
                str(error)
                if isinstance(error, RuntimeError)
                else "LDI-Start fehlgeschlagen. Konfiguration und lokale Dienste prüfen.",
                file=sys.stderr,
            )
            sys.exit(1)
