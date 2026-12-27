#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Draws shields/icon-{on,off,loading}-SIZE.png. Needs python3-pil."""
from pathlib import Path
from PIL import Image, ImageDraw

out = Path(__file__).resolve().parent.parent / "shields"
S = 1024


def curve(a, b, c, d, n=60):
    for i in range(n + 1):
        t = i / n
        yield tuple((1 - t) ** 3 * p + 3 * (1 - t) ** 2 * t * q + 3 * (1 - t) * t * t * r + t**3 * s for p, q, r, s in zip(a, b, c, d))


half = [*curve((512, 40), (640, 150), (780, 180), (904, 190)), *curve((904, 190), (930, 560), (800, 830), (512, 990))]
shield = half + [(S - x, y) for x, y in reversed(half)]
arm = [*curve((512, 250), (545, 440), (600, 490), (770, 520)), *curve((770, 520), (600, 550), (545, 600), (512, 790))]
star = arm + [(S - x, y) for x, y in reversed(arm)]

for state, top, bottom in (("on", (79, 70, 200), (18, 160, 150)), ("off", (140, 142, 156), (120, 122, 136)), ("loading", (120, 114, 210), (110, 180, 175))):
    colours = Image.new("RGB", (1, S))
    for y in range(S):
        colours.putpixel((0, y), tuple(round(a + (b - a) * y / S) for a, b in zip(top, bottom)))
    mask = Image.new("L", (S, S))
    ImageDraw.Draw(mask).polygon(shield, 255)
    picture = colours.resize((S, S)).convert("RGBA")
    ImageDraw.Draw(picture).polygon(star, (255, 255, 255, 255))
    picture.putalpha(mask)
    for size in (16, 32, 64, 128):
        picture.resize((size, size), Image.LANCZOS).save(out / f"icon-{state}-{size}.png", optimize=True)
