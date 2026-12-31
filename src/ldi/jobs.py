from __future__ import annotations

import random
import re
import time
from contextlib import contextmanager
from threading import Event, Thread

from sqlalchemy import or_, select, update

from ldi.db import Control, Document, Job


class LostLease(Exception):
    pass


class NeedsReview(Exception):
    pass


class Queue:
    def __init__(self, sessions, lease_seconds=90, max_attempts=5, clock=time.time):
        self.sessions, self.lease_seconds, self.max_attempts, self.clock = (
            sessions,
            lease_seconds,
            max_attempts,
            clock,
        )

    def claim(self, owner):
        now = self.clock()
        with self.sessions.begin() as s:
            paused = s.get(Control, "paused")
            if paused and paused.value.get("enabled"):
                return None
            candidate = s.scalar(
                select(Job)
                .join(Document)
                .where(
                    Document.active.is_(True),
                    Job.generation == Document.generation,
                    Job.attempts < self.max_attempts,
                    or_(
                        (Job.state.in_(["pending", "retry_wait"])) & (Job.available <= now),
                        (Job.state == "running") & (Job.lease_until <= now),
                    ),
                )
                .order_by(Job.stage.like("embed:%"), Job.available, Job.created)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if candidate is None:
                # Expose exhausted crash-recovery jobs instead of leaving them silently running.
                s.execute(
                    update(Job)
                    .where(
                        Job.attempts >= self.max_attempts,
                        Job.state == "running",
                        Job.lease_until <= now,
                    )
                    .values(state="failed", error="attempts_exhausted")
                )
                return None
            result = s.execute(
                update(Job)
                .where(Job.id == candidate.id, Job.fence == candidate.fence)
                .values(
                    state="running",
                    owner=owner,
                    lease_until=now + self.lease_seconds,
                    fence=candidate.fence + 1,
                    attempts=candidate.attempts + 1,
                )
            )
            if result.rowcount != 1:
                return None
            s.refresh(candidate)
            return candidate

    def guard(self, s, job):
        current = s.scalar(select(Job).where(Job.id == job.id).with_for_update())
        doc = s.scalar(select(Document).where(Document.id == job.document_id).with_for_update())
        if (
            current is None
            or doc is None
            or current.state != "running"
            or current.owner != job.owner
            or current.fence != job.fence
            or current.lease_until <= self.clock()
            or doc.generation != job.generation
            or not doc.active
        ):
            raise LostLease()
        return current, doc

    def heartbeat(self, job):
        with self.sessions.begin() as s:
            current, _ = self.guard(s, job)
            current.lease_until = self.clock() + self.lease_seconds

    @contextmanager
    def keepalive(self, job):
        stopped = Event()

        def beat():
            while not stopped.wait(self.lease_seconds / 3):
                try:
                    self.heartbeat(job)
                except Exception:
                    return

        thread = Thread(target=beat, daemon=True)
        thread.start()
        try:
            yield
        finally:
            stopped.set()
            thread.join(timeout=2)

    def finish(self, job, mutation=lambda s, d: None, next_stages=()):
        with self.sessions.begin() as s:
            current, doc = self.guard(s, job)
            mutation(s, doc)
            current.state = "succeeded"
            current.error = None
            current.owner = None
            for stage in next_stages:
                if not s.scalar(
                    select(Job.id).where(
                        Job.document_id == doc.id,
                        Job.generation == doc.generation,
                        Job.stage == stage,
                    )
                ):
                    s.add(Job(document_id=doc.id, generation=doc.generation, stage=stage))

    def fail(self, job, error):
        with self.sessions.begin() as s:
            current, _ = self.guard(s, job)
            current.error = type(error).__name__
            if (
                isinstance(error, NeedsReview)
                and error.args
                and re.fullmatch(r"[a-z0-9_]{1,80}", str(error.args[0]))
            ):
                current.error += ":" + str(
                    error.args[0]
                )  # Never persist remote responses/document text.
            current.owner = None
            if isinstance(error, NeedsReview):
                current.state = "needs_review"
            elif current.attempts >= self.max_attempts:
                current.state = "failed"
            else:
                current.state = "retry_wait"
                current.available = self.clock() + min(300, 2**current.attempts) + random.random()
