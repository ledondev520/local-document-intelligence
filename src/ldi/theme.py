"""Gemeinsames Erscheinungsbild aller lokalen Oberflächen."""

from pathlib import Path

from fastapi.responses import Response


def install_theme(app):
    @app.get("/favicon.svg")
    def favicon():
        return Response(
            Path(__file__).with_name("favicon.svg").read_text(), media_type="image/svg+xml"
        )

    @app.get("/theme.css")
    def css():
        return Response(Path(__file__).with_name("theme.css").read_text(), media_type="text/css")

    @app.get("/theme.js")
    def js():
        return Response(
            Path(__file__).with_name("theme.js").read_text(), media_type="text/javascript"
        )
