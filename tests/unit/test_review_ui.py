import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ldi.config import Principal
from ldi.review_ui import create_review_app
from ldi.service import Service


def browser(env, chat=None):
    cfg, sessions = env
    reviewer = Principal(
        actor="review", token=SecretStr("r" * 40), role="review", domains={"unclassified"}
    )
    cfg.principals = [reviewer]
    app = create_review_app(cfg, sessions, "session-test", reviewer, chat)
    return TestClient(app, base_url="http://localhost"), {"x-ldi-review-session": "session-test"}


def test_review_session_and_authorization(env, processed):
    client, headers = browser(env)
    html = client.get("/")
    assert html.status_code == 200
    assert "session-test" not in html.text and "r" * 40 not in html.text
    assert html.headers["cache-control"] == "no-store"
    assert client.get("/backend/v1/reviews").status_code == 401
    assert (
        client.get(
            "/backend/v1/reviews", headers={"authorization": "Bearer " + "r" * 40}
        ).status_code
        == 401
    )
    rows = client.get("/backend/v1/reviews", headers=headers).json()
    assert rows[0]["id"] == processed and rows[0]["label"] == "Invoice"
    assert client.get("/backend/v1/review-options", headers=headers).status_code == 200
    assert client.post("/backend/v1/control/pause", headers=headers).status_code == 403
    assert client.get("/", headers={"host": "evil.example"}).status_code == 400


def test_browser_correction_preserves_revision_and_evidence(env, processed, principal):
    client, headers = browser(env)
    detail = client.get("/backend/v1/reviews/" + processed, headers=headers).json()
    assert detail["proposal_current"]
    sources = client.get("/backend/v1/documents/" + processed + "/sources", headers=headers).json()
    original = client.get("/backend/v1/documents/" + processed + "/original", headers=headers)
    assert original.status_code == 200 and original.content.startswith(b"%PDF")
    page = client.get("/backend/v1/documents/" + processed + "/pages/1", headers=headers)
    assert page.status_code == 200 and page.content.startswith(b"\x89PNG")
    assert page.headers["x-pdf-pages"] == "1"
    assert client.get("/backend/v1/documents/" + processed + "/pages/1").status_code == 401
    body = {
        "revision": detail["revision"],
        "generation": detail["generation"],
        "action": "correct",
        "reason": "Original geprüft",
        "fields": {"title": "Manuell geprüft", "evidence": {"title": [sources[0]["id"]]}},
    }
    result = client.post("/backend/v1/reviews/" + processed, headers=headers, json=body)
    assert result.status_code == 200
    assert (
        client.post("/backend/v1/reviews/" + processed, headers=headers, json=body).status_code
        == 409
    )
    assert (
        client.get("/backend/v1/reviews?status=approved", headers=headers).json()[0]["label"]
        == "Manuell geprüft"
    )
    cfg, sessions = env
    service = Service(cfg, sessions, None)
    service.reindex(principal, processed)
    body["revision"] = 1
    assert (
        client.post("/backend/v1/reviews/" + processed, headers=headers, json=body).status_code
        == 409
    )
    assert not client.get("/backend/v1/reviews/" + processed, headers=headers).json()[
        "proposal_current"
    ]


def test_review_ui_refuses_operator_session(env, principal):
    cfg, sessions = env
    cfg.principals = [principal]
    with pytest.raises(ValueError):
        create_review_app(cfg, sessions, "session", principal)


def test_markdown_preview_uses_active_artifact_and_escapes_html(env, processed):
    import hashlib

    from sqlalchemy import select

    from ldi.db import Artifact, Document

    cfg, sessions = env
    client, headers = browser(env)
    with sessions.begin() as s:
        artifact = s.scalar(
            select(Artifact).where(Artifact.document_id == processed, Artifact.kind == "markdown")
        )
        content = b"# Heading\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n<script>alert(1)</script>\n\n![remote](https://example.org/x)"
        (cfg.data_root / artifact.relative_path).write_bytes(content)
        artifact.sha256 = hashlib.sha256(content).hexdigest()
    assert client.get("/backend/v1/documents/" + processed + "/markdown").status_code == 401
    response = client.get("/backend/v1/documents/" + processed + "/markdown", headers=headers)
    assert response.status_code == 200
    html = response.json()["html"]
    assert "<h1>Heading</h1>" in html and "<table>" in html
    assert "<script>" not in html and "<img" not in html
    with sessions.begin() as s:
        s.get(Document, processed).generation += 1
    assert (
        client.get("/backend/v1/documents/" + processed + "/markdown", headers=headers).status_code
        == 404
    )


def test_review_can_queue_docling_but_cannot_reindex(env, processed):
    client, headers = browser(env)
    detail = client.get("/backend/v1/reviews/" + processed, headers=headers).json()
    path = "/backend/v1/documents/" + processed + "/ocr/docling"
    assert client.post(path, json={"generation": detail["generation"]}).status_code == 401
    assert (
        client.post(
            path, headers=headers, json={"generation": detail["generation"] + 1}
        ).status_code
        == 409
    )
    response = client.post(path, headers=headers, json={"generation": detail["generation"]})
    assert response.status_code == 200 and response.json()["state"] == "pending"
    assert (
        client.post("/backend/v1/documents/" + processed + "/reindex", headers=headers).status_code
        == 403
    )


def test_per_engine_preview_is_passive_and_generation_scoped(env, processed):
    from sqlalchemy import select

    from ldi.db import Artifact, Document
    from ldi.domain import Extraction
    from ldi.intake import digest

    cfg, sessions = env
    client, headers = browser(env)
    with sessions.begin() as s:
        artifact = s.scalar(
            select(Artifact).where(Artifact.document_id == processed, Artifact.kind == "provenance")
        )
        path = cfg.data_root / artifact.relative_path
        data = Extraction.model_validate_json(path.read_text())
        data.views = {
            "paddle": '<table><tr><td colspan="2" onclick="alert(1)">87,80</td></tr></table><img src="https://example.org/tracker">',
            "apple": "Apple text",
        }
        path.write_text(data.model_dump_json())
        artifact.sha256 = digest(path)
    path = "/backend/v1/documents/" + processed + "/markdown?engine=paddle"
    response = client.get(path, headers=headers)
    assert response.status_code == 200
    html = response.json()["html"]
    assert "<table>" in html and 'colspan="2"' in html
    assert "onclick" not in html and "<img" not in html and "https://" not in html
    with sessions.begin() as s:
        s.get(Document, processed).generation += 1
    assert client.get(path, headers=headers).status_code == 404
