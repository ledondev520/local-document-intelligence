from ldi import cli


def test_watch_scan_suppresses_idle_results(monkeypatch):
    seen = []
    monkeypatch.setattr(cli, "output", seen.append)
    cli.emit_scan_result([], watch=True)
    assert seen == []


def test_one_shot_scan_keeps_empty_json_result(monkeypatch):
    seen = []
    monkeypatch.setattr(cli, "output", seen.append)
    cli.emit_scan_result([], watch=False)
    assert seen == [[]]


def test_watch_scan_emits_processed_results(monkeypatch):
    seen = []
    monkeypatch.setattr(cli, "output", seen.append)
    cli.emit_scan_result([{"state": "accepted"}], watch=True)
    assert seen == [[{"state": "accepted"}]]
