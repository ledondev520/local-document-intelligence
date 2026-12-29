from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from filelock import FileLock

from ldi.admin_ui import create_admin_app
from ldi.backup import probe_restore, snapshot, verify_manifest
from ldi.backup_control import BackupControl
from ldi.launcher import perform_backup
from ldi.runtime_guard import runtime_guard


def test_runtime_guard_blocks_other_process_connections(tmp_path):
    with runtime_guard(tmp_path):
        with runtime_guard(tmp_path):
            pass
        with pytest.raises(ValueError):
            with runtime_guard(tmp_path, exclusive=True):
                pytest.fail("Writer darf nicht starten")
    with runtime_guard(tmp_path, exclusive=True):
        with pytest.raises(ValueError):
            with runtime_guard(tmp_path):
                pytest.fail("Dienst darf nicht starten")


def test_request_recovery_and_destination_validation(env, tmp_path, monkeypatch):
    cfg, _ = env
    control = BackupControl(cfg)
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    monkeypatch.setattr(
        "ldi.stack_backup.resolve_secrets_directory", lambda explicit=None: str(secrets)
    )
    with pytest.raises(ValueError, match="Starter"):
        control.request(str(tmp_path))
    folder = cfg.data_root / "launcher"
    folder.mkdir()
    (folder / "backup-ready").write_text("1")
    with FileLock(str(folder / "launcher.lock")):
        for invalid in ("relative", str(tmp_path / "missing"), str(cfg.data_root)):
            with pytest.raises(ValueError):
                control.request(invalid)
        job = control.request(str(tmp_path))
        assert job["state"] == "queued"
        with pytest.raises(ValueError, match="bereits"):
            control.request(str(tmp_path))
        control.recover()
        assert control.history()[0]["state"] == "interrupted"
        assert not Path(job["destination"]).exists()
    assert not control.managed()


def test_snapshot_tampering_extra_file_symlink_and_restore(env, processed, tmp_path):
    cfg, sessions = env
    root = tmp_path / "snapshot"
    snapshot(sessions.kw["bind"], cfg.data_root, root)
    assert probe_restore(root)["rows"]["documents"] == 1
    extra = root / "unexpected"
    extra.write_text("unlisted")
    with pytest.raises(ValueError, match="Dateiumfang"):
        verify_manifest(root)
    extra.unlink()
    original = next((root / "originals").iterdir())
    content = original.read_bytes()
    original.write_bytes(content + b"changed")
    with pytest.raises(ValueError, match="integrit"):
        verify_manifest(root)
    original.write_bytes(content)
    original.unlink()
    external = tmp_path / "external"
    external.write_bytes(content)
    original.symlink_to(external)
    with pytest.raises(ValueError, match="Verknüpfung"):
        verify_manifest(root)


class Child:
    def __init__(self, stops=True):
        self.running = True
        self.stops = stops

    def poll(self):
        return None if self.running else 0

    def terminate(self):
        if self.stops:
            self.running = False

    def wait(self, timeout):
        if self.running:
            raise TimeoutError()


def test_launcher_preflight_failure_keeps_services_and_no_retry(env, tmp_path, monkeypatch):
    cfg, _ = env
    control = BackupControl(cfg)
    job = dict(id="synthetic", state="queued", created=1, destination=str(tmp_path / "backup"))
    child = Child()

    def fail(cfg, secrets_directory=None):
        raise ValueError("Test: Docker fehlt")

    monkeypatch.setattr("ldi.stack_backup.preflight", fail)
    assert perform_backup(cfg, control, job, [child]) is False
    assert child.running
    assert control.history()[0]["state"] == "failed"


def test_launcher_does_not_backup_when_child_keeps_running(env, tmp_path, monkeypatch):
    cfg, _ = env
    control = BackupControl(cfg)
    job = dict(id="synthetic", state="queued", created=1, destination=str(tmp_path / "backup"))
    monkeypatch.setattr("ldi.stack_backup.preflight", lambda cfg, secrets_directory=None: None)
    monkeypatch.setattr("ldi.stack_backup.run", lambda *a: pytest.fail("Dienst noch aktiv"))
    with pytest.raises(RuntimeError, match="aktiv"):
        perform_backup(cfg, control, job, [Child(False)])
    assert control.history()[0]["state"] == "failed"


def test_launcher_complete_after_stop_with_exclusive_lock(env, tmp_path, monkeypatch):
    cfg, _ = env
    control = BackupControl(cfg)
    child = Child()
    job = dict(id="synthetic", state="queued", created=1, destination=str(tmp_path / "backup"))
    monkeypatch.setattr("ldi.stack_backup.preflight", lambda cfg, secrets_directory=None: None)

    def run(cfg, destination, secrets_directory=None):
        assert not child.running
        with pytest.raises(ValueError):
            with runtime_guard(cfg.data_root):
                pass
        return {"verified": True}

    monkeypatch.setattr("ldi.stack_backup.run", run)
    assert perform_backup(cfg, control, job, [child]) is True
    assert control.history()[0]["state"] == "completed"


