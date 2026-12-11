"""Roda toda a suíte de testes e mostra um resumo.

Uso (na raiz do projeto, com o venv ativo): python tests/run_all.py
Os testes smoke_runner, smoke_api e smoke_webhook precisam do Chromium (playwright install chromium).
"""

import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SUITE = ["smoke_core.py", "smoke_runner.py", "smoke_screens.py", "smoke_api.py", "smoke_webhook.py",
         "smoke_schedule.py", "smoke_continue.py", "smoke_js.py", "smoke_dialog.py"]


def main() -> int:
    results = []
    for name in SUITE:
        t0 = time.monotonic()
        proc = subprocess.run([sys.executable, str(HERE / name)], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", cwd=HERE.parent)
        lines = [ln for ln in proc.stdout.splitlines() if ln.startswith(("OK ", "FALHA"))]
        failed = [ln for ln in lines if ln.startswith("FALHA")]
        ok = proc.returncode == 0 and not failed
        results.append((name, ok, len(lines), time.monotonic() - t0))
        if not ok:
            print(f"--- {name} ---")
            print(proc.stdout[-2000:])
            print(proc.stderr[-1500:])
    print()
    for name, ok, n, secs in results:
        print(f"{'OK   ' if ok else 'FALHA'} {name:<20} {n:>3} verificações  {secs:5.1f}s")
    return 0 if all(r[1] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
