import hashlib
import shutil

import pytest
from conftest import FakeChat, FakeExtractor
from sqlalchemy import select

from ldi.db import Job, Link, Outbox
from ldi.intake import Intake
from ldi.pipeline import Worker


class FakePaperless:
    def __init__(self):
        self.uploads = 0
        self.hash = None

    def upload(self, path, correlation):
        self.uploads += 1
        self.hash = hashlib.sha256(path.read_bytes()).hexdigest()
        return "11111111-1111-4111-8111-111111111111"

    def poll(self, task_id):
        return 42

    def reconcile(self, sha):
        assert sha == self.hash
        return 42

    def original_hash(self, id):
        return self.hash

    def metadata(self, id):
        return {"id": 42, "tags": [99]}


@pytest.mark.parametrize("failure", ["after_upload", "task_committed", None])
def test_no_reupload_after_crash(env, pdf, failure):
    cfg, sessions = env
    cfg.paperless_enabled = True
    doc = Intake(cfg, sessions).ingest(pdf)["document_id"]
    remote = FakePaperless()

    def fault(point):
        if point == failure:
            raise RuntimeError("simulated_crash")

    worker = Worker(cfg, sessions, FakeExtractor(), FakeChat(), remote, fault)
    # Directly drive archive job, leaving OCR independent.
    with sessions.begin() as s:
        for j in s.scalars(select(Job).where(Job.stage == "extract")):
            j.state = "succeeded"
    worker.once()
    if failure:
        with sessions.begin() as s:
            op = s.scalar(select(Outbox))
            assert op.state == ("outcome_unknown" if failure == "after_upload" else "polling")
            job = s.scalar(select(Job).where(Job.stage == "archive"))
            job.available = 0
        worker.fault = lambda point: None
        worker.once()
    with sessions() as s:
        assert s.get(Link, (doc, cfg.paperless_base)).remote_id == 42
    shutil.copyfile(pdf, cfg.inbox / "again.pdf")
    Intake(cfg, sessions).ingest(cfg.inbox / "again.pdf")
    worker.once()
    assert remote.uploads == 1


def test_http_contract(env, tmp_path):
    import httpx

    from ldi.adapters.paperless import Paperless

    cfg, _ = env
    task = "11111111-1111-4111-8111-111111111111"
    requests = []

    def handler(request):
        requests.append(request)
        assert request.headers["Accept"] == "application/json; version=9"
        if request.method == "POST":
            assert b'name="document"' in request.content
            return httpx.Response(200, json=task)
        return httpx.Response(
            200, json=[{"task_id": task, "status": "SUCCESS", "related_document": "42"}]
        )

    client = httpx.Client(base_url=cfg.paperless_base, transport=httpx.MockTransport(handler))
    adapter = Paperless(cfg, client)
    path = tmp_path / "test.pdf"
    path.write_bytes(b"synthetic")
    assert adapter.upload(path, "correlation") == task
    assert adapter.poll(task) == 42
    assert requests[1].url.params["task_id"] == task


def test_metadata_outbox_recovers_lost_patch_response(env, pdf, principal):
    import httpx

    from ldi.adapters.paperless import Paperless
    from ldi.service import Service

    cfg, sessions = env
    cfg.paperless_enabled = True
    state = {"id": 42, "title": "original title", "tags": [99]}
    task = "11111111-1111-4111-8111-111111111111"
    patches = []

    def handler(request):
        if request.url.path.endswith("/post_document/"):
            return httpx.Response(200, json=task)
        if request.url.path == "/api/tasks/":
            return httpx.Response(
                200, json=[{"task_id": task, "status": "SUCCESS", "related_document": "42"}]
            )
        if request.url.path.endswith("/download/"):
            return httpx.Response(200, content=pdf.read_bytes())
        if request.method == "PATCH":
            import json

            payload = json.loads(request.content)
            patches.append(payload)
            state.update(payload)
            raise httpx.ReadTimeout("response lost after remote commit")
        return httpx.Response(200, json=state)

    remote = Paperless(
        cfg, httpx.Client(base_url=cfg.paperless_base, transport=httpx.MockTransport(handler))
    )
    doc = Intake(cfg, sessions).ingest(pdf)["document_id"]
    worker = Worker(cfg, sessions, FakeExtractor(), FakeChat(), remote)
    while worker.once():
        pass
    Service(cfg, sessions, None).review(doc, principal, 0, "accept", "verified")
    worker.once()
    with sessions.begin() as s:
        job = s.scalar(select(Job).where(Job.stage == "sync:1"))
        assert job.state == "retry_wait"
        job.available = 0
    worker.once()
    with sessions() as s:
        assert s.scalar(select(Outbox).where(Outbox.kind == "sync:1")).state == "succeeded"
        assert s.get(Link, (doc, cfg.paperless_base)).snapshot["title"] == "Invoice"
    assert len(patches) == 1 and state["tags"] == [99]


def test_catalogue_permission_error_is_actionable(env):
    import httpx

    from ldi.adapters.paperless import Paperless
    from ldi.jobs import NeedsReview

    cfg, _ = env
    remote = Paperless(
        cfg,
        httpx.Client(
            base_url=cfg.paperless_base,
            transport=httpx.MockTransport(
                lambda request: httpx.Response(403, json={"detail": "denied"})
            ),
        ),
    )
    with pytest.raises(NeedsReview, match="paperless_permission_denied"):
        remote.catalogue_find("tags", "Synthetisch")


def test_catalogue_visibility_is_explicit_and_read_only(env):
    import json

    import httpx

    from ldi.adapters.paperless import Paperless

    cfg, _ = env
    cfg.paperless_catalogue_view_users = [5]
    payloads = []

    def handle(request):
        payloads.append(json.loads(request.content))
        return httpx.Response(201, json={"id": 7})

    remote = Paperless(
        cfg, httpx.Client(base_url=cfg.paperless_base, transport=httpx.MockTransport(handle))
    )
    remote.catalogue_create("correspondents", "Testfirma")
    assert payloads[-1]["set_permissions"] == {"view": {"users": [5], "groups": []}}
    remote.catalogue_create("custom_fields", "LDI · Test", data_type="longtext")
    assert "set_permissions" not in payloads[-1]
    cfg.paperless_catalogue_view_users = []
    remote.catalogue_create("types", "Testtyp")
    assert "set_permissions" not in payloads[-1]
