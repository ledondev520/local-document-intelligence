"""Synthetische Adapter-/API-Tests, keine Modellqualitätsprüfung."""

import json
import re
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from ldi.adapters.paddle import PaddleAdapter, page_sources
from ldi.jobs import NeedsReview
from ldi.ocr_ui import create_ocr_app


def test_sources_keep_pages_spacing_and_table_markup():
    data = {
        "width": 1000,
        "height": 2000,
        "parsing_res_list": [
            {"block_label": "header", "block_content": "Muster GmbH", "block_bbox": [1, 2, 30, 40]},
            {
                "block_label": "table",
                "block_content": "<table><tr><td colspan='2'>10,00 EUR</td></tr></table>",
            },
            {"block_label": "text", "block_content": "AB  123"},
        ],
    }
    items = page_sources(data, "doc", "a" * 64, 3, 2)
    assert len(items) == 3
    assert all(s.page == 2 and s.generation == 3 and s.document_id == "doc" for s in items)
    assert items[0].bbox["coord_origin"] == "TOPLEFT"
    assert "colspan" in items[1].text
    assert items[2].text == "AB  123"
    assert items[0].id != page_sources(data, "doc", "a" * 64, 4, 2)[0].id
    data["parsing_res_list"][0]["block_content"] = "Ein langer Wiederholungstext " * 20
    with pytest.raises(NeedsReview, match="paddle_repetition_loop"):
        page_sources(data, "doc", "a" * 64, 3, 2)
    data["parsing_res_list"] = []
    with pytest.raises(NeedsReview, match="empty_page"):
        page_sources(data, "doc", "a" * 64, 3, 2)


def test_missing_paddle_blocks_all_comparison_work(env, pdf, monkeypatch):
    cfg, _ = env
    monkeypatch.setattr(
        "ldi.ocr_ui.paddle_availability",
        lambda cfg: {"ready": False, "message": "Modelle fehlen; kein automatischer Download."},
    )

    def forbidden(cfg):
        pytest.fail("Adapter darf nicht starten")

    client = TestClient(
        create_ocr_app(cfg, forbidden, paddle_factory=forbidden), base_url="http://localhost"
    )
    token = re.search(r"'X-LDI-OCR-Token':'([^']+)'", client.get("/").text).group(1)
    for mode in ["paddle", "compare-paddle"]:
        response = client.post(
            f"/convert?mode={mode}", content=pdf.read_bytes(), headers={"x-ldi-ocr-token": token}
        )
        assert response.status_code == 409


def test_paddle_comparison_and_failure_preserves_reference(env, pdf, monkeypatch):
    from conftest import FakeExtractor

    cfg, _ = env
    calls = []
    monkeypatch.setattr("ldi.ocr_ui.paddle_availability", lambda cfg: {"ready": True})

    def standard(settings):
        calls.append(("standard", settings.full_page_ocr))
        return FakeExtractor()

    def paddle(settings):
        calls.append(("paddle", settings.process_timeout))
        return FakeExtractor()

    client = TestClient(
        create_ocr_app(cfg, standard, paddle_factory=paddle), base_url="http://localhost"
    )
    token = re.search(r"'X-LDI-OCR-Token':'([^']+)'", client.get("/").text).group(1)
    headers = {"x-ldi-ocr-token": token}
    response = client.post(
        "/convert?mode=compare-paddle&timeout_minutes=10", content=pdf.read_bytes(), headers=headers
    )
    assert response.status_code == 200
    assert calls == [("standard", True), ("paddle", 600)]
    assert "PaddleOCR" in response.json()["results"][1]["mode"]

    def broken(settings):
        raise NeedsReview("paddle_failed_or_incomplete")

    client = TestClient(
        create_ocr_app(cfg, standard, paddle_factory=broken), base_url="http://localhost"
    )
    token = re.search(r"'X-LDI-OCR-Token':'([^']+)'", client.get("/").text).group(1)
    response = client.post(
        "/convert?mode=compare-paddle", content=pdf.read_bytes(), headers={"x-ldi-ocr-token": token}
    )
    results = response.json()["results"]
    assert results[0]["complete"] is True
    assert results[1]["complete"] is False and results[1]["sources"] == []


def test_subprocess_offline_timeout_and_identity(env, tmp_path, monkeypatch):
    from conftest import FakeExtractor

    cfg, _ = env
    monkeypatch.setattr("ldi.adapters.paddle.availability", lambda cfg: {"ready": True})
    doc = SimpleNamespace(id="synthetic", generation=1, sha256="a" * 64)
    output = tmp_path / "output.json"

    def run(command, **kwargs):
        assert command[2] == "ldi.adapters.paddle"
        assert kwargs["timeout"] == cfg.process_timeout
        assert kwargs["env"]["HF_HUB_OFFLINE"] == "1"
        assert kwargs["env"]["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] == "True"
        assert json.loads(kwargs["input"])["lock"].endswith("ocr.lock")
        output.write_text(FakeExtractor().extract(None, doc, None).model_dump_json())
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr("ldi.adapters.paddle.subprocess.run", run)
    assert PaddleAdapter(cfg).extract(tmp_path / "input.pdf", doc, output).sources


def test_generation_guard_checks_only_generated_text_and_deadline():
    from ldi.adapters.paddle import GenerationGuard

    class Tokens:
        def __init__(self, rows):
            self.rows = rows
            self.shape = (len(rows), len(rows[0]))

        def tolist(self):
            return self.rows

    class Tokenizer:
        def decode(self, tokens, **kwargs):
            return " ".join(tokens)

    prompt = ["Repeat", "this", "text"] * 20
    guard = GenerationGuard(Tokenizer(), len(prompt))
    assert guard(Tokens([prompt + [str(i) for i in range(32)]]), None) is False
    guard = GenerationGuard(Tokenizer(), len(prompt))
    with pytest.raises(NeedsReview, match="paddle_repetition_loop"):
        guard(Tokens([prompt + ["Repeated", "invoice", "amount"] * 12]), None)
    guard = GenerationGuard(Tokenizer(), 0, seconds=-1)
    with pytest.raises(NeedsReview, match="paddle_block_timeout"):
        guard(Tokens([["ok"]]), None)


def test_model_version_selects_explicit_local_weights(env, monkeypatch):
    from ldi.adapters.paddle import availability, model_path
    from ldi.fingerprint import processing_fingerprint

    cfg, _ = env
    monkeypatch.setattr("ldi.adapters.paddle.importlib.util.find_spec", lambda _: True)
    root = model_path(cfg)
    for name in [
        "ldi-model-manifest.json",
        "PP-DocLayoutV3/inference.json",
        "PP-DocLayoutV3/inference.pdiparams",
        "PP-DocLayoutV3/inference.yml",
        *[
            "PaddleOCR-VL-1.6/" + file
            for file in [
                "config.json",
                "inference.yml",
                "model.safetensors",
                "tokenizer.json",
                "preprocessor_config.json",
            ]
        ],
    ]:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}")
    assert not availability(cfg)["ready"]
    newer = cfg.model_copy(update={"paddle_model_version": "1.6"})
    assert availability(newer)["ready"]
    assert "1.6" in availability(newer)["message"]
    assert processing_fingerprint(cfg, "sha") != processing_fingerprint(newer, "sha")
