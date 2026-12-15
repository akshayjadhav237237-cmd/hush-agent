"""Run the remaining Hush desktop tests in one go and print a single summary to paste back.

Run it from a normal Start-menu PowerShell on the Windows desktop (not from a sandboxed terminal)::

    python scripts\\run-remaining-tests.py

What it does, in order:
  1. killtest      - starts the kill-switch probe, presses Ctrl+Alt+K for you          (expects exit 3)
  2. killtest      - starts it again, moves the mouse to the top-left corner (0,0)     (expects exit 2)
  3. killtest gate - presses Ctrl+Alt+K while the approval prompt is open               (expects exit 3)
  4. killtest gate - types ``n`` at the approval prompt (denied)                        (expects exit 0)
  5. killtest gate - types ``y`` at the approval prompt (approved, nothing is sent)     (expects exit 0)
  6. the full supervised build: "A single-page to-do app with local storage"            (expects exit 0)

Steps 1-5 take about a minute and need no input from you, but they really press keys and move the mouse, so do
not touch the keyboard or mouse while they run. The keystrokes are simulated with the Windows input API; they go
through the same key-state check the real hotkey uses. Step 6 takes over the mouse and keyboard for a while.

Options: --skip-build (only steps 1-5), --only-build (only step 6), --browser NAME, --max-steps N,
--build-timeout MINUTES, --idea "text", --quick-research (skip Deep Research for a fast test).
Everything is also written to verification/remaining_tests_<time>.log.
"""

from __future__ import annotations

import argparse
import ctypes
import os
import queue
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENT = ROOT / "agent"
VK_CONTROL, VK_MENU, VK_K = 0x11, 0x12, 0x4B
KEYUP = 0x0002


@dataclass
class Outcome:
    name: str
    expected: int
    code: int | None = None
    note: str = ""
    lines: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.code == self.expected


class Log:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = path.open("w", encoding="utf-8", errors="replace")

    def write(self, text: str, *, echo: bool = True) -> None:
        self.fh.write(text if text.endswith("\n") else text + "\n")
        self.fh.flush()
        if echo:
            print(text, flush=True)


def press_kill_hotkey() -> None:
    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    for vk in (VK_CONTROL, VK_MENU, VK_K):
        user32.keybd_event(vk, 0, 0, 0)
        time.sleep(0.05)
    time.sleep(0.6)  # the kill switch polls at 20 Hz, so hold the keys down well past one poll
    for vk in (VK_K, VK_MENU, VK_CONTROL):
        user32.keybd_event(vk, 0, KEYUP, 0)
        time.sleep(0.05)


