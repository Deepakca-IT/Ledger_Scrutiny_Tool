"""Draw app.ico (desktop shortcut, installer, old screen): the letter A with a tick.

    python\\python.exe tools\\make_icon.py
The same drawing is in web_ui/src/icons.jsx (Logo) and web_ui/index.html.
"""
import io
import struct
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "app.ico"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def draw(size):
    k = 2048 // 64
    img = Image.new("RGBA", (2048, 2048), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, 2047, 2047), 15 * k, fill="#12897F")
    bold = 1.5 if size <= 24 else 0           # a little thicker where it is tiny

    def line(points, color, width):
        pts, w = [(x * k, y * k) for x, y in points], (width + bold) * k
        d.line(pts, fill=color, width=round(w), joint="curve")
        for x, y in pts:
            d.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=color)
    line([(15, 50), (32, 13), (49, 50)], "#FFFFFF", 7)
    line([(25, 37), (31, 43), (44, 29)], "#FDBA4D", 6)
    return img.resize((size, size), Image.LANCZOS)


def main():
    pngs = []
    for s in SIZES:
        b = io.BytesIO()
        draw(s).save(b, "PNG")
        pngs.append(b.getvalue())
    head, at = struct.pack("<HHH", 0, 1, len(SIZES)), 6 + 16 * len(SIZES)
    for s, p in zip(SIZES, pngs):
        head += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(p), at)
        at += len(p)
    OUT.write_bytes(head + b"".join(pngs))
    print(f"{OUT.name}: {', '.join(map(str, SIZES))} px, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
