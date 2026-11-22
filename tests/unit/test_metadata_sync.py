"""Synthetische Paperless-Vertragstests, keine Live-Schreibzugriffe."""

import json
from copy import deepcopy

import httpx
import pytest
import yaml
from conftest import FakeChat, FakeExtractor
from sqlalchemy import select

from ldi.adapters.paperless import Paperless
from ldi.db import Control, Document, Job, Link, Outbox
from ldi.jobs import NeedsReview
from ldi.pipeline import Worker
from ldi.service import Service


@pytest.fixture
def bridge(env, processed, tmp_path):
    cfg, sessions = env
    cfg.paperless_enabled = True
    data = yaml.safe_load(cfg.taxonomy.read_text())
    data.update(
        correspondents={"C": {"label": "Testfirma"}},
        tags={"T": {"label": "Testtag"}},
        types={"I": {"label": "Testrechnung"}},
    )
    cfg.taxonomy = tmp_path / "taxonomy.yaml"
    cfg.taxonomy.write_text(yaml.safe_dump(data))
    state = {
        "id": 42,
        "title": "alt",
        "created": "2020-01-01",
        "correspondent": None,
        "document_type": None,
        "tags": [99],
        "custom_fields": [],
    }
    catalogues = {"correspondents": [], "document_types": [], "tags": [], "custom_fields": []}
    writes = []
    fail = {"post": False, "patch": False}

    def handler(request):
        path = request.url.path
        if request.method == "POST":
            # Jeder POST muss bereits dauerhaft als unklar erfasst sein.
            with sessions() as s:
                assert s.scalar(select(Outbox).where(Outbox.state == "outcome_unknown"))
            category = path.split("/")[2]
            body = json.loads(request.content)
            if category != "custom_fields":
                assert body["matching_algorithm"] == 0
            item = {
                "id": len(catalogues[category]) + 1,
                "name": body["name"],
                **({"data_type": body["data_type"]} if category == "custom_fields" else {}),
            }
            catalogues[category].append(item)
            writes.append(("POST", category))
            if fail["post"]:
                raise httpx.ReadTimeout("simulierter Antwortverlust")
            return httpx.Response(201, json=item)
        if request.method == "PATCH":
            writes.append(("PATCH", json.loads(request.content)))
            state.update(json.loads(request.content))
            if fail["patch"]:
                raise httpx.ReadTimeout("simulierter Antwortverlust")
            return httpx.Response(200, json=state)
        if path.startswith("/api/documents/"):
            return httpx.Response(200, json=state)
        parts = path.strip("/").split("/")
        items = catalogues[parts[1]]
        if len(parts) == 3:
            return httpx.Response(200, json=next(i for i in items if i["id"] == int(parts[2])))
        return httpx.Response(200, json={"results": items, "next": None})

    remote = Paperless(
        cfg, httpx.Client(base_url=cfg.paperless_base, transport=httpx.MockTransport(handler))
    )
    with sessions.begin() as s:
        doc = s.get(Document, processed)
        doc.fields = {
            "title": "Geprüft",
            "document_date": "2026-04-01",
            "type": "I",
            "correspondent": "C",
            "tags": ["T"],
        }
        doc.review_status, doc.revision = "approved", 1
        s.add(
            Link(
                document_id=doc.id,
                target=cfg.paperless_base,
                remote_id=42,
                verified_sha256=doc.sha256,
                snapshot=deepcopy(state),
            )
        )
        s.add(Job(document_id=doc.id, generation=doc.generation, stage="sync:1"))
    worker = Worker(cfg, sessions, FakeExtractor(), FakeChat(), remote)
    return worker, state, catalogues, writes, fail


def retry(worker):
    with worker.sessions.begin() as s:
        job = s.scalar(select(Job).where(Job.stage == "sync:1"))
        job.available = 0


