#!/usr/bin/env python3
"""Astral Age Sprint: One Minute of Star Magic -- pilot video generator.

Builds a 60-second vertical (1080x1920, 24 fps) MP4 entirely from procedural
art: original characters, original visuals, original synthesised sound.
Nothing is borrowed: every pixel is drawn by this file, every note is
synthesised by this file.

The pilot follows Astra, a hooded traveller, across eight shots of an 80s
New Age space-magic world: nebula skies, chrome geometry, glowing sigils,
crystal fields. She opens the video on a chrome ridge and she closes it
there, changed by the journey.

Run:  python3 generate_video.py
Writes: video.mp4 (H.264 + AAC) in this directory.
"""
import math
import os
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W, H = 1080, 1920
FPS = 24
DUR = 60
FRAMES = FPS * DUR
SHOTS = 8
SHOT_FRAMES = FRAMES // SHOTS  # 180 frames = 7.5 s per shot

# 80s New Age palette: deep indigo, violet, magenta, cyan, teal, gold.
INDIGO = (11, 6, 32)
VIOLET = (123, 47, 190)
MAGENTA = (255, 79, 216)
CYAN = (55, 230, 255)
TEAL = (15, 214, 193)
PINK = (255, 122, 217)
GOLD = (255, 209, 102)
CHROME = (207, 214, 228)
CLOAK = (16, 10, 38)


def lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def vgrad(w, h, stops):
    """Vertical gradient through colour stops [(pos, rgb), ...]."""
    y = np.linspace(0.0, 1.0, h, dtype=np.float64)
    img = np.zeros((h, w, 3), dtype=np.uint8)
    for s in range(len(stops) - 1):
        p0, c0 = stops[s]
        p1, c1 = stops[s + 1]
        m = (y >= p0) & (y <= p1)
        t = np.clip((y[m] - p0) / max(p1 - p0, 1e-9), 0.0, 1.0)
        for ch in range(3):
            img[m, :, ch] = c0[ch] + (c1[ch] - c0[ch]) * t[:, None]
    return Image.fromarray(img, "RGB")


