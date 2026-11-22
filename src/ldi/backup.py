"""Portable LDI snapshot. Full Paperless backup remains an explicit Compose operation."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from sqlalchemy import func, insert, select, text

from ldi.db import Base, Job
from ldi.intake import atomic_write, digest


def snapshot(engine, data_root: Path, destination: Path):
    if destination.exists() or destination.resolve().is_relative_to(data_root.resolve()):
        raise ValueError("Backupziel muss neu und außerhalb der Datenwurzel sein")
    destination.mkdir(parents=True, mode=0o700)
    # Operator must stop API, intake, worker first; do not pretend this pauses other processes.
    with engine.connect() as c:
        if c.scalar(select(func.count()).select_from(Job).where(Job.state == "running")):
            raise ValueError("Aktive Jobs; Dienste zuerst sauber stoppen")
        tables = {
            t.name: [dict(row) for row in c.execute(select(t)).mappings()]
            for t in Base.metadata.sorted_tables
        }
        for folder in ("originals", "artifacts", "quarantine", "spool"):
            source = data_root / folder
            if source.exists():
                if source.is_symlink() or any(p.is_symlink() for p in source.rglob("*")):
                    raise ValueError("Verknüpfung in Backupquelle")
                shutil.copytree(source, destination / folder)
        manifest = {
            str(p.relative_to(destination)): digest(p)
            for p in destination.rglob("*")
            if p.is_file()
        }
        atomic_write(destination / "database.json", json.dumps(tables).encode())
        manifest["database.json"] = digest(destination / "database.json")
        atomic_write(
            destination / "manifest.json",
            json.dumps(
                {
                    "schema": c.execute(
                        text("select version_num from alembic_version")
                    ).scalar_one(),
                    "files": manifest,
                }
            ).encode(),
        )
    return {"files": len(manifest), "tables": len(tables)}


def verify_manifest(root: Path, filename="manifest.json"):
    root = root.resolve()
    manifest_path = root / filename
    if manifest_path.is_symlink():
        raise ValueError("Manifest darf keine Verknüpfung sein")
    manifest = json.loads(manifest_path.read_text())
    files = manifest.get("files")
    if not isinstance(files, dict) or not files:
        raise ValueError("Leeres oder ungültiges Backupmanifest")
    actual = set()
    for path in root.rglob("*"):
        if path.is_symlink():
            raise ValueError("Verknüpfung im Backup")
        if path.is_file() and path != manifest_path:
            actual.add(str(path.relative_to(root)))
    if actual != set(files):
        raise ValueError("Dateiumfang stimmt nicht mit dem Manifest überein")
    for name, expected in files.items():
        path = root / name
        if (
            Path(name).is_absolute()
            or ".." in Path(name).parts
            or not path.resolve().is_relative_to(root)
            or digest(path) != expected
        ):
            raise ValueError("Backupintegrität verletzt")
    return manifest


def restore(engine, destination: Path, snapshot_path: Path):
    manifest = verify_manifest(snapshot_path)
    if destination.exists() and any(p.name != "runtime.lock" for p in destination.iterdir()):
        raise ValueError("Restore nur in leere Datenwurzel")
    for name, expected in manifest["files"].items():
        source = snapshot_path / name
        if (
            source.is_symlink()
            or not source.resolve().is_relative_to(snapshot_path.resolve())
            or digest(source) != expected
        ):
            raise ValueError("Backupintegrität verletzt")
    tables = json.loads((snapshot_path / "database.json").read_text())
    if set(tables) != {t.name for t in Base.metadata.sorted_tables}:
        raise ValueError("Tabellenumfang passt nicht zur installierten Version")
    with engine.begin() as c:
        if (
            c.execute(text("select version_num from alembic_version")).scalar_one()
            != manifest["schema"]
        ):
            raise ValueError("Backup und Ziel benötigen dieselbe Datenbankschema-Version")
        for table in Base.metadata.sorted_tables:
            if c.scalar(select(func.count()).select_from(table)):
                raise ValueError("Restore nur in leere migrierte Datenbank")
        destination.mkdir(parents=True, exist_ok=True, mode=0o700)
        for folder in ("originals", "artifacts", "quarantine", "spool"):
            if (snapshot_path / folder).exists():
                shutil.copytree(snapshot_path / folder, destination / folder)
        for table in Base.metadata.sorted_tables:
            if tables[table.name]:
                c.execute(insert(table), tables[table.name])
    return {"restored": True, "files": len(manifest["files"])}


def probe_restore(snapshot_path: Path):
    """LDI in einer temporären SQLite-Datenbank wiederherstellen, niemals produktiv."""
    import tempfile

    from alembic import command
    from alembic.config import Config

    from ldi.db import database

    with tempfile.TemporaryDirectory(prefix="ldi-restore-probe-") as temporary:
        root = Path(temporary)
        engine, _ = database("sqlite:///" + str(root / "restore.db"))
        try:
            config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
            config.set_main_option(
                "script_location", str(Path(__file__).resolve().parents[2] / "migrations")
            )
            with engine.begin() as connection:
                config.attributes["connection"] = connection
                command.upgrade(config, "head")
            result = restore(engine, root / "data", snapshot_path)
            with engine.connect() as connection:
                result["rows"] = {
                    table.name: connection.scalar(select(func.count()).select_from(table))
                    for table in Base.metadata.sorted_tables
                }
            return result
        finally:
            engine.dispose()
