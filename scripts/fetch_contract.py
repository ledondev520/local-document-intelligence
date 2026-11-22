import urllib.request
from pathlib import Path

base = "https://raw.githubusercontent.com/paperless-ngx/paperless-ngx/v2.20.0/"
for name in [
    "src/documents/models.py",
    "src/documents/serialisers.py",
    "src/documents/filters.py",
    "src/documents/views.py",
    "docs/api.md",
]:
    try:
        text = urllib.request.urlopen(base + name, timeout=30).read()
        Path("/private/tmp/ldi-paperless-" + name.split("/")[-1]).write_bytes(text)
        print(name, len(text))
    except Exception as e:
        print(name, type(e).__name__)