def nebula_layer(w, h, blobs, seed):
    """Soft coloured clouds: blobs on a small canvas, blurred, upscaled."""
    rng = np.random.default_rng(seed)
    small = Image.new("RGB", (w // 4, h // 4), (0, 0, 0))
    d = ImageDraw.Draw(small)
    for (cx, cy, r, col) in blobs:
        x, y = cx * w // 4, cy * h // 4
        rr = r * w // 4
        d.ellipse([x - rr, y - rr * 0.7, x + rr, y + rr * 0.7], fill=col)
    small = small.filter(ImageFilter.GaussianBlur(28))
    return small.resize((w, h), Image.LANCZOS)


def star_layer(w, h, n, seed, bright=0.9):
    """Transparent layer of stars; a few big ones with a cross sparkle."""
    rng = np.random.default_rng(seed)
    lay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    xs = rng.random(n) * w
    ys = rng.random(n) * h
    for i in range(n):
        r = rng.random()
        a = int(90 + 165 * r * bright)
        rad = 1 if r < 0.85 else (2 if r < 0.97 else 3)
        col = (255, 255, 255, a)
        if r > 0.97:
            x, y = xs[i], ys[i]
            d.line([x - 9, y, x + 9, y], fill=col, width=1)
            d.line([x, y - 9, x, y + 9], fill=col, width=1)
        d.ellipse([xs[i] - rad, ys[i] - rad, xs[i] + rad, ys[i] + rad], fill=col)
    return lay


def glow_sprite(size, color, core=0.35):
    """Radial glow: bright core fading to transparent."""
    s = size
    yy, xx = np.mgrid[0:s, 0:s]
    dist = np.sqrt((xx - s / 2) ** 2 + (yy - s / 2) ** 2) / (s / 2)
    alpha = np.clip(1.0 - dist, 0.0, 1.0) ** 2.2
    alpha = np.where(dist < core, 1.0, alpha)
    arr = np.zeros((s, s, 4), dtype=np.uint8)
    arr[..., 0], arr[..., 1], arr[..., 2] = color
    arr[..., 3] = (alpha * 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def screen(base, lay):
    """Screen-blend an RGBA layer onto an RGB base image."""
    b = np.asarray(base).astype(np.float32)
    l = np.asarray(lay.convert("RGBA")).astype(np.float32)
    a = l[..., 3:4] / 255.0
    blended = 255.0 - (255.0 - b) * (255.0 - l[..., :3]) / 255.0
    out = b * (1 - a) + blended * a
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB")


def add_glow(base, cx, cy, size, color, opacity=1.0):
    spr = glow_sprite(size, color)
    if opacity < 1.0:
        alpha = spr.split()[3].point(lambda v: int(v * opacity))
        spr.putalpha(alpha)
    lay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    lay.alpha_composite(spr, (int(cx - size / 2), int(cy - size / 2)))
    return screen(base, lay)


def vignette(w, h, strength=0.28):
    yy, xx = np.mgrid[0:h, 0:w]
    dx = (xx - w / 2) / (w / 2)
    dy = (yy - h / 2) / (h / 2)
    d = np.clip(np.sqrt(dx * dx + dy * dy) - 0.55, 0.0, 1.0) ** 2
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    arr[..., 3] = (d * 255 * strength).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


VIG = vignette(W, H)


# ---------------------------------------------------------------- drawings

def ringed_planet(lay, cx, cy, r, body_top, body_bot, ring_col):
    """A banded planet with a tilted chrome ring, drawn on an RGBA layer."""
    body = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dd = ImageDraw.Draw(body)
    # body: horizontal bands
    bands = 14
    for i in range(bands):
        y0 = cy - r + 2 * r * i / bands
        y1 = cy - r + 2 * r * (i + 1) / bands
        t = i / max(bands - 1, 1)
        col = lerp(body_top, body_bot, t)
        dd.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col + (255,))
        dd.rectangle([cx - r, y0, cx + r, y1], fill=col + (255,))
    # clip bands to the disc
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    body.putalpha(Image.composite(body.split()[3], Image.new("L", (W, H), 0), mask))
    # ring: two arcs, back half first, then body, then front half
    ring = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(ring)
    rx, ry = int(r * 1.9), int(r * 0.42)
    for k, wdt in ((0, 26), (1, 14), (2, 6)):
        rd.ellipse([cx - rx, cy - ry - k * 4, cx + rx, cy + ry - k * 4],
                   outline=ring_col + (200 - k * 55,), width=wdt)
    ring.putalpha(Image.composite(ring.split()[3], Image.new("L", (W, H), 0),
                                  mask.point(lambda v: 255 - v)))
    out = Image.alpha_composite(ring, body)
    # front half of the ring
    front = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fd = ImageDraw.Draw(front)
    fd.arc([cx - rx, cy - ry, cx + rx, cy + ry], start=8, end=172,
           fill=ring_col + (235,), width=22)
    fd.arc([cx - rx, cy - ry - 8, cx + rx, cy + ry - 8], start=8, end=172,
           fill=(255, 255, 255, 120), width=5)
    out = Image.alpha_composite(out, front)
    lay.alpha_composite(out)


def crystal(d, x, y, wdt, hgt, col, glow_col):
    """A faceted crystal shard with a bright edge and soft glow."""
    pts = [(x, y - hgt), (x + wdt * 0.55, y - hgt * 0.25),
           (x + wdt * 0.3, y), (x - wdt * 0.3, y), (x - wdt * 0.55, y - hgt * 0.25)]
    d.polygon(pts, fill=col + (255,))
    d.polygon([(x, y - hgt), (x + wdt * 0.55, y - hgt * 0.25), (x, y - hgt * 0.1)],
              fill=(255, 255, 255, 90))
    d.line([(x, y - hgt), (x + wdt * 0.55, y - hgt * 0.25), (x + wdt * 0.3, y)],
           fill=(255, 255, 255, 160), width=3)
    d.line([(x, y - hgt), (x - wdt * 0.55, y - hgt * 0.25), (x - wdt * 0.3, y)],
           fill=(255, 255, 255, 110), width=2)


def sigil(d, cx, cy, r, col, ticks=12):
    """A glowing rune circle: rings, spokes and rune ticks."""
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=col + (255,), width=6)
    d.ellipse([cx - r * 0.78, cy - r * 0.78, cx + r * 0.78, cy + r * 0.78],
              outline=col + (200,), width=3)
    for i in range(ticks):
        a = 2 * math.pi * i / ticks
        x0, y0 = cx + math.cos(a) * r * 0.78, cy + math.sin(a) * r * 0.78
        x1, y1 = cx + math.cos(a) * r, cy + math.sin(a) * r
        d.line([x0, y0, x1, y1], fill=col + (230,), width=4)
        mx, my = cx + math.cos(a) * r * 0.55, cy + math.sin(a) * r * 0.55
        d.ellipse([mx - 7, my - 7, mx + 7, my + 7], fill=col + (255,))
    # inner star
    pts = []
    for i in range(5):
        a = -math.pi / 2 + 2 * math.pi * i / 5
        pts.append((cx + math.cos(a) * r * 0.5, cy + math.sin(a) * r * 0.5))
        a2 = a + math.pi / 5
        pts.append((cx + math.cos(a2) * r * 0.2, cy + math.sin(a2) * r * 0.2))
    d.polygon(pts, outline=col + (255,), width=3)


def chrome_pyramid(d, x, y, wdt, hgt):
    """A chrome pyramid: light face, dark face, bright apex edge."""
    d.polygon([(x, y - hgt), (x + wdt / 2, y), (x - wdt / 2, y)],
              fill=(228, 233, 244, 255))
    d.polygon([(x, y - hgt), (x + wdt / 2, y), (x, y)],
              fill=(120, 130, 155, 255))
    d.polygon([(x, y - hgt), (x, y), (x - wdt / 2, y)],
              fill=(168, 178, 200, 255))
    d.line([(x, y - hgt), (x + wdt / 2, y)], fill=(255, 255, 255, 220), width=3)
    d.line([(x, y - hgt), (x - wdt / 2, y)], fill=(255, 255, 255, 160), width=2)


def ridge(d, y_base, amp, col):
    """A chrome ridge line across the frame with a soft top edge."""
    pts = [(0, H)]
    rng = np.random.default_rng(7)
    xs = np.linspace(0, W, 24)
    for x in xs:
        pts.append((float(x), y_base + math.sin(x / 170.0) * amp
                    + float(rng.normal(0, 6))))
    pts.append((W, H))
    d.polygon(pts, fill=col + (255,))
    top = pts[1:-1]
    d.line(top, fill=(235, 240, 250, 200), width=3)


def traveller(layer, x, ground_y, scale, rim=CYAN, cloak=CLOAK):
    """Astra, the hooded traveller: cloak, hood, staff with a glowing orb.

    Drawn at 2x on a transparent layer for smooth edges, then downscaled.
    Returns the composited layer; the orb position is returned for glow.
    """
    S = 2
    w, h = int(360 * scale * S), int(560 * scale * S)
    tmp = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)
    u = S * scale  # unit
    # rim light copy, offset up-left
    def shape(dx, dy, fill):
        # cloak
        td.polygon([(180 * u + dx, 120 * u + dy), (268 * u + dx, 500 * u + dy),
                    (92 * u + dx, 500 * u + dy)], fill=fill)
        # shoulders / hood
        td.ellipse([118 * u + dx, 30 * u + dy, 242 * u + dx, 165 * u + dy], fill=fill)
        td.polygon([(180 * u + dx, 8 * u + dy), (238 * u + dx, 120 * u + dy),
                    (122 * u + dx, 120 * u + dy)], fill=fill)
        # arm + staff
        td.line([228 * u + dx, 210 * u + dy, 268 * u + dx, 300 * u + dy],
                fill=fill, width=int(16 * u))
        td.line([272 * u + dx, 60 * u + dy, 272 * u + dx, 500 * u + dy],
                fill=fill, width=int(9 * u))
        td.ellipse([252 * u + dx, 40 * u + dy, 292 * u + dx, 80 * u + dy], fill=fill)
    shape(-3 * u, -3 * u, rim + (110,))
    shape(0, 0, cloak + (255,))
    # face shadow with two glowing eyes
    td.ellipse([158 * u, 78 * u, 202 * u, 128 * u], fill=(4, 2, 12, 255))
    td.ellipse([164 * u, 96 * u, 174 * u, 106 * u], fill=CYAN + (255,))
    td.ellipse([188 * u, 96 * u, 198 * u, 106 * u], fill=CYAN + (255,))
    # belt sigil
    td.ellipse([168 * u, 300 * u, 192 * u, 324 * u], outline=GOLD + (255,), width=int(3 * u))
    tmp = tmp.resize((int(360 * scale), int(560 * scale)), Image.LANCZOS)
    layer.alpha_composite(tmp, (int(x - 180 * scale), int(ground_y - 560 * scale)))
    return (x + 92 * scale, ground_y - 500 * scale)  # orb centre


