import json
from pathlib import Path

import httpx
import pytest

from ldi.adapters.chat import Chat
from ldi.domain import ClaimDraft, Source, Taxonomy
from ldi.extraction import NUMERIC, merge_claims
from ldi.normalization import date_value, decimal_value


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("25,00 €", "25.00"),
        ("8.025,00 EUR", "8025.00"),
        ("1,234.56 USD", "1234.56"),
        ("4,75", "4.75"),
        ("1 234,50", "1234.50"),
        ("0,00", "0.00"),
        ("$19.99", "19.99"),
    ],
)
def test_decimal_formats(raw, expected):
    assert decimal_value(raw) == expected


@pytest.mark.parametrize("raw", ["19 %", "1,234", "1.234", "10-20", "NaN"])
def test_ambiguous_amounts_remain_unknown(raw):
    with pytest.raises(ValueError):
        decimal_value(raw)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("10.10.2026", "2026-10-10"),
        ("10. Oktober 2026", "2026-10-10"),
        ("2026-06-07", "2026-06-07"),
    ],
)
def test_date_formats(raw, expected):
    assert date_value(raw) == expected


def test_locale_amounts_merge_with_currency():
    claims = [
        {"field": k, "value": v, "source_ids": ["s"]}
        for k, v in [
            ("amount", "29,75 €"),
            ("net", "25,00 €"),
            ("tax", "4,75 €"),
            ("currency", "EUR"),
        ]
    ]
    fields, issues, _ = merge_claims(
        [(ClaimDraft(claims=claims), {"s"}, NUMERIC)], Taxonomy(Path("config/taxonomy"))
    )
    assert [fields[k] for k in ("amount", "net", "tax")] == ["29.75", "25.00", "4.75"]
    assert not issues


@pytest.mark.parametrize(
    "doc_type", ["PAYMENT_REMINDER", "SUBSCRIPTION_DOCUMENT", "BUSINESS_CORRESPONDENCE"]
)
def test_numeric_stage_is_independent_of_type_and_restores_evidence(env, doc_type):
    cfg, _ = env
    source_id = "00000000-0000-0000-0000-000000000001"
    source = Source(
        id=source_id,
        document_id="d",
        sha256="a" * 64,
        generation=1,
        page=1,
        element="table",
        text="| Gesamtbetrag      | 29,75 € |\n| ----------------- | ------- |",
    )
    stages = []

    def handler(request):
        payload = json.loads(json.loads(request.content)["messages"][1]["content"])
        payload["DATA"] = [
            {"engine": block["engine"], "page": block["page"], "id": line[0], "text": line[1]}
            for block in payload["DATA"]
            for line in block["lines"]
        ]
        stages.append(payload["stage"])
        ref = payload["DATA"][0]["id"]
        assert len(ref) < len(source_id)
        assert "      " not in payload["DATA"][0]["text"]
        values = (
            [("type", doc_type)]
            if payload["stage"] == "general"
            else [("amount", "29,75 €"), ("currency", "EUR")]
        )
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "claims": [
                                        {"field": k, "value": v, "source_ids": [ref]}
                                        for k, v in values
                                    ]
                                }
                            )
                        }
                    }
                ]
            },
        )

    result = Chat(cfg, httpx.Client(transport=httpx.MockTransport(handler))).classify(
        [source], Taxonomy(Path("config/taxonomy"))
    )
    assert stages == ["general", "numeric"]
    assert result["fields"]["amount"] == "29.75"
    assert result["fields"]["evidence"]["amount"] == [source_id]
    assert result["fields"]["received_date"] is None
    assert not result["validation_issues"]


def test_explicit_euro_symbol_supplies_currency_but_dollar_remains_ambiguous():
    taxonomy = Taxonomy(Path("config/taxonomy"))
    for raw, expected in [("25,00 €", "EUR"), ("$19.99", None)]:
        claim = ClaimDraft(claims=[{"field": "amount", "value": raw, "source_ids": ["s"]}])
        fields, _, _ = merge_claims([(claim, {"s"}, NUMERIC)], taxonomy)
        assert fields["currency"] == expected
        if expected:
            assert fields["evidence"]["currency"] == ["s"]


def test_expenses_are_extracted_with_their_own_evidence():
    claims = [
        {"field": k, "value": v, "source_ids": [k]}
        for k, v in [
            ("amount", "119 EUR"),
            ("net", "90 EUR"),
            ("tax", "19 EUR"),
            ("additional_expenses", "10 EUR"),
        ]
    ]
    fields, issues, conflicts = merge_claims(
        [(ClaimDraft(claims=claims), {c["field"] for c in claims}, NUMERIC)],
        Taxonomy(Path("config/taxonomy")),
    )
    assert fields["additional_expenses"] == "10"
    assert fields["evidence"]["additional_expenses"] == ["additional_expenses"]
    assert not issues and not conflicts


@pytest.mark.parametrize("budget", [20000, 65536])
def test_joint_model_context_preserves_conflicting_evidence(env, budget):
    cfg, _ = env
    cfg.context_tokens = budget
    sources = [
        Source(
            id=engine,
            document_id="d",
            sha256="a" * 64,
            generation=1,
            page=1,
            element="text",
            engine=engine,
            text=text,
        )
        for engine, text in [
            ("apple", "Gesamtbetrag 119 EUR"),
            ("paddle", "Gesamtbetrag 129 EUR"),
            ("docling-check", "Netto 100 EUR"),
        ]
    ]
    seen = []

    def handler(request):
        data = json.loads(json.loads(request.content)["messages"][1]["content"])
        data["DATA"] = [
            {"engine": block["engine"], "page": block["page"], "id": line[0], "text": line[1]}
            for block in data["DATA"]
            for line in block["lines"]
        ]
        seen.append(data)
        assert {item["engine"] for item in data["DATA"]} == {"apple", "paddle", "docling-check"}
        claims = (
            [{"field": "title", "value": "Rechnung", "source_ids": ["apple"]}]
            if data["stage"] == "general"
            else [
                {"field": "amount", "value": "119", "source_ids": ["apple"]},
                {"field": "amount", "value": "129", "source_ids": ["paddle"]},
                {"field": "currency", "value": "EUR", "source_ids": ["apple", "paddle"]},
                {"field": "net", "value": "100", "source_ids": ["docling-check"]},
            ]
        )
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps({"claims": claims})}}]}
        )

    proposal = Chat(cfg, httpx.Client(transport=httpx.MockTransport(handler))).classify(
        sources, Taxonomy(cfg.taxonomy)
    )
    assert [v["stage"] for v in seen] == (
        ["document"] if budget == 65536 else ["general", "numeric"]
    )
    assert proposal["conflicts"] == ["amount"]
    assert proposal["fields"]["evidence"]["amount"] == ["apple"]
    assert proposal["fields"]["evidence"]["net"] == ["docling-check"]


def test_absent_values_are_not_evidence(env):
    cfg, _ = env
    draft = ClaimDraft.model_validate(
        {
            "claims": [
                {"field": "notice_period", "value": "Nicht angegeben", "source_ids": ["s"]},
                {"field": "project", "value": "Nicht zutreffend", "source_ids": ["s"]},
                {"field": "amount", "value": "0.00 EUR", "source_ids": ["s"]},
            ]
        }
    )
    fields, issues, _ = merge_claims(
        [(draft, {"s"}, {"notice_period", "project", "amount", "currency"})], Taxonomy(cfg.taxonomy)
    )
    assert fields["evidence"] == {"amount": ["s"], "currency": ["s"]}
    assert not issues
