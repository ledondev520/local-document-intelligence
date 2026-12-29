from __future__ import annotations

import hashlib
import json
import time
from uuid import UUID

import httpx

from ldi.jobs import NeedsReview
from ldi.tls import remote_tls


class Paperless:
    def __init__(self, cfg, client=None):
        self.cfg = cfg
        self.client = client or httpx.Client(
            base_url=cfg.paperless_base,
            headers=(
                {"Authorization": "Token " + cfg.paperless_token.get_secret_value()}
                if cfg.paperless_token.get_secret_value()
                else {}
            ),
            timeout=cfg.http_timeout,
            verify=remote_tls(cfg),
            trust_env=False,
            follow_redirects=False,
        )
        # Paperless 3 explicitly retains the v9 task contract (plain list, Celery states).
        # Pin it rather than silently consuming its incompatible default v10 schema.
        self.client.headers["Accept"] = "application/json; version=9"

    def upload(self, path, correlation):
        data = {}
        if self.cfg.paperless_custom_field is not None:
            data["custom_fields"] = json.dumps({str(self.cfg.paperless_custom_field): correlation})
        with path.open("rb") as f:
            response = self.client.post(
                "/api/documents/post_document/",
                files={"document": ("document.pdf", f, "application/pdf")},
                data=data,
            )
        if response.status_code == 403:
            raise NeedsReview("paperless_permission_denied")
        response.raise_for_status()
        return str(UUID(response.json()))

    def poll(self, task_id):
        response = self.client.get("/api/tasks/", params={"task_id": str(UUID(task_id))})
        if response.status_code == 403:
            raise NeedsReview("paperless_permission_denied")
        response.raise_for_status()
        tasks = response.json()
        if not isinstance(tasks, list) or len(tasks) != 1 or tasks[0].get("task_id") != task_id:
            raise NeedsReview("task_missing_or_ambiguous")
        task = tasks[0]
        if task["status"] == "SUCCESS":
            document = task.get("related_document")
            if not document or not str(document).isdigit():
                raise NeedsReview("task_without_document")
            return int(document)
        if task["status"] in {"PENDING", "STARTED", "RETRY"}:
            return None
        raise NeedsReview("task_failed_or_unknown")

    def original_hash(self, remote_id):
        h, size = hashlib.sha256(), 0
        deadline = time.monotonic() + self.cfg.process_timeout
        with self.client.stream(
            "GET", f"/api/documents/{int(remote_id)}/download/", params={"original": "true"}
        ) as response:
            if response.status_code == 403:
                raise NeedsReview("paperless_permission_denied")
            response.raise_for_status()
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > self.cfg.max_bytes or time.monotonic() > deadline:
                    raise NeedsReview("download_limit")
                h.update(chunk)
        return h.hexdigest()

    def reconcile(self, sha256):
        # Exhaustive bounded public API scan avoids assuming unverified custom-field filters.
        matches: list[int] = []
        deadline = time.monotonic() + self.cfg.process_timeout
        for page in range(1, 101):
            response = self.client.get(
                "/api/documents/",
                params={"page": page, "page_size": 100, "ordering": "id", "fields": "id"},
            )
            if response.status_code == 403:
                raise NeedsReview("paperless_permission_denied")
            response.raise_for_status()
            data = response.json()
            for candidate in data["results"]:
                if time.monotonic() > deadline:
                    raise NeedsReview("reconcile_deadline")
                if self.original_hash(candidate["id"]) == sha256:
                    matches.append(int(candidate["id"]))
            if not data.get("next"):
                if len(matches) == 1:
                    return matches[0]
                raise NeedsReview("no_unique_original_match")
        raise NeedsReview("reconcile_scan_limit")

    def metadata(self, remote_id):
        response = self.client.get(f"/api/documents/{int(remote_id)}/")
        if response.status_code == 403:
            raise NeedsReview("paperless_permission_denied")
        response.raise_for_status()
        return response.json()

    @staticmethod
    def catalogue_path(category):
        return (
            "/api/"
            + {
                "types": "document_types",
                "correspondents": "correspondents",
                "tags": "tags",
                "custom_fields": "custom_fields",
            }[category]
            + "/"
        )

    def catalogue_get(self, category, identifier):
        response = self.client.get(self.catalogue_path(category) + str(int(identifier)) + "/")
        if response.status_code == 404:
            raise NeedsReview("catalogue_mapping_missing")
        if response.status_code == 403:
            raise NeedsReview("paperless_permission_denied")
        response.raise_for_status()
        return response.json()

    def catalogue_find(self, category, label):
        from ldi.taxonomy import Taxonomy

        matches: list[int] = []
        for page in range(1, 101):
            response = self.client.get(
                self.catalogue_path(category), params={"page": page, "page_size": 100}
            )
            if response.status_code == 403:
                raise NeedsReview("paperless_permission_denied")
            response.raise_for_status()
            data = response.json()
            matches.extend(
                int(item["id"])
                for item in data["results"]
                if Taxonomy.normalize(item["name"]) == Taxonomy.normalize(label)
            )
            if not data.get("next"):
                return matches
        raise NeedsReview("catalogue_scan_limit")

    def catalogue_create(self, category, label, *, data_type=None):
        payload = (
            {"name": label, "data_type": data_type}
            if data_type
            else {"name": label, "matching_algorithm": 0}
        )
        if not data_type and self.cfg.paperless_catalogue_view_users:
            payload["set_permissions"] = {
                "view": {"users": self.cfg.paperless_catalogue_view_users, "groups": []}
            }
        response = self.client.post(self.catalogue_path(category), json=payload)
        if response.status_code == 403:
            raise NeedsReview("paperless_permission_denied")
        response.raise_for_status()
        return int(response.json()["id"])

    @staticmethod
    def equivalent(key, left, right):
        if key == "custom_fields":
            return {int(x["field"]): x["value"] for x in left or []} == {
                int(x["field"]): x["value"] for x in right or []
            }
        if key == "created":
            return str(left or "")[:10] == str(right or "")[:10]
        if key == "tags":
            return set(left or []) == set(right or [])
        return left == right

    def prepare_metadata(self, current, previous, fields, mapped=None):
        desired = dict(mapped or {})
        if fields.get("title"):
            if len(fields["title"]) > 128:
                raise NeedsReview("paperless_title_too_long")
            desired["title"] = fields["title"]
        if fields.get("document_date"):
            desired["created"] = str(fields["document_date"])
        # Vorhandene fremde Tags bleiben erhalten. Nur zuvor von LDI gesetzte Tags
        # werden bei einer späteren Korrektur ersetzt.
        owned = previous.get("_ldi_tags", [])
        if "tags" in desired:
            selected = desired["tags"]
            desired["tags"] = sorted((set(current.get("tags", [])) - set(owned)) | set(selected))
            if not set(owned).issubset(set(current.get("tags", []))) and not self.equivalent(
                "tags", current.get("tags"), desired["tags"]
            ):
                raise NeedsReview("metadata_conflict_tags")
        if "custom_fields" in desired:
            before = {int(x["field"]): x["value"] for x in previous.get("custom_fields", [])}
            now = {int(x["field"]): x["value"] for x in current.get("custom_fields", [])}
            owned = set(previous.get("_ldi_custom_fields", []))
            selected = {int(x["field"]): x["value"] for x in desired["custom_fields"]}
            for field in owned | set(selected):
                wanted = selected.get(field)
                if field in owned:
                    if now.get(field) != before.get(field) and now.get(field) != wanted:
                        raise NeedsReview("metadata_conflict_custom_fields")
                elif field in now and now[field] != wanted:
                    raise NeedsReview("metadata_conflict_custom_fields")
            merged = {k: v for k, v in now.items() if k not in owned}
            merged.update(selected)
            desired["custom_fields"] = [{"field": k, "value": v} for k, v in sorted(merged.items())]
        for key, wanted in desired.items():
            if key in {"tags", "custom_fields"}:
                continue
            if (
                previous
                and not self.equivalent(key, current.get(key), previous.get(key))
                and not self.equivalent(key, current.get(key), wanted)
            ):
                raise NeedsReview("metadata_conflict_" + key)
        return desired

    def apply_metadata(self, remote_id, previous, desired):
        current = self.metadata(remote_id)
        if all(self.equivalent(k, current.get(k), v) for k, v in desired.items()):
            return current
        if any(not self.equivalent(k, current.get(k), previous.get(k)) for k in desired):
            raise NeedsReview("metadata_conflict")
        response = self.client.patch(f"/api/documents/{int(remote_id)}/", json=desired)
        if response.status_code == 403:
            raise NeedsReview("paperless_permission_denied")
        response.raise_for_status()
        return self.metadata(remote_id)
