from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from ldi.admin_ui import create_admin_app
from ldi.db import Control, Document, Job
from ldi.model_defaults import effective_settings
from ldi.model_lab import ModelLab
from ldi.service import Conflict


class ChatStub:
    def __init__(self, cfg):
        self.cfg = cfg
        self.client = SimpleNamespace(close=lambda: None)

    def classify(self, sources, taxonomy):
        return {
            "fields": {"title": "Test", "amount": "10.00"},
            "validation_issues": [],
            "conflicts": [],
        }


def test_comparison_feedback_and_generation_guard(env, principal, processed, monkeypatch):
    cfg, sessions = env
    monkeypatch.setattr(ModelLab, "models", lambda self: ["local-a", "local-b"])
    monkeypatch.setattr("ldi.model_lab.Chat", ChatStub)
    lab = ModelLab(cfg, sessions, principal)
    id = lab.start(processed, ["local-a", "local-b"])["id"]
    lab.threads[0].join(5)
    result = lab.get(id)
    assert result["state"] == "completed"
    assert len(result["results"]) == 2
    assert "notice_period" in result["fields"] and "invoice_number" in result["fields"]
    assert result["reference"] == {}
    lab.feedback(id, "amount", "verified", "10.00", "Am Original geprüft")
    lab.feedback(id, "project", "taxonomy", "", "Projekt ergänzen")
    assert lab.get(id)["feedback"]["project"]["status"] == "taxonomy"
    assert lab.get(id)["feedback"]["amount"]["expected"] == "10.00"
    with sessions.begin() as s:
        doc = s.get(Document, processed)
        assert doc.fields == {}
        doc.generation += 1
    with pytest.raises(Conflict):
        lab.get(id)
    with pytest.raises(Conflict):
        lab.feedback(id, "amount", "verified", "10", "")


def test_default_requires_successful_available_model_and_idle_queue(
    env, principal, processed, monkeypatch
):
    cfg, sessions = env
    cfg.principals = [principal]
    monkeypatch.setattr(ModelLab, "models", lambda self: ["local-a"])
    monkeypatch.setattr("ldi.model_lab.Chat", ChatStub)
    client = TestClient(
        create_admin_app(cfg, sessions, "secret", principal), base_url="http://localhost"
    )
    h = {"x-ldi-review-session": "secret"}
    assert (
        client.post(
            "/backend/v1/admin/comparisons", json={"document_id": processed, "models": ["local-a"]}
        ).status_code
        == 401
    )
    lab = ModelLab(cfg, sessions, principal)
    id = lab.start(processed, ["local-a"])["id"]
    lab.threads[0].join(5)
    before = cfg.chat_model
    r = client.post(
        "/backend/v1/admin/model-default", headers=h, json={"comparison_id": id, "model": "local-a"}
    )
    assert r.status_code == 200
    assert cfg.chat_model == before
    assert effective_settings(cfg).chat_model == "local-a"
    with sessions.begin() as s:
        job = s.scalar(select(Job).where(Job.document_id == processed))
        job.state = "pending"
    assert (
        client.post(
            "/backend/v1/admin/model-default",
            headers=h,
            json={"comparison_id": id, "model": "local-a"},
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/backend/v1/admin/model-default",
            headers=h,
            json={"comparison_id": id, "model": "unavailable"},
        ).status_code
        == 409
    )
    with sessions() as s:
        assert s.scalar(select(Control).where(Control.key == "comparison:" + id))


def test_theme_assets_all_surfaces(env, principal):
    from ldi.ocr_ui import create_ocr_app

    cfg, sessions = env
    cfg.principals = [principal]
    for app in [create_admin_app(cfg, sessions, "s", principal), create_ocr_app(cfg)]:
        client = TestClient(app, base_url="http://localhost")
        assert "/theme.css" in client.get("/").text
        assert "data-theme=light" in client.get("/theme.css").text
        assert "ldi-theme" in client.get("/theme.js").text
