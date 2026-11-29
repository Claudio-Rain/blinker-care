"""Genera assets/icon.ico (el ojo de la app) a partir del mismo dibujo del icono de bandeja."""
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
    os.makedirs(os.path.join(here, "assets"), exist_ok=True)
    big = draw(256)
    big.save(os.path.join(here, "assets", "icon.ico"),
             sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("assets/icon.ico creado")
