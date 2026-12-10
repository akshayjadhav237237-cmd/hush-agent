"""Stop the agent from looping: idle turns, repeated failures, stalls and repeated loop alerts.

The loop already detects identical screenshots and repeating tool sequences. This guard adds the
cases those miss, and, importantly, makes every one of them *terminate*: the first few triggers
ask the human for help, and after that the run stops with a clear reason instead of burning the
whole step budget.

Signals handled:

* **Idle turns**: the model answers with text but no tool call, again and again.
* **Repeated failures**: the same tool keeps returning an error or a block.
* **Stalls**: many steps pass with no new artifact, no file change in the project and no
  successful progress tool.
* **Loop alerts**: the loop breaker fired repeatedly; the human's advice is not helping.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

PROGRESS_TOOLS = frozenset(
    {
        "save_artifact",
        "browser_get_reply",
        "antigravity_send_artifact",
        "antigravity_wait_done",
        "snapshot_project",
        "graph_build",
        "graph_update",
    }
)
FAILURE_PREFIXES = (
    "error",
    "blocked",
    "unknown tool",
    "failed",
    "no such artifact",
    "timed out",
    "could not",
    "aborted",
    "command not found",
)


@dataclass(frozen=True)
class Verdict:
    """What the loop should do next."""

    action: str = "ok"  # "ok" | "escalate" | "abort"
    reason: str = ""

    @property
    def ok(self) -> bool:
        return self.action == "ok"


OK = Verdict()


def is_failure(result: str) -> bool:
    """True when a tool result reads like an error or a refusal."""
    return result.strip().lower().startswith(FAILURE_PREFIXES)


def project_signature(folder: str, max_files: int = 3000) -> tuple[int, float, int]:
    """Cheap fingerprint of a folder: (file count, newest mtime, total size). Bounded and never raises."""
    count, newest, total = 0, 0.0, 0
    try:
        for root, dirs, files in os.walk(folder):
            dirs[:] = [d for d in dirs if d not in {".git", "node_modules", "__pycache__", "graphify-out"}]
            for name in files:
                count += 1
                if count > max_files:
                    return count, newest, total
                try:
                    st = os.stat(os.path.join(root, name))
                except OSError:
                    continue
                newest = max(newest, st.st_mtime)
                total += st.st_size
    except OSError:
        pass
    return count, newest, total


class ProgressGuard:
    """Counts bad signals and turns them into escalate/abort decisions."""

    def __init__(
        self,
        max_idle_turns: int = 3,
        max_consecutive_failures: int = 3,
        stall_steps: int = 25,
        max_escalations: int = 3,
        max_loop_alerts: int = 3,
    ) -> None:
        self.max_loop_alerts = max_loop_alerts
        self.loop_alerts = 0
        self.max_idle_turns = max_idle_turns
        self.max_consecutive_failures = max_consecutive_failures
        self.stall_steps = stall_steps
        self.max_escalations = max_escalations
        self.escalations = 0
        self._idle = 0
        self._failures: dict[str, int] = {}
        self._steps_without_progress = 0
        self._last_signature: tuple[int, float, int] | None = None

    def _trigger(self, reason: str) -> Verdict:
        if self.escalations >= self.max_escalations:
            return Verdict("abort", f"{reason} (already asked for help {self.escalations} times)")
        self.escalations += 1
        return Verdict("escalate", reason)

    # -- signals -------------------------------------------------------------------
    def idle_turn(self) -> Verdict:
        """The model replied without calling a tool."""
        self._idle += 1
        if self._idle >= self.max_idle_turns:
            self._idle = 0
            return self._trigger(f"The model answered {self.max_idle_turns} times in a row without taking any action.")
        return OK

    def tool_result(self, tool: str, result: str) -> Verdict:
        """Record a tool outcome; flags a tool that keeps failing."""
        self._idle = 0
        if is_failure(result):
            self._failures[tool] = self._failures.get(tool, 0) + 1
            if self._failures[tool] >= self.max_consecutive_failures:
                self._failures[tool] = 0
                return self._trigger(f"'{tool}' failed {self.max_consecutive_failures} times in a row: {result[:160]}")
            return OK
        self._failures[tool] = 0
        if tool in PROGRESS_TOOLS:
            self._steps_without_progress = 0
        return OK

    def step_done(self, signature: tuple[int, float, int] | None = None) -> Verdict:
        """Call once per loop step with the project fingerprint; flags long stretches without progress."""
        if signature is not None and signature != self._last_signature:
            if self._last_signature is not None:
                self._steps_without_progress = 0
            self._last_signature = signature
        self._steps_without_progress += 1
        if self._steps_without_progress >= self.stall_steps:
            self._steps_without_progress = 0
            return self._trigger(f"No progress for {self.stall_steps} steps (no new artifact or file changes).")
        return OK

    def loop_alert(self) -> Verdict:
        """The loop breaker fired (and already asked the human). Stop once it keeps firing anyway."""
        self.loop_alerts += 1
        if self.loop_alerts >= self.max_loop_alerts:
            return Verdict(
                "abort", f"The loop breaker fired {self.loop_alerts} times; the agent keeps repeating itself."
            )
        return OK
