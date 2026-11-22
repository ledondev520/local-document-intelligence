"""Synthetische Daten und Modelladapter, keine Live-Dokumente."""

import shutil
from datetime import date

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select

from ldi.config import Principal
from ldi.db import Document, Evidence
from ldi.review_ui import create_review_app
from ldi.service import Answer, NeedsReview, Service
from ldi.taxonomy import Taxonomy


class CitingChat:
    def json(self, system, payload, schema):
        return Answer(
            answer="Synthetische Antwort", citations=[payload["DATA"][0]["id"]], insufficient=False
        )


@pytest.fixture
def workspace(env, principal, tmp_path):
    cfg, sessions = env
    path = tmp_path / "private.yaml"
    shutil.copyfile(cfg.taxonomy, path)
    cfg.taxonomy = path
    principal.role = "review"
    reader = Principal(
        actor="reader", role="read", token=SecretStr("r" * 32), domains={"unclassified"}
    )
    cfg.principals = [principal, reader]
    client = TestClient(
        create_review_app(cfg, sessions, "local-session", principal, CitingChat()),
        base_url="http://localhost",
    )
    return (
        client,
        {"X-LDI-Review-Session": "local-session"},
        {"Authorization": "Bearer " + "r" * 32},
    )


def test_pages_and_read_only_agent_gateway(env, workspace, processed, principal):
    cfg, sessions = env
    client, headers, reader = workspace
    for path in ["/ask", "/taxonomy", "/workspace.js", "/workspace.css"]:
        response = client.get(path)
        assert response.status_code == 200
        assert "local-session" not in response.text
        assert response.headers["cache-control"] == "no-store"
    assert client.get("/backend/v1/taxonomy/types").status_code == 401
    assert client.get("/v1/knowledge/documents", headers=headers).status_code == 401
    assert client.get("/v1/knowledge/documents", headers=reader).json() == []
    Service(cfg, sessions, None).review(processed, principal, 0, "accept", "synthetic")
    assert client.get("/v1/knowledge/documents", headers=reader).json()[0]["id"] == processed
    result = client.post(
        "/v1/ask", headers=reader, json={"query": "Invoice", "document_id": processed}
    )
    assert result.status_code == 200
    assert result.json()["sources"][0]["document_id"] == processed
    assert client.post("/v1/taxonomy/types", headers=reader, json={}).status_code == 404
    assert client.post("/v1/reviews/" + processed, headers=reader, json={}).status_code == 404
    assert client.post("/backend/v1/taxonomy/types", headers=reader, json={}).status_code == 401
    assert (
        client.post(
            "/v1/ask",
            headers={"Authorization": "Bearer " + principal.token.get_secret_value()},
            json={"query": "x"},
        ).status_code
        == 401
    )
    with sessions.begin() as s:
        s.get(Document, processed).domain = "forbidden"
    assert client.get("/v1/knowledge/documents", headers=reader).json() == []
    assert client.post("/v1/ask", headers=reader, json={"query": "Invoice"}).json()["insufficient"]


def test_question_filters_and_generation_guard(env, workspace, processed, principal):
    cfg, sessions = env
    client, headers, _ = workspace
    Service(cfg, sessions, None).review(processed, principal, 0, "accept", "synthetic")
    with sessions.begin() as s:
        doc = s.get(Document, processed)
        doc.fields = {**doc.fields, "document_date": "2026-01-01"}
    assert Service(cfg, sessions, CitingChat()).ask(
        principal, "Invoice", date_from=date(2027, 1, 1)
    )["insufficient"]
    result = client.post(
        "/backend/v1/ask",
        headers=headers,
        json={"query": "Invoice", "date_from": "2027-01-01", "date_to": "2026-01-01"},
    )
    assert result.status_code == 422
    result = client.get(
        f"/backend/v1/documents/{processed}/pages/1?expected_generation=99&require_approved=true",
        headers=headers,
    )
    assert result.status_code == 409


