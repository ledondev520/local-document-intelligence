"""Only run against a newly created isolated Paperless instance; never production."""

import os
import time
from pathlib import Path
from uuid import uuid4

import pytest
from conftest import FakeChat, FakeExtractor
from sqlalchemy import select

from ldi.adapters.paperless import Paperless
from ldi.config import load_settings
from ldi.db import Job, Link, Outbox
from ldi.intake import Intake
from ldi.pipeline import Worker


@pytest.mark.live
@pytest.mark.parametrize("failure", [None, "after_upload", "task_committed"])
def test_isolated_paperless_fault_recovery(env, pdf, failure):
    config = os.environ.get("LDI_TEST_PAPERLESS_CONFIG")
    if not config or os.environ.get("LDI_PAPERLESS_ISOLATED") != "1":
        pytest.skip("Requires explicitly isolated Paperless config and LDI_PAPERLESS_ISOLATED=1")
    remote_cfg = load_settings(Path(config))
    if remote_cfg.paperless_base in {"http://127.0.0.1:8000", "http://localhost:8000"}:
        pytest.fail("Default production port forbidden for isolated test")
    cfg, sessions = env
    cfg.paperless_base = remote_cfg.paperless_base
    cfg.paperless_token = remote_cfg.paperless_token
    cfg.paperless_custom_field = remote_cfg.paperless_custom_field
    cfg.paperless_enabled = True
    remote = Paperless(cfg)
    # Each fault case needs distinct bytes because v3 permits duplicate documents.
    with pdf.open("ab") as stream:
        stream.write(f"\n% isolated-case-{failure}-{uuid4()}\n".encode())
    doc = Intake(cfg, sessions).ingest(pdf)["document_id"]

    def fault(point):
        if point == failure:
            raise RuntimeError("fault-injection")

    worker = Worker(cfg, sessions, FakeExtractor(), FakeChat(), remote, fault)
    with sessions.begin() as s:
        for job in s.scalars(select(Job).where(Job.stage == "extract")):
            job.state = "succeeded"
    deadline = time.monotonic() + 180
    worker.once()
    worker.fault = lambda point: None
    while time.monotonic() < deadline:
        with sessions.begin() as s:
            if s.get(Link, (doc, cfg.paperless_base)):
                break
            job = s.scalar(select(Job).where(Job.stage == "archive"))
            # Explicit operator retry after unknown outcome; never resets the outbox.
            if job.state in {"needs_review", "failed"}:
                job.state, job.attempts = "pending", 0
            job.available = 0
        time.sleep(1)
        worker.once()
    with sessions() as s:
        link = s.get(Link, (doc, cfg.paperless_base))
        assert link is not None
        assert remote.original_hash(link.remote_id) == link.verified_sha256
        op = s.scalar(select(Outbox))
        assert op.state == "succeeded"
    # An independent duplicate is resolved only by matching original bytes.
    assert remote.reconcile(link.verified_sha256) == link.remote_id

    metadata = remote.metadata(link.remote_id)
    if cfg.paperless_custom_field is not None:
        assert any(
            field["field"] == cfg.paperless_custom_field and field["value"] == doc
            for field in metadata["custom_fields"]
        )
    desired = {"title": "LDI verified synthetic title"}
    updated = remote.apply_metadata(link.remote_id, metadata, desired)
    assert updated["title"] == desired["title"]
    assert updated["tags"] == metadata["tags"]
    assert updated["custom_fields"] == metadata["custom_fields"]
    assert remote.apply_metadata(link.remote_id, metadata, desired)["title"] == desired["title"]
