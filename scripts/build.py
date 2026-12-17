#!/usr/bin/env python3
"""
KINGMAN8888 profile generator.

Renders every visual in this README as a hand-built, animated SVG (dark + light),
embeds subset fonts so text looks identical everywhere, pulls live stats from the
GitHub GraphQL API, and rewrites README.md from data/profile.json.

    python scripts/build.py            # live data if GITHUB_TOKEN is set, else snapshot
    python scripts/build.py --offline  # never touch the network
    python scripts/build.py --mock     # fake calendar for local design previews only
"""
from __future__ import annotations

import base64
import datetime as dt
import html
import io
import json
import math
import os
import random
import re
import sys
import urllib.request
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
DATA = json.loads((ROOT / "data/profile.json").read_text(encoding="utf-8"))
ICONS = json.loads((ROOT / "data/icons.json").read_text(encoding="utf-8"))
SNAP_FILE = ROOT / "data/snapshot.json"
OUT = ROOT / "assets"
REPO_RAW = f"https://github.com/{DATA['login']}"

# --------------------------------------------------------------------------- themes
# Mirrors the youssefalsherief.tech design system: pure black, white ink, grey
# ramps, hairline borders, a single cyan signal colour for "live" states.
THEMES = {
    "dark": dict(
        bg="#000000", s1="#070707", s2="#0F0F0F", s3="#161616", line="#1F1F1F", line2="#333333",
        ink="#FFFFFF", ink2="#9A9A9A", ink3="#616161", ink4="#2E2E2E",
        g0="#FFFFFF", g1="#7A7A7A", acc="#22D3EE", inv="#000000",
        red="#FF5F57", yellow="#FEBC2E", ok="#28C840",
        heat=["#121212", "#2F2F2F", "#5E5E5E", "#A8A8A8", "#FFFFFF"],
        star=0.85,
    ),
    "light": dict(
        bg="#FFFFFF", s1="#FCFCFC", s2="#F5F5F5", s3="#EEEEEE", line="#E7E7E7", line2="#CFCFCF",
        ink="#0A0A0A", ink2="#5E5E5E", ink3="#9A9A9A", ink4="#D9D9D9",
        g0="#0A0A0A", g1="#7A7A7A", acc="#0891B2", inv="#FFFFFF",
        red="#FF5F57", yellow="#FEBC2E", ok="#28C840",
        heat=["#F0F0F0", "#D2D2D2", "#A2A2A2", "#5E5E5E", "#0A0A0A"],
        star=0.55,
    ),
}

# --------------------------------------------------------------------------- fonts
FONT_FILES = {
    ("SG", 500): "SpaceGrotesk-500", ("SG", 700): "SpaceGrotesk-700",
    ("JB", 400): "JetBrainsMono-400", ("JB", 700): "JetBrainsMono-700",
}
_tt: dict = {}


def _font(key):
    if key not in _tt:
        _tt[key] = TTFont(ROOT / "fonts" / f"{FONT_FILES[key]}.woff2")
    return _tt[key]


def tw(text: str, fam="SG", weight=500, size=16, ls=0.0) -> float:
    """Exact advance width of text in px using the embedded font metrics."""
    f = _font((fam, weight))
    cmap, hmtx, upm = f.getBestCmap(), f["hmtx"], f["head"].unitsPerEm
    w = 0
    for ch in text:
        g = cmap.get(ord(ch)) or cmap.get(ord("?"))
        w += hmtx[g][0]
    return w * size / upm + ls * max(len(text) - 1, 0)


def _subset_b64(key, chars: str) -> str:
    opts = subset.Options()
    opts.flavor = "woff2"
    opts.layout_features = ["kern", "liga"]
    opts.name_IDs = []
    opts.notdef_outline = True
    sub = subset.Subsetter(opts)
    font = TTFont(ROOT / "fonts" / f"{FONT_FILES[key]}.woff2")
    sub.populate(text=chars)
    sub.subset(font)
    buf = io.BytesIO()
    font.flavor = "woff2"
    font.save(buf)
    return base64.b64encode(buf.getvalue()).decode()


def esc(s: str) -> str:
    return html.escape(str(s), quote=True)


def finalize(w, h, body, css, title, defs=""):
    """Wrap body in an <svg>, embedding only the glyphs actually used."""
    chars = set(" 0123456789")
    for t in re.findall(r">([^<>]+)<", body):
        chars |= set(html.unescape(t))
    chars = "".join(sorted(chars))
    faces = []
    for (fam, wt) in FONT_FILES:
        if f"'{fam}'" in css or f"f-{fam.lower()}{wt}" in body:
            faces.append(
                f"@font-face{{font-family:'{fam}';font-weight:{wt};"
                f"src:url(data:font/woff2;base64,{_subset_b64((fam, wt), chars)}) format('woff2')}}"
            )
    base_css = (
        ".f-sg500{font-family:'SG',sans-serif;font-weight:500}"
        ".f-sg700{font-family:'SG',sans-serif;font-weight:700}"
        ".f-jb400{font-family:'JB',monospace;font-weight:400}"
        ".f-jb700{font-family:'JB',monospace;font-weight:700}"
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'fill="none" role="img" aria-label="{esc(title)}"><title>{esc(title)}</title>'
        f"<style>{''.join(faces)}{base_css}{css}</style><defs>{defs}</defs>{body}</svg>"
    )


def T(x, y, s, cls="f-sg500", size=16, fill="#fff", anchor="start", ls=0, extra=""):
    a = f' text-anchor="{anchor}"' if anchor != "start" else ""
    l = f' letter-spacing="{ls}"' if ls else ""
    return f'<text x="{x:.1f}" y="{y:.1f}" class="{cls}" font-size="{size}" fill="{fill}"{a}{l} {extra}>{esc(s)}</text>'


def icon(slug, x, y, size, color):
    p = ICONS[slug]["path"]
    s = size / 24
    return f'<path transform="translate({x:.1f} {y:.1f}) scale({s:.4f})" d="{p}" fill="{color}"/>'


EASE = "cubic-bezier(.22,1,.36,1)"
FADEUP = f"@keyframes up{{from{{opacity:0;transform:translateY(12px)}}to{{opacity:1;transform:none}}}}.up{{animation:up .9s {EASE} both}}"
BLINK = "@keyframes bl{0%,100%{opacity:1}50%{opacity:.2}}.blink{animation:bl 1.6s ease-in-out infinite}"
PING = ("@keyframes ping{0%{transform:scale(.6);opacity:.55}100%{transform:scale(2.2);opacity:0}}"
        ".ping{transform-box:fill-box;transform-origin:center;animation:ping 1.8s ease-out infinite}")
TWINKLE = "@keyframes tw{0%,100%{opacity:.15}50%{opacity:1}}.tw{animation:tw 3.2s ease-in-out infinite}"


def frame(W, H, c, r=18, fill=None, ticks=True):
    """Card body with hairline border and blueprint corner ticks."""
    out = [f'<rect x=".5" y=".5" width="{W-1}" height="{H-1}" rx="{r}" fill="{fill or c["s1"]}" stroke="{c["line"]}"/>']
    if ticks:
        k, o = 9, 10
        for (x, y, dx, dy) in ((o, o, 1, 1), (W - o, o, -1, 1), (o, H - o, 1, -1), (W - o, H - o, -1, -1)):
            out.append(f'<path d="M{x} {y+dy*k} V{y} H{x+dx*k}" stroke="{c["ink3"]}" stroke-width="1.2" opacity=".7"/>')
    return "".join(out)


def ticks_box(x, y, w, h, c, k=7, col=None):
    col = col or c["ink3"]
    out = []
    for (px, py, dx, dy) in ((x, y, 1, 1), (x + w, y, -1, 1), (x, y + h, 1, -1), (x + w, y + h, -1, -1)):
        out.append(f'<path d="M{px} {py+dy*k} V{py} H{px+dx*k}" stroke="{col}" stroke-width="1.4"/>')
    return "".join(out)


