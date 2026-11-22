"""Eindeutige Zahlen- und Datumsformate ohne geratene Trennzeichen normalisieren."""

from __future__ import annotations

import re
from datetime import date


def decimal_value(value: str) -> str:
    text = re.sub(r"(?i)(?:EUR|USD|CHF|GBP|€|US\$|\$|£)", "", value).strip()
    text = text.replace("\u00a0", " ").replace("\u202f", " ")
    if re.fullmatch(r"[+-]?\d{1,3}(?:[ \']\d{3})+(?:[.,]\d{1,2})?", text):
        text = text.replace(" ", "").replace("'", "")
    if re.fullmatch(r"[+-]?\d{1,3}(?:\.\d{3})+,\d{1,2}", text):
        return text.replace(".", "").replace(",", ".")
    if re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+\.\d{1,2}", text):
        return text.replace(",", "")
    if re.fullmatch(r"[+-]?\d+,\d{1,2}", text):
        return text.replace(",", ".")
    if re.fullmatch(r"[+-]?\d+(?:\.\d{1,2})?", text):
        return text
    raise ValueError("Mehrdeutiger Betrag")


def date_value(value: str) -> str:
    text = value.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return date.fromisoformat(text).isoformat()
    match = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", text)
    if match:
        day, month, year = map(int, match.groups())
        return date(year, month, day).isoformat()
    months = dict(
        zip(
            "januar februar märz april mai juni juli august september oktober november dezember".split(),
            range(1, 13),
        )
    )
    months.update(
        dict(
            zip(
                "january february march april may june july august september october november december".split(),
                range(1, 13),
            )
        )
    )
    match = re.fullmatch(r"(\d{1,2})\.?\s+([A-Za-zäÄ]+)\s+(\d{4})", text)
    if match and match[2].lower() in months:
        return date(int(match[3]), months[match[2].lower()], int(match[1])).isoformat()
    raise ValueError("Mehrdeutiges Datum")