def test_all_fields_mapping_status_and_foreign_tags(env, processed, principal, bridge):
    worker, state, catalogue, writes, _ = bridge
    cfg, sessions = env
    assert worker.once()
    assert state == {
        "id": 42,
        "title": "Geprüft",
        "created": "2026-04-01",
        "correspondent": 1,
        "document_type": 1,
        "tags": [1, 99],
        "custom_fields": [],
    }
    with sessions() as s:
        assert len(list(s.scalars(select(Control)))) == 3
    status = Service(cfg, sessions, None).review_detail(processed, principal)["paperless"]
    assert status["state"] == "synced"
    assert set(status["fields"]) == {
        "title",
        "created",
        "correspondent",
        "document_type",
        "tags",
        "custom_fields",
    }
    # Zweite Freigabe verwendet dauerhafte IDs und ersetzt nur LDI-eigene Tags.
    state["tags"].append(77)
    with sessions.begin() as s:
        d = s.get(Document, processed)
        d.fields = {**d.fields, "tags": [], "custom_fields": []}
        d.revision = 2
        s.add(Job(document_id=d.id, generation=d.generation, stage="sync:2"))
    assert worker.once()
    assert state["tags"] == [77, 99]
    assert len([w for w in writes if w[0] == "POST"]) == 3


@pytest.mark.parametrize("failure", ["post", "patch"])
def test_response_loss_does_not_duplicate(env, bridge, failure):
    worker, state, catalogue, writes, fail = bridge
    fail[failure] = True
    worker.once()
    fail[failure] = False
    retry(worker)
    worker.once()
    assert len([w for w in writes if w[0] == "POST"]) == 3
    assert len([w for w in writes if w[0] == "PATCH"]) == 1
    with worker.sessions() as s:
        assert s.scalar(select(Job).where(Job.stage == "sync:1")).state == "succeeded"


def test_conflict_preserves_paperless(env, processed, principal, bridge):
    worker, state, _, writes, _ = bridge
    state["title"] = "Manuell in Paperless"
    worker.once()
    assert not any(w[0] == "PATCH" for w in writes)
    cfg, sessions = env
    assert (
        Service(cfg, sessions, None).review_detail(processed, principal)["paperless"]["state"]
        == "conflict"
    )


def test_unknown_catalogue_without_match_is_not_reposted(bridge):
    worker, _, catalogue, writes, fail = bridge
    fail["post"] = True
    worker.once()
    catalogue["correspondents"].clear()
    fail["post"] = False
    retry(worker)
    worker.once()
    assert len(writes) == 1
    with worker.sessions() as s:
        job = s.scalar(select(Job).where(Job.stage == "sync:1"))
        assert job.state == "needs_review"


def test_stale_review_does_not_write(env, processed, bridge):
    worker, _, _, writes, _ = bridge
    with worker.sessions.begin() as s:
        s.get(Document, processed).review_status = "pending"
    worker.once()
    assert writes == []


def test_date_equivalence_and_tag_conflict(env):
    cfg, _ = env
    remote = Paperless(cfg)
    assert remote.equivalent("created", "2026-01-01T00:00:00Z", "2026-01-01")
    with pytest.raises(NeedsReview, match="tags"):
        remote.prepare_metadata(
            {"tags": [], "custom_fields": []}, {"tags": [1], "_ldi_tags": [1]}, {}, {"tags": [1]}
        )


def test_existing_catalogue_entries_are_reused(bridge):
    worker, state, catalogue, writes, _ = bridge
    catalogue["correspondents"] = [{"id": 12, "name": "  TESTFIRMA  "}]
    worker.once()
    assert state["correspondent"] == 12
    assert ("POST", "correspondents") not in writes


def test_ambiguous_catalogue_stops_without_write(bridge):
    worker, _, catalogue, writes, _ = bridge
    catalogue["correspondents"] = [{"id": 12, "name": "Testfirma"}, {"id": 13, "name": "TESTFIRMA"}]
    worker.once()
    assert writes == []
    with worker.sessions() as s:
        assert s.scalar(select(Job).where(Job.stage == "sync:1")).state == "needs_review"


