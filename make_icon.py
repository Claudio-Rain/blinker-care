"""Genera los iconos de la app (el ojo) en assets/:
- icon.ico  para Windows
- icon.png  para macOS (PyInstaller lo convierte a .icns)
"""
import os

from PIL import Image, ImageDraw

BG, ACCENT = "#1e2430", "#5ec8b8"


def draw(size):
    s = size / 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2 * s, 2 * s, 62 * s, 62 * s), fill=BG)
    d.ellipse((9 * s, 20 * s, 55 * s, 44 * s), outline=ACCENT, width=max(1, round(4 * s)))
    d.ellipse((24 * s, 24 * s, 40 * s, 40 * s), fill=ACCENT)
    return img


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    assets = os.path.join(here, "assets")
    os.makedirs(assets, exist_ok=True)
    draw(256).save(os.path.join(assets, "icon.ico"),
                   sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                          (128, 128), (256, 256)])
    draw(1024).save(os.path.join(assets, "icon.png"))
    print("assets/icon.ico y assets/icon.png creados")
