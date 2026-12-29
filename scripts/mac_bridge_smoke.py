"""Docker→TLS→Mac-Smoke mit synthetischem Ziel; keine echten Dokumente/Modelle."""

import os
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml

root = Path(tempfile.mkdtemp(prefix="ldi-bridge-test-"))
os.chmod(root, 0o700)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"data":[{"id":"synthetic"}]}')

    def log_message(self, *args):
        pass


server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
key, cert = root / "key.pem", root / "cert.pem"
subprocess.run(
    [
        "openssl",
        "req",
        "-x509",
        "-newkey",
        "rsa:2048",
        "-nodes",
        "-days",
        "1",
        "-subj",
        "/CN=host.docker.internal",
        "-addext",
        "subjectAltName=DNS:host.docker.internal",
        "-keyout",
        str(key),
        "-out",
        str(cert),
    ],
    check=True,
    capture_output=True,
)
key.chmod(0o600)
token = secrets.token_urlsafe(48)
config = root / "bridge.yaml"
config.write_text(
    yaml.safe_dump(
        {"upstream": f"http://127.0.0.1:{server.server_port}", "kind": "model", "token": token}
    )
)
config.chmod(0o600)
# Client receives only public certificate and its token, never the private TLS key.
client = root / "client"
client.mkdir(mode=0o700)
(client / "ca.pem").write_bytes(cert.read_bytes())
(client / "token").write_text(token)
(client / "token").chmod(0o600)
code = """
import ssl,urllib.request,urllib.error,json,os
from pathlib import Path
ctx=ssl.create_default_context(cafile='/test/ca.pem')
url='https://host.docker.internal:'+os.environ['TEST_PORT']+'/v1/models'
def call(token,context):
 return urllib.request.urlopen(urllib.request.Request(url,headers={'Authorization':'Bearer '+token}),context=context,timeout=10)
token=Path('/test/token').read_text()
assert json.load(call(token,ctx))['data'][0]['id']=='synthetic'
try: call('invalid',ctx)
except urllib.error.HTTPError as e: assert e.code==401
else: raise AssertionError('Missing auth')
try: call(token,ssl.create_default_context())
except urllib.error.URLError: pass
else: raise AssertionError('Missing TLS validation')
print('BESTANDEN: Docker → verifiziertes TLS → Mac-Loopback; falsches Token und unbekannte CA abgewiesen.')
"""
log = (root / "server.log").open("wb")
process = subprocess.Popen(
    [
        sys.executable,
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
    ],
    stdout=log,
    stderr=log,
)
try:
    for _ in range(50):
        if process.poll() is not None:
            raise RuntimeError("Brücke beendet; Testlog prüfen")
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                break
        time.sleep(0.1)
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--pull",
            "never",
            "--entrypoint",
            "python",
            "-e",
            f"TEST_PORT={port}",
            "-v",
            f"{client}:/test:ro",
            os.environ["LDI_TEST_IMAGE"],
            "-c",
            code,
        ],
        check=True,
    )
finally:
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
    log.close()
    server.shutdown()
    server.server_close()
    print("Private synthetische Testartefakte:", root)
