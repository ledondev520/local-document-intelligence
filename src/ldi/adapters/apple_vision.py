"""Direkte Apple-Vision-Textquelle ohne Docling für Produktion und OCR-Labor."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from contextlib import closing
from html import escape
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from ldi.domain import Extraction, Source
from ldi.jobs import NeedsReview


def availability():
    ready = sys.platform == "darwin" and importlib.util.find_spec("ocrmac") is not None
    return {
        "ready": ready,
        "message": (
            "Apple Vision direkt: 216 dpi, ohne Docling und ohne Tabellenrekonstruktion."
            if ready
            else "Apple Vision direkt benötigt macOS und die installierte ocrmac-Laufzeit."
        ),
    }


def source_from_line(doc, page, index, text, box):
    # Vision liefert normierte Koordinaten mit Ursprung links unten.
    x, y, width, height = box
    element = f"apple-vision/page/{page}/line/{index}"
    return Source(
        id=str(uuid5(NAMESPACE_URL, f"{doc.id}:{doc.generation}:{element}")),
        document_id=doc.id,
        sha256=doc.sha256,
        generation=doc.generation,
        page=page,
        element=element,
        text=text,
        bbox={
            "l": x,
            "t": 1 - y - height,
            "r": x + width,
            "b": 1 - y,
            "coord_origin": "TOPLEFT",
            "unit": "normalized",
        },
    )


def convert(path, document_id, sha256, generation, languages):
    from types import SimpleNamespace

    import pypdfium2 as pdfium
    from ocrmac.ocrmac import OCR

    doc = SimpleNamespace(id=document_id, sha256=sha256, generation=generation)
    sources, markdown, pages = [], [], []
    with closing(pdfium.PdfDocument(path)) as pdf:
        for number in range(len(pdf)):
            with closing(pdf[number]) as page:
                with closing(page.render(scale=min(3, 4096 / max(page.get_size())))) as bitmap:
                    image = bitmap.to_pil().convert("RGB")
                    try:
                        lines = OCR(
                            image, recognition_level="accurate", language_preference=languages
                        ).recognize()
                    finally:
                        image.close()
            items, records = [], []
            for index, (text, confidence, box) in enumerate(lines):
                if not text.strip():
                    continue
                source = source_from_line(doc, number + 1, index, text, box)
                items.append(source)
                records.append({"source_id": source.id, "confidence": confidence})
            if not items:
                # Eine Rückseite ohne Text darf erkannte Vorderseiten nicht verwerfen.
                # Keine automatische Behauptung „leer“: im Review am Original prüfen.
                pages.append({"page": number + 1, "lines": [], "status": "no_text"})
                markdown.append(f"## Seite {number + 1}\n\nKein Text erkannt; Original prüfen.")
                continue
            sources.extend(items)
            # Kein Markdown-Interpretieren von erkannten Sonderzeichen oder Roh-HTML.
            markdown.append(
                f"## Seite {number + 1}\n\n<pre>"
                + escape("\n".join(s.text for s in items))
                + "</pre>"
            )
            pages.append({"page": number + 1, "lines": records})
    if not sources:
        raise NeedsReview("empty_extraction")
    return Extraction(
        sources=sources,
        markdown="\n\n".join(markdown),
        docling={"engine": "apple-vision-direct", "pages": pages},
    )


class AppleVisionAdapter:
    def __init__(self, cfg):
        self.cfg = cfg

    def extract(self, path, doc, output):
        if self.cfg.apple_ocr_url:
            from ldi.apple_ocr import remote_extract

            return remote_extract(self.cfg, path, doc, mode="direct")
        if not availability()["ready"]:
            raise NeedsReview("apple_vision_unavailable")
        payload = dict(
            path=str(path),
            document_id=doc.id,
            sha256=doc.sha256,
            generation=doc.generation,
            languages=self.cfg.languages,
            lock=str(self.cfg.data_root / "ocr.lock"),
            timeout=self.cfg.process_timeout,
        )
        result = subprocess.run(
            [sys.executable, "-m", "ldi.adapters.apple_vision", str(output)],
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            timeout=self.cfg.process_timeout,
        )
        if result.returncode:
            if result.returncode == 2 and output.is_file():
                reason = json.loads(output.read_text()).get("reason")
                if reason == "empty_extraction":
                    raise NeedsReview(reason)
            raise NeedsReview("apple_vision_failed")
        extraction = Extraction.model_validate_json(output.read_text())
        if not extraction.sources or any(
            s.document_id != doc.id or s.sha256 != doc.sha256 or s.generation != doc.generation
            for s in extraction.sources
        ):
            raise NeedsReview("apple_vision_invalid_sources")
        return extraction


if __name__ == "__main__":
    import resource

    from filelock import FileLock

    from ldi.intake import atomic_write

    try:
        payload = json.load(sys.stdin)
        lock, timeout = payload.pop("lock"), payload.pop("timeout")
        budget = timeout * max(1, os.cpu_count() or 1)
        resource.setrlimit(resource.RLIMIT_CPU, (budget, budget + 5))
        resource.setrlimit(resource.RLIMIT_FSIZE, (256 * 1024 * 1024, 256 * 1024 * 1024))
        with FileLock(lock, timeout=timeout):
            result = convert(**payload)
        atomic_write(Path(sys.argv[1]), result.model_dump_json().encode())
    except NeedsReview as error:
        if str(error) == "empty_extraction":
            atomic_write(Path(sys.argv[1]), json.dumps({"reason": str(error)}).encode())
            sys.exit(2)
        sys.exit(1)
    except Exception:
        sys.exit(1)
