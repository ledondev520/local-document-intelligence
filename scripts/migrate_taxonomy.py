"""Bestehende Taxonomie verlustfrei in ein neues privates Verzeichnis exportieren."""

from __future__ import annotations

import argparse
import copy
import shutil
from pathlib import Path

import yaml

from ldi.config import load_settings
from ldi.taxonomy import CATEGORIES, Taxonomy


def migrate(source: Path, destination: Path):
    old = Taxonomy(source)
    base = Taxonomy(Path(__file__).resolve().parents[1] / "config/taxonomy")
    data = copy.deepcopy(base.data)
    for category in CATEGORIES:
        data[category].update(old.data[category])
    # Gültige alte IDs bleiben erhalten; doppelte Anzeige-Aliasse werden nicht geraten.
    if "contract" in data["types"] and "CONTRACT" in data["types"]:
        entry = data["types"]["contract"]
        aliases = [
            entry.get("label", "Vertrag"),
            *entry.get("aliases", []),
            *entry.get("synonyms", []),
        ]
        data["types"]["CONTRACT"]["aliases"] = list(dict.fromkeys(aliases))
        data["types"]["contract"] = {
            **entry,
            "label": "Vertrag (Altbestand)",
            "aliases": [],
            "synonyms": [],
        }
    destination.mkdir(parents=True, mode=0o700, exist_ok=False)
    try:
        for category in CATEGORIES:
            file = destination / (category + ".yaml")
            file.touch(mode=0o600)
            file.write_text(yaml.safe_dump(data[category], allow_unicode=True, sort_keys=False))
        legacy = destination / "legacy-source.yaml"
        legacy.touch(mode=0o600)
        legacy.write_text(yaml.safe_dump(old.data, allow_unicode=True))
        Taxonomy(destination)
    except Exception:
        shutil.rmtree(destination)
        raise
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    migrate(args.source or load_settings().taxonomy, args.destination)
    print("Taxonomie exportiert; Serverkonfiguration erst zum nächsten Dienststart umstellen.")