def stars(c, n, box, seed, cluster=None, r_max=1.3):
    """Deterministic particle field; a few particles twinkle."""
    rnd = random.Random(seed)
    x0, y0, x1, y1 = box
    out = []
    for i in range(n):
        if cluster:
            cx, cy, sx, sy = cluster
            x, y = rnd.gauss(cx, sx), rnd.gauss(cy, sy)
            if not (x0 < x < x1 and y0 < y < y1):
                continue
        else:
            x, y = rnd.uniform(x0, x1), rnd.uniform(y0, y1)
        r = rnd.uniform(0.35, r_max)
        op = rnd.uniform(0.15, 0.9) * c["star"]
        cls = ' class="tw"' if i % 9 == 0 else ""
        st = f' style="animation-delay:{-rnd.uniform(0,3.2):.2f}s"' if cls else ""
        out.append(f'<circle{cls}{st} cx="{x:.1f}" cy="{y:.1f}" r="{r:.2f}" fill="{c["ink"]}" opacity="{op:.2f}"/>')
    return "".join(out)


def grad_defs(c, gid="gt", x2=1, y2=0):
    return (f'<linearGradient id="{gid}" x1="0" y1="0" x2="{x2}" y2="{y2}">'
            f'<stop offset="0" stop-color="{c["g0"]}"/><stop offset="1" stop-color="{c["g1"]}"/></linearGradient>')


# ---- logos -----------------------------------------------------------------
LOGO_DIR = ROOT / "data/logos"


def _png(name):
    return "data:image/png;base64," + base64.b64encode((LOGO_DIR / name).read_bytes()).decode()


def _inline_svg(fname, x, y, w, h, prefix, recolor=None):
    src = (LOGO_DIR / fname).read_text()
    src = re.sub(r"<\?xml[^>]*\?>", "", src)
    src = re.sub(r"<style>.*?</style>", "", src, flags=re.S)
    src = re.sub(r"<!--.*?-->", "", src, flags=re.S)
    src = re.sub(r'id="([^"]+)"', lambda m: f'id="{prefix}{m.group(1)}"', src)
    src = re.sub(r"url\(#([^)]+)\)", lambda m: f"url(#{prefix}{m.group(1)})", src)
    for k, v in (recolor or {}).items():
        src = src.replace(k, v)
    vb = re.search(r'viewBox="([^"]+)"', src).group(1)
    body = re.sub(r"^\s*<svg[^>]*>", "", src.strip())
    body = re.sub(r"</svg>\s*$", "", body)
    return f'<svg x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" viewBox="{vb}" preserveAspectRatio="xMidYMid meet">{body}</svg>'


def glyph(kind, x, y, s, col):
    """Minimal line glyphs for projects without a brand mark (24-unit grid)."""
    k = s / 24
    paths = {
        "tower": '<rect x="6" y="2.5" width="12" height="19" rx="2"/><rect x="8.5" y="5" width="7" height="6.5" rx="1"/>'
                 '<circle cx="12" cy="16" r="2.6"/><path d="M12 13.4v.6M12 18v.6M9.4 16h.6M14 16h.6"/>',
        "flow": '<rect x="2.5" y="3" width="6" height="6" rx="1.5"/><rect x="15.5" y="3" width="6" height="6" rx="1.5"/>'
                '<rect x="9" y="15" width="6" height="6" rx="1.5"/><path d="M8.5 6h7M5.5 9v3.5a2.5 2.5 0 0 0 2.5 2.5h1M18.5 9v3.5a2.5 2.5 0 0 1-2.5 2.5h-1"/>',
        "key": '<circle cx="8" cy="12" r="4.5"/><circle cx="8" cy="12" r="1.4"/><path d="M12.5 12H21.5M18 12v3.2M21 12v2.2"/>',
        "drop": '<path d="M12 2.8c3.6 4.3 6.6 8 6.6 11.4A6.6 6.6 0 0 1 5.4 14.2C5.4 10.8 8.4 7.1 12 2.8z"/>'
                '<path d="M7.6 15.2c1.4-1 2.9-1 4.4 0s3 1 4.4 0"/>',
    }
    return (f'<g transform="translate({x:.1f} {y:.1f}) scale({k:.4f})" fill="none" stroke="{col}" '
            f'stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">{paths[kind]}</g>')


def logo(key, theme, c, cx, cy, box, prefix):
    """Draw a brand mark centred in a box of size `box`."""
    if key.startswith("glyph:"):
        s = box * 0.56
        return glyph(key[6:], cx - s / 2, cy - s / 2, s, c["ink"])
    if key == "pcelites":
        s = box * 0.94
        return f'<image x="{cx-s/2:.1f}" y="{cy-s/2:.1f}" width="{s:.1f}" height="{s:.1f}" href="{_png("pcelites.png")}"/>'
    if key == "eyecontrol":
        s = box * 0.8
        return f'<image x="{cx-s/2:.1f}" y="{cy-s/2:.1f}" width="{s:.1f}" height="{s:.1f}" href="{_png("eyecontrol.png")}"/>'
    if key == "reca":
        w = box * 0.74; h = w * 97 / 192
        return f'<image x="{cx-w/2:.1f}" y="{cy-h/2:.1f}" width="{w:.1f}" height="{h:.1f}" href="{_png(f"reca-{theme}.png")}"/>'
    if key == "altawasul":
        w = box * 0.9; h = w * 106 / 192
        return f'<image x="{cx-w/2:.1f}" y="{cy-h/2:.1f}" width="{w:.1f}" height="{h:.1f}" href="{_png(f"altawasul-{theme}.png")}"/>'
    if key == "botyalla":
        s = box * 0.7
        return _inline_svg("by-mark.svg", cx - s / 2, cy - s / 2, s, s, prefix)
    if key == "hetta":
        s = box * 0.86
        col = {"#4338ca": "#A5B4FC" if theme == "dark" else "#4338CA", "#059669": "#34D399"}
        return _inline_svg("ht-icon.svg", cx - s / 2, cy - s / 2 - box * 0.04, s, s, prefix,
                           recolor={'class="l" fill="#4338ca"': f'fill="{col["#4338ca"]}"', 'class="s" fill="#059669"': f'fill="{col["#059669"]}"'})
    raise KeyError(key)


def logo_tile(key, theme, c, x, y, size, prefix, scan=True):
    out = [f'<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="14" fill="{c["s2"]}" stroke="{c["line"]}"/>',
           f'<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="14" fill="url(#{prefix}tg)"/>',
           ticks_box(x - 5, y - 5, size + 10, size + 10, c, 6),
           logo(key, theme, c, x + size / 2, y + size / 2, size, prefix)]
    if scan:
        out.append(f'<g clip-path="url(#{prefix}tc)"><rect class="scan" x="{x}" y="{y-2}" width="{size}" height="1.5" fill="{c["acc"]}" opacity=".7"/></g>')
    defs = (f'<radialGradient id="{prefix}tg" cx=".5" cy="0" r="1"><stop offset="0" stop-color="{c["ink"]}" stop-opacity=".07"/>'
            f'<stop offset="1" stop-color="{c["ink"]}" stop-opacity="0"/></radialGradient>'
            f'<clipPath id="{prefix}tc"><rect x="{x}" y="{y}" width="{size}" height="{size}" rx="14"/></clipPath>')
    css = (f"@keyframes sc{{0%{{transform:translateY(0);opacity:0}}10%{{opacity:.8}}90%{{opacity:.8}}100%{{transform:translateY({size+4}px);opacity:0}}}}"
           f".scan{{animation:sc 3.6s {EASE} infinite}}")
    return "".join(out), defs, css


