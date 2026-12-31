import json
import secrets
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ldi.api import create_app
from ldi.semantic import Embedder
from ldi.service import Service


@pytest.fixture
def endpoint():
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, self.headers.get("Authorization"), body["input"]))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"data":[{"index":0,"embedding":[3,4]}]}')

    with HTTPServer(("localhost", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://localhost:{server.server_port}/v1", requests
        finally:
            server.shutdown()
            thread.join()


def test_server_policy(env):
    cfg, _ = env
    cfg.embedding_model = "synthetic"
    cfg.embedding_base = "https://example.test/v1"
    with pytest.raises(ValueError):
        Embedder(cfg)
    cfg.remote_allowlist = {"https://example.test"}
    Embedder(cfg)
    cfg.embedding_base = "http://example.test/v1"
    cfg.remote_allowlist = {"http://example.test"}
    with pytest.raises(ValueError):
        Embedder(cfg)


def test_real_http_authorization(env, endpoint):
    cfg, _ = env
    cfg.embedding_base, requests = endpoint
    cfg.embedding_model = "synthetic"
    token = secrets.token_hex(10)
    for value in ("", "  ", token):
        cfg.embedding_token = SecretStr(value)
        assert Embedder(cfg).encode(["Text"]) == [[0.6, 0.8]]
        assert requests[-1] == (
            "/v1/embeddings",
            "Bearer " + token if value.strip() else None,
            ["passage: Text"],
        )


def test_embedding_failure(env, processed, principal, monkeypatch):
    import httpx

    cfg, sessions = env
    cfg.principals = [principal]
    cfg.embedding_base = "http://localhost/v1"
    cfg.embedding_model = "synthetic"
    Service(cfg, sessions, None).review(processed, principal, 0, "accept", "synthetic")

    def offline(*args, **kwargs):
        raise httpx.ConnectError("synthetic")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", offline)
    with TestClient(create_app(cfg, sessions), base_url="http://localhost") as client:
        response = client.post(
            "/v1/ask",
            headers={"Authorization": "Bearer " + principal.token.get_secret_value()},
            json={"query": "Frage"},
        )
    assert response.status_code == 503
    assert response.json()["error"] == "embedding_unavailable"
    assert "Embedding-Server" in response.json()["detail"]