def test_extended_fields_and_foreign_values(processed, bridge):
    worker, state, catalogues, writes, _ = bridge
    state["custom_fields"] = [{"field": 900, "value": "fremder Wert"}]
    with worker.sessions.begin() as s:
        d = s.get(Document, processed)
        d.fields = {
            **d.fields,
            "amount": "19.99",
            "currency": "USD",
            "summary": "Prüftext",
            "due_date": "2026-06-01",
            "invoice_number": "001-AB",
        }
    worker.once()
    names = {f["id"]: f["name"] for f in catalogues["custom_fields"]}
    values = {names.get(f["field"], "fremd"): f["value"] for f in state["custom_fields"]}
    assert values == {
        "fremd": "fremder Wert",
        "LDI · Gesamtbetrag": "USD19.99",
        "LDI · Währung": "USD",
        "LDI · Zusammenfassung": "Prüftext",
        "LDI · Fälligkeitsdatum": "2026-06-01",
        "LDI · Rechnungsnummer": "001-AB",
    }
    # Spätere Freigabe entfernt leere eigene Werte, erhält fremde Zusatzfelder.
    with worker.sessions.begin() as s:
        d = s.get(Document, processed)
        d.fields = {**d.fields, "summary": None}
        d.revision = 2
        s.add(Job(document_id=d.id, generation=d.generation, stage="sync:2"))
    worker.once()
    assert {"field": 900, "value": "fremder Wert"} in state["custom_fields"]
    assert not any(names.get(f["field"]) == "LDI · Zusammenfassung" for f in state["custom_fields"])
    assert len(catalogues["custom_fields"]) == 5


def test_custom_conflict_and_order(env):
    cfg, _ = env
    p = Paperless(cfg)
    assert p.equivalent(
        "custom_fields",
        [{"field": 1, "value": "x"}, {"field": 2, "value": "y"}],
        [{"field": 2, "value": "y"}, {"field": 1, "value": "x"}],
    )
    with pytest.raises(NeedsReview, match="custom_fields"):
        p.prepare_metadata(
            {"custom_fields": [{"field": 1, "value": "manuell"}]},
            {"custom_fields": [{"field": 1, "value": "alt"}], "_ldi_custom_fields": [1]},
            {},
            {"custom_fields": [{"field": 1, "value": "neu"}]},
        )


@pytest.mark.parametrize("missing", [False, True])
def test_custom_field_lost_post_reconciles_without_duplicate(processed, bridge, missing):
    worker, state, catalogue, writes, fail = bridge
    with worker.sessions.begin() as s:
        d = s.get(Document, processed)
        d.fields = {"summary": "Test"}
    fail["post"] = True
    worker.once()
    if missing:
        catalogue["custom_fields"].clear()
    fail["post"] = False
    retry(worker)
    worker.once()
    assert len([w for w in writes if w == ("POST", "custom_fields")]) == 1
    with worker.sessions() as s:
        j = s.scalar(select(Job).where(Job.stage == "sync:1"))
        assert j.state == ("needs_review" if missing else "succeeded")


def test_custom_field_type_mismatch(processed, bridge):
    worker, _, catalogue, writes, _ = bridge
    catalogue["custom_fields"] = [
        {"id": 5, "name": "LDI · Zusammenfassung", "data_type": "integer"}
    ]
    with worker.sessions.begin() as s:
        s.get(Document, processed).fields = {"summary": "Test"}
    worker.once()
    assert writes == []
    with worker.sessions() as s:
        assert (
            s.scalar(select(Job).where(Job.stage == "sync:1")).error
            == "NeedsReview:custom_field_type_mismatch"
        )


def test_every_public_proposal_field_is_mapped():
    from ldi.domain import Proposal
    from ldi.paperless_fields import FIELDS

    assert set(Proposal.model_fields) == set(FIELDS) | {
        "title",
        "type",
        "correspondent",
        "document_date",
        "tags",
        "domain",
        "evidence",
    }


def test_taxonomy_labels_are_exported(processed, bridge):
    worker, state, catalogue, _, _ = bridge
    data = yaml.safe_load(worker.cfg.taxonomy.read_text())
    for category in [
        "classification_domains",
        "organisations",
        "projects",
        "properties",
        "subjects",
    ]:
        data[category] = {"X": {"label": "Lesbarer " + category}}
    worker.cfg.taxonomy.write_text(yaml.safe_dump(data))
    with worker.sessions.begin() as s:
        s.get(Document, processed).fields = {
            "classification_domain": "X",
            "organisation": "X",
            "project": "X",
            "property": "X",
            "subjects": ["X"],
        }
    worker.once()
    assert len(state["custom_fields"]) == 5
    assert all(x["value"].startswith("Lesbarer ") for x in state["custom_fields"])
