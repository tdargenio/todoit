"""Draws the home screen widget's artwork into assets/widget (run from mobile/: python tools/widget_art.py).

Honeycomb in gold and midnight blue: the number sits in a cut gold cell whose edge lights up as the day
gets done, and the add button is a cell filled with honey.
Widgets can only stack pictures and plain text, so the number and the weekday are pictures too.
"""
import math
import os
from pathlib import Path

import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = Path("assets/widget")
OUT.mkdir(parents=True, exist_ok=True)
FONTS = Path("node_modules/@expo-google-fonts")
SERIF = FONTS / "cormorant-garamond/600SemiBold/CormorantGaramond_600SemiBold.ttf"
ITALIC = FONTS / "cormorant-garamond/600SemiBold_Italic/CormorantGaramond_600SemiBold_Italic.ttf"
SANS = FONTS / "inter/600SemiBold/Inter_600SemiBold.ttf"
SS = 3  # drawn larger, then scaled down

GOLD = [(0.0, (92, 66, 30)), (0.35, (190, 148, 84)), (0.6, (236, 208, 152)), (0.8, (255, 243, 212)), (1.0, (255, 252, 240))]


def ramp(v, stops):
    v = np.clip(v, 0, 1)
    xs = [s[0] for s in stops]
    return np.stack([np.interp(v, xs, [s[1][k] for s in stops]) for k in range(3)], -1)


def grid(n):
    y, x = np.mgrid[0:n, 0:n].astype(float)
    c = (n - 1) / 2
    x, y = (x - c) / c, (y - c) / c
    return x, y, np.hypot(x, y), np.arctan2(y, x)


def band(r, a, b, soft):
    """1 between radius a and b, with soft edges."""
    return np.clip((r - a) / soft + 0.5, 0, 1) * np.clip((b - r) / soft + 0.5, 0, 1)


def over(base, color, alpha):
    """Paint color (array or tuple) with alpha on a premultiplied-free RGBA float image."""
    a = alpha[..., None]
    base[..., :3] = base[..., :3] * (1 - a) + np.asarray(color, float) * a
    base[..., 3] = base[..., 3] * (1 - alpha) + 255 * alpha
    return base


def save(arr, name, size):
    im = Image.fromarray(np.clip(arr, 0, 255).astype("uint8"), "RGBA") if isinstance(arr, np.ndarray) else arr
    im = im.resize(size if isinstance(size, tuple) else (size, size), Image.LANCZOS)
    im.save(OUT / f"{name}.png", optimize=True)
    return im


def lining():
    """Cormorant's default numbers dip below the line; use its upright ones."""
    f = TTFont(SERIF)
    table = f["GSUB"].table
    subs = {}
    for rec in table.FeatureList.FeatureRecord:
        if rec.FeatureTag == "lnum":
            for i in rec.Feature.LookupListIndex:
                for st in table.LookupList.Lookup[i].SubTable:
                    subs.update(getattr(getattr(st, "ExtSubTable", st), "mapping", {}))
    for t in f["cmap"].tables:
        for code in range(48, 58):
            if code in t.cmap:
                t.cmap[code] = subs.get(t.cmap[code], t.cmap[code])
    p = Path(os.environ.get("TEMP", "/tmp")) / "todoit-lining.ttf"
    f.save(p)
    return str(p)


# ------------------------------------------------------------------ the cell
def hexa(x, y):
    """Like a radius, but its rings are hexagons (point up, softly rounded corners)."""
    q = [np.abs(x * math.cos(a) + y * math.sin(a)) for a in (0, math.pi / 3, 2 * math.pi / 3)]
    m = np.maximum(np.maximum(q[0], q[1]), q[2]) + 1e-9
    return m * sum((v / m) ** 16 for v in q) ** (1 / 16) / 0.90


def facet(x, y, turn=0.0):
    """How much light each of the six flat sides catches, from the upper left."""
    side = np.round(np.arctan2(y, x) / (math.pi / 3)) * (math.pi / 3)
    return 0.5 + 0.5 * np.cos(side + math.radians(118) + turn)


D = 480
n = D * SS
x, y, r, t = grid(n)
h = hexa(x, y)
px = 2 / n


def comb(u, v):
    """A honeycomb: how far each point is from its cell's wall (0 to 0.5), and the cell's centre."""
    s = math.sqrt(3)
    ax, ay = u - np.round(u), v - np.round(v / s) * s
    bx, by = u - (np.floor(u) + 0.5), v - (np.floor(v / s) + 0.5) * s
    near = ax * ax + ay * ay < bx * bx + by * by
    gx, gy = np.where(near, ax, bx), np.where(near, ay, by)
    wall = 0.5 - np.maximum(np.abs(gx), np.abs(gx) * 0.5 + np.abs(gy) * s / 2)
    return wall, u - gx, v - gy


