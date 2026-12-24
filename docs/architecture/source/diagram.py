"""
diagram.py - a small layout model for architecture figures.

Adapted from the DT-DPP figure toolkit for the Public Health Inspection Intelligence Platform.

One model, several renderers:
  * render_svg()  -> publication SVG with live text (Inter), explicit arrowheads
  * dc_page()     -> positioned-element markup for a Design canvas artboard
  * to_json()     -> structured, tool-neutral description of every element

All coordinates are in typographic points (1 pt = 1/72 in): the expanded view is
860 pt wide and prints at 303 mm.
"""
from __future__ import annotations

import html
import json
import os
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path

from fontTools.ttLib import TTFont

HERE = Path(__file__).resolve().parent
# Folder holding Inter's static OTF files (Inter-Regular.otf ...). Override with the INTER_DIR
# environment variable, e.g. export INTER_DIR=~/Downloads/Inter/extras/otf on macOS
FONT_DIR = Path(os.environ.get("INTER_DIR", "/usr/share/fonts/opentype/inter"))
# The dashboard's two other typefaces, kept here as Fontsource's latin subsets (SIL OFL 1.1, see webfonts/)
WEBFONTS = HERE / "webfonts"
INTER, DISPLAY, MONO = "Inter", "Space Grotesk", "JetBrains Mono"
FONT_FILES = {
    (INTER, 400): FONT_DIR / "Inter-Regular.otf", (INTER, 500): FONT_DIR / "Inter-Medium.otf",
    (INTER, 600): FONT_DIR / "Inter-SemiBold.otf", (INTER, 700): FONT_DIR / "Inter-Bold.otf",
    (DISPLAY, 500): WEBFONTS / "space-grotesk-latin-500-normal.woff2",
    (DISPLAY, 600): WEBFONTS / "space-grotesk-latin-600-normal.woff2",
    (MONO, 400): WEBFONTS / "jetbrains-mono-latin-400-normal.woff2",
    (MONO, 500): WEBFONTS / "jetbrains-mono-latin-500-normal.woff2",
}
STACKS = {
    INTER: "Inter, 'Inter Variable', 'Segoe UI', Roboto, Helvetica, Arial, sans-serif",
    DISPLAY: "'Space Grotesk', Inter, 'Segoe UI', Roboto, sans-serif",
    MONO: "'JetBrains Mono', ui-monospace, Menlo, Consolas, monospace",
}
FONT_STACK = STACKS[INTER]
HATCH = ("#EEF1EF", "#C9D2CF")  # the dashboard's hatching for withheld and late: a light ground with darker stripes
LUCIDE_DIR = HERE / "icons"           # Lucide icons (ISC licence), vendored

# Inter vertical metrics (em units) used to place SVG baselines exactly where a
# browser puts them for the same line-height, so SVG and canvas match.
CAP_HALF = 0.3635


# --------------------------------------------------------------------------- fonts
class Metrics:
    def __init__(self) -> None:
        self.fonts = {}
        for key, path in FONT_FILES.items():
            tt = TTFont(path)
            self.fonts[key] = (tt.getBestCmap(), tt["hmtx"], tt["head"].unitsPerEm)

    def width(self, text: str, size: float, weight: int = 400, tracking: float = 0.0, family: str = INTER) -> float:
        cmap, hmtx, upm = self.fonts[(family, weight)]
        adv = 0
        for ch in text:
            g = cmap.get(ord(ch))
            if g is None:
                # the subsets cover Latin text only: a missing glyph would be drawn in another font
                if family != INTER:
                    raise ValueError(f"{family} has no glyph for {ch!r} in {text!r}: set this text in Inter")
                g = cmap.get(ord("?"))
            adv += hmtx[g][0]
        return adv / upm * size + tracking * size * len(text)


METRICS = Metrics()


# --------------------------------------------------------------------------- icons
def _lucide(name: str) -> str:
    raw = (LUCIDE_DIR / f"{name}.svg").read_text()
    body = raw[raw.index(">", raw.index("<svg")) + 1: raw.rindex("</svg>")]
    # Keep the drawing only: drop comments and any metadata, title or desc blocks that other tools add.
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    body = re.sub(r"<(metadata|title|desc)\b.*?</\1\s*>", "", body, flags=re.S)
    body = re.sub(r"\s+", " ", body).strip()
    return body.replace(" />", "/>")


