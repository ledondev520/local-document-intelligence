import pytest

from ldi.db import Document, Link
from ldi.service import Forbidden, Service


def test_read_reference_links_require_matching_archive(env, processed, principal):
    cfg, sessions = env
    service = Service(cfg, sessions, None)
    assert service.status(processed, principal)['paperless_url'] is None
    with sessions.begin() as s:
        d = s.get(Document, processed)
        d.review_status = 'approved'
        s.add(Link(document_id=d.id, target=cfg.paperless_base, remote_id=42, verified_sha256=d.sha256))
    expected = cfg.paperless_base + '/documents/42/details'
    assert service.status(processed, principal)['paperless_url'] == expected
    assert service.sources(processed, principal)[0]['paperless_url'] == expected
    assert service.search(principal, '')[0]['paperless_url'] == expected
    with sessions.begin() as s:
        s.get(Link, (processed, cfg.paperless_base)).verified_sha256 = 'mismatch'
    assert service.sources(processed, principal)[0]['paperless_url'] is None
    assert service.search(principal, '')[0]['paperless_url'] is None
    with sessions.begin() as s:
        s.get(Document, processed).domain = 'other-private'
    assert service.search(principal, '') == []
    with pytest.raises(Forbidden):
        service.status(processed, principal)
