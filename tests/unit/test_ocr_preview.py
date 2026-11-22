from ldi.ocr_preview import render_preview


def test_mixed_markdown_html_tables_and_spans():
    raw = "## Rechnung\n\n| Netto | Steuer |\n| --- | --- |\n| 100 | 19 |\n\n<table><tr><td colspan='2' rowspan='3'>Gesamt 119</td></tr></table>"
    html = render_preview(raw)
    assert "<h2>Rechnung</h2>" in html
    assert html.count("<table>") == 2
    assert 'colspan="2" rowspan="3"' in html
    assert "Gesamt 119" in html


def test_preview_cannot_execute_or_load_resources():
    raw = """<script>alert(1)</script><img src="https://example.org/a" onerror="alert(1)">
<svg><a href="javascript:alert(1)">Test</a></svg>
<iframe srcdoc="danger"></iframe><style>body{display:none}</style>
<table style="color:red"><tr><td onclick="alert(1)" colspan="99999">Text</td></tr></table>

![Bild](https://example.org/image)
[Link](javascript:alert(1))"""
    html = render_preview(raw)
    for forbidden in (
        "<script",
        "<img",
        "<svg",
        "<a ",
        "<iframe",
        "<style",
        "onclick=",
        "src=",
        "style=",
    ):
        assert forbidden not in html
    assert 'colspan="100"' in html
    assert "Text" in html


def test_literal_markup_in_code_stays_literal():
    assert "&lt;table&gt;" in render_preview("```html\n<table>\n```")