_ICON_CACHE: dict[str, str] = {}


def icon_body(name: str) -> str:
    if name not in _ICON_CACHE:
        _ICON_CACHE[name] = _lucide(name)
    return _ICON_CACHE[name]


# --------------------------------------------------------------------------- model
@dataclass
class Style:
    size: float
    weight: int = 400
    color: str = "#0F172A"
    tracking: float = 0.0          # em, applied after every character (CSS semantics)
    upper: bool = False
    lh: float | None = None        # line height in pt (default 1.22 x size)
    italic: bool = False
    family: str = INTER            # INTER, DISPLAY or MONO

    @property
    def line_h(self) -> float:
        return self.lh if self.lh else round(self.size * 1.22, 2)


@dataclass
class Line:
    text: str
    style: Style

    @property
    def shown(self) -> str:
        return self.text.upper() if self.style.upper else self.text

    def width(self) -> float:
        s = self.style
        return METRICS.width(self.shown, s.size, s.weight, s.tracking, s.family)


@dataclass
class Icon:
    name: str
    size: float                     # glyph size in pt
    color: str
    badge: str | None = None        # fill of a rounded-square badge behind the glyph
    badge_size: float | None = None
    badge_stroke: str | None = None
    badge_round: bool = False


@dataclass
class El:
    id: str
    kind: str                       # band | card | label | arrow | badge | dot | icon
    x: float = 0
    y: float = 0
    w: float = 0
    h: float = 0
    group: str = ""
    title: str = ""                 # accessible name / tooltip
    # box styling
    fill: str | None = None
    stroke: str | None = None
    sw: float = 0.0
    rx: float = 0.0
    dash: tuple | None = None
    # card content
    icon: Icon | None = None
    lines: list = field(default_factory=list)
    layout: str = "top"             # top | left | none
    halign: str = "center"          # center | left | right
    valign: str = "center"          # center | top
    pad: float = 4.0
    padx: float | None = None
    gap: float = 3.0
    bg_halo: bool = False           # labels: white plate behind text
    # arrows
    pts: list = field(default_factory=list)
    head_end: bool = True
    head_start: bool = False
    # badge
    num: str = ""
    text_color: str = "#FFFFFF"


