"""Gerenciador de execuções em memória: uma execução ativa por projeto.

Os eventos do executor são guardados numa lista, o que permite que um cliente SSE
conecte no meio da execução e receba o histórico dos eventos + os novos.
"""

import threading
from typing import Iterator, Optional

from . import storage
from .notifier import notify_run
from .runner import run_project


class RunState:
    def __init__(self, slug: str) -> None:
        self.slug = slug
        self.events: list[dict] = []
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
        self._states: dict[str, RunState] = {}  # última execução (ativa ou concluída) por slug

    def get(self, slug: str) -> Optional[RunState]:
        return self._states.get(slug)

    def is_running(self, slug: str) -> bool:
        st = self._states.get(slug)
        return bool(st and not st.finished)

    def running_slugs(self) -> list[str]:
        return [s for s, st in self._states.items() if not st.finished]

    def start(self, slug: str) -> RunState:
        """Inicia a execução em thread. Levanta RuntimeError se já houver uma ativa."""
        project = storage.load_project(slug)  # ProjectNotFound / erro de validação sobem
        with self._lock:
            if self.is_running(slug):
                raise RuntimeError("Já existe uma execução em andamento para este projeto.")
            state = RunState(slug)
            self._states[slug] = state

        def target() -> None:
            try:
                run = run_project(slug, project, on_event=state.push, stop_event=state.stop_event)
            except Exception as exc:  # segurança: nunca deixar o SSE pendurado
                if not state.finished:
                    state.push({"event": "run_end", "run": {"status": "error", "error": str(exc)}})
                return
            # O webhook roda depois do run_end, então não atrasa o dashboard.
            try:
                result = notify_run(project.webhook, project.name, run)
                if result is not None:
                    storage.update_run(slug, run["id"], {"webhook": result})
                    if not result["ok"]:
                        print(f"[webhook] falha ao notificar '{slug}': {result['error']}")
            except Exception as exc:
                print(f"[webhook] erro inesperado em '{slug}': {exc}")

        threading.Thread(target=target, name=f"run-{slug}", daemon=True).start()
        return state

    def stop(self, slug: str) -> bool:
        st = self._states.get(slug)
        if st and not st.finished:
            st.stop_event.set()
            return True
        return False


manager = RunManager()
