"""Teste de alert/confirm/prompt: captura, assert_dialog e on_dialog.

Uso: python tests/smoke_dialog.py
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

SLUG = "smoke-dialog-tmp"


def main() -> int:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler,
                                directory=str(ROOT / "tests" / "demo_site"))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}/"

    go = {"type": "goto", "url": "{{start_url}}"}

    def test(name, *steps):
        return {"name": name, "steps": [go, *steps]}

    project = Project.model_validate({
        "name": "Dlg", "start_url": base, "headless": True, "default_timeout_ms": 1500,
        "stop_on_first_failure": False,
        "tests": [
            test("alert validado",
                 {"type": "click", "selector": "#alerta"},
                 {"type": "assert_dialog", "value": "CPF inv"}),
            test("alert atrasado (espera)",
                 {"type": "click", "selector": "#atrasado"},
                 {"type": "assert_dialog", "value": "Depois"}),
            test("confirm aceito (padrão)",
                 {"type": "click", "selector": "#confirma"},
                 {"type": "assert_text", "selector": "#res", "value": "sim"}),
            test("confirm recusado",
                 {"type": "on_dialog", "value": "dismiss"},
                 {"type": "click", "selector": "#confirma"},
                 {"type": "assert_dialog", "value": "Excluir"},
                 {"type": "assert_text", "selector": "#res", "value": "nao"}),
            test("prompt com texto",
                 {"type": "on_dialog", "value": "accept", "expect": "Ana"},
                 {"type": "click", "selector": "#pergunta"},
                 {"type": "assert_text", "selector": "#res", "value": "Ana"}),
            test("assert_dialog sem diálogo falha",
                 {"type": "assert_dialog", "value": "nada", "timeout_ms": 400}),
            test("mensagem diferente falha",
                 {"type": "click", "selector": "#alerta"},
                 {"type": "assert_dialog", "value": "outra coisa", "timeout_ms": 400}),
            test("on_dialog inválido",
                 {"type": "on_dialog", "value": "talvez"}),
        ],
    })
    storage.save_project(SLUG, project)
    try:
        run = run_project(SLUG, project, on_event=lambda e: None, save_history=False)
        T = {t["name"]: t for t in run["tests"]}
        err = lambda n: (T[n].get("failed_step") or {}).get("error", "")  # noqa: E731
        click_step = T["alert validado"]["steps"][1]
        checks = {
            "alert validado": T["alert validado"]["status"] == "success",
            "diálogo registrado no passo do clique": click_step.get("dialogs") == [{"type": "alert", "message": "CPF inválido"}],
            "alert atrasado é aguardado": T["alert atrasado (espera)"]["status"] == "success",
            "confirm aceito por padrão": T["confirm aceito (padrão)"]["status"] == "success",
            "on_dialog dismiss recusa o confirm": T["confirm recusado"]["status"] == "success",
            "on_dialog com texto responde o prompt": T["prompt com texto"]["status"] == "success",
            "sem diálogo: falha clara": "apareceu" in err("assert_dialog sem diálogo falha"),
            "mensagem diferente: lista o que apareceu": "CPF inv" in err("mensagem diferente falha"),
            "on_dialog inválido falha": "accept" in err("on_dialog inválido"),
        }
        for name, okk in checks.items():
            print(("OK   " if okk else "FALHA"), name)
        if not all(checks.values()):
            print(run)
        return 0 if all(checks.values()) else 1
    finally:
        storage.delete_project(SLUG)
        srv.shutdown()


if __name__ == "__main__":
    sys.exit(main())
