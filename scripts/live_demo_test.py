"""Start isolated synthetic API, exercise real CLI wrappers, stop our child process."""

import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

import httpx
import yaml

root = Path("/private/tmp/ldi-synthetic-demo-20261010")
repo = Path(__file__).resolve().parents[1]
port = 18090
with tempfile.TemporaryDirectory(prefix="ldi-client-") as tmp:
    client = yaml.safe_load((root / "client.yaml").read_text())
    client["api_base"] = f"http://127.0.0.1:{port}/v1"
    path = Path(tmp) / "client.yaml"
    path.write_text(yaml.safe_dump(client))
    path.chmod(0o600)
    env = {**os.environ, "LDI_CONFIG": str(root / "server.yaml"), "LDI_CLIENT_CONFIG": str(path)}
    process = subprocess.Popen(
        [str(repo / ".venv/bin/ldi"), "api", "--port", str(port)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(50):
            try:
                response = httpx.get(f"http://127.0.0.1:{port}/health", timeout=1, trust_env=False)
                if response.status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
        else:
            raise RuntimeError("API did not start")
        result = subprocess.run(
            [str(repo / ".venv/bin/ldi"), "hermes", "search"],
            input='{"query":"Rechnung"}',
            text=True,
            capture_output=True,
            env=env,
            check=True,
        )
        hits = json.loads(result.stdout)
        assert hits and hits[0]["page"] == 1
        for action in ("status", "sources"):
            checked = subprocess.run(
                [str(repo / ".venv/bin/ldi"), "hermes", action],
                input=json.dumps({"document_id": hits[0]["document_id"]}),
                text=True,
                capture_output=True,
                env=env,
                check=True,
            )
            assert json.loads(checked.stdout)
        answered = subprocess.run(
            [str(repo / ".venv/bin/ldi"), "hermes", "ask"],
            input=json.dumps({"query": "Wie hoch ist die Rechnung?"}),
            text=True,
            capture_output=True,
            env=env,
            check=True,
        )
        answer = json.loads(answered.stdout)
        assert not answer["insufficient"] and answer["citations"]
        assert answer["sources"][0]["page"] == 1
        unauth = httpx.get(f"http://127.0.0.1:{port}/v1/reviews", trust_env=False)
        assert unauth.status_code == 401
        print(
            json.dumps(
                {
                    "api": "passed",
                    "cli_wrappers": ["search", "ask", "status", "sources"],
                    "unauthenticated": 401,
                    "port": port,
                    "fixture_adapters": True,
                }
            )
        )
    finally:
        process.terminate()
        process.wait(timeout=10)
