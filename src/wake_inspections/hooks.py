"""Test hooks (CONTRACTS section 16): a fixed clock, failpoints and a free-space figure, active only with
WAKE_TEST_HOOKS=1."""

from __future__ import annotations

import os
import shutil
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from .errors import usage
from .util import parse_utc

FAILPOINTS = ("after_stage", "after_install", "after_private_pointer")


@dataclass(frozen=True)
class Hooks:
    clock: datetime | None = None
    failpoint: str | None = None
    fake_free_bytes: int | None = None

    @classmethod
    def from_env(cls) -> Hooks:
        if os.environ.get("WAKE_TEST_HOOKS") != "1":
            return cls()
        clock_text = os.environ.get("WAKE_CLOCK") or None
        failpoint = os.environ.get("WAKE_FAILPOINT") or None
        try:
            clock = parse_utc(clock_text) if clock_text else None
        except ValueError as exc:
            raise usage(f"WAKE_CLOCK is not a UTC timestamp: {clock_text!r}") from exc
        if failpoint and failpoint not in FAILPOINTS and not failpoint.startswith("hold_lock:"):
            raise usage(f"unknown WAKE_FAILPOINT {failpoint!r}")
        free_text = os.environ.get("WAKE_FREE_BYTES") or None
        if free_text is not None and not free_text.isdigit():
            raise usage(f"WAKE_FREE_BYTES is not a whole number of bytes: {free_text!r}")
        return cls(clock=clock, failpoint=failpoint, fake_free_bytes=int(free_text) if free_text else None)

    @property
    def clock_source(self) -> str:
        return "env" if self.clock else "system"

    def now(self, default: datetime | None = None) -> datetime:
        """The command's clock: WAKE_CLOCK, else the given default, else the system time."""
        if self.clock:
            return self.clock
        if default is not None:
            return default
        return datetime.now(UTC).replace(microsecond=0)

    def free_bytes(self, path: Path) -> int:
        """Free space on the disk that holds ``path``: WAKE_FREE_BYTES under test hooks, else what the disk reports."""
        if self.fake_free_bytes is not None:
            return self.fake_free_bytes
        return shutil.disk_usage(path).free

    def fire(self, name: str) -> None:
        """Exit at once with code 70, without cleanup, when this failpoint is armed."""
        if self.failpoint == name:
            os._exit(70)

    def hold_lock(self) -> None:
        if self.failpoint and self.failpoint.startswith("hold_lock:"):
            time.sleep(float(self.failpoint.split(":", 1)[1]))