class Diagram:
    def __init__(self, name: str, width: float, height: float, title: str, desc: str):
        self.name, self.W, self.H, self.title, self.desc = name, width, height, title, desc
        self.background = "#FFFFFF"
        self.els: list[El] = []
        self.warnings: list[str] = []

    # ---- builders -------------------------------------------------------------
    def add(self, el: El) -> El:
        if any(e.id == el.id for e in self.els):
            raise ValueError(f"duplicate id {el.id}")
        self.els.append(el)
        return el

    def band(self, id, x, y, w, h, fill=None, stroke=None, sw=0.6, rx=4, dash=None, group="", title=""):
        return self.add(El(id, "band", x, y, w, h, group=group, title=title, fill=fill,
                           stroke=stroke, sw=sw, rx=rx, dash=dash))

    def card(self, id, x, y, w, h, lines, icon=None, layout="top", fill="#FFFFFF", stroke=None,
             sw=0.6, rx=4, halign="center", valign="center", pad=4.0, padx=None, gap=3.0,
             group="", title="", dash=None):
        el = self.add(El(id, "card", x, y, w, h, group=group, title=title, fill=fill, stroke=stroke,
                         sw=sw, rx=rx, icon=icon, lines=lines, layout=layout, halign=halign,
                         valign=valign, pad=pad, padx=padx, gap=gap, dash=dash))
        self._check_fit(el)
        return el

    def label(self, id, x, y, lines, w=None, halign="left", group="", halo=False, title=""):
        """x,y = top-left of the text block (or top-centre when halign == 'center')."""
        tw = max(l.width() for l in lines)
        th = sum(l.style.line_h for l in lines)
        bw = w if w is not None else tw
        bx = {"left": x, "center": x - bw / 2, "right": x - bw}[halign]
        el = self.add(El(id, "label", bx, y, bw, th, group=group, title=title, lines=lines,
                         halign=halign, layout="none", pad=0, bg_halo=halo))
        if tw > bw + 0.01:
            self.warnings.append(f"{id}: text {tw:.1f} wider than box {bw:.1f}")
        return el

    def arrow(self, id, pts, color, sw=0.8, dash=None, head_end=True, head_start=False, group="", title=""):
        return self.add(El(id, "arrow", group=group, title=title, stroke=color, sw=sw, dash=dash,
                           pts=[tuple(p) for p in pts], head_end=head_end, head_start=head_start))

    def badge(self, id, cx, cy, num, fill, r=4.4, group=""):
        return self.add(El(id, "badge", cx - r, cy - r, 2 * r, 2 * r, group=group, fill=fill, num=str(num),
                           rx=r, title=f"Flow {num}"))

    def dot(self, id, cx, cy, r, fill, group=""):
        return self.add(El(id, "dot", cx - r, cy - r, 2 * r, 2 * r, group=group, fill=fill, rx=r))

    def glyph(self, id, x, y, icon: Icon, group=""):
        s = icon.badge_size or icon.size
        return self.add(El(id, "icon", x, y, s, s, group=group, icon=icon))

    # ---- geometry helpers ------------------------------------------------------
    def _content_box(self, el: El):
        px = el.padx if el.padx is not None else el.pad
        return el.x + px, el.y + el.pad, el.w - 2 * px, el.h - 2 * el.pad

    def _check_fit(self, el: El):
        cx, cy, cw, ch = self._content_box(el)
        tw = max((l.width() for l in el.lines), default=0)
        th = sum(l.style.line_h for l in el.lines)
        isz = (el.icon.badge_size or el.icon.size) if el.icon else 0
        if el.layout == "left" and el.icon:
            cw -= isz + el.gap
        if el.layout == "top" and el.icon:
            ch -= isz + el.gap
        if tw > cw + 0.01:
            self.warnings.append(f"{el.id}: text width {tw:.1f} > {cw:.1f}")
        if th > ch + 0.01:
            self.warnings.append(f"{el.id}: text height {th:.1f} > {ch:.1f}")

    def card_layout(self, el: El):
        """Return (icon_xy or None, text_top, text_x, anchor) for a card."""
        cx, cy, cw, ch = self._content_box(el)
        th = sum(l.style.line_h for l in el.lines)
        isz = (el.icon.badge_size or el.icon.size) if el.icon else 0
        icon_xy = None
        if el.layout == "top" and el.icon:
            block = isz + (el.gap + th if el.lines else 0)
            top = cy + (ch - block) / 2 if el.valign == "center" else cy
            if el.halign == "center":
                icon_xy = (cx + cw / 2 - isz / 2, top)
            else:
                icon_xy = (cx, top)
            ttop = top + isz + el.gap
            tx = cx + cw / 2 if el.halign == "center" else cx
            return icon_xy, ttop, tx, ("middle" if el.halign == "center" else "start")
        if el.layout == "left" and el.icon:
            if el.valign == "center":
                icon_xy = (cx, cy + ch / 2 - isz / 2)
                ttop = cy + (ch - th) / 2
            else:
                icon_xy = (cx, cy)
                ttop = cy
            tx = cx + isz + el.gap
            return icon_xy, ttop, tx, "start"
        ttop = cy + (ch - th) / 2 if el.valign == "center" else cy
        if el.halign == "center":
            return None, ttop, cx + cw / 2, "middle"
        if el.halign == "right":
            return None, ttop, cx + cw, "end"
        return None, ttop, cx, "start"

    # ---- exports ---------------------------------------------------------------
    def to_json(self) -> str:
        def conv(e: El):
            d = asdict(e)
            d["lines"] = [{"text": l.text, **asdict(l.style)} for l in e.lines]
            return {k: v for k, v in d.items() if v not in (None, "", [], 0, 0.0, False) or k in ("x", "y")}
        return json.dumps({"name": self.name, "title": self.title, "description": self.desc,
                           "units": "pt (1/72 in)", "width": self.W, "height": self.H,
                           "elements": [conv(e) for e in self.els]}, indent=1)


