"""Exit codes (CONTRACTS section 3) and the exception that carries them."""

from __future__ import annotations

EXIT_OK = 0
EXIT_USAGE = 2  # invalid arguments, configuration or target
EXIT_REJECTED = 3  # source, quality or maturity rejection
EXIT_INTEGRITY = 4  # integrity, resource or publication failure
EXIT_FAILPOINT = 70  # test failpoint fired
EXIT_BUSY = 75  # writer lock busy


class CommandError(Exception):
    """Stops a command with an exit code and an optional reason code for its receipt."""

    def __init__(self, exit_code: int, reason_code: str | None = None, message: str = "") -> None:
        super().__init__(message or reason_code or f"exit {exit_code}")
        self.exit_code = exit_code
        self.reason_code = reason_code
        self.message = message or (reason_code or "")


def usage(message: str, reason_code: str | None = None) -> CommandError:
    return CommandError(EXIT_USAGE, reason_code, message)
