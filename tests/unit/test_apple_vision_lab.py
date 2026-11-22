"""Synthetische Tests der unabhängigen Apple-Vision-Kontrollspur."""

import re
import subprocess
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from ldi.adapters.apple_vision import source_from_line
from ldi.ocr_ui import create_ocr_app


def test_source_coordinates_and_generation():
    doc = SimpleNamespace(id="synthetic", sha256="a" * 64, generation=2)
    s = source_from_line(doc, 3, 0, "Summe 123,45 €", (0.7, 0.2, 0.2, 0.05))
    assert s.page == 3 and s.generation == 2
    assert s.bbox["t"] == pytest.approx(0.75)
    assert s.bbox["b"] == pytest.approx(0.8)
    assert s.bbox["r"] == pytest.approx(0.9)
    assert s.bbox["unit"] == "normalized"
    doc.generation = 3
    assert source_from_line(doc, 3, 0, s.text, (0.7, 0.2, 0.2, 0.05)).id != s.id


def test_comparison_uses_direct_apple_and_paddle_not_docling(env, pdf, monkeypatch):
    from conftest import FakeExtractor

    cfg, _ = env
    calls = []
    monkeypatch.setattr("ldi.ocr_ui.apple_availability", lambda: {"ready": True})
    monkeypatch.setattr("ldi.ocr_ui.paddle_availability", lambda cfg: {"ready": True})

    def forbidden(settings):
        pytest.fail("Docling darf die unabhängige Spur nicht verarbeiten")

    def apple(settings):
        calls.append("apple")
        return FakeExtractor()

    def paddle(settings):
        calls.append("paddle")
        return FakeExtractor()

    client = TestClient(
        create_ocr_app(cfg, forbidden, paddle_factory=paddle, apple_factory=apple),
        base_url="http://localhost",
    )
    token = re.search(r"'X-LDI-OCR-Token':'([^']+)'", client.get("/").text).group(1)
    headers = {"x-ldi-ocr-token": token}
    r = client.post("/convert?mode=compare-direct", content=pdf.read_bytes(), headers=headers)
    assert r.status_code == 200
    assert calls == ["apple", "paddle"]
    assert "ohne Docling" in r.json()["results"][0]["mode"]
    assert "Invoice" in r.json()["results"][0]["raw_text"]
    monkeypatch.setattr(
        "ldi.ocr_ui.apple_availability", lambda: {"ready": False, "message": "Nur macOS"}
    )
    assert (
        client.post(
            "/convert?mode=apple-direct", content=pdf.read_bytes(), headers=headers
        ).status_code
        == 409
    )


def test_direct_timeout_does_not_prevent_paddle(env, pdf, monkeypatch):
    from conftest import FakeExtractor

    cfg, _ = env
    monkeypatch.setattr("ldi.ocr_ui.apple_availability", lambda: {"ready": True})
    monkeypatch.setattr("ldi.ocr_ui.paddle_availability", lambda cfg: {"ready": True})

    def broken(settings):
        raise subprocess.TimeoutExpired("synthetic", 1)

    client = TestClient(
        create_ocr_app(cfg, paddle_factory=lambda cfg: FakeExtractor(), apple_factory=broken),
        base_url="http://localhost",
    )
    token = re.search(r"'X-LDI-OCR-Token':'([^']+)'", client.get("/").text).group(1)
    r = client.post(
        "/convert?mode=compare-direct", content=pdf.read_bytes(), headers={"x-ldi-ocr-token": token}
    )
    assert r.status_code == 200
    assert [i["complete"] for i in r.json()["results"]] == [False, True]
