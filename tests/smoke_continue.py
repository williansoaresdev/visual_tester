"""Teste do continue_page: o teste seguinte aproveita a página do anterior.

Uso: python tests/smoke_continue.py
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

SLUG = "smoke-continue-tmp"


def main() -> int:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler,
                                directory=str(ROOT / "tests" / "demo_site"))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}/"

    def build(second_cont, first_ok=True):
        return Project.model_validate({
            "name": "Cont", "start_url": base, "headless": True, "default_timeout_ms": 1500,
            "stop_on_first_failure": False,
            "tests": [
                {"name": "abre", "steps": [
                    {"type": "goto", "url": "{{start_url}}"},
                    {"type": "wait_for", "selector": "#login-form" if first_ok else "#nao-existe"}]},
                {"name": "continua", "continue_page": second_cont, "steps": [
                    {"type": "assert_visible", "selector": "#login-form"}]},
            ]})

    res = {}
    try:
        for label, proj in (("com", build(True)), ("sem", build(False)), ("falha", build(True, False))):
            storage.save_project(SLUG, proj)
            res[label] = run_project(SLUG, proj, on_event=lambda e: None, save_history=False)
        checks = {
            "continue_page=true: 2 testes ok": res["com"]["status"] == "success"
                and res["com"]["totals"]["tests_ok"] == 2,
            "sem continue_page: 2º teste falha (aba em branco)": res["sem"]["tests"][1]["status"] == "failed",
            "teste anterior falhou: continuação falha com aviso":
                res["falha"]["tests"][1]["failed_step"]["type"] == "continue_page",
            "progresso fecha em 100% no caso de pulo":
                res["falha"]["totals"]["steps_skipped"] >= 1,
        }
        for name, okk in checks.items():
            print(("OK   " if okk else "FALHA"), name)
        if not all(checks.values()):
            print(res)
        return 0 if all(checks.values()) else 1
    finally:
        storage.delete_project(SLUG)
        srv.shutdown()


if __name__ == "__main__":
    sys.exit(main())
