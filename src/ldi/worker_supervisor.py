"""Verwaltet ausschließlich den selbst gestarteten LDI-Worker, keine fremden PIDs."""

from __future__ import annotations

import os
import subprocess
import sys
import threading

from filelock import FileLock


class WorkerSupervisor:
    def __init__(self, cfg):
        self.cfg = cfg
        self.process = None
        self.busy = False
        self.error = None
        self.closing = False
        self.mutex = threading.Lock()
        self.thread = None
        cfg.data_root.mkdir(parents=True, exist_ok=True)
        self.lock = FileLock(str(cfg.data_root / "admin-worker.lock"), timeout=0)

    def _spawn(self):
        path = self.cfg.data_root / "worker-admin.log"
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "ab") as log:
            self.process = subprocess.Popen(
                [sys.executable, "-c", "from ldi.cli import main; main()", "worker"],
                stdout=log,
                stderr=log,
                start_new_session=True,
            )

    def start(self):
        self.lock.acquire()
        try:
            self._spawn()
        except Exception:
            self.lock.release()
            raise

    def status(self):
        with self.mutex:
            running = self.process is not None and self.process.poll() is None
            return {
                "state": "restarting" if self.busy else "running" if running else "stopped",
                "pid": self.process.pid if running and self.process is not None else None,
                "error": self.error,
            }

    def restart(self):
        with self.mutex:
            if self.busy or self.closing:
                return False
            self.busy = True
            self.error = None
        self.thread = threading.Thread(target=self._restart, daemon=True)
        self.thread.start()
        return True

    def _stop(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=self.cfg.process_timeout + self.cfg.http_timeout + 30)

    def _restart(self):
        try:
            self._stop()
            with self.mutex:
                if not self.closing:
                    self._spawn()
        except subprocess.TimeoutExpired:
            self.error = "worker_stop_timeout"
        except Exception:
            self.error = "worker_restart_failed"
        finally:
            with self.mutex:
                self.busy = False

    def close(self):
        with self.mutex:
            self.closing = True
        if self.thread:
            self.thread.join(timeout=self.cfg.process_timeout + self.cfg.http_timeout + 35)
        try:
            self._stop()
        finally:
            self.lock.release()
