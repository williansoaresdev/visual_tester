"""Testes do núcleo (modelos, storage, variáveis, export) - não precisam de navegador.

Uso (na raiz do projeto, com o venv ativo): python tests/smoke_core.py
"""

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from app import storage  # noqa: E402
from app.models import Project, is_valid_slug, slugify  # noqa: E402
from app.runner import StepError, _render  # noqa: E402
from app.server import create_app  # noqa: E402


def main() -> int:
    storage.PROJECTS_DIR = Path(tempfile.mkdtemp(prefix="vt-core-"))
    checks: dict[str, bool] = {}

    checks["slugify"] = slugify("Ação  Teste!") == "acao-teste" and slugify("???") == "projeto"
    checks["slug inválido rejeitado"] = not is_valid_slug("../x") and not is_valid_slug("A b") and is_valid_slug("ok-1")

    try:
        Project.model_validate({"name": "x", "start_url": "u", "tests": [{"name": "t", "steps": [{"type": "voar"}]}]})
        checks["tipo de passo inválido"] = False
    except ValidationError:
        checks["tipo de passo inválido"] = True
    try:
        Project.model_validate({"name": "  ", "start_url": "u"})
        checks["nome vazio rejeitado"] = False
    except ValidationError:
        checks["nome vazio rejeitado"] = True

    checks["variável substituída"] = _render("oi {{ a }}", {"a": "x"}) == "oi x"
    try:
        _render("{{faltando}}", {})
        checks["variável indefinida falha"] = False
    except StepError:
        checks["variável indefinida falha"] = True

    # histórico: limite + limpeza dos screenshots das execuções descartadas
    slug = "hist"
    shots = storage.screenshots_dir(slug)
    shots.mkdir(parents=True)
    for i in range(5):
        (shots / f"run{i}-fail-1.png").write_bytes(b"x")
        storage.append_run(slug, {"id": f"run{i}", "status": "failed"}, limit=3)
    hist = storage.load_history(slug)
    left = sorted(p.name for p in shots.glob("*.png"))
    checks["histórico limitado (mais recente 1º)"] = [r["id"] for r in hist] == ["run4", "run3", "run2"]
    checks["screenshots antigos removidos"] = left == ["run2-fail-1.png", "run3-fail-1.png", "run4-fail-1.png"]
    (storage.PROJECTS_DIR / ".scheduler.json").write_text("{}", encoding="utf-8")
    checks["arquivo interno .scheduler.json não vira projeto"] = ".scheduler" not in storage.list_slugs()
    (storage.PROJECTS_DIR / ".scheduler.json").unlink()
    checks["escrita atômica sem .tmp"] = not list(storage.PROJECTS_DIR.glob("*.tmp"))

    # list_slugs ignora arquivos auxiliares
    p = Project.model_validate({"name": "Exp", "start_url": "http://x", "variables": {"u": "ana", "s": {"value": "seg", "secret": True}},
                                "webhook": {"type": "slack", "url": "https://hooks/seg"}})
    storage.save_project("exp", p)
    storage.history_path("exp").write_text("[]")
    storage.session_path("exp").write_text("{}")
    checks["list_slugs ignora auxiliares"] = storage.list_slugs() == ["exp"]

    # export
    client = TestClient(create_app())
    r = client.get("/api/projects/exp/export")
    d = r.json()
    checks["export: anexo .json"] = "attachment" in r.headers["content-disposition"] and "exp.json" in r.headers["content-disposition"]
    checks["export: segredos em branco"] = d["variables"]["s"]["value"] == "" and d["webhook"]["url"] == "" and "seg" not in r.text
    checks["export: não-secreta preservada"] = d["variables"]["u"] == "ana"
    checks["export ?secrets=true"] = client.get("/api/projects/exp/export?secrets=true").json()["variables"]["s"]["value"] == "seg"
    # reimportar o arquivo exportado
    r2 = client.post("/api/projects", json=d)
    checks["importar arquivo exportado"] = r2.status_code == 201 and r2.json()["slug"] == "exp-2"
    checks["export 404"] = client.get("/api/projects/nada/export").status_code == 404

    for name, ok in checks.items():
        print(("OK   " if ok else "FALHA"), name)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
