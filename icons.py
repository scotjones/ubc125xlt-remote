"""Original app-icon designs, drawn in code (so the repo holds no image files).

    python icons.py preview out.png      # sheet of all designs, labelled A-F
    python icons.py ico A out.ico        # multi-size Windows icon for one design

Needs Pillow (installed in .venv-build only; the app itself doesn't use it).
"""

from __future__ import annotations

import math
import sys

from PIL import Image, ImageDraw, ImageFont

S = 1024  # draw big, then shrink for smooth edges

ORANGE = (255, 138, 61)
ORANGE_D = (200, 95, 27)
DARK = (28, 29, 33)
CHARCOAL = (59, 60, 64)
INK = (59, 21, 3)
GREEN = (56, 211, 107)
WHITE = (240, 240, 238)


def _canvas():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img)


def _tile(d, fill, radius=200, inset=40):
    d.rounded_rectangle((inset, inset, S - inset, S - inset), radius, fill=fill)


def _arcs(d, cx, cy, radii, width, colour, start=-60, end=60):
    for r in radii:
        d.arc((cx - r, cy - r, cx + r, cy + r), start, end, fill=colour, width=width)


def design_a():
    """Handheld scanner: dark body, orange screen, antenna, signal arcs."""
    img, d = _canvas()
    d.rounded_rectangle((300, 200, 370, 400), 30, fill=DARK)              # antenna
    d.rounded_rectangle((250, 300, 770, 980), 110, fill=DARK)             # body
    d.rounded_rectangle((280, 330, 740, 950), 90, fill=CHARCOAL)
    d.rounded_rectangle((330, 400, 690, 620), 30, fill=ORANGE)            # screen
    for i, w in enumerate((260, 200)):
        d.rounded_rectangle((365, 445 + i * 80, 365 + w, 490 + i * 80), 12, fill=INK)
    for r in range(3):                                                    # keys
        for c in range(3):
            x, y = 345 + c * 115, 680 + r * 85
            d.rounded_rectangle((x, y, x + 95, y + 60), 16, fill=WHITE if c else (20, 20, 20))
    _arcs(d, 335, 230, (110, 190, 270), 44, ORANGE, -80, 0)
    return img


def design_b():
    """Radio mast sending waves, on an orange tile."""
    img, d = _canvas()
    _tile(d, ORANGE)
    cx = S // 2
    d.polygon([(cx, 300), (cx - 170, 880), (cx - 110, 880), (cx, 470),
               (cx + 110, 880), (cx + 170, 880)], fill=DARK)
    d.line([(cx - 120, 700), (cx + 120, 700)], fill=DARK, width=40)
    d.ellipse((cx - 60, 240, cx + 60, 360), fill=DARK)
    for side in (-1, 1):
        start, end = (200, 250) if side < 0 else (-70, -20)
        for r in (110, 180, 250):
            d.arc((cx - r, 300 - r, cx + r, 300 + r), start - 20, end + 20,
                  fill=DARK, width=44)
    return img


def design_c():
    """Green signal waveform on a dark screen."""
    img, d = _canvas()
    _tile(d, DARK)
    d.rounded_rectangle((120, 220, S - 120, S - 220), 60, outline=(70, 72, 78), width=18)
    pts = []
    for x in range(150, S - 150, 4):
        t = (x - 150) / (S - 300)
        env = math.exp(-((t - 0.5) ** 2) / 0.03)
        y = S / 2 - math.sin(t * math.pi * 14) * 230 * env
        pts.append((x, y))
    d.line(pts, fill=GREEN, width=36, joint="curve")
    return img


