from __future__ import annotations

import time
import uuid
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Float,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    event,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def uid() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    domain: Mapped[str] = mapped_column(String(80), default="unclassified")
    generation: Mapped[int] = mapped_column(default=1)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    review_status: Mapped[str] = mapped_column(default="pending")
    revision: Mapped[int] = mapped_column(default=0)
    fields: Mapped[dict] = mapped_column(JSON, default=dict)
    proposal: Mapped[dict] = mapped_column(JSON, default=dict)
    created: Mapped[float] = mapped_column(Float, default=time.time)


class ReviewDraft(Base):
    __tablename__ = "review_drafts"
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("documents.id"), primary_key=True
    )
    fields: Mapped[dict] = mapped_column(JSON, default=dict)
    reason: Mapped[str] = mapped_column(Text, default="")
    updated: Mapped[float] = mapped_column(Float, default=time.time)


class Occurrence(Base):
    __tablename__ = "source_occurrences"
    id: Mapped[str] = mapped_column(primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"))
    source: Mapped[str] = mapped_column(Text)
    observed: Mapped[float] = mapped_column(Float, default=time.time)
    __table_args__ = (UniqueConstraint("document_id", "source"),)


class Run(Base):
    __tablename__ = "pipeline_runs"
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), primary_key=True)
    generation: Mapped[int] = mapped_column(primary_key=True)
    fingerprint: Mapped[str] = mapped_column(Text)
    coverage: Mapped[dict] = mapped_column(JSON, default=dict)


class Job(Base):
    __tablename__ = "stage_jobs"
    id: Mapped[str] = mapped_column(primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"))
    generation: Mapped[int]
    stage: Mapped[str]
    state: Mapped[str] = mapped_column(default="pending", index=True)
    owner: Mapped[str | None]
    lease_until: Mapped[float] = mapped_column(Float, default=0)
    fence: Mapped[int] = mapped_column(default=0)
    attempts: Mapped[int] = mapped_column(default=0)
    available: Mapped[float] = mapped_column(Float, default=0)
    error: Mapped[str | None]
    created: Mapped[float] = mapped_column(Float, default=time.time)
    __table_args__ = (UniqueConstraint("document_id", "generation", "stage"),)


class Artifact(Base):
    __tablename__ = "artifacts"
    id: Mapped[str] = mapped_column(primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"))
    generation: Mapped[int]
    kind: Mapped[str]
    relative_path: Mapped[str]
    sha256: Mapped[str]
    __table_args__ = (UniqueConstraint("document_id", "generation", "kind"),)


class Evidence(Base):
    __tablename__ = "evidence"
    id: Mapped[str] = mapped_column(primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), index=True)
    generation: Mapped[int]
    page: Mapped[int]
    element: Mapped[str]
    text: Mapped[str] = mapped_column(Text)
    details: Mapped[dict] = mapped_column(JSON, default=dict)


class Review(Base):
    __tablename__ = "reviews"
    id: Mapped[str] = mapped_column(primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"))
    revision: Mapped[int]
    actor: Mapped[str]
    reason: Mapped[str]
    before: Mapped[dict] = mapped_column(JSON)
    after: Mapped[dict] = mapped_column(JSON)
    created: Mapped[float] = mapped_column(Float, default=time.time)
    __table_args__ = (UniqueConstraint("document_id", "revision"),)


class Outbox(Base):
    __tablename__ = "outbox_operations"
    id: Mapped[str] = mapped_column(primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"))
    target: Mapped[str]
    kind: Mapped[str] = mapped_column(default="upload")
    state: Mapped[str] = mapped_column(default="pending")
    task_id: Mapped[str | None]
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    updated: Mapped[float] = mapped_column(Float, default=time.time)
    __table_args__ = (UniqueConstraint("document_id", "target", "kind"),)


class Link(Base):
    __tablename__ = "paperless_links"
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), primary_key=True)
    target: Mapped[str] = mapped_column(primary_key=True)
    remote_id: Mapped[int]
    verified_sha256: Mapped[str]
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict)


class Audit(Base):
    __tablename__ = "audit_events"
    id: Mapped[str] = mapped_column(primary_key=True, default=uid)
    actor: Mapped[str]
    action: Mapped[str]
    document_id: Mapped[str | None]
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created: Mapped[float] = mapped_column(Float, default=time.time)


class Control(Base):
    __tablename__ = "controls"
    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)


def database(url: str):
    kwargs: dict[str, Any] = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    engine = create_engine(url, **kwargs)
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def setup(dbapi, _):
            dbapi.execute("PRAGMA foreign_keys=ON")
            dbapi.execute("PRAGMA journal_mode=WAL")

    return engine, sessionmaker(engine, expire_on_commit=False)
