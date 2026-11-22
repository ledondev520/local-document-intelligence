"""Versionierte Registry; private Stammdaten bleiben in externer Konfiguration."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import yaml

from ldi.jobs import NeedsReview

CATEGORIES = (
    "domains",
    "types",
    "correspondents",
    "tags",
    "organisations",
    "projects",
    "properties",
    "subjects",
    "classification_domains",
)


class Taxonomy:
    def __init__(self, path: Path):
        self.data: dict[str, Any]
        if path.is_dir():
            self.data = {"version": "2"}
            for category in CATEGORIES:
                file = path / (category + ".yaml")
                self.data[category] = yaml.safe_load(file.read_text()) if file.exists() else {}
        else:
            self.data = yaml.safe_load(path.read_text())
        self._validate()

    def _validate(self):
        if not isinstance(self.data, dict):
            raise ValueError("Ungültige Taxonomie")
        for category in CATEGORIES:
            self.data.setdefault(category, {})
            if not isinstance(self.data[category], dict):
                raise ValueError("Ungültiger Taxonomiekatalog")
        # Legacy IDs bleiben lesbar; die fachliche Domain ist unabhängig vom ACL-Feld.
        for category in ("domains", "types"):
            self.data[category].setdefault("unclassified", {"label": "Nicht zugeordnet"})
        self.data["classification_domains"].setdefault("UNASSIGNED", {"label": "Nicht zugeordnet"})
        self.index = {}
        for category in CATEGORIES:
            index: dict[str, str] = {}
            for identifier, entry in self.data[category].items():
                if not isinstance(identifier, str) or not isinstance(entry, dict):
                    raise ValueError("Ungültiger Stammdateneintrag")
                entry.setdefault("label", entry.get("labels", {}).get("de", identifier))
                names = [
                    *(
                        []
                        if identifier != identifier.upper()
                        and identifier.upper() in self.data[category]
                        else [identifier]
                    ),
                    entry["label"],
                    *entry.get("labels", {}).values(),
                    *entry.get("aliases", []),
                    *entry.get("synonyms", []),
                ]
                for name in names:
                    key = self.normalize(name)
                    if key in index and index[key] != identifier:
                        raise ValueError("Mehrdeutiger Taxonomie-Alias")
                    index[key] = identifier
            self.index[category] = index

    @staticmethod
    def normalize(value):
        return " ".join(value.casefold().split())

    def resolve(self, category, value):
        if value in self.data[category]:
            return value
        return self.index[category].get(self.normalize(value))

    def active(self):
        """Nur für neue Modellvorschläge; historische IDs bleiben im Originalkatalog."""
        from copy import deepcopy

        result = Taxonomy.__new__(Taxonomy)
        result.data = deepcopy(self.data)
        for category in CATEGORIES:
            result.data[category] = {
                key: entry
                for key, entry in result.data[category].items()
                if not entry.get("archived", False)
            }
        result._validate()
        return result

    def fingerprint(self):
        return hashlib.sha256(json.dumps(self.data, sort_keys=True).encode()).hexdigest()

    def validate(self, proposal, source_ids: set[str]):
        p = proposal
        for field, category in {
            "domain": "domains",
            "classification_domain": "classification_domains",
            "type": "types",
            "correspondent": "correspondents",
            "organisation": "organisations",
            "project": "projects",
            "property": "properties",
        }.items():
            value = getattr(p, field)
            if value is not None and value not in self.data[category]:
                raise NeedsReview("taxonomy:" + field)
        for field in ("tags", "subjects"):
            if any(value not in self.data[field] for value in getattr(p, field)):
                raise NeedsReview("taxonomy:" + field)
        if any(not set(ids) <= source_ids for ids in p.evidence.values()):
            raise NeedsReview("evidence")
        for key, value in p.model_dump().items():
            if (
                key == "evidence"
                or value is None
                or value == []
                or value in ("unclassified", "UNASSIGNED")
            ):
                continue
            if not p.evidence.get(key):
                raise NeedsReview("unsupported_field:" + key)
        return p
