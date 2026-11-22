"""Bounded subprocess renderer for authenticated PDF page previews."""

import resource
import sys

import pypdfium2 as pdfium


def main():
    resource.setrlimit(resource.RLIMIT_CPU, (30, 35))
    resource.setrlimit(resource.RLIMIT_FSIZE, (32 * 1024 * 1024, 32 * 1024 * 1024))
    doc = pdfium.PdfDocument(sys.argv[1])
    try:
        index = int(sys.argv[2]) - 1
        if not 0 <= index < len(doc):
            return 2
        page = doc[index]
        width, height = page.get_size()
        scale = min(2.0, 3500 / max(width, height))
        bitmap = page.render(scale=scale)
        bitmap.to_pil().save(sys.argv[3], "PNG")
        print(len(doc))
        bitmap.close()
        page.close()
    finally:
        doc.close()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(1)
