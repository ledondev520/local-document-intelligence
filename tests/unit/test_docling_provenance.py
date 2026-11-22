from types import SimpleNamespace

import pytest

from ldi.adapters.docling import convert
from ldi.jobs import NeedsReview


def test_docling_real_schema_mapping_and_multi_page_tables(tmp_path, monkeypatch):
    pytest.importorskip("docling")
    from docling_core.types.doc import (
        BoundingBox,
        DocItemLabel,
        DoclingDocument,
        ProvenanceItem,
        TableCell,
        TableData,
    )

    doc = DoclingDocument(name="synthetic")

    def provenance(page, span=(0, 9)):
        return ProvenanceItem(
            page_no=page,
            charspan=span,
            bbox=BoundingBox(l=1, t=2, r=10, b=20, coord_origin="TOPLEFT"),
        )

    doc.add_text(label=DocItemLabel.TEXT, text="Page one.", prov=provenance(1))
    table = doc.add_table(
        data=TableData(
            num_rows=1,
            num_cols=1,
            table_cells=[
                TableCell(
                    text="10 EUR",
                    start_row_offset_idx=0,
                    end_row_offset_idx=1,
                    start_col_offset_idx=0,
                    end_col_offset_idx=1,
                )
            ],
        ),
        prov=provenance(2, (0, 0)),
    )
    table.prov.append(provenance(3, (0, 0)))

    class Converter:
        def __init__(self, **kwargs):
            options = kwargs["format_options"][
                next(iter(kwargs["format_options"]))
            ].pipeline_options
            assert options.enable_remote_services is False
            assert options.ocr_options.lang == ["de-DE", "en-US"]

        def convert(self, path):
            return SimpleNamespace(document=doc)

    monkeypatch.setattr("docling.document_converter.DocumentConverter", Converter)
    monkeypatch.setattr("ldi.adapters.docling.sys.platform", "darwin")
    result = convert(tmp_path / "synthetic.pdf", "doc", "a" * 64, 1, tmp_path, ["de-DE", "en-US"])
    assert [s.page for s in result.sources] == [1, 2, 3]
    assert result.sources[0].text == "Page one."
    assert result.sources[0].bbox["coord_origin"] == "TOPLEFT"
    assert all("10 EUR" not in s.text for s in result.sources[1:])
    assert result.sources[1].table["table_cells"][0]["text"] == "10 EUR"
    assert result.docling["name"] == "synthetic"


def test_empty_docling_needs_review(tmp_path, monkeypatch):
    pytest.importorskip("docling")
    from docling_core.types.doc import DoclingDocument

    class Converter:
        def __init__(self, **kwargs):
            pass

        def convert(self, path):
            return SimpleNamespace(document=DoclingDocument(name="empty"))

    monkeypatch.setattr("docling.document_converter.DocumentConverter", Converter)
    monkeypatch.setattr("ldi.adapters.docling.sys.platform", "darwin")
    with pytest.raises(NeedsReview):
        convert(tmp_path / "empty.pdf", "doc", "a" * 64, 1, tmp_path, ["de-DE"])
