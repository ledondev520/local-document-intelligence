from alembic import command
from alembic.config import Config
from sqlalchemy import select

from ldi.backup import restore, snapshot
from ldi.db import Document, Link, database
from ldi.intake import digest


def test_restore_separate_database_and_files(env, processed, tmp_path):
    cfg, sessions = env
    with sessions.begin() as s:
        doc = s.get(Document, processed)
        s.add(
            Link(
                document_id=doc.id,
                target="http://127.0.0.1:8000",
                remote_id=42,
                verified_sha256=doc.sha256,
            )
        )
    engine = sessions.kw["bind"]
    archive = tmp_path / "backup"
    snapshot(engine, cfg.data_root, archive)
    target, new_sessions = database("sqlite:///" + str(tmp_path / "restored.db"))
    config = Config("alembic.ini")
    with target.begin() as c:
        config.attributes["connection"] = c
        command.upgrade(config, "head")
    data = tmp_path / "restored-data"
    restore(target, data, archive)
    with new_sessions() as s:
        restored = s.get(Document, processed)
        assert digest(data / "originals" / (restored.sha256 + ".pdf")) == restored.sha256
        assert s.scalar(select(Link)).remote_id == 42
    target.dispose()