def moon(d, cx, cy, r, col):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col + (255,))
    d.ellipse([cx - r * 0.7, cy - r * 0.7, cx - r * 0.1, cy - r * 0.1],
              fill=(255, 255, 255, 60))


# ------------------------------------------------------------------- shots

def shot_base(sky_stops, neb_blobs, neb_seed):
    base = vgrad(W, H, sky_stops)
    neb = nebula_layer(W, H, neb_blobs, neb_seed)
    base = screen(base, neb.convert("RGBA"))
    return base


def shot1():
    """Opening: Astra on a chrome ridge under a ringed planet."""
    base = shot_base([(0.0, (8, 5, 26)), (0.55, (38, 16, 84)), (1.0, (12, 6, 34))],
                     [(0.75, 0.18, 0.42, VIOLET), (0.2, 0.35, 0.34, MAGENTA),
                      (0.55, 0.62, 0.3, TEAL)], 11)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    ringed_planet(lay, 700, 420, 210, (232, 190, 255), (150, 80, 200), CHROME)
    moon(d, 220, 260, 46, (240, 230, 255))
    moon(d, 900, 180, 26, (210, 225, 255))
    ridge(d, 1560, 46, (24, 18, 52))
    orb = traveller(lay, 540, 1620, 1.15)
    base = Image.alpha_composite(base.convert("RGBA"), lay).convert("RGB")
    base = add_glow(base, 700, 420, 700, VIOLET, 0.5)
    stars = star_layer(W, H, 260, 101)
    return base, stars, [(orb[0], orb[1], orb[0] + 30, orb[1] - 40, 260, CYAN, 0.85),
                         (700, 420, 700, 400, 420, MAGENTA, 0.35)]


