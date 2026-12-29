"""Kurzlebiger MLX-Lauf mit eigener GPU-Laufzeit und sicherem Aufräumen."""

import json
import os
import platform
import secrets
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path
from threading import Event

from filelock import FileLock

from ldi.adapters.paddle import availability as paddle_availability
from ldi.adapters.paddle import model_path
from ldi.domain import Extraction
from ldi.jobs import NeedsReview


def python_path():
    return Path(sys.prefix) / "mlx-lab/bin/python"


def availability(cfg):
    if cfg.mlx_remote:
        return {
            "ready": True,
            "message": "Mac-OCR-Dienst konfiguriert; MLX-Verfügbarkeit wird beim Auftrag geprüft.",
        }
    ready = (
        platform.system() == "Darwin"
        and python_path().is_file()
        and paddle_availability(cfg)["ready"]
    )
    return {
        "ready": ready,
        "message": "Paddle MLX: separate Mac-GPU-Laufzeit vorhanden; Prüfung beim Start."
        if ready
        else "Paddle MLX benötigt die separate lokale MLX-Umgebung und Paddle-Gewichte.",
    }


def stop(process):
    if process and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


class PaddleMLXAdapter:
    def __init__(self, cfg):
        self.cfg = cfg
        self.cancel_event = Event()

    def check_cancel(self):
        if self.cancel_event.is_set():
            raise NeedsReview("paddle_cancelled")

    def extract(self, path, doc, output):
        if self.cfg.mlx_remote:
            from ldi.apple_ocr import remote_extract

            self.check_cancel()
            return remote_extract(self.cfg, path, doc, mode="paddle-mlx")
        if not availability(self.cfg)["ready"]:
            raise NeedsReview("paddle_models_missing")
        env = {
            **os.environ,
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "HF_HUB_DISABLE_TELEMETRY": "1",
            "PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK": "True",
            "NO_PROXY": "127.0.0.1",
            "no_proxy": "127.0.0.1",
        }
        server = worker = None
        deadline = time.monotonic() + self.cfg.process_timeout
        ready, error = output.with_suffix(".ready"), output.with_suffix(".error")
        recovered = Path(str(ready) + ".recovered")
        recovered.unlink(missing_ok=True)
        ready.unlink(missing_ok=True)
        error.unlink(missing_ok=True)
        try:
            with (
                FileLock(str(self.cfg.data_root / "ocr.lock"), timeout=self.cfg.process_timeout),
                ExitStack() as cleanup,
            ):
                cleanup.callback(lambda: stop(server))
                cleanup.callback(lambda: stop(worker))
                self.check_cancel()
                token = secrets.token_urlsafe(32)
                server = subprocess.Popen(
                    [str(python_path()), str(Path(__file__).with_name("mlx_server.py"))],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    env=env,
                )
                assert server.stdin is not None
                server.stdin.write(
                    json.dumps(
                        {
                            "model": str(
                                model_path(self.cfg)
                                / ("PaddleOCR-VL-" + self.cfg.paddle_model_version)
                            ),
                            "token": token,
                            "ready": str(ready),
                            "error": str(error),
                        }
                    )
                    + "\n"
                )
                server.stdin.close()
                while not ready.exists():
                    self.check_cancel()
                    if server.poll() is not None:
                        raise NeedsReview("paddle_mlx_start_failed")
                    if time.monotonic() >= deadline:
                        raise NeedsReview("paddle_block_timeout")
                    time.sleep(0.1)
                payload = {
                    "path": str(path),
                    "model": str(model_path(self.cfg)),
                    "document_id": doc.id,
                    "sha256": doc.sha256,
                    "generation": doc.generation,
                    "lock": str(output.with_suffix(".lock")),
                    "timeout": self.cfg.process_timeout,
                    "image_ocr": self.cfg.paddle_image_ocr,
                    "version": self.cfg.paddle_model_version,
                    "server_url": f"http://127.0.0.1:{int(ready.read_text())}/{token}",
                }
                worker = subprocess.Popen(
                    [sys.executable, "-m", "ldi.adapters.paddle", str(output)],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    env=env,
                )
                pending: str | None = json.dumps(payload)
                while True:
                    self.check_cancel()
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise NeedsReview("paddle_block_timeout")
                    try:
                        worker.communicate(pending, timeout=min(0.2, remaining))
                        break
                    except subprocess.TimeoutExpired:
                        pending = None
                if worker.returncode:
                    reason = error.read_text() if error.exists() else "paddle_failed_or_incomplete"
                    if worker.returncode == 2 and output.is_file():
                        reported = json.loads(output.read_text()).get("reason")
                        if reported in {
                            "paddle_block_timeout",
                            "paddle_repetition_loop",
                            "paddle_output_truncated",
                            "paddle_empty_page",
                        }:
                            reason = reported
                    raise NeedsReview(reason)
                result = Extraction.model_validate_json(output.read_text())
                if not result.sources or any(
                    s.document_id != doc.id
                    or s.sha256 != doc.sha256
                    or s.generation != doc.generation
                    for s in result.sources
                ):
                    raise NeedsReview("paddle_invalid_sources")
                if recovered.exists():
                    result.docling["mlx_recovered_regions"] = int(recovered.read_text())
                return result
        finally:
            stop(worker)
            stop(server)
            ready.unlink(missing_ok=True)
            error.unlink(missing_ok=True)
            recovered.unlink(missing_ok=True)
