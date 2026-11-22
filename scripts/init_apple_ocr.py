"""Privaten Apple-OCR-Dienst konfigurieren; vorhandene Modelle nutzen."""

import argparse
from pathlib import Path

import yaml


def initialize(destination, models, token_file):
    destination = destination.expanduser().resolve()
    models = models.expanduser().resolve()
    if destination.exists() or destination.is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("Neues privates Verzeichnis außerhalb des Repositories erforderlich")
    if not models.is_dir() or token_file.stat().st_mode & 0o077:
        raise ValueError("Vorhandene Modelle und Token-Datei mit Modus 600 erforderlich")
    token = token_file.read_text().strip()
    if len(token) < 32:
        raise ValueError("Token zu kurz")
    destination.mkdir(parents=True, mode=0o700)
    data = destination / "data"
    data.mkdir(mode=0o700)
    cfg = dict(
        database_url="sqlite:///" + str(data / "unused.db"),
        data_root=str(data),
        inbox=str(data / "unused-inbox"),
        docling_artifacts=str(models),
        ocr_engine="apple",
        full_page_ocr=True,
        apple_ocr_token=token,
        process_timeout=600,
    )
    path = destination / "server.yaml"
    path.write_text(yaml.safe_dump(cfg, sort_keys=False))
    path.chmod(0o600)
    print("Apple-OCR-Konfiguration erstellt. Kein Dienst gestartet, keine Modelle geladen.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--token-file", type=Path, required=True)
    args = parser.parse_args()
    initialize(args.destination, args.models, args.token_file)
