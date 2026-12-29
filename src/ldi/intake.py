from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

from filelock import FileLock
from sqlalchemy import select

from ldi.db import Artifact, Audit, Control, Document, Job, Occurrence, Run, uid
from ldi.document_formats import accepts_inbox_path
from ldi.fingerprint import processing_fingerprint


def digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fsync_dir(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + "." + uid() + ".tmp")
    try:
        with temporary.open("xb") as f:
            os.chmod(temporary, 0o600)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, path)
        fsync_dir(path.parent)
    finally:
        temporary.unlink(missing_ok=True)


def open_inbox_file(inbox: Path, path: Path):
    """Open relative to directory descriptors; reject symlinks in every component."""
    relative = path.absolute().relative_to(inbox)
    if not relative.parts or any(part in {".", ".."} for part in relative.parts):
        raise ValueError("path_not_allowed")
    directory = os.open(inbox, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in relative.parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            os.close(directory)
            directory = child
        return os.open(
            relative.parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory
        )
    finally:
        os.close(directory)


class Intake:
    def __init__(self, settings, sessions, clock=time.time, fault=lambda point: None):
        self.cfg, self.sessions, self.clock, self.fault = settings, sessions, clock, fault
        self.observed = {}
        for folder in ("originals", "spool", "quarantine", "artifacts", "locks"):
            (settings.data_root / folder).mkdir(parents=True, exist_ok=True, mode=0o700)

    def scan(self):
        result: list[dict] = []
        with self.sessions() as session:
            paused = session.get(Control, "paused")
            if paused and paused.value.get("enabled"):
                return result
        folder = self.cfg.inbox / "ingested"
        folder.mkdir(mode=0o700, exist_ok=True)
        if folder.is_symlink():
            raise ValueError("unsafe_ingested_directory")
        for path in self.cfg.inbox.rglob("*"):
            if path.is_relative_to(self.cfg.inbox / "ingested") or not accepts_inbox_path(path):
                continue
            try:
                st = path.lstat()
                mark = (st.st_size, st.st_mtime_ns)
                prior = self.observed.get(str(path))
                if prior is None or prior[0] != mark:
                    self.observed[str(path)] = (mark, self.clock())
                    continue
                if self.clock() - prior[1] >= self.cfg.stable_seconds:
                    key = "scan:" + hashlib.sha256(str(path).encode()).hexdigest()
                    signature = [st.st_size, st.st_mtime_ns, st.st_ino]
                    with self.sessions() as session:
                        checkpoint = session.get(Control, key)
                        if (
                            checkpoint
                            and checkpoint.value.get("signature") == signature
                            and checkpoint.value.get("state") != "accepted"
                        ):
                            continue
                    outcome = self.ingest(path)
                    if outcome["state"] == "accepted":
                        self.move_ingested(path, outcome["document_id"])
                    result.append(outcome)
                    with self.sessions.begin() as session:
                        session.merge(
                            Control(
                                key=key, value={"signature": signature, "state": outcome["state"]}
                            )
                        )
            except (OSError, ValueError):
                result.append({"state": "deferred"})
        return result

    def move_ingested(self, path: Path, document_id: str):
        """Archive a scanner input only after its durable original and DB entry exist."""
        folder = self.cfg.inbox / "ingested"
        folder.mkdir(mode=0o700, exist_ok=True)
        if folder.is_symlink() or folder.resolve() != self.cfg.inbox / "ingested":
            raise ValueError("unsafe_ingested_directory")
        with self.sessions() as session:
            doc = session.get(Document, document_id)
            if doc is None:
                raise ValueError("missing_document")
            sha = doc.sha256
        original = self.cfg.data_root / "originals" / (sha + ".pdf")
        if digest(original) != sha:
            raise ValueError("original_corrupt")
        # Hard-link creation is atomic and never overwrites an existing filename.
        # On failure the input remains available; a later scan retries the move.
        with os.fdopen(open_inbox_file(self.cfg.inbox, path), "rb") as source:
            before = os.fstat(source.fileno())
            if hashlib.file_digest(source, "sha256").hexdigest() != sha:
                raise ValueError("source_changed")
            target = folder / path.name
            while True:
                try:
                    os.link(path, target, follow_symlinks=False)
                    break
                except FileExistsError:
                    target = folder / (path.stem + "-" + uid() + path.suffix)
            linked = target.lstat()
            current = path.lstat()
            if (
                not stat.S_ISREG(linked.st_mode)
                or (linked.st_dev, linked.st_ino) != (before.st_dev, before.st_ino)
                or (current.st_dev, current.st_ino) != (before.st_dev, before.st_ino)
                or digest(target) != sha
            ):
                target.unlink()
                raise ValueError("source_changed")
            fsync_dir(folder)
            path.unlink()
            fsync_dir(path.parent)
        self.observed.pop(str(path), None)

    def ingest(self, path):
        path = Path(path)
        if path.is_symlink() or not path.resolve().is_relative_to(self.cfg.inbox):
            return self.quarantine("path_not_allowed")
        if shutil.disk_usage(self.cfg.data_root).free < self.cfg.min_free_bytes:
            raise OSError("disk_budget")
        before = path.stat()
        if not stat.S_ISREG(before.st_mode):
            return self.quarantine("not_regular_file")
        if before.st_size > self.cfg.max_bytes:
            return self.quarantine("size_limit")
        spool = self.cfg.data_root / "spool" / (uid() + ".pdf")
        h = hashlib.sha256()
        try:
            fd = open_inbox_file(self.cfg.inbox, path)
            with os.fdopen(fd, "rb") as source, spool.open("xb") as dest:
                opened = os.fstat(source.fileno())
                if not stat.S_ISREG(opened.st_mode):
                    raise ValueError("not_regular_file")
                if (opened.st_ino, opened.st_dev) != (before.st_ino, before.st_dev):
                    raise ValueError("source_changed")
                count = 0
                while chunk := source.read(1024 * 1024):
                    count += len(chunk)
                    if count > self.cfg.max_bytes:
                        raise ValueError("size_limit")
                    h.update(chunk)
                    dest.write(chunk)
                dest.flush()
                os.fsync(dest.fileno())
            self.fault("copied")
            after = path.stat()
            if (before.st_size, before.st_mtime_ns, before.st_ino) != (
                after.st_size,
                after.st_mtime_ns,
                after.st_ino,
            ):
                raise ValueError("source_changed")
            # Parsing untrusted PDFs takes place in a bounded child process.
            check = subprocess.run(
                [sys.executable, "-m", "ldi.pdfcheck", str(spool), str(self.cfg.max_pages)],
                capture_output=True,
                timeout=self.cfg.process_timeout,
                check=False,
            )
            if check.returncode:
                return self.quarantine("invalid_encrypted_or_page_limit", spool)
            sha = h.hexdigest()
            with FileLock(str(self.cfg.data_root / "locks" / (sha + ".lock"))):
                original = self.cfg.data_root / "originals" / (sha + ".pdf")
                if not original.exists():
                    os.chmod(spool, 0o600)
                    os.replace(spool, original)
                    fsync_dir(original.parent)
                elif digest(original) != sha:
                    raise ValueError("original_corrupt")
                self.fault("file_committed")
                with self.sessions.begin() as s:
                    doc = s.scalar(select(Document).where(Document.sha256 == sha))
                    if doc and doc.domain != self.cfg.intake_domain:
                        # Byte duplicates never grant access across domains.
                        return {"state": "domain_conflict"}
                    if doc is None:
                        doc = Document(id=uid(), sha256=sha, domain=self.cfg.intake_domain)
                        s.add(doc)
                        s.flush()
                        s.add(
                            Run(
                                document_id=doc.id,
                                generation=1,
                                fingerprint=processing_fingerprint(self.cfg, sha),
                            )
                        )
                        for stage in ["extract"] + (
                            ["archive"] if self.cfg.paperless_enabled else []
                        ):
                            s.add(Job(document_id=doc.id, generation=1, stage=stage))
                    if not s.scalar(
                        select(Occurrence.id).where(
                            Occurrence.document_id == doc.id, Occurrence.source == str(path)
                        )
                    ):
                        s.add(Occurrence(document_id=doc.id, source=str(path)))
                    s.add(
                        Audit(actor="local-intake", action="ingest", document_id=doc.id, details={})
                    )
                    result = {"state": "accepted", "document_id": doc.id}
                self.fault("db_committed")
                return result
        finally:
            spool.unlink(missing_ok=True)

    def quarantine(self, reason, spool=None):
        key = uid()
        if spool:
            os.replace(spool, self.cfg.data_root / "quarantine" / (key + ".pdf"))
        atomic_write(
            self.cfg.data_root / "quarantine" / (key + ".json"),
            json.dumps({"reason": reason}).encode(),
        )
        return {"state": "quarantine", "reason": reason}

    def reconcile(self):
        report: dict[str, list[str]] = {
            "orphan_originals": [],
            "missing_originals": [],
            "bad_artifacts": [],
            "orphan_artifacts": [],
            "spool": [],
        }
        with self.sessions() as s:
            docs = s.scalars(select(Document)).all()
            known = {d.sha256 for d in docs}
            for d in docs:
                p = self.cfg.data_root / "originals" / (d.sha256 + ".pdf")
                if not p.exists() or digest(p) != d.sha256:
                    report["missing_originals"].append(d.id)
            artifacts = s.scalars(select(Artifact)).all()
            paths = {a.relative_path for a in artifacts}
            for a in artifacts:
                p = self.cfg.data_root / a.relative_path
                if not p.exists() or digest(p) != a.sha256:
                    report["bad_artifacts"].append(a.id)
            for p in (self.cfg.data_root / "originals").glob("*.pdf"):
                if p.stem not in known:
                    report["orphan_originals"].append(p.name)
            for p in (self.cfg.data_root / "artifacts").rglob("*"):
                if p.is_file() and str(p.relative_to(self.cfg.data_root)) not in paths:
                    report["orphan_artifacts"].append(str(p.relative_to(self.cfg.data_root)))
            report["spool"] = [p.name for p in (self.cfg.data_root / "spool").iterdir()]
        return report