# --------------------------------------------------------------------------- hero
def hero(c, theme):
    W, H = 1200, 470
    d = DATA
    defs = grad_defs(c, "nm") + (
        f'<clipPath id="clip"><rect width="{W}" height="{H}" rx="22"/></clipPath>'
        f'<radialGradient id="halo" cx="935" cy="250" r="260" gradientUnits="userSpaceOnUse">'
        f'<stop offset="0" stop-color="{c["ink"]}" stop-opacity="{.10 if theme=="dark" else .07}"/><stop offset="1" stop-color="{c["ink"]}" stop-opacity="0"/></radialGradient>'
        f'<pattern id="dots" width="24" height="24" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r=".8" fill="{c["ink"]}" opacity=".10"/></pattern>'
        f'<linearGradient id="fadeL" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".45" stop-color="#fff" stop-opacity=".2"/><stop offset="1" stop-color="#fff"/></linearGradient>'
        f'<mask id="dm"><rect width="{W}" height="{H}" fill="url(#fadeL)"/></mask>')
    b = ['<g clip-path="url(#clip)">', f'<rect width="{W}" height="{H}" fill="{c["bg"]}"/>',
         f'<rect width="{W}" height="{H}" fill="url(#dots)" mask="url(#dm)"/>',
         f'<rect width="{W}" height="{H}" fill="url(#halo)"/>',
         stars(c, 520, (560, 60, W, H), 88, cluster=(935, 255, 150, 120), r_max=1.25),
         stars(c, 70, (0, 0, W, H), 7, r_max=.9)]

    # nav pill (mirrors the portfolio header)
    b.append(f'<rect x="24.5" y="22.5" width="{W-49}" height="50" rx="25" fill="{c["s1"]}" fill-opacity=".85" stroke="{c["line2"]}"/>')
    b.append(T(52, 53, "Youssef", "f-sg500", 17, c["ink2"]) + T(52 + tw("Youssef ", "SG", 500, 17), 53, "Alsherief", "f-sg700", 17, c["ink"]))
    navx = 610
    for i, lab in enumerate(["VENTURES", "BUILDS", "STACK", "TELEMETRY"]):
        b.append(T(navx, 52, lab, "f-jb400", 10.5, c["ink3"] if i else c["ink"], ls=2))
        navx += tw(lab, "JB", 400, 10.5, 2) + 26
    b.append(T(navx + 6, 52, "EN / AR / RU", "f-jb400", 10.5, c["ink3"], ls=1.5))
    bw = tw("Let's talk", "SG", 500, 15) + 40
    b.append(f'<rect x="{W-34-bw:.1f}" y="31" width="{bw:.1f}" height="33" rx="16.5" fill="{c["ink"]}"/>')
    b.append(T(W - 34 - bw / 2, 52.5, "Let's talk", "f-sg500", 15, c["inv"], "middle"))

    # ---- core die ----------------------------------------------------------
    cx, cy, s = 935, 262, 168
    x0, y0 = cx - s / 2, cy - s / 2
    rnd = random.Random(8888)
    pins, traces = 7, []
    for side in range(4):
        for i in range(pins):
            t = (i + 1) / (pins + 1)
            off = (t - 0.5) * 2
            l1 = 14 + rnd.randint(0, 12)
            dg = off * (24 + rnd.randint(0, 26))
            if side == 0:
                px, py = x0 + s * t, y0
                pts = [(px, py), (px, py - l1), (px + dg, py - l1 - abs(dg)), (px + dg, 92)]
            elif side == 2:
                px, py = x0 + s * t, y0 + s
                pts = [(px, py), (px, py + l1), (px + dg, py + l1 + abs(dg)), (px + dg, H + 10)]
            elif side == 1:
                px, py = x0 + s, y0 + s * t
                pts = [(px, py), (px + l1, py), (px + l1 + abs(dg), py + dg), (W + 10, py + dg)]
            else:
                px, py = x0, y0 + s * t
                end = 660 + rnd.randint(0, 60)
                pts = [(px, py), (px - l1, py), (px - l1 - abs(dg), py + dg), (end, py + dg)]
            traces.append((side, pts))
    tb, tp, pads = [], [], []
    for k, (side, pts) in enumerate(traces):
        dp = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts)
        tb.append(f'<path d="{dp}" stroke="{c["ink"]}" stroke-opacity="{.16 if theme=="dark" else .2}" stroke-width="1.3" stroke-linejoin="round"/>')
        if k % 3 == 0 or side == 3:
            dur = 2.2 + (k % 5) * 0.45
            dl = -((k * 0.61) % dur)
            col = c["acc"] if k % 4 == 0 else c["ink"]
            tp.append(f'<path d="{dp}" stroke="{col}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" '
                      f'stroke-dasharray="26 640" class="pulse" style="animation-duration:{dur:.2f}s;animation-delay:{dl:.2f}s"/>')
        if side == 3:
            ex, ey = pts[-1]
            pads.append(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="3.2" fill="{c["bg"]}" stroke="{c["ink2"]}" stroke-width="1.3"/>')
        if side == 0:
            ex, ey = pts[-1]
            pads.append(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="2.6" fill="{c["bg"]}" stroke="{c["ink3"]}" stroke-width="1.2"/>')
    b += tb + tp + pads
    for side in range(4):
        for i in range(pins):
            t = (i + 1) / (pins + 1)
            if side in (0, 2):
                px = x0 + s * t - 2.5; py = y0 - 6 if side == 0 else y0 + s - 1
                b.append(f'<rect x="{px:.1f}" y="{py:.1f}" width="5" height="7" rx="1" fill="{c["ink3"]}"/>')
            else:
                py = y0 + s * t - 2.5; px = x0 - 6 if side == 3 else x0 + s - 1
                b.append(f'<rect x="{px:.1f}" y="{py:.1f}" width="7" height="5" rx="1" fill="{c["ink3"]}"/>')
    b.append(f'<rect x="{x0}" y="{y0}" width="{s}" height="{s}" rx="18" fill="{c["s2"]}" stroke="{c["line2"]}" stroke-width="1.5"/>')
    b.append(f'<rect class="breathe" x="{x0}" y="{y0}" width="{s}" height="{s}" rx="18" stroke="{c["ink"]}" stroke-width="1.5"/>')
    b.append(f'<rect x="{x0+14}" y="{y0+14}" width="{s-28}" height="{s-28}" rx="10" stroke="{c["line2"]}" stroke-dasharray="2 4"/>')
    cw, chh = 40, 22
    kx, ky = cx - cw / 2, cy - 46
    crown = (f"M{kx} {ky+chh} L{kx} {ky+5} L{kx+cw*0.25} {ky+14} L{kx+cw*0.5} {ky} "
             f"L{kx+cw*0.75} {ky+14} L{kx+cw} {ky+5} L{kx+cw} {ky+chh} Z")
    b.append(f'<path d="{crown}" fill="none" stroke="{c["ink"]}" stroke-width="2" stroke-linejoin="round"/>')
    b.append(T(cx, cy + 20, "YA", "f-sg700", 40, "url(#nm)", "middle", 1))
    b.append(T(cx, cy + 46, "KINGMAN-8888", "f-jb400", 9.5, c["ink3"], "middle", 2.6))
    b.append(T(x0 - 6, y0 + s + 34, "CORE/01  ·  REV 2026  ·  0x8888", "f-jb400", 9.5, c["ink3"], "start", 1.6))

    # ---- identity ----------------------------------------------------------
    L = 64
    b.append('<g class="up" style="animation-delay:.05s">'
             + T(L, 136, "[ FOUNDER  ·  ENGINEER  ·  BUILDER ]", "f-jb400", 12, c["ink3"], ls=2.2) + '</g>')
    b.append('<g class="up" style="animation-delay:.15s">' + T(L - 5, 222, "YOUSSEF", "f-sg700", 92, c["ink"], ls=-1.5) + '</g>')
    b.append('<g class="up" style="animation-delay:.28s">'
             + T(L - 5, 311, "ALSHERIEF", "f-sg700", 92, "url(#nm)", ls=-1.5) + '</g>')
    b.append(f'<rect class="up" style="animation-delay:.45s" x="{L}" y="340" width="34" height="2" fill="{c["acc"]}"/>')
    n = len(d["roles"])
    period = 3.2 * n
    for i, r in enumerate(d["roles"]):
        b.append(f'<g class="role" style="animation-duration:{period}s;animation-delay:{0.6 + i*3.2:.1f}s">'
                 + T(L, 384, r, "f-sg500", 25, c["ink"]) + '</g>')
    meta = "   /   ".join(d["meta"])
    b.append('<g class="up" style="animation-delay:.6s">' + T(L, 428, meta, "f-jb400", 11.5, c["ink3"], ls=2) + '</g>')
    b.append(f'<circle class="blink" cx="{W-40-tw("SYSTEM ONLINE","JB",400,10.5,2)-12:.1f}" cy="{H-32.5}" r="3.2" fill="{c["acc"]}"/>')
    b.append(T(W - 40, H - 29, "SYSTEM ONLINE", "f-jb400", 10.5, c["ink3"], "end", 2))
    b.append('</g>')
    b.append(f'<rect x=".75" y=".75" width="{W-1.5}" height="{H-1.5}" rx="22" stroke="{c["line"]}" stroke-width="1.5"/>')

    span = period
    css = FADEUP + BLINK + TWINKLE + (
        "@keyframes pulse{from{stroke-dashoffset:666}to{stroke-dashoffset:0}}.pulse{animation:pulse 3s linear infinite}"
        "@keyframes br{0%,100%{opacity:.08}50%{opacity:.6}}.breathe{animation:br 4s ease-in-out infinite}"
        f"@keyframes role{{0%{{opacity:0;transform:translateY(14px)}}{100*0.35/span:.2f}%{{opacity:1;transform:none}}"
        f"{100*2.85/span:.2f}%{{opacity:1;transform:none}}{100*3.2/span:.2f}%{{opacity:0;transform:translateY(-14px)}}100%{{opacity:0}}}}"
        f".role{{opacity:0;animation-name:role;animation-iteration-count:infinite;animation-timing-function:{EASE};animation-fill-mode:both}}")
    return finalize(W, H, "".join(b), css, "Youssef AlSherief: Founder & CEO of PC ELITES, Co-Founder & VP of RECA TECH", defs)


# --------------------------------------------------------------------------- whoami terminal
def terminal(c, theme):
    lines = DATA["whoami"]
    W = 1200
    top, lh = 96, 36
    H = top + lh * len(lines) + 36
    defs = f'<clipPath id="win"><rect width="{W}" height="{H}" rx="18"/></clipPath>'
    b = [frame(W, H, c, ticks=False), '<g clip-path="url(#win)">',
         f'<rect width="{W}" height="52" fill="{c["s2"]}"/>', f'<rect y="52" width="{W}" height="1" fill="{c["line"]}"/>']
    for i, col in enumerate((c["red"], c["yellow"], c["ok"])):
        b.append(f'<circle cx="{30 + i*21}" cy="26" r="6" fill="{col}"/>')
    b.append(T(W / 2, 31, "youssef@alsherief: ~/profile", "f-jb400", 12.5, c["ink2"], "middle", 0.5))
    b.append(T(W - 28, 31, "ZSH  ·  UTF-8", "f-jb400", 10.5, c["ink3"], "end", 1.6))
    t, size = 0.5, 18
    cw = tw("M", "JB", 400, size)
    clips = []
    for i, (p, txt) in enumerate(lines):
        y = top + i * lh
        is_cmd = p == "$"
        x = 76
        per = 0.055 if is_cmd else 0.012
        dur = max(len(txt) * per, 0.2)
        vals = ";".join(f"{k*cw:.1f}" for k in range(len(txt) + 1))
        clips.append(f'<clipPath id="l{i}"><rect x="{x}" y="{y-24}" width="0" height="34">'
                     f'<animate attributeName="width" values="{vals}" calcMode="discrete" begin="{t:.2f}s" dur="{dur:.2f}s" fill="freeze"/></rect></clipPath>')
        b.append(f'<g opacity="0"><set attributeName="opacity" to="1" begin="{t:.2f}s" fill="freeze"/>'
                 + T(44, y, "$" if is_cmd else "›", "f-jb700", size, c["acc"] if is_cmd else c["ink3"]) + '</g>')
        b.append(f'<g clip-path="url(#l{i})">' + T(x, y, txt, "f-jb700" if is_cmd else "f-jb400", size, c["ink"] if is_cmd else c["ink2"]) + '</g>')
        t += dur + (0.35 if is_cmd else 0.25)
    ly = top + len(lines) * lh
    b.append(f'<g opacity="0"><set attributeName="opacity" to="1" begin="{t:.2f}s" fill="freeze"/>'
             + T(44, ly, "$", "f-jb700", size, c["acc"])
             + f'<rect class="cur" x="76" y="{ly-17}" width="{cw:.1f}" height="22" fill="{c["ink"]}"/></g>')
    b.append('</g>')
    defs += "".join(clips)
    css = "@keyframes cu{0%,49%{opacity:1}50%,100%{opacity:0}}.cur{animation:cu 1.05s steps(1) infinite}"
    return finalize(W, H, "".join(b), css, "whoami: Youssef AlSherief, computer engineer, founder and full-stack builder", defs)


# --------------------------------------------------------------------------- section header
def section(c, theme, num, title, sub):
    W, H = 1200, 80
    defs = (f'<linearGradient id="ln" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{c["ink"]}" stop-opacity=".5"/>'
            f'<stop offset="1" stop-color="{c["ink"]}" stop-opacity="0"/></linearGradient>')
    b = [T(2, 50, f"[{num}]", "f-jb400", 14, c["ink3"], ls=1)]
    tx = 2 + tw(f"[{num}]", "JB", 400, 14, 1) + 16
    b.append(T(tx, 52, title, "f-sg700", 32, c["ink"], ls=1))
    ex = tx + tw(title, "SG", 700, 32, 1) + 26
    sw = tw(sub, "JB", 400, 11, 2)
    lx2 = W - 2 - sw - 24
    b.append(T(W - 2, 48, sub, "f-jb400", 11, c["ink3"], "end", 2))
    L = max(lx2 - ex, 10)
    b.append(f'<rect x="{ex:.1f}" y="43" width="{L:.1f}" height="1" fill="url(#ln)"/>')
    b.append(f'<rect class="mv" x="{ex:.1f}" y="42" width="22" height="3" fill="{c["ink"]}"/>')
    css = (f"@keyframes mv{{0%{{transform:translateX(0);opacity:0}}12%{{opacity:1}}88%{{opacity:1}}"
           f"100%{{transform:translateX({L-22:.0f}px);opacity:0}}}}.mv{{animation:mv 4.8s {EASE} infinite}}")
    return finalize(W, H, "".join(b), css, f"{num} {title}: {sub}", defs)


# --------------------------------------------------------------------------- venture card
def venture(c, theme, v, idx):
    W, H = 600, 330
    tile, tdefs, tcss = logo_tile(v["logo"], theme, c, 28, 72, 100, "v")
    b = [frame(W, H, c)]
    b.append(T(28, 36, f"V/{idx+1:02d}", "f-jb700", 11, c["ink"], ls=2))
    b.append(T(28 + tw(f"V/{idx+1:02d}", "JB", 700, 11, 2) + 12, 36, "VENTURE", "f-jb400", 11, c["ink3"], ls=2))
    est = f"EST. {v['est']}"
    b.append(T(W - 28, 36, est, "f-jb400", 11, c["ink3"], "end", 2))
    ox = W - 28 - tw(est, "JB", 400, 11, 2) - 20
    b.append(T(ox, 36, "ONLINE", "f-jb400", 11, c["ink2"], "end", 2))
    dx = ox - tw("ONLINE", "JB", 400, 11, 2) - 10
    b.append(f'<circle class="ping" cx="{dx:.1f}" cy="32" r="3.5" fill="{c["acc"]}"/><circle cx="{dx:.1f}" cy="32" r="3.5" fill="{c["acc"]}"/>')
    b.append(f'<rect x="0" y="52" width="{W}" height="1" fill="{c["line"]}"/>')
    b.append(tile)
    b.append(T(152, 116, v["name"], "f-sg700", 34, c["ink"], ls=0.5))
    b.append(f'<rect x="152" y="132" width="16" height="1.5" fill="{c["acc"]}"/>')
    b.append(T(176, 138, v["role"], "f-jb400", 11.5, c["ink2"], ls=2.2))
    b.append(T(28, 214, v["line1"], "f-sg500", 17.5, c["ink"]))
    b.append(T(28, 240, v["line2"], "f-sg500", 15.5, c["ink2"]))
    b.append(f'<rect x="0" y="264" width="{W}" height="1" fill="{c["line"]}"/>')
    cols = [("SECTOR", v["sector"]), ("FOCUS", v["focus"]), ("WEB", v["web"])]
    cwid = W / 3
    for i, (lab, val) in enumerate(cols):
        x = 28 + i * cwid
        if i:
            b.append(f'<rect x="{i*cwid:.1f}" y="264" width="1" height="{H-264}" fill="{c["line"]}"/>')
        b.append(T(x, 288, lab, "f-jb400", 9.5, c["ink3"], ls=2))
        b.append(T(x, 311, val, "f-jb700" if i == 2 else "f-jb400", 12, c["ink"], ls=0.6))
        if i == 2:
            ax = x + tw(val, "JB", 700, 12, 0.6) + 10
            b.append(f'<path d="M{ax:.1f} 312 L{ax+9:.1f} 303 M{ax+2.5:.1f} 303 H{ax+9:.1f} V309.5" stroke="{c["ink"]}" stroke-width="1.6" stroke-linecap="round"/>')
    css = tcss + PING
    return finalize(W, H, "".join(b), css, f"{v['name']}: {v['role'].title()}. {v['line1']}", tdefs)


# --------------------------------------------------------------------------- project card
def project(c, theme, p, idx):
    W, H = 600, 300
    tile, tdefs, tcss = logo_tile(p["logo"], theme, c, 28, 72, 76, "p", scan=False)
    b = [frame(W, H, c)]
    b.append(T(28, 36, f"P/{idx+1:02d}", "f-jb700", 11, c["ink"], ls=2))
    path = f"{DATA['login']}/{p['repo']}"
    b.append(T(W - 28, 36, path, "f-jb400", 11, c["ink3"], "end", 0.6))
    b.append(f'<rect x="0" y="52" width="{W}" height="1" fill="{c["line"]}"/>')
    b.append(tile)
    b.append(T(124, 104, p["title"], "f-sg700", 28, c["ink"], ls=0.8))
    x = 124
    for k, bd in enumerate(p["badges"]):
        w = tw(bd, "JB", 700, 10, 1.6) + 20
        if k == 0:
            b.append(f'<rect x="{x:.1f}" y="120" width="{w:.1f}" height="22" rx="4" fill="{c["ink"]}"/>')
            b.append(T(x + 10, 135, bd, "f-jb700", 10, c["inv"], ls=1.6))
        else:
            b.append(f'<rect x="{x+.5:.1f}" y="120.5" width="{w-1:.1f}" height="21" rx="4" stroke="{c["line2"]}"/>')
            b.append(T(x + 10, 135, bd, "f-jb700", 10, c["ink2"], ls=1.6))
        x += w + 8
    for k, ln in enumerate(p["desc"]):
        b.append(T(28, 190 + k * 25, ln, "f-sg500", 16.5, c["ink2"]))
    b.append(f'<rect x="0" y="240" width="{W}" height="1" fill="{c["line"]}"/>')
    b.append(T(28, 275, "  /  ".join(p["stack"]).upper(), "f-jb400", 11, c["ink"], ls=1.6))
    if p["live"]:
        lw = tw("LIVE", "JB", 700, 11, 2.4)
        b.append(T(W - 28, 275, "LIVE", "f-jb700", 11, c["acc"], "end", 2.4))
        b.append(f'<circle class="ping" cx="{W-28-lw-13:.1f}" cy="271" r="3.6" fill="{c["acc"]}"/><circle cx="{W-28-lw-13:.1f}" cy="271" r="3.6" fill="{c["acc"]}"/>')
    else:
        b.append(T(W - 28, 275, "SOURCE", "f-jb700", 11, c["ink3"], "end", 2.4))
    css = tcss + PING
    return finalize(W, H, "".join(b), css, f"{p['title']}: {' '.join(p['desc'])}", tdefs)


# --------------------------------------------------------------------------- stack
def stack(c, theme):
    W = 1200
    rows, names = DATA["stack"], DATA["stack_names"]
    top, gap, chip_h, line_h = 34, 8, 38, 48
    x_start, x_end = 226, W - 34
    layout = []
    for cat, slugs in rows:
        lines, cur, x = [], [], x_start
        for slug in slugs:
            nm = names.get(slug, ICONS[slug]["title"])
            w = 14 + 17 + 9 + tw(nm, "SG", 500, 15) + 15
            if cur and x + w > x_end:
                lines.append(cur); cur, x = [], x_start
            cur.append((slug, nm, w)); x += w + gap
        lines.append(cur)
        layout.append(lines)
    H = int(top + sum(len(l) * line_h + 16 for l in layout) + 8)
    defs = (f'<linearGradient id="sh" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{c["ink"]}" stop-opacity="0"/>'
            f'<stop offset=".5" stop-color="{c["ink"]}" stop-opacity="{.05 if theme=="dark" else .04}"/><stop offset="1" stop-color="{c["ink"]}" stop-opacity="0"/></linearGradient>'
            f'<clipPath id="cl"><rect width="{W}" height="{H}" rx="18"/></clipPath>')
    b = [frame(W, H, c)]
    n, y = 0, top
    for r, ((cat, _), lines) in enumerate(zip(rows, layout)):
        b.append(T(40, y + 25, f"{r+1:02d}", "f-jb400", 11, c["ink3"], ls=1))
        b.append(T(68, y + 25, cat, "f-jb700", 11, c["ink"], ls=2))
        for li, line in enumerate(lines):
            x = x_start
            yy = y + li * line_h
            for slug, nm, w in line:
                b.append(f'<g class="up" style="animation-delay:{0.1 + n*0.03:.2f}s">'
                         f'<rect x="{x:.1f}" y="{yy+1}" width="{w:.1f}" height="{chip_h}" rx="9" fill="{c["s2"]}" stroke="{c["line"]}"/>'
                         + icon(slug, x + 14, yy + 11.5, 17, c["ink"])
                         + T(x + 40, yy + 25.5, nm, "f-sg500", 15, c["ink"]) + '</g>')
                x += w + gap
                n += 1
        y += len(lines) * line_h + 16
        if r < len(rows) - 1:
            b.append(f'<rect x="40" y="{y-12}" width="{W-80}" height="1" fill="{c["line"]}"/>')
    b.append(f'<g clip-path="url(#cl)"><rect class="shine" x="-320" y="0" width="320" height="{H}" fill="url(#sh)"/></g>')
    css = FADEUP + (f"@keyframes sh{{0%{{transform:translateX(0)}}60%,100%{{transform:translateX({W+640}px)}}}}"
                    f".shine{{animation:sh 6.5s {EASE} infinite}}")
    return finalize(W, H, "".join(b), css, "Tech stack", defs)


# --------------------------------------------------------------------------- telemetry (live)
GQL = """query($login:String!){user(login:$login){
 followers{totalCount}
 repositories(first:100,ownerAffiliations:OWNER,isFork:false,privacy:PUBLIC){totalCount nodes{stargazerCount
   languages(first:12,orderBy:{field:SIZE,direction:DESC}){edges{size node{name color}}}}}
 contributionsCollection{contributionCalendar{totalContributions weeks{contributionDays{date contributionCount contributionLevel}}}}}}"""
LEVEL = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2, "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}


def fetch_live(token):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": GQL, "variables": {"login": DATA["login"]}}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json", "User-Agent": "kingman-profile"})
    with urllib.request.urlopen(req, timeout=30) as r:
        u = json.loads(r.read())["data"]["user"]
    langs, stars = {}, 0
    for n in u["repositories"]["nodes"]:
        stars += n["stargazerCount"]
        for e in n["languages"]["edges"]:
            nm = e["node"]["name"]
            langs.setdefault(nm, [0, e["node"]["color"] or "#8A90B8"])
            langs[nm][0] += e["size"]
    tot = sum(v[0] for v in langs.values()) or 1
    languages = sorted(([k, round(v[0] * 100 / tot, 2), v[1]] for k, v in langs.items()), key=lambda x: -x[1])
    cal = []
    for w in u["contributionsCollection"]["contributionCalendar"]["weeks"]:
        cal.append([[d["date"], d["contributionCount"], LEVEL[d["contributionLevel"]]] for d in w["contributionDays"]])
    snap = dict(contributions=u["contributionsCollection"]["contributionCalendar"]["totalContributions"],
                repos=u["repositories"]["totalCount"], stars=stars, followers=u["followers"]["totalCount"],
                languages=languages, calendar=cal, updated=dt.date.today().isoformat())
    days = [d for w in cal for d in w]
    best = cur = 0
    for _date, cnt, _lv in days:
        cur = cur + 1 if cnt > 0 else 0
        best = max(best, cur)
    run = 0
    for k, (_date, cnt, _lv) in enumerate(reversed(days)):
        if cnt > 0:
            run += 1
        elif k == 0:
            continue  # today may simply not have activity yet
        else:
            break
    snap["longest_streak"], snap["current_streak"] = best, run
    return snap


