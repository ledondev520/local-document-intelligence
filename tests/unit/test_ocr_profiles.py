from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from ldi.admin_ui import create_admin_app
from ldi.db import Audit, Control, Document, Job
from ldi.fingerprint import processing_fingerprint
from ldi.model_defaults import effective_settings
from ldi.ocr_consensus import classify_compared
from ldi.ocr_profiles import PROFILES, catalogue, set_default


def all_available(monkeypatch):
    monkeypatch.setattr(
        "ldi.ocr_profiles.capabilities",
        lambda cfg: {
            "apple": True,
            "docling": True,
            "tesseract": True,
            "paddle": True,
            "mlx": True,
        },
    )


def test_profiles_valid_and_fingerprint_changes(env, monkeypatch):
    cfg, _ = env
    all_available(monkeypatch)
    original = processing_fingerprint(cfg, "synthetic")
    for item in PROFILES:
        set_default(cfg, item.id)
        effective = effective_settings(cfg)
        type(cfg).model_validate(effective.model_dump())
        assert effective.extraction_mode == item.updates["extraction_mode"]
    set_default(cfg, "apple-direct-v1")
    assert processing_fingerprint(cfg, "synthetic") != original
    assert cfg.extraction_mode == "docling"  # unveränderte Basiskonfiguration
    assert (cfg.data_root / "ocr-default.json").stat().st_mode & 0o777 == 0o600


def test_missing_profile_and_dependencies_rejected(env, monkeypatch):
    cfg, _ = env
    monkeypatch.setattr(
        "ldi.ocr_profiles.capabilities",
        lambda cfg: {
            "apple": False,
            "docling": False,
            "tesseract": False,
            "paddle": False,
            "mlx": False,
        },
    )
    assert all(not p["available"] for p in catalogue(cfg)["profiles"])
    with pytest.raises(ValueError):
        set_default(cfg, "apple-direct-v1")
    with pytest.raises(ValueError):
        set_default(cfg, "arbitrary-plugin")
    assert not (cfg.data_root / "ocr-default.json").exists()


def test_admin_change_requires_auth_pause_empty_queue(env, principal, processed, monkeypatch):
    cfg, sessions = env
    cfg.principals = [principal]
    all_available(monkeypatch)
    client = TestClient(
        create_admin_app(cfg, sessions, "operator-session", principal), base_url="http://localhost"
    )
    path = "/backend/v1/admin/ocr-default"
    headers = {"x-ldi-review-session": "operator-session"}
    body = {"profile": "apple-direct-v1"}
    assert client.post(path, json=body).status_code == 401
    assert client.post(path, json=body, headers=headers).status_code == 409
    with sessions.begin() as s:
        s.merge(Control(key="paused", value={"enabled": True}))
        doc = s.get(Document, processed)
        doc.fields = {"title": "Manuell geprüft"}
        generation = doc.generation
        job = s.scalar(select(Job).where(Job.document_id == processed))
        job_id, old_state = job.id, job.state
        job.state = "pending"
    assert client.post(path, json=body, headers=headers).status_code == 409
    with sessions.begin() as s:
        s.get(Job, job_id).state = old_state
    assert client.post(path, json=body, headers=headers).status_code == 200
    with sessions() as s:
        doc = s.get(Document, processed)
        assert doc.fields == {"title": "Manuell geprüft"}
        assert doc.generation == generation
        assert s.scalar(select(Audit).where(Audit.action == "ocr_default_changed"))
    assert (
        client.get("/backend/v1/admin/ocr-profiles", headers=headers).json()["selected"]
        == body["profile"]
    )


def test_paddle_only_is_not_classified_twice():
    from types import SimpleNamespace

    chat = Mock()
    chat.classify.return_value = {"fields": {}}
    result = SimpleNamespace(sources=[SimpleNamespace(engine="paddle", page=1)], docling={})
    classify_compared(chat, result, {})
    assert chat.classify.call_count == 1


@pytest.mark.parametrize(
    ("mode", "backend", "target", "engine"),
    [
        ("apple_direct", "cpu", "ldi.adapters.apple_vision.AppleVisionAdapter", "apple"),
        ("paddle", "cpu", "ldi.adapters.paddle.PaddleAdapter", "paddle"),
        ("paddle", "mlx", "ldi.adapters.paddle_mlx.PaddleMLXAdapter", "paddle"),
    ],
)
def test_single_engine_dispatch_preserves_provenance(
    env, tmp_path, monkeypatch, mode, backend, target, engine
):
    from types import SimpleNamespace

    from ldi.domain import Extraction, Source
    from ldi.ocr_consensus import ProductionExtractor

    cfg, _ = env
    cfg = cfg.model_copy(update={"extraction_mode": mode, "paddle_backend": backend})
    doc = SimpleNamespace(id="synthetic", sha256="synthetic-hash", generation=3)
    source = Source(
        id="source",
        document_id=doc.id,
        sha256=doc.sha256,
        generation=doc.generation,
        page=1,
        element="line-1",
        text="Synthetischer Rechnungsbetrag 42,00 EUR",
    )

    class Adapter:
        def __init__(self, settings):
            assert settings.extraction_mode == mode

        def extract(self, *args):
            return Extraction(sources=[source], markdown=source.text, docling={})

    monkeypatch.setattr(target, Adapter)
    result = ProductionExtractor(cfg).extract(tmp_path / "synthetic.pdf", doc, tmp_path / "output")
    assert result.sources[0].engine == engine
    assert result.sources[0].generation == 3
    assert result.sources[0].document_id == doc.id
    assert result.views == {engine: source.text}


def test_worker_profile_changes_start_from_base_config(env, monkeypatch):
    from ldi.pipeline import Worker

    cfg, sessions = env
    all_available(monkeypatch)
    worker = Worker(cfg, sessions)
    for identity in ("docling-tesseract-v1", "paddle-cpu-v1", "apple-direct-v1"):
        set_default(cfg, identity)
        assert worker.once() is False  # keine Aufträge / keine echte Engine ausführen
        assert worker.cfg.model_dump() == effective_settings(cfg).model_dump()
        assert processing_fingerprint(worker.cfg, "synthetic") == processing_fingerprint(
            cfg, "synthetic"
        )
        assert worker.extractor.cfg is worker.cfg
