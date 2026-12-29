import hashlib
import json
import time
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ldi.apple_ocr import OCRRequest, create_apple_app, remote_extract
from ldi.domain import Extraction, Source
from ldi.jobs import NeedsReview


def metadata(pdf):
    return OCRRequest(
        document_id=str(uuid4()),
        sha256=hashlib.sha256(pdf.read_bytes()).hexdigest(),
        generation=1,
        force=True,
        languages=["de-DE", "en-US"],
    )


def extraction(meta):
    return Extraction(
        markdown="synthetic",
        docling={},
        sources=[
            Source(
                id=str(uuid4()),
                document_id=meta.document_id,
                sha256=meta.sha256,
                generation=meta.generation,
                page=1,
                element="#/texts/0",
                text="synthetic",
            )
        ],
    )


@pytest.mark.parametrize("mode", ["docling", "direct", "paddle-mlx", "granite", "paddle"])
def test_authenticated_job_persists_and_deduplicates(env, pdf, mode):
    cfg, _ = env
    cfg.apple_ocr_token = SecretStr("x" * 40)
    meta = metadata(pdf).model_copy(update={"mode": mode})
    calls = []

    class Adapter:
        def __init__(self, settings):
            assert settings.ocr_engine == "apple" and settings.apple_ocr_url is None

        def extract(self, path, doc, output):
            calls.append(doc.id)
            return extraction(meta)

    headers = {"Authorization": "Bearer " + "x" * 40, "X-LDI-OCR-Metadata": meta.model_dump_json()}
    path = "/jobs/" + meta.key()
    with TestClient(create_apple_app(cfg, Adapter)) as client:
        assert client.put(path, content=pdf.read_bytes()).status_code == 401
        assert client.put(path, content=b"wrong hash", headers=headers).status_code == 422
        assert client.put(path, content=pdf.read_bytes(), headers=headers).status_code == 202
        for _ in range(100):
            if client.get(path, headers=headers).json()["state"] == "completed":
                break
            time.sleep(0.02)
        assert client.get(path + "/result", headers=headers).status_code == 200
        assert client.put(path, content=pdf.read_bytes(), headers=headers).status_code == 202
        assert len(calls) == 1
    assert not list((cfg.data_root / "apple-ocr-jobs").glob("*/input.pdf"))
    with TestClient(create_apple_app(cfg, Adapter)) as client:
        assert client.get(path + "/result", headers=headers).status_code == 200
        assert len(calls) == 1


def test_unknown_upload_is_never_blindly_retried(env, pdf, monkeypatch):
    cfg, _ = env
    cfg.apple_ocr_url = "https://ocr.example.test"
    cfg.apple_ocr_token = SecretStr("x" * 40)
    meta = metadata(pdf)
    doc = SimpleNamespace(id=meta.document_id, sha256=meta.sha256, generation=1)
    calls = []

    def transport(request):
        calls.append(request.method)
        if request.method == "PUT":
            raise httpx.ReadTimeout("response lost")
        return httpx.Response(404)

    real_client = httpx.Client
    monkeypatch.setattr(
        "ldi.apple_ocr.httpx.Client",
        lambda **kwargs: real_client(**kwargs, transport=httpx.MockTransport(transport)),
    )
    with pytest.raises(httpx.ReadTimeout):
        remote_extract(cfg, pdf, doc)
    with pytest.raises(NeedsReview, match="unknown_outcome"):
        remote_extract(cfg, pdf, doc)
    assert calls == ["GET", "PUT", "GET"]
    record = next((cfg.data_root / "apple-ocr-outbox").glob("*.json"))
    assert json.loads(record.read_text())["state"] == "submitted"


def test_completed_remote_result_checks_provenance(env, pdf, monkeypatch):
    cfg, _ = env
    cfg.apple_ocr_url = "https://ocr.example.test"
    cfg.apple_ocr_token = SecretStr("x" * 40)
    meta = metadata(pdf)
    doc = SimpleNamespace(id=meta.document_id, sha256=meta.sha256, generation=1)
    result = extraction(meta)
    result.sources[0].generation = 2

    def transport(request):
        if request.url.path.endswith("/result"):
            return httpx.Response(200, content=result.model_dump_json())
        return httpx.Response(200, json={"state": "completed"})

    real_client = httpx.Client
    monkeypatch.setattr(
        "ldi.apple_ocr.httpx.Client",
        lambda **kwargs: real_client(**kwargs, transport=httpx.MockTransport(transport)),
    )
    with pytest.raises(NeedsReview, match="source_mismatch"):
        remote_extract(cfg, pdf, doc)


def test_direct_mode_has_distinct_key_and_legacy_docling_key_is_preserved(pdf):
    meta = metadata(pdf)
    old = meta.model_dump_json(
        include={"document_id", "sha256", "generation", "force", "languages"}
    )
    assert meta.key() == hashlib.sha256(old.encode()).hexdigest()
    assert meta.model_copy(update={"mode": "direct"}).key() != meta.key()


def test_mlx_options_distinguish_remote_jobs(pdf):
    meta = metadata(pdf).model_copy(update={"mode": "paddle-mlx"})
    assert meta.key() != meta.model_copy(update={"paddle_model_version": "1.6"}).key()
    assert meta.key() != meta.model_copy(update={"paddle_image_ocr": False}).key()


def test_mlx_adapter_routes_to_remote_without_local_runtime(env, pdf, monkeypatch):
    from ldi.adapters.paddle_mlx import PaddleMLXAdapter

    cfg, _ = env
    cfg.apple_ocr_url = "https://ocr.example.test"
    cfg.mlx_remote = True
    result = object()
    calls = []

    def remote(settings, path, doc, mode):
        calls.append(mode)
        return result

    monkeypatch.setattr("ldi.apple_ocr.remote_extract", remote)
    assert PaddleMLXAdapter(cfg).extract(pdf, object(), pdf.with_suffix(".json")) is result
    assert calls == ["paddle-mlx"]


def test_lab_keys(pdf):
    meta = metadata(pdf)
    for mode in ("docling", "direct", "paddle-mlx", "paddle", "granite"):
        req = meta.model_copy(update={"mode": mode})
        assert (req.key() != req.model_copy(update={"granite_dpi": 216}).key()) == (
            mode == "granite"
        )
        assert (req.key() != req.model_copy(update={"lab_timeout": 1800}).key()) == (
            mode in {"granite", "paddle"}
        )
        assert (req.key() != req.model_copy(update={"paddle_model_version": "1.6"}).key()) == (
            mode in {"paddle", "paddle-mlx"}
        )
