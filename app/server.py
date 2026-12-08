"""Servidor FastAPI: API REST + SSE + arquivos estáticos do dashboard."""

import json
import re

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from contextlib import asynccontextmanager

from . import __version__, notifier, storage
from .events import bus
from .models import Project, Schedule, Variable, is_valid_slug, slugify
from .runs import manager
from .scheduler import next_times, scheduler
from .storage import BASE_DIR, PROJECTS_DIR  # noqa: F401  (PROJECTS_DIR reexportado)

WEB_DIR = BASE_DIR / "web"
MASK = "***"
SHOT_RE = re.compile(r"^[A-Za-z0-9._-]+\.(png|jpg)$")


def _slug_or_404(slug: str) -> str:
    if not is_valid_slug(slug) or not storage.project_path(slug).exists():
        raise HTTPException(404, "Projeto não encontrado.")
    return slug


def _masked(project: Project) -> dict:
    """Dados do projeto com variáveis secretas mascaradas (para a UI)."""
    data = project.model_dump(mode="json")
    for key, var in project.resolved_variables().items():
        data["variables"][key] = {"value": MASK if var.secret and var.value else var.value,
                                  "secret": var.secret}
    return data


def _restore_masked(new: Project, old: Project) -> Project:
    """Se a UI devolveu '***' numa variável secreta, mantém o valor antigo."""
    old_vars = old.resolved_variables()
    merged: dict[str, Variable] = {}
    for key, var in new.resolved_variables().items():
        if var.secret and var.value == MASK and key in old_vars:
            var = Variable(value=old_vars[key].value, secret=True)
        merged[key] = var
    return new.model_copy(update={"variables": merged})


def _parse(data: dict) -> Project:
    try:
        return Project.model_validate(data)
    except ValidationError as exc:
        raise HTTPException(422, json.loads(exc.json()))


def _summary(slug: str) -> dict:
    try:
        project = storage.load_project(slug)
    except Exception as exc:  # JSON inválido não derruba a listagem
        return {"slug": slug, "name": slug, "error": f"Projeto inválido: {exc}"}
    history = [r for r in storage.load_history(slug) if r.get("status") != "skipped"]
    last = history[0] if history else None
    ok = sum(1 for r in history if r.get("status") == "success")
    return {
        "slug": slug,
        "name": project.name,
        "start_url": project.start_url,
        "tests": len(project.tests),
        "steps": project.total_steps(),
        "running": manager.is_running(slug),
        "queued": manager.is_queued(slug),
        "next_run": scheduler.next_run(slug),
        "runs": len(history),
        "success_rate": round(100 * ok / len(history)) if history else None,
        "last_run": ({k: last.get(k) for k in ("id", "started_at", "duration_s", "status", "totals")}
                     if last else None),
    }


@asynccontextmanager
async def _lifespan(app: FastAPI):
    scheduler.start()
    yield
    scheduler.stop()


