"""LDI-eigener Modellstandard; keine Änderung am Modellserver oder Hermes."""

import json

from ldi.intake import atomic_write


def effective_settings(cfg):
    from ldi.ocr_profiles import effective_settings as ocr_settings

    cfg = ocr_settings(cfg)
    path = cfg.data_root / "model-default.json"
    if not path.exists():
        return cfg
    value = json.loads(path.read_text())
    model = value.get("model")
    if not isinstance(model, str) or not model or len(model) > 300:
        raise ValueError("Ungültiger LDI-Modellstandard")
    return cfg.model_copy(update={"chat_model": model})


def set_default(cfg, model):
    atomic_write(cfg.data_root / "model-default.json", json.dumps({"model": model}).encode())