def design_d():
    """Orange LCD panel showing a frequency."""
    img, d = _canvas()
    _tile(d, DARK)
    d.rounded_rectangle((110, 250, S - 110, S - 250), 70, fill=ORANGE)
    try:
        font = ImageFont.truetype("consolab.ttf", 300)
    except OSError:
        font = ImageFont.load_default()
    d.text((S / 2, S / 2 + 10), "125", fill=INK, font=font, anchor="mm")
    d.text((S / 2, 330), "M H z", fill=INK, font=font.font_variant(size=90), anchor="mm")
    for i in range(5):                                                    # signal bars
        h = 50 + i * 40
        x = 210 + i * 60
        d.rectangle((x, 920 - h, x + 40, 920), fill=GREEN if i < 4 else (90, 92, 98))
    return img


def design_e():
    """Broadcast symbol: dot with spreading waves, on a dark circle."""
    img, d = _canvas()
    d.ellipse((40, 40, S - 40, S - 40), fill=DARK)
    cx = cy = S // 2
    d.ellipse((cx - 75, cy - 75, cx + 75, cy + 75), fill=ORANGE)
    for start, end in ((-50, 50), (130, 230)):
        _arcs(d, cx, cy, (180, 290, 400), 52, ORANGE, start, end)
    return img


def design_f():
    """Tuning dial with tick marks and a pointer."""
    img, d = _canvas()
    _tile(d, CHARCOAL)
    cx = cy = S // 2 + 30
    R = 360
    d.ellipse((cx - R, cy - R, cx + R, cy + R), fill=DARK)
    for i in range(0, 271, 15):
        a = math.radians(135 + i)
        r1 = R - (70 if i % 45 == 0 else 40)
        d.line([(cx + math.cos(a) * r1, cy + math.sin(a) * r1),
                (cx + math.cos(a) * (R - 15), cy + math.sin(a) * (R - 15))],
               fill=WHITE, width=22 if i % 45 == 0 else 12)
    a = math.radians(135 + 190)
    d.line([(cx, cy), (cx + math.cos(a) * (R - 90), cy + math.sin(a) * (R - 90))],
           fill=ORANGE, width=48)
    d.ellipse((cx - 70, cy - 70, cx + 70, cy + 70), fill=ORANGE)
    return img


DESIGNS = {"A": design_a, "B": design_b, "C": design_c,
           "D": design_d, "E": design_e, "F": design_f}
NAMES = {"A": "Handheld scanner", "B": "Radio mast", "C": "Waveform",
         "D": "Frequency display", "E": "Broadcast waves", "F": "Tuning dial"}


def render(letter: str, size: int) -> Image.Image:
    return DESIGNS[letter]().resize((size, size), Image.LANCZOS)


def save_ico(letter: str, path: str) -> None:
    big = DESIGNS[letter]().resize((256, 256), Image.LANCZOS)
    big.save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                          (128, 128), (256, 256)])


def preview(path: str) -> None:
    cell_w, cell_h = 420, 420
    sheet = Image.new("RGB", (cell_w * 3, cell_h * 2), (236, 236, 236))
    d = ImageDraw.Draw(sheet)
    try:
        label = ImageFont.truetype("segoeuib.ttf", 30)
        small = ImageFont.truetype("segoeui.ttf", 20)
    except OSError:
        label = small = ImageFont.load_default()
    for i, letter in enumerate(DESIGNS):
        x0, y0 = (i % 3) * cell_w, (i // 3) * cell_h
        sheet.paste(render(letter, 256), (x0 + 30, y0 + 70), render(letter, 256))
        # How it looks small, like on the taskbar / in Explorer
        for j, sz in enumerate((48, 32, 16)):
            sheet.paste(render(letter, sz), (x0 + 310, y0 + 80 + j * 70), render(letter, sz))
        d.text((x0 + 30, y0 + 22), f"{letter}  {NAMES[letter]}", fill=(30, 30, 30), font=label)
        d.text((x0 + 300, y0 + 300), "small sizes", fill=(110, 110, 110), font=small)
    sheet.save(path)


if __name__ == "__main__":
    if sys.argv[1] == "preview":
        preview(sys.argv[2])
    elif sys.argv[1] == "ico":
        save_ico(sys.argv[2].upper(), sys.argv[3])
