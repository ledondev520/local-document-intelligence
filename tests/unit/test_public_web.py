from fastapi.testclient import TestClient
from pydantic import SecretStr

from ldi.config import Principal
from ldi.public_web import create_public_app
from ldi.web_auth import AuthStore


def test_https_browser_and_role_boundaries(env):
    cfg, sessions = env
    cfg.public_origin = "https://ldi.example.test"
    cfg.principals = [
        Principal(actor=role, role=role, token=SecretStr(role * 40), domains={"unclassified"})
        for role in ("review", "operator", "read")
    ]
    with TestClient(create_public_app(cfg, sessions), base_url=cfg.public_origin) as client:
        assert client.get("/admin").status_code == 401
        assert client.get("/ocr").status_code == 401
        assert client.get("/login", headers={"Host": "attacker.test"}).status_code == 400
        setup = AuthStore(cfg.data_root).read()["setup"]
        payload = {"setup": setup, "password": "synthetic-public-password"}
        assert (
            client.post(
                "/auth/login",
                json=payload,
                headers={"Origin": "https://attacker.test", "X-Forwarded-Host": "ldi.example.test"},
            ).status_code
            == 403
        )
        result = client.post("/auth/login", json=payload, headers={"Origin": cfg.public_origin})
        assert result.status_code == 200
        assert all(
            flag in result.headers["set-cookie"]
            for flag in ("Secure", "HttpOnly", "SameSite=strict")
        )
        for path in ("/", "/admin", "/ocr", "/ask", "/taxonomy"):
            result = client.get(path)
            assert result.status_code == 200, (path, result.text)
            assert result.text.count('src="/auth.js"') == 1
            assert "http://127.0.0.1:809" not in result.text
        assert client.get("/admin-backend/v1/admin/status").status_code == 200
        assert client.post("/admin-backend/v1/control/pause").status_code == 403
        assert (
            client.post(
                "/admin-backend/v1/control/pause", headers={"Origin": cfg.public_origin}
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/backend/v1/control/pause", headers={"Origin": cfg.public_origin}
            ).status_code
            == 403
        )
        assert client.get("/v1/knowledge/documents").status_code == 401
        assert (
            client.get(
                "/v1/knowledge/documents",
                headers={"Authorization": "Bearer " + cfg.principals[2].token.get_secret_value()},
            ).status_code
            == 200
        )
        assert client.post("/auth/logout", headers={"Origin": cfg.public_origin}).status_code == 200
        assert client.get("/admin-backend/v1/admin/status").status_code == 401
        for path in ("/", "/admin", "/ocr", "/ask", "/taxonomy"):
            assert (
                client.get(
                    path, headers={"Accept": "text/html"}, follow_redirects=False
                ).status_code
                == 303
            )