def shot2():
    """Crystal field under a pink nebula; Astra walks between shards."""
    base = shot_base([(0.0, (26, 6, 40)), (0.5, (96, 22, 96)), (1.0, (20, 8, 36))],
                     [(0.3, 0.2, 0.5, MAGENTA), (0.8, 0.45, 0.4, PINK),
                      (0.5, 0.75, 0.35, VIOLET)], 22)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    moon(d, 830, 300, 70, (255, 220, 240))
    for (x, y, wdt, hgt, col) in [
            (180, 1560, 150, 420, (150, 90, 220)), (360, 1620, 110, 300, (255, 122, 217)),
            (700, 1580, 170, 470, (120, 200, 255)), (880, 1640, 120, 320, (255, 79, 216)),
            (70, 1700, 90, 220, (90, 214, 193)), (980, 1700, 100, 240, (200, 140, 255))]:
        crystal(d, x, y, wdt, hgt, col, MAGENTA)
    ridge(d, 1700, 30, (30, 14, 48))
    orb = traveller(lay, 540, 1720, 0.95)
    base = Image.alpha_composite(base.convert("RGBA"), lay).convert("RGB")
    base = add_glow(base, 830, 300, 520, PINK, 0.45)
    base = add_glow(base, 700, 1200, 380, MAGENTA, 0.3)
    stars = star_layer(W, H, 220, 202)
    return base, stars, [(orb[0], orb[1], orb[0] - 20, orb[1] - 30, 240, CYAN, 0.8),
                         (830, 300, 830, 290, 380, PINK, 0.4)]