def mouse_to_corner_and_back() -> None:
    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    user32.SetCursorPos(0, 0)
    time.sleep(1.5)
    user32.SetCursorPos(
        int(user32.GetSystemMetrics(0) // 2),
        int(user32.GetSystemMetrics(1) // 2),
    )


def _env(args: argparse.Namespace) -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"
    env["HUSH_BROWSER"] = args.browser
    env.setdefault("GEMMA_MODEL", "gemini-3.5-flash-lite")
    return env


def run_probe(
    log: Log,
    args: argparse.Namespace,
    name: str,
    cli: list[str],
    marker: str,
    action: str,
    expected: int,
    timeout: float = 90.0,
) -> Outcome:
    """Start one orchestrator command, wait for its prompt line, then perform ``action`` and collect the exit code."""
    out = Outcome(name, expected)
    log.write(f"\n=== {name} ===")
    proc = subprocess.Popen(
        [sys.executable, "-u", "orchestrator.py", "--browser", args.browser, *cli],
        cwd=AGENT,
        env=_env(args),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    q: queue.Queue[str | None] = queue.Queue()

    def _reader() -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            q.put(line.rstrip("\n"))
        q.put(None)

    threading.Thread(target=_reader, daemon=True).start()
    deadline = time.monotonic() + timeout
    acted = False
    acted_at = 0.0
    finished = False
    while time.monotonic() < deadline and not finished:
        try:
            line = q.get(timeout=0.5)
        except queue.Empty:
            line = ""
        if line is None:
            finished = True
        elif line:
            out.lines.append(line)
            log.write("    " + line)
            if not acted and marker in line:
                time.sleep(2.0)  # let the probe reach its wait loop
                acted, acted_at = True, time.monotonic()
                log.write(f"    [script] doing: {action}")
                if action == "hotkey":
                    press_kill_hotkey()
                elif action == "corner":
                    mouse_to_corner_and_back()
                elif action in ("n", "y"):
                    assert proc.stdin is not None
                    proc.stdin.write(action + "\n")
                    proc.stdin.flush()
        if proc.poll() is not None and q.empty():
            finished = True
    if proc.poll() is None:
        out.note = "timed out waiting for the probe to finish; stopped it"
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
    out.code = proc.poll()
    if not acted and not out.note:
        out.note = f"never saw the prompt line {marker!r}"
    elif acted and out.code is not None:
        out.note = out.note or f"reacted {time.monotonic() - acted_at:.1f}s after the action"
    log.write(f"    -> exit code {out.code} (expected {expected}) {'OK' if out.ok else 'MISMATCH'}")
    return out


def run_build(log: Log, args: argparse.Namespace) -> Outcome:
    out = Outcome("full supervised build", 0)
    log.write(f"\n=== {out.name}: {args.idea!r} ===")
    log.write("    (this takes over the mouse and keyboard; Ctrl+Alt+K stops it)")
    proc = subprocess.Popen(
        [
            sys.executable,
            "-u",
            "orchestrator.py",
            "--browser",
            args.browser,
            "--max-steps",
            str(args.max_steps),
            *(["--quick-research"] if args.quick_research else []),
            args.idea,
        ],
        cwd=AGENT,
        env=_env(args),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    deadline = time.monotonic() + args.build_timeout * 60
    stopper = threading.Timer(max(1.0, deadline - time.monotonic()), lambda: proc.poll() is None and proc.terminate())
    stopper.daemon = True
    stopper.start()
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            line = line.rstrip("\n")
            out.lines.append(line)
            log.write("    " + line)
        proc.wait()
    except KeyboardInterrupt:
        proc.terminate()
        out.note = "interrupted from the keyboard"
        proc.wait(timeout=15)
    finally:
        stopper.cancel()
    out.code = proc.poll()
    if time.monotonic() >= deadline:
        out.note = f"stopped after the {args.build_timeout}-minute limit"
    log.write(f"    -> exit code {out.code}")
    return out


EXIT_NAMES = {
    0: "finished",
    1: "error",
    2: "failsafe (mouse corner)",
    3: "kill switch (Ctrl+Alt+K)",
    4: "max steps reached",
    5: "model/human timeout",
    6: "non-interactive desktop",
    7: "killtest timeout",
    8: "stuck",
}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--browser", default=os.getenv("HUSH_BROWSER", "brave"))
    ap.add_argument("--max-steps", type=int, default=120)
    ap.add_argument("--build-timeout", type=float, default=60.0, help="minutes")
    ap.add_argument("--idea", default="A single-page to-do app with local storage")
    ap.add_argument("--skip-build", action="store_true")
    ap.add_argument("--only-build", action="store_true")
    ap.add_argument(
        "--quick-research",
        action="store_true",
        help="skip Deep Research and use the normal Gemini chat, so the build steps after it can be tested quickly",
    )
    args = ap.parse_args()

    if sys.platform != "win32":
        print("This script drives the Windows desktop; run it in PowerShell on your laptop.")
        return 1

    stamp = time.strftime("%Y%m%d-%H%M%S")
    log = Log(ROOT / "verification" / f"remaining_tests_{stamp}.log")
    outcomes: list[Outcome] = []

    if not args.only_build:
        print("Do not touch the keyboard or mouse for the next minute or so.\n")
        outcomes.append(
            run_probe(log, args, "kill switch: Ctrl+Alt+K", ["--selftest", "killtest"], "Press Ctrl+Alt+K", "hotkey", 3)
        )
        outcomes.append(
            run_probe(log, args, "failsafe: mouse corner", ["--selftest", "killtest"], "Press Ctrl+Alt+K", "corner", 2)
        )
        gate = ["--selftest", "killtest", "gate"]
        marker = "Type nothing; press Ctrl+Alt+K"
        outcomes.append(run_probe(log, args, "gate: Ctrl+Alt+K aborts", gate, marker, "hotkey", 3))
        outcomes.append(run_probe(log, args, "gate: n is denied", gate, marker, "n", 0))
        outcomes.append(run_probe(log, args, "gate: y is approved", gate, marker, "y", 0))

    if not args.skip_build:
        outcomes.append(run_build(log, args))

    log.write("\n" + "=" * 70)
    log.write(" SUMMARY (paste this block)")
    log.write("=" * 70)
    for o in outcomes:
        mark = "PASS" if o.ok else "FAIL"
        got = EXIT_NAMES.get(o.code, "?") if o.code is not None else "no exit code"
        log.write(f"[{mark}] {o.name}: exit {o.code} ({got}); expected {o.expected}. {o.note}".rstrip())
    report = next((ln for o in outcomes for ln in o.lines if ln.startswith("Run report:")), "")
    if report:
        log.write(report)
    build = next((o for o in outcomes if o.name.startswith("full")), None)
    if build is not None and not build.ok:
        log.write("Last lines of the build output:")
        for ln in build.lines[-25:]:
            log.write("    " + ln)
    log.write(f"Full log: {log.path}")
    return 0 if all(o.ok for o in outcomes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
