"""Gera as imagens leves do painel a partir de assets/logo.png (requer Pillow: pip install pillow).

Uso: python tools/make_assets.py
Saída em web/img/: favicon.ico, favicon-32.png, icon-192.png, logo-mark.png (topo), splash.webp.
"""
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets" / "logo.png"
OUT = ROOT / "web" / "img"
OUT.mkdir(parents=True, exist_ok=True)

img = Image.open(SRC).convert("RGB")
w, h = img.size
# ícone: o monitor, que fica no centro-superior do logo (proporções do logo original)
cx, cy, side = int(w * 0.50), int(h * 0.285), int(h * 0.52)
mark = img.crop((cx - side // 2, cy - side // 2, cx + side // 2, cy + side // 2))

mark.resize((192, 192), Image.LANCZOS).save(OUT / "icon-192.png", optimize=True)
mark.resize((32, 32), Image.LANCZOS).save(OUT / "favicon-32.png", optimize=True)
mark.resize((96, 96), Image.LANCZOS).save(OUT / "logo-mark.png", optimize=True)
mark.save(OUT / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])

splash = img.copy()
splash.thumbnail((1200, 1200), Image.LANCZOS)
splash.save(OUT / "splash.webp", quality=82, method=6)
for f in sorted(OUT.iterdir()):
    print(f"{f.name:16} {f.stat().st_size / 1024:7.1f} KB")
