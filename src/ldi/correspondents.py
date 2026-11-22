"""Explizite Erweiterung des privaten Korrespondentenkatalogs aus dem Review."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import yaml
from filelock import FileLock

from ldi.db import Audit, Document
from ldi.intake import atomic_write
from ldi.service import Conflict, Service
from ldi.taxonomy import Taxonomy


class DuplicateCorrespondent(Exception):
    def __init__(self, matches):
        self.matches = matches


def create_correspondent(cfg, sessions, principal, document_id, generation, label, aliases):
    return save_catalogue_entry(
        cfg, sessions, principal, document_id, generation, label, aliases, "correspondents"
    )


def save_catalogue_entry(
    cfg, sessions, principal, document_id, generation, label, aliases, category, existing_id=None
):
    prefixes = {
        "correspondents": "CORR_",
        "projects": "PROJ_",
        "properties": "PROP_",
        "tags": "TAG_",
    }
    if category not in prefixes:
        raise ValueError("Dieser Katalog kann hier nicht erweitert werden")
    if principal.role not in {"review", "operator"}:
        from ldi.service import Forbidden

        raise Forbidden()
    label = " ".join(label.split())
    aliases = list(dict.fromkeys(" ".join(a.split()) for a in aliases if a.strip()))
    if not label or len(label) > 200 or len(aliases) > 20 or any(len(a) > 200 for a in aliases):
        raise ValueError("Name oder Aliase ungültig")
    root = cfg.taxonomy.resolve()
    # Echte Stammdaten dürfen nicht im Quellcode-Repository angelegt werden.
    repo = Path(__file__).resolve().parents[2]
    if root.is_relative_to(repo):
        raise ValueError(
            "Für Änderungen einen privaten Taxonomiekatalog außerhalb des Projekts konfigurieren"
        )
    target = root / (category + ".yaml") if root.is_dir() else root
    service = Service(cfg, sessions, None)
    # Rechte vor Dateizugriff prüfen, danach aktive Generation unter Dokumentzeilensperre.
    with sessions() as s:
        service.authorized(s, document_id, principal)
    with FileLock(str(target) + ".lock", timeout=10):
        with sessions.begin() as s:
            doc = s.get(Document, document_id, with_for_update=True)
            service.authorized(s, document_id, principal)
            if doc.generation != generation:
                raise Conflict()
            taxonomy = Taxonomy(root)
            matches = {taxonomy.resolve(category, name) for name in [label, *aliases]}
            matches.discard(None)
            if existing_id is not None:
                if existing_id not in taxonomy.data[category]:
                    raise ValueError("Der gewählte Eintrag existiert nicht mehr")
                if taxonomy.data[category][existing_id].get("archived"):
                    raise ValueError("Archivierten Eintrag zuerst in der Taxonomie reaktivieren")
                matches.discard(existing_id)
            if matches:
                raise DuplicateCorrespondent(
                    [{"id": id, **taxonomy.data[category][id]} for id in sorted(matches)]
                )
            identifier = existing_id or prefixes[category] + uuid4().hex[:16].upper()
            entry = {"label": label, "aliases": aliases}
            if existing_id is not None:
                entry = deepcopy(taxonomy.data[category][existing_id])
                previous = entry.get("aliases", [])
                names = {Taxonomy.normalize(n) for n in [entry["label"], *previous]}
                entry["aliases"] = list(previous)
                for name in [label, *aliases]:
                    if Taxonomy.normalize(name) not in names:
                        entry["aliases"].append(name)
                        names.add(Taxonomy.normalize(name))
            candidate = Taxonomy.__new__(Taxonomy)
            candidate.data = deepcopy(taxonomy.data)
            candidate.data[category][identifier] = entry
            candidate._validate()
            payload = candidate.data[category] if root.is_dir() else candidate.data
            s.add(
                Audit(
                    actor=principal.actor,
                    action=(
                        "catalogue_alias_added"
                        if existing_id
                        else "correspondent_created"
                        if category == "correspondents"
                        else "catalogue_entry_created"
                    ),
                    document_id=doc.id,
                    details={
                        "category": category,
                        "id": identifier,
                        "label": label,
                        "aliases": aliases,
                    },
                )
            )
            s.flush()
            # Atomarer Austausch; niemals eine teilweise geschriebene Taxonomie ausgeben.
            atomic_write(
                target, yaml.safe_dump(payload, allow_unicode=True, sort_keys=False).encode()
            )
    return {"id": identifier, "entry": entry}
