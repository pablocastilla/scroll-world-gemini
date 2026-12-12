#!/usr/bin/env python3
"""Border-connected background knockout for floating diorama stills.

Adapted from oso95/scroll-world (MIT). Removes the flat solid background of a
diorama image via a border-seeded flood fill so interior regions sharing the
background tone are preserved.

Usage:
    python knockout.py scene_0.png scene_1.png ...
    # writes scene_0.rgba.png, scene_1.rgba.png (override tolerance via TOL=34)
"""
import os
import sys
from collections import deque
from PIL import Image, ImageFilter

TOL = float(os.environ.get("TOL", "34"))


def corner_color(im: Image.Image) -> tuple[int, int, int]:
    w, h = im.size
    px = im.load()
    pts = [(1, 1), (w - 2, 1), (1, h - 2), (w - 2, h - 2)]
    return (
        sum(px[x, y][0] for x, y in pts) // 4,
        sum(px[x, y][1] for x, y in pts) // 4,
        sum(px[x, y][2] for x, y in pts) // 4,
    )


def knock(inp: str, outp: str) -> None:
    im = Image.open(inp).convert("RGB")
    w, h = im.size
    px = im.load()
    cr, cg, cb = corner_color(im)
    tol2 = TOL * TOL

    def is_bg(x: int, y: int) -> bool:
        r, g, b = px[x, y]
        dr, dg, db = r - cr, g - cg, b - cb
        return dr * dr + dg * dg + db * db <= tol2

    bg = bytearray(w * h)
    seen = bytearray(w * h)
    dq: deque[tuple[int, int]] = deque()
    for x in range(w):
        for y in (0, h - 1):
            i = y * w + x
            if not seen[i] and is_bg(x, y):
                seen[i] = 1
                bg[i] = 1
                dq.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            i = y * w + x
            if not seen[i] and is_bg(x, y):
                seen[i] = 1
                bg[i] = 1
                dq.append((x, y))
    while dq:
        x, y = dq.popleft()
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < w and 0 <= ny < h:
                i = ny * w + nx
                if not seen[i]:
                    seen[i] = 1
                    if is_bg(nx, ny):
                        bg[i] = 1
                        dq.append((nx, ny))

    alpha = Image.new("L", (w, h), 255)
    ap = alpha.load()
    for y in range(h):
        base = y * w
        for x in range(w):
            if bg[base + x]:
                ap[x, y] = 0
    alpha = alpha.filter(ImageFilter.GaussianBlur(1.4))
    out = im.convert("RGBA")
    out.putalpha(alpha)
    out.save(outp)
    print("knocked", outp)


if __name__ == "__main__":
    for name in sys.argv[1:]:
        knock(name, name.rsplit(".", 1)[0] + ".rgba.png")
