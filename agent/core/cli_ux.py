"""Formatting helpers for Hush CLI help text, errors, and progress output."""

from __future__ import annotations

import argparse
import os
import sys
from typing import Any, TextIO

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
RED = "\033[31m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
CYAN = "\033[36m"

_TONE_CODES: dict[str, tuple[str, ...]] = {
    "info": (CYAN,),
    "ok": (GREEN,),
    "warn": (YELLOW,),
    "error": (RED, BOLD),
    "dim": (DIM,),
}


def _default_stream(stream: TextIO | None) -> TextIO:
    return sys.stdout if stream is None else stream


def color_enabled(stream: TextIO | None = None) -> bool:
    """Return True when ANSI colors should be emitted for ``stream``.

    Honors ``NO_COLOR`` (non-empty disables color), ``FORCE_COLOR``
    (non-empty and not ``"0"`` enables color), and ``stream.isatty()``.
    """
    if os.getenv("NO_COLOR", ""):
        return False
    force = os.getenv("FORCE_COLOR", "")
    if force and force != "0":
        return True
    target = _default_stream(stream)
    isatty = getattr(target, "isatty", None)
    if callable(isatty):
        try:
            return bool(isatty())
        except Exception:
            return False
    return False


def style(text: str, *codes: str, stream: TextIO | None = None) -> str:
    """Wrap ``text`` with ANSI codes when color is enabled for ``stream``."""
    if not codes or not color_enabled(stream):
        return text
    return f"{''.join(codes)}{text}{RESET}"


def heading(text: str, stream: TextIO | None = None) -> str:
    """Format a section heading with restrained color."""
    return style(text, BOLD, CYAN, stream=stream)


def dim(text: str, stream: TextIO | None = None) -> str:
    """Format secondary text."""
    return style(text, DIM, stream=stream)


def ok(text: str, stream: TextIO | None = None) -> str:
    """Format a success label."""
    return style(text, GREEN, stream=stream)


def warn(text: str, stream: TextIO | None = None) -> str:
    """Format a warning label."""
    return style(text, YELLOW, stream=stream)


def err(text: str, stream: TextIO | None = None) -> str:
    """Format an error label."""
    return style(text, RED, BOLD, stream=stream)


def format_error(what: str, next_step: str | None = None, *, stream: TextIO | None = None) -> str:
    """Format a user-facing error stating what broke and what to do next."""
    prefix = err("Error:", stream=stream)
    line = f"{prefix} {what}"
    if next_step:
        line = f"{line}\n  {dim('Next:', stream=stream)} {next_step}"
    return line


def print_error(what: str, next_step: str | None = None, *, stream: TextIO | None = None) -> None:
    """Print a formatted error message to ``stream`` (defaults to stdout)."""
    target = _default_stream(stream)
    print(format_error(what, next_step, stream=target), file=target)


def format_status(tag: str, message: str, *, tone: str = "info", stream: TextIO | None = None) -> str:
    """Format a calm single-line status message with an optional color tone."""
    codes = _TONE_CODES.get(tone, (CYAN,))
    styled_tag = style(tag, *codes, stream=stream)
    return f"{styled_tag} {message}"


def print_status(tag: str, message: str, *, tone: str = "info", stream: TextIO | None = None) -> None:
    """Print a calm single-line status message to ``stream`` (defaults to stdout)."""
    target = _default_stream(stream)
    print(format_status(tag, message, tone=tone, stream=target), file=target)


def format_kv(label_text: str, value: Any, *, stream: TextIO | None = None) -> str:
    """Format a key/value diagnostic line."""
    return f"{style(label_text + ':', BOLD, stream=stream)} {value}"


def print_kv(label_text: str, value: Any, *, stream: TextIO | None = None) -> None:
    """Print a key/value diagnostic line to ``stream`` (defaults to stdout)."""
    target = _default_stream(stream)
    print(format_kv(label_text, value, stream=target), file=target)


def format_note(message: str, *, stream: TextIO | None = None) -> str:
    """Format a restrained informational note."""
    return f"{warn('Note:', stream=stream)} {message}"


def print_note(message: str, *, stream: TextIO | None = None) -> None:
    """Print a restrained informational note to ``stream`` (defaults to stdout)."""
    target = _default_stream(stream)
    print(format_note(message, stream=target), file=target)


def is_safe_run_id(run_id: str | None) -> bool:
    """Return True if ``run_id`` is a plain single basename with no traversal or separators."""
    if not run_id or not isinstance(run_id, str):
        return False
    if run_id in (".", ".."):
        return False
    if "/" in run_id or "\\" in run_id or "\x00" in run_id:
        return False
    return os.path.basename(run_id) == run_id


class Progress:
    """Minimal, calm progress printer with optional step counter."""

    def __init__(self, total: int | None = None, *, stream: TextIO | None = None) -> None:
        self.total = total
        self.stream = stream
        self.current = 0

    def step(self, message: str, *, index: int | None = None) -> None:
        """Emit a single progress line."""
        target = _default_stream(self.stream)
        if index is not None:
            self.current = index
        else:
            self.current += 1
        if self.total is not None:
            prefix = dim(f"[{self.current}/{self.total}]", stream=target)
        else:
            prefix = dim(f"[{self.current}]", stream=target)
        print(f"{prefix} {message}", file=target)

    def done(self, message: str) -> None:
        """Emit a completion line."""
        print_status("Done:", message, tone="ok", stream=self.stream)

    def skip(self, message: str) -> None:
        """Emit a skipped-step line."""
        print_status("Skipped:", message, tone="dim", stream=self.stream)


class HushHelpFormatter(argparse.RawDescriptionHelpFormatter):
    """Argparse help formatter with calm headings and clean spacing."""

    def start_section(self, heading_text: str | None) -> None:
        if heading_text:
            heading_text = heading(heading_text, stream=sys.stdout)
        super().start_section(heading_text)
