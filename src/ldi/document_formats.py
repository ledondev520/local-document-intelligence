"""Dateiformate unabhängig von OCR-Profilen; Freigabe nur bei vollständigem Importweg."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DocumentFormat:
    key: str
    label: str
    extensions: tuple[str, ...]
    route: str
    enabled: bool = False


FORMATS = (
    DocumentFormat("pdf", "PDF", (".pdf",), "pdf", enabled=True),
    DocumentFormat(
        "image",
        "Bilder und Scans",
        (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"),
        "image",
    ),
    DocumentFormat("docx", "Word", (".docx",), "structured"),
    DocumentFormat("odt", "OpenDocument Text", (".odt",), "structured"),
    DocumentFormat("pages", "Apple Pages", (".pages",), "structured"),
)


def format_for_path(path: str | Path) -> DocumentFormat | None:
    """Dateiendung ist nur Routinghinweis, niemals eine Inhaltsvalidierung."""
    suffix = Path(path).suffix.lower()
    return next((fmt for fmt in FORMATS if suffix in fmt.extensions), None)


def accepts_inbox_path(path: str | Path) -> bool:
    fmt = format_for_path(path)
    return fmt is not None and fmt.enabled