# --------------------------------------------------------------------------- SVG
def _f(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _esc(s: str) -> str:
    return html.escape(s, quote=True)


def _arrow_head(tip, prev, sw):
    """Filled triangular head; returns (polygon points, shortened end point)."""
    (x2, y2), (x1, y1) = tip, prev
    L = 3.2 + 1.4 * sw              # head length
    hw = 1.25 + 0.75 * sw           # half width
    dx, dy = x2 - x1, y2 - y1
    d = (dx * dx + dy * dy) ** 0.5 or 1
    ux, uy = dx / d, dy / d
    bx, by = x2 - ux * L, y2 - uy * L
    px, py = -uy, ux
    poly = [(x2, y2), (bx + px * hw, by + py * hw), (bx - px * hw, by - py * hw)]
    inner = (x2 - ux * L * 0.72, y2 - uy * L * 0.72)
    return poly, inner


def _icon_svg(icon: Icon, x: float, y: float) -> str:
    out = []
    s = icon.badge_size or icon.size
    if icon.badge:
        stroke = f' stroke="{icon.badge_stroke}" stroke-width="0.5"' if icon.badge_stroke else ""
        out.append(f'<rect x="{_f(x)}" y="{_f(y)}" width="{_f(s)}" height="{_f(s)}" '
                   f'rx="{_f(s / 2 if icon.badge_round else s * 0.26)}" fill="{icon.badge}"{stroke}/>')
    gx = x + (s - icon.size) / 2
    gy = y + (s - icon.size) / 2
    k = icon.size / 24
    out.append(f'<g transform="translate({_f(gx)} {_f(gy)}) scale({k:.4f})" fill="none" '
               f'stroke="{icon.color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
               f'{icon_body(icon.name)}</g>')
    return "".join(out)


def _text_svg(lines, top, x, anchor) -> str:
    out = []
    y = top
    for ln in lines:
        s = ln.style
        base = y + s.line_h / 2 + CAP_HALF * s.size
        attrs = [f'x="{_f(x)}"', f'y="{_f(base)}"', f'font-size="{_f(s.size)}"',
                 f'font-weight="{s.weight}"', f'fill="{s.color}"']
        if anchor != "start":
            attrs.append(f'text-anchor="{anchor}"')
        if s.family != INTER:
            attrs.append(f'font-family="{_esc(STACKS[s.family])}"')
        if s.tracking:
            attrs.append(f'letter-spacing="{_f(s.tracking * s.size)}"')
        if s.italic:
            attrs.append('font-style="italic"')
        out.append(f'<text {" ".join(attrs)}>{_esc(ln.shown)}</text>')
        y += s.line_h
    return "".join(out)


def render_svg(d: Diagram, font_css: str = "", background: str | None = None) -> str:
    rank = {"band": 0, "arrow": 1, "card": 2, "dot": 3, "icon": 3, "badge": 4, "label": 5}
    W, H = d.W, d.H
    mm = 25.4 / 72
    head = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W * mm:.2f}mm" height="{H * mm:.2f}mm" '
            f'viewBox="0 0 {_f(W)} {_f(H)}" font-family="{FONT_STACK}" role="img" '
            f'aria-labelledby="t-{d.name} d-{d.name}">',
            f'<title id="t-{d.name}">{_esc(d.title)}</title>',
            f'<desc id="d-{d.name}">{_esc(d.desc)}</desc>']
    ground, stripe = HATCH
    hatch = (f'<pattern id="hatch" patternUnits="userSpaceOnUse" width="3.6" height="3.6" '
             f'patternTransform="rotate(45)"><rect width="3.6" height="3.6" fill="{ground}"/>'
             f'<rect width="1.2" height="3.6" fill="{stripe}"/></pattern>')
    head.append(f"<defs>{f'<style>{font_css}</style>' if font_css else ''}{hatch}</defs>")
    head.append(f'<rect id="background" width="{_f(W)}" height="{_f(H)}" fill="{background or d.background}"/>')
    # paint order across groups: all bands first, then arrows, then the rest
    body = []
    layered: list[tuple[int, str, str]] = []
    for e in d.els:
        layered.append((rank[e.kind], e.group or "misc", _el_svg(d, e)))
    by_layer: dict[int, dict[str, list[str]]] = {}
    for r, g, s in layered:
        by_layer.setdefault(r, {}).setdefault(g, []).append(s)
    names = {0: "boundaries", 1: "connectors", 2: "components", 3: "markers", 4: "flow-numbers", 5: "annotations"}
    for r in sorted(by_layer):
        body.append(f'<g id="{names[r]}">')
        for g, items in by_layer[r].items():
            body.append(f'<g id="{names[r]}-{g}">' + "".join(items) + "</g>")
        body.append("</g>")
    return "\n".join(head + body + ["</svg>"])


