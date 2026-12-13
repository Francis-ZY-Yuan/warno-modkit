"""The map as an agent sees it: a part of the game's own map picture with a coordinate grid, in the minimap pixels every
position of a document is in, and the zones and points on it. Made in memory from what the studio serves; nothing is
kept.
"""
from __future__ import annotations

import os
import tempfile
from collections.abc import Mapping, Sequence

from modkit.core import tgv
from modkit.ops.maps import _GLYPHS

SIDE_MAX = 1400         # pixels of the longer side: a model is given a larger picture scaled down
GRID_STEPS = (10, 20, 50, 100, 200)
LINES_MAX = 11
BRIGHTER = bytes(min(255, round(255 * (v / 255) ** 0.6)) for v in range(256))   # the satellite picture is dark
GRID, PLATE, TEXT = b"\xb0\xb0\xb0", b"\x00\x00\x00", b"\xff\xff\xff"
PLAYER, ENEMY, POINT, DRAFT = b"\x40\xa0\xff", b"\xff\x50\x40", b"\xff\xe0\x00", b"\xff\x40\xff"

Px = Sequence[float]


def _read_png(data: bytes) -> tuple[int, int, bytes]:
    with tempfile.TemporaryDirectory(prefix="modkit-studio-") as folder:    # core's PNG reader reads files only
        path = os.path.join(folder, "map.png")
        with open(path, "wb") as fh:
            fh.write(data)
        return tgv.read_png(path)


def _write_png(width: int, height: int, pixels: bytes) -> bytes:
    with tempfile.TemporaryDirectory(prefix="modkit-studio-") as folder:
        path = os.path.join(folder, "view.png")
        tgv.write_png(path, width, height, pixels, channels=3)
        with open(path, "rb") as fh:
            return fh.read()


def view(picture: bytes, size: tuple[int, int], box: Sequence[float] | None = None,
         rings: Sequence[tuple[str, bytes, Sequence[Px]]] = (), marks: Mapping[str, tuple[bytes, Px]] | None = None) -> tuple[bytes, dict]:
    """The part ``box`` (x0, y0, x1, y1 in minimap px; None: all) of ``picture``, a PNG of the whole map of ``size``
    minimap px, as a PNG with its grid, ``rings`` (label, colour, ring) and ``marks`` (label: colour, place); and
    ``{box, pixels_per_unit, grid}``, what is needed to read positions off it."""
    w, h, rgba = _read_png(picture)
    channels = len(rgba) // (w * h)
    bx = [0, 0, *size] if box is None else [round(v) for v in box]
    x0, x1 = (max(0, min(size[0], v)) for v in (bx[0], bx[2]))
    y0, y1 = (max(0, min(size[1], v)) for v in (bx[1], bx[3]))
    if x1 - x0 < 8 or y1 - y0 < 8:
        raise ValueError(f"the box must lie on the map ({size[0]} x {size[1]}) and be at least 8 wide and high")
    k = max(1, min(12, SIDE_MAX // max(x1 - x0, y1 - y0)))
    vw, vh = (x1 - x0) * k, (y1 - y0) * k
    across = [int((x0 + (i + .5) / k) * w / size[0]) * channels for i in range(vw)]
    img = bytearray()
    for j in range(vh):
        at = int((y0 + (j + .5) / k) * h / size[1]) * w * channels
        row = rgba[at:at + w * channels]
        img += b"".join([row[a:a + 3] for a in across])
    img = bytearray(bytes(img).translate(BRIGHTER))

    def rect(ax: int, ay: int, bx_: int, by: int, colour: bytes) -> None:
        ax, bx_ = max(ax, 0), min(bx_, vw)
        for y in range(max(ay, 0), min(by, vh)):
            if bx_ > ax:
                img[(y * vw + ax) * 3:(y * vw + bx_) * 3] = colour * (bx_ - ax)

    def label(x: int, y: int, text: str, colour: bytes = TEXT) -> None:
        x = max(2, min(x, vw - len(text) * 8 - 2))
        y = max(2, min(y, vh - 12))
        rect(x - 2, y - 2, x + len(text) * 8, y + 12, PLATE)
        for i, ch in enumerate(text.upper()):
            for r, dots in enumerate(_GLYPHS.get(ch, "").split("/")):
                for c, dot in enumerate(dots):
                    if dot == "#":
                        rect(x + (i * 4 + c) * 2, y + r * 2, x + (i * 4 + c + 1) * 2, y + (r + 1) * 2, colour)

    def line(a: Px, b: Px, colour: bytes) -> None:
        ax, ay, bx_, by = ((v - o) * k for v, o in zip((*a, *b), (x0, y0, x0, y0), strict=True))
        n = int(max(abs(bx_ - ax), abs(by - ay))) + 1
        for s in range(n + 1):
            x, y = int(ax + (bx_ - ax) * s / n), int(ay + (by - ay) * s / n)
            rect(x - 1, y - 1, x + 1, y + 1, colour)

    step = next(s for s in GRID_STEPS if max(x1 - x0, y1 - y0) / s <= LINES_MAX)
    xs, ys = range(-(-x0 // step) * step, x1 + 1, step), range(-(-y0 // step) * step, y1 + 1, step)
    for x in xs:
        rect((x - x0) * k, 0, (x - x0) * k + 1, vh, GRID)
    for y in ys:
        rect(0, (y - y0) * k, vw, (y - y0) * k + 1, GRID)
    for name, colour, ring in rings:
        for a, b in zip(ring, [*ring[1:], ring[0]], strict=True):
            line(a, b, colour)
        label(int((sum(p[0] for p in ring) / len(ring) - x0) * k) - len(name) * 4,
              int((sum(p[1] for p in ring) / len(ring) - y0) * k), name, colour)
    for name, (colour, (px, py)) in (marks or {}).items():
        if x0 <= px <= x1 and y0 <= py <= y1:
            cx, cy = int((px - x0) * k), int((py - y0) * k)
            rect(cx - 7, cy - 1, cx + 8, cy + 1, colour)
            rect(cx - 1, cy - 7, cx + 1, cy + 8, colour)
            label(cx + 10, cy - 5, name, colour)
    for x in xs:
        label((x - x0) * k + 3, 3, str(x))
    for y in ys:
        label(3, (y - y0) * k + 3, str(y))
    return _write_png(vw, vh, bytes(img)), {"box": [x0, y0, x1, y1], "pixels_per_unit": k, "grid": step}
