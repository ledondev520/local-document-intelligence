import json
from unittest.mock import Mock

import pytest

from scripts.mac_ocr import manage


def test_mac_failed_start_restores_previous_service(tmp_path, monkeypatch):
    previous = tmp_path / "old"
    previous.mkdir()
    current = tmp_path / "current"
    current.symlink_to(previous)
    new = tmp_path / "new"
    monkeypatch.setattr(manage, "BASE", tmp_path)
    monkeypatch.setattr(manage, "CURRENT", current)
    monkeypatch.setattr(manage.subprocess, "run", Mock())
    start = Mock(side_effect=[RuntimeError("test"), None])
    monkeypatch.setattr(manage, "start", start)
    with pytest.raises(RuntimeError):
        manage.activate(new)
    assert current.resolve() == previous
    assert [c.args[0] for c in start.call_args_list] == [new, previous]


def test_mac_busy(tmp_path, monkeypatch):
    monkeypatch.setattr(manage, "BASE", tmp_path)
    monkeypatch.setattr(manage, "AGENT", tmp_path / "test.plist")
    monkeypatch.setattr(manage, "CURRENT", tmp_path / "current")
    path = tmp_path / "data/apple-ocr-jobs/test"
    path.mkdir(parents=True)
    (path / "status.json").write_text(json.dumps({"state": "running"}))
    with pytest.raises(SystemExit, match="laufende OCR"):
        manage.activate(tmp_path / "new")


@pytest.mark.parametrize("ip", ["127.0.0.1", "0.0.0.0", "8.8.8.8"])
def test_mac_only_private_ip(ip):
    with pytest.raises(SystemExit):
        manage.configure(ip)


def test_update_rejects_bad_digest(monkeypatch, tmp_path):
    (tmp_path / "BUILD").write_text("1")
    monkeypatch.setattr(manage, "CURRENT", tmp_path)
    item = dict(
        name="LDI-Mac-OCR-2.zip",
        browser_download_url=f"https://github.com/{manage.REPO}/releases/download/v2/LDI-Mac-OCR-2.zip",
        digest="wrong",
    )
    response = json.dumps([dict(draft=False, assets=[item])])
    monkeypatch.setattr(
        manage, "run", Mock(side_effect=[Mock(stdout=response), Mock(stdout=b"untrusted")])
    )
    with pytest.raises(SystemExit, match="Prüfsumme"):
        manage.update()
