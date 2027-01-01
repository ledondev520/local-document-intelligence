from html.parser import HTMLParser

from ldi.web_routes import page_html

PAGES = ["review_ui.html", "knowledge_ui.html", "taxonomy_ui.html", "admin_ui.html", "ocr_ui.html"]
LABELS = ["Dokumentprüfung", "Dokumente befragen", "Taxonomie", "Administration", "OCR-Labor"]


class Navigation(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.active = False
        self.links = []
        self.ids = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("id"):
            self.ids.append(attrs["id"])
        if tag == "nav" and attrs.get("id") == "global-navigation":
            self.active = True
        if tag == "a" and self.active:
            self.links.append(attrs)

    def handle_endtag(self, tag):
        if tag == "nav":
            self.active = False


def test_navigation_identical_routes_and_active_page(env):
    cfg, _ = env
    for index, page in enumerate(PAGES):
        html = page_html(cfg, page)
        nav = Navigation(html)
        assert len(nav.links) == 5
        assert [a["href"] for a in nav.links] == [
            "http://127.0.0.1:8092/",
            "http://127.0.0.1:8092/ask",
            "http://127.0.0.1:8092/taxonomy",
            "http://127.0.0.1:8093/",
            "http://127.0.0.1:8091/",
        ]
        assert [i for i, a in enumerate(nav.links) if a.get("aria-current") == "page"] == [index]
        assert nav.ids.count("navigation-toggle") == 1
        assert "__LDI_NAVIGATION__" not in html
        assert all("target" not in a for a in nav.links)
        if index in [0, 3]:
            assert nav.ids.count("refresh") == 1
        if index == 0:
            assert nav.ids.count("sidebar-toggle") == 1
        public = Navigation(
            page_html(cfg.model_copy(update={"public_origin": "https://ldi.example.test"}), page)
        )
        assert [a["href"] for a in public.links] == ["/", "/ask", "/taxonomy", "/admin", "/ocr"]


def test_paperless_header(env):
    cfg, _ = env
    for page in PAGES:
        assert 'class="paperless-home"' not in page_html(cfg, page)
        active = cfg.model_copy(
            update={"paperless_enabled": True, "paperless_base": "https://api.example.test"}
        )
        assert 'href="https://api.example.test/"' in page_html(active, page)
        active.paperless_browser_base = "https://archive.example.test"
        html = page_html(active, page)
        assert html.count('href="https://archive.example.test/"') == 1
        assert "https://api.example.test" not in html
        assert 'rel="noopener noreferrer"' in html