def shot3():
    """The sigil portal: a giant rune ring opens in the sky."""
    base = shot_base([(0.0, (6, 8, 34)), (0.5, (24, 40, 110)), (1.0, (10, 6, 30))],
                     [(0.5, 0.3, 0.55, CYAN), (0.15, 0.6, 0.35, VIOLET),
                      (0.85, 0.65, 0.3, TEAL)], 33)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    sigil(d, 540, 700, 330, CYAN, ticks=16)
    sigil(d, 540, 700, 200, GOLD, ticks=8)
    moon(d, 180, 240, 34, (220, 240, 255))
    ridge(d, 1620, 40, (20, 16, 48))
    orb = traveller(lay, 540, 1680, 1.05)
    base = Image.alpha_composite(base.convert("RGBA"), lay).convert("RGB")
    base = add_glow(base, 540, 700, 900, CYAN, 0.55)
    base = add_glow(base, 540, 700, 420, GOLD, 0.35)
    stars = star_layer(W, H, 300, 303)
    return base, stars, [(orb[0], orb[1], orb[0], orb[1] - 60, 260, CYAN, 0.9),
                         (540, 700, 540, 680, 500, CYAN, 0.4)]


def shot4():
    """Chrome temple: floating pyramids under a teal sky."""
    base = shot_base([(0.0, (6, 26, 40)), (0.5, (14, 90, 110)), (1.0, (8, 10, 30))],
                     [(0.25, 0.25, 0.45, TEAL), (0.75, 0.5, 0.35, CYAN),
                      (0.5, 0.8, 0.3, VIOLET)], 44)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    moon(d, 250, 280, 60, (200, 250, 255))
    chrome_pyramid(d, 540, 1150, 620, 520)
    chrome_pyramid(d, 250, 1250, 300, 260)
    chrome_pyramid(d, 830, 1250, 300, 260)
    chrome_pyramid(d, 540, 620, 220, 190)
    ridge(d, 1640, 36, (18, 24, 44))
    orb = traveller(lay, 540, 1700, 0.9)
    base = Image.alpha_composite(base.convert("RGBA"), lay).convert("RGB")
    base = add_glow(base, 540, 630, 420, TEAL, 0.5)
    base = add_glow(base, 250, 280, 380, CYAN, 0.35)
    stars = star_layer(W, H, 200, 404)
    return base, stars, [(orb[0], orb[1], orb[0] + 24, orb[1] - 36, 230, CYAN, 0.8),
                         (540, 500, 540, 470, 360, TEAL, 0.4)]


