import json
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select

from ldi.adapters.chat import Chat
from ldi.db import Document
from ldi.domain import ClaimDraft, Proposal, Source, Taxonomy
from ldi.extraction import CONTRACT, INVOICE, UNIVERSAL, field_schema, merge_claims
from ldi.jobs import NeedsReview
from ldi.service import Forbidden, Service


def test_registry_aliases_and_fingerprint(tmp_path):
    (tmp_path / "organisations.yaml").write_text(
        "EXAMPLE:\n  labels: {de: Beispiel GmbH, en: Example Ltd}\n  aliases: [Beispielbetrieb]\n"
    )
    taxonomy = Taxonomy(tmp_path)
    assert taxonomy.resolve("organisations", "  BEISPIELBETRIEB ") == "EXAMPLE"
    assert taxonomy.resolve("organisations", "New firm") is None
    old = taxonomy.fingerprint()
    (tmp_path / "subjects.yaml").write_text("ACCOUNTING: {label: Buchhaltung}\n")
    assert old != Taxonomy(tmp_path).fingerprint()
    (tmp_path / "organisations.yaml").write_text("A: {label: Gleich}\nB: {label: Gleich}\n")
    with pytest.raises(ValueError, match="Mehrdeutiger"):
        Taxonomy(tmp_path)


def test_catalogue_and_legacy_compatibility():
    registry = Taxonomy(Path("config/taxonomy"))
    assert registry.resolve("types", "Eingangsrechnung") == "INVOICE_IN"
    assert registry.resolve("classification_domains", "Privat") == "PERSONAL"
    assert (
        Proposal.model_validate({"title": "Bisheriger Titel"}).classification_domain == "UNASSIGNED"
    )
    assert "contract_end" in field_schema(CONTRACT)["properties"]
    assert "invoice_number" in field_schema(INVOICE)["properties"]


def claim(field, value, source="s"):
    return {"field": field, "value": value, "source_ids": [source]}


def test_bad_field_does_not_destroy_good_fields():
    draft = ClaimDraft(
        claims=[
            claim("title", "Rechnung"),
            claim("document_date", "not a date"),
            claim("organisation", "Unknown Company"),
            claim("amount", "10.00"),
            claim("currency", "EUR"),
            claim("summary", "Unsupported", "invented"),
        ]
    )
    fields, issues, conflicts = merge_claims(
        [(draft, {"s"}, UNIVERSAL | INVOICE)], Taxonomy(Path("config/taxonomy"))
    )
    assert fields["title"] == "Rechnung" and fields["amount"] == "10.00"
    assert fields["document_date"] is None and fields["summary"] is None
    assert fields["organisation"] is None
    assert {x["code"] for x in issues} == {
        "invalid_field_value",
        "unknown_catalogue_value",
        "unsupported_claim",
    }
    assert not conflicts


def test_split_currency_validates_after_merge():
    batches = [
        (ClaimDraft(claims=[claim("amount", "10.00")]), {"s"}, INVOICE),
        (ClaimDraft(claims=[claim("currency", "EUR")]), {"s"}, INVOICE),
    ]
    fields, issues, _ = merge_claims(batches, Taxonomy(Path("config/taxonomy")))
    assert fields["amount"] == "10.00" and not issues
    batches.append((ClaimDraft(claims=[claim("net", "20"), claim("tax", "3")]), {"s"}, INVOICE))
    _, issues, _ = merge_claims(batches, Taxonomy(Path("config/taxonomy")))
    assert issues[0]["code"] == "inconsistent_amounts"


def test_factual_domain_never_changes_acl(env, processed, principal):
    cfg, sessions = env
    cfg.taxonomy = Path("config/taxonomy")
    service = Service(cfg, sessions, None)
    evidence = service.sources(processed, principal)[0]["id"]
    fields = {
        "title": "Manuell",
        "classification_domain": "BUSINESS",
        "evidence": {"title": [evidence], "classification_domain": [evidence]},
    }
    service.review(processed, principal, 0, "correct", "synthetic test", fields)
    with sessions() as s:
        d = s.get(Document, processed)
        assert d.domain == "unclassified"
        assert d.fields["classification_domain"] == "BUSINESS"
    unauthorized = principal.model_copy(update={"domains": {"BUSINESS"}})
    with sessions() as s, pytest.raises(Forbidden):
        service.authorized(s, processed, unauthorized)
    service.reindex(principal, processed)
    with sessions() as s:
        assert s.scalar(select(Document)).fields["title"] == "Manuell"


def test_invalid_proposal_cannot_be_accepted(env, processed, principal):
    cfg, sessions = env
    with sessions.begin() as s:
        d = s.get(Document, processed)
        d.proposal = {**d.proposal, "validation_issues": [{"code": "invalid_field_value"}]}
    with pytest.raises(NeedsReview, match="validation_requires_correction"):
        Service(cfg, sessions, None).review(processed, principal, 0, "accept", "test")