def test_taxonomy_lifecycle_preserves_documents_and_aliases(env, workspace, processed, principal):
    cfg, sessions = env
    client, headers, _ = workspace
    path = "/backend/v1/taxonomy/correspondents"

    def save(label, aliases=(), identifier=None, archived=False, rev=None):
        rev = rev or client.get(path, headers=headers).json()["revision"]
        return client.post(
            path,
            headers=headers,
            json={
                "expected_revision": rev,
                "label": label,
                "aliases": list(aliases),
                "identifier": identifier,
                "archived": archived,
            },
        )

    old_revision = client.get(path, headers=headers).json()["revision"]
    result = save("Test Firma", ["Test Co"])
    assert result.status_code == 200
    identifier = result.json()["id"]
    assert save("Zweite Firma", rev=old_revision).status_code == 409
    with sessions() as s:
        ev = s.scalar(select(Evidence).where(Evidence.document_id == processed)).id
    service = Service(cfg, sessions, None)
    service.review(
        processed,
        principal,
        0,
        "correct",
        "synthetic",
        {"correspondent": identifier, "evidence": {"correspondent": [ev]}},
    )
    with sessions() as s:
        original = dict(s.get(Document, processed).fields)
    assert save("Neuer Name", ["Test Co"], identifier).status_code == 200
    assert Taxonomy(cfg.taxonomy).resolve("correspondents", "Test Firma") == identifier
    assert save("Neuer Name", ["Test Co"], identifier, True).status_code == 200
    taxonomy = Taxonomy(cfg.taxonomy)
    assert identifier not in taxonomy.active().data["correspondents"]
    assert taxonomy.resolve("correspondents", "Test Co") == identifier
    assert save("Andere Firma", ["Test Co"]).status_code == 422
    with sessions() as s:
        assert s.get(Document, processed).fields == original
    # Bestehende manuelle Zuordnung darf weiterhin bestätigt werden.
    service.review(processed, principal, 1, "correct", "retained", original)
    entries = client.get(path, headers=headers).json()["entries"]
    assert next(x for x in entries if x["id"] == identifier)["usage"] == 1
    assert save("Neuer Name", ["Test Co"], identifier, False).status_code == 200
    assert identifier in Taxonomy(cfg.taxonomy).active().data["correspondents"]
    assert cfg.taxonomy.stat().st_mode & 0o077 == 0


def test_archive_cannot_be_assigned_to_new_document(env, workspace, processed, principal):
    cfg, sessions = env
    client, headers, _ = workspace
    path = "/backend/v1/taxonomy/tags"
    result = client.post(
        path,
        headers=headers,
        json={
            "expected_revision": client.get(path, headers=headers).json()["revision"],
            "label": "Alter Begriff",
            "archived": True,
        },
    ).json()
    with sessions() as s:
        ev = s.scalar(select(Evidence).where(Evidence.document_id == processed)).id
    with pytest.raises(NeedsReview):
        Service(cfg, sessions, None).review(
            processed,
            principal,
            0,
            "correct",
            "new",
            {"tags": [result["id"]], "evidence": {"tags": [ev]}},
        )


def test_taxonomy_protected_acl_and_permissions(env, workspace, principal):
    cfg, _ = env
    client, headers, _ = workspace
    before = cfg.taxonomy.read_bytes()
    assert client.get("/backend/v1/taxonomy/domains", headers=headers).status_code == 422
    path = "/backend/v1/taxonomy/types"
    result = client.post(
        path,
        headers=headers,
        json={
            "expected_revision": client.get(path, headers=headers).json()["revision"],
            "label": "Nothing",
            "identifier": "unclassified",
            "archived": True,
        },
    )
    assert result.status_code == 422
    principal.role = "read"
    assert client.get(path, headers=headers).status_code == 403
    assert cfg.taxonomy.read_bytes() == before


def test_large_layout_data_stays_out_of_model_context(env, processed, principal):
    import json

    cfg, sessions = env
    service = Service(cfg, sessions, None)
    service.review(processed, principal, 0, "accept", "synthetic")
    with sessions.begin() as s:
        source = s.scalar(select(Evidence).where(Evidence.document_id == processed))
        source.text = "Invoice " + "Synthetischer Text. " * 2000
        source.details = {
            **source.details,
            "text": source.text,
            "table": {"rows": ["layout"] * 20000},
        }

    class BudgetChat:
        def json(self, system, payload, schema):
            assert "table" not in payload["DATA"][0]
            assert len(payload["DATA"][0]["text"]) <= 1800
            assert len(json.dumps(payload)) < cfg.context_tokens
            return Answer(answer="Test", citations=[payload["DATA"][0]["id"]], insufficient=False)

    result = Service(cfg, sessions, BudgetChat()).ask(principal, "Invoice")
    assert not result["insufficient"]
    assert len(result["sources"][0]["text"]) > 1800
