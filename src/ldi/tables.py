"""Verlustfreie Zellansicht für die Modelleingabe; Rohquellen bleiben erhalten."""

import json


def table_text(source):
    table = source.table
    # Mehrseitige Tabellen haben noch keine sichere Zell-/Seitenzuordnung.
    if not table or source.text.startswith("Mehrseitige Tabelle;"):
        return source.text
    cells = table.get("table_cells", [])
    if not cells:
        return source.text
    result = []
    for cell in cells:
        keys = (
            "start_row_offset_idx",
            "end_row_offset_idx",
            "start_col_offset_idx",
            "end_col_offset_idx",
        )
        if any(type(cell.get(k)) is not int for k in keys):
            return source.text
        r, re, c, ce = (cell[k] for k in keys)
        if not (0 <= r < re and 0 <= c < ce):
            return source.text
        result.append({"rows": [r + 1, re], "columns": [c + 1, ce], "text": cell.get("text", "")})
    return "Table cells (inclusive row/column ranges):\n" + json.dumps(result, ensure_ascii=False)
