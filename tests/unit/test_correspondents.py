import shutil

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from ldi.api import create_app
from ldi.db import Audit, Document, Evidence
from ldi.taxonomy import Taxonomy


@pytest.fixture
def correspondent_client(env, principal, processed, tmp_path):
    cfg, sessions = env
    private = tmp_path / "private-taxonomy.yaml"
    shutil.copyfile(cfg.taxonomy, private)
    cfg.taxonomy = private
    principal.role = "review"
    cfg.principals = [principal]
    return (
        TestClient(create_app(cfg, sessions)),
        {"Authorization": "Bearer " + principal.token.get_secret_value()},
        processed,
    )


def test_create_alias_duplicates_and_review_without_restart(env, correspondent_client):
    cfg, sessions = env
    client, headers, id = correspondent_client
    with sessions() as s:
        d = s.get(Document, id)
        generation = d.generation
        ev = s.scalar(select(Evidence).where(Evidence.document_id == id)).id
    path = "/v1/documents/" + id + "/correspondents"
    body = {
        "generation": generation,
        "label": "  Beispiel   GmbH ",
        "aliases": ["Beispiel AG", "BE GmbH"],
    }
    r = client.post(path, headers=headers, json=body)
    assert r.status_code == 200
    entry = r.json()
    taxonomy = Taxonomy(cfg.taxonomy)
    assert taxonomy.resolve("correspondents", "beispiel ag") == entry["id"]
    assert entry["entry"]["label"] == "Beispiel GmbH"
    assert cfg.taxonomy.stat().st_mode & 0o077 == 0
    assert (
        client.get("/v1/review-options", headers=headers).json()["correspondents"][entry["id"]][
            "label"
        ]
        == "Beispiel GmbH"
    )
    duplicate = client.post(
        path, headers=headers, json={**body, "label": "anderer Name", "aliases": ["BEISPIEL ag"]}
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["matches"][0]["id"] == entry["id"]
    # Keine automatische Korrektur oder Freigabe.
    with sessions() as s:
        assert s.get(Document, id).fields == {}
        assert s.get(Document, id).review_status == "pending"
        assert (
            len(list(s.scalars(select(Audit).where(Audit.action == "correspondent_created")))) == 1
        )
    response = client.post(
        "/v1/reviews/" + id,
        headers=headers,
        json={
            "revision": 0,
            "generation": generation,
            "action": "correct",
            "reason": "Synthetisch geprüft",
            "fields": {"correspondent": entry["id"], "evidence": {"correspondent": [ev]}},
        },
    )
    assert response.status_code == 200


def test_denied_stale_and_blank_inputs_do_not_modify_catalogue(
    env, correspondent_client, principal
):
    cfg, sessions = env
    client, headers, id = correspondent_client
    original = cfg.taxonomy.read_bytes()
    path = "/v1/documents/" + id + "/correspondents"
    body = {"generation": 1, "label": "Synthetischer Absender", "aliases": []}
    assert client.post(path, json=body).status_code == 401
    assert client.post(path, headers=headers, json={**body, "generation": 999}).status_code == 409
    assert client.post(path, headers=headers, json={**body, "label": "   "}).status_code == 422
    with sessions.begin() as s:
        s.get(Document, id).domain = "other"
    assert client.post(path, headers=headers, json=body).status_code == 404
    principal.role = "read"
    assert client.post(path, headers=headers, json=body).status_code == 403
    assert cfg.taxonomy.read_bytes() == original


def test_directory_taxonomy_preserves_other_categories(env, principal, processed, tmp_path):
    import yaml

    from ldi.correspondents import create_correspondent

    cfg, sessions = env
    directory = tmp_path / "catalogue"
    directory.mkdir()
    data = Taxonomy(cfg.taxonomy).data
    for category in ["domains", "types", "correspondents"]:
        (directory / (category + ".yaml")).write_text(yaml.safe_dump(data[category]))
    cfg.taxonomy = directory
    before = (directory / "types.yaml").read_bytes()
    result = create_correspondent(cfg, sessions, principal, processed, 1, "Neuer Testpartner", [])
    assert Taxonomy(directory).resolve("correspondents", "Neuer Testpartner") == result["id"]
    assert (directory / "types.yaml").read_bytes() == before


@pytest.mark.parametrize("category", ["projects", "properties", "tags", "correspondents"])
def test_catalogue_create_alias_and_collision(env, correspondent_client, category):
    cfg, sessions = env
    client, headers, id = correspondent_client
    with sessions() as s:
        generation = s.get(Document, id).generation
    path = f"/v1/documents/{id}/catalogue/{category}"
    body = {"generation": generation, "label": "Test Nord", "aliases": ["Nord 1"]}
    first = client.post(path, headers=headers, json=body)
    assert first.status_code == 200
    identifier = first.json()["id"]
    alias = client.post(
        path,
        headers=headers,
        json={
            **body,
            "label": "Test Nordbau",
            "existing_id": identifier,
        },
    )
    assert alias.status_code == 200
    assert alias.json()["entry"]["label"] == "Test Nord"
    assert Taxonomy(cfg.taxonomy).resolve(category, "Test Nordbau") == identifier
    assert Taxonomy(cfg.taxonomy).resolve(category, "Nord 1") == identifier
    assert client.post(path, headers=headers, json=body).status_code == 409
    second = client.post(path, headers=headers, json={**body, "label": "Test Süd", "aliases": []})
    before = cfg.taxonomy.read_bytes()
    assert (
        client.post(
            path,
            headers=headers,
            json={
                **body,
                "existing_id": second.json()["id"],
            },
        ).status_code
        == 409
    )
    assert client.post(path, headers=headers, json={**body, "generation": 999}).status_code == 409
    assert client.post(path, json=body).status_code == 401
    assert cfg.taxonomy.read_bytes() == before
    with sessions() as s:
        assert s.get(Document, id).fields == {}
        assert s.get(Document, id).review_status == "pending"


def test_catalogue_disallows_other_categories(env, correspondent_client):
    cfg, _ = env
    client, headers, id = correspondent_client
    before = cfg.taxonomy.read_bytes()
    for category in ["domains", "types", "organisations"]:
        response = client.post(
            f"/v1/documents/{id}/catalogue/{category}",
            headers=headers,
            json={"generation": 1, "label": "Neu"},
        )
        assert response.status_code == 422
    assert cfg.taxonomy.read_bytes() == before
