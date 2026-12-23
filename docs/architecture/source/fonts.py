"""
fonts.py - TrueType copies of Inter for rendering.

Chromium embeds CFF-flavoured OpenType fonts in PDFs as Type 3 fonts, which some
print workflows reject. Converting Inter's outlines to quadratic TrueType (glyf)
makes Chromium embed proper TrueType fonts instead. Output is cached in ./fonts.
Inter is licensed under the SIL Open Font License 1.1.
"""
from pathlib import Path

from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont, newTable

from diagram import FONT_DIR, FONT_FILES

HERE = Path(__file__).resolve().parent
TTF_DIR = HERE / "fonts"


def _otf_to_ttf(src: Path, dst: Path, max_err: float = 1.0) -> None:
    font = TTFont(src)
    order = font.getGlyphOrder()
    gs = font.getGlyphSet()
    glyphs = {}
    for name in gs.keys():
        tt = TTGlyphPen(gs)
        gs[name].draw(Cu2QuPen(tt, max_err, reverse_direction=True))
        glyphs[name] = tt.glyph()
    font["loca"] = newTable("loca")
    glyf = font["glyf"] = newTable("glyf")
    glyf.glyphOrder = order
    glyf.glyphs = glyphs
    del font["CFF "]
    for t in ("VORG",):
        if t in font:
            del font[t]
    glyf.compile(font)
    hmtx = font["hmtx"]
    for name, g in glyf.glyphs.items():
        adv, _ = hmtx[name]
        hmtx[name] = (adv, getattr(g, "xMin", 0))
    maxp = font["maxp"] = newTable("maxp")
    maxp.tableVersion = 0x00010000
    for attr in ("maxZones", "maxTwilightPoints", "maxStorage", "maxFunctionDefs", "maxInstructionDefs",
                 "maxStackElements", "maxSizeOfInstructions", "maxComponentElements"):
        setattr(maxp, attr, 0)
    maxp.maxZones = 1
    post = font["post"]
    post.formatType = 2.0
    post.extraNames = []
    post.mapping = {}
    post.glyphOrder = order
    font.sfntVersion = "\000\001\000\000"
    font.save(dst)


def ttf_paths() -> dict:
    TTF_DIR.mkdir(exist_ok=True)
    out = {}
    for weight, fname in FONT_FILES.items():
        dst = TTF_DIR / fname.replace(".otf", ".ttf")
        if not dst.exists():
            _otf_to_ttf(FONT_DIR / fname, dst)
        out[weight] = dst
    return out


if __name__ == "__main__":
    for w, p in ttf_paths().items():
        print(w, p, p.stat().st_size)
