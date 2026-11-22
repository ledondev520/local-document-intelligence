import hashlib
import json
import subprocess
import sys

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select

from ldi.adapters.paperless import Paperless
from ldi.db import Document, Job, database
from ldi.intake import Intake
from ldi.jobs import NeedsReview


@pytest.mark.parametrize("point", ["file_committed", "db_committed"])
def test_real_process_exit_recovery(env, pdf, point, tmp_path):
    cfg, sessions = env
    conf = tmp_path / "child.json"
    data = cfg.model_dump(mode="json")
    data["database_url"] = cfg.database_url.get_secret_value()
    conf.write_text(json.dumps(data))
    code = """import json,os,sys
from pathlib import Path
from ldi.config import Settings
from ldi.db import database
from ldi.intake import Intake
cfg=Settings.model_validate_json(Path(sys.argv[1]).read_text())
_,sessions=database(cfg.database_url.get_secret_value())
def fault(point):
    if point==sys.argv[3]: os._exit(71)
Intake(cfg,sessions,fault=fault).ingest(Path(sys.argv[2]))
"""
    result = subprocess.run(
        [sys.executable, "-c", code, str(conf), str(pdf), point], capture_output=True
    )
    assert result.returncode == 71
    Intake(cfg, sessions).ingest(pdf)
    with sessions() as s:
        assert s.scalar(select(func.count()).select_from(Document)) == 1
        assert s.scalar(select(func.count()).select_from(Job)) == 1


def test_migration_upgrade_previous(tmp_path):
    engine, _ = database("sqlite:///" + str(tmp_path / "migration.db"))
    cfg = Config("alembic.ini")
    with engine.begin() as c:
        cfg.attributes["connection"] = c
        command.upgrade(cfg, "0001")
        command.upgrade(cfg, "head")
        command.upgrade(cfg, "head")
    engine.dispose()


def test_metadata_retry_preserves_foreign_fields(env):
    cfg, _ = env
    state = {"id": 42, "title": "old", "tags": [7, 99], "correspondent": 12}
    patches = []

    def handler(request):
        if request.method == "PATCH":
            payload = json.loads(request.content)
            patches.append(payload)
            state.update(payload)
        return httpx.Response(200, json=state)

    remote = Paperless(
        cfg, httpx.Client(base_url=cfg.paperless_base, transport=httpx.MockTransport(handler))
    )
    before = dict(state)
    desired = remote.prepare_metadata(state, before, {"title": "approved"})
    remote.apply_metadata(42, before, desired)
    remote.apply_metadata(42, before, desired)
    assert len(patches) == 1
    assert state["tags"] == [7, 99] and state["correspondent"] == 12
    state["title"] = "human edit"
    with pytest.raises(NeedsReview):
        remote.apply_metadata(42, before, desired)


def test_unknown_multiple_archive_matches(env):
    cfg, _ = env

    def handler(request):
        if request.url.path.endswith("/download/"):
            return httpx.Response(200, content=b"pdf")
        return httpx.Response(200, json={"results": [{"id": 1}, {"id": 2}], "next": None})

    remote = Paperless(
        cfg, httpx.Client(base_url=cfg.paperless_base, transport=httpx.MockTransport(handler))
    )
    with pytest.raises(NeedsReview):
        remote.reconcile(hashlib.sha256(b"pdf").hexdigest())


def test_readonly_hermes_installer(tmp_path):
    from scripts.install_hermes_skill import install

    assert install(tmp_path) == "installed"
    assert install(tmp_path) == "already_installed"
    (tmp_path / "local-document-intelligence/SKILL.md").write_text("different")
    with pytest.raises(ValueError):
        install(tmp_path)