def _el_svg(d: Diagram, e: El) -> str:
    t = f"<title>{_esc(e.title)}</title>" if e.title else ""
    if e.kind == "band" or (e.kind == "card"):
        dash = f' stroke-dasharray="{" ".join(_f(v) for v in e.dash)}"' if e.dash else ""
        stroke = f' stroke="{e.stroke}" stroke-width="{_f(e.sw)}"' if e.stroke else ""
        fill = "url(#hatch)" if e.fill == "hatch" else (e.fill or "none")
        inset = e.sw / 2 if e.stroke else 0
        rect = (f'<rect x="{_f(e.x + inset)}" y="{_f(e.y + inset)}" width="{_f(e.w - 2 * inset)}" '
                f'height="{_f(e.h - 2 * inset)}" rx="{_f(e.rx)}" fill="{fill}"{stroke}{dash}/>')
        if e.kind == "band":
            return f'<g id="{e.id}">{t}{rect}</g>'
        icon_xy, ttop, tx, anchor = d.card_layout(e)
        parts = [rect]
        if e.icon and icon_xy:
            parts.append(_icon_svg(e.icon, *icon_xy))
        parts.append(_text_svg(e.lines, ttop, tx, anchor))
        return f'<g id="{e.id}">{t}{"".join(parts)}</g>'
    if e.kind == "label":
        x = {"left": e.x, "center": e.x + e.w / 2, "right": e.x + e.w}[e.halign]
        anchor = {"left": "start", "center": "middle", "right": "end"}[e.halign]
        halo = ""
        if e.bg_halo:
            halo = (f'<rect x="{_f(e.x - 1.5)}" y="{_f(e.y - 0.5)}" width="{_f(e.w + 3)}" '
                    f'height="{_f(e.h + 1)}" rx="1.5" fill="#FFFFFF"/>')
        return f'<g id="{e.id}">{t}{halo}{_text_svg(e.lines, e.y, x, anchor)}</g>'
    if e.kind == "arrow":
        pts = list(e.pts)
        heads = []
        if e.head_end:
            poly, inner = _arrow_head(pts[-1], pts[-2], e.sw)
            heads.append(poly)
            pts[-1] = inner
        if e.head_start:
            poly, inner = _arrow_head(pts[0], pts[1], e.sw)
            heads.append(poly)
            pts[0] = inner
        dash = f' stroke-dasharray="{" ".join(_f(v) for v in e.dash)}"' if e.dash else ""
        path = "M" + " L".join(f"{_f(x)} {_f(y)}" for x, y in pts)
        out = [f'<path d="{path}" fill="none" stroke="{e.stroke}" stroke-width="{_f(e.sw)}" '
               f'stroke-linejoin="round"{dash}/>']
        for poly in heads:
            out.append(f'<path d="M{_f(poly[0][0])} {_f(poly[0][1])} L{_f(poly[1][0])} {_f(poly[1][1])} '
                       f'L{_f(poly[2][0])} {_f(poly[2][1])} Z" fill="{e.stroke}"/>')
        return f'<g id="{e.id}">{t}{"".join(out)}</g>'
    if e.kind == "badge":
        r = e.w / 2
        cx, cy = e.x + r, e.y + r
        fs = 5.9
        return (f'<g id="{e.id}">{t}<circle cx="{_f(cx)}" cy="{_f(cy)}" r="{_f(r)}" fill="{e.fill}"/>'
                f'<text x="{_f(cx)}" y="{_f(cy + CAP_HALF * fs * 0.98)}" font-size="{fs}" font-weight="700" '
                f'fill="{e.text_color}" text-anchor="middle">{_esc(e.num)}</text></g>')
    if e.kind == "dot":
        r = e.w / 2
        return f'<circle id="{e.id}" cx="{_f(e.x + r)}" cy="{_f(e.y + r)}" r="{_f(r)}" fill="{e.fill}"/>'
    if e.kind == "icon":
        return f'<g id="{e.id}">{_icon_svg(e.icon, e.x, e.y)}</g>'
    raise ValueError(e.kind)


