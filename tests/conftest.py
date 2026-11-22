from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr

from ldi.config import Principal, Settings
from ldi.db import database
from ldi.domain import Extraction, Source

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def env(tmp_path):
    cfg = Settings(
        database_url=SecretStr("sqlite:///" + str(tmp_path / "test.db")),
        data_root=tmp_path / "data",
        inbox=tmp_path / "inbox",
        taxonomy=ROOT / "config/taxonomy.example.yaml",
        stable_seconds=0,
        min_free_bytes=0,
    )
    cfg.inbox.mkdir()
    engine, sessions = database(cfg.database_url.get_secret_value())
    config = Config(str(ROOT / "alembic.ini"))
    with engine.begin() as c:
        config.attributes["connection"] = c
        command.upgrade(config, "head")
    yield cfg, sessions
    engine.dispose()


@pytest.fixture
def principal():
    return Principal(
        actor="test", token=SecretStr("t" * 32), role="operator", domains={"unclassified"}
    )


@pytest.fixture
def pdf(env):
    cfg, _ = env
    target = cfg.inbox / "synthetic.pdf"
    target.write_bytes((ROOT / "tests/fixtures/01-text-de.pdf").read_bytes())
    return target


class FakeExtractor:
    def extract(self, path, doc, output):
        source = Source(
            id=str(uuid5(NAMESPACE_URL, doc.id + str(doc.generation))),
            document_id=doc.id,
            sha256=doc.sha256,
            generation=doc.generation,
            page=1,
            element="#/texts/0",
            text="Invoice 10 EUR synthetic",
        )
        return Extraction(sources=[source], markdown=source.text, docling={"fake": True})


class FakeChat:
    def classify(self, sources, taxonomy):
        return {
            "fields": {"title": "Invoice", "evidence": {"title": [sources[0].id]}},
            "coverage": {"complete": True, "sources": [s.id for s in sources]},
            "conflicts": [],
        }


@pytest.fixture
def processed(env, pdf):
    from ldi.intake import Intake
    from ldi.pipeline import Worker

    cfg, sessions = env
    doc = Intake(cfg, sessions).ingest(pdf)["document_id"]
    worker = Worker(cfg, sessions, extractor=FakeExtractor(), chat=FakeChat())
    assert worker.once()
    assert worker.once()
    return doc
