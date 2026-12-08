"""Trava de instância única por pasta de projetos (evita agendamentos duplicados).

A trava é do sistema operacional: some sozinha se o processo morrer (sem arquivo "preso").
O byte travado fica longe do texto, para o arquivo continuar legível por outros processos.
"""

import os
from pathlib import Path
from typing import Optional

LOCK_OFFSET = 1_000_000


class InstanceLock:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._fh = None

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT)
        fh = os.fdopen(fd, "r+")
        try:
            fh.seek(LOCK_OFFSET)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return False
        self._fh = fh
        return True

    def write_info(self, text: str) -> None:
        if self._fh:
            self._fh.seek(0)
            self._fh.truncate(0)
            self._fh.write(text)
            self._fh.flush()

    def release(self) -> None:
        if not self._fh:
            return
        try:
            self._fh.seek(LOCK_OFFSET)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        self._fh.close()
        self._fh = None

    @staticmethod
    def read_info(path: Path) -> Optional[str]:
        try:
            return Path(path).read_text(encoding="utf-8").strip() or None
        except OSError:
            return None
