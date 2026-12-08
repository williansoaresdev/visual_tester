"""Testes do agendamento: validação, próximas execuções, fila única, sobreposição, pausa,
eventos globais e trava de instância.

Uso (na raiz do projeto, com o venv ativo): python tests/smoke_schedule.py
"""

import functools
import http.server
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402
from pydantic import ValidationError  # noqa: E402
from tzlocal import get_localzone  # noqa: E402

from app import storage  # noqa: E402
from app.events import bus  # noqa: E402
from app.instance import InstanceLock  # noqa: E402
from app.models import Project, Schedule  # noqa: E402
from app.runs import manager  # noqa: E402
from app.scheduler import SchedulerService, next_times  # noqa: E402
from app.server import create_app  # noqa: E402


def wait_for(cond, timeout=30.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.1)
    return False


def invalid(**kw) -> bool:
    try:
        Schedule(**kw)
        return False
    except ValidationError:
        return True


def main() -> int:
    storage.PROJECTS_DIR = Path(tempfile.mkdtemp(prefix="vt-sched-"))
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT / "tests" / "demo_site"))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}/"
    checks: dict[str, bool] = {}
    tz = get_localzone()

    # ---- validação
    checks["horário inválido"] = invalid(mode="daily", times=["25:00"])
    checks["dia da semana inválido"] = invalid(mode="daily", weekdays=[7])
    checks["cron inválido"] = invalid(mode="cron", cron="isto não é cron", enabled=True)
    checks["diário ativo sem dias"] = invalid(mode="daily", enabled=True, weekdays=[])
    checks["cron válido"] = Schedule(mode="cron", cron="*/30 8-18 * * mon-fri", enabled=True).cron == "*/30 8-18 * * mon-fri"
    checks["padrão desativado"] = Project.model_validate({"name": "x", "start_url": "u"}).schedule.enabled is False

    # ---- próximas execuções (terça, 08/12/2026 10:00 local)
    now = datetime(2026, 12, 8, 10, 0, tzinfo=tz)
    fmt = lambda ts, f: [t.strftime(f) for t in ts]  # noqa: E731
    checks["intervalo 45 min"] = fmt(next_times(Schedule(enabled=True, every_minutes=45), 3, now), "%H:%M") == ["10:45", "11:30", "12:15"]
    d = next_times(Schedule(enabled=True, mode="daily", times=["09:00", "14:30"], weekdays=[0, 1, 2, 3, 4]), 4, now)
    checks["diário (seg-sex, 2 horários)"] = fmt(d, "%a %d %H:%M") == ["Tue 08 14:30", "Wed 09 09:00", "Wed 09 14:30", "Thu 10 09:00"]
    d = next_times(Schedule(enabled=True, mode="daily", times=["09:00"], weekdays=[0]), 2, now)  # só segundas
    checks["diário só segundas"] = fmt(d, "%a %d") == ["Mon 14", "Mon 21"]
    c = next_times(Schedule(enabled=True, mode="cron", cron="*/30 8-18 * * mon-fri"), 3, now)
    checks["cron"] = fmt(c, "%H:%M") == ["10:00", "10:30", "11:00"]

    # ---- projetos de teste
    def proj(name, wait_s=0, schedule=None):
        steps = [{"type": "goto", "url": "{{start_url}}"}]
        if wait_s:
            steps.append({"type": "wait", "wait_s": wait_s})
        data = {"name": name, "start_url": base, "headless": True, "default_timeout_ms": 3000,
                "tests": [{"name": "t", "steps": steps}]}
        if schedule:
            data["schedule"] = schedule
        return Project.model_validate(data)

    storage.save_project("lento", proj("Lento", wait_s=2.5))
    storage.save_project("rapido", proj("Rapido"))

    events: list[dict] = []
    q = bus.subscribe()

    def drain():
        while not q.empty():
            events.append(q.get_nowait())

    # ---- fila única: 'rapido' espera 'lento' terminar
    manager.start("lento", source="scheduled")
    time.sleep(0.5)
    st = manager.start("rapido")
    checks["segundo fica na fila"] = manager.is_queued("rapido") and not manager.is_queued("lento")
    checks["duplicado -> RuntimeError"] = _raises(lambda: manager.start("rapido"))
    checks["fila: ahead=1 no evento"] = st.events[0].get("ahead") == 1
    ok = wait_for(lambda: manager.get("rapido").finished and manager.get("lento").finished)
    checks["ambos terminam"] = ok
    drain()
    seq = [(e["event"], e["slug"]) for e in events if e["event"] in ("run_started", "run_finished")]
    checks["execução em série (lento termina antes de rapido começar)"] = seq == [
        ("run_started", "lento"), ("run_finished", "lento"), ("run_started", "rapido"), ("run_finished", "rapido")]
    checks["origem 'scheduled' registrada"] = storage.load_history("lento")[0]["source"] == "scheduled"
    checks["origem 'manual' por padrão"] = storage.load_history("rapido")[0]["source"] == "manual"

    # ---- cancelar enquanto na fila
    manager.start("lento")
    time.sleep(0.4)
    manager.start("rapido")
    manager.stop("rapido")
    checks["cancelar na fila encerra na hora"] = manager.get("rapido").finished and manager.get("rapido").events[-1]["run"]["status"] == "stopped"
    wait_for(lambda: manager.get("lento").finished)
    time.sleep(0.5)
    checks["cancelada não gera histórico"] = len(storage.load_history("rapido")) == 1

    # ---- serviço de agendamento
    svc = SchedulerService(manager)
    svc.start()
    storage.save_project("agendado", proj("Agendado", schedule={"enabled": True, "mode": "interval", "every_minutes": 30}))
    svc.sync("agendado")
    checks["job criado com próxima execução"] = svc.next_run("agendado") is not None and len(svc.status()["jobs"]) == 1
    storage.save_project("agendado", proj("Agendado", schedule={"enabled": False}))
    svc.sync("agendado")
    checks["desativar remove o job"] = svc.next_run("agendado") is None and svc.status()["jobs"] == []
    storage.save_project("agendado", proj("Agendado", schedule={"enabled": True, "mode": "interval", "every_minutes": 30}))
    svc.sync("agendado")
    svc.remove("agendado")
    checks["remover job"] = svc.next_run("agendado") is None

    # disparo normal
    drain(); events.clear()
    svc.fire("rapido")
    checks["fire inicia execução agendada"] = wait_for(lambda: manager.get("rapido").finished) and storage.load_history("rapido")[0]["source"] == "scheduled"
    # sobreposição -> pulada
    before = len(storage.load_history("lento"))
    manager.start("lento")
    time.sleep(0.4)
    svc.fire("lento")
    wait_for(lambda: manager.get("lento").finished)
    time.sleep(0.5)
    hist = storage.load_history("lento")
    skipped = [r for r in hist if r["status"] == "skipped"]
    checks["sobreposição registra 'pulada'"] = len(skipped) == 1 and "Pulada" in skipped[0]["note"] and len(hist) == before + 2
    drain()
    checks["evento run_skipped"] = any(e["event"] == "run_skipped" for e in events)
    # pausa
    svc.set_paused(True)
    n = len(storage.load_history("rapido"))
    svc.fire("rapido")
    time.sleep(0.8)
    checks["pausado não dispara"] = len(storage.load_history("rapido")) == n and not manager.is_running("rapido")
    checks["pausa persiste em disco"] = SchedulerService._load_paused() is True
    svc.set_paused(False)
    checks["retomar persiste"] = SchedulerService._load_paused() is False
    svc.stop()

    # ---- API
    from app import server as server_mod
    client = TestClient(create_app())
    server_mod.scheduler.sync = lambda slug: None  # API sem agendador iniciado
    body = {"mode": "daily", "times": ["09:00"], "weekdays": [0, 1, 2, 3, 4], "enabled": True}
    r = client.post("/api/schedule/preview", json=body)
    checks["API prévia"] = r.status_code == 200 and len(r.json()["next"]) == 5
    checks["API prévia inválida 422"] = client.post("/api/schedule/preview", json={"mode": "cron", "cron": "x", "enabled": True}).status_code == 422
    checks["API status do agendador"] = client.get("/api/scheduler").json()["running"] in (True, False)
    s = next(p for p in client.get("/api/projects").json() if p["slug"] == "lento")
    checks["resumo ignora 'pulada' e traz fila/próxima"] = s["last_run"]["status"] != "skipped" and "queued" in s and "next_run" in s

    # ---- trava de instância (processo separado segura a trava)
    lock_path = storage.PROJECTS_DIR / ".lock"
    code = ("import sys,time; sys.path.insert(0, r'%s'); from app.instance import InstanceLock; "
            "l=InstanceLock(r'%s'); print('got' if l.acquire() else 'no', flush=True); l.write_info('http://127.0.0.1:9999'); time.sleep(30)"
            % (ROOT, lock_path))
    child = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    try:
        checks["processo filho obteve a trava"] = child.stdout.readline().strip() == "got"
        mine = InstanceLock(lock_path)
        checks["segunda instância é barrada"] = mine.acquire() is False
        checks["mensagem mostra onde está a outra"] = InstanceLock.read_info(lock_path) == "http://127.0.0.1:9999"
    finally:
        child.kill()
        child.wait()
    time.sleep(0.5)
    again = InstanceLock(lock_path)
    checks["trava liberada quando o processo morre"] = again.acquire() is True
    again.release()

    bus.unsubscribe(q)
    srv.shutdown()
    for name, okk in checks.items():
        print(("OK   " if okk else "FALHA"), name)
    return 0 if all(checks.values()) else 1


def _raises(fn) -> bool:
    try:
        fn()
    except RuntimeError:
        return True
    return False


if __name__ == "__main__":
    sys.exit(main())
