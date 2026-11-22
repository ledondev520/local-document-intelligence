import pytest
import yaml

from ldi.config import Settings
from ldi.portainer_start import bootstrap


def environment():
    return {
        "LDI_PUBLIC_ORIGIN": "https://ldi.example.test",
        "LDI_CHAT_BASE": "https://models.example.test/v1",
        "LDI_CHAT_MODEL": "synthetic-model",
    }


def test_first_start_and_restart_preserve_private_config(tmp_path):
    root = tmp_path / "volume"
    config, created = bootstrap(root, environment())
    assert created and config.stat().st_mode & 0o777 == 0o600
    cfg = Settings.model_validate(yaml.safe_load(config.read_text()))
    assert cfg.data_root == root / "installation/data"
    assert cfg.inbox.is_dir()
    assert cfg.taxonomy.is_dir()
    assert cfg.database_url.get_secret_value() == "sqlite:///" + str(
        root / "installation/data/ldi.db"
    )
    before = config.read_bytes()
    changed = environment() | {"LDI_CHAT_MODEL": "changed-in-env"}
    same, created = bootstrap(root, changed)
    assert not created and same == config and config.read_bytes() == before
    assert not list(root.glob(".initializing-*"))


@pytest.mark.parametrize(
    "change",
    [
        {"LDI_CHAT_BASE": "http://models.example.test/v1"},
        {"LDI_CHAT_MODEL": ""},
        {"LDI_APPLE_OCR_URL": "https://ocr.example.test"},
        {"LDI_PAPERLESS_BASE": "http://paperless.example.test", "LDI_PAPERLESS_TOKEN": "synthetic"},
    ],
)
def test_invalid_setup_leaves_no_partial_installation(tmp_path, change):
    with pytest.raises(ValueError):
        bootstrap(tmp_path, environment() | change)
    assert not (tmp_path / "installation").exists()
    assert not list(tmp_path.glob(".initializing-*"))


def test_optional_services_and_no_silent_host_change(tmp_path):
    env = environment() | {
        "LDI_APPLE_OCR_URL": "https://ocr.example.test:8094",
        "LDI_APPLE_OCR_TOKEN": "synthetic-apple-token-" * 3,
        "LDI_PAPERLESS_BASE": "https://archive.example.test",
        "LDI_PAPERLESS_TOKEN": "synthetic-paperless-token",
    }
    path, _ = bootstrap(tmp_path, env)
    cfg = Settings.model_validate(yaml.safe_load(path.read_text()))
    assert cfg.extraction_mode == "apple_direct" and cfg.paperless_enabled
    assert "https://ocr.example.test:8094" in cfg.remote_allowlist
    before = path.read_bytes()
    with pytest.raises(ValueError):
        bootstrap(tmp_path, env | {"LDI_PUBLIC_ORIGIN": "https://other.example.test"})
    assert path.read_bytes() == before


def test_partial_existing_directory_not_replaced(tmp_path):
    target = tmp_path / "installation"
    target.mkdir()
    marker = target / "keep"
    marker.write_text("synthetic")
    with pytest.raises(ValueError):
        bootstrap(tmp_path, environment())
    assert marker.read_text() == "synthetic"
