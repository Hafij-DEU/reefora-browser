#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Draws the pictures of the start page (extension-start/backgrounds/). Original art."""
from pathlib import Path
import numpy as np
from PIL import Image

OUT = Path(__file__).resolve().parent.parent / "extension-start/backgrounds"
W, H = 1920, 1080
Y, X = np.mgrid[0:H, 0:W].astype(np.float32)


def noise(rng, w, h, cells, octaves=6, gain=0.55):
    out, amp, total = np.zeros((h, w), np.float32), 1.0, 0.0
    for o in range(octaves):
        n = cells * 2**o
        small = Image.fromarray(rng.random((max(2, n * h // w) + 2, n + 2), dtype=np.float32))
        out += amp * np.asarray(small.resize((w, h), Image.BICUBIC))
        total, amp = total + amp, amp * gain
    return out / total


def blur(img, size):
    r = int(size * 4) + 1
    weights = np.exp(-0.5 * (np.arange(-r, r + 1) / size) ** 2)
    for axis in (0, 1):
        img = sum(np.roll(img, i - r, axis) * float(w) for i, w in enumerate(weights / weights.sum()))
    return img.astype(np.float32)


def smooth(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def mix(a, b, t):
    return a * (1 - t[..., None]) + np.asarray(b, np.float32) * t[..., None]


def sky(rng, base, clouds):
    img = np.ones((H, W, 3), np.float32) * np.asarray(base, np.float32)
    for color, cells, low, high, strength in clouds:
        n = noise(rng, W, H, cells) + 0.25 * (noise(rng, W, H, 3, 2) - 0.5)
        img += np.asarray(color, np.float32) * (smooth(n, low, high) ** 1.6 * strength)[..., None]
    for count, size, power in ((2600, 0, 0.55), (260, 0.8, 5), (26, 1.9, 34)):
        layer = np.zeros((H, W, 3), np.float32)
        ys, xs = rng.integers(0, H, count), rng.integers(0, W, count)
        tint = np.array([(1, 0.86, 0.75), (0.8, 0.88, 1), (1, 1, 1)], np.float32)[rng.integers(0, 3, count)]
        layer[ys, xs] = tint * (rng.random(count) ** 2 * power + 0.08)[:, None]
        if size:
            layer = blur(layer, size)
        img += layer
    return img


def planet(img, rng, cx, cy, r, light, surface, glow, glow_size=0.10):
    dx, dy = (X - cx) / r, (Y - cy) / r
    d = np.sqrt(dx * dx + dy * dy)
    z = np.sqrt(np.clip(1 - d * d, 0, 1))
    l = np.asarray(light, np.float32) / np.linalg.norm(light)
    shade = np.clip(dx * l[0] + dy * l[1] + z * l[2], 0, 1)
    # Wrap the texture around the ball.
    n = noise(rng, 1400, 1400, 5, 7, 0.6)
    u = np.arcsin(np.clip(dx, -1, 1)) / np.pi + 0.5
    v = np.arcsin(np.clip(dy, -1, 1)) / np.pi + 0.5
    t = n[(v * 1399).astype(int), (u * 1399).astype(int)]
    color = surface(t, shade)
    halo = np.exp(-np.clip(d - 1, 0, None) / glow_size) * (d >= 1) * np.clip(0.25 + dx * l[0] + dy * l[1], 0, 1)
    img = img + np.asarray(glow, np.float32) * halo[..., None] * 0.8
    edge = smooth(-d, -1 - 1.2 / r, -1 + 1.2 / r)
    rim = (np.clip(d, 0, 1) ** 9 * shade)[..., None] * np.asarray(glow, np.float32) * 0.6
    return img * (1 - edge[..., None]) + (color + rim) * edge[..., None]


def save(img, name):
    img = 1 - np.exp(-np.clip(img, 0, None) * 1.35)
    img += np.random.default_rng(1).normal(0, 0.004, img.shape)  # Against bands.
    im = Image.fromarray((np.clip(img, 0, 1) ** (1 / 1.12) * 255).astype(np.uint8))
    im.save(OUT / f"{name}.webp", quality=84, method=6)
    im.resize((192, 108), Image.LANCZOS).save(OUT / f"{name}-small.webp", quality=80)


def ember():
    rng = np.random.default_rng(11)
    img = sky(rng, (0.008, 0.007, 0.02), [((0.30, 0.03, 0.14), 4, 0.50, 0.80, 1.1), ((0.10, 0.05, 0.28), 3, 0.48, 0.80, 0.9)])

    def ice(t, s):
        c = mix(np.ones((*t.shape, 3), np.float32) * (0.10, 0.16, 0.30), (0.80, 0.88, 1.0), smooth(t, 0.42, 0.62))
        return c * (s ** 0.8 * 1.25 + 0.004)[..., None]

    def lava(t, s):
        rock = np.ones((*t.shape, 3), np.float32) * (0.16, 0.10, 0.10) * (0.5 + t)[..., None]
        crack = np.exp(-np.abs(t - 0.5) * 48) + 0.5 * np.exp(-np.abs(t - 0.57) * 70)
        return rock * (s * 1.5 + 0.02)[..., None] + np.array((1.9, 0.42, 0.05), np.float32) * (crack * (0.35 + 0.65 * s))[..., None]

    img = planet(img, rng, 1560, 250, 330, (0.55, -0.65, 0.35), ice, (0.35, 0.55, 1.0))
    img = planet(img, rng, 1390, 760, 300, (0.75, -0.35, 0.45), lava, (1.0, 0.35, 0.12), 0.13)
    img = planet(img, rng, 250, 270, 58, (0.6, -0.4, 0.4), lambda t, s: np.ones((*t.shape, 3), np.float32) * (0.62, 0.64, 0.72) * ((0.5 + t) * s)[..., None], (0.4, 0.45, 0.6), 0.05)
    save(img, "ember")


def aurora():
    rng = np.random.default_rng(5)
    img = sky(rng, (0.006, 0.016, 0.04), [((0.02, 0.10, 0.22), 3, 0.45, 0.8, 1.0)])
    for k, (color, base) in enumerate((((0.05, 0.75, 0.50), 520), ((0.15, 0.35, 0.95), 420), ((0.45, 0.12, 0.75), 330))):
        x = np.linspace(0, 1, W, dtype=np.float32)
        line = base + 120 * np.sin(x * 5 + k * 1.7) + 60 * np.sin(x * 11 + k)
        rays = 0.45 + 0.9 * noise(rng, W, H, 26, 3)[0]
        up = line[None, :] - Y
        img += np.asarray(color, np.float32) * (np.where(up > 0, np.exp(-up / 210), np.exp(up / 26)) * rays[None, :] * 0.55)[..., None]
    for k in range(4):
        ridge = 760 + k * 85 + (noise(rng, W, H, 4 + 2 * k, 7, 0.5)[0] - 0.5) * (420 - 70 * k)
        t = smooth(Y - ridge[None, :], 0, 2)
        img = mix(img, np.array((0.020, 0.050, 0.085)) * (1 - k * 0.24), t)
    save(img, "aurora")


def dusk():
    rng = np.random.default_rng(21)
    t = (Y / H)[..., None]
    img = (1 - t) * np.array((0.05, 0.05, 0.16), np.float32) + t * np.array((0.42, 0.14, 0.24), np.float32)
    img += np.array((0.9, 0.42, 0.18), np.float32) * np.exp(-(((X - 1180) / 700) ** 2 + ((Y - 800) / 260) ** 2))[..., None] * 0.7
    for k in range(5):
        c = 0.0
        ridge = 640 + k * 95 + 46 * np.sin(X[0] / (330 - 30 * k) + k * 2.1) + (noise(rng, W, H, 3, 3)[0] - 0.5) * 190
        s = smooth(Y - ridge[None, :], 0, 2.5)
        near = k / 4
        img = mix(img, np.array((0.30, 0.10, 0.20)) * (1 - near) + np.array((0.022, 0.016, 0.05)) * near, s)
    save(img, "dusk")


if __name__ == "__main__":
    for draw in (ember, aurora, dusk):
        draw()
