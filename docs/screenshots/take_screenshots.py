"""Take the README's screenshots and walkthrough of the dashboard from a workspace's public bundle.

    uv run --with playwright playwright install chromium    # once
    uv run --with playwright python docs/screenshots/take_screenshots.py --workspace ~/ClearPlate/live
    uv run --with playwright python docs/screenshots/take_screenshots.py --workspace ~/ClearPlate/live --walkthrough

Starts the dashboard on this machine only (127.0.0.1) and opens it in a headless Chromium 1440 CSS pixels wide, the
width the dashboard was designed for. Without --walkthrough it crops a picture of each page to the page's content and
writes docs/screenshots/<page>.png. With --walkthrough it tours the five pages as a visitor would, clicking, typing,
hovering and scrolling in the real dashboard, and writes docs/screenshots/walkthrough.gif: about 80 seconds, 1080
pixels wide, with a drawn pointer, a caption under the window for each step, and one palette for every frame so the
colours hold steady from page to page. It stops the dashboard when it is done.

Needs Playwright with Chromium, as the figure's render.py does. The dashboard loads its fonts from Google Fonts, so
the machine needs that site.
"""

from __future__ import annotations

import argparse
import ast
import io
import math
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from html import escape
from pathlib import Path

from PIL import Image
from playwright.sync_api import Browser, Locator, Page, sync_playwright

import wake_inspections.dashboard
from wake_inspections.dashboard import THEME, ui

APP = Path(wake_inspections.dashboard.__file__).with_name("app.py")
# the page keys and labels, read without importing app.py, which runs the app when it is imported
PAGES = next(
    ast.literal_eval(node.value)
    for node in ast.parse(APP.read_text(encoding="utf-8")).body
    if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "PAGES" for t in node.targets)
)
OUT = Path(__file__).resolve().parent
WIDTH, HEIGHT, SCALE = 1440, 3200, 1  # a tall window, so every card is drawn before the picture is cropped
MAIN = '[data-testid="stMain"]'  # the element that scrolls

WINDOW = 900  # the walkthrough's window height, as on a laptop
BAND = 64  # CSS px: the strip under the window that carries each step's caption
GIF_SCALE = 0.75  # three quarters of the window, so the text stays legible when the GIF is opened at full size
GIF_SIZE = (round(WIDTH * GIF_SCALE), round((WINDOW + BAND) * GIF_SCALE))
MOTION = 50  # milliseconds a frame shows while something moves: 20 frames a second
PARK = (1400, 540)  # CSS px: the right margin, where nothing reacts to the pointer
POINTER = (  # an arrow drawn by the browser, so its edges are smooth; the path's first point is the tip
    '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="31" viewBox="-2 -2 24 31" '
    'style="display:block;filter:drop-shadow(0 1px 1.5px rgba(0,0,0,.35))">'
    f'<path d="M0 0v22l5.5-5.2 3.9 9.1 3.7-1.6-3.9-8.9h7.6z" fill="{ui.INK}" stroke="#fff" stroke-width="1.6" '
    'stroke-linejoin="round"/></svg>'
)
TIP = 6  # px from the pointer picture's corner to the tip: 4 of padding and 2 of margin in the drawing
RING = (  # where a click lands: three of these spread and fade over three frames
    '<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" style="display:block">'
    '<circle cx="24" cy="24" r="{r}" fill="{colour}" fill-opacity="{fill}" stroke="{colour}" stroke-width="2" '
    'stroke-opacity="{line}"/></svg>'
)
RINGS = ((7, 0.35, 0.9), (13, 0.2, 0.6), (19, 0.08, 0.3))


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextmanager
def dashboard(public: Path) -> Iterator[str]:
    """The dashboard over ``public``, served on this machine only, for as long as the block runs."""
    port = free_port()
    command = [sys.executable, "-m", "streamlit", "run", str(APP), "--server.port", str(port), "--server.address",
               "127.0.0.1", "--server.headless", "true", "--browser.gatherUsageStats", "false",
               "--client.toolbarMode", "viewer", *THEME, "--", "--public", str(public)]  # fmt: skip
    server = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        url = f"http://127.0.0.1:{port}"
        for _ in range(60):
            try:
                urllib.request.urlopen(url, timeout=1)
                break
            except OSError:
                time.sleep(0.5)
        yield url
    finally:
        server.terminate()
        server.wait(timeout=10)


def screenshots(url: str, out: Path) -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=SCALE)
        for key in PAGES:
            page.goto(f"{url}/?page={key}", wait_until="networkidle")
            page.wait_for_selector('[data-testid="stMainBlockContainer"]')
            page.wait_for_timeout(5000)  # charts draw after the page settles
            bottom = page.evaluate(
                "() => document.querySelector('[data-testid=\"stMainBlockContainer\"]').getBoundingClientRect().bottom"
            )
            height = min(HEIGHT, int(bottom) + 8)
            target = out / f"{key}.png"
            page.screenshot(path=str(target), clip={"x": 0, "y": 0, "width": WIDTH, "height": height})
            print(f"{target}  {WIDTH} x {height} CSS px")
        browser.close()


