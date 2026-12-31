import json

import httpx
import pytest

from ldi.config import load_settings
from ldi.semantic import Embedder


@pytest.mark.parametrize("remote", [False, True])
def test_prefix_identity(env, tmp_path, remote):
    cfg, _ = env
    if remote:
        cfg.embedding_base = "http://localhost/v1"
        cfg.embedding_model = "synthetic"
    else:
        cfg.embedding_artifacts = tmp_path
        (tmp_path / "config.json").write_text("{}")

    def key(**changes):
        return Embedder(cfg.model_copy(update=changes)).identity

    assert key() == key(embedding_query_prefix="query: ", embedding_passage_prefix="passage: ")
    assert (
        len(
            {
                key(),
                key(embedding_query_prefix=""),
                key(embedding_passage_prefix=""),
                key(embedding_query_prefix="", embedding_passage_prefix=""),
            }
        )
        == 4
    )


def test_yaml_and_inputs(tmp_path, monkeypatch):
    received = []

    def record(self, request):
        received.extend(json.loads(request.content)["input"])
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [1]}]})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", record)
    path = tmp_path / "server.yaml"
    path.write_text(
        'database_url: "sqlite:///"\ndata_root: data\ninbox: inbox\nembedding_base: http://localhost/v1\nembedding_model: synthetic\n'
    )
    path.chmod(0o600)

    def send():
        model = Embedder(load_settings(path))
        model.encode(["Frage"], query=True)
        model.encode(["Text"])

    send()
    path.write_text(
        path.read_text()
        + 'embedding_query_prefix: "Instruct: Test\\nQuery: "\nembedding_passage_prefix: ""\n'
    )
    send()
    assert received == ["query: Frage", "passage: Text", "Instruct: Test\nQuery: Frage", "Text"]
