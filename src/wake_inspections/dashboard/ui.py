"""ClearPlate's look inside Streamlit: one stylesheet and small HTML builders.

Every piece of text that comes from a bundle goes through ``escape`` before it reaches HTML. Builders return HTML
strings for ``st.html``; charts stay in Altair so they keep their tooltips.
"""

from __future__ import annotations

from html import escape
from urllib.parse import quote

INK = "#14201F"
INK_2 = "#4A5655"
MUTED = "#5B6766"
LINE = "#E1E6E4"
SOFT = "#EEF1EF"
PAGE = "#F4F6F5"
TEAL = "#00897D"
TEAL_DARK = "#005C55"
TEAL_LIGHT = "#9ED6CE"
AMBER = "#E0731C"
AMBER_DARK = "#A84A06"
AMBER_LIGHT = "#F2B587"
SIDEBAR = "#0E1917"
GREY = "#AAB5B2"
# Wake County publishes its data under CC BY 4.0, which asks for credit, a link to the licence and a note of any
# changes wherever the data is shown (docs/problems/P-023-the-dashboard-did-not-credit-the-county.md).
SOURCE_URL = "https://data-wake.opendata.arcgis.com/"
LICENCE_URL = "https://creativecommons.org/licenses/by/4.0/"
# Sequential ramp for a share below 96 (light to dark), with the ink that reads on each step.
RAMP = [
    (0.08, "#FCE8D6", INK),
    (0.14, "#F7C9A1", INK),
    (0.20, "#F0A465", INK),
    (0.25, "#DE7A2E", INK),
    (9.99, "#B65A14", "#FFFFFF"),
]

