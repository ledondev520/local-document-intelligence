"""Private Taxonomien pflegen, ohne historische Zuordnungen zu löschen."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import yaml
from filelock import FileLock
from sqlalchemy import select

from ldi.db import Audit, Document
from ldi.intake import atomic_write
from ldi.service import Conflict, Forbidden
from ldi.taxonomy import Taxonomy

CATEGORIES = {
    "types": "Dokumenttypen",
    "correspondents": "Korrespondenten",
    "tags": "Schlagwörter",
    "classification_domains": "Fachliche Bereiche",
    "organisations": "Eigene Organisationen",
    "projects": "Projekte / Produkte",
    "properties": "Immobilien",
    "subjects": "Sachgebiete",
}
FIELDS = {
    "types": "type",
    "correspondents": "correspondent",
    "tags": "tags",
    "classification_domains": "classification_domain",
    "organisations": "organisation",
    "projects": "project",
    "properties": "property",
    "subjects": "subjects",
}


def revision(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def check(principal, category):
    if principal.role not in {"review", "operator"}:
        raise Forbidden()
    if category not in CATEGORIES:
        raise ValueError("Unbekannter Katalog")


def catalogue(cfg, sessions, principal, category):
    check(principal, category)
    data = Taxonomy(cfg.taxonomy).data[category]
    counts: dict[str, int] = {}
    with sessions() as s:
        for doc in s.scalars(
            select(Document).where(
                Document.active.is_(True), Document.domain.in_(principal.domains)
            )
        ):
            values = doc.fields.get(FIELDS[category])
            for value in set(values if isinstance(values, list) else [values]):
                if value:
                    counts[value] = counts.get(value, 0) + 1
    return {
        "revision": revision(data),
        "entries": [
            {
                "id": key,
                **entry,
                "usage": counts.get(key, 0),
                "protected": key in {"unclassified", "UNASSIGNED"},
            }
            for key, entry in data.items()
        ],
    }


def save(
    cfg,
    sessions,
    principal,
    category,
    expected_revision,
    label,
    aliases,
    archived=False,
    identifier=None,
):
    check(principal, category)
    root = cfg.taxonomy.resolve()
    if root.is_relative_to(Path(__file__).resolve().parents[2]):
        raise ValueError("Bitte einen privaten Katalog außerhalb des Projekts verwenden")
    label = " ".join(label.split())
    aliases = list(dict.fromkeys(" ".join(a.split()) for a in aliases if a.strip()))
    if not label or len(label) > 200 or len(aliases) > 20 or any(len(a) > 200 for a in aliases):
        raise ValueError("Name oder Aliase ungültig")
    target = root / (category + ".yaml") if root.is_dir() else root
    with FileLock(str(target) + ".lock", timeout=10):
        taxonomy = Taxonomy(root)
        if revision(taxonomy.data[category]) != expected_revision:
            raise Conflict()
        if identifier is not None and identifier not in taxonomy.data[category]:
            raise ValueError("Eintrag nicht gefunden")
        if identifier in {"unclassified", "UNASSIGNED"}:
            raise ValueError("Dieser Systemeintrag bleibt unverändert")
        identifier = identifier or category.upper() + "_" + uuid4().hex[:16].upper()
        before = deepcopy(taxonomy.data[category].get(identifier, {}))
        # Bisherige Namen bleiben auflösbar, auch nach einer Umbenennung.
        if before.get("label") and before["label"] != label and before["label"] not in aliases:
            aliases.append(before["label"])
        entry = {**before, "label": label, "aliases": aliases, "archived": archived}
        if "labels" in entry:
            entry["labels"] = {**entry["labels"], "de": label}
        candidate = Taxonomy.__new__(Taxonomy)
        candidate.data = deepcopy(taxonomy.data)
        candidate.data[category][identifier] = entry
        candidate._validate()  # Schützt auch gegen Alias-Kollisionen mit archivierten Begriffen.
        payload = candidate.data[category] if root.is_dir() else candidate.data
        with sessions.begin() as s:
            s.add(
                Audit(
                    actor=principal.actor,
                    action="taxonomy_saved",
                    document_id=None,
                    details={
                        "category": category,
                        "id": identifier,
                        "before": before,
                        "after": entry,
                    },
                )
            )
            s.flush()
            atomic_write(
                target, yaml.safe_dump(payload, allow_unicode=True, sort_keys=False).encode()
            )
    return {"id": identifier, "entry": entry, "revision": revision(candidate.data[category])}