def shot5():
    """Star bridge: Astra crosses a shining path over a nebula sea."""
    base = shot_base([(0.0, (10, 6, 40)), (0.45, (60, 20, 110)), (1.0, (30, 8, 60))],
                     [(0.5, 0.7, 0.6, MAGENTA), (0.2, 0.3, 0.4, VIOLET),
                      (0.85, 0.25, 0.35, PINK)], 55)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    # the bridge: a bright path narrowing to the horizon
    d.polygon([(140, 1920), (940, 1920), (600, 900), (480, 900)],
              fill=(90, 70, 160, 255))
    for i in range(9):
        t = i / 8
        y = 1920 - (1920 - 900) * t
        wdt = 400 * (1 - t) + 60 * t
        d.line([540 - wdt, y, 540 + wdt, y], fill=(255, 255, 255, 150), width=3)
    moon(d, 860, 240, 52, (255, 235, 250))
    orb = traveller(lay, 540, 1560, 1.0)
    base = Image.alpha_composite(base.convert("RGBA"), lay).convert("RGB")
    base = add_glow(base, 540, 900, 700, MAGENTA, 0.45)
    stars = star_layer(W, H, 340, 505)
    return base, stars, [(orb[0], orb[1], orb[0] - 16, orb[1] - 44, 250, CYAN, 0.85),
                         (540, 900, 540, 880, 460, PINK, 0.45)]


def shot6():
    """Nebula bloom: clouds part, constellations draw a star figure."""
    base = shot_base([(0.0, (20, 6, 44)), (0.5, (110, 26, 110)), (1.0, (16, 8, 34))],
                     [(0.35, 0.35, 0.55, MAGENTA), (0.7, 0.55, 0.45, CYAN),
                      (0.5, 0.15, 0.4, PINK)], 66)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    # constellation: a traveller-shaped figure made of stars
    pts = [(540, 420), (470, 620), (610, 620), (500, 900), (580, 900),
           (440, 1150), (640, 1150), (540, 1420)]
    for i in range(len(pts) - 1):
        d.line([pts[i], pts[i + 1]], fill=(255, 255, 255, 170), width=3)
    d.line([pts[1], pts[2]], fill=(255, 255, 255, 170), width=3)
    for (x, y) in pts:
        d.ellipse([x - 10, y - 10, x + 10, y + 10], fill=(255, 255, 255, 255))
        d.ellipse([x - 22, y - 22, x + 22, y + 22], outline=(255, 255, 255, 90), width=2)
    moon(d, 200, 260, 40, (240, 235, 255))
    ridge(d, 1660, 34, (26, 14, 46))
    orb = traveller(lay, 540, 1720, 0.9)
    base = Image.alpha_composite(base.convert("RGBA"), lay).convert("RGB")
    base = add_glow(base, 540, 900, 800, MAGENTA, 0.4)
    stars = star_layer(W, H, 280, 606)
    return base, stars, [(orb[0], orb[1], orb[0] + 20, orb[1] - 30, 230, CYAN, 0.8),
                         (540, 900, 540, 880, 420, MAGENTA, 0.4)]


def shot7():
    """The awakening: Astra raises her staff, sigils orbit the light."""
    base = shot_base([(0.0, (12, 6, 38)), (0.5, (70, 24, 120)), (1.0, (14, 6, 32))],
                     [(0.5, 0.3, 0.5, VIOLET), (0.2, 0.6, 0.35, MAGENTA),
                      (0.8, 0.6, 0.3, CYAN)], 77)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    sigil(d, 540, 620, 240, GOLD, ticks=12)
    sigil(d, 300, 1050, 110, CYAN, ticks=8)
    sigil(d, 780, 1050, 110, PINK, ticks=8)
    ridge(d, 1640, 38, (22, 16, 50))
    orb = traveller(lay, 540, 1700, 1.2)
    base = Image.alpha_composite(base.convert("RGBA"), lay).convert("RGB")
    base = add_glow(base, 540, 620, 760, GOLD, 0.5)
    base = add_glow(base, orb[0], orb[1], 420, CYAN, 0.7)
    stars = star_layer(W, H, 260, 707)
    return base, stars, [(orb[0], orb[1], orb[0], orb[1] - 70, 300, CYAN, 0.95),
                         (540, 620, 540, 600, 480, GOLD, 0.45)]


