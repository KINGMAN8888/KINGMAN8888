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
THEMES = {
    "dark": dict(
        bg="#07080F", panel="#0B0D1A", panel2="#11142A", line="#1D2145", text="#EEF0FF",
        muted="#959CC6", dim="#555B88", grid="#FFFFFF", gridop=0.05, glow=0.38,
        cyan="#22D3EE", violet="#8B5CF6", gold="#F5C451", green="#34D399", pink="#F472B6",
        red="#FF5F57", yellow="#FEBC2E", ok="#28C840",
        heat=["#13172F", "#0F3B4C", "#0B6C82", "#14A3C1", "#67E8F9"],
    ),
    "light": dict(
        bg="#FFFFFF", panel="#FBFBFE", panel2="#F1F3FA", line="#E1E4F0", text="#0A0E22",
        muted="#525A80", dim="#A0A6C2", grid="#0A0E22", gridop=0.055, glow=0.22,
        cyan="#0891B2", violet="#7C3AED", gold="#B7791F", green="#059669", pink="#DB2777",
        red="#FF5F57", yellow="#FEBC2E", ok="#28C840",
        heat=["#EEF1F8", "#BDEBF4", "#6FD3E6", "#1AA5C2", "#0B6E87"],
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


def lum(hexc: str) -> float:
    h = hexc.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def brand(hexc: str, c: dict, theme: str) -> str:
    hexc = "#" + hexc.lstrip("#")
    if theme == "dark" and lum(hexc) < 0.22:
        return c["text"]
    if theme == "light" and lum(hexc) > 0.78:
        return "#8A6D00"
    return hexc


def icon(slug, x, y, size, color):
    p = ICONS[slug]["path"]
    s = size / 24
    return f'<path transform="translate({x:.1f} {y:.1f}) scale({s:.4f})" d="{p}" fill="{color}"/>'


def grid_defs(c, pid="grid", step=32):
    return (
        f'<pattern id="{pid}" width="{step}" height="{step}" patternUnits="userSpaceOnUse">'
        f'<path d="M{step} 0H0V{step}" stroke="{c["grid"]}" stroke-opacity="{c["gridop"]}" stroke-width="1"/></pattern>'
    )


def card_bg(w, h, c, r=22, glow_color=None, gx=None, gy=0, gid="cg"):
    glow_color = glow_color or c["violet"]
    gx = w if gx is None else gx
    return (
        f'<rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="{r}" fill="{c["panel"]}" stroke="{c["line"]}"/>'
        f'<rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="{r}" fill="url(#{gid})"/>'
    ), (
        f'<radialGradient id="{gid}" cx="{gx}" cy="{gy}" r="{max(w, h)*0.75}" gradientUnits="userSpaceOnUse">'
        f'<stop offset="0" stop-color="{glow_color}" stop-opacity="{c["glow"]*0.6}"/>'
        f'<stop offset="1" stop-color="{glow_color}" stop-opacity="0"/></radialGradient>'
    )


FADEUP = "@keyframes up{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}" \
         ".up{animation:up .9s cubic-bezier(.2,.7,.2,1) both}"
FADE = "@keyframes fi{from{opacity:0}to{opacity:1}}.fi{animation:fi .9s ease both}"


# --------------------------------------------------------------------------- hero
def hero(c, theme):
    W, H = 1200, 430
    d = DATA
    defs = grid_defs(c)
    defs += (
        f'<radialGradient id="g1" cx="140" cy="40" r="520" gradientUnits="userSpaceOnUse">'
        f'<stop offset="0" stop-color="{c["cyan"]}" stop-opacity="{c["glow"]}"/><stop offset="1" stop-color="{c["cyan"]}" stop-opacity="0"/></radialGradient>'
        f'<radialGradient id="g2" cx="940" cy="400" r="560" gradientUnits="userSpaceOnUse">'
        f'<stop offset="0" stop-color="{c["violet"]}" stop-opacity="{c["glow"]}"/><stop offset="1" stop-color="{c["violet"]}" stop-opacity="0"/></radialGradient>'
        f'<linearGradient id="name" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{c["cyan"]}"/>'
        f'<stop offset=".55" stop-color="{c["violet"]}"/><stop offset="1" stop-color="{c["pink"]}"/></linearGradient>'
        f'<linearGradient id="bar" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["cyan"]}"/><stop offset="1" stop-color="{c["violet"]}"/></linearGradient>'
        f'<linearGradient id="scan" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{c["cyan"]}" stop-opacity="0"/>'
        f'<stop offset=".5" stop-color="{c["cyan"]}" stop-opacity=".35"/><stop offset="1" stop-color="{c["cyan"]}" stop-opacity="0"/></linearGradient>'
        f'<linearGradient id="fadeR" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity=".15"/>'
        f'<stop offset=".6" stop-color="#fff" stop-opacity="1"/><stop offset="1" stop-color="#fff" stop-opacity=".5"/></linearGradient>'
        f'<mask id="gm"><rect width="{W}" height="{H}" fill="url(#fadeR)"/></mask>'
        f'<clipPath id="clip"><rect width="{W}" height="{H}" rx="26"/></clipPath>'
        f'<linearGradient id="chipS" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{c["cyan"]}"/>'
        f'<stop offset="1" stop-color="{c["violet"]}"/></linearGradient>'
        f'<radialGradient id="core" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="{c["violet"]}" stop-opacity=".55"/>'
        f'<stop offset="1" stop-color="{c["violet"]}" stop-opacity="0"/></radialGradient>'
    )
    b = [f'<g clip-path="url(#clip)">',
         f'<rect width="{W}" height="{H}" fill="{c["panel"]}"/>',
         f'<rect width="{W}" height="{H}" fill="url(#g1)"/><rect width="{W}" height="{H}" fill="url(#g2)"/>',
         f'<rect width="{W}" height="{H}" fill="url(#grid)" mask="url(#gm)"/>',
         f'<rect class="scan" x="620" y="-4" width="{W-620}" height="2" fill="url(#scan)"/>']

    # ---- CPU die (right) -------------------------------------------------
    cx, cy, s = 935, 215, 176
    x0, y0 = cx - s / 2, cy - s / 2
    traces = []
    rnd = random.Random(8888)
    pins = 7
    for side in range(4):
        for i in range(pins):
            t = (i + 1) / (pins + 1)
            off = (t - 0.5) * 2                      # -1 .. 1 across the edge
            l1 = 16 + rnd.randint(0, 14)
            dg = off * (26 + rnd.randint(0, 30))     # 45-degree fan-out
            if side == 0:
                px, py = x0 + s * t, y0
                pts = [(px, py), (px, py - l1), (px + dg, py - l1 - abs(dg)), (px + dg, -10)]
            elif side == 2:
                px, py = x0 + s * t, y0 + s
                pts = [(px, py), (px, py + l1), (px + dg, py + l1 + abs(dg)), (px + dg, H + 10)]
            elif side == 1:
                px, py = x0 + s, y0 + s * t
                pts = [(px, py), (px + l1, py), (px + l1 + abs(dg), py + dg), (W + 10, py + dg)]
            else:
                px, py = x0, y0 + s * t
                end = 640 + rnd.randint(0, 70)
                pts = [(px, py), (px - l1, py), (px - l1 - abs(dg), py + dg), (end, py + dg)]
            traces.append((side, pts))
    tb, tp, pads = [], [], []
    for k, (side, pts) in enumerate(traces):
        dpath = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts)
        tb.append(f'<path d="{dpath}" stroke="{c["dim"]}" stroke-opacity=".55" stroke-width="1.5" stroke-linejoin="round"/>')
        if k % 2 == 0 or side == 3:
            dur = 2.4 + (k % 5) * 0.5
            delay = -((k * 0.61) % dur)
            col = [c["cyan"], c["violet"], c["gold"]][k % 3]
            tp.append(f'<path d="{dpath}" stroke="{col}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" '
                      f'stroke-dasharray="34 640" class="pulse" style="animation-duration:{dur:.2f}s;animation-delay:{delay:.2f}s"/>')
        if side == 3:
            ex, ey = pts[-1]
            pads.append(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="4" fill="{c["panel"]}" stroke="{c["muted"]}" stroke-width="1.6"/>')
    b += ['<g>'] + tb + tp + pads + ['</g>']
    b.append(f'<circle class="breathe" cx="{cx}" cy="{cy}" r="170" fill="url(#core)"/>')
    pin_r = []
    for side in range(4):
        for i in range(pins):
            t = (i + 1) / (pins + 1)
            if side in (0, 2):
                px = x0 + s * t - 3; py = y0 - 7 if side == 0 else y0 + s - 1
                pin_r.append(f'<rect x="{px:.1f}" y="{py:.1f}" width="6" height="8" rx="1.5" fill="{c["dim"]}"/>')
            else:
                py = y0 + s * t - 3; px = x0 - 7 if side == 3 else x0 + s - 1
                pin_r.append(f'<rect x="{px:.1f}" y="{py:.1f}" width="8" height="6" rx="1.5" fill="{c["dim"]}"/>')
    b += pin_r
    b.append(f'<rect x="{x0}" y="{y0}" width="{s}" height="{s}" rx="20" fill="{c["panel2"]}" stroke="url(#chipS)" stroke-width="2"/>')
    b.append(f'<rect x="{x0+16}" y="{y0+16}" width="{s-32}" height="{s-32}" rx="12" fill="none" stroke="{c["line"]}" stroke-dasharray="3 5"/>')
    # crown
    cw, chh = 46, 26
    kx, ky = cx - cw / 2, cy - 50
    crown = (f"M{kx} {ky+chh} L{kx} {ky+6} L{kx+cw*0.25} {ky+16} L{kx+cw*0.5} {ky} "
             f"L{kx+cw*0.75} {ky+16} L{kx+cw} {ky+6} L{kx+cw} {ky+chh} Z")
    b.append(f'<path class="glint" d="{crown}" fill="{c["gold"]}"/>')
    b.append(T(cx, cy + 22, "YA", "f-sg700", 44, c["text"], "middle", 1))
    b.append(T(cx, cy + 50, "KINGMAN-8888", "f-jb700", 11, c["muted"], "middle", 2.5))

    # ---- identity (left) --------------------------------------------------
    L = 64
    b.append('<g class="up" style="animation-delay:.05s">')
    b.append(f'<circle class="blink" cx="{L+5}" cy="86" r="5" fill="{c["green"]}"/>')
    b.append(T(L + 20, 91, f"~/{d['login'].lower()}  boot --profile", "f-jb400", 15, c["muted"]))
    b.append('</g>')
    b.append('<g class="up" style="animation-delay:.18s">' + T(L - 4, 186, d["name_first"], "f-sg700", 86, c["text"], ls=-2) + '</g>')
    b.append('<g class="up" style="animation-delay:.3s">' + T(L - 4, 268, d["name_last"], "f-sg700", 86, "url(#name)", ls=-2) + '</g>')
    b.append(f'<rect class="up" style="animation-delay:.45s" x="{L}" y="302" width="4" height="28" rx="2" fill="url(#bar)"/>')
    n = len(d["roles"])
    period = 3.2 * n
    for i, r in enumerate(d["roles"]):
        b.append(f'<g class="role" style="animation-duration:{period}s;animation-delay:{0.6 + i*3.2:.1f}s">'
                 + T(L + 18, 325, r, "f-sg500", 27, c["text"]) + '</g>')
    meta = "   /   ".join(d["meta"])
    b.append('<g class="up" style="animation-delay:.6s">' + T(L, 378, meta, "f-jb400", 13, c["muted"], ls=1.6) + '</g>')
    b.append(T(W - 40, H - 28, "build: passing", "f-jb400", 11, c["dim"], "end", 1.5))
    b.append(f'<circle class="blink" cx="{W-40-tw("build: passing","JB",400,11,1.5)-12}" cy="{H-32}" r="3.5" fill="{c["green"]}"/>')
    b.append('</g>')
    b.append(f'<rect x="0.75" y="0.75" width="{W-1.5}" height="{H-1.5}" rx="26" stroke="{c["line"]}" stroke-width="1.5"/>')

    span = period
    css = FADEUP + (
        f"@keyframes scan{{from{{transform:translateY(0)}}to{{transform:translateY({H+8}px)}}}}"
        ".scan{animation:scan 7s linear infinite}"
        "@keyframes pulse{from{stroke-dashoffset:674}to{stroke-dashoffset:0}}"
        ".pulse{animation:pulse 3s linear infinite}"
        "@keyframes br{0%,100%{opacity:.55}50%{opacity:1}}.breathe{animation:br 4s ease-in-out infinite}"
        "@keyframes bl{0%,100%{opacity:1}50%{opacity:.25}}.blink{animation:bl 1.6s ease-in-out infinite}"
        "@keyframes gl{0%,100%{opacity:1}50%{opacity:.7}}.glint{animation:gl 3s ease-in-out infinite}"
        f"@keyframes role{{0%{{opacity:0;transform:translateY(16px)}}"
        f"{100*0.35/span:.2f}%{{opacity:1;transform:none}}"
        f"{100*2.85/span:.2f}%{{opacity:1;transform:none}}"
        f"{100*3.2/span:.2f}%{{opacity:0;transform:translateY(-16px)}}100%{{opacity:0}}}}"
        ".role{opacity:0;animation-name:role;animation-iteration-count:infinite;animation-timing-function:ease;animation-fill-mode:both}"
    )
    return finalize(W, H, "".join(b), css, "Youssef AlSherief: Founder & CEO of PC ELITES, Co-Founder & VP of RECA TECH", defs)


# --------------------------------------------------------------------------- whoami terminal
def terminal(c, theme):
    lines = DATA["whoami"]
    W = 1200
    top, lh = 92, 36
    H = top + lh * len(lines) + 34
    defs = (f'<clipPath id="win"><rect width="{W}" height="{H}" rx="22"/></clipPath>'
            f'<linearGradient id="tg" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{c["cyan"]}" stop-opacity=".0"/>'
            f'<stop offset=".5" stop-color="{c["cyan"]}" stop-opacity=".6"/><stop offset="1" stop-color="{c["violet"]}" stop-opacity="0"/></linearGradient>')
    bgb, bgd = card_bg(W, H, c, glow_color=c["cyan"], gx=W * 0.85, gy=0, gid="tglow")
    defs += bgd
    b = [bgb, f'<g clip-path="url(#win)">',
         f'<rect width="{W}" height="52" fill="{c["panel2"]}"/>',
         f'<rect y="51" width="{W}" height="1" fill="{c["line"]}"/>',
         f'<rect y="51" width="{W}" height="1" fill="url(#tg)"/>']
    for i, col in enumerate((c["red"], c["yellow"], c["ok"])):
        b.append(f'<circle cx="{30 + i*22}" cy="26" r="6.5" fill="{col}"/>')
    b.append(T(W / 2, 31, "kingman@elite: ~/profile — zsh", "f-jb400", 13, c["muted"], "middle", 0.5))
    b.append(T(W - 28, 31, "UTF-8  ·  80x24", "f-jb400", 11, c["dim"], "end", 1))
    t = 0.5
    size = 18
    cw = tw("M", "JB", 400, size)
    clips = []
    for i, (p, txt) in enumerate(lines):
        y = top + i * lh
        is_cmd = p == "$"
        pcol = c["green"] if is_cmd else c["violet"]
        tcol = c["text"] if is_cmd else c["muted"]
        x = 76
        full = len(txt)
        w = full * cw + 4
        per = 0.055 if is_cmd else 0.012
        dur = max(full * per, 0.2)
        vals = ";".join(f"{(k)*cw:.1f}" for k in range(full + 1))
        clips.append(
            f'<clipPath id="l{i}"><rect x="{x}" y="{y-24}" width="0" height="34">'
            f'<animate attributeName="width" values="{vals}" calcMode="discrete" begin="{t:.2f}s" dur="{dur:.2f}s" fill="freeze"/>'
            f'</rect></clipPath>')
        b.append(f'<g opacity="0"><set attributeName="opacity" to="1" begin="{t:.2f}s" fill="freeze"/>'
                 + T(44, y, p, "f-jb700", size, pcol) + '</g>')
        b.append(f'<g clip-path="url(#l{i})">' + T(x, y, txt, "f-jb700" if is_cmd else "f-jb400", size, tcol) + '</g>')
        t += dur + (0.35 if is_cmd else 0.25)
    # cursor
    ly = top + len(lines) * lh
    b.append(f'<g opacity="0"><set attributeName="opacity" to="1" begin="{t:.2f}s" fill="freeze"/>'
             + T(44, ly, "$", "f-jb700", size, c["green"])
             + f'<rect class="cur" x="76" y="{ly-17}" width="{cw:.1f}" height="22" rx="2" fill="{c["cyan"]}"/></g>')
    b.append('</g>')
    defs += "".join(clips)
    css = "@keyframes cu{0%,49%{opacity:1}50%,100%{opacity:0}}.cur{animation:cu 1.05s steps(1) infinite}"
    return finalize(W, H, "".join(b), css, "whoami: Youssef AlSherief, computer engineer, founder and full-stack builder", defs)


# --------------------------------------------------------------------------- section header
def section(c, theme, num, title, sub):
    W, H = 1200, 76
    defs = (f'<linearGradient id="ln" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{c["violet"]}"/>'
            f'<stop offset="1" stop-color="{c["cyan"]}" stop-opacity="0"/></linearGradient>'
            f'<linearGradient id="nm" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{c["cyan"]}"/>'
            f'<stop offset="1" stop-color="{c["violet"]}"/></linearGradient>')
    b = [T(4, 48, num, "f-jb700", 16, "url(#nm)", ls=1)]
    tx = 4 + tw(num, "JB", 700, 16, 1) + 18
    b.append(f'<rect x="{tx-10}" y="30" width="1.5" height="24" fill="{c["line"]}"/>')
    b.append(T(tx + 4, 50, title, "f-sg700", 30, c["text"], ls=3))
    ex = tx + 4 + tw(title, "SG", 700, 30, 3) + 24
    sw = tw(sub, "JB", 400, 12, 1.5)
    b.append(T(W - 4, 47, sub, "f-jb400", 12, c["muted"], "end", 1.5))
    lx2 = W - 4 - sw - 22
    b.append(f'<rect x="{ex}" y="41.5" width="{max(lx2-ex, 10):.1f}" height="1.5" fill="url(#ln)"/>')
    b.append(f'<circle class="mv" cx="{ex}" cy="42.25" r="3" fill="{c["cyan"]}"/>')
    css = (f"@keyframes mv{{0%{{transform:translateX(0);opacity:0}}10%{{opacity:1}}90%{{opacity:1}}"
           f"100%{{transform:translateX({max(lx2-ex,10):.0f}px);opacity:0}}}}.mv{{animation:mv 4.5s ease-in-out infinite}}")
    return finalize(W, H, "".join(b), css, f"{num} {title}: {sub}", defs)


# --------------------------------------------------------------------------- venture card
def venture(c, theme, v):
    W, H = 600, 268
    a1, a2 = v["accent"], v["accent2"]
    if theme == "light":
        a1 = {"#F5C451": "#C27C0E"}.get(a1, a1)
    bgb, bgd = card_bg(W, H, c, glow_color=a1, gx=W, gy=0, gid="vg")
    defs = bgd + (
        f'<linearGradient id="mk" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{a1}"/><stop offset="1" stop-color="{a2}"/></linearGradient>'
        f'<linearGradient id="sw" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="{W}" y2="0">'
        f'<stop offset="0" stop-color="{a1}" stop-opacity="0"/><stop offset=".5" stop-color="{a1}" stop-opacity="1"/>'
        f'<stop offset="1" stop-color="{a2}" stop-opacity="0"/>'
        f'<animateTransform attributeName="gradientTransform" type="translate" values="-{W} 0;{W} 0" dur="5s" repeatCount="indefinite"/>'
        f'</linearGradient>')
    b = [bgb,
         f'<rect x="1" y="1" width="{W-2}" height="{H-2}" rx="21.5" stroke="url(#sw)" stroke-width="1.6" opacity=".9"/>',
         f'<rect x="32" y="32" width="64" height="64" rx="16" fill="url(#mk)"/>',
         f'<rect x="32" y="32" width="64" height="32" rx="16" fill="#fff" opacity=".14"/>']
    ms = 30 if len(v["mark"]) == 1 else 24
    b.append(T(64, 64 + ms * 0.36, v["mark"], "f-sg700", ms, "#0A0E22" if lum(a1) > 0.55 else "#FFFFFF", "middle"))
    b.append(T(116, 60, v["name"], "f-sg700", 30, c["text"], ls=0.5))
    rw = tw(v["role"], "JB", 700, 11, 1.6) + 22
    b.append(f'<rect x="116" y="72" width="{rw:.1f}" height="22" rx="11" fill="{a1}" fill-opacity=".14" stroke="{a1}" stroke-opacity=".35"/>')
    b.append(T(127, 87, v["role"], "f-jb700", 11, a1, ls=1.6))
    b.append(T(32, 146, v["line1"], "f-sg500", 18, c["text"]))
    b.append(T(32, 174, v["line2"], "f-sg500", 16, c["muted"]))
    x = 32
    for tg in v["tags"]:
        w = tw(tg, "JB", 400, 11, 1.4) + 20
        b.append(f'<rect x="{x}" y="204" width="{w:.1f}" height="26" rx="8" fill="{c["panel2"]}" stroke="{c["line"]}"/>')
        b.append(T(x + 10, 221, tg, "f-jb400", 11, c["muted"], ls=1.4))
        x += w + 8
    dm = v["domain"]
    dw = tw(dm, "JB", 400, 13, 0.5)
    b.append(T(W - 52, 222, dm, "f-jb400", 13, a1, "end", 0.5))
    ax, ay = W - 40, 210
    b.append(f'<path d="M{ax} {ay+12} L{ax+12} {ay} M{ax+3} {ay} H{ax+12} V{ay+9}" stroke="{a1}" stroke-width="2" stroke-linecap="round"/>')
    css = ""
    return finalize(W, H, "".join(b), css, f"{v['name']}: {v['role'].title()}. {v['line1']}", defs)


# --------------------------------------------------------------------------- project card
LANG_COL = {"Python": "#3572A5", "MediaPipe": "#00A8E8", "Arduino": "#00979D", "MongoDB": "#47A248",
            "Express": "#9BA1C9", "React": "#61DAFB", "Node.js": "#5FA04E", "RPA": "#F5C451",
            "Desktop": "#8B5CF6", "JavaScript": "#F1E05A", "Admin": "#F472B6", "Java": "#B07219",
            "OOP": "#22D3EE", "Web": "#22D3EE", "CSS": "#663399", "Vercel": "#9BA1C9"}


def project(c, theme, p, idx):
    W, H = 600, 252
    acc = [c["cyan"], c["violet"], c["gold"], c["pink"], c["green"], c["cyan"]][idx % 6]
    bgb, bgd = card_bg(W, H, c, glow_color=acc, gx=0, gy=H, gid="pg")
    defs = bgd
    b = [bgb]
    # repo glyph
    b.append(f'<rect x="32" y="30" width="16" height="19" rx="3" stroke="{c["muted"]}" stroke-width="1.6"/>'
             f'<path d="M36 30 V49" stroke="{c["muted"]}" stroke-width="1.6"/>')
    owner = DATA["login"] + " / "
    b.append(T(60, 45, owner, "f-jb400", 13, c["muted"]))
    rx = 60 + tw(owner, "JB", 400, 13)
    b.append(T(rx, 45, p["repo"], "f-jb700", 13, c["text"]))
    b.append(T(32, 98, p["title"], "f-sg700", 30, c["text"], ls=1))
    x = W - 32
    for k, bd in enumerate(reversed(p["badges"])):
        col = c["gold"] if bd == p["badges"][0] else acc
        w = tw(bd, "JB", 700, 10.5, 1.4) + 20
        x -= w
        b.append(f'<rect x="{x:.1f}" y="77" width="{w:.1f}" height="24" rx="12" fill="{col}" fill-opacity=".13" stroke="{col}" stroke-opacity=".4"/>')
        b.append(T(x + 10, 93, bd, "f-jb700", 10.5, col, ls=1.4))
        x -= 8
    for k, ln in enumerate(p["desc"]):
        b.append(T(32, 142 + k * 26, ln, "f-sg500", 17, c["muted"]))
    b.append(f'<rect x="32" y="190" width="{W-64}" height="1" fill="{c["line"]}"/>')
    x = 32
    for s in p["stack"]:
        col = LANG_COL.get(s, c["muted"])
        b.append(f'<circle cx="{x+6}" cy="219" r="5.5" fill="{col}"/>')
        b.append(T(x + 18, 224, s, "f-jb400", 13, c["text"]))
        x += 18 + tw(s, "JB", 400, 13) + 20
    if p["live"]:
        lbl = "LIVE"
        lw = tw(lbl, "JB", 700, 12, 2)
        b.append(T(W - 32, 224, lbl, "f-jb700", 12, c["green"], "end", 2))
        b.append(f'<circle class="ping" cx="{W-32-lw-14}" cy="219.5" r="9" fill="{c["green"]}" opacity=".25"/>')
        b.append(f'<circle cx="{W-32-lw-14}" cy="219.5" r="4.5" fill="{c["green"]}"/>')
    else:
        lbl = "SOURCE"
        b.append(T(W - 32, 224, lbl, "f-jb700", 12, c["muted"], "end", 2))
    css = ("@keyframes ping{0%{transform:scale(.6);opacity:.5}100%{transform:scale(1.6);opacity:0}}"
           ".ping{transform-box:fill-box;transform-origin:center;animation:ping 1.8s ease-out infinite}")
    return finalize(W, H, "".join(b), css, f"{p['title']}: {' '.join(p['desc'])}", defs)


# --------------------------------------------------------------------------- stack
def stack(c, theme):
    W = 1200
    rows = DATA["stack"]
    names = DATA["stack_names"]
    top, gap, chip_h, line_h = 30, 8, 38, 48
    x_start, x_end = 222, W - 34
    layout = []  # per row: list of lines, each a list of (slug, name, w)
    for cat, slugs in rows:
        lines, cur, x = [], [], x_start
        for slug in slugs:
            nm = names.get(slug, ICONS[slug]["title"])
            w = 14 + 18 + 9 + tw(nm, "SG", 500, 15) + 14
            if cur and x + w > x_end:
                lines.append(cur); cur, x = [], x_start
            cur.append((slug, nm, w)); x += w + gap
        lines.append(cur)
        layout.append(lines)
    H = int(top + sum(len(l) * line_h + 16 for l in layout) + 10)
    bgb, bgd = card_bg(W, H, c, glow_color=c["violet"], gx=W, gy=H, gid="sg")
    defs = bgd + (f'<linearGradient id="sh" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
                  f'<stop offset=".5" stop-color="#fff" stop-opacity="{.06 if theme=="dark" else .5}"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    b = [bgb]
    cats = [c["cyan"], c["violet"], c["pink"], c["green"], c["gold"], c["cyan"], c["violet"]]
    n, y = 0, top
    for r, ((cat, _), lines) in enumerate(zip(rows, layout)):
        b.append(f'<rect x="36" y="{y+12}" width="3" height="16" rx="1.5" fill="{cats[r]}"/>')
        b.append(T(50, y + 25, cat, "f-jb700", 12, cats[r], ls=1.8))
        for li, line in enumerate(lines):
            x = x_start
            yy = y + li * line_h
            for slug, nm, w in line:
                col = brand(ICONS[slug]["hex"], c, theme)
                b.append(f'<g class="up" style="animation-delay:{0.15 + n*0.035:.2f}s">'
                         f'<rect x="{x:.1f}" y="{yy+1}" width="{w:.1f}" height="{chip_h}" rx="11" fill="{c["panel2"]}" stroke="{c["line"]}"/>'
                         + icon(slug, x + 14, yy + 11, 18, col)
                         + T(x + 41, yy + 25.5, nm, "f-sg500", 15, c["text"]) + '</g>')
                x += w + gap
                n += 1
        y += len(lines) * line_h + 16
        if r < len(rows) - 1:
            b.append(f'<rect x="36" y="{y-13}" width="{W-72}" height="1" fill="{c["line"]}" opacity=".6"/>')
    b.append(f'<rect class="shine" x="-300" y="0" width="300" height="{H}" fill="url(#sh)"/>')
    css = FADEUP + (f"@keyframes sh{{0%{{transform:translateX(0)}}60%,100%{{transform:translateX({W+600}px)}}}}"
                    ".shine{animation:sh 6s ease-in-out infinite}")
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
    W, H = 1200, 430
    bgb, bgd = card_bg(W, H, c, glow_color=c["cyan"], gx=W, gy=0, gid="tm")
    defs = bgd + (
        f'<linearGradient id="kp" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{c["cyan"]}"/><stop offset="1" stop-color="{c["violet"]}"/></linearGradient>'
        f'<linearGradient id="sc" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{c["cyan"]}" stop-opacity="0"/>'
        f'<stop offset="1" stop-color="{c["cyan"]}" stop-opacity=".45"/></linearGradient>')
    b = [bgb]
    b.append(f'<circle class="blink" cx="44" cy="44" r="5" fill="{c["green"]}"/>')
    b.append(T(58, 49, "LIVE TELEMETRY", "f-jb700", 13, c["text"], ls=2.5))
    upd = st.get("updated", "")
    b.append(T(W - 36, 49, f"SYNCED {upd}  ·  GITHUB GRAPHQL  ·  AUTO-REFRESH DAILY", "f-jb400", 11, c["muted"], "end", 1.4))
    days = [d for w in (st.get("calendar") or []) for d in w]
    active = sum(1 for d in days if d[1] > 0) if days else None
    kept = [l for l in st["languages"] if l[0] not in DATA["exclude_langs"]]
    ktot = sum(l[1] for l in kept) or 1
    nlangs = len([l for l in kept if l[1] * 100 / ktot >= 0.5])
    kpis = [(st["contributions"], "CONTRIBUTIONS · 1Y"), (active, "ACTIVE DAYS · 1Y"),
            (st["repos"], "PUBLIC REPOS"), (nlangs, "LANGUAGES IN CODE")]
    tw_ = (W - 72 - 3 * 16) / 4
    for i, (v, lbl) in enumerate(kpis):
        x = 36 + i * (tw_ + 16)
        b.append(f'<g class="up" style="animation-delay:{.1+i*.08:.2f}s">'
                 f'<rect x="{x:.1f}" y="74" width="{tw_:.1f}" height="104" rx="16" fill="{c["panel2"]}" stroke="{c["line"]}"/>'
                 + T(x + 22, 136, "—" if v is None else f"{v:,}", "f-sg700", 46, "url(#kp)", ls=-1)
                 + T(x + 22, 160, lbl, "f-jb400", 10.5, c["muted"], ls=1.6) + '</g>')
    # languages
    langs = [l for l in st["languages"] if l[0] not in DATA["exclude_langs"]]
    tot = sum(l[1] for l in langs) or 1
    langs = [[l[0], l[1] * 100 / tot, l[2]] for l in langs]
    top = langs[:5]
    if len(langs) > 5:
        top.append(["Other", sum(l[1] for l in langs[5:]), c["dim"]])
    lx, ly, lw = 36, 204, 420
    b.append(f'<rect x="{lx}" y="{ly}" width="{lw}" height="{H-ly-36}" rx="16" fill="{c["panel2"]}" stroke="{c["line"]}"/>')
    b.append(T(lx + 22, ly + 32, "LANGUAGES · BY CODE SIZE", "f-jb700", 11, c["muted"], ls=1.8))
    for i, (nm, pct, col) in enumerate(top[:5]):
        y = ly + 60 + i * 27
        b.append(T(lx + 22, y + 5, nm, "f-sg500", 14, c["text"]))
        b.append(T(lx + lw - 22, y + 5, f"{pct:.1f}%", "f-jb400", 12, c["muted"], "end"))
        bx, bw = lx + 140, lw - 140 - 74
        b.append(f'<rect x="{bx}" y="{y-3}" width="{bw}" height="7" rx="3.5" fill="{c["line"]}"/>')
        b.append(f'<rect x="{bx}" y="{y-3}" width="0" height="7" rx="3.5" fill="{col or c["cyan"]}">'
                 f'<animate attributeName="width" from="0" to="{max(bw*pct/100,4):.1f}" dur="1.2s" begin="{.3+i*.12:.2f}s" fill="freeze" calcMode="spline" keySplines=".2 .7 .2 1" keyTimes="0;1"/></rect>')
    # heatmap
    hx, hy = lx + lw + 20, ly
    hw, hh = W - 36 - hx, H - ly - 36
    b.append(f'<rect x="{hx}" y="{hy}" width="{hw}" height="{hh}" rx="16" fill="{c["panel2"]}" stroke="{c["line"]}"/>')
    b.append(T(hx + 22, hy + 32, "CONTRIBUTION MATRIX · LAST 12 MONTHS", "f-jb700", 11, c["muted"], ls=1.8))
    cal = st.get("calendar") or []
    weeks = 53
    gx0, gy0 = hx + 22, hy + 62
    cell = (hw - 44) / weeks
    sq = cell - 2.6
    if not cal:
        cal = [[["", 0, 0]] * 7 for _ in range(weeks)]
    cal = cal[-weeks:]
    months_done = set()
    cells = []
    for wi, wk in enumerate(cal):
        for di, (date, cnt, lv) in enumerate(wk):
            x = gx0 + wi * cell
            y = gy0 + di * cell
            cells.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{sq:.1f}" height="{sq:.1f}" rx="2.2" fill="{c["heat"][lv]}"/>')
        if wk and wk[0][0]:
            m = wk[0][0][:7]
            dd = int(wk[0][0][8:10])
            if m not in months_done and dd <= 7 and wi < weeks - 2:
                months_done.add(m)
                mn = dt.date.fromisoformat(wk[0][0]).strftime("%b").upper()
                b.append(T(gx0 + wi * cell, gy0 - 10, mn, "f-jb400", 9.5, c["dim"], ls=1))
    b += cells
    gh = 7 * cell
    b.append(f'<rect class="sweep" x="{gx0-60}" y="{gy0-4}" width="60" height="{gh+6:.1f}" fill="url(#sc)" rx="3"/>')
    ly2 = gy0 + gh + 30
    b.append(T(gx0, ly2, f"{st['contributions']:,} contributions in the last year", "f-sg500", 14, c["text"]))
    lgx = hx + hw - 22
    b.append(T(lgx, ly2, "MORE", "f-jb400", 10, c["dim"], "end", 1.2))
    lgx -= tw("MORE", "JB", 400, 10, 1.2) + 8
    for lv in range(4, -1, -1):
        lgx -= 12
        b.append(f'<rect x="{lgx:.1f}" y="{ly2-10}" width="10" height="10" rx="2" fill="{c["heat"][lv]}"/>')
        lgx -= 3
    b.append(T(lgx - 6, ly2, "LESS", "f-jb400", 10, c["dim"], "end", 1.2))
    css = FADEUP + (
        "@keyframes bl{0%,100%{opacity:1}50%{opacity:.25}}.blink{animation:bl 1.6s ease-in-out infinite}"
        f"@keyframes sw{{0%{{transform:translateX(0);opacity:0}}8%{{opacity:1}}92%{{opacity:1}}100%{{transform:translateX({hw-44+60:.0f}px);opacity:0}}}}"
        ".sweep{animation:sw 5.5s cubic-bezier(.5,0,.5,1) infinite}")
    return finalize(W, H, "".join(b), css, f"Live GitHub telemetry: {st['contributions']} contributions in the last year", defs)


# --------------------------------------------------------------------------- timeline
def timeline(c, theme):
    W, H = 1200, 340
    ev = DATA["timeline"]
    n = len(ev)
    x0, x1, ty = 90, W - 90, 170
    bgb, bgd = card_bg(W, H, c, glow_color=c["violet"], gx=W / 2, gy=H, gid="tlg")
    defs = bgd + (f'<linearGradient id="tr" x1="{x0}" y1="0" x2="{x1}" y2="0" gradientUnits="userSpaceOnUse">'
                  f'<stop offset="0" stop-color="{c["cyan"]}"/><stop offset=".6" stop-color="{c["violet"]}"/><stop offset="1" stop-color="{c["pink"]}"/></linearGradient>')
    L = x1 - x0
    b = [bgb, f'<rect x="{x0}" y="{ty-1}" width="{L}" height="2" fill="{c["line"]}"/>',
         f'<path d="M{x0} {ty} H{x1}" stroke="url(#tr)" stroke-width="3" stroke-linecap="round" stroke-dasharray="{L}" stroke-dashoffset="{L}">'
         f'<animate attributeName="stroke-dashoffset" from="{L}" to="0" dur="2.6s" begin=".2s" fill="freeze" calcMode="spline" keySplines=".3 0 .2 1" keyTimes="0;1"/></path>',
         f'<path d="M{x1+6} {ty-6} L{x1+14} {ty} L{x1+6} {ty+6}" stroke="{c["pink"]}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>']
    cols = [c["cyan"], c["cyan"], c["gold"], c["violet"], c["green"], c["green"], c["pink"], c["violet"]]
    for i, (date, title, sub) in enumerate(ev):
        x = x0 + L * i / (n - 1)
        col = cols[i % len(cols)]
        dl = .2 + 2.6 * i / (n - 1)
        up = i % 2 == 0
        b.append(f'<g class="up" style="animation-delay:{dl:.2f}s">')
        b.append(f'<line x1="{x}" y1="{ty}" x2="{x}" y2="{ty-34 if up else ty+34}" stroke="{col}" stroke-opacity=".5" stroke-dasharray="2 3"/>')
        b.append(f'<circle cx="{x}" cy="{ty}" r="13" fill="{col}" opacity=".15"/>')
        b.append(f'<circle cx="{x}" cy="{ty}" r="6.5" fill="{c["panel"]}" stroke="{col}" stroke-width="3"/>')
        if up:
            b.append(T(x, ty - 104, date, "f-jb700", 11.5, col, "middle", 1.6))
            b.append(T(x, ty - 78, title, "f-sg700", 18, c["text"], "middle"))
            b.append(T(x, ty - 55, sub, "f-sg500", 13, c["muted"], "middle"))
        else:
            b.append(T(x, ty + 64, date, "f-jb700", 11.5, col, "middle", 1.6))
            b.append(T(x, ty + 90, title, "f-sg700", 18, c["text"], "middle"))
            b.append(T(x, ty + 113, sub, "f-sg500", 13, c["muted"], "middle"))
        b.append('</g>')
    b.append(T(W - 36, H - 22, "TO BE CONTINUED", "f-jb400", 10.5, c["dim"], "end", 2.2))
    css = FADEUP
    return finalize(W, H, "".join(b), css, "Milestones: " + "; ".join(f"{d} {t} {s}" for d, t, s in ev), defs)


# --------------------------------------------------------------------------- pills (socials / support)
def pill(c, theme, key, label, kind="social"):
    H = 46
    tw_ = tw(label, "SG", 500, 15)
    W = int(20 + 20 + 10 + tw_ + 22)
    b = [f'<rect x=".75" y=".75" width="{W-1.5}" height="{H-1.5}" rx="{H/2-1}" fill="{c["panel"]}" stroke="{c["line"]}" stroke-width="1.5"/>']
    ix, iy = 20, 13
    if key == "portfolio":
        col = c["cyan"]
        b.append(f'<g stroke="{col}" stroke-width="1.7" fill="none"><circle cx="{ix+10}" cy="{iy+10}" r="9"/>'
                 f'<ellipse cx="{ix+10}" cy="{iy+10}" rx="4" ry="9"/><path d="M{ix+1} {iy+10} H{ix+19}"/></g>')
    elif key == "linkedin":
        col = "#0A66C2" if theme == "light" else "#3B9AFF"
        b.append(f'<rect x="{ix}" y="{iy}" width="20" height="20" rx="4.5" fill="{col}"/>')
        b.append(f'<g fill="#fff"><rect x="{ix+4}" y="{iy+8}" width="3" height="8.5" rx=".6"/><circle cx="{ix+5.5}" cy="{iy+5}" r="1.8"/>'
                 f'<path d="M{ix+9} {iy+8} h2.8 v1.3 c.6-1 1.6-1.5 2.9-1.5 2.1 0 3 1.3 3 3.6 v5.1 h-3 v-4.5 c0-1.1-.4-1.7-1.3-1.7 -1 0-1.5.7-1.5 1.8 v4.4 h-2.9z"/></g>')
    else:
        col = brand(ICONS[key]["hex"], c, theme)
        b.append(icon(key, ix, iy, 20, col))
    b.append(T(ix + 30, 28.5, label, "f-sg500", 15, c["text"]))
    return finalize(W, H, "".join(b), "", label), W


# --------------------------------------------------------------------------- footer
def footer(c, theme):
    W, H = 1200, 250
    defs = (f'<linearGradient id="wv" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{c["cyan"]}"/>'
            f'<stop offset=".5" stop-color="{c["violet"]}"/><stop offset="1" stop-color="{c["pink"]}"/></linearGradient>'
            f'<linearGradient id="hl" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{c["cyan"]}"/>'
            f'<stop offset="1" stop-color="{c["violet"]}"/></linearGradient>'
            f'<linearGradient id="fm" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
            f'<stop offset=".12" stop-color="#fff"/><stop offset=".88" stop-color="#fff"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
            f'<mask id="fmask"><rect width="{W}" height="{H}" fill="url(#fm)"/></mask>')

    def wave(amp, y, ph):
        pts = []
        for i in range(0, 2 * W + 1, 20):
            pts.append(f"{i} {y + amp*math.sin((i/W)*4*math.pi + ph):.1f}")
        return "M" + " L".join(pts) + f" L{2*W} {H} L0 {H} Z"
    b = ['<g mask="url(#fmask)">', f'<g class="w1" opacity=".18"><path d="{wave(14, 178, 0)}" fill="url(#wv)"/></g>',
         f'<g class="w2" opacity=".28"><path d="{wave(10, 196, 1.7)}" fill="url(#wv)"/></g>',
         f'<g class="w3" opacity=".9"><path d="{wave(7, 214, 3.1)}" fill="url(#wv)"/></g>', '</g>']
    b.append(T(W / 2, 74, "Let's engineer something", "f-sg700", 40, c["text"], "middle", -0.5))
    b.append(T(W / 2, 122, "elite.", "f-sg700", 40, "url(#hl)", "middle", -0.5))
    b.append(T(W / 2, 156, "OPEN TO PARTNERSHIPS · PRODUCT BUILDS · AI AUTOMATION", "f-jb400", 12, c["muted"], "middle", 2))
    css = ("@keyframes wx{from{transform:translateX(0)}to{transform:translateX(-600px)}}"
           ".w1{animation:wx 14s linear infinite}.w2{animation:wx 10s linear infinite reverse}.w3{animation:wx 7s linear infinite}")
    return finalize(W, H, "".join(b), css, "Let's engineer something elite.", defs)


# --------------------------------------------------------------------------- README
def pic(name, alt, width=None, height=None, href=None):
    wh = (f' width="{width}"' if width else "") + (f' height="{height}"' if height else "")
    p = (f'<picture><source media="(prefers-color-scheme: dark)" srcset="assets/dark/{name}.svg">'
         f'<source media="(prefers-color-scheme: light)" srcset="assets/light/{name}.svg">'
         f'<img alt="{esc(alt)}" src="assets/dark/{name}.svg"{wh}></picture>')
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
        for v in DATA["ventures"]:
            files[f"v-{v['key']}"] = venture(c, theme, v)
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
