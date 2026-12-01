"""TTY input and compact terminal rendering."""
from __future__ import annotations

import codecs
import curses
import os
import select
import shutil
import sys
import termios
import time
import tty


class SessionTimeout(Exception):
    """Raised when a timed session ends during an unfinished attempt."""


class Palette:
    def __init__(self, theme: str = "auto") -> None:
        enabled = (theme not in {"mono", "ascii"} and "NO_COLOR" not in os.environ and
                   sys.stdout.isatty() and os.environ.get("TERM") not in (None, "", "dumb"))
        if enabled:
            try:
                curses.setupterm(fd=sys.stdout.fileno())
                enabled = curses.tigetnum("colors") >= 8
            except (curses.error, OSError, ValueError):
                enabled = False
        warm = theme == "amber"
        self.cyan = ("\x1b[33m" if warm else "\x1b[36m") if enabled else ""
        self.green = ("\x1b[33m" if warm else "\x1b[32m") if enabled else ""
        self.red = "\x1b[31m" if enabled else ""
        self.bold = "\x1b[1m" if enabled else ""
        self.reset = "\x1b[0m" if enabled else ""
        self.unicode = theme != "ascii" and "UTF" in os.environ.get("LC_ALL", os.environ.get("LANG", "UTF-8")).upper()


def read_attempt(expected_length: int, palette: Palette, tick=None, deadline: float | None = None) -> tuple[str, float | None, float | None, int, bool]:
    if not sys.stdin.isatty():
        raise RuntimeError("Interactive play requires a terminal.")
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    chars: list[str] = []
    start = end = None
    corrections = 0
    pasted = False
    paste_mode = False
    escape = ""
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    print(f"{palette.cyan}Ready{palette.reset}  Type your practice phrase; Enter submits, Ctrl+C exits.")
    paste_enabled = sys.stdout.isatty() and os.environ.get("TERM") not in (None, "", "dumb")
    try:
        tty.setraw(fd)
        if paste_enabled:
            sys.stdout.write("\x1b[?2004h")
            sys.stdout.flush()
        while True:
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not select.select([fd], [], [], remaining)[0]:
                    raise SessionTimeout
            byte = os.read(fd, 1)
            if not byte:
                raise EOFError
            ch = decoder.decode(byte)
            if not ch:
                continue
            now = time.perf_counter()
            if paste_mode:
                if ch == "\x1b":
                    escape = ch
                elif escape:
                    escape += ch
                    if escape.endswith("\x1b[201~"):
                        paste_mode = False
                        escape = ""
                    elif len(escape) > 8:
                        escape = ""
                continue
            if escape:
                escape += ch
                if escape == "\x1b[200~":
                    pasted = True
                    paste_mode = True
                    escape = ""
                elif len(escape) >= 3 and "@" <= escape[-1] <= "~" or len(escape) > 12:
                    escape = ""
                continue
            if ch == "\x03":
                raise KeyboardInterrupt
            if ch in ("\r", "\n"):
                break
            if ch == "\x1b":
                escape = ch
                continue
            if ch in ("\x7f", "\x08"):
                if chars:
                    chars.pop()
                    corrections += 1
            elif ch.isprintable():
                if start is None:
                    start = now
                chars.append(ch)
                end = now
            if tick:
                tick(len(chars), expected_length, start, corrections)
    finally:
        try:
            if paste_enabled:
                sys.stdout.write("\x1b[?2004l")
                sys.stdout.flush()
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
            print(flush=True)
    return "".join(chars), start, end, corrections, pasted


def width() -> int:
    return max(24, shutil.get_terminal_size((80, 24)).columns)


def sparkline(values: list[float], ascii_mode: bool = False) -> str:
    if not values:
        return "—" if not ascii_mode else "-"
    glyphs = " .:-=+*#%@" if ascii_mode else " ▁▂▃▄▅▆▇█"
    lo, hi = min(values), max(values)
    if hi == lo:
        return glyphs[-1] * len(values)
    return "".join(glyphs[round((v - lo) / (hi - lo) * (len(glyphs)-1))] for v in values)
