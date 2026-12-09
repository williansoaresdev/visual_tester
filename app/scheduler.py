"""Agendador embutido (APScheduler). Roda enquanto o app estiver aberto.

- Sem recuperação de horários perdidos (misfire_grace_time curto).
- Se o projeto ainda está rodando/na fila no horário, a nova execução é pulada e registrada.
- Pausa global persistida em <projects>/.scheduler.json.
"""

import json
import uuid
from datetime import datetime, timedelta
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.combining import OrTrigger
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from tzlocal import get_localzone

from . import storage
from .events import bus
from .models import Schedule
from .runs import RunManager, manager

DAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def build_trigger(s: Schedule, now: Optional[datetime] = None):
    """Constrói o trigger do APScheduler a partir do agendamento (`now` só para prévias/testes)."""
    tz = get_localzone()
    if s.mode == "interval":
        start = (now or datetime.now(tz)) + timedelta(minutes=s.every_minutes)
        return IntervalTrigger(minutes=s.every_minutes, start_date=start, timezone=tz)
    if s.mode == "daily":
        days = ",".join(DAY_NAMES[d] for d in s.weekdays)
        triggers = [CronTrigger(day_of_week=days, hour=int(t[:2]), minute=int(t[3:]), timezone=tz)
                    for t in s.times]
        return triggers[0] if len(triggers) == 1 else OrTrigger(triggers)
    return CronTrigger.from_crontab(s.cron.strip(), timezone=tz)


def next_times(s: Schedule, count: int = 5, now: Optional[datetime] = None) -> list[datetime]:
    """Próximas execuções (para a prévia do editor)."""
    now = now or datetime.now(get_localzone())
    trigger = build_trigger(s, now)
    out: list[datetime] = []
    prev, ref = None, now
    for _ in range(count):
        nxt = trigger.get_next_fire_time(prev, ref)
        if nxt is None:
            break
        out.append(nxt)
        prev, ref = nxt, nxt
    return out


class SchedulerService:
    def __init__(self, run_manager: RunManager) -> None:
        self.manager = run_manager
        self._sched: Optional[BackgroundScheduler] = None
        self.paused = False

    @property
    def started(self) -> bool:
        return self._sched is not None

    # ----- ciclo de vida
    def start(self) -> None:
        if self._sched:
            return
        self.paused = self._load_paused()
        self._sched = BackgroundScheduler(
            timezone=get_localzone(),
            job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 30})
        self._sched.start()
        for slug in storage.list_slugs():
            self.sync(slug)

    def stop(self) -> None:
        if self._sched:
            self._sched.shutdown(wait=False)
            self._sched = None

    # ----- jobs
    def sync(self, slug: str) -> None:
        """Recria o job do projeto conforme a configuração atual (chamado ao criar/editar)."""
        if not self._sched:
            return
        self.remove(slug, notify=False)
        try:
            project = storage.load_project(slug)
        except Exception:
            return
        if project.schedule.enabled:
            self._sched.add_job(self.fire, build_trigger(project.schedule), args=[slug], id=slug,
                                replace_existing=True)
        bus.publish({"event": "scheduler_changed"})

    def remove(self, slug: str, notify: bool = True) -> None:
        if self._sched and self._sched.get_job(slug):
            self._sched.remove_job(slug)
        if notify:
            bus.publish({"event": "scheduler_changed"})

    def next_run(self, slug: str) -> Optional[str]:
        if not self._sched:
            return None
        job = self._sched.get_job(slug)
        nxt = getattr(job, "next_run_time", None) if job else None
        return nxt.isoformat() if nxt else None

    def status(self) -> dict:
        jobs = []
        if self._sched:
            for job in self._sched.get_jobs():
                nxt = getattr(job, "next_run_time", None)
                try:
                    name = storage.load_project(job.id).name
                except Exception:
                    name = job.id
                jobs.append({"slug": job.id, "name": name, "next_run": nxt.isoformat() if nxt else None})
        jobs.sort(key=lambda j: j["next_run"] or "")
        return {"running": self.started, "paused": self.paused, "jobs": jobs}

    # ----- pausa global
    def set_paused(self, paused: bool) -> None:
        self.paused = paused
        try:
            (storage.PROJECTS_DIR / ".scheduler.json").write_text(json.dumps({"paused": paused}), encoding="utf-8")
        except OSError:
            pass
        bus.publish({"event": "scheduler_changed"})

    @staticmethod
    def _load_paused() -> bool:
        try:
            return bool(json.loads((storage.PROJECTS_DIR / ".scheduler.json").read_text(encoding="utf-8")).get("paused"))
        except (OSError, ValueError):
            return False

    # ----- disparo
    def fire(self, slug: str) -> None:
        """Chamado pelo APScheduler no horário. Respeita pausa, sobreposição e fila."""
        if self.paused:
            return
        try:
            project = storage.load_project(slug)
        except Exception as exc:
            print(f"[agendador] projeto '{slug}' inválido, ignorando: {exc}")
            return
        try:
            self.manager.start(slug, source="scheduled")
        except RuntimeError:
            self._record_skip(slug, project.name, project.keep_runs)
        except Exception as exc:
            print(f"[agendador] não foi possível iniciar '{slug}': {exc}")

    @staticmethod
    def _record_skip(slug: str, name: str, limit: int = storage.MAX_HISTORY) -> None:
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        storage.append_run(slug, {
            "id": uuid.uuid4().hex[:12], "started_at": now, "finished_at": now, "duration_s": 0,
            "status": "skipped", "source": "scheduled",
            "note": "Pulada: a execução anterior ainda estava em andamento (ou na fila).",
            "totals": {"steps_total": 0, "steps_ok": 0, "steps_failed": 0, "steps_skipped": 0,
                       "tests_total": 0, "tests_ok": 0},
            "tests": [],
        }, limit=limit)
        bus.publish({"event": "run_skipped", "slug": slug, "name": name})


scheduler = SchedulerService(manager)
