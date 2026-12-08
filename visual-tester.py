"""Ponto de entrada: sobe o servidor do dashboard e abre o navegador.

Uso: python visual-tester.py [--host 127.0.0.1] [--port 8765] [--no-browser]
"""

import argparse
import socket
import threading
import webbrowser

import uvicorn

from app.server import PROJECTS_DIR, create_app

DEFAULT_PORT = 8765


def find_free_port(host: str, start: int, tries: int = 20) -> int:
    for port in range(start, start + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex((host, port)) != 0:  # ninguém escutando
                return port
    raise RuntimeError(f"Nenhuma porta livre entre {start} e {start + tries - 1}.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Visual Tester")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    PROJECTS_DIR.mkdir(exist_ok=True)
    port = find_free_port(args.host, args.port)
    url = f"http://{args.host}:{port}"

    print(f"Visual Tester em {url}  (Ctrl+C para encerrar)")
    if not args.no_browser:
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()

    uvicorn.run(create_app(), host=args.host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
