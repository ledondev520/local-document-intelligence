"""Deterministic synthetic demo; explicitly uses a text-only fixture adapter, not Docling/LLM."""

import argparse
import json
import secrets
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import yaml
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from pypdf import PdfReader

from ldi.config import Principal, Settings
from ldi.db import database
from ldi.domain import Extraction, Source
from ldi.intake import Intake
from ldi.pipeline import Worker
from ldi.service import Service


class SyntheticExtractor:
    def extract(self, path, doc, output):
        sources = []
        for i, page in enumerate(PdfReader(path).pages):
            sources.append(
                Source(
                    id=str(uuid5(NAMESPACE_URL, doc.id + str(i))),
                    document_id=doc.id,
                    sha256=doc.sha256,
                    generation=doc.generation,
                    page=i + 1,
                    element=f"synthetic/page/{i}",
                    text=page.extract_text(),
                )
            )
        return Extraction(
            sources=sources,
            markdown="\n".join(s.text for s in sources),
            docling={"synthetic_demo": True},
        )


class SyntheticProposal:
    def classify(self, sources, taxonomy):
        return {
            "fields": {"title": "Synthetische Demo", "evidence": {"title": [sources[0].id]}},
            "coverage": {"complete": True, "sources": [s.id for s in sources]},
            "conflicts": [],
        }


def run(root):
    root.mkdir(parents=True, mode=0o700)  # never overwrite an existing demo
    inbox = root / "inbox"
    inbox.mkdir()
    repo = Path(__file__).resolve().parents[1]
    token = secrets.token_urlsafe(40)
    principal = Principal(
        actor="demo-reviewer", token=SecretStr(token), role="operator", domains={"unclassified"}
    )
    cfg = Settings(
        database_url=SecretStr("sqlite:///" + str(root / "ldi.db")),
        data_root=root / "data",
        inbox=inbox,
        taxonomy=repo / "config/taxonomy.example.yaml",
        principals=[principal],
        min_free_bytes=0,
    )
    config = cfg.model_dump(mode="json")
    config["database_url"] = cfg.database_url.get_secret_value()
    config["principals"][0]["token"] = token
    for name, value in [
        ("server.yaml", config),
        ("client.yaml", {"api_base": cfg.api_base, "client_token": token}),
    ]:
        path = root / name
        path.write_text(yaml.safe_dump(value))
        path.chmod(0o600)
    engine, sessions = database(cfg.database_url.get_secret_value())
    alembic = Config(str(repo / "alembic.ini"))
    with engine.begin() as c:
        alembic.attributes["connection"] = c
        command.upgrade(alembic, "head")
    path = inbox / "synthetic.pdf"
    path.write_bytes((repo / "tests/fixtures/01-text-de.pdf").read_bytes())
    document_id = Intake(cfg, sessions).ingest(path)["document_id"]
    worker = Worker(cfg, sessions, SyntheticExtractor(), SyntheticProposal())
    worker.once()
    worker.once()
    service = Service(cfg, sessions, None)
    service.review(document_id, principal, 0, "accept", "Synthetische Demonstration")
    print(
        json.dumps(
            {
                "demo_only": True,
                "document_id": document_id,
                "hits": service.search(principal, "Rechnung"),
                "server_config": str(root / "server.yaml"),
                "client_config": str(root / "client.yaml"),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    run(parser.parse_args().root.resolve())
