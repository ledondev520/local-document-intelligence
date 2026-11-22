"""Unabhängige OCR-Spuren; Unterschiede sind Hinweise, keine automatische Wahrheit."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from html import unescape
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from ldi.domain import Extraction
from ldi.jobs import NeedsReview


def tagged(extraction, engine, doc):
    sources = []
    for source in extraction.sources:
        if (source.document_id, source.sha256, source.generation) != (
            doc.id,
            doc.sha256,
            doc.generation,
        ):
            raise NeedsReview("ocr_provenance_mismatch")
        sources.append(
            source.model_copy(
                update={
                    "id": str(uuid5(NAMESPACE_URL, f"{engine}:{source.id}")),
                    "engine": engine,
                }
            )
        )
    if not sources or not any(s.text.strip() for s in sources):
        raise NeedsReview("empty_extraction")
    return extraction.model_copy(update={"sources": sources})


def plain(text):
    return unescape(re.sub(r"<[^>]*>", " ", text))


def numeric_tokens(text):
    # Dates and amounts are compared as whole tokens; never as substrings of IBANs.
    tokens = re.findall(r"(?<![\w])\d+(?:[.,/-]\d+)*(?![\w])", plain(text))
    result = set()
    for token in tokens:
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2}", token):
            token = token.replace(".", "").replace(",", ".")
        result.add(token)
    return result


def compare(primary, secondary):
    pages = sorted({s.page for s in primary.sources + secondary.sources})
    differences = []
    for page in pages:
        a = numeric_tokens(" ".join(s.text for s in primary.sources if s.page == page))
        b = numeric_tokens(" ".join(s.text for s in secondary.sources if s.page == page))
        if a != b:
            differences.append(
                {"page": page, "apple_only": sorted(a - b), "paddle_only": sorted(b - a)}
            )
    return {
        "status": "completed",
        "differences": differences,
        "note": "Zahlenvergleich je Seite; keine Bestätigung der Feldzuordnung oder Vollständigkeit.",
    }


class ProductionExtractor:
    def __init__(self, cfg, primary=None, secondary=None):
        self.cfg, self.primary, self.secondary = cfg, primary, secondary

    def extract(self, path, doc, output):
        from ldi.adapters.docling import DoclingAdapter

        if self.cfg.extraction_mode == "docling":
            return DoclingAdapter(self.cfg).extract(path, doc, output)
        from ldi.adapters.apple_vision import AppleVisionAdapter
        from ldi.adapters.paddle import PaddleAdapter
        from ldi.adapters.paddle_mlx import PaddleMLXAdapter

        adapter: Any
        if self.cfg.extraction_mode in {"apple_direct", "paddle"}:
            if self.cfg.extraction_mode == "apple_direct":
                adapter, engine = AppleVisionAdapter(self.cfg), "apple"
            else:
                adapter = PaddleMLXAdapter(self.cfg) if self.cfg.paddle_backend == "mlx" else PaddleAdapter(self.cfg)
                engine = "paddle"
            result = tagged(adapter.extract(path, doc, output), engine, doc)
            return result.model_copy(update={"views": {engine: result.markdown}})
        a = tagged(
            (self.primary or AppleVisionAdapter(self.cfg)).extract(
                path, doc, output.with_name("apple.json")
            ),
            "apple",
            doc,
        )
        # Deliberately exclude generative image OCR (barcodes/logos). Apple retains its text.
        cfg = self.cfg.model_copy(update={"paddle_image_ocr": False})
        secondary = self.secondary or (
            PaddleMLXAdapter(cfg) if cfg.paddle_backend == "mlx" else PaddleAdapter(cfg)
        )
        try:
            b = tagged(secondary.extract(path, doc, output.with_name("paddle.json")), "paddle", doc)
        except Exception as exc:
            # No exception text/document content in public status. Apple survives a failed cross-check.
            return a.model_copy(
                update={
                    "views": {"apple": a.markdown},
                    "docling": {
                        "engine": "apple_paddle",
                        "apple": a.docling,
                        "ocr_comparison": {
                            "status": "incomplete",
                            "error": str(exc)
                            if isinstance(exc, NeedsReview)
                            and str(exc)
                            in {
                                "paddle_block_timeout",
                                "paddle_repetition_loop",
                                "paddle_output_truncated",
                                "paddle_empty_page",
                                "paddle_models_missing",
                                "paddle_mlx_start_failed",
                                "paddle_failed_or_incomplete",
                                "paddle_invalid_sources",
                                "paddle_cancelled",
                            }
                            else type(exc).__name__,
                            "differences": [],
                        },
                    },
                }
            )
        return Extraction(
            sources=a.sources + b.sources,
            views={"apple": a.markdown, "paddle": b.markdown},
            markdown="## Apple Vision · Hauptquelle\n\n"
            + a.markdown
            + "\n\n## Paddle · Gegenprüfung\n\n"
            + b.markdown,
            docling={
                "engine": "apple_paddle",
                "apple": a.docling,
                "paddle": b.docling,
                "ocr_comparison": compare(a, b),
            },
        )


def same_value(key, left, right):
    if key in {"amount", "net", "tax"} and left is not None and right is not None:
        try:
            return Decimal(str(left)) == Decimal(str(right))
        except InvalidOperation:
            return False
    if key in {"tags", "subjects"}:
        return set(left or []) == set(right or [])
    return left == right


def classify_compared(chat, extraction, taxonomy):
    """Getrennte Metadatenvorschläge verhindern eine stille Vermischung der Lesarten."""
    apple = [s for s in extraction.sources if s.engine == "apple"]
    paddle = [s for s in extraction.sources if s.engine == "paddle"]
    primary = chat.classify(apple or extraction.sources, taxonomy)
    primary["ocr_comparison"] = extraction.docling.get("ocr_comparison")
    apple_meta = extraction.docling.get("apple", extraction.docling)
    primary["ocr_pages_without_text"] = [
        page["page"] for page in apple_meta.get("pages", []) if page.get("status") == "no_text"
    ]
    if not apple or not paddle:
        return primary
    try:
        secondary = chat.classify(paddle, taxonomy)
    except Exception as exc:
        primary["ocr_field_check"] = {"status": "incomplete", "error": type(exc).__name__}
        return primary
    secondary_complete = secondary.get("coverage", {}).get("complete", False)
    primary["ocr_field_check"] = {
        "status": "completed" if secondary_complete else "incomplete",
        "secondary": secondary,
    }
    fields, alternatives = primary.get("fields", {}), secondary.get("fields", {})
    differences = [
        key
        for key in sorted(set(fields) | set(alternatives))
        if key != "evidence" and not same_value(key, fields.get(key), alternatives.get(key))
    ]
    primary["ocr_field_check"]["differences"] = differences
    # Free prose differs naturally. Structured discrepancies must be explicitly reviewed.
    primary["conflicts"] = sorted(
        set(primary.get("conflicts", [])) | (set(differences) - {"title", "summary"})
    )
    return primary
