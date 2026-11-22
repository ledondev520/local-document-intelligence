"""Lokale vollständige Sicherung des bestehenden Compose-Stacks, ohne Downloads."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import text

from ldi.backup import snapshot, verify_manifest
from ldi.db import database
from ldi.intake import atomic_write, digest


def checked(args, **kwargs):
    # Fehlermeldungen können Konfigurationsdetails enthalten: nicht in die GUI geben.
    return subprocess.run(args, check=True, stderr=subprocess.PIPE, timeout=3600, **kwargs)


def resolve_secrets_directory(explicit=None):
    """Bestehende Konfiguration finden, ohne Secrets neu anzulegen."""
    selected = explicit or os.environ.get("LDI_SECRETS_DIR")
    if selected:
        candidate = Path(selected).expanduser()
    else:
        config = Path(
            os.environ.get("LDI_CONFIG", str(Path.home() / ".config/ldi/server.yaml"))
        ).expanduser()
        candidate = config.parent / "secrets"
    required = ("postgres_password", "ldi_password", "paperless_password", "paperless_secret_key")
    if not candidate.is_absolute() or not all((candidate / name).is_file() for name in required):
        raise ValueError("Bestehenden Compose-Secrets-Ordner unter ›Compose-Zugangsdaten‹ angeben")
    return str(candidate.resolve())


def preflight(cfg, secrets_directory=None):
    if not shutil.which("docker"):
        raise ValueError("Docker ist nicht verfügbar")
    if urlsplit(cfg.paperless_base).hostname not in {"localhost", "127.0.0.1"}:
        raise ValueError("Diese Sicherung unterstützt nur den lokalen Compose-Stack")
    if urlsplit(cfg.database_url.get_secret_value()).hostname not in {"localhost", "127.0.0.1"}:
        raise ValueError("LDI-Datenbank muss zum lokalen Stack gehören")
    secrets = resolve_secrets_directory(secrets_directory)
    compose = [
        "docker",
        "compose",
        "-p",
        "ldi",
        "-f",
        str(Path(__file__).resolve().parents[2] / "infra/compose.yaml"),
    ]
    result = checked(
        compose + ["ps", "-a", "-q", "paperless"],
        stdout=subprocess.PIPE,
        env={**os.environ, "LDI_SECRETS_DIR": str(secrets)},
    )
    identity = result.stdout.decode().strip()
    if not identity or "\n" in identity:
        raise ValueError("Genau ein bestehender Paperless-Container wird benötigt")
    info = json.loads(checked(["docker", "inspect", identity], stdout=subprocess.PIPE).stdout)[0]
    return compose, info


def copy_private(source, target):
    """Keine Symlinks aus Konfigurationsbäumen unbemerkt verfolgen."""
    if source.is_symlink() or (source.is_dir() and any(p.is_symlink() for p in source.rglob("*"))):
        raise ValueError("Symbolische Verknüpfung im Sicherungsumfang; zuerst prüfen")
    if source.is_dir():
        shutil.copytree(source, target)
    else:
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        shutil.copyfile(source, target)
    for p in [target, *target.rglob("*")] if target.is_dir() else [target]:
        p.chmod(0o700 if p.is_dir() else 0o600)


def run(cfg, destination, secrets_directory=None):
    secrets_directory = resolve_secrets_directory(secrets_directory)
    compose, info = preflight(cfg, secrets_directory)

    def execute(args, **kwargs):
        return checked(
            args, env={**os.environ, "LDI_SECRETS_DIR": str(secrets_directory)}, **kwargs
        )

    if destination.exists():
        raise ValueError("Backupziel existiert bereits")
    destination.mkdir(mode=0o700)
    engine, _ = database(cfg.database_url.get_secret_value())
    was_running = info["State"]["Running"]
    try:
        if was_running:
            execute(compose + ["stop", "-t", "120", "paperless"], stdout=subprocess.PIPE)
        stopped_info = json.loads(
            execute(["docker", "inspect", info["Id"]], stdout=subprocess.PIPE).stdout
        )[0]
        if stopped_info["State"]["Running"] or (
            was_running and stopped_info["State"]["ExitCode"] == 137
        ):
            raise ValueError(
                "Paperless wurde nicht geordnet beendet; keine vollständige Sicherung erstellt"
            )
        # pg_dump allein bildet keine übergreifende Dateisystemsicherung ab.
        # Der Starter hält sämtliche eigenen Schreiber und eine exklusive Laufzeitsperre.
        snapshot(engine, cfg.data_root, destination / "ldi")
        private = destination / "private"
        private.mkdir(mode=0o700)
        # Aktive Einstellungen einschließlich Secrets: nur im privaten lokalen Backup.
        from pydantic import SecretStr

        def reveal(value):
            if isinstance(value, SecretStr):
                return value.get_secret_value()
            if isinstance(value, dict):
                return {k: reveal(v) for k, v in value.items()}
            if isinstance(value, (list, set, tuple)):
                return [reveal(v) for v in value]
            if isinstance(value, Path):
                return str(value)
            return value

        atomic_write(private / "settings.json", json.dumps(reveal(cfg.model_dump())).encode())
        copy_private(cfg.taxonomy, private / "taxonomy")
        copy_private(Path(str(secrets_directory)), private / "compose-secrets")
        for name in ("model-default.json",):
            source = cfg.data_root / name
            if source.exists():
                copy_private(source, private / name)
        with (destination / "paperless.dump").open("xb") as output:
            execute(
                compose
                + ["exec", "-T", "db", "pg_dump", "-U", "postgres", "-d", "paperless", "-Fc"],
                stdout=output,
            )
        with (destination / "paperless-volumes.tar").open("xb") as output:
            execute(
                compose
                + [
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
                ],
                stdout=output,
            )
        # Einschließlich unverarbeiteter Eingänge; Original-Inbox bleibt unverändert.
        if cfg.inbox.exists():
            copy_private(cfg.inbox, destination / "inbox")
        with engine.connect() as connection:
            revision = connection.execute(
                text("select version_num from alembic_version")
            ).scalar_one()
        files = {
            str(p.relative_to(destination)): digest(p)
            for p in destination.rglob("*")
            if p.is_file()
        }
        atomic_write(
            destination / "complete.json",
            json.dumps(
                dict(
                    format=1,
                    files=files,
                    ldi_schema=revision,
                    paperless_image=info["Config"]["Image"],
                )
            ).encode(),
        )
        verify_manifest(destination, "complete.json")
    finally:
        engine.dispose()
        # Nur den vorher laufenden eigenen Paperless-Container wieder starten.
        if was_running:
            execute(compose + ["start", "paperless"], stdout=subprocess.PIPE)
    return {"files": len(files), "verified": True}