def settle(page: Page) -> None:
    """Wait until the page has finished running and its charts have drawn."""
    page.wait_for_selector('[data-testid="stStatusWidget"]', state="detached", timeout=30000)
    page.wait_for_timeout(2500)


def sprite(browser: Browser, svg: str) -> Image.Image:
    """``svg`` drawn by the browser on a transparent background, with 4 px of room around it for its shadow."""
    page = browser.new_page()
    page.set_content(f'<div id="sprite" style="display:inline-block;padding:4px">{svg}</div>')
    png = page.locator("#sprite").screenshot(omit_background=True)
    page.close()
    return Image.open(io.BytesIO(png)).convert("RGBA")


def caption_strip(page: Page, step: int, text: str, title: str, left: int) -> Image.Image:
    """The strip under the window: a mark for each page, this one lit, then the caption, lined up with the content.
    The dashboard's own page draws it, so it uses the dashboard's fonts."""
    marks = "".join(
        f'<i style="width:26px;height:4px;border-radius:2px;background:{colour}"></i>'
        for colour in (
            ui.TEAL if k == step else "rgba(158,214,206,.45)" if k < step else "rgba(255,255,255,.16)"
            for k in range(1, len(PAGES) + 1)
        )
    )
    lead = f'<b style="color:{ui.TEAL_LIGHT};font-weight:600;margin-right:14px">{escape(title)}</b>' if title else ""
    html = (
        f'<div id="tour-strip" style="position:fixed;left:0;top:0;z-index:2147483647;width:{WIDTH}px;height:{BAND}px;'
        f"display:flex;align-items:center;background:{ui.SIDEBAR};color:{ui.PAGE};"
        f'font:500 18px/1.3 Inter,system-ui,sans-serif;letter-spacing:-0.005em">'
        f'<div style="width:{left}px;box-sizing:border-box;padding-left:42px;display:flex;gap:6px">{marks}</div>'
        f"<div>{lead}{escape(text)}</div></div>"
    )
    page.evaluate("html => document.body.insertAdjacentHTML('beforeend', html)", html)
    strip = page.locator("#tour-strip")
    image = Image.open(io.BytesIO(strip.screenshot())).convert("RGB")
    strip.evaluate("node => node.remove()")
    return image


Target = Locator | tuple[int, int]


