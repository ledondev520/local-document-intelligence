"""Bereinigten Quellstand ohne Git-Historie exportieren; keine Veröffentlichung."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

import yaml

ROOT = Path(__file__).resolve().parents[1]
TOP_FILES = {
    "README.md",
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "AGENTS.md",
    ".gitattributes",
    "LDI starten.command",
    "pyproject.toml",
    "uv.lock",
    "alembic.ini",
    ".gitignore",
    ".dockerignore",
}
TOP_DIRS = {"src", "tests", "scripts", "migrations", "config", "infra", "docs", "integrations", ".github"}
# Betriebsnachweise und interne Planungsunterlagen gehören nicht in die öffentliche Anleitung.
PRIVATE_DOCS = {
    "docs/probes",
    "docs/acceptance-report.md",
    "docs/implementation-status.md",
    "docs/Local-Document-Intelligence-Konzept-v2.md",
    "docs/Codex-Implementierungsprompt-LDI.md",
    "docs/concept-baseline.md",
    "docs/versionsstand-2026-10-22.md",
    "docs/veroeffentlichungspruefung-2026-10-23.md",
    "docs/ocr-update-vergleich.md",
    "docs/paperless-update-pruefung-2026-12-02.md",
    "docs/gemeinsame-ocr-auswertung.md",
}
PATTERNS = {
    "persönlicher Rechnerpfad": re.compile(r"/Users/(?!SHARED\b|USERNAME\b)[A-Za-z][\w.-]*/"),
    "privater Schlüssel": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "Provider-Token": re.compile(
        r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|sk-[A-Za-z0-9_-]{32,})\b"
    ),
    "URL mit Zugangsdaten": re.compile(r"(?:https?|postgresql(?:\+\w+)?|redis)://[^\s/:]+:[^\s/@]+@"),
}


def candidates(root):
    names = (
        subprocess.check_output(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=root
        )
        .decode()
        .split("\0")
    )
    result = []
    for name in sorted(set(filter(None, names))):
        path = Path(name)
        if name not in TOP_FILES and path.parts[0] not in TOP_DIRS:
            continue
        if any(name == p or name.startswith(p + "/") for p in PRIVATE_DOCS):
            continue
        if any(
            part in {".git", ".venv", "__pycache__", "secrets", "data", "logs"}
            for part in path.parts
        ):
            continue
        if path.name in {"server.yaml", "client.yaml"} or (
            path.name.startswith(".env") and path.name != ".env.example"
        ):
            continue
        if (root / name).is_file() or (root / name).is_symlink():
            result.append(name)
    return result


def secret_values(paths):
    values = set()

    def visit(item, sensitive=False):
        if isinstance(item, dict):
            for key, value in item.items():
                visit(value, bool(re.search("token|password|secret|api_key", str(key), re.I)))
        elif isinstance(item, list):
            for value in item:
                visit(value, sensitive)
        elif isinstance(item, str):
            if sensitive and len(item) >= 12:
                values.add(item)
            if "://" in item:
                password = urlsplit(item).password
                if password:
                    values.add(unquote(password))

    for path in paths:
        visit(yaml.safe_load(path.read_text()))
    return values


def scan(root, names, secrets=()):
    findings = []
    for name in names:
        path = root / name
        if any(part.is_symlink() for part in [path, *path.parents] if part != root):
            findings.append({"file": name, "reason": "Symlink nicht exportieren"})
            continue
        data = path.read_bytes()
        for value in secrets:
            if value.encode() in data:
                findings.append({"file": name, "reason": "konfiguriertes Secret enthalten"})
        if path.suffix == ".pdf":
            continue  # separat gegen neu erzeugte synthetische Fixtures geprüft
        try:
            text = data.decode()
        except UnicodeDecodeError:
            findings.append({"file": name, "reason": "unbekannte Binärdatei"})
            continue
        # Testcode enthält absichtlich ungültige Beispiel-URLs und Tokenmuster.
        for kind, pattern in PATTERNS.items():
            if name.startswith("tests/") and kind == "URL mit Zugangsdaten":
                continue
            for match in pattern.finditer(text):
                reviewed = {
                    "config/example.yaml": "postgresql+psycopg:" + "//ldi:REPLACE@",
                    "scripts/init_config.py": "postgresql+psycopg:" + "//ldi:{values['ldi_password']}@",
                }
                if kind == "URL mit Zugangsdaten" and match.group() == reviewed.get(name):
                    continue  # expliziter Platzhalter bzw. frisch generiertes Laufzeitsecret
                findings.append(
                    {"file": name, "line": text.count("\n", 0, match.start()) + 1, "reason": kind}
                )
    return findings


def verify_fixtures(root, names):
    spec = importlib.util.spec_from_file_location(
        "synthetic_fixtures", root / "scripts/generate_fixtures.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    findings = []
    with tempfile.TemporaryDirectory(prefix="ldi-fixtures-") as temporary:
        module.ROOT = Path(temporary)
        module.generate()
        for name in names:
            if not name.endswith(".pdf"):
                continue
            generated = module.ROOT / Path(name).name
            if (
                not name.startswith("tests/fixtures/")
                or not generated.is_file()
                or generated.read_bytes() != (root / name).read_bytes()
            ):
                findings.append(
                    {"file": name, "reason": "PDF nicht bytegleich mit synthetischem Generator"}
                )
    return findings


def export(root, destination, secrets=()):
    destination = destination.resolve()
    if destination.exists() or destination == root or root.is_relative_to(destination):
        raise ValueError("Neues, separates Exportverzeichnis erforderlich")
    names = candidates(root)
    findings = scan(root, names, secrets) + verify_fixtures(root, names)
    report = {"files": len(names), "history_included": False, "findings": findings}
    if findings:
        return report
    destination.mkdir(parents=True)
    manifest = {}
    for name in names:
        source, target = root / name, destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        target.chmod(0o755 if source.stat().st_mode & 0o111 else 0o644)
        manifest[name] = hashlib.sha256(target.read_bytes()).hexdigest()
    (destination / "EXPORT-MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n")
    report["exported"] = True
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", required=True, type=Path)
    parser.add_argument(
        "--private-config",
        action="append",
        default=[],
        type=Path,
        help="Nur lokaler Secret-Abgleich; Werte erscheinen nie im Bericht",
    )
    args = parser.parse_args()
    report = export(ROOT, args.destination, secret_values(args.private_config))
    print(json.dumps(report, indent=2, ensure_ascii=False))
    raise SystemExit(1 if report["findings"] else 0)


if __name__ == "__main__":
    main()