def create_app() -> FastAPI:
    app = FastAPI(title="Visual Tester", version=__version__, lifespan=_lifespan)

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__}

    @app.get("/api/projects")
    def list_projects() -> list[dict]:
        return [_summary(s) for s in storage.list_slugs()]

    @app.post("/api/projects", status_code=201)
    def create_project(data: dict = Body(...)) -> dict:
        project = _parse(data)
        base = slugify(project.name)
        slug, n = base, 2
        while storage.project_path(slug).exists():
            slug, n = f"{base}-{n}", n + 1
        storage.save_project(slug, project)
        scheduler.sync(slug)
        return {"slug": slug, **_masked(project)}

    @app.get("/api/projects/{slug}")
    def get_project(slug: str) -> dict:
        _slug_or_404(slug)
        return {"slug": slug, "running": manager.is_running(slug), "next_run": scheduler.next_run(slug),
                **_masked(storage.load_project(slug))}

    @app.put("/api/projects/{slug}")
    def update_project(slug: str, data: dict = Body(...)) -> dict:
        _slug_or_404(slug)
        if manager.is_running(slug):
            raise HTTPException(409, "Não é possível editar durante uma execução.")
        project = _restore_masked(_parse(data), storage.load_project(slug))
        storage.save_project(slug, project)
        scheduler.sync(slug)
        return {"slug": slug, **_masked(project)}

    @app.delete("/api/projects/{slug}", status_code=204)
    def delete_project(slug: str) -> None:
        _slug_or_404(slug)
        if manager.is_running(slug):
            raise HTTPException(409, "Não é possível excluir durante uma execução.")
        storage.delete_project(slug)
        scheduler.remove(slug)

    @app.get("/api/events")
    def global_events() -> StreamingResponse:
        """SSE global: run_queued, run_started, run_finished, run_skipped, scheduler_changed."""
        def gen():
            yield ": conectado\n\n"
            for ev in bus.stream():
                if ev is None:
                    yield ": keepalive\n\n"
                else:
                    yield f"event: {ev['event']}\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"
        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/scheduler")
    def scheduler_status() -> dict:
        return scheduler.status()

    @app.post("/api/scheduler/pause")
    def scheduler_pause() -> dict:
        scheduler.set_paused(True)
        return scheduler.status()

    @app.post("/api/scheduler/resume")
    def scheduler_resume() -> dict:
        scheduler.set_paused(False)
        return scheduler.status()

    @app.post("/api/schedule/preview")
    def schedule_preview(data: dict = Body(...)) -> dict:
        """Próximas execuções de um agendamento (usado pelo editor)."""
        try:
            sched = Schedule.model_validate(data)
        except ValidationError as exc:
            raise HTTPException(422, json.loads(exc.json()))
        return {"next": [t.isoformat() for t in next_times(sched, 5)]}

    @app.get("/api/projects/{slug}/export")
    def export_project(slug: str, secrets: bool = False) -> Response:
        """Baixa o JSON do projeto. Por padrão sem segredos (senhas e URL do webhook em branco)."""
        _slug_or_404(slug)
        data = storage.load_project(slug).model_dump(mode="json")
        if not secrets:
            for key, var in storage.load_project(slug).resolved_variables().items():
                if var.secret:
                    data["variables"][key] = {"value": "", "secret": True}
            if data.get("webhook"):
                data["webhook"]["url"] = ""
        return Response(json.dumps(data, ensure_ascii=False, indent=2), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{slug}.json"'})

    @app.post("/api/webhook/test")
    def webhook_test(data: dict = Body(...)) -> dict:
        """Envia uma mensagem de exemplo ao webhook informado (tipo + url)."""
        wtype, url = data.get("type"), str(data.get("url") or "")
        if wtype not in ("slack", "teams") or not url.strip():
            raise HTTPException(422, "Informe 'type' (slack|teams) e 'url'.")
        payload = notifier.build_payload(wtype, "Teste do Visual Tester", notifier.sample_run())
        return notifier.send(wtype, url, payload)

    @app.get("/api/projects/{slug}/history")
    def history(slug: str) -> list[dict]:
        _slug_or_404(slug)
        return storage.load_history(slug)

    @app.post("/api/projects/{slug}/run", status_code=202)
    def run(slug: str) -> dict:
        _slug_or_404(slug)
        try:
            state = manager.start(slug)
        except RuntimeError as exc:
            raise HTTPException(409, str(exc))
        except ValidationError as exc:
            raise HTTPException(422, f"Projeto inválido: {exc}")
        return {"slug": slug, "started": True, "events_url": f"/api/projects/{slug}/events"}

    @app.post("/api/projects/{slug}/stop")
    def stop(slug: str) -> dict:
        _slug_or_404(slug)
        return {"slug": slug, "stopping": manager.stop(slug)}

    @app.get("/api/projects/{slug}/events")
    def events(slug: str) -> StreamingResponse:
        """SSE: eventos da execução ativa (ou da última, se já terminou)."""
        _slug_or_404(slug)
        state = manager.get(slug)
        if state is None:
            raise HTTPException(404, "Nenhuma execução nesta sessão.")

        def gen():
            for ev in state.stream():
                if ev is None:
                    yield ": keepalive\n\n"
                else:
                    yield f"event: {ev['event']}\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/projects/{slug}/screenshots/{name}")
    def screenshot(slug: str, name: str) -> FileResponse:
        _slug_or_404(slug)
        if not SHOT_RE.match(name):
            raise HTTPException(400, "Nome de arquivo inválido.")
        path = storage.screenshots_dir(slug) / name
        if not path.exists():
            raise HTTPException(404, "Screenshot não encontrado.")
        return FileResponse(path, media_type="image/jpeg" if name.endswith(".jpg") else "image/png",
                            headers={"Cache-Control": "private, max-age=3600"})

    # Deve ser o último: serve o dashboard na raiz.
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app
