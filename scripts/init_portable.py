"""Kompatibler Aufruf der auch im Container verfügbaren Ersteinrichtung."""

from ldi.portable_setup import initialize, main  # noqa: F401

if __name__ == "__main__":
    main()
