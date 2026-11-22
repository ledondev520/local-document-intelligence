"""Create external configuration once. Prints paths only, never secrets."""

import argparse
import secrets
from pathlib import Path

import yaml


def initialize(destination, data_root):
    repo = Path(__file__).resolve().parents[1]
    destination = destination.expanduser().resolve()
    if destination.is_relative_to(repo) or destination.exists():
        raise ValueError("Externes, noch nicht vorhandenes Konfigurationsverzeichnis erforderlich")
    destination.mkdir(parents=True, mode=0o700)
    secret_root = destination / "secrets"
    secret_root.mkdir(mode=0o700)
    values = {
        name: secrets.token_urlsafe(48)
        for name in (
            "postgres_password",
            "ldi_password",
            "paperless_password",
            "paperless_secret_key",
        )
    }
    for name, value in values.items():
        path = secret_root / name
        path.write_text(value)
        path.chmod(0o600)
    tokens = {role: secrets.token_urlsafe(48) for role in ("read", "review", "operator")}
    cfg = {
        "database_url": f"postgresql+psycopg://ldi:{values['ldi_password']}@127.0.0.1:5433/ldi",
        "data_root": str(data_root.expanduser().resolve()),
        "inbox": str(data_root.expanduser().resolve() / "inbox"),
        "taxonomy": str(repo / "config/taxonomy.example.yaml"),
        "paperless_enabled": False,
        "paperless_token": "",
        "principals": [
            {"actor": role, "token": token, "role": role, "domains": ["unclassified"]}
            for role, token in tokens.items()
        ],
    }
    files = {"server.yaml": cfg}
    for role, token in tokens.items():
        files[f"{role}-client.yaml"] = {
            "api_base": "http://127.0.0.1:8090/v1",
            "client_token": token,
        }
    for name, value in files.items():
        path = destination / name
        path.write_text(yaml.safe_dump(value, sort_keys=False))
        path.chmod(0o600)
    print(f"Konfiguration erstellt: {destination}; Secrets: {secret_root}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--data-root", type=Path, required=True)
    args = parser.parse_args()
    initialize(args.destination, args.data_root)
