"""Authentifizierte, persistente Apple-OCR-Aufträge; keine Modell-Downloads."""

from __future__ import annotations

import hashlib
import json
import secrets
import ssl
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import httpx
from fastapi import FastAPI, HTTPException, Request
from filelock import FileLock
from pydantic import BaseModel, Field

from ldi.domain import Extraction
from ldi.intake import atomic_write
from ldi.jobs import NeedsReview


class OCRRequest(BaseModel):
    document_id: str = Field(pattern=r"^[0-9a-f-]{36}$")
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    generation: int = Field(ge=1)
    mode: str = Field(default="docling", pattern="^(docling|direct)$")
    force: bool
    languages: list[str] = Field(min_length=1, max_length=10)

    def key(self):
        # Preserve pre-existing Docling job/outbox keys, including uncertain uploads.
        payload = self.model_dump_json(exclude={"mode"} if self.mode == "docling" else set())
        return hashlib.sha256(payload.encode()).hexdigest()


def remote_extract(cfg, path, doc, mode="docling"):
    meta = OCRRequest(
        document_id=doc.id,
        sha256=doc.sha256,
        generation=doc.generation,
        force=cfg.full_page_ocr,
        mode=mode,
        languages=cfg.languages,
    )
    key = meta.key()
    root = cfg.data_root / "apple-ocr-outbox"
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    record = root / (key + ".json")
    verify = ssl.create_default_context(cafile=str(cfg.apple_ocr_ca)) if cfg.apple_ocr_ca else True
    with (
        FileLock(str(record) + ".lock"),
        httpx.Client(
            base_url=cfg.apple_ocr_url,
            verify=verify,
            trust_env=False,
            headers={"Authorization": "Bearer " + cfg.apple_ocr_token.get_secret_value()},
            timeout=cfg.http_timeout,
            follow_redirects=False,
        ) as client,
    ):
        if record.exists():
            prior = json.loads(record.read_text())
            if prior.get("endpoint") != cfg.apple_ocr_url:
                raise NeedsReview("apple_ocr_endpoint_changed_reconcile_required")
        else:
            prior = {
                "state": "prepared",
                "endpoint": cfg.apple_ocr_url,
                "key": key,
                "request": meta.model_dump(),
            }
            atomic_write(record, json.dumps(prior).encode())
        response = client.get("/jobs/" + key)
        if response.status_code == 404:
            if prior["state"] != "prepared":
                raise NeedsReview("apple_ocr_unknown_outcome_reconcile_required")
            # Persist BEFORE transmission. Unknown outcomes are reconciled by GET only.
            prior["state"] = "submitted"
            atomic_write(record, json.dumps(prior).encode())
            with Path(path).open("rb") as source:
                response = client.put(
                    "/jobs/" + key,
                    content=source,
                    headers={
                        "X-LDI-OCR-Metadata": meta.model_dump_json(),
                        "Content-Type": "application/pdf",
                    },
                )
        response.raise_for_status()
        deadline = time.monotonic() + cfg.process_timeout
        while True:
            status = response.json()
            if status.get("state") == "completed":
                with client.stream("GET", "/jobs/" + key + "/result") as stream:
                    stream.raise_for_status()
                    payload = bytearray()
                    for chunk in stream.iter_bytes():
                        payload.extend(chunk)
                        if len(payload) > 256 * 1024 * 1024:
                            raise NeedsReview("apple_ocr_result_too_large")
                result = Extraction.model_validate_json(payload)
                if not result.sources or any(
                    (s.document_id, s.sha256, s.generation) != (doc.id, doc.sha256, doc.generation)
                    for s in result.sources
                ):
                    raise NeedsReview("apple_ocr_source_mismatch")
                prior["state"] = "completed"
                atomic_write(record, json.dumps(prior).encode())
                return result
            if status.get("state") == "failed":
                raise NeedsReview("apple_ocr_failed_review_required")
            if status.get("state") not in {"queued", "running"}:
                raise NeedsReview("apple_ocr_invalid_state")
            if time.monotonic() >= deadline:
                raise NeedsReview("apple_ocr_pending_reconcile_required")
            time.sleep(1)
            response = client.get("/jobs/" + key)
            response.raise_for_status()


