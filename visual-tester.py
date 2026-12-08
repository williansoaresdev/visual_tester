"""Ponto de entrada: sobe o servidor do dashboard (com o agendador) e abre o navegador.

Uso: python visual-tester.py [--host 127.0.0.1] [--port 8765] [--no-browser]
"""

import argparse
import socket
import sys
import threading
import webbrowser

import uvicorn

from app.instance import InstanceLock
from app.server import PROJECTS_DIR, create_app

DEFAULT_PORT = 8765


def find_free_port(host: str, start: int, tries: int = 20) -> int:
    for port in range(start, start + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex((host, port)) != 0:  # ninguém escutando
                return port
    raise RuntimeError(f"Nenhuma porta livre entre {start} e {start + tries - 1}.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Visual Tester")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    PROJECTS_DIR.mkdir(exist_ok=True)

    # Uma instância por pasta de projetos: evita agendamentos e webhooks duplicados.
    lock_path = PROJECTS_DIR / ".lock"
    lock = InstanceLock(lock_path)
    if not lock.acquire():
        where = InstanceLock.read_info(lock_path) or "outra janela/processo"
        print(f"O Visual Tester já está rodando ({where}).")
        print("Feche a outra instância antes de abrir uma nova, ou use o endereço acima.")
        return 1

    port = find_free_port(args.host, args.port)
    url = f"http://{args.host}:{port}"
    lock.write_info(url)

    print(f"Visual Tester em {url}  (Ctrl+C para encerrar)")
    print("Agendamentos rodam enquanto esta janela estiver aberta.")
    if not args.no_browser:
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()

    try:
        uvicorn.run(create_app(), host=args.host, port=port, log_level="warning",
                    timeout_graceful_shutdown=3)
    finally:
        lock.release()
    return 0


if __name__ == "__main__":
    sys.exit(main())