def shot8():
    """Closing bookend: Astra on the ridge again, crowned by stars."""
    base = shot_base([(0.0, (8, 5, 26)), (0.55, (38, 16, 84)), (1.0, (12, 6, 34))],
                     [(0.75, 0.18, 0.42, VIOLET), (0.2, 0.35, 0.34, MAGENTA),
                      (0.55, 0.62, 0.3, GOLD)], 88)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    ringed_planet(lay, 700, 420, 210, (255, 214, 150), (190, 110, 120), CHROME)
    moon(d, 220, 260, 46, (240, 230, 255))
    moon(d, 900, 180, 26, (210, 225, 255))
    # constellation crown above Astra
    crown = [(470, 980), (500, 930), (540, 960), (580, 930), (610, 980)]
    for i in range(len(crown) - 1):
        d.line([crown[i], crown[i + 1]], fill=(255, 209, 102, 220), width=3)
    for (x, y) in crown:
        d.ellipse([x - 8, y - 8, x + 8, y + 8], fill=(255, 209, 102, 255))
    ridge(d, 1560, 46, (24, 18, 52))
    orb = traveller(lay, 540, 1620, 1.15)
    base = Image.alpha_composite(base.convert("RGBA"), lay).convert("RGB")
    base = add_glow(base, 700, 420, 700, GOLD, 0.45)
    base = add_glow(base, 540, 950, 380, GOLD, 0.5)
    stars = star_layer(W, H, 300, 808)
    return base, stars, [(orb[0], orb[1], orb[0] + 30, orb[1] - 40, 260, CYAN, 0.85),
                         (700, 420, 700, 400, 420, GOLD, 0.35)]


SHOTS_BUILDERS = [shot1, shot2, shot3, shot4, shot5, shot6, shot7, shot8]


# ------------------------------------------------------------- render + audio

