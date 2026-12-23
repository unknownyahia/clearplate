"""Take the README's screenshots of the dashboard from a workspace's public bundle.

    uv run --with playwright playwright install chromium    # once
    uv run --with playwright python docs/screenshots/take_screenshots.py --workspace ~/ClearPlate/live

Starts the dashboard on this machine only (127.0.0.1), opens each page in a headless Chromium 1440 CSS pixels wide,
the width the dashboard was designed for, crops each picture to the page's content, writes
docs/screenshots/<page>.png and stops the dashboard.

Needs Playwright with Chromium, as the figure's render.py does. The dashboard loads its fonts from Google Fonts, so
the machine needs that site.
"""

from __future__ import annotations

import argparse
import ast
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

import wake_inspections.dashboard
from wake_inspections.dashboard import THEME

APP = Path(wake_inspections.dashboard.__file__).with_name("app.py")
# the page keys, read without importing app.py, which runs the app when it is imported
PAGES = next(
    ast.literal_eval(node.value)
    for node in ast.parse(APP.read_text(encoding="utf-8")).body
    if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "PAGES" for t in node.targets)
)
OUT = Path(__file__).resolve().parent
WIDTH, HEIGHT, SCALE = 1440, 3200, 1  # a tall window, so every card is drawn before the picture is cropped


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workspace", required=True, help="a workspace whose public/ holds a published bundle")
    parser.add_argument("--out", default=str(OUT), help="folder for the PNG files (default: this folder)")
    args = parser.parse_args()
    public = Path(args.workspace).expanduser() / "public"
    if not (public / "current.json").is_file():
        sys.exit(f"{public} has no published bundle")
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
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=SCALE)
            for key in PAGES:
                page.goto(f"{url}/?page={key}", wait_until="networkidle")
                page.wait_for_selector('[data-testid="stMainBlockContainer"]')
                page.wait_for_timeout(5000)  # charts draw after the page settles
                bottom = page.evaluate(
                    "() => document.querySelector('[data-testid=\"stMainBlockContainer\"]')"
                    ".getBoundingClientRect().bottom"
                )
                height = min(HEIGHT, int(bottom) + 8)
                target = Path(args.out) / f"{key}.png"
                page.screenshot(path=str(target), clip={"x": 0, "y": 0, "width": WIDTH, "height": height})
                print(f"{target}  {WIDTH} x {height} CSS px")
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
