"""Persistente Katalogzuordnung; unklare POST-Ausgänge niemals blind wiederholen."""

from __future__ import annotations

import hashlib

from filelock import FileLock
from sqlalchemy import select

from ldi.db import Control, Outbox
from ldi.jobs import NeedsReview
from ldi.taxonomy import Taxonomy


def guard_review(worker, s, job):
    _, doc = worker.queue.guard(s, job)
    if doc.review_status != "approved" or job.stage != f"sync:{doc.revision}":
        raise NeedsReview("stale_review")


def resolve_catalogue(worker, job, category, identifier, *, label=None, data_type=None):
    cfg = worker.cfg
    if label is None:
        label = Taxonomy(cfg.taxonomy).data[category][identifier]["label"]
    if len(label) > 128:
        raise NeedsReview("catalogue_name_too_long")
    key = (
        "paperless-catalogue:"
        + hashlib.sha256((cfg.paperless_base + category + ":" + identifier).encode()).hexdigest()
    )
    with FileLock(str(cfg.data_root / "paperless-catalogue.lock"), timeout=30):
        with worker.sessions() as s:
            guard_review(worker, s, job)
            mapping = s.get(Control, key)
            if mapping:
                remote_id = mapping.value["id"]
                remote = worker.paperless.catalogue_get(category, remote_id)
                if data_type and remote.get("data_type") != data_type:
                    raise NeedsReview("custom_field_type_mismatch")
                return remote_id
            op = s.scalar(
                select(Outbox).where(Outbox.target == cfg.paperless_base, Outbox.kind == key)
            )
            if op:
                # Wiederaufnahme verwendet genau den ursprünglich gesendeten Namen.
                label = op.payload["name"]
        matches = worker.paperless.catalogue_find(category, label)
        if len(matches) > 1:
            raise NeedsReview("catalogue_ambiguous")
        if matches:
            remote_id = matches[0]
            if (
                data_type
                and worker.paperless.catalogue_get(category, remote_id).get("data_type")
                != data_type
            ):
                raise NeedsReview("custom_field_type_mismatch")
        elif op is not None:
            raise NeedsReview("catalogue_outcome_unknown")
        else:
            with worker.sessions.begin() as s:
                guard_review(worker, s, job)
                op = Outbox(
                    document_id=job.document_id,
                    target=cfg.paperless_base,
                    kind=key,
                    state="outcome_unknown",
                    payload={
                        "name": label,
                        "data_type": data_type,
                        "view_users": cfg.paperless_catalogue_view_users if not data_type else [],
                    },
                )
                s.add(op)
            # Unklarheit ist vor dem Remote-Schreibzugriff dauerhaft gespeichert.
            remote_id = (
                worker.paperless.catalogue_create(category, label, data_type=data_type)
                if data_type
                else worker.paperless.catalogue_create(category, label)
            )
        with worker.sessions.begin() as s:
            guard_review(worker, s, job)
            s.add(Control(key=key, value={"id": remote_id, "label": label, "category": category}))
            operation = s.scalar(
                select(Outbox).where(Outbox.target == cfg.paperless_base, Outbox.kind == key)
            )
            if operation:
                operation.state = "succeeded"
        return remote_id
