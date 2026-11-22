"""Hermes read-only wrapper. Run with the project .venv Python."""

import sys

from ldi.cli import hermes_call

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in {"search", "ask", "sources", "status"}:
        raise SystemExit("Only search, ask, sources, status are supported")
    hermes_call(sys.argv[1])
