"""Teste de fumaça dos webhooks, com servidor local que captura as requisições.

Uso (na raiz do projeto, com o venv ativo): python tests/smoke_webhook.py
"""

import functools
import http.server
import json
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app import notifier, storage  # noqa: E402
from app.models import Project, Webhook  # noqa: E402
from app.runs import manager  # noqa: E402
from app.server import create_app  # noqa: E402

CAPTURED: list[dict] = []
FAIL_NEXT = {"n": 0}


class Capture(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        CAPTURED.append({"path": self.path, "json": json.loads(body)})
        code = 500 if FAIL_NEXT["n"] > 0 else 200
        FAIL_NEXT["n"] = max(0, FAIL_NEXT["n"] - 1)
        self.send_response(code)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *a):
        pass


def serve(handler):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def wait_run(slug, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        st = manager.get(slug)
        if st and st.finished:
            break
        time.sleep(0.1)
    # O webhook roda numa thread separada, depois do run_end: espera ele aparecer no histórico (até 8 s).
    end = time.time() + 8
    while time.time() < end:
        hist = storage.load_history(slug)
        if hist and hist[0].get("webhook"):
            break
        time.sleep(0.1)


def main() -> int:
    storage.PROJECTS_DIR = Path(tempfile.mkdtemp(prefix="vt-wh-"))
    hook, hook_url = serve(Capture)
    site, site_url = serve(functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=str(ROOT / "tests" / "demo_site")))
    checks: dict[str, bool] = {}

    ok_run = {"status": "success", "duration_s": 75.0, "started_at": "x",
              "totals": {"steps_ok": 5, "steps_total": 5, "tests_ok": 1, "tests_total": 1}, "tests": []}
    bad_run = {"status": "failed", "duration_s": 3.2, "started_at": "x",
               "totals": {"steps_ok": 2, "steps_total": 5, "tests_ok": 0, "tests_total": 1},
               "tests": [{"name": "Login <x>", "failed_step": {"index": 2, "type": "click", "error": "Timeout & cia"}}]}

    # --- payloads
    slack = notifier.build_slack("Proj", bad_run)
    checks["slack: sem texto duplicado no nível raiz"] = "text" not in slack and bool(slack["attachments"][0]["fallback"])
    checks["slack: cor e tempo"] = slack["attachments"][0]["color"] == "#e01e5a" and "3.2s" in slack["attachments"][0]["text"]
    checks["slack: falha escapada"] = "Login &lt;x&gt; › passo 3" in slack["attachments"][0]["text"] and "&amp;" in slack["attachments"][0]["text"]
    teams = notifier.build_teams("Proj", ok_run)
    card = teams["attachments"][0]["content"]
    checks["teams: adaptive card"] = card["type"] == "AdaptiveCard" and teams["type"] == "message"
    checks["teams: tempo 1m 15s"] = any(f["value"] == "1m 15s" for f in card["body"][1]["facts"])

    # --- regras de notificação
    wh = Webhook(type="slack", url=hook_url, notify_on=["failure"])
    checks["notify_on: só falha"] = (not notifier.should_notify(wh, "success")
                                     and notifier.should_notify(wh, "failed") and notifier.should_notify(wh, "error"))
    checks["parada manual não notifica"] = not notifier.should_notify(Webhook(type="slack", url=hook_url), "stopped")

    # --- envio, retry e erro
    CAPTURED.clear()
    FAIL_NEXT["n"] = 1
    r = notifier.send("slack", hook_url + "/a", {"text": "x"})
    checks["retry em 5xx"] = r["ok"] and len(CAPTURED) == 2
    FAIL_NEXT["n"] = 5
    r = notifier.send("slack", hook_url + "/segredo", {"text": "x"})
    checks["erro persistente"] = (not r["ok"]) and "HTTP 500" in r["error"]
    FAIL_NEXT["n"] = 0
    r = notifier.send("slack", "http://127.0.0.1:1/segredo-xyz", {"text": "x"}, timeout=2)
    checks["erro de rede sem vazar URL"] = (not r["ok"]) and "segredo-xyz" not in r["error"]
    checks["URL inválida"] = not notifier.send("slack", "ftp://x", {})["ok"]

    # --- integração: execução real notifica e grava no histórico
    CAPTURED.clear()
    project = Project.model_validate({
        "name": "Proj WH", "start_url": site_url + "/", "headless": True, "default_timeout_ms": 1500,
        "webhook": {"type": "teams", "url": hook_url + "/teams", "notify_on": ["success", "failure"]},
        "tests": [{"name": "t", "steps": [{"type": "goto", "url": "{{start_url}}"},
                                          {"type": "click", "selector": "#nao-existe"}]}]})
    storage.save_project("proj-wh", project)
    manager.start("proj-wh")
    wait_run("proj-wh")
    sent = [c for c in CAPTURED if c["path"] == "/teams"]
    checks["execução envia 1 webhook"] = len(sent) == 1
    txt = json.dumps(sent[0]["json"], ensure_ascii=False) if sent else ""
    checks["mensagem traz falha e tempo"] = "click" in txt and "Tempo total" in txt
    hist = storage.load_history("proj-wh")
    checks["histórico registra webhook"] = bool(hist and hist[0].get("webhook", {}).get("ok"))

    # --- rota de teste
    client = TestClient(create_app())
    CAPTURED.clear()
    r = client.post("/api/webhook/test", json={"type": "slack", "url": hook_url + "/t"})
    checks["rota de teste envia"] = r.json().get("ok") is True and CAPTURED and "Teste do Visual Tester" in CAPTURED[0]["json"]["attachments"][0]["text"]
    checks["rota de teste valida"] = client.post("/api/webhook/test", json={"type": "x"}).status_code == 422

    hook.shutdown()
    site.shutdown()
    for name, ok in checks.items():
        print(("OK   " if ok else "FALHA"), name)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
