from pathlib import Path

import pytest
import yaml

from ldi.config import load_settings


def test_generated_server_config_is_default(tmp_path, monkeypatch, env):
    cfg, _ = env
    root = tmp_path / ".config" / "ldi"
    root.mkdir(parents=True)
    values = cfg.model_dump(mode="json")
    values["database_url"] = cfg.database_url.get_secret_value()
    values["chat_token"] = ""
    values["embedding_token"] = ""
    values["qdrant_token"] = ""
    values["paperless_token"] = ""
    values["client_token"] = ""
    path = root / "server.yaml"
    path.write_text(yaml.safe_dump(values))
    path.chmod(0o600)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.delenv("LDI_CONFIG", raising=False)
    assert load_settings().data_root == cfg.data_root
    path.rename(root / "config.yaml")
    assert load_settings().data_root == cfg.data_root
    monkeypatch.setenv("LDI_CONFIG", str(tmp_path / "missing.yaml"))
    with pytest.raises(ValueError):
        load_settings()
