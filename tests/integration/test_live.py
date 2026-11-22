"""Explicit live gates: a skipped external acceptance is never reported as passed."""

import os
import sys
from pathlib import Path

import pytest


@pytest.mark.live
def test_native_mac_ocr():
    if sys.platform != "darwin":
        pytest.skip("macOS OCR requires macOS")
    if os.environ.get("LDI_LIVE_OCR") != "1":
        pytest.skip("LDI_LIVE_OCR=1 required; native Vision needs desktop access")
    from scripts.ocr_smoke import run

    result = run(Path("tests/fixtures/03-scan.pdf"))
    assert result["contains_invoice"] and result["contains_number"]


@pytest.mark.live
def test_full_docling(env, pdf):
    root = os.environ.get("LDI_DOCLING_ARTIFACTS")
    if not root:
        pytest.skip("No explicitly configured Docling layout/TableFormer artifacts")
    from ldi.adapters.docling import convert
    from ldi.intake import digest

    result = convert(
        pdf, "11111111-1111-4111-8111-111111111111", digest(pdf), 1, root, ["de-DE", "en-US"]
    )
    assert result.sources and result.docling
    assert all(s.page == 1 for s in result.sources)


@pytest.mark.live
def test_postgres_migration_and_fts():
    url = os.environ.get("LDI_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("No isolated PostgreSQL test DSN")
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect, text

    from ldi.db import database

    engine, _ = database(url)
    assert engine.dialect.name == "postgresql"
    if inspect(engine).get_table_names():
        pytest.fail("Use a NEW empty isolated test database")
    cfg = Config("alembic.ini")
    with engine.begin() as c:
        cfg.attributes["connection"] = c
        command.upgrade(cfg, "0001")
        command.upgrade(cfg, "head")
        assert c.scalar(
            text(
                "SELECT to_tsvector('simple', 'Rechnung Test') @@ plainto_tsquery('simple', 'Rechnung')"
            )
        )
    engine.dispose()


@pytest.mark.live
def test_paperless_schema_readonly():
    if os.environ.get("LDI_LIVE_PAPERLESS") != "1":
        pytest.skip("No isolated Paperless instance configured")
    from ldi.adapters.paperless import Paperless
    from ldi.config import load_settings

    client = Paperless(load_settings()).client
    response = client.get("/api/schema/", headers={"Accept": "application/json"})
    response.raise_for_status()
    assert "/api/documents/post_document/" in response.json()["paths"]
