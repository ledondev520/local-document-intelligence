from types import SimpleNamespace

from ldi.grounding import ground, review_issues, supports


def test_strict_evidence():
    assert supports("amount", "1234.56", "Gesamt 1.234,56 €")
    assert not supports("tax", "19", "USt 19 %")
    assert supports("document_date", "2026-03-04", "04.03.2026")
    assert not supports("invoice_number", "B123", "B1234")
    claim = SimpleNamespace(field="amount", value="22.34", source_ids=["ref:1"])
    rows = [dict(id="ref:1", text="12,34 €"), dict(id="ref:2", text="22,34 €")]
    assert ground(claim, rows, {"ref:2": "valid"}) == ["valid"]
    assert ground(claim, rows + rows, {}) == ["unknown:unverified"]


def test_repeated_warnings():
    issue = dict(field="amount", code="unsupported_claim")
    assert review_issues([issue] * 10, {}) == [issue]
    assert review_issues([issue] * 10, {"evidence": {"amount": ["valid"]}}) == []
