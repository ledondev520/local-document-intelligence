"""Einzeln freigegebene Veröffentlichungsschritte mit lokaler Outbox."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "dist/ldi-github-public"
REPO = "pipedreams-zz/local-document-intelligence"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=PUBLIC, text=True).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("action", choices=["main", "tag", "release"])
    args = parser.parse_args()
    tag = args.tag
    if (
        not (PUBLIC / ".git").is_dir()
        or git("remote", "get-url", "origin") != f"https://github.com/{REPO}.git"
    ):
        raise SystemExit("Öffentlichen Checkout prüfen")
    if git("status", "--porcelain") or git("branch", "--show-current") != "main":
        raise SystemExit("Sauberer öffentlicher main-Zweig erforderlich")
    subprocess.run([sys.executable, "scripts/verify_release.py", tag], cwd=PUBLIC, check=True)
    sha = git("rev-parse", "HEAD")
    if args.action != "main" and git("ls-remote", "origin", "refs/heads/main").split()[0] != sha:
        raise SystemExit("Veröffentlichter main-Stand weicht ab")
    if args.action == "main":
        cmd = ["git", "push", "origin", f"{sha}:refs/heads/main"]
    elif args.action == "tag":
        if git("ls-remote", "origin", f"refs/tags/{tag}"):
            raise SystemExit("Tag bereits vorhanden")
        cmd = ["git", "push", "origin", f"{sha}:refs/tags/{tag}"]
    else:
        if git("ls-remote", "origin", f"refs/tags/{tag}").split()[0] != sha:
            raise SystemExit("Tag prüfen")
        cmd = [
            "gh",
            "release",
            "create",
            tag,
            "--repo",
            REPO,
            "--verify-tag",
            "--prerelease",
            "--title",
            f"LDI {tag}",
            "--notes-file",
            f"docs/releases/{tag}.md",
        ]
    record = ROOT / "dist" / f"{tag}-{sha}-{args.action}.json"
    data = {
        "action": cmd,
        "revision": sha,
        "state": "submitted",
        "manifest": hashlib.sha256((PUBLIC / "EXPORT-MANIFEST.json").read_bytes()).hexdigest(),
    }
    # Exklusive Anlage blockiert auch nach Abbruch einen zweiten Versand.
    with record.open("x") as stream:
        json.dump(data, stream)
        stream.flush()
        os.fsync(stream.fileno())
    subprocess.run(cmd, cwd=PUBLIC, check=True)
    data["state"] = "confirmed"
    tmp = record.with_suffix(".tmp")
    tmp.write_text(json.dumps(data))
    tmp.replace(record)


if __name__ == "__main__":
    main()
