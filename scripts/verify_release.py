"""Prüft den bereinigten öffentlichen Checkout vor dem Image-Bau."""

import hashlib
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path


def verify(tag):
    version = tomllib.loads(Path("pyproject.toml").read_text())["project"]["version"]
    if tag != "v" + re.sub(r"a(\d+)$", r"-alpha.\1", version):
        raise SystemExit("Tag passt nicht zur Paketversion")
    previous = Path("config/previous-release.txt").read_text().strip()
    if previous == tag or not re.fullmatch(r"v\d+\.\d+\.\d+(-alpha\.\d+)?", previous):
        raise SystemExit("Vorversion für Upgrade-Test prüfen")
    manifest = json.loads(Path("EXPORT-MANIFEST.json").read_text())
    files = set(subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0"))
    if files - {"", "EXPORT-MANIFEST.json"} != set(manifest):
        raise SystemExit("Dateiliste weicht vom geprüften Export ab")
    for name, digest in manifest.items():
        path = Path(name)
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise SystemExit(f"Exportdatei verändert: {name}")
    print(f"{tag} · {len(manifest)} geprüfte Dateien · Upgrade von {previous}")


if __name__ == "__main__":
    verify(sys.argv[1])
