import pytest
from pydantic import ValidationError

from ldi.config import Settings


def test_browser_url_is_independent_of_api(env):
    cfg, _ = env
    values = cfg.model_dump()
    values.update(
        paperless_base="https://bridge.example.test",
        remote_allowlist={"https://bridge.example.test"},
        paperless_browser_base="http://127.0.0.1:8000/",
    )
    parsed = Settings.model_validate(values)
    assert parsed.paperless_browser_base == "http://127.0.0.1:8000"
    assert parsed.paperless_base == "https://bridge.example.test"


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "https://user:secret@example.test",
        "http://remote.example.test",
        "https://example.test/path",
    ],
)
def test_browser_url_rejects_unsafe_targets(env, url):
    cfg, _ = env
    values = cfg.model_dump()
    values["paperless_browser_base"] = url
    with pytest.raises(ValidationError):
        Settings.model_validate(values)
