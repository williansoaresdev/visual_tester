"""Teste do passo run_js (executar JavaScript na página).

Uso: python tests/smoke_js.py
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

SLUG = "smoke-js-tmp"


def main() -> int:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler,
                                directory=str(ROOT / "tests" / "demo_site"))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}/"

    def js(code, **kw):
        return {"type": "run_js", "value": code, **kw}

    def test(name, *steps):
        return {"name": name, "steps": [{"type": "goto", "url": "{{start_url}}"}, *steps]}

    project = Project.model_validate({
        "name": "JS", "start_url": base, "headless": True, "default_timeout_ms": 1500,
        "stop_on_first_failure": False,
        "variables": {"menu": "MnuCalculo"},
        "tests": [
            test("sem retorno + função global",
                 js("window.ExecutarClickMenu = (m) => { window.__menu = m; };"),
                 js("ExecutarClickMenu('{{menu}}');"),
                 js("return window.__menu", expect="MnuCalculo"),
                 js("return 1 + 1", expect="2"),
                 js("await new Promise(r => setTimeout(r, 100)); return true", expect="true"),
                 {"type": "assert_visible", "selector": "#login-form"}),
            test("exceção", js("throw new Error('boom')")),
            test("função inexistente", js("FuncaoQueNaoExiste();")),
            test("retorno diferente", js("return 'a'", expect="b")),
            test("timeout", js("await new Promise(() => {})", timeout_ms=300)),
            {"name": "sem código", "steps": [{"type": "run_js"}]},
        ],
    })
    storage.save_project(SLUG, project)
    try:
        run = run_project(SLUG, project, on_event=lambda e: None, save_history=False)
        T = {t["name"]: t for t in run["tests"]}
        err = lambda n: (T[n].get("failed_step") or {}).get("error", "")  # noqa: E731
        checks = {
            "passos sem retorno / com expect / await ok": T["sem retorno + função global"]["status"] == "success",
            "variável {{menu}} substituída": T["sem retorno + função global"]["steps_ok"] == 7,
            "exceção falha com mensagem": "boom" in err("exceção"),
            "função inexistente falha": "FuncaoQueNaoExiste" in err("função inexistente"),
            "retorno diferente falha": "diferente do esperado" in err("retorno diferente"),
            "timeout falha": "timeout" in err("timeout"),
            "sem código falha": "exige o campo 'value'" in err("sem código"),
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
