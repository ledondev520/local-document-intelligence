"""Stage-only OCR corpus benchmark; never label these results LLM field accuracy."""

import json
import re
import time
from pathlib import Path

from ocr_smoke import run

root = Path(__file__).resolve().parents[1]
truth = json.loads((root / "tests/fixtures/ground-truth.json").read_text())
results = []
t = time.monotonic()
for row in truth:
    result = run(root / "tests/fixtures" / row["file"])
    normalized = re.sub(r"\s+", " ", result["synthetic_text"])
    expected = {
        k: row[k] for k in ("invoice_number", "document_date", "amount") if row[k] is not None
    }
    matches = {k: v in normalized for k, v in expected.items()}
    results.append(
        {
            "file": row["file"],
            "kind": row["kind"],
            "problematic": row["problematic"],
            "matches": matches,
            "seconds": result["seconds"],
            "cells": result["cells"],
        }
    )
clean = [r for r in results if not r["problematic"]]
correct = sum(sum(r["matches"].values()) for r in clean)
total = sum(len(r["matches"]) for r in clean)
print(
    json.dumps(
        {
            "scope": "Native Docling OCR stage, first PDF page only; substring presence, NOT end-to-end LLM field accuracy",
            "documents": len(results),
            "clean_documents": len(clean),
            "correct": correct,
            "denominator": total,
            "seconds": round(time.monotonic() - t, 3),
            "results": results,
        },
        indent=2,
    )
)