def create_apple_app(cfg, adapter_factory=None):
    from ldi.adapters.docling import DoclingAdapter

    factory = adapter_factory or DoclingAdapter
    if len(cfg.apple_ocr_token.get_secret_value()) < 32:
        raise ValueError("Privates Apple-OCR-Token fehlt")
    root = cfg.data_root / "apple-ocr-jobs"
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    pool = ThreadPoolExecutor(max_workers=1)

    def save(folder, state):
        atomic_write(folder / "status.json", json.dumps({"state": state}).encode())

    def execute(folder, meta):
        save(folder, "running")
        try:
            source = folder / "input.pdf"
            check = subprocess.run(
                [sys.executable, "-m", "ldi.pdfcheck", str(source), str(cfg.max_pages)],
                capture_output=True,
                timeout=60,
            )
            if check.returncode:
                raise ValueError("invalid_pdf")
            local = cfg.model_copy(
                update={
                    "apple_ocr_url": None,
                    "ocr_engine": "apple",
                    "full_page_ocr": meta.force,
                    "languages": meta.languages,
                }
            )
            from ldi.adapters.apple_vision import AppleVisionAdapter

            selected = factory if meta.mode == "docling" or adapter_factory else AppleVisionAdapter
            result = selected(local).extract(
                source,
                SimpleNamespace(
                    id=meta.document_id, sha256=meta.sha256, generation=meta.generation
                ),
                folder / "conversion.json",
            )
            atomic_write(folder / "result.json", result.model_dump_json().encode())
            save(folder, "completed")
        except Exception:
            save(folder, "failed")
        finally:
            (folder / "input.pdf").unlink(missing_ok=True)
            (folder / "conversion.json").unlink(missing_ok=True)

    @asynccontextmanager
    async def lifespan(app):
        with FileLock(str(root / "service.lock"), timeout=0):
            # No automatic re-execution of interrupted remote work.
            for folder in root.iterdir():
                status = folder / "status.json"
                if folder.is_dir() and status.exists():
                    if json.loads(status.read_text())["state"] in {"queued", "running"}:
                        save(folder, "failed")
                        (folder / "input.pdf").unlink(missing_ok=True)
            try:
                yield
            finally:
                pool.shutdown(wait=True)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def authenticate(request, call_next):
        from fastapi.responses import Response

        expected = "Bearer " + cfg.apple_ocr_token.get_secret_value()
        if not secrets.compare_digest(
            request.headers.get("authorization", "").encode(), expected.encode()
        ):
            return Response(status_code=401)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    def folder_for(key):
        if len(key) != 64 or any(c not in "0123456789abcdef" for c in key):
            raise HTTPException(404)
        return root / key

    @app.get("/jobs/{key}")
    def status(key: str):
        folder = folder_for(key)
        if not (folder / "status.json").exists():
            raise HTTPException(404)
        return json.loads((folder / "status.json").read_text())

    @app.get("/jobs/{key}/result")
    def result(key: str):
        from fastapi.responses import FileResponse

        folder = folder_for(key)
        if status(key)["state"] != "completed":
            raise HTTPException(409)
        return FileResponse(folder / "result.json", media_type="application/json")

    @app.put("/jobs/{key}", status_code=202)
    async def submit(key: str, request: Request):
        folder = folder_for(key)
        try:
            meta = OCRRequest.model_validate_json(request.headers.get("x-ldi-ocr-metadata", ""))
        except ValueError:
            raise HTTPException(422) from None
        if meta.key() != key:
            raise HTTPException(422)
        # Limit total pending work, not just concurrently executing work.
        with FileLock(str(root / "submission.lock"), timeout=0):
            if (folder / "status.json").exists():
                return status(key)
            active = sum(
                json.loads(p.read_text())["state"] in {"queued", "running"}
                for p in root.glob("*/status.json")
            )
            if active >= 4:
                raise HTTPException(429)
            folder.mkdir(exist_ok=True, mode=0o700)
            source = folder / "input.pdf"
            size = 0
            digest = hashlib.sha256()
            try:
                with source.open("wb") as output:
                    source.chmod(0o600)
                    async for chunk in request.stream():
                        size += len(chunk)
                        if size > cfg.max_bytes:
                            raise HTTPException(413)
                        digest.update(chunk)
                        output.write(chunk)
                    output.flush()
                    import os

                    os.fsync(output.fileno())
                if digest.hexdigest() != meta.sha256:
                    raise HTTPException(422)
                atomic_write(folder / "request.json", meta.model_dump_json().encode())
                save(folder, "queued")
                pool.submit(execute, folder, meta)
            except BaseException:
                source.unlink(missing_ok=True)
                raise
        return {"state": "queued"}

    return app


def main():
    import argparse
    import os

    import uvicorn

    from ldi.config import load_settings

    parser = argparse.ArgumentParser(description="Apple-OCR-Dienst auf dem Büro-Mac")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8094)
    parser.add_argument("--cert", type=Path)
    parser.add_argument("--key", type=Path)
    args = parser.parse_args()
    if sys.platform != "darwin":
        parser.error("Apple OCR benötigt macOS")
    if args.host not in {"127.0.0.1", "localhost"} and not (args.cert and args.key):
        parser.error("LAN-Zugriff benötigt TLS-Zertifikat und privaten Schlüssel")
    os.umask(0o077)
    uvicorn.run(
        create_apple_app(load_settings()),
        host=args.host,
        port=args.port,
        ssl_certfile=str(args.cert) if args.cert else None,
        ssl_keyfile=str(args.key) if args.key else None,
        proxy_headers=False,
        access_log=False,
    )


if __name__ == "__main__":
    main()
