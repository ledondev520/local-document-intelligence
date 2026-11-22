"""Passive HTML-/Markdown-Vorschau: keine Skripte, Links oder externen Ressourcen."""

from html import escape
from html.parser import HTMLParser

from markdown_it import MarkdownIt

TAGS = frozenset(
    "p br hr h1 h2 h3 h4 h5 h6 strong b em i u s del sub sup pre code blockquote ul ol li table thead tbody tfoot tr th td caption div span".split()
)


class PassiveHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag not in TAGS:
            return
        safe = ""
        if tag in {"td", "th"}:
            for key, value in attrs:
                if key in {"colspan", "rowspan"} and value and value.isascii() and value.isdigit():
                    safe += f' {key}="{min(100, max(1, int(value[:3])))}"'
        self.parts.append(f"<{tag}{safe}>")

    def handle_endtag(self, tag):
        if tag in TAGS and tag not in {"br", "hr"}:
            self.parts.append(f"</{tag}>")

    def handle_data(self, data):
        self.parts.append(escape(data))


def render_preview(text):
    rendered = MarkdownIt("commonmark", {"html": True}).enable("table").render(text)
    parser = PassiveHTML()
    parser.feed(rendered)
    parser.close()
    return "".join(parser.parts)
