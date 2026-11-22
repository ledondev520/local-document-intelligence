from conftest import FakeChat, FakeExtractor
from fastapi.testclient import TestClient

from ldi.api import create_app
from ldi.db import Document
from ldi.intake import Intake, digest
from ldi.pipeline import Worker
from ldi.service import Service


def test_intake_worker_review_retrieval_original(env, pdf, principal):
    cfg, sessions = env
    cfg.principals = [principal]
    sha = digest(pdf)
    doc = Intake(cfg, sessions).ingest(pdf)["document_id"]
    worker = Worker(cfg, sessions, FakeExtractor(), FakeChat())
    assert worker.once() and worker.once()
    assert not worker.once()
    client = TestClient(create_app(cfg, sessions, FakeChat()))
    headers = {"Authorization": "Bearer " + principal.token.get_secret_value()}
    assert client.get("/v1/search", params={"q": "Invoice"}, headers=headers).json() == []
    response = client.post(
        "/v1/reviews/" + doc,
        json={"revision": 0, "action": "accept", "reason": "checked synthetic"},
        headers=headers,
    )
    assert response.status_code == 200
    hits = client.get("/v1/search", params={"q": "Invoice"}, headers=headers).json()
    sources = client.get(f"/v1/documents/{doc}/sources", headers=headers).json()
    assert all(any(s["id"] == h["id"] and s["page"] == h["page"] for s in sources) for h in hits)
    assert client.get(f"/v1/documents/{doc}/original", headers=headers).content == pdf.read_bytes()
    service = Service(cfg, sessions, FakeChat())
    service.reindex(principal, doc)
    assert worker.once() and worker.once()
    assert service.search(principal, "Invoice") == []  # new content is NOT automatically approved
    with sessions() as s:
        d = s.get(Document, doc)
        assert d.fields["title"] == "Invoice"
    assert digest(pdf) == sha
