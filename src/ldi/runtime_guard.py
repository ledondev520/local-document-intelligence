"""Prozessübergreifende Wartungssperre für native LDI-Einstiegspunkte."""

import fcntl
import os
from contextlib import contextmanager


@contextmanager
def runtime_guard(root, exclusive=False):
    root.mkdir(parents=True, exist_ok=True)
    fd = os.open(root / "runtime.lock", os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(fd, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError(
                "LDI-Dienste oder Wartung noch aktiv; Sicherung nicht gestartet"
            ) from None
        yield
    finally:
        os.close(fd)
