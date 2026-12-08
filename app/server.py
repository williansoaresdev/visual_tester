"""Servidor FastAPI: API + arquivos estáticos do dashboard."""


from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from . import __version__

from .storage import BASE_DIR, PROJECTS_DIR  # noqa: F401  (PROJECTS_DIR reexportado)

WEB_DIR = BASE_DIR / "web"


def create_app() -> FastAPI:
    app = FastAPI(title="Visual Tester", version=__version__)

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__}

    # Deve ser o último: serve o dashboard na raiz.
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app