def test_backup_admin_requires_operator_session(env, principal):
    cfg, sessions = env
    cfg.principals = [principal]
    client = TestClient(
        create_admin_app(cfg, sessions, "operator-session", principal), base_url="http://localhost"
    )
    url = "/backend/v1/admin/backups"
    assert client.get(url).status_code == 401
    assert client.post(url, json={"directory": "/tmp"}).status_code == 401
    headers = {"x-ldi-review-session": "operator-session"}
    assert client.get(url, headers=headers).json() == {"managed": False, "jobs": [], "host": None}
    assert client.post(url, json={"directory": "/tmp"}, headers=headers).status_code == 409
    assert client.post(url + "/absent/verify", json={}, headers=headers).status_code == 409


def test_stack_transport_and_failure_restart(env, processed, tmp_path, monkeypatch):
    """Docker-Transport simuliert; kein PostgreSQL-/Paperless-Livetest."""
    import json
    from types import SimpleNamespace

    from ldi import stack_backup

    cfg, _ = env
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    for name in ("postgres_password", "ldi_password", "paperless_password", "paperless_secret_key"):
        (secrets / name).write_text("synthetic-only")
    monkeypatch.setenv("LDI_SECRETS_DIR", str(secrets))
    info = {
        "Id": "synthetic-container",
        "State": {"Running": True},
        "Config": {"Image": "synthetic-image"},
    }
    monkeypatch.setattr(
        stack_backup, "preflight", lambda cfg, secrets_directory=None: (["compose-test"], info)
    )
    calls = []

    def checked(args, **kwargs):
        calls.append(args)
        if args[:2] == ["docker", "inspect"]:
            return SimpleNamespace(
                stdout=json.dumps([{"State": {"Running": False, "ExitCode": 0}}]).encode()
            )
        output = kwargs.get("stdout")
        if hasattr(output, "write"):
            output.write(b"synthetic export")
        return SimpleNamespace(stdout=b"")

    monkeypatch.setattr(stack_backup, "checked", checked)
    destination = tmp_path / "complete"
    assert stack_backup.run(cfg, destination)["verified"]
    assert calls[-1] == ["compose-test", "start", "paperless"]
    manifest = verify_manifest(destination, "complete.json")
    assert manifest["ldi_schema"] == "0003"
    assert "private/compose-secrets/postgres_password" in manifest["files"]
    assert (destination.stat().st_mode & 0o077) == 0
    assert probe_restore(destination / "ldi")["rows"]["documents"] == 1

    def failing(args, **kwargs):
        if "pg_dump" in args:
            raise RuntimeError("synthetic failure")
        return checked(args, **kwargs)

    monkeypatch.setattr(stack_backup, "checked", failing)
    with pytest.raises(RuntimeError):
        stack_backup.run(cfg, tmp_path / "partial")
    assert calls[-1] == ["compose-test", "start", "paperless"]
    assert not (tmp_path / "partial" / "complete.json").exists()


def test_secrets_discovery_uses_config_location_not_shell(env, tmp_path, monkeypatch):
    from ldi.stack_backup import resolve_secrets_directory

    monkeypatch.delenv("LDI_SECRETS_DIR", raising=False)
    monkeypatch.setenv("LDI_CONFIG", str(tmp_path / "server.yaml"))
    with pytest.raises(ValueError, match="Compose"):
        resolve_secrets_directory()
    folder = tmp_path / "secrets"
    folder.mkdir()
    for name in ("postgres_password", "ldi_password", "paperless_password", "paperless_secret_key"):
        (folder / name).write_text("synthetic-only")
    assert resolve_secrets_directory() == str(folder.resolve())
    with pytest.raises(ValueError):
        resolve_secrets_directory(str(tmp_path / "wrong-explicit"))


def test_host_backup_requires_live_heartbeat_and_fixed_destination(env, tmp_path, monkeypatch):
    import json
    import time

    from ldi.intake import atomic_write

    cfg, _ = env
    control = BackupControl(cfg)
    monkeypatch.setenv("LDI_BACKUP_HOST", "1")
    assert not control.managed()
    atomic_write(
        control.root / "host/status.json",
        json.dumps({"time": time.time(), "directory": "/host/backups"}).encode(),
    )
    assert control.managed()
    with pytest.raises(ValueError, match="Host"):
        control.request("/another/directory")
    job = control.request("/host/backups")
    assert job["backend"] == "host" and job["state"] == "queued"
    job["state"] = "completed"
    control.save(job)
    assert control.verify(job["id"])["check_pending"]
    with pytest.raises(ValueError, match="bereits"):
        control.verify(job["id"])


def test_host_destination_cannot_escape(tmp_path):
    from uuid import uuid4

    from ldi.desktop_backup import destination

    identity = str(uuid4())
    job = {"id": identity, "destination": str(tmp_path / ("ldi-" + identity))}
    assert destination(tmp_path, job).parent == tmp_path
    job["destination"] = str(tmp_path.parent / ("ldi-" + identity))
    with pytest.raises(ValueError):
        destination(tmp_path, job)
