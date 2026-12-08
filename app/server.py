"""Servidor FastAPI: API + arquivos estáticos do dashboard."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from . import __version__

BASE_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = BASE_DIR / "web"
PROJECTS_DIR = BASE_DIR / "projects"


def create_app() -> FastAPI:
    app = FastAPI(title="Visual Tester", version=__version__)

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__}

    # Deve ser o último: serve o dashboard na raiz.
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app
