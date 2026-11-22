"""Serial real OCR + production classifier on synthetic first pages; no model administration."""

import json
import time
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from ocr_smoke import run
from pydantic import SecretStr

from ldi.adapters.chat import Chat
from ldi.config import Settings
from ldi.domain import Source, Taxonomy
from ldi.intake import digest
from ldi.jobs import NeedsReview

root = Path(__file__).resolve().parents[1]
cfg = Settings(
    database_url=SecretStr("sqlite://"),
    data_root=Path("/private/tmp/ldi-classification-benchmark"),
    inbox=Path("/private/tmp/ldi-classification-benchmark/inbox"),
    taxonomy=root / "config/taxonomy.example.yaml",
)
truth = json.loads((root / "tests/fixtures/ground-truth.json").read_text())
chat = Chat(cfg)
results = []
started = time.monotonic()
for row in truth:
    path = root / "tests/fixtures" / row["file"]
    ocr = run(path)
    result = {"file": row["file"], "problematic": row["problematic"], "review_required": True}
    t = time.monotonic()
    try:
        if not ocr["synthetic_text"].strip():
            result["state"] = "empty_extraction_review"
        else:
            sha = digest(path)
            docid = str(uuid5(NAMESPACE_URL, sha))
            source = Source(
                id=str(uuid5(NAMESPACE_URL, sha + ":page1")),
                document_id=docid,
                sha256=sha,
                generation=1,
                page=1,
                element="ocr-stage/page/1",
                text=ocr["synthetic_text"],
            )
            proposal = chat.classify([source], Taxonomy(cfg.taxonomy))
            result["state"] = "validated_proposal"
            result["fields"] = proposal["fields"]
            expected = {key: row[key] for key in ("invoice_number", "document_date", "amount")}
            matches = {}
            for key, value in expected.items():
                actual = proposal["fields"].get(key)
                matches[key] = (
                    (Decimal(actual) == Decimal(value))
                    if key == "amount" and actual is not None
                    else actual == value
                )
            result["matches"] = matches
            result["source_ids_valid"] = all(
                set(ids) <= {source.id} for ids in proposal["fields"]["evidence"].values()
            )
    except Exception as error:
        result["state"] = "review_" + type(error).__name__
        if isinstance(error, NeedsReview):
            result["reason"] = str(error)
    result["seconds"] = round(time.monotonic() - t, 3)
    results.append(result)
    summary = {
        "scope": "Real OcrMac first-page stage + production Chat.classify, no layout/table pipeline; all cases require human review",
        "model": cfg.chat_model,
        "temperature": 0,
        "prompt_version": "classification-3",
        "max_tokens": cfg.response_tokens,
        "processed": len(results),
        "seconds": round(time.monotonic() - started, 3),
        "results": results,
    }
    (root / "docs/probes/classification-corpus.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False)
    )
    print(row["file"], result["state"], result["seconds"], flush=True)
