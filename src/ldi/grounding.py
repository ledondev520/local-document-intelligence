"""Belegabgleich ausschließlich innerhalb des übergebenen OCR-Abschnitts."""

import re
from decimal import Decimal

from ldi.normalization import date_value, decimal_value

MONEY = {"amount", "tax", "net", "additional_expenses"}
DATES = re.compile(
    r"\b(?:\d{4}-\d\d-\d\d|\d{1,2}\.\d{1,2}\.\d{4}|\d{1,2}\.?\s+[a-zA-ZäÄ]+\s+\d{4})\b"
)
NUMBERS = re.compile(r"(?<![\w.,])[-+]?\d+(?:[.,]\d+)*(?![\w.,]|\s*%)")


def supports(key, value, text):
    if key in MONEY:
        for token in NUMBERS.findall(text):
            try:
                if Decimal(decimal_value(token)) == Decimal(decimal_value(value)):
                    return True
            except ValueError:
                continue
        return False
    if key.endswith("_date") or key in {"contract_start", "contract_end"}:
        for token in DATES.findall(text):
            try:
                if date_value(token) == date_value(value):
                    return True
            except ValueError:
                continue
        return False
    return bool(re.search(r"(?<!\w)" + re.escape(value.strip()) + r"(?!\w)", text, re.I))


def ground(claim, group, references):
    rows = {r["id"]: r for r in group}
    key = claim.field
    strict = (
        key in MONEY
        or key.endswith("_date")
        or key
        in {"contract_start", "contract_end", "invoice_number", "customer_number", "order_number"}
    )
    valid = []
    for ref in claim.source_ids:
        if ref not in rows:
            match = re.fullmatch(
                r"(apple|paddle|docling-check)[:_](?:(\d+)[:_])?(?:ref:)?(\d+)", ref
            )
            if not match:
                continue
            ref = "ref:" + match[3]
            row = rows.get(ref)
            if not row or row["engine"] != match[1] or (match[2] and str(row["page"]) != match[2]):
                continue
            if not strict and not supports(key, claim.value, row["text"]):
                continue
        if not strict or supports(key, claim.value, rows[ref]["text"]):
            valid.append(references[ref])
    if not valid and (strict or key in {"sender_name", "recipient_name"}):
        matches = [r for r in group if supports(key, claim.value, r["text"])]
        if len(matches) == 1 and (
            key not in MONEY or re.search(r"\d[.,]\d\d\b", matches[0]["text"])
        ):
            valid = [references[matches[0]["id"]]]
    return list(dict.fromkeys(valid)) or ["unknown:unverified"]


def review_issues(issues, fields):
    grouped = {}
    for issue in issues:
        key = issue["field"]
        if issue["code"] == "unsupported_claim" and fields.get("evidence", {}).get(key):
            continue
        if key not in grouped or issue["code"] == "inconsistent_amounts":
            grouped[key] = issue
    return list(grouped.values())