def render_video(out_path):
    """Render all frames and pipe them to ffmpeg (libx264, deterministic)."""
    cmd = [
        "ffmpeg", "-v", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
        "-i", "-",
        "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-pix_fmt", "yuv420p", "-r", str(FPS), "-threads", "1",
        "-video_track_timescale", "24",
        "-metadata", "creation_time=2026-01-01T00:00:00Z",
        "-metadata", "encoder=Lavc",
        out_path,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for si, build in enumerate(SHOTS_BUILDERS):
        base, stars, orbs = build()
        print(f"shot {si + 1}/8 rendered backdrop", flush=True)
        for fi in range(SHOT_FRAMES):
            p = fi / SHOT_FRAMES
            # slow push-in: zoom 1.00 -> 1.06
            z = 1.0 + 0.06 * p
            cw, ch = int(W / z), int(H / z)
            cx, cy = (W - cw) // 2, (H - ch) // 2
            frame = base.crop((cx, cy, cx + cw, cy + ch)).resize((W, H), Image.LANCZOS)
            # twinkling stars: two alternating alphas
            tw = 0.72 + 0.28 * math.sin(2 * math.pi * (fi / 36.0) + si)
            sa = stars.split()[3].point(lambda v: int(v * tw))
            stars_a = stars.copy()
            stars_a.putalpha(sa)
            frame = Image.alpha_composite(frame.convert("RGBA"), stars_a).convert("RGB")
            # drifting glows
            for (x0, y0, x1, y1, size, col, op) in orbs:
                gx = x0 + (x1 - x0) * p
                gy = y0 + (y1 - y0) * p
                pulse = op * (0.85 + 0.15 * math.sin(2 * math.pi * (fi / 48.0) + si))
                frame = add_glow(frame, gx, gy, size, col, pulse)
            frame = Image.alpha_composite(frame.convert("RGBA"), VIG).convert("RGB")
            proc.stdin.write(frame.tobytes())
        print(f"shot {si + 1}/8 frames done", flush=True)
    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg video encode failed ({proc.returncode})")


def synth_audio(wav_path):
    """Original synth-pad score: one warm chord per shot, sparkle plucks."""
    sr = 44100
    n = sr * DUR
    t = np.arange(n, dtype=np.float64) / sr
    # one chord (Hz) per shot: Am9, Fmaj7, Cmaj7, G6, Em7, Dm9, Fmaj7, Am(add9)
    chords = [
        [110.0, 164.81, 196.0, 246.94, 329.63],
        [87.31, 130.81, 174.61, 220.0, 261.63],
        [130.81, 164.81, 196.0, 246.94, 329.63],
        [98.0, 146.83, 196.0, 246.94, 293.66],
        [82.41, 123.47, 164.81, 196.0, 246.94],
        [73.42, 110.0, 146.83, 174.61, 220.0],
        [87.31, 130.81, 174.61, 220.0, 261.63],
        [110.0, 164.81, 196.0, 246.94, 329.63],
    ]
    sig = np.zeros(n)
    shot_n = sr * DUR // SHOTS
    for si, chord in enumerate(chords):
        seg = slice(si * shot_n, (si + 1) * shot_n)
        tt = t[seg]
        # slow attack / release envelope over the shot
        env = np.minimum(1.0, (tt - tt[0]) / 1.5) * np.minimum(
            1.0, (tt[-1] - tt) / 1.5 + 0.15)
        pad = np.zeros_like(tt)
        for k, f in enumerate(chord):
            det = 1.0 + 0.0015 * ((-1) ** k)
            pad += (np.sin(2 * np.pi * f * det * tt)
                    + 0.4 * np.sin(2 * np.pi * f * 2 * det * tt)
                    + 0.15 * np.sin(2 * np.pi * f * 3 * det * tt))
        pad *= 0.10 * env * (0.85 + 0.15 * np.sin(2 * np.pi * tt / 9.0 + si))
        sig[seg] += pad
    # sparkle plucks: pentatonic notes, seeded
    rng = np.random.default_rng(20261209)
    penta = [440.0, 523.25, 587.33, 659.25, 783.99, 880.0, 1046.5]
    for _ in range(96):
        start = int(rng.random() * (n - sr))
        f = penta[rng.integers(0, len(penta))]
        ln = int(sr * rng.uniform(0.4, 1.2))
        tt = np.arange(ln) / sr
        pluck = np.sin(2 * np.pi * f * tt) * np.exp(-tt * 4.0) * 0.12
        sig[start:start + ln] += pluck
    # gentle echo
    echo = np.zeros_like(sig)
    echo[sr // 3:] = sig[:-sr // 3] * 0.25
    sig = sig + echo
    # soft drone underneath
    sig += 0.05 * np.sin(2 * np.pi * 55.0 * t)
    sig = np.clip(sig, -0.95, 0.95)
    stereo = np.stack([sig, sig * 0.96], axis=1)
    pcm = (stereo * 32767).astype(np.int16)
    with wave.open(wav_path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def mux(video_only, wav_path, out_path):
    cmd = ["ffmpeg", "-v", "error", "-y",
           "-i", video_only, "-i", wav_path,
           "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-shortest",
           "-metadata", "creation_time=2026-01-01T00:00:00Z",
           out_path]
    r = subprocess.run(cmd)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg mux failed ({r.returncode})")


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    tmp_video = os.path.join(here, ".video_only.mp4")
    tmp_wav = os.path.join(here, ".score.wav")
    out = os.path.join(here, "video.mp4")
    render_video(tmp_video)
    synth_audio(tmp_wav)
    mux(tmp_video, tmp_wav, out)
    os.remove(tmp_video)
    os.remove(tmp_wav)
    print(out)


if __name__ == "__main__":
    main()