def bezel(im, x, y, h, a, b, soft):
    """Gold cut on two slopes, so neighbouring sides flash against each other."""
    m = a + (b - a) * 0.52
    over(im, ramp(0.10 + 0.86 * facet(x, y), GOLD), band(h, m, b, soft))
    over(im, ramp(0.16 + 0.70 * facet(x, y, math.pi), GOLD), band(h, a, m, soft))
    over(im, (255, 247, 224), band(h, m - soft * .9, m + soft * .9, soft) * (0.35 + 0.5 * facet(x, y)))


def dial():
    im = np.zeros((n, n, 4))
    over(im, (0, 4, 14), np.exp(-np.clip((hexa(x, y - 0.03) - 0.90) / 0.05, 0, None) ** 2) * 0.8)
    bezel(im, x, y, h, 0.872, 0.952, px * 2.5)
    over(im, ramp(1 - h / 0.87, [(0, (1, 9, 24)), (0.5, (4, 27, 58)), (1, (11, 58, 102))]), band(h, -1, 0.874, px * 2))
    wall, cx, cy = comb(x * 7, y * 7)
    line = np.clip(1 - wall / 0.045, 0, 1) * np.clip((r - 0.30) / 0.45, 0, 1)
    over(im, (120, 200, 245), line * 0.20 * band(h, -1, 0.74, 0.01))
    over(im, (0, 3, 12), band(h, 0.765, 0.842, 0.010) * 0.85)          # the channel that lights up
    over(im, ramp(0.25 + 0.6 * facet(x, y), GOLD), band(h, 0.738, 0.746, px * 2) * 0.9)
    return im


def arc(k):
    im = np.zeros((n, n, 4))
    if k:
        turn = (t + math.pi / 2) % (2 * math.pi)
        end = 2 * math.pi * k / 12
        a = band(h, 0.785, 0.822, px * 3) * (np.clip((end - turn) / 0.006, 0, 1) if k < 12 else 1)
        for ang in (0.0, end) if k < 12 else ():                        # round ends
            ux, uy = math.sin(ang), -math.cos(ang)
            q = 0.8035 / float(hexa(np.array(ux), np.array(uy)))
            a = np.maximum(a, np.clip((0.0166 - np.hypot(x - ux * q, y - uy * q)) / (px * 3) + 0.5, 0, 1))
        glow = np.asarray(Image.fromarray((a * 255).astype("uint8")).filter(ImageFilter.GaussianBlur(n * 0.014)), float) / 255
        core = band(h, 0.794, 0.813, 0.012)
        im[..., :3] = (0, 200, 255)
        c = np.stack([30 + 170 * core, 226 + 25 * core, np.full_like(r, 255)], -1)
        im[..., :3] = im[..., :3] * (1 - a[..., None]) + c * a[..., None]
        im[..., 3] = np.maximum(glow * 0.9, a) * 255
    return im


def words(img, text, font, cx, cy, fill, track=0.0):
    """Centered text with letter spacing."""
    d = ImageDraw.Draw(img)
    w = [d.textlength(ch, font=font) + track for ch in text]
    at = cx - (sum(w) - track) / 2
    for ch, k in zip(text, w):
        d.text((at, cy), ch, font=font, fill=fill, anchor="ls")
        at += k


def shaded(mask, stops, y0, y1):
    """Fill a mask with a top to bottom gradient."""
    h, w = mask.size[1], mask.size[0]
    v = np.clip((np.arange(h) - y0) / (y1 - y0), 0, 1)
    rgb = np.repeat(ramp(v, stops)[:, None, :], w, 1)
    return Image.fromarray(np.dstack([rgb, np.asarray(mask, float)]).astype("uint8"), "RGBA")


INK = [(0, (255, 255, 255)), (0.55, (190, 240, 255)), (1, (70, 205, 245))]
GILT = [(0, (255, 246, 220)), (0.5, (226, 190, 124)), (1, (176, 132, 70))]


