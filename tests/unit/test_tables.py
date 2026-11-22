import json
from types import SimpleNamespace

from ldi.tables import table_text


def test_spanning_cell_once_and_independent_repetitions_preserved():
    cells = [
        dict(
            start_row_offset_idx=r,
            end_row_offset_idx=r + 1,
            start_col_offset_idx=c,
            end_col_offset_idx=end,
            text=text,
        )
        for r, c, end, text in [
            (0, 0, 5, "Netto"),
            (0, 5, 6, "100,00"),
            (1, 0, 1, "gleich"),
            (1, 1, 2, "gleich"),
        ]
    ]
    source = SimpleNamespace(
        text="Netto | Netto | Netto | Netto | Netto | 100,00", table={"table_cells": cells}
    )
    text = table_text(source)
    data = json.loads(text.split("\n", 1)[1])
    assert text.count("Netto") == 1
    assert text.count("gleich") == 2
    assert data[0]["columns"] == [1, 5]
    assert data[1]["text"] == "100,00"
    assert source.text.count("Netto") == 5


def test_unmapped_multipage_and_malformed_tables_keep_raw_text():
    for text, cells in [
        ("Mehrseitige Tabelle; Zellzuordnung prüfen.", [{"text": "geheim"}]),
        ("Original", [{"text": "unvollständig"}]),
    ]:
        assert table_text(SimpleNamespace(text=text, table={"table_cells": cells})) == text
