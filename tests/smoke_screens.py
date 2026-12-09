"""Testes de espera por passo, screenshot por passo (JPEG) e retenção.

Uso (na raiz do projeto, com o venv ativo): python tests/smoke_screens.py
"""

import functools
import http.server
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app import storage  # noqa: E402
from app.models import Project  # noqa: E402
from app.runner import run_project  # noqa: E402
from app.server import create_app  # noqa: E402

SLUG = "shots"


def main() -> int:
    storage.PROJECTS_DIR = Path(tempfile.mkdtemp(prefix="vt-shots-"))
    handler = functools.partial(http.server.SimpleHTTPRequestHandler,
                                directory=str(ROOT / "tests" / "demo_site"))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}/"

    def make(**over) -> Project:
        data = {
            "name": "Shots", "start_url": base, "headless": True, "default_timeout_ms": 2000,
            "tests": [{"name": "t", "steps": [
                {"type": "goto", "url": "{{start_url}}"},
                {"type": "fill", "selector": "#user", "value": "ana"},
                {"type": "wait", "wait_s": 0.5},
                {"type": "click", "selector": "#entrar", "screenshot": False},
                {"type": "screenshot"},
            ]}]}
        data.update(over)
        return Project.model_validate(data)

    checks: dict[str, bool] = {}
    shots_dir = storage.screenshots_dir(SLUG)

    # 1) padrão: sem captura por passo e sem delay
    p = make()
    storage.save_project(SLUG, p)
    t0 = time.monotonic()
    run = run_project(SLUG, p)
    base_time = time.monotonic() - t0
    steps = run["tests"][0]["steps"]
    checks["padrão: só o passo 'screenshot' gera imagem"] = [s["screenshot"] is not None for s in steps] == [False, False, False, False, True]
    checks["padrão: registra todos os passos"] = [s["status"] for s in steps] == ["ok"] * 5 and run["screenshots"] == 1

    # 2) captura em todos os passos + delay
    p = make(screenshot_every_step=True, step_delay_s=0.4, screenshot_quality=30)
    run = run_project(SLUG, p)
    steps = run["tests"][0]["steps"]
    files = {s["index"]: s["screenshot"] for s in steps}
    checks["captura em todos (exceto override False)"] = [bool(files[i]) for i in range(5)] == [True, True, True, False, True]
    checks["arquivos são JPEG e existem"] = all((shots_dir / f).suffix == ".jpg" and (shots_dir / f).exists() for f in files.values() if f)
    checks["delay somado ao tempo (0,4s x 3 passos + wait 0,5s)"] = run["duration_s"] >= 0.4 * 3 + 0.5
    checks["screenshots contados"] = run["screenshots"] == 4

    # 3) JPEG menor com qualidade menor
    low = (shots_dir / files[0]).stat().st_size
    p_hi = make(screenshot_every_step=True, screenshot_quality=95)
    run_hi = run_project(SLUG, p_hi)
    high = (shots_dir / run_hi["tests"][0]["steps"][0]["screenshot"]).stat().st_size
    checks["qualidade menor => arquivo menor"] = low < high

    # 4) falha: screenshot da falha em JPEG e no registro do passo
    p = make(tests=[{"name": "f", "steps": [{"type": "goto", "url": "{{start_url}}"},
                                            {"type": "click", "selector": "#nao-existe", "timeout_ms": 400}]}])
    run = run_project(SLUG, p)
    st = run["tests"][0]["steps"]
    checks["falha registrada com imagem JPEG"] = st[1]["status"] == "fail" and st[1]["screenshot"].endswith(".jpg")

    # 5) wait sem duração falha
    p = make(tests=[{"name": "w", "steps": [{"type": "wait"}]}])
    run = run_project(SLUG, p)
    checks["wait sem wait_s falha"] = run["status"] == "failed" and "wait_s" in run["tests"][0]["failed_step"]["error"]

    # 6) retenção: só as últimas N execuções mantêm imagens de passos
    slug2 = "ret"
    p = make(screenshot_every_step=True, keep_screenshots_runs=2,
             tests=[{"name": "r", "steps": [{"type": "goto", "url": "{{start_url}}"}]}])
    storage.save_project(slug2, p)
    ids = [run_project(slug2, p)["id"] for _ in range(3)]
    hist = storage.load_history(slug2)  # mais recente primeiro
    d2 = storage.screenshots_dir(slug2)
    left = {f.name.split("-")[0] for f in d2.glob("*.jpg")}
    checks["retenção: imagens da 3ª mais antiga apagadas"] = left == {ids[1], ids[2]}
    checks["retenção: registro marcado"] = hist[2].get("screenshots_pruned") is True and hist[2]["tests"][0]["steps"][0]["screenshot"] is None
    checks["retenção: execuções recentes intactas"] = not hist[0].get("screenshots_pruned") and hist[0]["tests"][0]["steps"][0]["screenshot"]

    # 6b) keep_runs: histórico limitado a N execuções; JSON e imagens (inclusive de falha) dos antigos somem
    slug3 = "ret-runs"
    p = make(screenshot_every_step=True, keep_runs=2,
             tests=[{"name": "f", "steps": [{"type": "goto", "url": "{{start_url}}"},
                                            {"type": "click", "selector": "#nao-existe", "timeout_ms": 300}]}])
    storage.save_project(slug3, p)
    ids3 = [run_project(slug3, p)["id"] for _ in range(4)]
    hist3 = storage.load_history(slug3)
    d3 = storage.screenshots_dir(slug3)
    left3 = {f.name.split("-")[0] for f in d3.glob("*.jpg")}
    checks["keep_runs: histórico tem só as 2 últimas"] = [r["id"] for r in hist3] == [ids3[3], ids3[2]]
    checks["keep_runs: imagens (passo e falha) das antigas apagadas"] = left3 == {ids3[2], ids3[3]}
    storage.delete_project(slug3)

    # 7) API serve .jpg
    client = TestClient(create_app())
    name = hist[0]["tests"][0]["steps"][0]["screenshot"]
    r = client.get(f"/api/projects/{slug2}/screenshots/{name}")
    checks["API serve JPEG"] = r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content[:2] == b"\xff\xd8"
    checks["API rejeita extensão inválida"] = client.get(f"/api/projects/{slug2}/screenshots/x.gif").status_code == 400

    # 8) excluir projeto apaga as imagens
    storage.delete_project(slug2)
    checks["excluir apaga pasta de imagens"] = not d2.exists()

    # 9) Parar durante uma espera longa responde rápido
    stop = threading.Event()
    p = make(tests=[{"name": "s", "steps": [{"type": "wait", "wait_s": 30}, {"type": "click", "selector": "#entrar"}]}])
    threading.Timer(0.8, stop.set).start()
    t0 = time.monotonic()
    run = run_project(SLUG, p, stop_event=stop)
    checks["Parar interrompe a espera"] = run["status"] == "stopped" and time.monotonic() - t0 < 8

    srv.shutdown()
    for n, ok in checks.items():
        print(("OK   " if ok else "FALHA"), n)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
