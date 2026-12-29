"""Private Mac-Brücken und launchd-Dateien erzeugen; bestehende Dienste unverändert."""

import argparse
import os
import plistlib
import secrets
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from ldi.config import load_settings


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--destination", type=Path, required=True)
    args = p.parse_args()
    root = args.destination.expanduser().resolve()
    repo = Path(__file__).resolve().parents[1]
    if root.exists() or root.is_relative_to(repo):
        raise SystemExit("Neuer privater Ordner außerhalb des Repos erforderlich")
    cfg = load_settings()
    endpoints = {}
    for name, endpoint, authorization, port, kind in (
        (
            "model",
            cfg.chat_base,
            "Bearer " + cfg.chat_token.get_secret_value()
            if cfg.chat_token.get_secret_value()
            else "",
            18095,
            "model",
        ),
        (
            "paperless",
            cfg.paperless_base,
            "Token " + cfg.paperless_token.get_secret_value(),
            18096,
            "paperless",
        ),
    ):
        u = urlsplit(endpoint)
        if u.scheme != "http" or u.hostname != "127.0.0.1":
            raise SystemExit("Nur bestehende IPv4-Loopback-Dienste werden automatisch übernommen")
        endpoints[name] = (f"http://{u.netloc}", authorization, port, kind)
    os.umask(0o077)
    root.mkdir(parents=True, mode=0o700)
    (root / "logs").mkdir()
    (root / "agents").mkdir()
    key, cert = root / "server-key.pem", root / "mac-ca.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:3072",
            "-nodes",
            "-days",
            "365",
            "-subj",
            "/CN=LDI Desktop Mac Bridge",
            "-addext",
            "subjectAltName=DNS:host.docker.internal,DNS:localhost,IP:127.0.0.1",
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ],
        check=True,
        capture_output=True,
    )
    client = {"remote_ca": "/config/mac-ca.pem", "remote_allowlist": []}
    for name, (upstream, auth, port, kind) in endpoints.items():
        token = secrets.token_urlsafe(48)
        config = root / (name + ".yaml")
        config.write_text(
            yaml.safe_dump(
                dict(upstream=upstream, token=token, upstream_authorization=auth, kind=kind)
            )
        )
        command = [
            str(repo / ".venv/bin/python"),
            "-m",
            "ldi.mac_bridge",
            "--config",
            str(config),
            "--cert",
            str(cert),
            "--key",
            str(key),
            "--host",
            "0.0.0.0",
            "--port",
            str(port),
        ]
        label = "de.ldi.desktop." + name
        agent = dict(
            Label=label,
            ProgramArguments=command,
            WorkingDirectory=str(repo),
            RunAtLoad=True,
            KeepAlive=True,
            ThrottleInterval=15,
            StandardOutPath=str(root / "logs" / (name + ".log")),
            StandardErrorPath=str(root / "logs" / (name + ".error.log")),
        )
        (root / "agents" / (label + ".plist")).write_bytes(plistlib.dumps(agent))
        prefix = "chat" if name == "model" else "paperless"
        client[prefix + "_base"] = f"https://host.docker.internal:{port}" + (
            "/v1" if name == "model" else ""
        )
        client[prefix + "_token"] = token
        client["remote_allowlist"].append(f"https://host.docker.internal:{port}")
    (root / "container-endpoints.yaml").write_text(yaml.safe_dump(client))
    print("Private TLS-Brücken und launchd-Vorlagen erstellt; noch kein Dienst gestartet.")


if __name__ == "__main__":
    main()
