"""Leitura/escrita dos JSON de projetos e histórico (escrita atômica)."""

import json
import os
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Optional

from .models import Project, is_valid_slug

BASE_DIR = Path(__file__).resolve().parent.parent
# VT_PROJECTS_DIR permite apontar para outra pasta (útil em testes).
PROJECTS_DIR = Path(os.environ.get("VT_PROJECTS_DIR") or BASE_DIR / "projects")
MAX_HISTORY = 200
_history_lock = threading.RLock()  # leitura-modificação-escrita do histórico (worker + webhook)


class ProjectNotFound(Exception):
    pass


def _check(slug: str) -> None:
    if not is_valid_slug(slug):
        raise ValueError(f"Slug inválido: {slug!r}")


def _atomic_write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def project_path(slug: str) -> Path:
    _check(slug)
    return PROJECTS_DIR / f"{slug}.json"


def history_path(slug: str) -> Path:
    _check(slug)
    return PROJECTS_DIR / f"{slug}.history.json"


def session_path(slug: str) -> Path:
    _check(slug)
    return PROJECTS_DIR / f"{slug}.session.json"


def screenshots_dir(slug: str) -> Path:
    _check(slug)
    return PROJECTS_DIR / f"{slug}.shots"


def list_slugs() -> list[str]:
    if not PROJECTS_DIR.exists():
        return []
    return sorted(
        p.name[: -len(".json")]
        for p in PROJECTS_DIR.glob("*.json")
        if not p.name.startswith(".")  # arquivos internos (ex.: .scheduler.json) não são projetos
        and not p.name.endswith((".history.json", ".session.json"))
    )


def load_project(slug: str) -> Project:
    path = project_path(slug)
    if not path.exists():
        raise ProjectNotFound(slug)
    return Project.model_validate_json(path.read_text(encoding="utf-8"))


def save_project(slug: str, project: Project) -> None:
    _atomic_write(project_path(slug), project.model_dump(mode="json"))


def delete_project(slug: str) -> None:
    for path in (project_path(slug), history_path(slug), session_path(slug)):
        path.unlink(missing_ok=True)
    shutil.rmtree(screenshots_dir(slug), ignore_errors=True)


def load_history(slug: str) -> list[dict]:
    path = history_path(slug)
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []


def update_run(slug: str, run_id: str, patch: dict) -> None:
    """Mescla campos numa execução já gravada (ex.: resultado do webhook)."""
    with _history_lock:
        history = load_history(slug)
        for run in history:
            if run.get("id") == run_id:
                run.update(patch)
                _atomic_write(history_path(slug), history)
                return


def _prune_step_shots(slug: str, run: dict) -> None:
    """Apaga as imagens dos passos (`<id>-s*`) de uma execução; mantém as de falha (`<id>-fail-*`)."""
    rid = run.get("id")
    for shot in screenshots_dir(slug).glob(f"{rid}-s*"):
        shot.unlink(missing_ok=True)
    for test in run.get("tests", []):
        for st in test.get("steps", []):
            if str(st.get("screenshot") or "").startswith(f"{rid}-s"):
                st["screenshot"] = None
    run["screenshots_pruned"] = True


def append_run(slug: str, run: dict, limit: Optional[int] = MAX_HISTORY,
               keep_shots: Optional[int] = None) -> None:
    """Adiciona uma execução (mais recente primeiro), limita o histórico e a retenção de imagens."""
    with _history_lock:
        history = load_history(slug)
        history.insert(0, run)
        if limit and len(history) > limit:
            for old in history[limit:]:  # remove todos os screenshots das execuções descartadas
                for shot in screenshots_dir(slug).glob(f"{old.get('id')}-*"):
                    shot.unlink(missing_ok=True)
            history = history[:limit]
        if keep_shots:
            for old in history[keep_shots:]:
                if old.get("screenshots") and not old.get("screenshots_pruned"):
                    _prune_step_shots(slug, old)
        _atomic_write(history_path(slug), history)
