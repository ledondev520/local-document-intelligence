"""Nur synthetische Quellen. Keine Anfragen an Modellserver oder externe Dienste."""

import httpx
import pytest
from fastapi.testclient import TestClient

from ldi import updates
from ldi.admin_ui import create_admin_app


def test_catalogue_and_privacy(monkeypatch):
    def handler(request):
        assert request.url.host == "api.github.com"
        assert request.url.path == "/repos/" + updates.PROJECTS["LDI"] + "/releases"
        assert request.url.query == b"per_page=30"
        assert "authorization" not in request.headers and "cookie" not in request.headers
        return httpx.Response(
            200,
            json=[
                {"tag_name": "v3.0.0", "draft": True},
                {"tag_name": "v1.0.1", "body": None},
                {
                    "tag_name": "v1.0.2",
                    "body": "## Features\n- Suche\n## Bug fixes\n- Anzeige\n## Breaking changes\n- Schema",
                },
                {
                    "tag_name": "v1.1.0-alpha.2",
                    "prerelease": True,
                    "html_url": "https://untrusted.example.test",
                },
                {"tag_name": "invalid"},
            ],
        )

    client = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(handler), **kw)
    )
    result = updates.fetch("LDI")
    assert result["stable"]["version"] == "1.0.2"
    assert result["stable"]["notes"] == dict(
        features=["Suche"], fixes=["Anzeige"], migration=["Schema"]
    )
    assert result["preview"]["version"] == "1.1.0a2"
    assert result["preview"]["url"].startswith("https://github.com/")
    assert not any(result["preview"]["notes"].values())


@pytest.mark.parametrize("response", [503, 302, "offline"])
def test_failed_sources(monkeypatch, response):
    def handler(request):
        if response == "offline":
            raise httpx.ConnectError("offline")
        return httpx.Response(response)

    client = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(handler), **kw)
    )
    assert updates.fetch("LDI") is None


def test_operator_check(env, principal, monkeypatch):
    cfg, sessions = env
    cfg.principals = [principal]
    client = TestClient(
        create_admin_app(cfg, sessions, "synthetic", principal), base_url="http://localhost"
    )
    url = "/backend/v1/admin/updates"
    headers = {"x-ldi-review-session": "synthetic"}
    calls = []

    def fake(project):
        calls.append(project)
        return {"stable": {"version": "1.0.0"}, "preview": {"version": "2.0.0a1"}}

    monkeypatch.setattr(updates, "fetch", fake)
    monkeypatch.setattr(
        updates,
        "installed",
        lambda cfg, probe: {"LDI": "1.0.0", "Docling": "0.9", "PaddleOCR": "2.0.0"},
    )
    assert client.get(url).status_code == 401
    assert (
        client.post(url + "/enable", headers={"x-ldi-review-session": "review"}).status_code == 401
    )
    assert client.post(url + "/check", headers=headers).status_code == 403
    assert client.post(url + "/enable", headers=headers).json()["enabled"]
    assert client.get(url, headers=headers).json()["checked"] is None
    assert not calls
    data = client.post(url + "/check", headers=headers).json()
    assert set(calls) == set(updates.PROJECTS)
    assert data["successful"]
    assert [r["updates"] for r in data["rows"]] == [["preview"], ["stable", "preview"], []]
    monkeypatch.setattr(updates, "fetch", lambda project: None)
    failed = client.post(url + "/check", headers=headers).json()
    assert failed["successful"] == data["successful"]
    assert all("nicht erreichbar" in row["status"] for row in failed["rows"])
    assert not client.post(url + "/disable", headers=headers).json()["enabled"]
    assert client.post(url + "/check", headers=headers).status_code == 403


def test_optional_services(env, monkeypatch):
    from ldi.adapters.paperless import Paperless

    cfg, _ = env
    cfg.apple_ocr_url = "https://ocr.example.test"
    cfg.paperless_enabled = True
    monkeypatch.setattr("ldi.apple_ocr.lab_capabilities", lambda cfg: {"ldi_version": "1.1.0"})

    def fake(self, cfg):
        self.client = httpx.Client(
            base_url="https://archive.example.test",
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, headers={"X-Version": "v3.1.0"})
            ),
        )

    monkeypatch.setattr(Paperless, "__init__", fake)
    assert updates.installed(cfg, False)[updates.MAC] is None
    result = updates.installed(cfg, True)
    assert result[updates.MAC] == "1.1.0"
    assert result["Paperless-ngx"] == "3.1.0"
    data = updates.overview(
        cfg, {"checked": "synthetic", "catalogue": {"LDI": {"stable": {"version": "1.0"}}}}
    )
    assert (
        next(item for item in data["rows"] if item["name"] == updates.MAC)["status"]
        == "Installierte Version unbekannt"
    )
