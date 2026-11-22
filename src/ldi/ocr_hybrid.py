"""Räumlicher Laborabgleich; keine Bestätigung oder Erfindung von Zellwerten."""

import re
from html import escape
from html.parser import HTMLParser

from ldi.domain import Extraction, Source
from ldi.jobs import NeedsReview


def rect(source):
    b = source.bbox or {}
    if b.get("coord_origin") != "TOPLEFT":
        return None
    try:
        x = [float(b[k]) for k in ("l", "t", "r", "b")]
        if b.get("unit") == "pixel":
            w, h = float(b["page_width"]), float(b["page_height"])
            x = [x[0] / w, x[1] / h, x[2] / w, x[3] / h]
        elif b.get("unit") != "normalized":
            return None
        if not all(-0.01 <= v <= 1.01 for v in x) or x[2] <= x[0] or x[3] <= x[1]:
            return None
        return x
    except (KeyError, ValueError, TypeError, ZeroDivisionError):
        return None


def coverage(line, block):
    return (
        max(0, min(line[2], block[2]) - max(line[0], block[0]))
        * max(0, min(line[3], block[3]) - max(line[1], block[1]))
        / ((line[2] - line[0]) * (line[3] - line[1]))
    )


class Plain(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.parts = []
        self.feed(text)

    def handle_data(self, data):
        self.parts.append(data)


def numbers(text):
    plain = " ".join(Plain(text).parts)
    return set(re.findall(r"(?<!\w)\d[\d.,]*[,.]\d{2}(?!\w)", plain))


def spatial_table(items):
    # Nur räumliche Zeilen/Spalten; keine Rekonstruktion angeblich sicherer Zellen.
    rows: list[tuple[float, float, list[Source]]] = []
    for item in sorted(items, key=lambda s: (rect(s)[1], rect(s)[0])):
        b = rect(item)
        center = (b[1] + b[3]) / 2
        row = next((r for r in rows if abs(r[0] - center) <= min(r[1], b[3] - b[1]) * 0.45), None)
        if row is None:
            rows.append((center, b[3] - b[1], [item]))
        else:
            row[2].append(item)
    anchors: list[float] = []
    for x in sorted(rect(s)[0] for s in items):
        if not anchors or x - anchors[-1] > 0.035:
            anchors.append(x)
    result = ["<table><tbody>"]
    for _, _, row_items in rows:
        cells: list[list[str]] = [[] for _ in anchors]
        for item in sorted(row_items, key=lambda s: rect(s)[0]):
            col = min(range(len(anchors)), key=lambda i: abs(anchors[i] - rect(item)[0]))
            cells[col].append(escape(item.text))
        result.append("<tr>" + "".join("<td>" + "<br>".join(c) + "</td>" for c in cells) + "</tr>")
    return "".join(result) + "</tbody></table>"


def combine(apple: Extraction, paddle: Extraction):
    identities = {(s.document_id, s.sha256, s.generation) for s in apple.sources + paddle.sources}
    if len(identities) != 1 or not apple.sources or not paddle.sources:
        raise NeedsReview("hybrid_source_identity_mismatch")
    groups: dict[str, list[Source]] = {s.id: [] for s in paddle.sources}
    unmatched, ambiguous = [], []
    for line in apple.sources:
        b = rect(line)
        matches = (
            []
            if b is None
            else [
                s
                for s in paddle.sources
                if s.page == line.page and rect(s) and coverage(b, rect(s)) >= 0.6
            ]
        )
        if len(matches) == 1:
            groups[matches[0].id].append(line)
        else:
            unmatched.append(line)
            if len(matches) > 1:
                ambiguous.append(line.id)
    output, audit = [], []
    for page in sorted({s.page for s in apple.sources + paddle.sources}):
        output.append(f"<h2>Seite {page}</h2>")
        for block in [s for s in paddle.sources if s.page == page]:
            items = groups[block.id]
            kind = block.element.rsplit("/", 1)[-1]
            label = "Tabelle" if kind == "table" else "Textbereich"
            output.append(f"<h3>{label} · Paddle-Layout / Apple-Text</h3>")
            if not items:
                output.append(
                    "<p><strong>Zu prüfen: keine eindeutige Apple-Textzuordnung. Paddle-Inhalt nur in der Originalausgabe.</strong></p>"
                )
            else:
                if kind == "table":
                    output.append(
                        "<p><strong>Vorläufige Zeilen-/Spaltenzuordnung aus Textpositionen; keine bestätigten Tabellenzellen.</strong></p>"
                    )
                    output.append(spatial_table(items))
                else:
                    text = "\n".join(
                        s.text for s in sorted(items, key=lambda s: (rect(s)[1], rect(s)[0]))
                    )
                    output.append("<pre>" + escape(text) + "</pre>")
            a = numbers(" ".join(s.text for s in items))
            p = numbers(block.text)
            differing = a != p
            if differing:
                output.append(
                    "<p><strong>Zahlenabweichung – am Original prüfen.</strong> Nur Apple: "
                    + escape(", ".join(sorted(a - p)) or "–")
                    + "; nur Paddle: "
                    + escape(", ".join(sorted(p - a)) or "–")
                    + "</p>"
                )
            output.append(f"<p>Belege: {len(items)} Apple-Textstellen; 1 Paddle-Bereich.</p>")
            audit.append(
                {
                    "paddle_source": block.id,
                    "apple_sources": [s.id for s in items],
                    "numbers_differ": differing,
                    "table_provisional": kind == "table",
                }
            )
        remaining = [s for s in unmatched if s.page == page]
        if remaining:
            output.append(
                "<h3>Zusätzliche Apple-Textstellen · ohne eindeutige Layoutzuordnung</h3><pre>"
                + escape("\n".join(s.text for s in remaining))
                + "</pre>"
            )
    html = "\n\n".join(output)
    return Extraction(
        sources=apple.sources,
        markdown=html,
        docling={
            "engine": "hybrid-lab",
            "associations": audit,
            "unmatched": [s.id for s in unmatched],
            "ambiguous": ambiguous,
        },
    )
