"""Real Docling OcrMacModel stage without layout/table model downloads."""

import json
import sys
import time
from pathlib import Path


def run(path):
    if sys.platform != "darwin":
        return {"skipped": "macOS required"}
    from docling.backend.pypdfium2_backend import PyPdfiumDocumentBackend
    from docling.datamodel.base_models import InputFormat, Page
    from docling.datamodel.document import ConversionResult, InputDocument
    from docling.datamodel.pipeline_options import AcceleratorOptions, OcrMacOptions
    from docling.models.ocr_mac_model import OcrMacModel

    t = time.monotonic()
    doc = InputDocument(Path(path), InputFormat.PDF, PyPdfiumDocumentBackend)
    conversion = ConversionResult(input=doc)
    page = Page(page_no=0)
    page._backend = doc._backend.load_page(0)
    page.size = page._backend.get_size()
    model = OcrMacModel(
        True,
        None,
        OcrMacOptions(lang=["de-DE", "en-US"], force_full_page_ocr=True),
        AcceleratorOptions(),
    )
    result = list(model(conversion, [page]))
    text = " ".join(cell.text for cell in result[0].cells)
    doc._backend.unload()
    return {
        "adapter": "Docling OcrMacModel",
        "languages": ["de-DE", "en-US"],
        "seconds": round(time.monotonic() - t, 3),
        "cells": len(result[0].cells),
        "contains_invoice": "Invoice" in text,
        "contains_number": "LDI-003" in text,
        "synthetic_text": text,
    }


if __name__ == "__main__":
    print(json.dumps(run(Path(__file__).resolve().parents[1] / "tests/fixtures/03-scan.pdf")))