def face(big, small, name, num_font):
    c = n / 2
    m = Image.new("L", (n, n), 0)
    if big == "ok":
        d, u, w = ImageDraw.Draw(m), n * 0.27, int(n * 0.030)
        p = [(c - u * .46, c - u * .10), (c - u * .12, c + u * .24), (c + u * .50, c - u * .44)]
        d.line(p, fill=255, width=w, joint="curve")
        for q in p:
            d.ellipse((q[0] - w / 2, q[1] - w / 2, q[0] + w / 2, q[1] + w / 2), fill=255)
        top, bottom, stops = c - u * .5, c + u * .3, GILT
    else:
        f = ImageFont.truetype(num_font, int(n * (0.44 if len(big) < 2 else 0.38 if len(big) < 3 else 0.29)))
        l, a, q, b = f.getbbox(big, anchor="ls")
        ImageDraw.Draw(m).text((c - (l + q) / 2, c + n * 0.055 - (0 if len(big) < 3 else n * 0.03)), big, font=f, fill=255, anchor="ls")
        top, bottom, stops = c + n * 0.055 + a, c + n * 0.055, INK
    glow = Image.new("RGBA", (n, n), (0, 190, 255, 0) if stops is INK else (230, 180, 90, 0))
    glow.putalpha(m.filter(ImageFilter.GaussianBlur(n * 0.018)).point(lambda v: int(v * 0.42)))
    im = Image.alpha_composite(glow, shaded(m, stops, top, bottom))
    lab = Image.new("L", (n, n), 0)
    words(lab, small, ImageFont.truetype(str(SANS), int(n * 0.052)), c, c + n * 0.165, 255, n * 0.012)
    im = Image.alpha_composite(im, shaded(lab, GILT, c + n * 0.12, c + n * 0.17))
    # glass over it all
    s = np.zeros((n, n, 4))
    sheen = band(h, -1, 0.86, 0.02) * np.clip((0.95 - np.hypot(x * 0.9, (y + 1.02))) / 0.5, 0, 1) * 0.13
    s[..., :3], s[..., 3] = 255, sheen * 255
    im = Image.alpha_composite(im, Image.fromarray(s.astype("uint8"), "RGBA"))
    save(im, name, 360)


# ------------------------------------------------------------------ the rest
def background(w, h, name):
    """Midnight blue with honeycomb engraved into it: brightest at the top right, a few cells catching light."""
    W, H = w * 2, h * 2
    yy, xx = np.mgrid[0:H, 0:W].astype(float)
    u, v = xx / H, yy / H
    asp = W / H
    glow = np.exp(-(((u - asp * 0.94) / 0.95) ** 2 + ((v + 0.10) / 0.80) ** 2))
    left = np.exp(-(((u - 0.40) / 0.55) ** 2 + ((v - 0.55) / 0.6) ** 2))
    im = np.array([1, 7, 19]) + glow[..., None] * np.array([5, 44, 80]) + left[..., None] * np.array([1, 16, 34])
    wall, cx, cy = comb(u * 7.2 + 0.2, v * 7.2 + 0.1)
    pick = np.modf(np.abs(np.sin(np.round(cx * 2) * 12.9898 + np.round(cy * 1.1547) * 78.233) * 43758.5453))[0]
    fade = np.clip(1.30 - np.hypot(u - asp, v), 0, 1) ** 1.2
    inner = np.clip(wall / 0.5, 0, 1)
    im += ((pick - 0.45) * 26 * fade * (0.5 + 0.5 * inner))[..., None] * np.array([0.25, 0.8, 1.25])     # cells at different depths
    lit = np.clip(1 - wall / 0.030, 0, 1)
    gild = np.clip((fade - 0.15) * 1.5, 0, 1) * (0.18 + 0.50 * (pick > 0.72))
    im = im * (1 - (lit * gild)[..., None]) + ramp(0.30 + 0.55 * fade, GOLD) * (lit * gild)[..., None]
    im += (np.clip(1 - np.abs(wall - 0.055) / 0.03, 0, 1) * fade * 0.10)[..., None] * np.array([90, 170, 220])  # bevel
    im += np.random.default_rng(3).normal(0, 0.9, (H, W, 1))
    Image.fromarray(np.clip(im, 0, 255).astype("uint8")).resize((w, h), Image.LANCZOS).save(OUT / f"{name}.png", optimize=True)


