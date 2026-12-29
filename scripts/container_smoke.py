"""Isolierter Compose-Smoke mit synthetischen Daten; LDI_TEST_IMAGE erforderlich."""

import http.client
import json
import os
import secrets
import socket
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

with socket.socket() as listener:
    listener.bind(("127.0.0.1", 0))
    test_port = listener.getsockname()[1]
project = "ldi-easy-test-" + uuid.uuid4().hex[:8]
network = project + "-proxy"
volume = project + "_ldi_state"
root = Path(tempfile.mkdtemp(prefix=project))
override = root / "ports.yaml"
override.write_text(f'services:\n  ldi:\n    ports: ["127.0.0.1:{test_port}:8080"]\n')
env = {
    **os.environ,
    "LDI_IMAGE": os.environ.get("LDI_UPGRADE_FROM") or os.environ["LDI_TEST_IMAGE"],
    "LDI_HOST": "ldi.example.test",
    "LDI_CHAT_BASE": "https://models.example.test/v1",
    "LDI_CHAT_MODEL": "synthetic",
    "LDI_PROXY_NETWORK": network,
}
compose = [
    "docker",
    "compose",
    "-p",
    project,
    "-f",
    "infra/portable/portainer-easy.yml",
    "-f",
    str(override),
]


def run(args, check=True):
    return subprocess.run(args, env=env, capture_output=True, text=True, check=check)


def request(path, method="GET", body=None, cookie=None):
    conn = http.client.HTTPConnection("127.0.0.1", test_port, timeout=5)
    headers = {"Host": "ldi.example.test", "Origin": "https://ldi.example.test"}
    if cookie:
        headers["Cookie"] = cookie
    if body is not None:
        headers["Content-Type"] = "application/json"
    conn.request(method, path, json.dumps(body) if body is not None else None, headers)
    r = conn.getresponse()
    out = (r.status, dict(r.getheaders()), r.read())
    conn.close()
    return out


def ready():
    for _ in range(60):
        try:
            if request("/login")[0] == 200:
                return
        except OSError:
            pass
        time.sleep(1)
    raise AssertionError("Startzeitlimit")


run(["docker", "network", "create", network])
try:
    run(compose + ["up", "-d"])
    ready()
    assert request("/admin")[0] == 401
    token = run(
        compose + ["exec", "-T", "ldi", "python", "-m", "ldi.container_runtime", "--setup-token"]
    ).stdout.strip()
    password = secrets.token_urlsafe(32)
    status, headers, _ = request("/auth/login", "POST", {"setup": token, "password": password})
    assert status == 200
    cookie = headers["set-cookie"].split(";")[0]
    assert request("/admin", cookie=cookie)[0] == 200
    assert request("/admin-backend/v1/admin/ocr-profiles", cookie=cookie)[0] == 200
    if os.environ.get("LDI_UPGRADE_FROM"):
        env["LDI_IMAGE"] = os.environ["LDI_TEST_IMAGE"]
        run(compose + ["up", "-d", "--force-recreate"])
        ready()
        assert request("/admin", cookie=cookie)[0] == 200
        assert request("/admin-backend/v1/admin/ocr-profiles", cookie=cookie)[0] == 200
        print("Update mit vorhandenem Volume und bestehender Anmeldung bestanden.")
    run(compose + ["restart"])
    ready()
    assert request("/admin", cookie=cookie)[0] == 200
    assert (
        "kein Einrichtungscode"
        in run(
            compose
            + ["exec", "-T", "ldi", "python", "-m", "ldi.container_runtime", "--setup-token"]
        ).stdout
    )
    uid = run(compose + ["exec", "-T", "ldi", "id", "-u"]).stdout.strip()
    assert uid == "1000"
    print(
        "Compose-Neuinstallation mit frischem Named Volume, UID 1000, Anmeldung, OCR-API und Sitzungserhalt nach Neustart: bestanden."
    )
finally:
    run(compose + ["down", "--timeout", "30"], check=False)
    run(["docker", "volume", "rm", volume], check=False)
    run(["docker", "network", "rm", network], check=False)
    import shutil

    shutil.rmtree(root)
print("Nur temporäre Testressourcen entfernt.")
