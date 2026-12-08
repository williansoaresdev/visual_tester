"""Barramento de eventos global (alimenta o SSE /api/events)."""

import queue
import threading
from typing import Iterator


class EventBus:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subs: list[queue.Queue] = []

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=500)
        with self._lock:
            self._subs.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._subs:
                self._subs.remove(q)

    def publish(self, event: dict) -> None:
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            try:
                q.put_nowait(event)
            except queue.Full:  # cliente lento: descarta o evento dele
                pass

    def stream(self, keepalive: float = 10.0) -> Iterator[dict | None]:
        """Gera eventos para um cliente; None = keepalive. Cancela a inscrição ao fechar."""
        q = self.subscribe()
        try:
            while True:
                try:
                    yield q.get(timeout=keepalive)
                except queue.Empty:
                    yield None
        finally:
            self.unsubscribe(q)


bus = EventBus()
