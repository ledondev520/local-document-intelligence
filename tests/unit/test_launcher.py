import json

import pytest
from filelock import FileLock

from ldi import launcher


def test_occupied_ports_never_start_or_stop_foreign_services(env, monkeypatch):
    cfg, _ = env
    monkeypatch.setattr(launcher, "load_settings", lambda: cfg)
    monkeypatch.setattr(launcher.signal, "signal", lambda *args: None)
    monkeypatch.setattr(launcher, "port_busy", lambda p: p == 8092)
    monkeypatch.setattr(
        launcher.subprocess, "run", lambda *args, **kwargs: pytest.fail("Docker darf nicht starten")
    )
    with pytest.raises(RuntimeError, match="8092"):
        launcher.launch()


def test_second_launch_reopens_existing_session(env, monkeypatch):
    cfg, _ = env
    folder = cfg.data_root / "launcher"
    folder.mkdir(parents=True)
    state = {"admin": "synthetic-admin", "review": "synthetic-review"}
    (folder / "session.json").write_text(json.dumps(state))
    seen = []
    monkeypatch.setattr(launcher, "load_settings", lambda: cfg)
    monkeypatch.setattr(launcher, "open_pages", lambda value, open_browser=True: seen.append(value))
    with FileLock(str(folder / "launcher.lock")):
        launcher.launch()
    assert seen == [state]


def test_no_browser_links_open_if_session_validation_fails(monkeypatch):
    import httpx

    class Client:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def get(self, *args, **kwargs):
            return httpx.Response(401, request=httpx.Request("GET", "http://127.0.0.1/"))

    monkeypatch.setattr(launcher.httpx, "Client", Client)
    monkeypatch.setattr(
        launcher.webbrowser, "open", lambda url: pytest.fail("Keinen ungültigen Link öffnen")
    )
    with pytest.raises(httpx.HTTPStatusError):
        launcher.open_pages({"admin": "bad", "review": "bad"})
