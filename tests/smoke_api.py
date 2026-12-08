"""Teste de fumaça da API (CRUD + execução + SSE), em pasta temporária.

Uso (na raiz do projeto, com o venv ativo): python tests/smoke_api.py
"""

import functools
import http.server
import json
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app import storage  # noqa: E402
from app.server import create_app  # noqa: E402


def sse_events(resp) -> list[dict]:
    out = []
    for line in resp.iter_lines():
        if line.startswith("data: "):
            out.append(json.loads(line[6:]))
    return out


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="vt-api-"))
    storage.PROJECTS_DIR = tmp  # isola dos projetos reais

    handler = functools.partial(http.server.SimpleHTTPRequestHandler,
                                directory=str(ROOT / "tests" / "demo_site"))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}/"

    body = {
        "name": "Projeto Ação API", "start_url": base, "headless": True, "default_timeout_ms": 3000,
        "variables": {"usuario": "ana", "senha": {"value": "s3cr3t", "secret": True}},
        "tests": [{"name": "t1", "steps": [
            {"type": "goto", "url": "{{start_url}}"},
            {"type": "fill", "selector": "#user", "value": "{{usuario}}"},
            {"type": "fill", "selector": "#pass", "value": "{{senha}}"},
            {"type": "click", "selector": "#entrar"},
            {"type": "assert_text", "selector": ".dashboard", "value": "Bem-vindo, ana"},
        ]}],
    }
    checks: dict[str, bool] = {}
    client = TestClient(create_app())
    try:
        r = client.post("/api/projects", json=body)
        slug = r.json().get("slug")
        checks["criar projeto (201, slug)"] = r.status_code == 201 and slug == "projeto-acao-api"
        checks["senha mascarada na resposta"] = r.json()["variables"]["senha"]["value"] == "***"
        checks["slug duplicado -> -2"] = client.post("/api/projects", json=body).json()["slug"] == "projeto-acao-api-2"
        checks["validação 422"] = client.post("/api/projects", json={"name": "x"}).status_code == 422
        checks["404 slug inexistente"] = client.get("/api/projects/nao-existe").status_code == 404
        checks["404 path traversal"] = client.get("/api/projects/..%2Fx").status_code == 404

        # PUT com senha mascarada preserva o valor real
        put = client.get(f"/api/projects/{slug}").json()
        put["name"] = "Projeto Ação API"
        client.put(f"/api/projects/{slug}", json=put)
        checks["PUT preserva senha secreta"] = (
            storage.load_project(slug).resolved_variables()["senha"].value == "s3cr3t")

        checks["listagem"] = len(client.get("/api/projects").json()) == 2

        r = client.post(f"/api/projects/{slug}/run")
        checks["run -> 202"] = r.status_code == 202
        checks["run duplo -> 409"] = client.post(f"/api/projects/{slug}/run").status_code == 409
        with client.stream("GET", f"/api/projects/{slug}/events") as resp:
            events = sse_events(resp)
        kinds = [e["event"] for e in events]
        checks["SSE: sequência de eventos"] = (kinds[:2] == ["queued", "run_start"] and kinds[-1] == "run_end"
                                               and kinds.count("step_ok") == 5)
        checks["SSE: sucesso"] = events[-1]["run"]["status"] == "success"
        checks["progresso 5/5"] = [e for e in events if "done" in e][-1]["done"] == 5

        # cliente que conecta depois do fim recebe o replay
        with client.stream("GET", f"/api/projects/{slug}/events") as resp:
            checks["replay após o fim"] = sse_events(resp)[-1]["event"] == "run_end"

        h = client.get(f"/api/projects/{slug}/history").json()
        checks["histórico gravado"] = len(h) == 1 and h[0]["status"] == "success"
        s = next(p for p in client.get("/api/projects").json() if p["slug"] == slug)
        checks["resumo: taxa 100%"] = s["success_rate"] == 100 and not s["running"]

        checks["delete 204"] = client.delete(f"/api/projects/{slug}-2").status_code == 204
        checks["screenshot inválido 400"] = client.get(f"/api/projects/{slug}/screenshots/x.txt").status_code == 400
    finally:
        srv.shutdown()

    for name, ok in checks.items():
        print(("OK   " if ok else "FALHA"), name)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
