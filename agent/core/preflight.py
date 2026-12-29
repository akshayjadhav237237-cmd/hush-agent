"""Preflight: a fast "is everything ready?" check before a run takes over the mouse and keyboard.

``python orchestrator.py --preflight`` prints every check with a fix. A real desktop run also runs the local
part automatically (no network, about a second) and stops with a clear list instead of failing 40 minutes in.
"""

from __future__ import annotations

import os
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from core.readiness import FAIL, PASS, WARN, Check, collect

MIN_FREE_BYTES = 1 * 1024**3


@dataclass
class PreflightResult:
    checks: list[Check]

    @property
    def blocking(self) -> list[Check]:
        return [c for c in self.checks if c.required and c.status == FAIL]

    @property
    def ok(self) -> bool:
        return not self.blocking


def _disk_check(folder: str) -> Check:
    try:
        probe = folder
        while probe and not os.path.isdir(probe):
            probe = os.path.dirname(probe)
        free = shutil.disk_usage(probe or ".").free
    except OSError as exc:
        return Check("disk", "Free disk space", WARN, f"Could not tell: {exc}", "", required=False)
    gib = free / 1024**3
    if free < MIN_FREE_BYTES:
        return Check("disk", "Free disk space", FAIL, f"{gib:.1f} GB free.", "Free up at least 1 GB.")
    return Check("disk", "Free disk space", PASS, f"{gib:.1f} GB free.", required=False)


def _memory_check() -> Check:
    from core.selector_memory import SelectorMemory

    mem = SelectorMemory()
    if not mem.enabled:
        return Check("memory", "Learned selectors", WARN, "Turned off (HUSH_SELECTOR_MEMORY=0).", required=False)
    data = mem._load()
    count = sum(len(v) for targets in data.values() for v in targets.values())
    detail = f"{count} remembered on this computer." if count else "None yet (they are learned during runs)."
    return Check("memory", "Learned selectors", PASS, detail, required=False)


def _model_check(model_name: str, fallback: str | None, timeout_s: float = 20.0) -> Check:
    """One tiny request, so a bad key or an overloaded model shows up now rather than mid-run."""
    if not os.getenv("GEMINI_API_KEY"):
        return Check("model", "Model answers", FAIL, "No GEMINI_API_KEY.", "Set GEMINI_API_KEY first.")
    started = time.monotonic()
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(http_options=types.HttpOptions(timeout=int(timeout_s * 1000)))
        last_error = ""
        for name in [model_name] + ([fallback] if fallback and fallback != model_name else []):
            try:
                client.models.generate_content(model=name, contents="Reply with OK.")
                took = time.monotonic() - started
                note = "" if name == model_name else f" (main model {model_name} failed: {last_error[:80]})"
                status = PASS if name == model_name else WARN
                return Check("model", "Model answers", status, f"{name} answered in {took:.1f}s{note}.", required=False)
            except Exception as exc:  # noqa: BLE001 - any error is reported, never raised
                last_error = str(exc)
        fix = "Check the key; if the model is busy (429/503), try --model gemini-3.5-flash-lite."
        return Check("model", "Model answers", FAIL, f"No model answered: {last_error[:160]}", fix)
    except Exception as exc:  # noqa: BLE001
        return Check("model", "Model answers", WARN, f"Could not test: {exc}", required=False)


def run_preflight(
    *,
    browser: str | None = None,
    project_dir: str | None = None,
    model_name: str | None = None,
    check_model: bool = False,
    provider: str = "gemma",
    collect_fn: Callable[..., list[Check]] = collect,
) -> PreflightResult:
    """Run the checks. ``check_model`` adds one small model request (the only network use)."""
    checks = list(collect_fn(browser=browser, provider=provider))
    for c in checks:
        if c.id == "login" and c.status == FAIL:
            # The marker only exists after the dashboard's sign-in or import. A login done by hand in the Hush
            # browser leaves none, and the run itself detects sign-in pages, so this must not stop a run.
            c.status, c.required = WARN, False
            c.detail = "No record of a sign-in. If the Hush browser is not signed in, the run will ask you."
    if project_dir:
        checks.append(_disk_check(project_dir))
    try:
        checks.append(_memory_check())
    except Exception:  # noqa: BLE001 - informational only
        pass
    if check_model and model_name:
        from core.constants import get_fallback_model

        checks.append(_model_check(model_name, get_fallback_model()))
    return PreflightResult(checks)


def print_preflight(result: PreflightResult, out: Callable[[str], Any] = print) -> None:
    out("\n" + "=" * 70)
    out(" HUSH PREFLIGHT")
    out("=" * 70)
    for c in result.checks:
        out(f"[{c.status.upper():<4}] {c.title}: {c.detail}")
        if c.fix and c.status != PASS:
            out(f"         fix: {c.fix}")
    out("-" * 70)
    if result.ok:
        out("Ready to run.")
    else:
        out("Not ready: " + ", ".join(c.title for c in result.blocking) + ".")
