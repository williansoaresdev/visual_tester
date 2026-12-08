"""Teste de fumaça do executor, contra um site local de demonstração.

Uso (na raiz do projeto, com o venv ativo): python tests/smoke_runner.py
Usa um slug temporário e limpa tudo no final.
"""

import functools
import http.server
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import storage  # noqa: E402
from app.models import Project  # noqa: E402
from app.runner import run_project  # noqa: E402

SLUG = "smoke-test-tmp"


def main() -> int:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler,
                                directory=str(ROOT / "tests" / "demo_site"))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}/"

    project = Project.model_validate({
        "name": "Smoke", "start_url": base, "headless": True, "default_timeout_ms": 3000,
        "variables": {"usuario": "ana", "senha": {"value": "s3cr3t", "secret": True}},
        "tests": [
            {"name": "login ok", "steps": [
                {"type": "goto", "url": "{{start_url}}"},
                {"type": "wait_for", "selector": "#login-form"},
                {"type": "fill", "selector": "#user", "value": "{{usuario}}"},
                {"type": "fill", "selector": "#pass", "value": "{{senha}}"},
                {"type": "select", "selector": "#perfil", "value": "Administrador"},
                {"type": "check", "selector": "#lembrar"},
                {"type": "click", "selector": "#entrar"},
                {"type": "assert_text", "selector": ".dashboard", "value": "Bem-vindo, ana (adm)"},
                {"type": "assert_url", "value": "#logado"},
                {"type": "save_session"},
            ]},
            {"name": "falha esperada", "steps": [
                {"type": "goto", "url": "{{start_url}}"},
                {"type": "fill", "selector": "#nao-existe", "value": "{{senha}}", "timeout_ms": 500},
                {"type": "click", "selector": "#entrar"},
            ]},
        ],
    })
    storage.save_project(SLUG, project)
    events = []
    try:
        run = run_project(SLUG, project, on_event=events.append)
        t = run["totals"]
        checks = {
            "status failed": run["status"] == "failed",
            "11 passos ok (10 + goto)": t["steps_ok"] == 11,
            "1 falho, 1 pulado": t["steps_failed"] == 1 and t["steps_skipped"] == 1,
            "1 de 2 testes ok": t["tests_ok"] == 1,
            "screenshot da falha": bool(run["tests"][1]["failed_step"]["screenshot"]),
            "segredo mascarado": "s3cr3t" not in str(run),
            "progresso chega a 100%": [e for e in events if "done" in e][-1]["done"] == t["steps_total"],
            "sessão salva": storage.session_path(SLUG).exists(),
            "histórico gravado": len(storage.load_history(SLUG)) == 1,
        }
        for name, okk in checks.items():
            print(("OK   " if okk else "FALHA"), name)
        if not all(checks.values()):
            print(run)
        return 0 if all(checks.values()) else 1
    finally:
        storage.delete_project(SLUG)
        import shutil
        shutil.rmtree(storage.screenshots_dir(SLUG), ignore_errors=True)
        srv.shutdown()


if __name__ == "__main__":
    sys.exit(main())
