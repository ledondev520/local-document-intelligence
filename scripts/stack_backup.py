"""Explizite lokale Sicherung; keine fremden Prozesse oder Modellserver verändern."""

import argparse
from pathlib import Path

from ldi.config import load_settings
from ldi.runtime_guard import runtime_guard
from ldi.stack_backup import run

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--native-services-stopped", action="store_true", required=True)
    args = parser.parse_args()
    cfg = load_settings()
    with runtime_guard(cfg.data_root, exclusive=True):
        run(cfg, args.destination.expanduser().resolve())
    print("Sicherung und Dateiprüfung abgeschlossen. Vorher laufendes Paperless wieder gestartet.")
