from __future__ import annotations

import json
import re
import time
from contextlib import nullcontext
from decimal import Decimal
from typing import Any

import httpx
from filelock import FileLock
from pydantic import BaseModel

from ldi.domain import ClaimDraft
from ldi.extraction import (
    NUMERIC,
    PROFILES,
    SYSTEM,
    UNIVERSAL,
    claim_schema,
    merge_claims,
    profile_for,
)
from ldi.jobs import NeedsReview
from ldi.tables import table_text


class Chat:
    def __init__(self, cfg, client=None):
        self.cfg = cfg
        self.client = client or httpx.Client(
            timeout=cfg.http_timeout, trust_env=False, follow_redirects=False
        )

    def json(self, system: str, payload, schema: type[BaseModel]):
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ]
        # UTF-8 byte count is a conservative upper bound, including schema and answer reserve.
        cost = len(json.dumps(messages).encode()) + len(
            json.dumps(schema.model_json_schema()).encode()
        )
        if cost + self.cfg.response_tokens + 256 > self.cfg.context_tokens:
            raise NeedsReview("context_budget")
        response_format: dict[str, Any] = {"type": "json_object"}
        if self.cfg.chat_format == "json_schema":
            response_format = {
                "type": "json_schema",
                "json_schema": {
                    "name": "ldi",
                    "strict": True,
                    "schema": schema.model_json_schema(),
                },
            }
        self.cfg.data_root.mkdir(parents=True, exist_ok=True)
        lock = (
            FileLock(str(self.cfg.data_root / "chat.lock"), timeout=self.cfg.http_timeout)
            if isinstance(self.client, httpx.Client)
            else nullcontext()
        )
        with lock:
            for attempt in range(2):
                response = self.client.post(
                    self.cfg.chat_base + "/chat/completions",
                    headers=(
                        {"Authorization": "Bearer " + self.cfg.chat_token.get_secret_value()}
                        if self.cfg.chat_token.get_secret_value()
                        else {}
                    ),
                    json={
                        "model": self.cfg.chat_model,
                        "messages": messages,
                        "temperature": 0,
                        "max_tokens": self.cfg.response_tokens,
                        "stream": False,
                        "chat_template_kwargs": {"enable_thinking": False},
                        "response_format": response_format,
                    },
                )
                response.raise_for_status()
                try:
                    choice = response.json()["choices"][0]
                    if choice.get("finish_reason") == "length":
                        raise ValueError("truncated")
                    return schema.model_validate_json(choice["message"]["content"])
                except (KeyError, ValueError, IndexError):
                    if attempt:
                        raise NeedsReview("invalid_model_output") from None
                    # Fixed bounded repair instruction, never echoes untrusted model output.
                    messages[0]["content"] = (
                        system + "\nReturn only a complete valid JSON object matching the schema."
                    )
        raise NeedsReview("invalid_model_output")

    def request_cost(self, system, payload, schema):
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ]
        return (
            len(json.dumps(messages).encode())
            + len(json.dumps(schema.model_json_schema()).encode())
            + self.cfg.response_tokens
            + 512
        )

    def groups(self, sources, system, metadata, schema=ClaimDraft):
        groups: list[list[dict[str, str]]] = []
        group: list[dict[str, str]] = []

        def fits(items):
            return (
                self.request_cost(system, {**metadata, "DATA": items}, schema)
                <= self.cfg.context_tokens
            )

        if not fits([]):
            raise NeedsReview("context_budget")
        for source in sources:
            remaining = source.text
            while remaining:
                low, high = 0, len(remaining)
                while low < high:
                    middle = (low + high + 1) // 2
                    if fits(
                        group
                        + [
                            {
                                "id": source.id,
                                "engine": source.engine,
                                "page": source.page,
                                "text": remaining[:middle],
                            }
                        ]
                    ):
                        low = middle
                    else:
                        high = middle - 1
                if not low:
                    if not group:
                        raise NeedsReview("context_budget")
                    groups.append(group)
                    group = []
                    continue
                group.append(
                    {
                        "id": source.id,
                        "engine": source.engine,
                        "page": source.page,
                        "text": remaining[:low],
                    }
                )
                remaining = remaining[low:]
                if remaining:
                    groups.append(group)
                    group = []
        if group:
            groups.append(group)
        return groups

    def classify(self, sources, taxonomy):
        taxonomy = taxonomy.active()
        batches, issues = [], []
        processing_issues = []
        sections = 0
        deadline = time.monotonic() + self.cfg.process_timeout
        # Only relevant catalogues enter the prompt, without duplicated alias tables.
        catalogue = {
            k: {id: entry.get("label", id) for id, entry in taxonomy.data[k].items()}
            for k in (
                "types",
                "classification_domains",
                "organisations",
                "projects",
                "properties",
                "correspondents",
                "tags",
                "subjects",
            )
        }

        # Entity catalogues may be large. Only explicit names/aliases in the document
        # are candidates; no new entities or access rules are created here.
        document_text = taxonomy.normalize(" ".join(source.text for source in sources))
        for category in ("organisations", "projects", "properties", "correspondents"):
            catalogue[category] = {
                identifier: entry.get("label", identifier)
                for identifier, entry in taxonomy.data[category].items()
                if any(
                    taxonomy.normalize(name) in document_text
                    for name in [
                        identifier,
                        entry.get("label", identifier),
                        *entry.get("aliases", []),
                        *entry.get("synonyms", []),
                    ]
                    if len(name.strip()) >= 3
                )
            }

        # Compact layout whitespace and use short references on the wire. Original
        # evidence IDs and text remain unchanged in storage and in the final proposal.
        prefix = "ref:"
        while any(source.id.startswith(prefix) for source in sources):
            prefix = "_" + prefix
        wire_sources = [
            source.model_copy(
                update={
                    "id": f"{prefix}{index}" if len(source.id) > 16 else source.id,
                    "text": re.sub(
                        r"[ \t]{2,}",
                        " ",
                        re.sub(r"(?m)^\s*\|[- :|]+\|\s*$", "", table_text(source)),
                    ),
                }
            )
            for index, source in enumerate(sources)
        ]
        references = {wire.id: source.id for wire, source in zip(wire_sources, sources)}

        def extract(fields, stage):
            nonlocal sections
            metadata = {
                "taxonomy": catalogue if stage == "general" else {},
                "allowed_fields": sorted(fields),
                "stage": stage,
            }
            for group in self.groups(wire_sources, SYSTEM, metadata, claim_schema(fields)):
                if time.monotonic() >= deadline:
                    raise NeedsReview("classification_deadline")
                try:
                    draft = self.json(SYSTEM, {**metadata, "DATA": group}, claim_schema(fields))
                except NeedsReview:
                    processing_issues.append(
                        {
                            "field": stage,
                            "code": "incomplete_extraction",
                            "source_ids": sorted({references[item["id"]] for item in group}),
                        }
                    )
                else:
                    for claim in draft.claims:
                        claim.source_ids = [
                            references.get(ref, "unknown:" + ref) for ref in claim.source_ids
                        ]
                    batches.append((draft, {references[item["id"]] for item in group}, fields))
                sections += 1

        extract(UNIVERSAL, "general")
        fields, issues, conflicts = merge_claims(batches, taxonomy)
        profile = profile_for(fields.get("type"))
        extract(NUMERIC, "numeric")
        if profile == "contract":
            extract(PROFILES[profile], profile)
        fields, issues, conflicts = merge_claims(batches, taxonomy)
        if (
            not any(
                v
                for k, v in fields.items()
                if k not in {"domain", "classification_domain", "type", "evidence"}
            )
            and fields.get("type") == "unclassified"
        ):
            if not issues and not processing_issues:
                raise NeedsReview("no_supported_fields")
        totals = set()
        for source in sources:
            for value, currency in re.findall(
                r"(?i)\b(?:total|gesamtbetrag|rechnungsbetrag)\s*[:=]\s*([+-]?\d+(?:[.,]\d{2})?)\s*(EUR|USD|CHF|GBP)\b",
                source.text,
            ):
                totals.add((Decimal(value.replace(",", ".")), currency.upper()))
        if len(totals) > 1:
            conflicts.append("amount")
        return {
            "fields": fields,
            "coverage": {
                "sections": sections,
                "sources": sorted({s.id for s in sources}),
                "complete": not processing_issues,
            },
            "conflicts": sorted(set(conflicts)),
            "validation_issues": issues + processing_issues,
            "schema_version": 2,
            "prompt_version": "classification-7-dual",
            "profile": profile,
        }
