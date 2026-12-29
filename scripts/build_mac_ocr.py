"""Erstellt das Mac-Paket aus einem geprüften öffentlichen Export."""

import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path


def build(root, output):
    manifest = json.loads((root / "EXPORT-MANIFEST.json").read_text())
    version = re.search(r"^BUILD = (\d+)$", (root / "scripts/mac_ocr/manage.py").read_text(), re.M)[
        1
    ]
    archive = output / f"LDI-Mac-OCR-{version}.zip"
    files = {
        "LICENSE",
        "THIRD_PARTY_NOTICES.md",
        "pyproject.toml",
        "uv.lock",
        "scripts/setup_docling_models.py",
        "scripts/setup_paddle_models.py",
        "scripts/mlx-lab-requirements.txt",
        "scripts/mac_ocr/Installieren.command",
        "scripts/mac_ocr/manage.py",
        "scripts/mac_ocr/pair.py",
        "docs/mac-ocr.md",
    }
    files.update(x for x in manifest if x.startswith("src/ldi/"))
    with zipfile.ZipFile(archive, "w") as z:

        def add(name, data):
            info = zipfile.ZipInfo("LDI Mac OCR/" + name)
            info.external_attr = (0o100755 if name.endswith(".command") else 0o100644) << 16
            z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)

        for name in sorted(files):
            data = (root / name).read_bytes()
            if hashlib.sha256(data).hexdigest() != manifest[name]:
                raise ValueError(name)
            add(
                {
                    "scripts/mac_ocr/Installieren.command": "Installieren.command",
                    "docs/mac-ocr.md": "Anleitung.txt",
                }.get(name, name),
                data,
            )
        for name, action in {
            "Aktualisieren": "update",
            "Modelle": "models",
            "Verbindung": "pair",
            "Status": "status",
        }.items():
            add(
                name + ".command",
                f"""#!/bin/zsh
set -eu
umask 077
base="$HOME/Library/Application Support/LDI Mac OCR"
[[ -d "$base/current" ]] || {{ echo "Zuerst Installieren.command öffnen."; exit 1; }}
exec "$base/bootstrap/.venv/bin/python" "$base/current/scripts/mac_ocr/manage.py" {action}
""".encode(),
            )
    print(archive, hashlib.sha256(archive.read_bytes()).hexdigest())


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
