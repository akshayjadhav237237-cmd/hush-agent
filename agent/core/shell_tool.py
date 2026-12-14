"""Shell execution tool bounded by command safety and project directory."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable
from typing import Any

DEFAULT_TIMEOUT = 120
MAX_OUTPUT_CHARS = 4000
BUILTINS = frozenset({"dir", "type", "echo", "mkdir", "cd"})


class ShellTool:
    """Bounded shell execution tool tracking child subprocesses for lifecycle cleanup (I-003)."""

    def __init__(
        self,
        project_dir: str,
        run: Callable[..., Any] | None = None,
        timeout: int = DEFAULT_TIMEOUT,
    ) -> None:
        self.project_dir = project_dir
        self.timeout = timeout
        self._custom_run = run
        self.active_processes: list[subprocess.Popen[Any]] = []

    def _terminate_proc(self, proc: Any) -> None:
        """Safely terminate a subprocess and wait briefly before killing."""
        try:
            if hasattr(proc, "terminate"):
                proc.terminate()
            if hasattr(proc, "wait"):
                try:
                    proc.wait(timeout=2)
                except Exception:
                    if hasattr(proc, "kill"):
                        proc.kill()
        except Exception:
            pass

    def cleanup(self) -> None:
        """Terminate all actively tracked spawned subprocesses."""
        for proc in list(self.active_processes):
            self._terminate_proc(proc)
        self.active_processes.clear()

    # -- built-in commands (no shell needed) ---------------------------------------------
    def _resolve_inside(self, rel: str) -> str | None:
        """Resolve a path relative to project_dir; None if it escapes the project folder."""
        root = os.path.realpath(self.project_dir)
        target = os.path.realpath(os.path.join(root, rel))
        try:
            if os.path.commonpath([root, target]) != root:
                return None
        except ValueError:
            return None
        return target

    def _builtin(self, name: str, args: list[str]) -> str:
        """Run dir/type/echo/mkdir/cd natively instead of through a shell."""
        # Ignore switches such as /b, /s or -l; only plain arguments are paths or text.
        plain = [a for a in args if not a.startswith(("/", "-"))] if name != "echo" else args
        if name == "echo":
            return " ".join(plain) or "(no output)"
        if name == "cd":
            return "cd has no effect: every command already runs in the project folder."
        target_rel = plain[0] if plain else "."
        target = self._resolve_inside(target_rel)
        if target is None:
            return "BLOCKED: path is outside the project folder"
        if name == "dir":
            if not os.path.isdir(target):
                return f"Not a folder: {target_rel}"
            names = sorted(os.listdir(target))
            return (
                "\n".join(n + ("/" if os.path.isdir(os.path.join(target, n)) else "") for n in names)[
                    -MAX_OUTPUT_CHARS:
                ]
                or "(empty folder)"
            )
        if name == "type":
            if not plain:
                return "type needs a file name"
            if not os.path.isfile(target):
                return f"File not found: {target_rel}"
            with open(target, encoding="utf-8", errors="replace") as f:
                return f.read(MAX_OUTPUT_CHARS) or "(empty file)"
        if name == "mkdir":
            if not plain:
                return "mkdir needs a folder name"
            os.makedirs(target, exist_ok=True)
            return f"Created {target_rel}"
        return f"Unsupported built-in: {name}"

    @staticmethod
    def _split(command: str) -> list[str]:
        from core.command_safety import normalize_text, strip_quotes

        return [strip_quotes(t) for t in shlex.split(normalize_text(command), posix=False)]

    def run_cmd(self, command: str) -> str:
        """Execute an allowlisted command in project_dir after safety validation.

        Never uses a shell: the command is validated, split into arguments and run directly.
        """
        from core.command_safety import check_command

        blocked_reason = check_command(command, self.project_dir)
        if blocked_reason:
            return blocked_reason

        try:
            argv = self._split(command)
        except ValueError:
            return "BLOCKED: invalid command syntax"
        name = argv[0].lower().removesuffix(".exe")
        if name in BUILTINS:
            try:
                return self._builtin(name, argv[1:])
            except OSError as e:
                return f"Execution error: {e}"

        if name == "python" and sys.executable:
            argv[0] = sys.executable
        elif os.name == "nt":  # npm and friends are .cmd files on Windows
            resolved = shutil.which(argv[0])
            if resolved:
                argv[0] = resolved

        if self._custom_run is not None:
            try:
                r = self._custom_run(
                    argv,
                    shell=False,
                    cwd=self.project_dir,
                    capture_output=True,
                    text=True,
                    timeout=self.timeout,
                )
                out = ((r.stdout or "") + (r.stderr or ""))[-MAX_OUTPUT_CHARS:]
                return out or "(no output)"
            except subprocess.TimeoutExpired:
                return f"Command timed out after {self.timeout}s."
            except Exception as e:
                return f"Execution error: {e}"

        proc: subprocess.Popen[Any] | None = None
        try:
            proc = subprocess.Popen(  # noqa: S603 - argv is allowlisted and validated, no shell
                argv,
                shell=False,
                cwd=self.project_dir,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            self.active_processes.append(proc)
            stdout, stderr = proc.communicate(timeout=self.timeout)
            out = ((stdout or "") + (stderr or ""))[-MAX_OUTPUT_CHARS:]
            return out or "(no output)"
        except FileNotFoundError:
            return f"Command not found: {argv[0]}. Is it installed and on PATH?"
        except subprocess.TimeoutExpired:
            if proc is not None:
                self._terminate_proc(proc)
            return f"Command timed out after {self.timeout}s."
        except Exception as e:
            if proc is not None:
                self._terminate_proc(proc)
            return f"Execution error: {e}"
        finally:
            if proc is not None and proc in self.active_processes:
                self.active_processes.remove(proc)


def make_run_cmd(
    project_dir: str,
    run: Callable[..., Any] | None = None,
) -> Callable[[str], str]:
    """Create a bounded run_cmd tool function for executing shell commands."""
    tool = ShellTool(project_dir, run=run)

    def run_cmd(command: str) -> str:
        return tool.run_cmd(command)

    setattr(run_cmd, "tool", tool)  # noqa: B010 - attach handles to a function object
    setattr(run_cmd, "cleanup", tool.cleanup)  # noqa: B010
    return run_cmd
