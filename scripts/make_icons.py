# ruff: noqa: E501  (inline SVG markup)
"""Generate the Sentinel logo (SVG) and app icons (PNG) used by the web app and the
Android package. Run: python scripts/make_icons.py"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "src" / "sentinel" / "web" / "icons"
ABYSS, PANEL, IRIS = "#0E1325", "#1B2342", "#7C8CFF"
SAFE, WATCH, DANGER, INK = "#3DD6B0", "#F2B33D", "#FF5C6C", "#E8ECF7"

# Shield outline in a 100x100 box: straight top and sides, curved to the tip.
def _quad(p0, c, p1, n=24):
    return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * c[0] + t ** 2 * p1[0],
             (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * c[1] + t ** 2 * p1[1])
            for t in (i / n for i in range(1, n + 1))]


SHIELD = [(50, 6), (86, 19), (86, 48), *_quad((86, 48), (84, 80), (50, 95)),
          *_quad((50, 95), (16, 80), (14, 48))[:-1], (14, 48), (14, 19)]
SHIELD_PATH = "M 50 6 L 86 19 L 86 48 Q 84 80 50 95 Q 16 80 14 48 L 14 19 Z"


def hex_rgb(h: str) -> tuple[int, int, int]:
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def lerp(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b, strict=True))


def risk_colour(t: float):
    s, w, d = hex_rgb(SAFE), hex_rgb(WATCH), hex_rgb(DANGER)
    return lerp(s, w, t / 0.55) if t < 0.55 else lerp(w, d, (t - 0.55) / 0.45)


def draw_mark(size: int, inset: float, rounded: bool) -> Image.Image:
    """inset: fraction of the canvas kept free around the mark (maskable needs more)."""
    k = 4  # supersampling
    s = size * k
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if rounded:
        d.rounded_rectangle([0, 0, s - 1, s - 1], radius=int(s * 0.22), fill=ABYSS)
    else:
        d.rectangle([0, 0, s, s], fill=ABYSS)
    box = s * (1 - 2 * inset)
    off = s * inset

    def p(x, y):
        return (off + x / 100 * box, off + y / 100 * box)

    d.polygon([p(*pt) for pt in SHIELD], fill=PANEL, outline=IRIS, width=max(2, int(box * 0.035)),
              )
    # Gauge: semicircle from 200 to 340 degrees, coloured safe -> danger.
    cx, cy, r = p(50, 56)[0], p(50, 56)[1], box * 0.25
    width = int(box * 0.075)
    steps = 60
    for i in range(steps):
        a0 = 200 + 140 * i / steps
        a1 = 200 + 140 * (i + 1) / steps + 0.8
        d.arc([cx - r, cy - r, cx + r, cy + r], a0, a1, fill=risk_colour(i / (steps - 1)),
              width=width)
    # Needle towards high risk (~0.9 of the scale) and hub.
    ang = math.radians(200 + 140 * 0.9)
    tip = (cx + math.cos(ang) * r * 0.82, cy + math.sin(ang) * r * 0.82)
    d.line([(cx, cy), tip], fill=INK, width=max(2, int(box * 0.04)))
    hub = box * 0.05
    d.ellipse([cx - hub, cy - hub, cx + hub, cy + hub], fill=INK)
    return img.resize((size, size), Image.LANCZOS)


def svg() -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" role="img" aria-label="Sentinel">
  <defs>
    <linearGradient id="risk" x1="0" x2="1" y1="0" y2="0">
      <stop offset="0" stop-color="{SAFE}"/><stop offset="0.55" stop-color="{WATCH}"/>
      <stop offset="1" stop-color="{DANGER}"/>
    </linearGradient>
  </defs>
  <path d="{SHIELD_PATH}" fill="{PANEL}" stroke="{IRIS}" stroke-width="3.5" stroke-linejoin="round"/>
  <path d="M 26.5 64.6 A 25 25 0 0 1 73.5 64.6" fill="none" stroke="url(#risk)" stroke-width="7.5" stroke-linecap="round"/>
  <line x1="50" y1="56" x2="69.1" y2="49.0" stroke="{INK}" stroke-width="4" stroke-linecap="round"/>
  <circle cx="50" cy="56" r="5" fill="{INK}"/>
</svg>
"""


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "logo.svg").write_text(svg(), encoding="utf-8")
    draw_mark(192, 0.08, True).save(OUT / "icon-192.png")
    draw_mark(512, 0.08, True).save(OUT / "icon-512.png")
    draw_mark(512, 0.2, False).save(OUT / "icon-maskable-512.png")  # safe zone: inner 80%
    draw_mark(180, 0.1, False).save(OUT / "apple-touch-icon.png")
    draw_mark(48, 0.04, True).save(OUT / "favicon-48.png")
    print("written:", sorted(p.name for p in OUT.iterdir()))


if __name__ == "__main__":
    main()
