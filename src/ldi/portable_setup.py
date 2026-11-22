"""Privates Büro-Datenverzeichnis erzeugen; keine Downloads und kein Überschreiben."""

from __future__ import annotations

import argparse
import secrets
import shutil
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml


def initialize(
    destination: Path, chat_base: str, chat_model: str, public_origin=None, apple_ocr_url=None
):
    root = Path(__file__).resolve().parents[2]
    destination = destination.expanduser().resolve()
    url = urlsplit(chat_base)
    if (
        url.scheme != "https"
        or not url.hostname
        or url.username
        or url.password
        or url.query
        or url.fragment
        or url.path.rstrip("/") != "/v1"
    ):
        raise ValueError("Modellserver benötigt eine HTTPS-Adresse mit /v1")
    for endpoint in (public_origin, apple_ocr_url):
        if endpoint:
            parsed = urlsplit(endpoint)
            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.query
                or parsed.fragment
                or parsed.path.strip("/")
            ):
                raise ValueError("Öffentliche URLs benötigen einen HTTPS-Ursprung")
    if not chat_model.strip():
        raise ValueError("Exakten Modellnamen angeben")
    if destination.exists() or destination.is_relative_to(root):
        raise ValueError("Neues Datenverzeichnis außerhalb des Repositories erforderlich")
    destination.mkdir(parents=True, mode=0o700)
    for folder in ("config", "data", "inbox", "inbox/ingested", "models", "models/docling"):
        (destination / folder).mkdir(mode=0o700)
    shutil.copytree(root / "config/taxonomy", destination / "config/taxonomy")
    shutil.copy2(
        root / "config/taxonomy.example.yaml", destination / "config/taxonomy.example.yaml"
    )
    cfg: dict[str, Any] = dict(
        database_url="sqlite:////data/ldi.db",
        data_root="/data",
        inbox="/inbox",
        taxonomy="/config/taxonomy",
        ocr_engine="tesseract",
        tesseract_languages=["deu", "eng"],
        full_page_ocr=True,
        docling_artifacts="/models/docling",
        chat_base=chat_base,
        chat_model=chat_model,
        remote_allowlist=[f"https://{url.netloc}"],
        paperless_enabled=False,
        process_timeout=600,
        principals=[
            dict(actor=role, role=role, token=secrets.token_urlsafe(48), domains=["unclassified"])
            for role in ("operator", "review", "read")
        ],
    )
    if public_origin:
        cfg["public_origin"] = public_origin.rstrip("/")
    if apple_ocr_url:
        cfg["ocr_engine"] = "apple"
        cfg["apple_ocr_url"] = apple_ocr_url.rstrip("/")
        cfg["apple_ocr_token"] = secrets.token_urlsafe(48)
        cfg["remote_allowlist"].append(apple_ocr_url.rstrip("/"))
        secret = destination / "config/apple-ocr.token"
        secret.write_text(cfg["apple_ocr_token"])
        secret.chmod(0o600)
    path = destination / "config/server.yaml"
    path.write_text(yaml.safe_dump(cfg, sort_keys=False))
    path.chmod(0o600)
    print("Privates Büro-Verzeichnis angelegt. Modelle separat bereitstellen; siehe Anleitung.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--chat-base", required=True)
    parser.add_argument("--chat-model", required=True)
    parser.add_argument("--public-origin")
    parser.add_argument("--apple-ocr-url")
    args = parser.parse_args()
    initialize(
        args.destination, args.chat_base, args.chat_model, args.public_origin, args.apple_ocr_url
    )


if __name__ == "__main__":
    main()