# --------------------------------------------------------------------------- Design canvas
def _px(v: float, s: float) -> int:
    return int(round(v * s))


def _css_text(st: Style, s: float, base: Style | None = None) -> str:
    """Typography for a style; with `base`, only the properties that differ from it."""
    def keep(attr):
        return base is None or getattr(st, attr) != getattr(base, attr)
    parts = []
    if keep("size") or (base is not None and st.line_h != base.line_h):
        parts.append(f"font-size: {st.size * s:.1f}px; line-height: {st.line_h * s:.1f}px")
    if keep("weight") and not (base is None and st.weight == 400):
        parts.append(f"font-weight: {st.weight}")
    if keep("color") and not (base is None and st.color == "#0F172A"):
        parts.append(f"color: {st.color}")
    if keep("tracking") and st.tracking:
        parts.append(f"letter-spacing: {st.tracking:.3f}em")
    if keep("upper") and st.upper:
        parts.append("text-transform: uppercase")
    if keep("italic") and st.italic:
        parts.append("font-style: italic")
    if keep("family") and not (base is None and st.family == INTER):
        parts.append(f"font-family: {STACKS[st.family]}")
    return "; ".join(parts)


def _base_style(lines) -> Style:
    counts = {}
    for l in lines:
        key = repr(l.style)
        counts[key] = counts.get(key, 0) + 1
    best = max(counts, key=counts.get)
    return next(l.style for l in lines if repr(l.style) == best)


def _dc_lines(lines, s, base: Style) -> str:
    """Lines -> ONE span. Lines in the container's base style are plain text; others get an inline tag."""
    chunks = []
    i = 0
    while i < len(lines):
        st = lines[i].style
        j = i
        texts = []
        while j < len(lines) and lines[j].style == st:
            texts.append(_esc(lines[j].text))
            j += 1
        joined = "<br>".join(texts)
        if st == base:
            chunks.append(joined)
        else:
            tag = "b" if st.weight >= 600 else "span"
            chunks.append(f'<{tag} style="{_css_text(st, s, base)}">{joined}</{tag}>')
        i = j
    return "<span>" + "<br>".join(chunks) + "</span>"


def _dc_icon(icon: Icon, s: float) -> str:
    size = icon.size * s
    svg = (f'<svg width="{size:.0f}" height="{size:.0f}" viewBox="0 0 24 24" fill="none" '
           f'stroke="{icon.color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
           f'aria-hidden="true" style="flex: none">{icon_body(icon.name)}</svg>')
    if not icon.badge:
        return svg
    b = (icon.badge_size or icon.size) * s
    border = f"border: {max(1, round(0.5 * s))}px solid {icon.badge_stroke}; " if icon.badge_stroke else ""
    return (f'<span style="display: inline-flex; flex: none; align-items: center; justify-content: center; '
            f'width: {b:.0f}px; height: {b:.0f}px; box-sizing: border-box; {border}border-radius: {(b / 2 if icon.badge_round else b * 0.26):.0f}px; '
            f'background: {icon.badge}">{svg}</span>')