def frame():
    """A gold hairline that stretches with the widget (nine-patch, drawn for 3x screens)."""
    size, inset, rad = 240, 15, 66
    k = 4
    m = Image.new("L", (size * k, size * k), 0)
    d = ImageDraw.Draw(m)
    d.rounded_rectangle((inset * k, inset * k, (size - inset) * k, (size - inset) * k), rad * k, outline=255, width=int(3.2 * k))
    m = m.resize((size, size), Image.LANCZOS)
    yy, xx = np.mgrid[0:size, 0:size] / size
    v = 0.30 + 0.62 * np.abs(np.cos((xx + yy) * math.pi * 0.95))
    rgba = np.dstack([ramp(v, GOLD), np.asarray(m, float) * 0.85]).astype("uint8")
    out = Image.new("RGBA", (size + 2, size + 2), (0, 0, 0, 0))
    out.paste(Image.fromarray(rgba, "RGBA"), (1, 1))
    for i in range(size // 2 - 2, size // 2 + 3):
        out.putpixel((i, 0), (0, 0, 0, 255))
        out.putpixel((0, i), (0, 0, 0, 255))
    out.save(OUT / "w_frame.9.png")


def gem(name, stops):
    """A small six-sided stone."""
    X, Y, R, T = grid(320)
    q = hexa(X, Y) * 1.45
    im = np.zeros((320, 320, 4))
    im[..., :3] = stops[1][1]
    im[..., 3] = np.exp(-np.clip((q - 0.9) / 0.22, 0, None) ** 2) * 80
    over(im, ramp(0.08 + 0.80 * facet(X, Y), stops), band(q, -1, 0.95, 0.03))
    over(im, ramp(0.62 - 0.25 * Y - 0.25 * X, stops), band(q, -1, 0.52, 0.03))
    save(im, name, 40)


def bead(name, on):
    X, Y, R, T = grid(240)
    q = hexa(X, Y) * 1.10
    im = np.zeros((240, 240, 4))
    if on:
        over(im, ramp(0.18 + 0.75 * facet(X, Y), GOLD), band(q, -1, 0.95, 0.03))
        over(im, ramp(0.72 - 0.3 * Y - 0.2 * X, GOLD), band(q, -1, 0.62, 0.03))
    else:
        over(im, (0, 5, 16), band(q, -1, 0.9, 0.03) * 0.5)
        over(im, ramp(0.25 + 0.5 * facet(X, Y), GOLD), band(q, 0.76, 0.95, 0.03) * 0.85)
    save(im, name, 40)


def add():
    """The add button: a gold cell filled with honey."""
    k = 176 * 3
    X, Y, R, T = grid(k)
    q = hexa(X, Y) * 1.04
    im = np.zeros((k, k, 4))
    over(im, (0, 4, 14), np.exp(-np.clip((hexa(X, Y - 0.05) * 1.04 - 0.86) / 0.09, 0, None) ** 2) * 0.7)
    bezel(im, X, Y, q, 0.80, 0.94, 0.012)
    honey = [(0, (255, 226, 140)), (0.45, (240, 178, 66)), (1, (168, 98, 20))]
    over(im, ramp((Y + 0.72) / 1.44 + 0.10 * X, honey), band(q, -1, 0.805, 0.012))
    over(im, (255, 214, 120), np.exp(-(((X - 0.12) / 0.45) ** 2 + ((Y - 0.42) / 0.26) ** 2)) * 0.55 * band(q, -1, 0.79, 0.02))
    over(im, (255, 255, 246), band(q, -1, 0.72, 0.03) * np.clip((0.62 - np.hypot(X * 0.8 + 0.08, (Y + 0.66) * 1.2)) / 0.4, 0, 1) * 0.60)
    plus = np.minimum(np.maximum(np.abs(X) - 0.040, np.abs(Y) - 0.29), np.maximum(np.abs(Y) - 0.040, np.abs(X) - 0.29))
    over(im, (38, 20, 2), np.clip(-plus / 0.010 + 0.5, 0, 1))
    save(im, "w_add", 176)


def rule():
    w, h = 480, 6
    g = np.linspace(0, 1, w)
    rgb = np.repeat(ramp(0.85 - g * 0.5, GOLD)[None], h, 0)
    a = np.repeat((255 * (1 - g) ** 0.8)[None], h, 0)
    a[[0, 1, 4, 5]] = 0
    Image.fromarray(np.dstack([rgb, a]).astype("uint8"), "RGBA").save(OUT / "w_rule.png")


def weekday(i, text):
    w, h = 118 * 4, 30 * 4
    f = ImageFont.truetype(str(ITALIC), 26 * 4 * 2)
    m = Image.new("L", (w * 2, h * 2), 0)
    ImageDraw.Draw(m).text((4, h * 2 * 0.74), text, font=f, fill=255, anchor="ls")
    save(shaded(m, [(0, (255, 255, 255)), (1, (178, 222, 246))], h * 0.4, h * 1.6), f"w_day{i}", (w, h))


if __name__ == "__main__":
    for old in OUT.glob("*.png"):
        old.unlink()
    save(dial(), "w_dial", D)
    for k in range(13):
        save(arc(k), f"w_arc{k}", 360)
    num = lining()
    for k in range(1, 31):
        face(str(k), "LEFT", f"w_n{k}", num)
    face("30+", "LEFT", "w_n31", num)
    face("ok", "ALL DONE", "w_done", num)
    face("ok", "CLEAR", "w_clear", num)
    background(960, 600, "w_bg")
    background(600, 600, "w_bgs")
    frame()
    gem("w_gem", [(0, (0, 78, 128)), (0.5, (0, 196, 236)), (1, (214, 252, 255))])
    gem("w_gemg", [(0, (128, 78, 18)), (0.5, (240, 184, 84)), (1, (255, 246, 214))])
    bead("w_on", True)
    bead("w_off", False)
    add()
    rule()
    for i, d in enumerate(("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")):
        weekday(i, d)
    print(len(list(OUT.glob("*.png"))), "pictures,", sum(p.stat().st_size for p in OUT.glob("*.png")) // 1024, "KB")
