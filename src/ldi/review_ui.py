"""Browser review with a local session secret and existing API authorization."""

from __future__ import annotations

import hmac
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ldi.api import create_app
from ldi.web_routes import browser_hosts, page_html


class ReviewGateway:
    def __init__(self, app, session_token, principal):
        self.app, self.session_token, self.principal = app, session_token, principal

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope["headers"])
        supplied = headers.get(b"x-ldi-review-session", b"").decode("latin1")
        if not hmac.compare_digest(supplied, self.session_token):
            return await JSONResponse({"error": "review_session_required"}, status_code=401)(
                scope, receive, send
            )
        # Browser session can only act as this configured review principal, never as operator.
        scope = dict(scope)
        scope["headers"] = [
            (k, v)
            for k, v in scope["headers"]
            if k.lower() not in {b"authorization", b"x-ldi-review-session"}
        ] + [(b"authorization", ("Bearer " + self.principal.token.get_secret_value()).encode())]
        return await self.app(scope, receive, send)


class AgentGateway:
    """Nur Lese-API für ausdrücklich konfigurierte Lesekonten, keine Browserrolle."""

    def __init__(self, app, cfg):
        self.app, self.cfg = app, cfg

    async def __call__(self, scope, receive, send):
        import re

        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"]
        method = scope["method"]
        allowed = (method == "POST" and path == "/v1/ask") or (
            method == "GET"
            and (
                path in {"/v1/search", "/v1/knowledge/documents", "/v1/ready"}
                or re.fullmatch(r"/v1/documents/[0-9a-f-]{36}(?:/sources)?", path)
            )
        )
        if not allowed:
            return await JSONResponse({"error": "read_endpoint_required"}, status_code=404)(
                scope, receive, send
            )
        supplied = dict(scope["headers"]).get(b"authorization", b"").decode("latin1")
        permitted = any(
            p.role == "read"
            and hmac.compare_digest(supplied, "Bearer " + p.token.get_secret_value())
            for p in self.cfg.principals
        )
        if not permitted:
            return await JSONResponse({"error": "read_token_required"}, status_code=401)(
                scope, receive, send
            )
        return await self.app(scope, receive, send)


def create_review_app(cfg, sessions, session_token, principal, chat=None):
    if principal.role != "review" or principal not in cfg.principals:
        raise ValueError("Konfiguriertes Review-Konto erforderlich")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    from ldi.theme import install_theme

    install_theme(app)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=browser_hosts(cfg))

    @app.middleware("http")
    async def privacy(request, call_next):
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Frame-Options": "DENY",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; frame-src blob:; img-src 'self' blob:; object-src 'none'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'",
            }
        )
        return response

    @app.get("/", response_class=HTMLResponse)
    def page():
        return page_html(cfg, "review_ui.html")

    @app.get("/review.js")
    def javascript():
        from fastapi.responses import Response

        return Response(
            Path(__file__).with_name("review_ui.js").read_text(), media_type="text/javascript"
        )

    @app.get("/review.css")
    def styles():
        from fastapi.responses import Response

        return Response(
            Path(__file__).with_name("review_ui.css").read_text(), media_type="text/css"
        )

    @app.get("/ask", response_class=HTMLResponse)
    def ask_page():
        return page_html(cfg, "knowledge_ui.html")

    @app.get("/taxonomy", response_class=HTMLResponse)
    def taxonomy_page():
        return page_html(cfg, "taxonomy_ui.html")

    @app.get("/workspace.js")
    def workspace_js():
        from fastapi.responses import Response

        return Response(
            Path(__file__).with_name("workspace.js").read_text(), media_type="text/javascript"
        )

    @app.get("/workspace.css")
    def workspace_css():
        from fastapi.responses import Response

        return Response(
            Path(__file__).with_name("workspace.css").read_text(), media_type="text/css"
        )

    api = create_app(cfg, sessions, chat)
    app.mount("/backend", ReviewGateway(api, session_token, principal))
    app.mount("/", AgentGateway(api, cfg))
    return app
