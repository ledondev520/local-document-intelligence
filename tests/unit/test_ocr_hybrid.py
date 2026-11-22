import re

import pytest
from fastapi.testclient import TestClient

from ldi.domain import Extraction, Source
from ldi.jobs import NeedsReview
from ldi.ocr_hybrid import combine
from ldi.ocr_ui import create_ocr_app


def source(id, text, box, element="apple/line", page=1):
    return Source(
        id=id,
        document_id="synthetic",
        sha256="a" * 64,
        generation=1,
        page=page,
        element=element,
        text=text,
        bbox=box,
    )


def box(left, t, r, b):
    return dict(l=left, t=t, r=r, b=b, unit="normalized", coord_origin="TOPLEFT")


def samples():
    lines = [
        source("a", "Gesamtbetrag", box(0.1, 0.4, 0.5, 0.43)),
        source("b", "123,45 €", box(0.7, 0.4, 0.9, 0.43)),
        source("c", "Zusatz außerhalb", box(0.1, 0.8, 0.5, 0.83)),
    ]
    table = source(
        "p",
        "<table><tr><td>Gesamtbetrag</td><td>128,45 €</td></tr></table>",
        dict(
            l=50,
            t=300,
            r=950,
            b=600,
            unit="pixel",
            page_width=1000,
            page_height=1000,
            coord_origin="TOPLEFT",
        ),
        "paddle/page/1/block/0/table",
    )
    return Extraction(sources=lines, markdown="", docling={}), Extraction(
        sources=[table], markdown="", docling={}
    )


def test_hybrid_replaces_text_preserves_unmatched_and_flags_conflict():
    a, p = samples()
    r = combine(a, p)
    assert r.sources == a.sources
    assert "123,45 €</td>" in r.markdown
    assert "128,45 €</td>" not in r.markdown
    assert "Zahlenabweichung" in r.markdown
    assert "Zusatz außerhalb" in r.markdown
    assert r.docling["unmatched"] == ["c"]
    assert r.docling["associations"][0]["apple_sources"] == ["a", "b"]
    assert "keine bestätigten Tabellenzellen" in r.markdown


def test_overlaps_pages_and_identity_are_not_guessed():
    a, p = samples()
    p.sources.append(p.sources[0].model_copy(update={"id": "other"}))
    r = combine(a, p)
    assert set(r.docling["ambiguous"]) == {"a", "b"}
    assert all(not x["apple_sources"] for x in r.docling["associations"])
    p.sources = p.sources[:1]
    p.sources[0].page = 2
    assert len(combine(a, p).docling["unmatched"]) == 3
    p.sources[0].generation = 2
    with pytest.raises(NeedsReview):
        combine(a, p)


def test_hybrid_route_and_partial_failure(env, pdf, monkeypatch):
    cfg, _ = env
    monkeypatch.setattr("ldi.ocr_ui.apple_availability", lambda: {"ready": True})
    monkeypatch.setattr("ldi.ocr_ui.paddle_availability", lambda cfg: {"ready": True})
    a, p = samples()

    class Fake:
        def __init__(self, value):
            self.value = value

        def extract(self, *args):
            return self.value

    def request(paddle):
        client = TestClient(
            create_ocr_app(cfg, apple_factory=lambda cfg: Fake(a), paddle_factory=paddle),
            base_url="http://localhost",
        )
        token = re.search(r"'X-LDI-OCR-Token':'([^']+)'", client.get("/").text).group(1)
        return client.post(
            "/convert?mode=hybrid", content=pdf.read_bytes(), headers={"x-ldi-ocr-token": token}
        )

    r = request(lambda cfg: Fake(p))
    assert r.status_code == 200
    assert len(r.json()["results"]) == 3
    assert "123,45" in r.json()["results"][0]["preview_html"]

    def broken(cfg):
        raise NeedsReview("synthetic")

    r = request(broken)
    assert r.json()["results"][0]["complete"] is False
    assert r.json()["results"][1]["complete"] is True