class DCWriter:
    """Positioned-element markup that follows the Design canvas diagram rules."""

    def __init__(self, d: Diagram, scale: float, margin: int = 64):
        self.d, self.s = d, scale
        self.ox = margin
        self.oy = margin
        self.marker_n = 0
        self.W = _px(d.W, scale) + 2 * margin
        self.H = _px(d.H, scale) + 2 * margin

    def X(self, v):
        return _px(v, self.s) + self.ox

    def Y(self, v):
        return _px(v, self.s) + self.oy

    def box_style(self, e: El) -> str:
        x, y = self.X(e.x), self.Y(e.y)
        w, h = self.X(e.x + e.w) - x, self.Y(e.y + e.h) - y
        st = ["position: absolute", f"left: {x}px", f"top: {y}px", f"width: {w}px", f"height: {h}px",
              "box-sizing: border-box"]
        if e.stroke:
            bw = max(1, round(e.sw * self.s))
            st.append(f"border: {bw}px {'dashed' if e.dash else 'solid'} {e.stroke}")
        if e.fill == "hatch":
            ground, stripe = HATCH
            st.append(f"background: repeating-linear-gradient(135deg, {ground} 0 {4.8 * self.s / 2:.1f}px, "
                      f"{stripe} {4.8 * self.s / 2:.1f}px {7.2 * self.s / 2:.1f}px)")
        elif e.fill:
            st.append(f"background: {e.fill}")
        if e.rx:
            st.append(f"border-radius: {round(e.rx * self.s)}px")
        return "; ".join(st)

    def band(self, e: El) -> str:
        return f'<div style="{self.box_style(e)}"></div>'

    def card(self, e: El) -> str:
        s = self.s
        px = e.padx if e.padx is not None else e.pad
        st = [self.box_style(e), "display: flex",
              f"flex-direction: {'column' if e.layout == 'top' else 'row'}",
              f"gap: {round(e.gap * s)}px",
              f"padding: {round(e.pad * s)}px {round(px * s)}px"]
        if e.layout == "top":
            st.append(f"align-items: {'center' if e.halign == 'center' else 'flex-start'}")
            st.append(f"justify-content: {'center' if e.valign == 'center' else 'flex-start'}")
        else:
            st.append(f"align-items: {'center' if e.valign == 'center' else 'flex-start'}")
            st.append({"center": "justify-content: center", "left": "justify-content: flex-start",
                       "right": "justify-content: flex-end"}[e.halign])
        if e.halign != "left":
            st.append(f"text-align: {e.halign}")
        st.append("white-space: nowrap")
        text = ""
        if e.lines:
            base = _base_style(e.lines)
            st.append(_css_text(base, s))
            text = _dc_lines(e.lines, s, base)
        icon = _dc_icon(e.icon, s) if e.icon else ""
        return f'<div style="{"; ".join(x for x in st if x)}">{icon}{text}</div>'

    def label(self, e: El) -> str:
        s = self.s
        x, y = self.X(e.x), self.Y(e.y)
        w = self.X(e.x + e.w) - x + 2
        base = _base_style(e.lines)
        st = ["position: absolute", f"left: {x - 1}px", f"top: {y}px", f"width: {w}px", "white-space: nowrap"]
        if e.halign != "left":
            st.append(f"text-align: {e.halign}")
        st.append(_css_text(base, s))
        if e.bg_halo:
            st.append("background: #FFFFFF")
        return f'<div style="{"; ".join(x for x in st if x)}">{_dc_lines(e.lines, s, base)}</div>'

    def badge(self, e: El) -> str:
        s = self.s
        st = self.box_style(e) + (f"; display: flex; align-items: center; justify-content: center; "
                                  f"font-size: {5.9 * s:.1f}px; line-height: 1; font-weight: 700; color: {e.text_color}")
        return f'<div style="{st}">{_esc(e.num)}</div>'

    def dot(self, e: El) -> str:
        return f'<div style="{self.box_style(e)}"></div>'

    def icon(self, e: El) -> str:
        x, y = self.X(e.x), self.Y(e.y)
        b = round((e.icon.badge_size or e.icon.size) * self.s)
        return (f'<div style="position: absolute; left: {x}px; top: {y}px; width: {b}px; height: {b}px; '
                f'display: flex; align-items: center; justify-content: center">{_dc_icon(e.icon, self.s)}</div>')

    def arrow(self, e: El) -> list[str]:
        """One svg per straight segment, head on the last segment only (canvas arrow format)."""
        s = self.s
        sw = round(max(1.6, e.sw * s) * 2) / 2
        pts = [(self.X(x), self.Y(y)) for x, y in e.pts]
        out = []
        n = len(pts) - 1
        for i in range(n):
            (x1, y1), (x2, y2) = pts[i], pts[i + 1]
            end_head = e.head_end and i == n - 1
            start_head = e.head_start and i == 0
            h_end = 2 * sw if end_head else 0
            h_start = 2 * sw if start_head else 0
            style = (f"position: absolute; left: {{L}}px; top: {{T}}px; width: {{W}}px; height: {{H}}px; "
                     f"overflow: visible; fill: none; stroke: {e.stroke}; stroke-width: {sw:g}; "
                     f"stroke-linecap: round; stroke-linejoin: round")
            if e.dash:
                style += f"; stroke-dasharray: {e.dash[0] * s:.0f} {e.dash[1] * s:.0f}"
            defs, mk = "", ""
            if end_head or start_head:
                parts = []
                if end_head:
                    self.marker_n += 1
                    mid = f"dc-arrow-head-filled-{self.marker_n}"
                    parts.append(self._marker(mid, e.stroke, "auto"))
                    mk += f' marker-end="url(#{mid})"'
                if start_head:
                    self.marker_n += 1
                    mid = f"dc-arrow-head-filled-{self.marker_n}"
                    parts.append(self._marker(mid, e.stroke, "auto-start-reverse"))
                    mk += f' marker-start="url(#{mid})"'
                defs = "<defs>" + "".join(parts) + "</defs>"
            if y1 == y2:  # horizontal
                left, right = min(x1, x2), max(x1, x2)
                n_len = max(1, right - left)
                L, T, Wd, Ht = left, y1 - 4, n_len, 8
                if x2 >= x1:
                    d = f"M {h_start:g} 4 L {n_len - h_end:g} 4"
                else:
                    d = f"M {n_len - h_start:g} 4 L {h_end:g} 4"
            else:  # vertical
                top, bot = min(y1, y2), max(y1, y2)
                n_len = max(1, bot - top)
                L, T, Wd, Ht = x1 - 4, top, 8, n_len
                if y2 >= y1:
                    d = f"M 4 {h_start:g} L 4 {n_len - h_end:g}"
                else:
                    d = f"M 4 {n_len - h_start:g} L 4 {h_end:g}"
            st = style.replace("{L}", str(L)).replace("{T}", str(T)).replace("{W}", str(Wd)).replace("{H}", str(Ht))
            named = e.title and (end_head or start_head or n == 1)
            a11y = (f'role="img" aria-label="{_esc(e.title)}" ' if named else 'aria-hidden="true" ')
            out.append(f'<svg {a11y}width="{Wd}" height="{Ht}" viewBox="0 0 {Wd} {Ht}" preserveAspectRatio="none" '
                       f'style="{st}">{defs}<path d="{d}"{mk}></path></svg>')
        return out

    @staticmethod
    def _marker(mid: str, color: str, orient: str) -> str:
        return (f'<marker id="{mid}" orient="{orient}" markerWidth="5" markerHeight="5" refX="2" refY="2" '
                f'overflow="visible"><path d="M0 0 L4 2 L0 4 Z" fill="{color}" stroke="none" '
                f'style="stroke: none; fill: {color}; fill: context-stroke"/></marker>')

    def body(self) -> str:
        rank = {"band": 0, "arrow": 1, "card": 2, "dot": 3, "icon": 3, "badge": 4, "label": 5}
        out = []
        for e in sorted(self.d.els, key=lambda e: rank[e.kind]):
            if e.kind == "arrow":
                out.extend(self.arrow(e))
            else:
                out.append(getattr(self, e.kind)(e))
        return "\n".join(out)


def dc_page(d: Diagram, scale: float, page_title: str) -> tuple[str, int, int]:
    """Whole .dc.html artboard source for the Design canvas; returns (html, width_px, height_px)."""
    w = DCWriter(d, scale)
    body = w.body()
    props = json.dumps({"$preview": {"width": w.W, "height": w.H}})
    html_src = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{_esc(page_title)}</title>
<script src="./support.js"></script>
</head>
<body>
<x-dc>
<helmet>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&amp;family=JetBrains+Mono:wght@400;500&amp;family=Space+Grotesk:wght@500;600&amp;display=swap">
<style>
body{{margin:0}}
</style>
</helmet>
<div style="position: relative; width: {w.W}px; height: {w.H}px; background: {d.background}; font-family: Inter, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; color: #0F172A; overflow: hidden">
{body}
</div>
</x-dc>
<script type="text/x-dc" data-dc-script data-props='{props}'>
class Component extends DCLogic {{
renderVals() {{
return {{}};
}}
}}
</script>
</body>
</html>
"""
    return html_src, w.W, w.H
