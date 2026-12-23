"""Take the README's screenshots and walkthrough of the dashboard from a workspace's public bundle.

    uv run --with playwright playwright install chromium    # once
    uv run --with playwright python docs/screenshots/take_screenshots.py --workspace ~/ClearPlate/live
    uv run --with playwright python docs/screenshots/take_screenshots.py --workspace ~/ClearPlate/live --walkthrough

Starts the dashboard on this machine only (127.0.0.1) and opens it in a headless Chromium 1440 CSS pixels wide, the
width the dashboard was designed for. Without --walkthrough it crops a picture of each page to the page's content and
writes docs/screenshots/<page>.png. With --walkthrough it goes through the five pages as a visitor would and writes
docs/screenshots/walkthrough.gif: about 20 seconds, 960 pixels wide, with one palette for every frame so the colours
hold steady from page to page. It stops the dashboard when it is done.

Needs Playwright with Chromium, as the figure's render.py does. The dashboard loads its fonts from Google Fonts, so
the machine needs that site.
"""

from __future__ import annotations

import argparse
import ast
import io
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from PIL import Image
from playwright.sync_api import Page, sync_playwright

import wake_inspections.dashboard
from wake_inspections.dashboard import THEME

APP = Path(wake_inspections.dashboard.__file__).with_name("app.py")
# the page keys and labels, read without importing app.py, which runs the app when it is imported
PAGES = next(
    ast.literal_eval(node.value)
    for node in ast.parse(APP.read_text(encoding="utf-8")).body
    if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "PAGES" for t in node.targets)
)
OUT = Path(__file__).resolve().parent
WIDTH, HEIGHT, SCALE = 1440, 3200, 1  # a tall window, so every card is drawn before the picture is cropped
WINDOW = 900  # the walkthrough's window height, as on a laptop
GIF_SIZE = (960, 600)
MAIN = '[data-testid="stMain"]'  # the element that scrolls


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


def grab(page: Page) -> Image.Image:
    shot = Image.open(io.BytesIO(page.screenshot())).convert("RGB")
    return shot.resize(GIF_SIZE, Image.Resampling.LANCZOS)


def scroll(page: Page, to: int, steps: int = 10) -> list[Image.Image]:
    """Frames of a smooth scroll of the page's content down to ``to`` CSS pixels, or as far as it goes."""
    start, end = page.evaluate(f"() => {{ const m = document.querySelector('{MAIN}'); "
                               f"return [m.scrollTop, m.scrollHeight - m.clientHeight]; }}")  # fmt: skip
    to = min(to, end)
    frames = []
    for i in range(1, steps + 1):
        t = i / steps
        eased = t * t * (3 - 2 * t)
        page.evaluate(f"y => {{ document.querySelector('{MAIN}').scrollTop = y; }}", start + (to - start) * eased)
        page.wait_for_timeout(60)
        frames.append(grab(page))
    return frames


def walkthrough(url: str, out: Path) -> None:
    timeline: list[tuple[Image.Image, int]] = []  # each frame and how long it shows, in milliseconds

    def hold(image: Image.Image, ms: int) -> None:
        timeline.append((image, ms))

    def fade(old: Image.Image, new: Image.Image, ms: int = 240, steps: int = 3) -> None:
        for k in range(1, steps + 1):
            hold(Image.blend(old, new, k / (steps + 1)), ms // steps)

    def glide(to: int, pause: int) -> Image.Image:
        frames = scroll(page, to)
        for frame in frames[:-1]:
            hold(frame, 70)
        hold(frames[-1], pause)
        return frames[-1]

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": WIDTH, "height": WINDOW})
        page.goto(f"{url}/?page=overview", wait_until="networkidle")
        settle(page)
        top = grab(page)
        hold(top, 2000)
        chart = page.locator(".vega-embed").first.bounding_box()
        page.mouse.move(chart["x"] + chart["width"] * 0.55, chart["y"] + chart["height"] * 0.6, steps=10)
        page.wait_for_timeout(600)
        tip = grab(page)
        fade(top, tip, ms=180)
        hold(tip, 1600)
        page.mouse.move(WIDTH - 10, WINDOW - 10)  # away from the chart, so the tooltip closes
        page.wait_for_timeout(300)
        last = glide(540, 1300)
        for key, down, pause in (("violations", 500, 1200), ("geography", 520, 1200), ("research", 560, 1600)):
            label = PAGES[key].split(": ", 1)[-1]
            page.locator('[data-testid="stSidebar"]').get_by_text(label).first.click()
            settle(page)
            page.evaluate(f"() => {{ document.querySelector('{MAIN}').scrollTop = 0; }}")
            page.wait_for_timeout(200)
            new = grab(page)
            fade(last, new)
            hold(new, 1800)
            last = glide(down, pause)
        label = PAGES["reliability"].split(": ", 1)[-1]
        page.locator('[data-testid="stSidebar"]').get_by_text(label).first.click()
        settle(page)
        new = grab(page)
        fade(last, new)
        hold(new, 2200)
        fade(new, top, ms=400, steps=4)  # back to the start, so the loop is seamless
        browser.close()

    # one palette for every frame, taken from the pages themselves, so colours do not shift between frames
    stills = [image for image, ms in timeline if ms >= 1000]
    sample = Image.new("RGB", (GIF_SIZE[0], GIF_SIZE[1] * len(stills)))
    for i, image in enumerate(stills):
        sample.paste(image, (0, i * GIF_SIZE[1]))
    palette = sample.quantize(colors=255, method=Image.Quantize.MEDIANCUT)
    frames = [image.quantize(palette=palette, dither=Image.Dither.NONE) for image, _ in timeline]
    target = out / "walkthrough.gif"
    durations = [ms for _, ms in timeline]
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
