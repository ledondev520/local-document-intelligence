from __future__ import annotations

import hashlib
import json
import logging
import signal
import time

from sqlalchemy import select

from ldi.adapters.chat import Chat
from ldi.adapters.docling import DoclingAdapter
from ldi.adapters.paperless import Paperless
from ldi.db import Artifact, Document, Evidence, Job, Link, Outbox, Run, uid
from ldi.domain import Extraction, Taxonomy
from ldi.fingerprint import processing_fingerprint
from ldi.intake import atomic_write, digest
from ldi.jobs import LostLease, NeedsReview, Queue
from ldi.paperless_catalogue import resolve_catalogue


class Worker:
    def __init__(
        self, cfg, sessions, extractor=None, chat=None, paperless=None, fault=lambda point: None
    ):
        self.base_cfg = cfg
        self.cfg, self.sessions, self.fault = cfg, sessions, fault
        self.queue = Queue(sessions, cfg.lease_seconds, cfg.max_attempts)
        from ldi.ocr_consensus import ProductionExtractor

        self.extractor = extractor or ProductionExtractor(cfg)
        self.chat = chat or Chat(cfg)
        self.paperless = paperless or Paperless(cfg)
        self.taxonomy = Taxonomy(cfg.taxonomy)
        self.owner, self.stopped = uid(), False

    def once(self):
        from ldi.model_defaults import effective_settings

        self.cfg = effective_settings(self.base_cfg)
        if isinstance(self.chat, Chat):
            self.chat.cfg = self.cfg
        from ldi.ocr_consensus import ProductionExtractor

        if isinstance(self.extractor, ProductionExtractor):
            self.extractor.cfg = self.cfg
        self.taxonomy = Taxonomy(self.cfg.taxonomy)
        job = self.queue.claim(self.owner)
        if not job:
            return False
        started = time.monotonic()
        try:
            with self.queue.keepalive(job):
                with self.sessions() as s:
                    doc = s.get(Document, job.document_id)
                    run = s.get(Run, (doc.id, doc.generation))
                    if job.stage in {
                        "extract",
                        "classify",
                    } and run.fingerprint != processing_fingerprint(self.cfg, doc.sha256):
                        raise NeedsReview("configuration_changed_reprocess_required")
                if job.stage == "extract":
                    self.extract(job, doc)
                elif job.stage == "ocr:docling":
                    self.docling_check(job, doc)
                elif job.stage in {"classify", "classify:joint"}:
                    self.classify(job, doc)
                elif job.stage.startswith("embed:"):
                    from ldi.precompute import process

                    process(
                        self.cfg,
                        self.sessions,
                        job.document_id,
                        job.generation,
                        job.stage,
                        self.queue,
                        job,
                    )
                elif job.stage.startswith("sync:"):
                    self.sync(job, doc)
                elif job.stage == "archive":
                    self.archive(job, doc)
                else:
                    raise NeedsReview("unknown_stage")
        except LostLease:
            pass
        except Exception as exc:
            try:
                self.queue.fail(job, exc)
            except LostLease:
                pass
        logging.getLogger("ldi.jobs").info(
            json.dumps(
                {
                    "job_id": job.id,
                    "stage": job.stage,
                    "seconds": round(time.monotonic() - started, 3),
                }
            )
        )
        return True

    def run(self):
        def stop(*_):
            self.stopped = True

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        while not self.stopped:
            if not self.once():
                time.sleep(1)

    def extract(self, job, doc):
        root = self.cfg.data_root
        path = root / "originals" / (doc.sha256 + ".pdf")
        if not path.exists() or digest(path) != doc.sha256:
            raise NeedsReview("missing_original")
        folder = root / "artifacts" / doc.id / str(doc.generation) / str(job.fence)
        folder.mkdir(parents=True, exist_ok=True)
        # Across native workers, one OCR process at a time.
        extraction = self.extractor.extract(path, doc, folder / "provenance.json")
        if not extraction.sources or not any(s.text.strip() for s in extraction.sources):
            raise NeedsReview("empty_extraction")
        for source in extraction.sources:
            if (source.document_id, source.sha256, source.generation) != (
                doc.id,
                doc.sha256,
                doc.generation,
            ):
                raise NeedsReview("provenance_mismatch")
        data = {
            "provenance": extraction.model_dump_json().encode(),
            "docling": json.dumps(extraction.docling).encode(),
            "markdown": extraction.markdown.encode(),
        }
        artifacts = []
        for kind, content in data.items():
            path = folder / (kind + (".md" if kind == "markdown" else ".json"))
            atomic_write(path, content)
            artifacts.append(
                (kind, str(path.relative_to(root)), hashlib.sha256(content).hexdigest())
            )
        self.fault("artifacts_committed")

        def persist(s, d):
            for kind, path, sha in artifacts:
                s.add(
                    Artifact(
                        document_id=d.id,
                        generation=d.generation,
                        kind=kind,
                        relative_path=path,
                        sha256=sha,
                    )
                )
            for source in extraction.sources:
                s.add(
                    Evidence(
                        id=source.id,
                        document_id=d.id,
                        generation=d.generation,
                        page=source.page,
                        element=source.element,
                        text=source.text,
                        details=source.model_dump(mode="json"),
                    )
                )

        self.queue.finish(job, persist, ["classify"])

    def docling_check(self, job, doc):
        from ldi.ocr_consensus import tagged

        root = self.cfg.data_root
        original = root / "originals" / (doc.sha256 + ".pdf")
        if not original.exists() or digest(original) != doc.sha256:
            raise NeedsReview("missing_original")
        folder = root / "artifacts" / doc.id / str(doc.generation) / ("docling-" + str(job.fence))
        folder.mkdir(parents=True, exist_ok=True)
        cfg = self.cfg.model_copy(update={"full_page_ocr": True})
        result = tagged(
            DoclingAdapter(cfg).extract(original, doc, folder / "conversion.json"),
            "docling-check",
            doc,
        )
        # A manual recheck adds a separate proposal; it never replaces the saved review.
        try:
            combined = self.classification_sources(doc, include_docling=False)
            combined.sources.extend(result.sources)
            from ldi.ocr_consensus import classify_compared

            proposal = classify_compared(self.chat, combined, self.taxonomy)
            check = {
                "status": "completed"
                if proposal.get("coverage", {}).get("complete")
                else "incomplete",
                "secondary": proposal,
            }
        except Exception as exc:
            check = {"status": "incomplete", "error": type(exc).__name__}
        result.docling = {"raw": result.docling, "field_check": check}
        path = folder / "result.json"
        atomic_write(path, result.model_dump_json().encode())

        def persist(s, d):
            s.add(
                Artifact(
                    document_id=d.id,
                    generation=d.generation,
                    kind="docling-check",
                    relative_path=str(path.relative_to(root)),
                    sha256=digest(path),
                )
            )
            for source in result.sources:
                s.add(
                    Evidence(
                        id=source.id,
                        document_id=d.id,
                        generation=d.generation,
                        page=source.page,
                        element=source.element,
                        text=source.text,
                        details=source.model_dump(mode="json"),
                    )
                )

            if check.get("secondary") and d.review_status == "pending":
                d.proposal = check["secondary"]

        self.queue.finish(job, persist)

    def classification_sources(self, doc, include_docling=True):
        kinds = ["provenance", "docling-check"] if include_docling else ["provenance"]
        with self.sessions() as session:
            artifacts = list(
                session.scalars(
                    select(Artifact).where(
                        Artifact.document_id == doc.id,
                        Artifact.generation == doc.generation,
                        Artifact.kind.in_(kinds),
                    )
                )
            )
        primary = next((a for a in artifacts if a.kind == "provenance"), None)
        if primary is None:
            raise NeedsReview("missing_artifact")
        merged = None
        root = self.cfg.data_root.resolve()
        for artifact in sorted(artifacts, key=lambda a: a.kind != "provenance"):
            path = (root / artifact.relative_path).resolve()
            if (
                not path.is_relative_to(root)
                or not path.is_file()
                or digest(path) != artifact.sha256
            ):
                raise NeedsReview("missing_artifact")
            extraction = Extraction.model_validate_json(path.read_text())
            if any(
                (v.document_id, v.generation, v.sha256) != (doc.id, doc.generation, doc.sha256)
                for v in extraction.sources
            ):
                raise NeedsReview("provenance_mismatch")
            if merged is None:
                merged = extraction
            else:
                merged.sources.extend(extraction.sources)
        return merged

    def classify(self, job, doc):
        extraction = self.classification_sources(doc)
        from ldi.ocr_consensus import classify_compared

        proposal = classify_compared(self.chat, extraction, self.taxonomy)

        def persist(s, d):
            d.proposal = proposal
            # Human-approved fields and their source IDs survive reprocessing.
            if job.stage == "classify" and not d.fields:
                d.review_status = "pending"
            run = s.get(Run, (d.id, d.generation))
            run.coverage = proposal["coverage"]
            if d.review_status == "approved":
                from ldi.precompute import enqueue

                enqueue(s, d, self.cfg)

        self.queue.finish(job, persist)

    def archive(self, job, doc):
        target = self.cfg.paperless_base
        if not self.cfg.paperless_enabled:
            raise NeedsReview("archive_disabled")
        with self.sessions.begin() as s:
            self.queue.guard(s, job)
            if s.get(Link, (doc.id, target)):
                linked = True
            else:
                linked = False
            op = s.scalar(
                select(Outbox)
                .where(
                    Outbox.document_id == doc.id, Outbox.target == target, Outbox.kind == "upload"
                )
                .with_for_update()
            )
            if op is None:
                op = Outbox(id=uid(), document_id=doc.id, target=target, kind="upload")
                s.add(op)
                s.flush()
            state, task_id, op_id = op.state, op.task_id, op.id
        if linked:
            self.queue.finish(job)
            return
        if state == "pending":
            # Persist uncertainty BEFORE making the remote call. A crash cannot allow reposting.
            with self.sessions.begin() as s:
                self.queue.guard(s, job)
                op = s.get(Outbox, op_id)
                op.state, op.updated = "outcome_unknown", time.time()
            self.fault("before_upload")
            task_id = self.paperless.upload(
                self.cfg.data_root / "originals" / (doc.sha256 + ".pdf"), doc.id
            )
            self.fault("after_upload")
            with self.sessions.begin() as s:
                self.queue.guard(s, job)
                op = s.get(Outbox, op_id)
                op.task_id, op.state, op.updated = task_id, "polling", time.time()
            self.fault("task_committed")
            state = "polling"
        if state == "outcome_unknown":
            remote_id = self.paperless.reconcile(doc.sha256)
        elif state == "polling":
            try:
                remote_id = self.paperless.poll(task_id)
            except NeedsReview:
                remote_id = self.paperless.reconcile(doc.sha256)
            if remote_id is None:
                # Polls aren't failed attempts. Bound total task processing by elapsed time.
                with self.sessions.begin() as s:
                    current, _ = self.queue.guard(s, job)
                    op = s.get(Outbox, op_id)
                    if time.time() - op.updated > 86400:
                        raise NeedsReview("task_deadline")
                    current.state, current.available, current.owner = (
                        "retry_wait",
                        time.time() + 15,
                        None,
                    )
                    current.attempts = max(0, current.attempts - 1)
                return
        else:
            raise NeedsReview("outbox_state")
        if self.paperless.original_hash(remote_id) != doc.sha256:
            raise NeedsReview("archive_hash_mismatch")
        metadata = self.paperless.metadata(remote_id)

        def persist(s, d):
            s.add(
                Link(
                    document_id=d.id,
                    target=target,
                    remote_id=remote_id,
                    verified_sha256=d.sha256,
                    snapshot=metadata,
                )
            )
            op = s.get(Outbox, op_id)
            op.state = "succeeded"
            if d.review_status == "approved":
                s.add(Job(document_id=d.id, generation=d.generation, stage=f"sync:{d.revision}"))

        self.queue.finish(job, persist)

    def sync(self, job, doc):
        if not self.cfg.paperless_enabled:
            raise NeedsReview("archive_disabled")
        target = self.cfg.paperless_base
        revision = int(job.stage.split(":")[1])
        if doc.review_status != "approved" or doc.revision != revision:
            raise NeedsReview("stale_review")
        with self.sessions() as s:
            link = s.get(Link, (doc.id, target))
            if link is None:
                raise NeedsReview("archive_not_linked")
            op = s.scalar(
                select(Outbox).where(
                    Outbox.document_id == doc.id, Outbox.target == target, Outbox.kind == job.stage
                )
            )
        if op is None:
            current = self.paperless.metadata(link.remote_id)
            mapped = {}
            for field, category, remote in [
                ("correspondent", "correspondents", "correspondent"),
                ("type", "types", "document_type"),
            ]:
                value = doc.fields.get(field)
                if value and value != "unclassified":
                    mapped[remote] = resolve_catalogue(self, job, category, value)
            tag_ids = [
                resolve_catalogue(self, job, "tags", value) for value in doc.fields.get("tags", [])
            ]
            if "tags" in doc.fields:
                mapped["tags"] = tag_ids
            from ldi.paperless_fields import custom_values

            mapped["custom_fields"] = custom_values(self, job, doc.fields)
            desired = self.paperless.prepare_metadata(current, link.snapshot, doc.fields, mapped)
            with self.sessions.begin() as s:
                self.queue.guard(s, job)
                op = Outbox(
                    id=uid(),
                    document_id=doc.id,
                    target=target,
                    kind=job.stage,
                    state="outcome_unknown",
                    payload={
                        "owned_custom_fields": [v["field"] for v in mapped["custom_fields"]],
                        "before": current,
                        "desired": desired,
                        "owned_tags": sorted(
                            set(tag_ids)
                            - (
                                set(current.get("tags", []))
                                - set(link.snapshot.get("_ldi_tags", []))
                            )
                        ),
                    },
                )
                s.add(op)
        # PATCH is an idempotent desired-state update; GET checks ownership before retry.
        with self.sessions() as s:
            _, active = self.queue.guard(s, job)
            if active.revision != revision or active.review_status != "approved":
                raise NeedsReview("stale_review")
        result = self.paperless.apply_metadata(
            link.remote_id, op.payload["before"], op.payload["desired"]
        )

        def persist(s, d):
            if d.revision != revision:
                raise NeedsReview("review_changed_during_sync")
            result["_ldi_custom_fields"] = op.payload.get("owned_custom_fields", [])
            result["_ldi_tags"] = op.payload.get("owned_tags", [])
            s.get(Link, (d.id, target)).snapshot = result
            s.get(Outbox, op.id).state = "succeeded"

        self.queue.finish(job, persist)
