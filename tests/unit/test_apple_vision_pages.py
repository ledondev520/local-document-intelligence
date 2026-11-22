"""Synthetische Tests: Seiten ohne Text dürfen erkannte Seiten nicht verwerfen."""

import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PIL import Image

from ldi.adapters.apple_vision import convert
from ldi.jobs import NeedsReview


def test_no_text_page_preserves_recognized_page(monkeypatch):
    pypdfium2 = SimpleNamespace(PdfDocument=None)
    ocrmac = SimpleNamespace(ocrmac=SimpleNamespace(OCR=None))
    monkeypatch.setitem(sys.modules, "pypdfium2", pypdfium2)
    monkeypatch.setitem(sys.modules, "ocrmac", ocrmac)
    monkeypatch.setitem(sys.modules, "ocrmac.ocrmac", ocrmac.ocrmac)

    image = Image.new("RGB", (20, 20), "white")
    pdf = MagicMock()
    pdf.__len__.return_value = 2
    pdf.__getitem__.return_value.get_size.return_value = (20, 20)
    pdf.__getitem__.return_value.render.return_value.to_pil.return_value = image
    monkeypatch.setattr(pypdfium2, "PdfDocument", lambda _: pdf)
    replies = iter([[("Synthetischer Text", 1.0, (0, 0, 1, 1))], []])
    monkeypatch.setattr(
        ocrmac.ocrmac, "OCR", lambda *a, **k: SimpleNamespace(recognize=lambda: next(replies))
    )
    result = convert("unused", "doc", "sha", 1, ["de-DE"])
    assert len(result.sources) == 1
    assert result.sources[0].page == 1
    assert result.docling["pages"][1] == {"page": 2, "lines": [], "status": "no_text"}
    assert "Seite 2" in result.markdown


def test_all_pages_without_text_still_fail(monkeypatch):
    pypdfium2 = SimpleNamespace(PdfDocument=None)
    ocrmac = SimpleNamespace(ocrmac=SimpleNamespace(OCR=None))
    monkeypatch.setitem(sys.modules, "pypdfium2", pypdfium2)
    monkeypatch.setitem(sys.modules, "ocrmac", ocrmac)
    monkeypatch.setitem(sys.modules, "ocrmac.ocrmac", ocrmac.ocrmac)

    pdf = MagicMock()
    pdf.__len__.return_value = 1
    pdf.__getitem__.return_value.get_size.return_value = (20, 20)
    pdf.__getitem__.return_value.render.return_value.to_pil.return_value = Image.new(
        "RGB", (20, 20), "white"
    )
    monkeypatch.setattr(pypdfium2, "PdfDocument", lambda _: pdf)
    monkeypatch.setattr(ocrmac.ocrmac, "OCR", lambda *a, **k: SimpleNamespace(recognize=lambda: []))
    with pytest.raises(NeedsReview, match="empty_extraction"):
        convert("unused", "doc", "sha", 1, ["de-DE"])
