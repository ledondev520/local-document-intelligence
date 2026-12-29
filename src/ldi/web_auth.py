"""Gemeinsamer lokaler Passwortzugang; Sitzungen und Passwort-Hash bleiben privat."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from filelock import FileLock

from ldi.intake import atomic_write

COOKIE = "ldi_browser"
LIFETIME = 12 * 60 * 60


class AuthStore:
    def __init__(self, root):
        self.path = Path(root) / "web-auth" / "account.json"
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.lock = FileLock(str(self.path) + ".lock")
        with self.lock:
            if not self.path.exists():
                self.save({"setup": secrets.token_urlsafe(32), "sessions": {}, "failures": []})

    def read(self):
        return json.loads(self.path.read_text())

    def save(self, data):
        atomic_write(self.path, json.dumps(data).encode())

    def valid(self, token):
        if not token:
            return False
        with self.lock:
            return (
                self.read()["sessions"].get(hashlib.sha256(token.encode()).hexdigest(), 0)
                > time.time()
            )

    def login(self, password, setup=None):
        with self.lock:
            data = self.read()
            now = time.time()
            data["failures"] = [t for t in data["failures"] if t > now - 300]
            if len(data["failures"]) >= 5:
                return None, 429
            if "hash" not in data:
                if not setup or not hmac.compare_digest(setup, data["setup"]):
                    data["failures"].append(now)
                    self.save(data)
                    return None, 401
                if len(password) < 12:
                    return None, 422
                data["salt"] = secrets.token_hex(16)
                data["hash"] = self.digest(password, data["salt"])
                data.pop("setup", None)
            elif setup or not hmac.compare_digest(
                self.digest(password, data["salt"]), data["hash"]
            ):
                data["failures"].append(now)
                self.save(data)
                return None, 401
            token = secrets.token_urlsafe(32)
            data["sessions"] = {k: v for k, v in data["sessions"].items() if v > now}
            data["sessions"][hashlib.sha256(token.encode()).hexdigest()] = now + LIFETIME
            data["failures"] = []
            self.save(data)
            return token, 200

    @staticmethod
    def digest(password, salt):
        return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()

    def logout(self, token):
        with self.lock:
            data = self.read()
            data["sessions"].pop(hashlib.sha256(token.encode()).hexdigest(), None)
            self.save(data)


def cookie(scope):
    jar = SimpleCookie()
    try:
        jar.load(dict(scope["headers"]).get(b"cookie", b"").decode("latin1"))
        return jar[COOKIE].value if COOKIE in jar else ""
    except Exception:
        return ""


class BrowserGate:
    def __init__(self, app, store, legacy_token=None, public_origin=None):
        self.app, self.store, self.legacy_token = app, store, legacy_token
        self.public_origin = public_origin

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"]
        headers = dict(scope["headers"])
        # Host protection also precedes public login endpoints (DNS rebinding).
        authority = headers.get(b"host", b"").decode()
        host = authority.split(":")[0]
        allowed = (
            (authority == urlsplit(self.public_origin).netloc)
            if self.public_origin
            else host in {"127.0.0.1", "localhost"}
        )
        if not allowed:
            return await Response(status_code=400)(scope, receive, send)
        public = path in {
            "/login",
            "/auth/login",
            "/auth/logout",
            "/auth.js",
            "/auth.css",
            "/theme.css",
            "/theme.js",
            "/favicon.svg",
        }
        agent = path.startswith("/v1/")  # independent read-only Bearer gateway
        authenticated = self.store.valid(cookie(scope))
        if not (public or agent or authenticated):
            response = (
                RedirectResponse("/login", status_code=303)
                if scope["method"] == "GET" and "text/html" in headers.get(b"accept", b"").decode()
                else JSONResponse({"error": "login_required"}, status_code=401)
            )
            return await response(scope, receive, send)
        if authenticated and not agent:
            if scope["method"] not in {"GET", "HEAD", "OPTIONS"}:
                origin = headers.get(b"origin", b"").decode()
                if origin != (self.public_origin or "http://" + authority):
                    return await Response(status_code=403)(scope, receive, send)
            if self.legacy_token:
                scope = dict(scope)
                scope["headers"] = [
                    (k, v) for k, v in scope["headers"] if k != b"x-ldi-review-session"
                ] + [(b"x-ldi-review-session", self.legacy_token.encode())]
        return await self.app(scope, receive, send)


def install_auth(app, cfg, legacy_token=None):
    store = AuthStore(cfg.data_root)
    app.add_middleware(
        BrowserGate, store=store, legacy_token=legacy_token, public_origin=cfg.public_origin
    )

    @app.get("/login", response_class=HTMLResponse)
    def login_page():
        return HTMLResponse(
            Path(__file__).with_name("login.html").read_text(),
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )

    @app.get("/auth.js")
    def script():
        return Response(
            Path(__file__).with_name("auth.js").read_text(), media_type="text/javascript"
        )

    @app.get("/auth.css")
    def styles():
        return Response(Path(__file__).with_name("auth.css").read_text(), media_type="text/css")

    @app.post("/auth/login")
    async def login(request: Request):
        if request.headers.get("origin") != (
            cfg.public_origin or str(request.base_url).rstrip("/")
        ):
            return Response(status_code=403)
        raw = b""
        async for part in request.stream():
            raw += part
            if len(raw) > 4096:
                return Response(status_code=413)
        try:
            body = json.loads(raw)
            password = body["password"]
            setup = body.get("setup")
            if (
                not isinstance(password, str)
                or not 1 <= len(password) <= 1024
                or (setup is not None and not isinstance(setup, str))
            ):
                raise ValueError()
        except (ValueError, KeyError, TypeError):
            return Response(status_code=422)
        from starlette.concurrency import run_in_threadpool

        token, status = await run_in_threadpool(store.login, password, setup)
        response = JSONResponse(
            {"ok": status == 200}, status_code=status, headers={"Cache-Control": "no-store"}
        )
        if token:
            response.set_cookie(
                COOKIE,
                token,
                max_age=LIFETIME,
                httponly=True,
                samesite="strict",
                path="/",
                secure=bool(cfg.public_origin),
            )
        return response

    @app.post("/auth/logout")
    def logout(request: Request):
        if request.headers.get("origin") != (
            cfg.public_origin or str(request.base_url).rstrip("/")
        ):
            return Response(status_code=403)
        store.logout(request.cookies.get(COOKIE, ""))
        response = JSONResponse({"ok": True})
        response.delete_cookie(
            COOKIE, path="/", secure=bool(cfg.public_origin), httponly=True, samesite="strict"
        )
        return response

    # Review mounts a catch-all agent gateway: auth routes must precede it.
    app.router.routes.sort(key=lambda route: getattr(route, "path", "") == "")
    return app
