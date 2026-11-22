import pytest
from sqlalchemy import select

from ldi.db import Document, Job
from ldi.jobs import NeedsReview
from ldi.service import Service


def test_empty_review_reports_failure_and_cannot_be_approved(processed, env, principal):
    cfg, sessions = env
    with sessions.begin() as s:
        d = s.get(Document, processed)
        d.proposal = {}
        job = s.scalar(select(Job).where(Job.document_id == processed, Job.stage == "classify"))
        job.state = "needs_review"
        job.error = "NeedsReview:no_supported_fields"
    service = Service(cfg, sessions, None)
    detail = service.review_detail(processed, principal)
    assert any(j["error"] == "NeedsReview:no_supported_fields" for j in detail["jobs"])
    with pytest.raises(NeedsReview, match="no_proposal_to_accept"):
        service.review(processed, principal, 0, "accept", "checked")
    with sessions() as s:
        assert s.get(Document, processed).review_status == "pending"