ICONS = {
    "check": '<path d="m5 12.5 4.5 4.5L19 7.5"></path>',
    "check-circle": '<circle cx="12" cy="12" r="9"></circle><path d="m8.5 12 2.5 2.5 4.5-5"></path>',
    "info": '<circle cx="12" cy="12" r="9"></circle><path d="M12 11v5M12 8h.01"></path>',
    "clock": '<circle cx="12" cy="12" r="9"></circle><path d="M12 7v5l3 2"></path>',
    "alert": '<circle cx="12" cy="12" r="9"></circle><path d="M12 7.5v5.5M12 16.5h.01"></path>',
    "lock": '<rect x="5" y="11" width="14" height="9" rx="2"></rect><path d="M8 11V8a4 4 0 0 1 8 0v3"></path>',
    "arrow": '<path d="M5 12h14M13 6l6 6-6 6"></path>',
    "flask": '<path d="M9 3h6M10 3v6L4.5 18.5A2 2 0 0 0 6.2 21.5h11.6a2 2 0 0 0 1.7-3L14 9V3"></path>',
}

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;500&family=Space+Grotesk:wght@500;600;700&display=swap');
.stApp {{ background: {PAGE}; color: {INK}; font-family: Inter, system-ui, -apple-system, sans-serif; }}
header[data-testid="stHeader"] {{ background: transparent; }}
[data-testid="stMainBlockContainer"], .block-container {{ max-width: 1240px; padding-top: 2.2rem; padding-bottom: 3rem; }}
section[data-testid="stSidebar"] {{ background: {SIDEBAR}; }}
section[data-testid="stSidebar"] p, section[data-testid="stSidebar"] span {{ color: #B4C3BF; }}
section[data-testid="stSidebar"] [data-testid="stRadioGroup"] {{ gap: 4px; width: 100%; }}
section[data-testid="stSidebar"] [data-testid="stRadioGroup"] > div {{ width: 100%; }}
section[data-testid="stSidebar"] [data-testid="stRadioOption"] {{ width: 100%; min-height: 44px; padding: 0 12px;
  margin: 0; border-radius: 10px; display: flex; align-items: center; box-sizing: border-box; cursor: pointer; }}
section[data-testid="stSidebar"] [data-testid="stRadioOption"] > div > div:not([data-testid="stMarkdownContainer"])
  {{ display: none; }}
section[data-testid="stSidebar"] [data-testid="stRadioOption"]:hover {{ background: #17241F; }}
section[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] {{ background: #1C2C28; }}
section[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] p,
section[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] span {{ color: #FFFFFF; }}
section[data-testid="stSidebar"] [data-testid="stRadioOption"] p {{ font-size: 14px; font-weight: 500;
  display: flex; align-items: center; gap: 10px; }}
section[data-testid="stSidebar"] [data-testid="stRadioOption"] p span[role="img"] {{ font-size: 19px; }}
[class*="st-key-card"] {{ background: #FFFFFF; border: 1px solid {LINE}; border-radius: 16px; padding: 22px 24px; }}
[class*="st-key-dark"] {{ background: {SIDEBAR}; border-radius: 20px; padding: 30px 34px; }}
.cp-num {{ font-variant-numeric: tabular-nums; }}
.cp-mono {{ font-family: 'JetBrains Mono', ui-monospace, monospace; }}
.cp-hatch {{ background: repeating-linear-gradient(135deg, {SOFT} 0 4px, #C9D2CF 4px 6px); }}
.cp-display {{ font-family: 'Space Grotesk', system-ui, sans-serif; letter-spacing: -0.02em; }}
.cp-table {{ width: 100%; border-collapse: separate; border-spacing: 0; font-size: 14px; color: {INK}; }}
.cp-table th {{ font-weight: 500; color: {MUTED}; text-align: left; font-size: 12px; letter-spacing: .04em;
  text-transform: uppercase; padding: 0 0 10px; border-bottom: 1px solid {LINE}; }}
.cp-table td {{ padding: 12px 0; border-bottom: 1px solid {SOFT}; vertical-align: middle; }}
.cp-table tr:last-child td {{ border-bottom: 0; }}
.cp-tile {{ padding: clamp(7px, 1.8cqw, 10px) clamp(7px, 1.9cqw, 11px); }}
.cp-tile-name {{ font-size: clamp(9.5px, 2.1cqw, 11.5px); overflow-wrap: anywhere; }}
.cp-tile-figure {{ font-size: clamp(12px, calc(5.6cqw - 7px), 22px); white-space: nowrap; }}
.cp-tile-note {{ font-size: clamp(9.5px, 2.1cqw, 12px); }}
.cp-table th + th, .cp-table td + td {{ padding-left: 16px; }}
</style>
"""


def svg_image(svg: str, size: int, alt: str = "") -> str:
    """Streamlit's HTML sanitizer drops inline <svg>, so icons travel as data-URI images."""
    return (
        f'<img src="data:image/svg+xml;utf8,{quote(svg)}" width="{size}" height="{size}" alt="{escape(alt)}" '
        'style="flex:0 0 auto;display:block">'
    )


def icon(name: str, size: int = 16, color: str = INK, width: float = 2) -> str:
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</svg>'
    )
    return svg_image(svg, size)


LOGO = svg_image(
    '<svg xmlns="http://www.w3.org/2000/svg" width="36" height="36" viewBox="0 0 36 36"><circle cx="18" cy="18" '
    'r="16" fill="none" stroke="#5CCFBF" stroke-width="2"/><circle cx="18" cy="18" r="10.5" fill="#00897D"/>'
    '<path d="m13.6 18.3 3 3 5.9-6.3" fill="none" stroke="#FFFFFF" stroke-width="2.2" stroke-linecap="round" '
    'stroke-linejoin="round"/></svg>',
    36,
)


def sidebar_brand() -> str:
    return (
        '<div style="display:flex;flex-direction:column;gap:6px;padding:4px 6px 18px">'
        f'<div style="display:flex;align-items:center;gap:12px">{LOGO}'
        '<span class="cp-display" style="font-weight:600;font-size:21px;color:#FFFFFF;letter-spacing:-0.01em">'
        "ClearPlate</span></div>"
        '<span style="font-size:12px;color:#8FA19C;padding-left:48px">Wake County, NC</span>'
        '<span style="font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:#7E918C;'
        'padding:22px 6px 0">Explore</span></div>'
    )


def link(url: str, text: str, color: str) -> str:
    return (
        f'<a href="{escape(url)}" target="_blank" rel="noopener" style="color:{color};text-decoration:underline;'
        f'text-underline-offset:2px">{escape(text)}</a>'
    )


def sidebar_footer(corroborated: int, sources: int, public_id: str, received: str, credit: bool) -> str:
    dot = "#3CC7A0" if sources and corroborated == sources else "#F0A465"
    source = (
        f'<span style="color:#8FA19C">Data: {link(SOURCE_URL, "Wake County Open Data", "#C8D3D0")}</span>'
        f'<span style="color:#8FA19C">Licence: {link(LICENCE_URL, "CC BY 4.0", "#C8D3D0")}</span>'
        if credit
        else ""
    )
    return (
        '<div style="border-top:1px solid #23332F;margin-top:28px;padding:18px 6px 0;display:flex;'
        'flex-direction:column;gap:10px;font-size:12px;line-height:1.5">'
        f'<span style="display:flex;align-items:center;gap:8px;color:#E2EAE7;font-weight:500">'
        f'<span style="width:8px;height:8px;border-radius:50%;background:{dot}"></span>'
        f"{corroborated} of {sources} sources corroborated</span>"
        f'<span style="color:#8FA19C">Public release <span class="cp-mono" style="color:#C8D3D0">'
        f"{escape(public_id[:8])}</span></span>"
        f'<span style="color:#8FA19C">Data received {escape(received)}</span>{source}</div>'
    )


def credit_note() -> str:
    """The source, its licence and what was changed, for the footer of every page that shows the county's data."""
    return (
        f"Source: {link(SOURCE_URL, 'Wake County Open Data', TEAL_DARK)}, published under "
        f"{link(LICENCE_URL, 'CC BY 4.0', TEAL_DARK)}. The figures are aggregates computed from it. ClearPlate is "
        "not affiliated with or endorsed by Wake County."
    )


TONES = {
    "ok": ("#E2F3EF", "#0B5A52", "check-circle"),
    "warn": ("#FDEEE1", "#8A3D05", "alert"),
    "error": ("#FBE4E2", "#8E2219", "alert"),
    "proposed": ("#FDEEE1", "#8A3D05", "info"),
    "neutral": ("#E9EDEB", "#34413F", "clock"),
    "synthetic": ("#E9EDEB", "#34413F", "flask"),
}


def chip(text: str, tone: str = "neutral") -> str:
    background, color, glyph = TONES[tone]
    return (
        f'<span style="display:inline-flex;align-items:center;gap:8px;min-height:34px;padding:0 14px;'
        f'border-radius:999px;background:{background};color:{color};font-size:13px;font-weight:500">'
        f"{icon(glyph, 16, color)}{escape(text)}</span>"
    )


def page_header(title: str, chips: list[str]) -> str:
    return (
        '<div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-end;gap:16px">'
        '<div style="display:flex;flex-direction:column;gap:8px">'
        f'<span style="font-size:13px;font-weight:500;color:{MUTED}">Wake County, North Carolina · Food inspections'
        "</span>"
        f'<h1 class="cp-display" style="margin:0;padding:0;font-weight:600;font-size:40px;line-height:1.1;'
        f'color:{INK}">{escape(title)}</h1></div>'
        f'<div style="display:flex;flex-wrap:wrap;gap:10px">{"".join(chips)}</div></div>'
    )


def notice(text: str) -> str:
    return (
        f'<p style="margin:0;padding:14px 18px;border:1px solid {LINE};border-radius:14px;background:#FFFFFF;'
        f'font-size:13px;line-height:1.55;color:{INK_2}">{escape(text)}</p>'
    )


def kpi_row(items: list[dict]) -> str:
    tiles = []
    for item in items:
        color = AMBER_DARK if item.get("tone") == "amber" else INK
        tiles.append(
            f'<div style="background:#FFFFFF;border:1px solid {LINE};border-radius:16px;padding:20px 22px;'
            'display:flex;flex-direction:column;gap:10px">'
            f'<span style="font-size:13px;color:{MUTED}">{escape(item["label"])}</span>'
            f'<span class="cp-num cp-display" style="font-size:36px;font-weight:600;line-height:1;color:{color}">'
            f"{escape(item['value'])}</span>"
            f'<span style="font-size:13px;color:{INK_2}">{escape(item.get("note", ""))}</span></div>'
        )
    return (
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(220px,100%),1fr));gap:16px">'
        f"{''.join(tiles)}</div>"
    )


def card_title(title: str, subtitle: str = "", right: str = "") -> str:
    sub = f'<span style="font-size:13px;color:{MUTED};line-height:1.5">{escape(subtitle)}</span>' if subtitle else ""
    return (
        '<div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-start;gap:12px">'
        '<div style="display:flex;flex-direction:column;gap:4px">'
        f'<h2 class="cp-display" style="margin:0;padding:0;font-size:18px;font-weight:600;letter-spacing:-0.01em;'
        f'color:{INK}">{escape(title)}</h2>{sub}</div>{right}</div>'
    )


def legend(items: list[tuple[str, str]]) -> str:
    parts = []
    for color, text in items:
        swatch = (
            '<span class="cp-hatch" style="width:12px;height:12px;border-radius:3px"></span>'
            if color == "hatch"
            else f'<span style="width:12px;height:12px;border-radius:3px;background:{color}"></span>'
        )
        parts.append(f'<span style="display:flex;align-items:center;gap:8px">{swatch}{escape(text)}</span>')
    return f'<div style="display:flex;flex-wrap:wrap;gap:16px;font-size:12px;color:{INK_2}">{"".join(parts)}</div>'


def bar_rows(rows: list[dict], height: int = 8) -> str:
    """rows: label, figure (text), share 0-1, color, withheld, tag (small mono prefix)."""
    out = []
    for row in rows:
        tag = (
            f'<span class="cp-mono" style="flex:0 0 26px;font-size:11px;color:{MUTED}">{escape(row["tag"])}</span>'
            if row.get("tag")
            else ""
        )
        if row.get("withheld"):
            figure = f'<span style="display:flex;align-items:center;gap:6px;color:{INK_2}">{icon("lock", 14, INK_2)}Withheld</span>'
            track = f'<div class="cp-hatch" style="height:{height}px;border-radius:{height // 2}px"></div>'
        else:
            figure = f'<span class="cp-num" style="color:{INK_2};white-space:nowrap">{escape(row["figure"])}</span>'
            width = max(0.0, min(1.0, row.get("share") or 0.0)) * 100
            track = (
                f'<div style="height:{height}px;border-radius:{height // 2}px;background:{SOFT}">'
                f'<div style="width:{width:.1f}%;height:100%;border-radius:{height // 2}px;'
                f'background:{row.get("color", TEAL)}"></div></div>'
            )
        indent = "margin-left:36px;" if row.get("tag") else ""
        out.append(
            '<div style="display:flex;flex-direction:column;gap:6px">'
            '<div style="display:flex;justify-content:space-between;align-items:baseline;gap:12px;font-size:13px">'
            f'<span style="display:flex;gap:10px;align-items:baseline;font-weight:500;color:{row.get("ink", INK)}">'
            f"{tag}<span>{escape(row['label'])}</span></span>{figure}</div>"
            f'<div style="{indent}">{track}</div></div>'
        )
    return f'<div style="display:flex;flex-direction:column;gap:14px">{"".join(out)}</div>'


def small_note(text: str) -> str:
    return (
        f'<p style="margin:0;padding-top:14px;border-top:1px solid {SOFT};font-size:12px;line-height:1.55;'
        f'color:{MUTED}">{escape(text)}</p>'
    )


def dark_callout(big: str, text: str, size: int = 32) -> str:
    return (
        f'<div style="background:{SIDEBAR};color:#DDE6E3;border-radius:16px;padding:22px 24px;display:flex;'
        'flex-direction:column;gap:10px">'
        f'<span class="cp-num cp-display" style="font-size:{size}px;font-weight:600;color:#FFFFFF;'
        f'line-height:{1 if size >= 28 else 1.25}">{escape(big)}</span>'
        f'<span style="font-size:13px;line-height:1.55">{escape(text)}</span></div>'
    )


def table(columns: list[tuple[str, str, str]], rows: list[list[str]]) -> str:
    """columns: (title, width, align). Cells are trusted HTML built by the caller from escaped text."""
    head = "".join(
        f'<th scope="col" style="width:{width};text-align:{align}">{escape(title)}</th>'
        for title, width, align in columns
    )
    body = "".join(
        "<tr>" + "".join(f'<td style="text-align:{columns[i][2]}">{cell}</td>' for i, cell in enumerate(row)) + "</tr>"
        for row in rows
    )
    return f'<table class="cp-table"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def inline_bar(share: float | None, color: str, text: str, scale: float = 1.0) -> str:
    width = 0.0 if share is None else max(0.0, min(1.0, share / scale)) * 100
    return (
        '<div style="display:flex;align-items:center;gap:12px">'
        f'<div style="flex:1 1 auto;height:8px;border-radius:4px;background:{SOFT}">'
        f'<div style="width:{width:.1f}%;height:100%;border-radius:4px;background:{color}"></div></div>'
        f'<span class="cp-num" style="min-width:52px;text-align:right;font-weight:500;white-space:nowrap">'
        f"{escape(text)}</span></div>"
    )


def dot_scale(value: float | None, low: float, high: float, reference: float | None, text: str) -> str:
    def position(v: float) -> float:
        return max(0.0, min(1.0, (v - low) / (high - low))) * 100

    tick = (
        f'<div style="position:absolute;left:{position(reference):.1f}%;top:0;width:2px;height:12px;'
        'background:#8A9693"></div>'
        if reference is not None
        else ""
    )
    dot = (
        f'<div style="position:absolute;left:{position(value):.1f}%;top:1px;width:10px;height:10px;margin-left:-5px;'
        f'border-radius:50%;background:{TEAL};box-shadow:0 0 0 2px #FFFFFF"></div>'
        if value is not None
        else ""
    )
    return (
        '<div style="display:flex;align-items:center;gap:12px"><div style="position:relative;flex:1 1 auto;'
        f'height:12px"><div style="position:absolute;left:0;right:0;top:5px;height:2px;background:#E6EAE8"></div>'
        f'{tick}{dot}</div><span class="cp-num" style="width:44px;text-align:right;font-weight:500">'
        f"{escape(text)}</span></div>"
    )


def ramp(share: float) -> tuple[str, str]:
    for limit, fill, ink in RAMP:
        if share < limit:
            return fill, ink
    return RAMP[-1][1], RAMP[-1][2]


def ramp_legend() -> str:
    steps = "".join(f'<span style="flex:1;background:{fill}"></span>' for _, fill, _ in RAMP)
    return (
        '<div style="display:flex;flex-direction:column;gap:6px;min-width:200px">'
        f'<div style="display:flex;height:10px;border-radius:5px;overflow:hidden">{steps}</div>'
        f'<div class="cp-num" style="display:flex;justify-content:space-between;font-size:11px;color:{MUTED}">'
        "<span>0%</span><span>8%</span><span>14%</span><span>20%</span><span>25%+</span></div></div>"
    )


def tile_map(tiles: list[dict], columns: int = 6, rows: int = 4) -> str:
    """tiles: name, row, col, share (None when withheld), selected."""
    out = []
    for tile in tiles:
        ring = "box-shadow:0 0 0 3px #FFFFFF,0 0 0 5px #14201F;" if tile.get("selected") else ""
        if tile.get("share") is None:
            style = f"color:{INK};"
            classes = "cp-tile cp-hatch"
            figure = (
                '<span class="cp-tile-note" style="display:flex;align-items:center;gap:4px;font-weight:600">'
                f"{icon('lock', 13)}Withheld</span>"
            )
        else:
            fill, ink = ramp(tile["share"])
            style = f"background:{fill};color:{ink};"
            classes = "cp-tile"
            figure = (
                '<span class="cp-num cp-display cp-tile-figure" style="font-weight:600;line-height:1">'
                f"{tile['share'] * 100:.1f}%</span>"
            )
        out.append(
            f'<div class="{classes}" style="grid-column:{tile["col"]};grid-row:{tile["row"]};{style}{ring}'
            "display:flex;flex-direction:column;justify-content:space-between;border-radius:14px;min-width:0;"
            'overflow:hidden">'
            f'<span class="cp-tile-name" style="font-weight:600;line-height:1.2">{escape(tile["name"])}</span>'
            f"{figure}</div>"
        )
    # The tiles scale with the map's width (container query units), so the figures fit a narrow window too.
    return (
        '<div style="container-type:inline-size"><div style="display:grid;'
        f"grid-template-columns:repeat({columns},minmax(0,1fr));grid-template-rows:repeat({rows},"
        f'clamp(64px,15cqw,88px));gap:clamp(6px,1.6cqw,10px)">{"".join(out)}</div></div>'
    )


def source_cards(cards: list[dict]) -> str:
    out = []
    for card in cards:
        badge_bg, badge_ink, label = (
            ("#E2F3EF", "#0B5A52", "Corroborated")
            if card["level"] == "CORROBORATED"
            else ("#FDEEE1", "#8A3D05", "Structural checks only")
        )
        details = "".join(
            '<div style="display:flex;flex-direction:column;gap:2px">'
            f'<span style="color:{MUTED}">{escape(name)}</span>'
            f'<span class="cp-num" style="font-weight:600;font-size:13px">{escape(value)}</span></div>'
            for name, value in card["details"]
        )
        out.append(
            f'<div style="background:#FFFFFF;border:1px solid {LINE};border-radius:16px;padding:22px 24px;'
            'display:flex;flex-direction:column;gap:16px">'
            '<div style="display:flex;justify-content:space-between;align-items:center;gap:12px">'
            f'<h2 class="cp-display" style="margin:0;padding:0;font-size:18px;font-weight:600">{escape(card["name"])}</h2>'
            f'<span style="display:inline-flex;align-items:center;gap:6px;min-height:26px;padding:0 10px;'
            f'border-radius:999px;background:{badge_bg};color:{badge_ink};font-size:12px;font-weight:600">'
            f"{icon('check', 14, badge_ink, 2.4)}{label}</span></div>"
            f'<span class="cp-num cp-display" style="font-size:34px;font-weight:600;line-height:1">{escape(card["rows"])}'
            f'<span style="font-family:Inter,system-ui,sans-serif;font-size:14px;font-weight:500;color:{MUTED};'
            'letter-spacing:0"> rows accepted</span></span>'
            '<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px 16px;padding-top:14px;'
            f'border-top:1px solid {SOFT};font-size:12px;line-height:1.5">{details}</div></div>'
        )
    return (
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(300px,100%),1fr));gap:16px">'
        f"{''.join(out)}</div>"
    )


def lineage(steps: list[tuple[str, str, str]]) -> str:
    arrow = f'<div aria-hidden="true" style="flex:0 0 24px;display:flex;align-items:center;justify-content:center;color:#8A9693">{icon("arrow", 20, "#8A9693")}</div>'
    boxes = []
    for index, (kicker, title, detail) in enumerate(steps):
        last = index == len(steps) - 1
        style = f"background:{SIDEBAR};color:#DDE6E3;" if last else f"border:1px solid {LINE};background:#FFFFFF;"
        boxes.append(
            f'<div style="flex:1 1 160px;min-width:0;{style}border-radius:14px;padding:14px 16px;display:flex;'
            'flex-direction:column;gap:6px">'
            f'<span style="font-size:12px;color:{"#8FA19C" if last else MUTED}">{escape(kicker)}</span>'
            f'<span style="font-size:14px;font-weight:600;color:{"#FFFFFF" if last else INK}">{title}</span>'
            f'<span style="font-size:12px;color:{"#DDE6E3" if last else INK_2}">{escape(detail)}</span></div>'
        )
    return f'<div style="display:flex;flex-wrap:wrap;align-items:stretch;gap:10px">{arrow.join(boxes)}</div>'


def checklist(items: list[tuple[bool, str]]) -> str:
    rows = "".join(
        '<div style="display:flex;gap:10px;align-items:flex-start">'
        + (icon("check", 18, TEAL, 2.4) if ok else icon("alert", 18, "#C2570C", 2.2))
        + f'<span class="cp-num">{escape(text)}</span></div>'
        for ok, text in items
    )
    return f'<div style="display:flex;flex-direction:column;gap:12px;font-size:14px;color:{INK}">{rows}</div>'


def status_bar(counts: dict[str, int]) -> str:
    parts = [
        ("released", TEAL, "Released"),
        ("partial", TEAL_LIGHT, "Partial period"),
        ("pending", "#C9D2CF", "Pending"),
        ("no_records", "#8A9693", "No records"),
        ("suppressed", "hatch", "Withheld"),
    ]
    segments, keys = [], []
    for status, color, name in parts:
        n = counts.get(status, 0)
        if not n:
            continue
        style = "" if color == "hatch" else f"background:{color};"
        css_class = ' class="cp-hatch"' if color == "hatch" else ""
        segments.append(f'<div{css_class} style="flex:{n} 1 0;{style}"></div>')
        keys.append((color, f"{name} · {n:,}"))
    bar = (
        '<div role="img" aria-label="Published cells by status" style="display:flex;gap:2px;height:18px;'
        f'border-radius:6px;overflow:hidden">{"".join(segments)}</div>'
    )
    return f'<div style="display:flex;flex-direction:column;gap:14px">{bar}{legend(keys)}</div>'


def steps(items: list[dict]) -> str:
    """items: title, detail, state (done, next, later)."""
    out = []
    for item in items:
        if item["state"] == "done":
            badge = f'<span style="display:flex;align-items:center;gap:8px;font-size:12px;font-weight:600;color:#7FD9CB">{icon("check", 16, "#7FD9CB", 2.2)}Done</span>'
            style = "background:#17251F;"
        elif item["state"] == "next":
            badge = f'<span style="display:flex;align-items:center;gap:8px;font-size:12px;font-weight:600;color:#F6C08F">{icon("arrow", 16, "#F6C08F", 2.2)}Next</span>'
            style = "background:#24372F;box-shadow:inset 0 0 0 1px #3F6A5E;"
        else:
            badge = '<span style="font-size:12px;font-weight:600;color:#8FA19C">Later</span>'
            style = "background:#17251F;"
        out.append(
            f'<li style="display:flex;flex-direction:column;gap:8px;padding:16px;border-radius:14px;{style}">{badge}'
            f'<span style="font-size:14px;font-weight:500;color:#FFFFFF">{escape(item["title"])}</span>'
            f'<span style="font-size:12px;line-height:1.5;color:#A9B8B4">{escape(item["detail"])}</span></li>'
        )
    return (
        '<ol style="margin:0;padding:0;list-style:none;display:grid;'
        f'grid-template-columns:repeat(auto-fit,minmax(min(170px,100%),1fr));gap:12px">{"".join(out)}</ol>'
    )


def study_hero(question: str, items: list[dict]) -> str:
    return (
        '<div style="display:flex;flex-direction:column;gap:26px">'
        '<div style="display:flex;flex-direction:column;gap:12px;max-width:780px">'
        '<span style="font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:#7FD9CB;font-weight:600">'
        "The study question</span>"
        '<p class="cp-display" style="margin:0;font-size:28px;line-height:1.3;font-weight:500;color:#FFFFFF;'
        f'letter-spacing:-0.01em">{escape(question)}</p></div>{steps(items)}</div>'
    )


def timeline(segments: list[tuple[str, str, str, str, str]]) -> str:
    """segments: (title, detail, flex, background, ink); a background of 'hatch' draws the hatched texture."""
    out = []
    for title, detail, grow, background, ink in segments:
        css_class = ' class="cp-hatch"' if background == "hatch" else ""
        style = "" if background == "hatch" else f"background:{background};"
        out.append(
            f'<div{css_class} style="flex:{grow} 1 0;min-width:0;{style}border-radius:12px;padding:12px 14px;'
            'display:flex;flex-direction:column;justify-content:center;gap:4px">'
            f'<span style="font-size:13px;font-weight:600;color:{ink}">{escape(title)}</span>'
            f'<span style="font-size:12px;color:{ink};opacity:.85">{escape(detail)}</span></div>'
        )
    return f'<div style="display:flex;gap:6px;align-items:stretch;min-height:64px">{"".join(out)}</div>'


def three_notes(notes: list[tuple[str, str]]) -> str:
    items = "".join(
        f'<p style="margin:0"><strong style="color:{INK}">{escape(title)}</strong> {escape(text)}</p>'
        for title, text in notes
    )
    return (
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(220px,100%),1fr));gap:16px 28px;'
        f'font-size:13px;line-height:1.6;color:{INK_2}">{items}</div>'
    )


def footer(left: str, right: str) -> str:
    return (
        '<div style="display:flex;flex-wrap:wrap;justify-content:space-between;gap:12px;padding-top:4px;'
        f'font-size:12px;color:{MUTED}"><span>{left}</span><span>{escape(right)}</span></div>'
    )


def empty_state(title: str, text: str) -> str:
    return (
        f'<div style="background:#FFFFFF;border:1px dashed #C9D2CF;border-radius:16px;padding:36px 32px;'
        'display:flex;flex-direction:column;gap:8px;align-items:flex-start">'
        f'<span class="cp-display" style="font-size:20px;font-weight:600;color:{INK}">{escape(title)}</span>'
        f'<span style="font-size:14px;line-height:1.6;color:{INK_2};max-width:720px">{escape(text)}</span></div>'
    )
