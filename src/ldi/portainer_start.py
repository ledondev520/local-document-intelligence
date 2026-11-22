"""Einmalige, atomare Ersteinrichtung im benannten Docker-Volume."""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import yaml
from filelock import FileLock

from ldi.config import Settings
from ldi.intake import atomic_write
from ldi.portable_setup import initialize


def bootstrap(root: Path, env):
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    target = root / "installation"
    config = target / "config/server.yaml"
    with FileLock(str(root / "bootstrap.lock"), timeout=30):
        if config.exists():
            if config.is_symlink() or config.stat().st_mode & 0o077:
                raise ValueError("Private Konfigurationsdatei und Dateirechte prüfen")
            cfg = Settings.model_validate(yaml.safe_load(config.read_text()))
            if env.get("LDI_PUBLIC_ORIGIN", "").rstrip("/") != cfg.public_origin:
                raise ValueError(
                    "Hostname stimmt nicht mit der gespeicherten Konfiguration überein"
                )
            return config, False
        if target.exists():
            raise ValueError(
                "Unvollständige Installation vorhanden; separat prüfen, nicht überschreiben"
            )
        required = ("LDI_PUBLIC_ORIGIN", "LDI_CHAT_BASE", "LDI_CHAT_MODEL")
        if any(not env.get(key, "").strip() for key in required):
            raise ValueError("Hostname, Modellserver und Modell-ID in den Stackvariablen setzen")
        for prefix in ("PAPERLESS", "APPLE_OCR"):
            if bool(
                env.get(f"LDI_{prefix}_BASE" if prefix == "PAPERLESS" else "LDI_APPLE_OCR_URL")
            ) != bool(env.get(f"LDI_{prefix}_TOKEN")):
                raise ValueError(
                    "Paperless bzw. Apple OCR benötigen jeweils Adresse und Token gemeinsam"
                )
        temporary = Path(tempfile.mkdtemp(prefix=".initializing-", dir=root))
        staged = temporary / "installation"
        try:
            initialize(
                staged, env["LDI_CHAT_BASE"], env["LDI_CHAT_MODEL"], env["LDI_PUBLIC_ORIGIN"]
            )
            data = yaml.safe_load((staged / "config/server.yaml").read_text())
            data.update(
                database_url="sqlite:///" + str(target / "data/ldi.db"),
                data_root=str(target / "data"),
                inbox=str(target / "inbox"),
                taxonomy=str(target / "config/taxonomy"),
                docling_artifacts=str(target / "models/docling"),
                chat_token=env.get("LDI_CHAT_TOKEN", ""),
            )
            for base_key, token_key, field in (
                ("LDI_PAPERLESS_BASE", "LDI_PAPERLESS_TOKEN", "paperless_base"),
                ("LDI_APPLE_OCR_URL", "LDI_APPLE_OCR_TOKEN", "apple_ocr_url"),
            ):
                if env.get(base_key):
                    url = env[base_key].rstrip("/")
                    if urlsplit(url).scheme != "https":
                        raise ValueError("Remote-Dienste benötigen HTTPS")
                    data[field] = url
                    data["paperless_token" if field == "paperless_base" else "apple_ocr_token"] = (
                        env[token_key]
                    )
                    data["remote_allowlist"].append(f"https://{urlsplit(url).netloc}")
            if data.get("paperless_base"):
                data["paperless_enabled"] = True
            if data.get("apple_ocr_url"):
                data.update(ocr_engine="apple", extraction_mode="apple_direct")
            Settings.model_validate(data)
            atomic_write(
                staged / "config/server.yaml", yaml.safe_dump(data, sort_keys=False).encode()
            )
            staged.rename(target)
        finally:
            shutil.rmtree(temporary)
    return config, True


def main():
    os.umask(0o077)
    try:
        path, created = bootstrap(Path("/state"), os.environ)
    except Exception:
        raise SystemExit(
            "LDI-Einrichtung fehlgeschlagen: Stackvariablen, Volume-Rechte und vorhandene Konfiguration prüfen. Es wurden keine bestehenden Daten überschrieben."
        ) from None
    os.environ["LDI_CONFIG"] = str(path)
    print(
        "LDI: Ersteinrichtung abgeschlossen."
        if created
        else "LDI: Bestehende Installation geladen.",
        flush=True,
    )
    print(
        "Passwort einmalig über den Einrichtungscode in der Portainer-Konsole setzen; keine Zugangsdaten in Logs.",
        flush=True,
    )
    from ldi.container_runtime import run

    run()


if __name__ == "__main__":
    main()
