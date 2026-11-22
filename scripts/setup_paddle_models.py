"""Einmaliger, ausdrücklich freigegebener Download; nie aus Worker/API aufrufen."""

import argparse
import hashlib
import json
from pathlib import Path

from huggingface_hub import snapshot_download

MODELS = {
    "PP-DocLayoutV3": "241f8bdfc77a7c7bee915a5057aaee58c235a8d3",
    "PaddleOCR-VL-1.5": "2a4195faa5e7914c12f2fc601d72c81caf8d2da5",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--allow-download", action="store_true", required=True)
    parser.add_argument("--version", choices=["1.5", "1.6"], default="1.5")
    args = parser.parse_args()
    root = args.destination.expanduser().resolve()
    if root.exists() and any(root.iterdir()):
        raise SystemExit("Ziel muss leer sein; vorhandene Modelle bleiben unverändert.")
    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    models = dict(MODELS)
    if args.version == "1.6":
        del models["PaddleOCR-VL-1.5"]
        models["PaddleOCR-VL-1.6"] = "132c45f52c0a26ed5a6b2f6bd8e3985794cc27dd"
    for name, revision in models.items():
        snapshot_download(
            "PaddlePaddle/" + name,
            revision=revision,
            local_dir=root / name,
            allow_patterns=[
                "*.json",
                "*.yml",
                "*.safetensors",
                "*.pdiparams",
                "*.model",
                "*.jinja",
                "LICENSE",
                "README.md",
            ],
        )
    files = {}
    for path in root.rglob("*"):
        if path.is_file() and ".cache" not in path.parts:
            with path.open("rb") as stream:
                files[str(path.relative_to(root))] = hashlib.file_digest(
                    stream, "sha256"
                ).hexdigest()
    (root / "ldi-model-manifest.json").write_text(
        json.dumps({"models": models, "files": files}, indent=2)
    )
    print("PaddleOCR-VL und Layout-Modell lokal gespeichert; Manifest erstellt.")


if __name__ == "__main__":
    main()
