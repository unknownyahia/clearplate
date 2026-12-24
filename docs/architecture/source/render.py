"""
render.py - turn the layout model into deliverables.

  python3 render.py preview           quick PNG previews in ./_preview
  python3 render.py all               SVG, PDF, PNG, outlined SVG, JSON into ../
  python3 render.py canvas DIR        Design canvas files (canvas.json, Main.dc.html) into DIR

Requires: Python 3.10+, fontTools, brotli, Playwright (Chromium), pikepdf, Pillow,
poppler-utils (pdftocairo).
"""
import base64
import io
import subprocess
import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

from diagram import dc_page, render_svg
from fonts import ttf_paths
import views

HERE = Path(__file__).resolve().parent
OUT = HERE.parent


def subset_font_css(svg_text: str) -> str:
    """@font-face rules with WOFF2 subsets of each typeface, so the SVG renders true in browsers."""
    import re
    import html as _html
    chars = set(_html.unescape(re.sub(r"<[^>]+>", " ", svg_text))) | set("0123456789")
    text = "".join(sorted(chars))
    rules = []
    for (family, weight), path in ttf_paths().items():
        font = TTFont(path)
        opts = subset.Options()
        opts.flavor = "woff2"
        opts.layout_features = ["kern", "liga", "calt", "tnum"]
        sub = subset.Subsetter(opts)
        sub.populate(text=text)
        sub.subset(font)
        buf = io.BytesIO()
        font.flavor = "woff2"
        font.save(buf)
        b64 = base64.b64encode(buf.getvalue()).decode()
        rules.append("@font-face{font-family:'%s';font-style:normal;font-weight:%d;"
                     "src:url(data:font/woff2;base64,%s) format('woff2');}" % (family, weight, b64))
    return "".join(rules)


def page_html(svg: str, w_pt: float, h_pt: float) -> str:
    return ("<!doctype html><html><head><meta charset='utf-8'><style>"
            "@page{size:%.3fpt %.3fpt;margin:0}html,body{margin:0;padding:0;background:#fff}"
            "svg{display:block;width:%.3fpt;height:%.3fpt}</style></head><body>%s</body></html>"
            % (w_pt, h_pt, w_pt, h_pt, svg))


def shoot(pairs, dpi=300, pdf=False):
    """pairs: list of (svg_text, w_pt, h_pt, out_path)."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception:  # no bundled Chromium: fall back to an installed Chrome
            b = p.chromium.launch(channel="chrome")
        for svg, w, h, out in pairs:
            scale = dpi / 96.0
            pg = b.new_page(viewport={"width": int(w * 96 / 72) + 1, "height": int(h * 96 / 72) + 1},
                            device_scale_factor=scale)
            pg.set_content(page_html(svg, w, h))
            pg.evaluate("document.fonts.ready")
            if pdf:
                pg.pdf(path=str(out), width=f"{w / 72:.5f}in", height=f"{h / 72:.5f}in", print_background=True,
                       margin={"top": "0", "bottom": "0", "left": "0", "right": "0"})
            else:
                pg.locator("svg").first.screenshot(path=str(out), omit_background=False)
            pg.close()
        b.close()


def crop_pdf(path: Path, w: float, h: float) -> None:
    """Chromium rounds page sizes to whole CSS pixels; trim the page to the figure exactly."""
    import pikepdf
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        for page in pdf.pages:
            x0, y0, x1, y1 = [float(v) for v in page.mediabox]
            box = pikepdf.Array([x0, y1 - h, x0 + w, y1])
            page.mediabox = box
            page.cropbox = box
        pdf.docinfo["/Title"] = "ClearPlate (Public Health Inspection Intelligence Platform): system architecture"
        pdf.docinfo["/Subject"] = "Wake County food inspection data: capture, history, research and public release"
        pdf.save(path)


def set_png_dpi(path: Path, dpi: int) -> None:
    from PIL import Image
    im = Image.open(path)
    im.save(path, dpi=(dpi, dpi), optimize=True)


def builds():
    return [("inspection-platform_architecture_expanded", views.build_expanded(header=True)),
            ("inspection-platform_architecture_expanded_slide", views.build_expanded(header=False))]


def preview(only=None):
    pv = HERE / "_preview"
    pv.mkdir(exist_ok=True)
    pairs = []
    for name, d in builds():
        if only and only not in name:
            continue
        for w in d.warnings:
            print(f"[{name}] WARN {w}")
        svg = render_svg(d)
        (pv / f"{name}.svg").write_text(svg)
        pairs.append((svg, d.W, d.H, pv / f"{name}.png"))
    shoot(pairs, dpi=220)
    print("previews:", [str(p[3]) for p in pairs])


def all_outputs():
    files = []
    for name, d in builds():
        for w in d.warnings:
            print(f"[{name}] WARN {w}")
        plain = render_svg(d)
        css = subset_font_css(plain)
        svg = render_svg(d, font_css=css)
        (OUT / "svg").mkdir(exist_ok=True)
        (OUT / "pdf").mkdir(exist_ok=True)
        (OUT / "png").mkdir(exist_ok=True)
        (OUT / "source" / "layout").mkdir(exist_ok=True, parents=True)
        svg_path = OUT / "svg" / f"{name}.svg"
        svg_path.write_text(svg)
        pdf_path = OUT / "pdf" / f"{name}.pdf"
        png_path = OUT / "png" / f"{name}_600dpi.png"
        shoot([(svg, d.W, d.H, pdf_path)], pdf=True)
        crop_pdf(pdf_path, d.W, d.H)
        shoot([(svg, d.W, d.H, png_path)], dpi=600)
        set_png_dpi(png_path, 600)
        outl = OUT / "svg" / f"{name}_outlined.svg"
        subprocess.run(["pdftocairo", "-svg", str(pdf_path), str(outl)], check=True)
        (OUT / "source" / "layout" / f"{name}.layout.json").write_text(d.to_json())
        files += [svg_path, outl, pdf_path, png_path]
    for f in files:
        print(f"{f.relative_to(OUT)}  {f.stat().st_size / 1024:.0f} KB")


def canvas(out_dir: str, scale: float = 2.0):
    """The expanded view as a Design canvas artboard; the canvas adds support.js itself."""
    import json
    from datetime import datetime, timezone
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    html_src, w, h = dc_page(views.build_expanded(header=True), scale, "Inspection platform architecture")
    (out / "Main.dc.html").write_text(html_src)
    index = {"v": 3,
             "createdOnFiles": {"v": 1, "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")},
             "title": "Inspection platform architecture", "launch": {"view": "canvas"}, "pages": [],
             "boards": {"Main.dc.html": {"x": 0, "y": 0, "w": w, "h": h, "title": "Expanded architecture"}},
             "order": ["Main.dc.html"], "notes": {}, "designSystems": []}
    (out / "canvas.json").write_text(json.dumps(index))
    print(f"{out / 'Main.dc.html'}  {w} x {h} px")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "preview"
    if cmd == "preview":
        preview(sys.argv[2] if len(sys.argv) > 2 else None)
    elif cmd == "canvas":
        canvas(sys.argv[2] if len(sys.argv) > 2 else str(HERE / "_canvas"))
    elif cmd == "all":
        all_outputs()
    else:
        sys.exit(f"unknown command {cmd!r}: use preview, all or canvas DIR")
