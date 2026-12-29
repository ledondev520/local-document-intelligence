"""Isolierter Desktop-Test; LDI_TEST_IMAGE muss lokal vorhanden sein. Keine OCR-Abnahme."""

import json
import os
import secrets
import socket
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

from ldi.portable_setup import initialize

root = Path(tempfile.mkdtemp(prefix="ldi-desktop-smoke-"))
initialize(root / "installation", "https://models.example.test/v1", "synthetic")
ports = []
for _ in range(3):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        ports.append(s.getsockname()[1])
env = {
    **os.environ,
    "LDI_HOME": str(root / "installation"),
    "LDI_IMAGE": os.environ["LDI_TEST_IMAGE"],
    **dict(zip(("LDI_OCR_PORT", "LDI_REVIEW_PORT", "LDI_ADMIN_PORT"), map(str, ports))),
}
cmd = ["docker", "compose", "-p", root.name, "-f", "infra/desktop/compose.yaml"]


def run(args):
    r = subprocess.run(cmd + args, env=env, capture_output=True, text=True)
    if r.returncode:
        print(r.stderr)
        r.check_returncode()
    return r.stdout


def req(path, body=None, cookie=None):
    headers = {"Origin": f"http://127.0.0.1:{ports[2]}"}
    if cookie:
        headers["Cookie"] = cookie
    if body is not None:
        headers["Content-Type"] = "application/json"
    r = urllib.request.Request(
        f"http://127.0.0.1:{ports[2]}" + path,
        data=json.dumps(body).encode() if body else None,
        headers=headers,
    )
    return urllib.request.urlopen(r, timeout=5)


def ready():
    for _ in range(60):
        try:
            for port in ports:
                assert (
                    urllib.request.urlopen(f"http://127.0.0.1:{port}/login", timeout=3).status
                    == 200
                )
            return
        except OSError:
            time.sleep(1)
    raise RuntimeError("Startzeitlimit")


try:
    run(["config", "--quiet"])
    run(["up", "-d", "--pull", "never"])
    ready()
    token = run(
        ["exec", "-T", "ldi", "python", "-m", "ldi.container_runtime", "--setup-token"]
    ).strip()
    with req("/auth/login", {"setup": token, "password": secrets.token_urlsafe(32)}) as response:
        cookie = response.headers["Set-Cookie"].split(";")[0]
    assert req("/", cookie=cookie).status == 200
    run(["restart"])
    ready()
    assert req("/", cookie=cookie).status == 200
    print(
        "BESTANDEN: drei Login-Seiten, Passwort-Einrichtung, Admin-Anmeldung, Neustart mit Sitzungserhalt. Synthetische Daten, keine OCR-/Modellabnahme."
    )
finally:
    run(["down"])
    print("Testdaten:", root)