def load_stats(mode):
    snap = json.loads(SNAP_FILE.read_text()) if SNAP_FILE.exists() else dict(DATA["snapshot"])
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if mode == "live" and token:
        try:
            snap = fetch_live(token)
            SNAP_FILE.write_text(json.dumps(snap, separators=(",", ":")))
            print("telemetry: live data fetched")
        except Exception as e:  # keep the last good snapshot if the API hiccups
            print("telemetry: live fetch failed, using snapshot:", e)
    if mode == "mock":
        rnd = random.Random(7)
        start = dt.date.today() - dt.timedelta(days=364)
        start -= dt.timedelta(days=(start.weekday() + 1) % 7)
        cal, day = [], start
        while day <= dt.date.today():
            wk = []
            for _ in range(7):
                if day > dt.date.today():
                    break
                v = max(0, int(rnd.gauss(1.2, 2.2))) if rnd.random() < .55 else 0
                wk.append([day.isoformat(), v, min(4, (v + 1) // 2) if v else 0])
                day += dt.timedelta(days=1)
            cal.append(wk)
        snap = dict(snap, calendar=cal)
    return snap


def telemetry(c, theme, st):
    W, H = 1200, 440
    defs = grad_defs(c, "kp", 1, 1) + (
        f'<linearGradient id="sc" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{c["acc"]}" stop-opacity="0"/>'
        f'<stop offset="1" stop-color="{c["acc"]}" stop-opacity=".35"/></linearGradient>')
    b = [frame(W, H, c)]
    b.append(f'<circle class="ping" cx="40" cy="38" r="4" fill="{c["acc"]}"/><circle cx="40" cy="38" r="4" fill="{c["acc"]}"/>')
    b.append(T(54, 42.5, "LIVE TELEMETRY", "f-jb700", 11.5, c["ink"], ls=2.4))
    upd = st.get("updated", "")
    b.append(T(W - 32, 42.5, f"SYNCED {upd}  ·  GRAPHQL  ·  CRON 03:17 UTC", "f-jb400", 10.5, c["ink3"], "end", 1.8))
    b.append(f'<rect x="0" y="62" width="{W}" height="1" fill="{c["line"]}"/>')
    days = [d for w in (st.get("calendar") or []) for d in w]
    active = sum(1 for d in days if d[1] > 0) if days else None
    kept = [l for l in st["languages"] if l[0] not in DATA["exclude_langs"]]
    ktot = sum(l[1] for l in kept) or 1
    nlangs = len([l for l in kept if l[1] * 100 / ktot >= 0.5])
    kpis = [(st["contributions"], "CONTRIBUTIONS", "LAST 12 MONTHS"), (active, "ACTIVE DAYS", "LAST 12 MONTHS"),
            (st["repos"], "PUBLIC REPOS", "OWNED, NO FORKS"), (nlangs, "LANGUAGES", "IN SHIPPED CODE")]
    kw = W / 4
    for i, (v, lbl, sub) in enumerate(kpis):
        x = i * kw
        if i:
            b.append(f'<rect x="{x:.1f}" y="62" width="1" height="122" fill="{c["line"]}"/>')
        b.append(f'<g class="up" style="animation-delay:{.1+i*.08:.2f}s">'
                 + T(x + 32, 92, f"0{i+1}", "f-jb400", 10, c["ink3"], ls=1)
                 + T(x + 32, 144, "—" if v is None else f"{v:,}", "f-sg700", 50, "url(#kp)", ls=-1.5)
                 + T(x + 32, 168, f"{lbl}  ·  {sub}", "f-jb400", 9.5, c["ink2"], ls=1.6) + '</g>')
    b.append(f'<rect x="0" y="184" width="{W}" height="1" fill="{c["line"]}"/>')
    # languages ------------------------------------------------------------
    langs = [[l[0], l[1] * 100 / ktot] for l in kept]
    lx, ly, lw = 0, 184, 420
    b.append(T(32, ly + 38, "LANGUAGES  ·  BY CODE SIZE", "f-jb700", 10.5, c["ink"], ls=2))
    ops = [1, .72, .5, .34, .24]
    for i, (nm, pct) in enumerate(langs[:5]):
        y = ly + 72 + i * 31
        b.append(T(32, y + 5, nm, "f-sg500", 14.5, c["ink"]))
        b.append(T(lw - 30, y + 5, f"{pct:4.1f}%", "f-jb400", 11.5, c["ink2"], "end"))
        bx, bwid = 148, lw - 148 - 92
        for k in range(24):
            seg = bwid / 24
            b.append(f'<rect x="{bx + k*seg:.1f}" y="{y-3}" width="{seg-2:.1f}" height="8" rx="1" fill="{c["ink4"]}"/>')
        on = max(1, round(24 * pct / 100))
        for k in range(on):
            seg = bwid / 24
            b.append(f'<rect x="{bx + k*seg:.1f}" y="{y-3}" width="{seg-2:.1f}" height="8" rx="1" fill="{c["ink"]}" opacity="0">'
                     f'<set attributeName="opacity" to="{ops[i]}" begin="{.3 + i*.12 + k*.035:.2f}s" fill="freeze"/></rect>')
    b.append(f'<rect x="{lw}" y="{ly}" width="1" height="{H-ly}" fill="{c["line"]}"/>')
    # heatmap -------------------------------------------------------------
    hx = lw + 32
    hw = W - 32 - hx
    b.append(T(hx, ly + 38, "CONTRIBUTION MATRIX  ·  52 WEEKS", "f-jb700", 10.5, c["ink"], ls=2))
    cal = st.get("calendar") or []
    weeks = 53
    gx0, gy0 = hx, ly + 80
    cell = hw / weeks
    sq = cell - 2.4
    if not cal:
        cal = [[["", 0, 0]] * 7 for _ in range(weeks)]
    cal = cal[-weeks:]
    seen = set()
    for wi, wk in enumerate(cal):
        for di, (date, cnt, lv) in enumerate(wk):
            b.append(f'<rect x="{gx0 + wi*cell:.1f}" y="{gy0 + di*cell:.1f}" width="{sq:.1f}" height="{sq:.1f}" rx="1.6" fill="{c["heat"][lv]}"/>')
        if wk and wk[0][0]:
            m = wk[0][0][:7]
            if m not in seen and int(wk[0][0][8:10]) <= 7 and wi < weeks - 2:
                seen.add(m)
                b.append(T(gx0 + wi * cell, gy0 - 12, dt.date.fromisoformat(wk[0][0]).strftime("%b").upper(), "f-jb400", 9, c["ink3"], ls=1))
    gh = 7 * cell
    b.append(f'<rect class="sweep" x="{gx0-50}" y="{gy0-3}" width="50" height="{gh+4:.1f}" fill="url(#sc)"/>')
    ly2 = gy0 + gh + 34
    b.append(T(gx0, ly2, f"{st['contributions']:,} contributions in the last year", "f-sg500", 14, c["ink"]))
    lgx = hx + hw
    b.append(T(lgx, ly2, "MORE", "f-jb400", 9.5, c["ink3"], "end", 1.4))
    lgx -= tw("MORE", "JB", 400, 9.5, 1.4) + 8
    for lv in range(4, -1, -1):
        lgx -= 11
        b.append(f'<rect x="{lgx:.1f}" y="{ly2-9.5}" width="9" height="9" rx="1.5" fill="{c["heat"][lv]}"/>')
        lgx -= 3
    b.append(T(lgx - 6, ly2, "LESS", "f-jb400", 9.5, c["ink3"], "end", 1.4))
    css = FADEUP + PING + (
        f"@keyframes sw{{0%{{transform:translateX(0);opacity:0}}8%{{opacity:1}}92%{{opacity:1}}100%{{transform:translateX({hw+50:.0f}px);opacity:0}}}}"
        f".sweep{{animation:sw 6s {EASE} infinite}}")
    return finalize(W, H, "".join(b), css, f"Live GitHub telemetry: {st['contributions']} contributions in the last year", defs)


# --------------------------------------------------------------------------- timeline
def timeline(c, theme):
    W, H = 1200, 350
    ev = DATA["timeline"]
    n = len(ev)
    x0, x1, ty = 92, W - 92, 176
    L = x1 - x0
    defs = (f'<linearGradient id="tr" x1="{x0}" y1="0" x2="{x1}" y2="0" gradientUnits="userSpaceOnUse">'
            f'<stop offset="0" stop-color="{c["ink3"]}"/><stop offset="1" stop-color="{c["ink"]}"/></linearGradient>')
    b = [frame(W, H, c), f'<rect x="{x0}" y="{ty-.5}" width="{L}" height="1" fill="{c["line2"]}"/>']
    for k in range(0, 41):
        tx = x0 + L * k / 40
        b.append(f'<rect x="{tx:.1f}" y="{ty+6}" width="1" height="{5 if k%5 else 9}" fill="{c["ink4"]}"/>')
    b.append(f'<path d="M{x0} {ty} H{x1}" stroke="url(#tr)" stroke-width="2" stroke-dasharray="{L}" stroke-dashoffset="{L}">'
             f'<animate attributeName="stroke-dashoffset" from="{L}" to="0" dur="2.6s" begin=".2s" fill="freeze" calcMode="spline" keySplines=".22 1 .36 1" keyTimes="0;1"/></path>')
    for i, (date, title, sub) in enumerate(ev):
        x = x0 + L * i / (n - 1)
        last = i == n - 1
        dl = .2 + 2.6 * i / (n - 1)
        up = i % 2 == 0
        b.append(f'<g class="up" style="animation-delay:{dl:.2f}s">')
        b.append(f'<line x1="{x}" y1="{ty}" x2="{x}" y2="{ty-30 if up else ty+30}" stroke="{c["ink3"]}" stroke-dasharray="2 3"/>')
        if last:
            b.append(f'<circle class="ping" cx="{x}" cy="{ty}" r="6" fill="{c["acc"]}"/><circle cx="{x}" cy="{ty}" r="6" fill="{c["acc"]}"/>')
        else:
            b.append(f'<rect x="{x-5}" y="{ty-5}" width="10" height="10" fill="{c["bg"]}" stroke="{c["ink"]}" stroke-width="1.6" transform="rotate(45 {x} {ty})"/>')
        yy = (ty - 100, ty - 74, ty - 52) if up else (ty + 62, ty + 88, ty + 110)
        b.append(T(x, yy[0], date, "f-jb400", 10.5, c["acc"] if last else c["ink3"], "middle", 2))
        b.append(T(x, yy[1], title, "f-sg700", 18, c["ink"], "middle"))
        b.append(T(x, yy[2], sub, "f-sg500", 13, c["ink2"], "middle"))
        b.append('</g>')
    b.append(T(32, 38, "T/LINE", "f-jb700", 10.5, c["ink"], ls=2))
    b.append(T(W - 32, H - 26, "TO BE CONTINUED", "f-jb400", 10, c["ink3"], "end", 2.4))
    return finalize(W, H, "".join(b), FADEUP + PING, "Milestones: " + "; ".join(f"{d} {t} {s}" for d, t, s in ev), defs)


# --------------------------------------------------------------------------- pills
def pill(c, theme, key, label):
    H = 46
    W = int(20 + 19 + 11 + tw(label, "SG", 500, 15) + 22)
    b = [f'<rect x=".75" y=".75" width="{W-1.5}" height="{H-1.5}" rx="{H/2-1}" fill="{c["s1"]}" stroke="{c["line2"]}" stroke-width="1.5"/>']
    ix, iy = 20, 13.5
    col = c["ink"]
    if key == "portfolio":
        b.append(f'<g stroke="{col}" stroke-width="1.6" fill="none"><circle cx="{ix+9.5}" cy="{iy+9.5}" r="8.5"/>'
                 f'<ellipse cx="{ix+9.5}" cy="{iy+9.5}" rx="3.8" ry="8.5"/><path d="M{ix+1} {iy+9.5} H{ix+18}"/></g>')
    elif key == "linkedin":
        b.append(f'<rect x="{ix}" y="{iy}" width="19" height="19" rx="4" fill="{col}"/>'
                 f'<g fill="{c["inv"]}"><rect x="{ix+3.8}" y="{iy+7.6}" width="2.9" height="8" rx=".5"/><circle cx="{ix+5.25}" cy="{iy+4.8}" r="1.7"/>'
                 f'<path d="M{ix+8.6} {iy+7.6} h2.7 v1.2 c.6-.9 1.5-1.4 2.8-1.4 2 0 2.9 1.2 2.9 3.4 v4.8 h-2.9 v-4.3 c0-1-.4-1.6-1.2-1.6 -1 0-1.4.7-1.4 1.7 v4.2 h-2.9z"/></g>')
    else:
        b.append(icon(key, ix, iy, 19, col))
    b.append(T(ix + 30, 28.5, label, "f-sg500", 15, c["ink"]))
    return finalize(W, H, "".join(b), "", label), W


# --------------------------------------------------------------------------- footer
def footer(c, theme):
    W, H = 1200, 330
    defs = grad_defs(c, "hl") + (
        f'<clipPath id="fc"><rect width="{W}" height="{H}" rx="22"/></clipPath>'
        f'<linearGradient id="gf" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["ink"]}" stop-opacity=".0"/>'
        f'<stop offset="1" stop-color="{c["ink"]}" stop-opacity="{.10 if theme=="dark" else .08}"/></linearGradient>')
    b = ['<g clip-path="url(#fc)">', f'<rect width="{W}" height="{H}" fill="{c["bg"]}"/>',
         stars(c, 260, (0, 0, W, H), 31, r_max=1.1),
         T(W / 2, H + 40, "ALSHERIEF", "f-sg700", 250, "url(#gf)", "middle", -6),
         T(W / 2, H + 40, "ALSHERIEF", "f-sg700", 250, "none", "middle", -6, f'stroke="{c["ink"]}" stroke-opacity=".10" stroke-width="1"')]
    b.append(T(W / 2, 62, "[ END OF FILE ]", "f-jb400", 11, c["ink3"], "middle", 2.4))
    b.append(T(W / 2, 122, "Let's engineer something", "f-sg700", 44, c["ink"], "middle", -1))
    b.append(T(W / 2, 172, "elite.", "f-sg700", 44, "url(#hl)", "middle", -1))
    bw = tw("Let's talk", "SG", 500, 16) + 46
    b.append(f'<rect x="{W/2-bw/2:.1f}" y="200" width="{bw:.1f}" height="40" rx="20" fill="{c["ink"]}"/>')
    b.append(T(W / 2, 225.5, "Let's talk", "f-sg500", 16, c["inv"], "middle"))
    b.append('</g>')
    b.append(f'<rect x=".75" y=".75" width="{W-1.5}" height="{H-1.5}" rx="22" stroke="{c["line"]}" stroke-width="1.5"/>')
    return finalize(W, H, "".join(b), TWINKLE, "Let's engineer something elite.", defs)


# --------------------------------------------------------------------------- README
def _v(theme, name):
    """Content hash appended to every image URL so browsers and GitHub's image
    proxy never serve a stale copy after a redesign or a telemetry refresh."""
    import hashlib
    h = hashlib.sha1((OUT / theme / f"{name}.svg").read_bytes()).hexdigest()[:10]
    return f"assets/{theme}/{name}.svg?v={h}"


def pic(name, alt, width=None, height=None, href=None):
    wh = (f' width="{width}"' if width else "") + (f' height="{height}"' if height else "")
    p = (f'<picture><source media="(prefers-color-scheme: dark)" srcset="{_v("dark", name)}">'
         f'<source media="(prefers-color-scheme: light)" srcset="{_v("light", name)}">'
         f'<img alt="{esc(alt)}" src="{_v("dark", name)}"{wh}></picture>')
    return f'<a href="{href}">{p}</a>' if href else p


def readme(pills_w):
    d = DATA
    P = lambda inner: f'<p align="center">\n  {inner}\n</p>\n'
    out = ["<!--", "  Generated by scripts/build.py from data/profile.json. Edit the data, not this file.",
           "  Visuals live in assets/{dark,light}/ and are re-rendered daily by .github/workflows/profile.yml.",
           "-->", ""]
    out.append(P(pic("hero", "Youssef AlSherief: Founder & CEO of PC ELITES, Co-Founder & VP of RECA TECH", width="100%", href=d["socials"][0][2])))
    out.append(P("\n  ".join(pic(f"s-{k}", label, height="38", href=url) for k, label, url in d["socials"])))
    out.append("<br/>\n")
    out.append(P(pic("whoami", "whoami: computer engineer, founder and full-stack builder", width="100%")))
    out.append(P(pic("sec-ventures", "01 Ventures", width="100%")))
    v = d["ventures"]
    for i in range(0, len(v), 2):
        out.append(P("\n  ".join(pic(f"v-{x['key']}", f"{x['name']}, {x['role'].title()}", width="49%", href=x["url"]) for x in v[i:i + 2])))
    out.append(P(pic("sec-builds", "02 Selected builds", width="100%")))
    pr = d["projects"]
    for i in range(0, len(pr), 2):
        out.append(P("\n  ".join(pic(f"p-{x['repo'].lower()}", x["title"], width="49%",
                                      href=(f"https://{x['live']}" if x["live"] else f"{REPO_RAW}/{x['repo']}")) for x in pr[i:i + 2])))
    out.append(P(pic("sec-arsenal", "03 Arsenal", width="100%")))
    out.append(P(pic("stack", "Tech stack: React, Next.js, TypeScript, Node.js, Flutter, Python, MongoDB, Claude, Docker, Arduino and more", width="100%")))
    out.append(P(pic("sec-telemetry", "04 Telemetry", width="100%")))
    out.append(P(pic("telemetry", "Live GitHub telemetry, refreshed daily", width="100%")))
    out.append(P(pic("sec-trajectory", "05 Trajectory", width="100%")))
    out.append(P(pic("timeline", "Milestones timeline", width="100%")))
    out.append("<br/>\n")
    out.append(P(pic("footer", "Let's engineer something elite.", width="100%", href="mailto:yousefmahmoudsaber@gmail.com")))
    out.append(P('<a href="https://youssefalsherief.tech/"><b>youssefalsherief.tech</b></a> &nbsp;·&nbsp; '
                 '<a href="mailto:yousefmahmoudsaber@gmail.com"><b>yousefmahmoudsaber@gmail.com</b></a>'))
    out.append(P(pic("s-buymeacoffee", "Buy me a coffee", height="34", href="https://buymeacoffee.com/yousefsabeb") + "\n  "
                 + pic("s-paypal", "PayPal", height="34", href="https://paypal.me/yousefMahmoud19")))
    out += ["<br/>", "", "<details>", "<summary><b>How this profile is built</b></summary>", "", "<br/>", "",
            "No third-party widgets and no hotlinked stat cards. Every visual above is a hand-built SVG:", "",
            "- **`scripts/build.py`** renders each card in dark and light themes from `data/profile.json`, animated with CSS and SMIL, with subset-embedded fonts (Space Grotesk, JetBrains Mono) so it looks identical on every device.",
            "- **Live telemetry** comes from the GitHub GraphQL API and is re-rendered every day by **GitHub Actions** (`.github/workflows/profile.yml`).",
            "- `<picture>` with `prefers-color-scheme` switches between the dark and light sets automatically.", "", "</details>", ""]
    (ROOT / "README.md").write_text("\n".join(out), encoding="utf-8")


# --------------------------------------------------------------------------- main
def main():
    mode = "offline" if "--offline" in sys.argv else ("mock" if "--mock" in sys.argv else "live")
    st = load_stats(mode)
    pills_w = {}
    for theme, c in THEMES.items():
        o = OUT / theme
        o.mkdir(parents=True, exist_ok=True)
        files = {
            "hero": hero(c, theme), "whoami": terminal(c, theme), "stack": stack(c, theme),
            "telemetry": telemetry(c, theme, st), "timeline": timeline(c, theme), "footer": footer(c, theme),
            "sec-ventures": section(c, theme, "01", "VENTURES", "COMPANIES I BUILD AND RUN"),
            "sec-builds": section(c, theme, "02", "SELECTED BUILDS", "SHIPPED · OPEN SOURCE"),
            "sec-arsenal": section(c, theme, "03", "ARSENAL", "TOOLS I SHIP WITH"),
            "sec-telemetry": section(c, theme, "04", "TELEMETRY", "LIVE FROM GITHUB"),
            "sec-trajectory": section(c, theme, "05", "TRAJECTORY", "MILESTONES SO FAR"),
        }
        for i, v in enumerate(DATA["ventures"]):
            files[f"v-{v['key']}"] = venture(c, theme, v, i)
        for i, p in enumerate(DATA["projects"]):
            files[f"p-{p['repo'].lower()}"] = project(c, theme, p, i)
        for key, label, _ in DATA["socials"] + [["buymeacoffee", "Buy me a coffee", ""], ["paypal", "PayPal", ""]]:
            files[f"s-{key}"], pills_w[key] = pill(c, theme, key, label)
        for name, svg in files.items():
            (o / f"{name}.svg").write_text(svg, encoding="utf-8")
    readme(pills_w)
    print(f"built {len(files)*2} svgs · mode={mode}")


if __name__ == "__main__":
    main()