class Tour:
    """A visit to the dashboard, kept as frames: the window as the browser drew it, the pointer drawn over it, and the
    caption strip under it. Every click, key and hover happens in the real page; only the pointer's path between two
    spots is drawn, over the window as it was when the pointer set off."""

    def __init__(self, page: Page, pointer: Image.Image, rings: list[Image.Image]) -> None:
        self.page, self.pointer, self.rings = page, pointer, rings
        self.x, self.y = PARK
        self.left = round(
            page.evaluate(
                "() => { const b = document.querySelector('[data-testid=\"stMainBlockContainer\"]');"
                " return b.getBoundingClientRect().left + parseFloat(getComputedStyle(b).paddingLeft); }"
            )
        )
        self.screen = Image.new("RGB", (WIDTH, WINDOW))
        self.strip = Image.new("RGB", (WIDTH, BAND))
        self.frames: list[tuple[Image.Image, int]] = []  # each frame and how long it shows, in milliseconds
        self.page.mouse.move(*PARK)

    # what the viewer sees

    def look(self) -> None:
        self.screen = Image.open(io.BytesIO(self.page.screenshot())).convert("RGB")

    def say(self, step: int, text: str, title: str = "") -> None:
        self.strip = caption_strip(self.page, step, text, title, self.left)

    def frame(self, ring: Image.Image | None = None) -> Image.Image:
        canvas = Image.new("RGB", (WIDTH, WINDOW + BAND))
        canvas.paste(self.screen, (0, 0))
        canvas.paste(self.strip, (0, WINDOW))
        if ring is not None:
            canvas.paste(ring, (self.x - ring.width // 2, self.y - ring.height // 2), ring)
        canvas.paste(self.pointer, (self.x - TIP, self.y - TIP), self.pointer)
        return canvas.resize(GIF_SIZE, Image.Resampling.LANCZOS)

    def hold(self, ms: int) -> None:
        self.frames.append((self.frame(), ms))

    def fade(self, to: Image.Image | None = None, steps: int = 3, ms: int = 70) -> None:
        """Blend from the last frame to ``to``, or to what the window shows now."""
        old, new = self.frames[-1][0], to or self.frame()
        for k in range(1, steps + 1):
            self.frames.append((Image.blend(old, new, k / (steps + 1)), ms))

    # what the visitor does

    @staticmethod
    def spot(target: Target, across: float, down: float, nudge: tuple[int, int]) -> tuple[int, int]:
        """A point a fraction ``across`` and ``down`` the target, moved by ``nudge`` CSS px."""
        if isinstance(target, tuple):
            return target
        box = target.bounding_box()
        if box is None:
            raise RuntimeError(f"{target} is not on the page")
        return round(box["x"] + box["width"] * across) + nudge[0], round(box["y"] + box["height"] * down) + nudge[1]

    def move(
        self, target: Target, across: float = 0.5, down: float = 0.5, nudge: tuple[int, int] = (0, 0), wait: int = 450
    ) -> None:
        """Glide the pointer to the target. As in a browser, hover effects end when it sets off and start when it
        arrives."""
        x, y = self.spot(target, across, down, nudge)
        self.page.mouse.move(*PARK)
        self.look()
        x0, y0 = self.x, self.y
        steps = max(4, round(min(800, 250 + 0.6 * math.hypot(x - x0, y - y0)) / MOTION))
        for i in range(1, steps + 1):
            t = i / steps
            eased = t * t * (3 - 2 * t)
            self.x, self.y = round(x0 + (x - x0) * eased), round(y0 + (y - y0) * eased)
            self.frames.append((self.frame(), MOTION))
        self.page.mouse.move(x, y, steps=4)
        self.page.wait_for_timeout(wait)
        self.look()

    def point(self, target: Locator) -> None:
        """Point at a box from its top right corner, inside its padding, so the pointer covers none of its text."""
        self.move(target, across=1, down=0, nudge=(-12, 10))

    def click(self, target: Target, then: Callable[[Page], None] = settle) -> None:
        """Click low in the target, so the pointer hangs below its label and the label stays readable."""
        self.move(target, down=0.85, wait=250)
        for ring in self.rings:
            self.frames.append((self.frame(ring), MOTION))
        self.page.mouse.click(self.x, self.y)
        then(self.page)
        self.look()

    def type(self, text: str) -> None:
        for character in text:
            self.page.keyboard.type(character)
            self.page.wait_for_timeout(150)
            self.look()
            self.frames.append((self.frame(), 140))

    def hover_chart(self, chart: Locator, across: float) -> None:
        """Point at a bar near the foot of the chart, nudging sideways until its tooltip shows."""
        box = chart.bounding_box()
        if box is None:
            raise RuntimeError(f"{chart} is not on the page")
        x, y = round(box["x"] + box["width"] * across), round(box["y"] + box["height"] - 50)
        for nudge in (0, 3, -3, 6, -6, 9, -9):
            self.move((x + nudge, y), wait=500)
            if self.page.evaluate("() => !!document.querySelector('#vg-tooltip-element.visible')"):
                return
        raise RuntimeError("no tooltip showed on the chart")

    def scroll(self, steps: int = 10) -> None:
        """Move the pointer aside, then scroll the page's content smoothly to its end."""
        self.move(PARK, wait=0)
        start, end = self.page.evaluate(
            f"() => {{ const m = document.querySelector('{MAIN}');"
            " return [m.scrollTop, m.scrollHeight - m.clientHeight]; }"
        )
        for i in range(1, steps + 1):
            t = i / steps
            eased = t * t * (3 - 2 * t)
            self.page.evaluate(
                f"y => {{ document.querySelector('{MAIN}').scrollTop = y; }}", start + (end - start) * eased
            )
            self.page.wait_for_timeout(60)
            self.look()
            self.frames.append((self.frame(), 60))

    def visit(self, key: str, step: int, text: str) -> None:
        """Open a page from the sidebar and fade to it, with its first caption."""
        label = PAGES[key].split(": ", 1)[-1]

        def arrive(page: Page) -> None:
            settle(page)
            page.evaluate(f"() => {{ document.querySelector('{MAIN}').scrollTop = 0; }}")
            page.wait_for_timeout(300)

        self.click(self.page.locator('[data-testid="stSidebar"]').get_by_text(label).first, then=arrive)
        self.say(step, text, label)
        self.fade()

    def pick(self, box: str, option: str, typed: str = "") -> None:
        """Open a select box, optionally type to narrow its list, and choose an option."""
        self.click(self.page.get_by_role("combobox", name=box), then=lambda page: page.wait_for_timeout(500))
        self.hold(700)
        if typed:
            self.type(typed)
            self.hold(600)
        self.click(self.page.get_by_role("option", name=option, exact=True))


def walkthrough(url: str, out: Path) -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pointer = sprite(browser, POINTER)
        rings = [sprite(browser, RING.format(r=r, colour=ui.TEAL, fill=fill, line=line)) for r, fill, line in RINGS]
        page = browser.new_page(viewport={"width": WIDTH, "height": WINDOW})
        page.goto(f"{url}/?page=overview", wait_until="networkidle")
        settle(page)
        tour = Tour(page, pointer, rings)
        main = page.locator(MAIN)

        tour.say(1, "Wake County's food inspections, refreshed every week from the county's open data", "Overview")
        tour.look()
        tour.hold(4000)
        tour.say(1, "Hover a bar to see that month's visits and mean score")
        tour.hover_chart(main.locator(".vega-embed").first, 0.72)
        tour.hold(3000)
        tour.say(1, "Switch the period: the last 12 months, five years or every year on record")
        tour.click(main.get_by_role("radio", name="All years", exact=True))
        tour.hold(3000)
        tour.say(1, "Or read the same numbers as a table")
        tour.click(main.get_by_role("radio", name="Table", exact=True))
        tour.hold(2800)
        tour.say(1, "Scores over the years, and how each type of facility compares")
        tour.scroll()
        tour.hold(3500)

        tour.visit("violations", 2, "the items inspectors cite most, and how violations were resolved")
        tour.hold(4200)
        tour.say(2, "Violations per visit over the years, and how complete the county's feed is")
        tour.scroll()
        tour.hover_chart(main.locator(".vega-embed").first, 0.3)
        tour.hold(3800)

        tour.visit("geography", 3, "each town's tile sits roughly where the town is in the county")
        tour.hold(4000)
        tour.say(3, "Pick a town to see its visits, facilities and mean score")
        tour.pick("Place", "Cary")
        tour.hold(3200)
        tour.say(3, "Change the year to compare, here 2015")
        tour.pick("Year", "2015", typed="2015")
        tour.hold(3600)
        tour.say(3, "No place is shown when fewer than 10 facilities stand behind it")
        tour.scroll()
        tour.hold(3600)

        tour.visit("research", 4, "a forecasting study whose rules were written before any result")
        tour.hold(4200)
        tour.say(4, "Each month's forecasts are sealed before the outcome window opens")
        tour.point(main.get_by_text("Sealed", exact=True).locator("xpath=.."))
        tour.hold(3600)
        tour.say(4, "Past data only chose the models; the study's answer comes from sealed forecasts")
        tour.scroll()
        tour.point(page.locator(".st-key-card_results"))
        tour.hold(4200)

        tour.visit("reliability", 5, "every capture is counted against the county's own totals")
        tour.hold(1600)
        tour.move(main.get_by_text("Corroborated").first, across=1, down=1, nudge=(-4, 2))
        tour.hold(2800)
        tour.say(5, "Each step is hashed, so any figure traces back to the bytes the county served")
        tour.point(main.get_by_text("Private; never shown directly").locator("xpath=.."))
        tour.hold(3600)
        tour.say(5, "Every release says what it withholds, and why")
        tour.scroll()
        tour.point(page.locator(".st-key-card_disclosure"))
        tour.hold(3800)
        tour.fade(to=tour.frames[0][0], steps=5, ms=80)  # back to the start, so the loop is seamless
        browser.close()

    # one palette for every frame, taken from the pages themselves, so colours do not shift between frames
    stills = [image for image, ms in tour.frames if ms >= 1000]
    sample = Image.new("RGB", (GIF_SIZE[0], GIF_SIZE[1] * len(stills)))
    for i, image in enumerate(stills):
        sample.paste(image, (0, i * GIF_SIZE[1]))
    palette = sample.quantize(colors=255, method=Image.Quantize.MEDIANCUT)
    frames = [image.quantize(palette=palette, dither=Image.Dither.NONE) for image, _ in tour.frames]
    target = out / "walkthrough.gif"
    durations = [ms for _, ms in tour.frames]
    frames[0].save(target, save_all=True, append_images=frames[1:], duration=durations, loop=0, optimize=True)
    seconds = sum(durations) / 1000
    print(f"{target}  {len(frames)} frames, {seconds:.1f} s, {target.stat().st_size / 1e6:.1f} MB")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workspace", required=True, help="a workspace whose public/ holds a published bundle")
    parser.add_argument("--out", default=str(OUT), help="folder for the files (default: this folder)")
    parser.add_argument("--walkthrough", action="store_true", help="record walkthrough.gif instead of the pictures")
    args = parser.parse_args()
    public = Path(args.workspace).expanduser() / "public"
    if not (public / "current.json").is_file():
        sys.exit(f"{public} has no published bundle")
    with dashboard(public) as url:
        (walkthrough if args.walkthrough else screenshots)(url, Path(args.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
