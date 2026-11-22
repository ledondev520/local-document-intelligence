"""Validate Compose without starting services; optional binary path."""

import argparse
import os
import secrets
import subprocess
import tempfile
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--compose", default="docker")
args = parser.parse_args()
with tempfile.TemporaryDirectory(prefix="ldi-compose-check-") as tmp:
    root = Path(tmp)
    for name in ("postgres_password", "ldi_password", "paperless_password", "paperless_secret_key"):
        p = root / name
        p.write_text(secrets.token_hex(32))
        p.chmod(0o600)
    prefix = [args.compose] + (["compose"] if args.compose == "docker" else [])
    subprocess.run(
        prefix + ["-f", "infra/compose.yaml", "--profile", "vectors", "config", "--quiet"],
        env={**os.environ, "LDI_SECRETS_DIR": tmp},
        check=True,
    )
print("Compose config validated; no service started")
