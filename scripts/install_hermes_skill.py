"""Explicit installation, no configuration or model changes, no overwriting."""

import argparse
import hashlib
import shutil
from pathlib import Path

source = Path(__file__).resolve().parents[1] / "integrations/hermes/local-document-intelligence"


def install(root):
    target = root / "local-document-intelligence"
    if target.exists():
        for p in source.rglob("*"):
            if p.is_file() and "__pycache__" not in p.parts:
                q = target / p.relative_to(source)
                if (
                    not q.is_file()
                    or hashlib.sha256(q.read_bytes()).digest()
                    != hashlib.sha256(p.read_bytes()).digest()
                ):
                    raise ValueError("Vorhandener Skill weicht ab; nichts überschrieben")
        return "already_installed"
    root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__"))
    return "installed"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--skills-dir", type=Path, required=True)
    args = parser.parse_args()
    print(install(args.skills_dir.expanduser()))
