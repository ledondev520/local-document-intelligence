from ldi.document_formats import accepts_inbox_path, format_for_path
from ldi.intake import Intake


def test_routing_does_not_enable_planned_or_unknown_formats():
    assert accepts_inbox_path("SCAN.PDF")
    assert format_for_path("Brief.Pages").key == "pages"
    for name in ("brief.docx", "scan.png", "brief.pages", "brief.odt", "x.exe", "x.pdf.exe"):
        assert not accepts_inbox_path(name)


def test_disabled_formats_stay_in_inbox(env):
    cfg, sessions = env
    path = cfg.inbox / "brief.docx"
    path.write_bytes(b"synthetic unsupported input")
    intake = Intake(cfg, sessions, clock=lambda: 100)
    assert intake.scan() == []
    assert path.exists()
    assert not list((cfg.data_root / "spool").iterdir())
