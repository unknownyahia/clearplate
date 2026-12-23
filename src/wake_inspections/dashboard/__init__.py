"""Streamlit dashboard over the read-only public/ folder."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from ..errors import usage

GOOGLE = "https://fonts.googleapis.com/css2?family="
# ClearPlate's theme for Streamlit's own widgets; ui.CSS styles the rest of the page.
THEME = [
    "--theme.base",
    "light",
    "--theme.primaryColor",
    "#00897D",
    "--theme.backgroundColor",
    "#F4F6F5",
    "--theme.secondaryBackgroundColor",
    "#EDF0EE",
    "--theme.textColor",
    "#14201F",
    "--theme.borderColor",
    "#E1E6E4",
    "--theme.baseRadius",
    "10px",
    "--theme.font",
    f"Inter:{GOOGLE}Inter:wght@400;500;600&display=swap, sans-serif",
    "--theme.headingFont",
    f"Space Grotesk:{GOOGLE}Space+Grotesk:wght@500;600;700&display=swap, sans-serif",
    "--theme.codeFont",
    f"JetBrains Mono:{GOOGLE}JetBrains+Mono:wght@400;500&display=swap, monospace",
    "--theme.showSidebarBorder",
    "false",
    "--theme.sidebar.backgroundColor",
    "#0E1917",
    "--theme.sidebar.secondaryBackgroundColor",
    "#1C2C28",
    "--theme.sidebar.textColor",
    "#C8D3D0",
    "--theme.sidebar.primaryColor",
    "#5CCFBF",
]


def launch(workspace: str, port: int = 8501) -> int:
    """Start Streamlit on the workspace's public/ folder (no lock: it only reads)."""
    public = Path(workspace).expanduser() / "public"
    if not public.is_dir():
        raise usage(f"{public} does not exist; run the worker first")
    try:
        import streamlit  # noqa: F401
    except ImportError as exc:
        raise usage("Streamlit is not installed; run `uv sync` (it installs the dashboard group)") from exc
    app = Path(__file__).with_name("app.py")
    command = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(app),
        "--server.port",
        str(port),
        "--server.headless",
        "true",
        "--browser.gatherUsageStats",
        "false",
        "--client.toolbarMode",
        "viewer",
        *THEME,
        "--",
        "--public",
        str(public),
    ]
    print(f"dashboard: http://localhost:{port} (reading {public})")
    return subprocess.call(command, env={**os.environ, "STREAMLIT_SERVER_FILE_WATCHER_TYPE": "none"})
