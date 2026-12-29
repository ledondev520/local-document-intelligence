import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from ldi.mac_bridge import BridgeConfig, create_app


def config(**kw):
    return BridgeConfig(upstream="http://127.0.0.1:9931", token="x" * 40, kind="model", **kw)


def test_auth_routes_and_fixed_target():
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(200, json={"data": []})

    with TestClient(create_app(config(), httpx.MockTransport(respond))) as client:
        assert client.get("/v1/models").status_code == 401
        h = {"Authorization": "Bearer " + "x" * 40}
        assert client.get("/admin", headers=h).status_code == 403
        assert client.get("/v1/models", headers=h).status_code == 200
    assert len(calls) == 1
    assert str(calls[0].url) == "http://127.0.0.1:9931/v1/models"
    assert "authorization" not in calls[0].headers


def test_unknown_post_outcome_never_retried():
    calls = []

    def fail(request):
        calls.append(request)
        raise httpx.ReadTimeout("lost")

    with TestClient(create_app(config(), httpx.MockTransport(fail))) as client:
        assert (
            client.post(
                "/v1/chat/completions", json={}, headers={"Authorization": "Bearer " + "x" * 40}
            ).status_code
            == 502
        )
    assert len(calls) == 1


def test_private_upstream_auth_and_size_limit():
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(200, json={})

    cfg = config(upstream_authorization="Bearer upstream", max_bytes=1024)
    with TestClient(create_app(cfg, httpx.MockTransport(respond))) as client:
        h = {"Authorization": "Bearer " + "x" * 40}
        assert (
            client.post("/v1/chat/completions", content=b"x" * 1025, headers=h).status_code == 413
        )
        assert client.get("/v1/models", headers=h).status_code == 200
    assert len(calls) == 1 and calls[0].headers["authorization"] == "Bearer upstream"


@pytest.mark.parametrize(
    "target", ["http://example.com", "http://127.0.0.1/admin", "http://user:pw@127.0.0.1"]
)
def test_reject_non_loopback_or_ambiguous_upstream(target):
    with pytest.raises(ValidationError):
        BridgeConfig(upstream=target, token="x" * 40, kind="model")