def test_contract_routing_and_exact_budget(env):
    cfg, _ = env
    cfg.taxonomy = Path("config/taxonomy")
    captured = []

    def handler(request):
        body = json.loads(request.content)
        payload = json.loads(body["messages"][1]["content"])
        payload["DATA"] = [
            {"engine": block["engine"], "page": block["page"], "id": line[0], "text": line[1]}
            for block in payload["DATA"]
            for line in block["lines"]
        ]
        captured.append(payload)
        assert (
            sum(len(message["content"].encode()) for message in body["messages"])
            + len(
                json.dumps(
                    body["response_format"]["json_schema"]["schema"],
                    ensure_ascii=False,
                    separators=(",", ":"),
                ).encode()
            )
            + cfg.response_tokens
            + 512
            <= cfg.context_tokens
        )
        claims = (
            [claim("type", "CONTRACT"), claim("title", "Dienstleistungsvertrag")]
            if payload["stage"] == "general"
            else [claim("contract_end", "2027-12-31")]
            if payload["stage"] == "contract"
            else []
        )
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps({"claims": claims})}}]}
        )

    source = Source(
        id="s",
        document_id="doc",
        sha256="a" * 64,
        generation=1,
        page=1,
        element="text",
        text="Vertrag bis 31.12.2027. " * 200,
    )
    result = Chat(cfg, httpx.Client(transport=httpx.MockTransport(handler))).classify(
        [source], Taxonomy(cfg.taxonomy)
    )
    assert result["profile"] == "contract"
    assert result["fields"]["contract_end"] == "2027-12-31"
    assert not result["validation_issues"]
    for stage in ("general", "numeric", "contract"):
        assert (
            "".join(
                item["text"]
                for payload in captured
                if payload["stage"] == stage
                for item in payload["DATA"]
            )
            == source.text
        )


def test_migration_retains_private_catalogue_and_refuses_overwrite(tmp_path):
    import yaml

    from scripts.migrate_taxonomy import migrate

    source = tmp_path / "old.yaml"
    data = yaml.safe_load(Path("config/taxonomy.example.yaml").read_text())
    data["correspondents"] = {"EXAMPLE": {"label": "Beispiel", "aliases": ["Example"]}}
    source.write_text(yaml.safe_dump(data))
    destination = tmp_path / "registry"
    migrate(source, destination)
    result = Taxonomy(destination)
    assert result.resolve("correspondents", "Example") == "EXAMPLE"
    assert result.resolve("types", "contract") == "contract"
    assert result.resolve("types", "Vertrag") == "CONTRACT"
    assert (destination / "legacy-source.yaml").exists()
    with pytest.raises(FileExistsError):
        migrate(source, destination)


def test_invoice_direction_requires_own_organisation():
    draft = ClaimDraft(claims=[claim("type", "INVOICE_OUT"), claim("title", "Rechnung")])
    fields, issues, _ = merge_claims([(draft, {"s"}, UNIVERSAL)], Taxonomy(Path("config/taxonomy")))
    assert fields["type"] == "invoice"
    assert issues[0]["code"] == "invoice_direction_unknown"


def test_specialist_failure_preserves_general_metadata(env):
    cfg, _ = env

    def handler(request):
        payload = json.loads(json.loads(request.content)["messages"][1]["content"])
        payload["DATA"] = [
            {"engine": block["engine"], "page": block["page"], "id": line[0], "text": line[1]}
            for block in payload["DATA"]
            for line in block["lines"]
        ]
        content = (
            json.dumps({"claims": [claim("type", "contract"), claim("title", "Vertrag")]})
            if payload["stage"] == "general"
            else "invalid json"
        )
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    source = Source(
        id="s",
        document_id="doc",
        sha256="a" * 64,
        generation=1,
        page=1,
        element="text",
        text="Vertrag",
    )
    result = Chat(cfg, httpx.Client(transport=httpx.MockTransport(handler))).classify(
        [source], Taxonomy(cfg.taxonomy)
    )
    assert result["fields"]["title"] == "Vertrag"
    assert not result["coverage"]["complete"]
    assert result["validation_issues"][0]["code"] == "incomplete_extraction"


def test_contract_start_is_not_silently_document_date():
    draft = ClaimDraft(
        claims=[claim("document_date", "2026-11-01"), claim("contract_start", "2026-11-01")]
    )
    fields, issues, _ = merge_claims(
        [(draft, {"s"}, UNIVERSAL | CONTRACT)], Taxonomy(Path("config/taxonomy"))
    )
    assert fields["document_date"] is None
    assert fields["contract_start"] == "2026-11-01"
    assert issues[0]["code"] == "document_date_may_be_start"


def test_large_private_catalogue_selects_only_document_matches(env, tmp_path):
    import yaml

    cfg, _ = env
    registry = tmp_path / "registry"
    registry.mkdir()
    entries = {f"ORG_{i}": {"label": f"Unrelated company {i}"} for i in range(500)}
    entries["MATCH"] = {"label": "Example organisation", "aliases": ["ExampleAlias"]}
    (registry / "organisations.yaml").write_text(yaml.safe_dump(entries))
    seen = []

    def handler(request):
        payload = json.loads(json.loads(request.content)["messages"][1]["content"])
        payload["DATA"] = [
            {"engine": block["engine"], "page": block["page"], "id": line[0], "text": line[1]}
            for block in payload["DATA"]
            for line in block["lines"]
        ]
        seen.append(payload)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "claims": [
                                        claim("organisation", "MATCH"),
                                        claim("title", "Example"),
                                    ]
                                }
                            )
                        }
                    }
                ]
            },
        )

    source = Source(
        id="s",
        document_id="d",
        sha256="a" * 64,
        generation=1,
        page=1,
        element="text",
        text="ExampleAlias invoice",
    )
    result = Chat(cfg, httpx.Client(transport=httpx.MockTransport(handler))).classify(
        [source], Taxonomy(registry)
    )
    assert seen[0]["taxonomy"]["organisations"] == {"MATCH": "Example organisation"}
    assert result["fields"]["organisation"] == "MATCH"
