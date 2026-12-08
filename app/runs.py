"""Gerenciador de execuções: fila única (uma execução por vez no app todo).

Cada execução tem um RunState com a lista de eventos, o que permite que um cliente SSE
conecte no meio (ou na fila) e receba o que já aconteceu + os novos eventos.
"""

import queue
import threading
from typing import Iterator, Optional

from . import storage
from .events import bus
from .notifier import notify_run
from .runner import run_project


class RunState:
    def __init__(self, slug: str, source: str = "manual") -> None:
        self.slug = slug
        self.source = source
        self.events: list[dict] = []
        self.started = False   # False = ainda na fila
        self.finished = False
        self.stop_event = threading.Event()
        self.cond = threading.Condition()

    def push(self, event: dict) -> None:
        with self.cond:
            self.events.append(event)
            if event.get("event") == "run_end":
                self.finished = True
            self.cond.notify_all()

    def stream(self, keepalive: float = 10.0) -> Iterator[Optional[dict]]:
        """Gera eventos até o fim da execução; None = keepalive."""
        index = 0
        while True:
            with self.cond:
                if index >= len(self.events) and not self.finished:
                    self.cond.wait(timeout=keepalive)
                batch = self.events[index:]
                index = len(self.events)
                done = self.finished and index >= len(self.events)
            if not batch and not done:
                yield None
            for ev in batch:
                yield ev
            if done:
                return


class RunManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._states: dict[str, RunState] = {}  # última execução (ativa, na fila ou concluída) por slug
        self._queue: "queue.Queue[RunState]" = queue.Queue()
        self._current: Optional[RunState] = None
        self._worker: Optional[threading.Thread] = None

    # ----- consulta
    def get(self, slug: str) -> Optional[RunState]:
        return self._states.get(slug)

    def is_running(self, slug: str) -> bool:
        """Verdadeiro se há execução ativa OU na fila para o projeto."""
        st = self._states.get(slug)
        return bool(st and not st.finished)

    def running_slugs(self) -> list[str]:
        return [s for s, st in self._states.items() if not st.finished]

    def is_queued(self, slug: str) -> bool:
        st = self._states.get(slug)
        return bool(st and not st.finished and not st.started)

    # ----- controle
    def start(self, slug: str, source: str = "manual") -> RunState:
        """Coloca a execução na fila. Levanta RuntimeError se o projeto já está rodando/na fila."""
        storage.load_project(slug)  # ProjectNotFound / erro de validação sobem
        with self._lock:
            if self.is_running(slug):
                raise RuntimeError("Já existe uma execução em andamento ou na fila para este projeto.")
            state = RunState(slug, source)
            self._states[slug] = state
            self._queue.put(state)
            ahead = self._queue.qsize() - 1 + (1 if self._current and not self._current.finished else 0)
            self._ensure_worker()
        state.push({"event": "queued", "slug": slug, "source": source, "ahead": ahead})
        bus.publish({"event": "run_queued", "slug": slug, "source": source, "ahead": ahead})
        return state

    def stop(self, slug: str) -> bool:
        st = self._states.get(slug)
        if not st or st.finished:
            return False
        st.stop_event.set()
        if not st.started:  # ainda na fila: cancela na hora
            st.push({"event": "run_end", "run": {"status": "stopped", "duration_s": 0}})
            bus.publish({"event": "run_finished", "slug": slug, "source": st.source, "status": "stopped"})
        return True

    # ----- worker
    def _ensure_worker(self) -> None:
        if self._worker is None or not self._worker.is_alive():
            self._worker = threading.Thread(target=self._loop, name="run-worker", daemon=True)
            self._worker.start()

    def _loop(self) -> None:
        while True:
            state = self._queue.get()
            self._current = state
            try:
                self._execute(state)
            except Exception as exc:  # o worker nunca pode morrer
                print(f"[runner] erro inesperado em '{state.slug}': {exc}")
                if not state.finished:
                    state.push({"event": "run_end", "run": {"status": "error", "error": str(exc)}})
            finally:
                self._current = None

    def _execute(self, state: RunState) -> None:
        slug = state.slug
        if state.finished:  # cancelada enquanto estava na fila
            return
        try:
            project = storage.load_project(slug)
        except Exception as exc:
            state.push({"event": "run_end", "run": {"status": "error", "error": f"Projeto inválido: {exc}"}})
            bus.publish({"event": "run_finished", "slug": slug, "source": state.source, "status": "error"})
            return

        state.started = True
        bus.publish({"event": "run_started", "slug": slug, "name": project.name, "source": state.source})
        try:
            run = run_project(slug, project, on_event=state.push, stop_event=state.stop_event,
                              source=state.source)
        except Exception as exc:  # segurança: nunca deixar o SSE pendurado
            if not state.finished:
                state.push({"event": "run_end", "run": {"status": "error", "error": str(exc)}})
            bus.publish({"event": "run_finished", "slug": slug, "name": project.name,
                         "source": state.source, "status": "error"})
            return
        bus.publish({"event": "run_finished", "slug": slug, "name": project.name,
                     "source": state.source, "status": run["status"]})
        # O webhook roda em outra thread: não atrasa a próxima execução da fila.
        threading.Thread(target=self._notify, args=(slug, project, run), daemon=True).start()

    @staticmethod
    def _notify(slug: str, project, run: dict) -> None:
        try:
            result = notify_run(project.webhook, project.name, run)
            if result is not None:
                storage.update_run(slug, run["id"], {"webhook": result})
                if not result["ok"]:
                    print(f"[webhook] falha ao notificar '{slug}': {result['error']}")
        except Exception as exc:
            print(f"[webhook] erro inesperado em '{slug}': {exc}")


manager = RunManager()
