"""Persistente lokale Backup-Aufträge. Ausführung nur durch den Starter."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from uuid import uuid4

from filelock import FileLock, Timeout

from ldi.intake import atomic_write


class BackupControl:
    def __init__(self, cfg):
        self.cfg = cfg
        self.root = cfg.data_root / "backups"
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)

    def save(self, job):
        atomic_write(self.root / (job["id"] + ".json"), json.dumps(job).encode())

    def history(self):
        return sorted(
            (json.loads(p.read_text()) for p in self.root.glob("*.json")),
            key=lambda j: j["created"],
            reverse=True,
        )

    def host_status(self):
        if os.environ.get("LDI_BACKUP_HOST") != "1":
            return None
        try:
            status = json.loads((self.root / "host/status.json").read_text())
            if time.time() - status["time"] < 20:
                return status
        except (OSError, ValueError, KeyError):
            pass
        return None

    def host_command(self, identity, operation):
        if not self.managed():
            raise ValueError("Host-Sicherungsdienst nicht erreichbar")
        job = next((j for j in self.history() if j["id"] == identity), None)
        if not job or job["state"] != "completed":
            raise ValueError("Vollständige Sicherung auswählen")
        command = self.root / "host/commands" / (identity + ".json")
        with FileLock(str(self.root / "host/commands.lock")):
            if command.exists():
                raise ValueError("Prüfung bereits angefordert")
            atomic_write(command, json.dumps({"id": identity, "operation": operation}).encode())
        return {**job, "check_pending": True}

    def managed(self):
        if os.environ.get("LDI_BACKUP_HOST") == "1":
            return self.host_status() is not None

        marker = self.cfg.data_root / "launcher" / "backup-ready"
        if not marker.exists():
            return False
        try:
            with FileLock(str(marker.parent / "launcher.lock"), timeout=0):
                return False
        except Timeout:
            return True

    def request(self, directory, secrets_directory=None):
        with FileLock(str(self.root / "requests.lock"), timeout=0):
            if not self.managed():
                raise ValueError(
                    "Bitte LDI zuerst mit dem aktualisierten Doppelklick-Starter starten"
                )
            if any(j["state"] in {"queued", "running"} for j in self.history()):
                raise ValueError("Eine Sicherung ist bereits angefordert oder läuft")
            if os.environ.get("LDI_BACKUP_HOST") == "1":
                status = self.host_status()
                if not status or directory.strip() != status["directory"]:
                    raise ValueError("Nur den am Host eingerichteten Sicherungsordner verwenden")
                identity = str(uuid4())
                job = dict(
                    id=identity,
                    created=time.time(),
                    state="queued",
                    backend="host",
                    destination=str(Path(status["directory"]) / ("ldi-" + identity)),
                )
                self.save(job)
                return job
            parent = Path(directory).expanduser()
            if not parent.is_absolute() or not parent.is_dir():
                raise ValueError(
                    "Vorhandenen absoluten Zielordner auswählen; externes Laufwerk zuerst einbinden"
                )
            parent = parent.resolve()
            repo = Path(__file__).resolve().parents[2]
            excluded_paths = [repo, self.cfg.data_root, self.cfg.inbox, self.cfg.taxonomy]
            if os.environ.get("LDI_SECRETS_DIR"):
                excluded_paths.append(Path(os.environ["LDI_SECRETS_DIR"]))
            for excluded in excluded_paths:
                if parent.is_relative_to(excluded.resolve()):
                    raise ValueError(
                        "Backupziel muss außerhalb von Projekt, Daten, Inbox und Taxonomie liegen"
                    )
            from ldi.stack_backup import resolve_secrets_directory

            secrets_directory = resolve_secrets_directory(secrets_directory)
            if secrets_directory:
                secret_path = Path(secrets_directory).expanduser()
                if not secret_path.is_absolute() or not secret_path.is_dir():
                    raise ValueError("Vorhandenen absoluten Compose-Secrets-Ordner angeben")
                if parent.is_relative_to(secret_path.resolve()):
                    raise ValueError("Backupziel darf nicht im Secrets-Ordner liegen")
                secrets_directory = str(secret_path.resolve())
            identity = str(uuid4())
            job = dict(
                id=identity,
                created=time.time(),
                secrets_directory=secrets_directory,
                state="queued",
                destination=str(
                    parent / ("ldi-" + time.strftime("%Y%m%d-%H%M%S") + "-" + identity[:8])
                ),
            )
            self.save(job)
            return job

    def recover(self):
        # Kein automatischer zweiter Versuch nach einem abgebrochenen Starter.
        for job in self.history():
            if job["state"] in {"queued", "running"}:
                job.update(
                    state="interrupted",
                    message="Starter unterbrochen; vorhandenes Ziel prüfen. Kein automatischer Neuversuch.",
                )
                self.save(job)

    def verify(self, identity):
        if os.environ.get("LDI_BACKUP_HOST") == "1":
            return self.host_command(identity, "verify")
        from ldi.backup import verify_manifest

        job = next((j for j in self.history() if j["id"] == identity), None)
        if not job or job["state"] != "completed":
            raise ValueError("Vollständige Sicherung auswählen")
        with FileLock(str(self.root / "verify.lock"), timeout=0):
            try:
                manifest = verify_manifest(Path(job["destination"]), "complete.json")
            except Exception:
                job["verification"] = {"ok": False, "time": time.time()}
                self.save(job)
                raise ValueError(
                    "Dateiprüfung fehlgeschlagen; Ziel erreichbar und unverändert?"
                ) from None
            job["verification"] = {"ok": True, "time": time.time(), "files": len(manifest["files"])}
            self.save(job)
        return job

    def probe(self, identity):
        if os.environ.get("LDI_BACKUP_HOST") == "1":
            return self.host_command(identity, "probe")
        from ldi.backup import probe_restore

        job = self.verify(identity)
        with FileLock(str(self.root / "probe.lock"), timeout=0):
            try:
                result = probe_restore(Path(job["destination"]) / "ldi")
            except Exception:
                job["restore_probe"] = {"ok": False, "time": time.time()}
                self.save(job)
                raise ValueError("Isolierter LDI-Wiederherstellungstest fehlgeschlagen") from None
            job["restore_probe"] = {"ok": True, "time": time.time(), "result": result}
            self.save(job)
        return job
