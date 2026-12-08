"""Mobile push notifications and human intervention gating."""
from __future__ import annotations

import os
import queue
import secrets
import sys
import threading
import time
import warnings
from typing import Any, Callable, Optional

from core.killswitch import check_failsafe, is_killed, resolve_live_pyautogui

DEFAULT_ASK_HUMAN_TIMEOUT_SECONDS: float = 600.0
MAX_ASK_HUMAN_POLL_SECONDS: float = 1.0


def is_aborted_reply(reply: Optional[str]) -> bool:
    """Return True if an ask_human() reply indicates a KillSwitch abort."""
    return isinstance(reply, str) and reply.startswith("ABORTED:")


def is_denied_reply(reply: Optional[str]) -> bool:
    """Return True if an ask_human() reply indicates fail-closed denial (timeout/EOF/no stdin)."""
    return isinstance(reply, str) and reply.startswith("DENIED:")


def is_denied_or_aborted(reply: Optional[str]) -> bool:
    """Return True if an ask_human() reply is either DENIED or ABORTED."""
    return is_denied_reply(reply) or is_aborted_reply(reply)


class HumanGateHalt(Exception):
    """Raised by non-approval callers when ask_human() returns DENIED or ABORTED."""

    def __init__(self, reply: str) -> None:
        super().__init__(reply)
        self.reply = reply
        self.aborted = is_aborted_reply(reply)


def raise_if_denied_or_aborted(reply: Optional[str]) -> str:
    """Raise HumanGateHalt when reply is DENIED/ABORTED; otherwise return string safely."""
    if is_denied_or_aborted(reply):
        raise HumanGateHalt(str(reply))
    return "" if reply is None else reply

SECURITY_NOTICE: str = (
    "SECURITY NOTICE: ntfy.sh topics are public by default. Anyone who knows or guesses "
    "the topic name can read messages or publish fake prompts. Use a cryptographically secure "
    "random topic or a self-hosted instance with authentication tokens (I-012)."
)

DEFAULT_PUBLIC_TOPICS: frozenset[str] = frozenset({
    "hush",
    "default",
    "test",
    "alerts",
    "notifications",
    "hush-agent",
})


def generate_random_topic(prefix: str = "hush") -> str:
    """Generate a cryptographically randomized private topic name for ntfy."""
    return f"{prefix}-{secrets.token_hex(16)}"


class Notifier:
    """Manages push notifications to ntfy.sh and human interaction gates."""

    def __init__(
        self,
        topic: Optional[str] = None,
        post: Optional[Callable[..., Any]] = None,
        input_fn: Callable[[], str] = input,
        auto_answer: Optional[str] = None,
        audit: Optional[Any] = None,
        auth_token: Optional[str] = None,
        timeout: int = 10,
        prompt_timeout_seconds: Optional[float] = None,
        kill: Optional[Any] = None,
        clock: Optional[Callable[[], float]] = None,
        sleep: Optional[Callable[[float], None]] = None,
        pyautogui: Optional[Any] = None,
        chunk_seconds: float = 0.25,
    ) -> None:
        """Initialize Notifier with topic, HTTP post function, input prompt, and audit log."""
        if topic and topic.strip().lower() in DEFAULT_PUBLIC_TOPICS:
            warnings.warn(
                f"Topic '{topic}' is a well-known public default topic on ntfy.sh. {SECURITY_NOTICE}",
                UserWarning,
                stacklevel=2,
            )
        self.topic = topic
        self.post = post
        self.input_fn = input_fn
        self.auto_answer = auto_answer
        self.audit = audit
        self.auth_token = auth_token
        self.timeout = timeout
        self.prompt_timeout_seconds = self._resolve_prompt_timeout(prompt_timeout_seconds)
        self.kill = kill
        self._clock = clock
        self._sleep = sleep
        self._pyautogui_disabled = pyautogui is False
        self._pyautogui_injected = pyautogui is not None and pyautogui is not False
        self._pyautogui_mod = None if pyautogui is False else pyautogui
        self._chunk_seconds = min(
            max(0.01, float(chunk_seconds)),
            MAX_ASK_HUMAN_POLL_SECONDS,
        )
        # Single persistent reader worker prevents stale timed-out threads from
        # competing for or swallowing the next answer on stdin.
        self._reader_lock = threading.Lock()
        self._read_req = threading.Event()
        self._reply_queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._reader_thread: Optional[threading.Thread] = None
        self._inflight = False

    @staticmethod
    def _resolve_prompt_timeout(override: Optional[float]) -> float:
        if override is not None:
            return max(0.0, float(override))
        raw = (os.getenv("HUSH_ASK_HUMAN_TIMEOUT") or "").strip()
        if raw:
            try:
                val = float(raw)
                if val >= 0.0:
                    return val
            except ValueError:
                pass
        return DEFAULT_ASK_HUMAN_TIMEOUT_SECONDS

    def _clock_fn(self) -> Callable[[], float]:
        return self._clock if self._clock is not None else time.monotonic

    def _pyautogui(self) -> Optional[Any]:
        return resolve_live_pyautogui(
            self._pyautogui_mod,
            injected=self._pyautogui_injected,
            disabled=self._pyautogui_disabled,
        )

    def _ensure_reader_started(self) -> None:
        if self._reader_thread is not None and self._reader_thread.is_alive():
            return

        def _worker() -> None:
            while True:
                self._read_req.wait()
                self._read_req.clear()
                try:
                    value = self.input_fn()
                except BaseException as exc:
                    self._reply_queue.put(("err", exc))
                else:
                    self._reply_queue.put(("ok", value))
                finally:
                    with self._reader_lock:
                        self._inflight = False

        self._reader_thread = threading.Thread(target=_worker, daemon=True)
        self._reader_thread.start()

    def _request_input_line(self) -> None:
        with self._reader_lock:
            self._ensure_reader_started()
            if not self._inflight:
                # Discard any late reply emitted after a previous timeout before starting a new read.
                while True:
                    try:
                        self._reply_queue.get_nowait()
                    except queue.Empty:
                        break
                self._inflight = True
                self._read_req.set()

    def push(self, message: str) -> bool:
        """Push a notification to ntfy.sh with secret redaction and 200 char limit.

        Non-blocking and never raises on failure.
        """
        if not self.topic:
            return False

        from core.audit import redact

        safe_msg = redact(message, limit=200)
        post_fn = self.post
        if post_fn is None:
            try:
                import requests

                post_fn = requests.post
            except Exception:
                return False

        headers = {"Title": "Agent needs you"}
        if self.auth_token:
            headers["Authorization"] = f"Bearer {self.auth_token}"

        try:
            post_fn(
                f"https://ntfy.sh/{self.topic}",
                data=safe_msg.encode("utf-8"),
                headers=headers,
                timeout=self.timeout,
            )
            return True
        except Exception:
            return False

    def ask_human(self, message: str, *, timeout_seconds: Optional[float] = None) -> str:
        """Alert human operator via push, log gate event, and obtain reply safely.

        Polls in bounded chunks (<= 1.0s) checking KillSwitch and mouse failsafe,
        enforces a prompt timeout, and fails closed (DENIED) on timeout or unavailable stdin.
        """
        self.push(message)
        print(f"\n[!] ATTENTION NEEDED: {message}\n")
        if self.audit:
            self.audit.log("gate", trigger="human_notification", reason=message[:200])
        if self.auto_answer is not None:
            return f"Human replied: {self.auto_answer}"

        pya = self._pyautogui()
        check_failsafe(pya)
        if is_killed(self.kill):
            if self.audit:
                self.audit.log("gate_aborted_kill")
            return "ABORTED: Kill switch triggered while waiting for human input."

        using_builtin_stdin = self.input_fn is input
        if using_builtin_stdin and (sys.stdin is None or getattr(sys.stdin, "closed", False)):
            print("[!] Human input unavailable (stdin is missing or closed): denying by default.")
            if self.audit:
                self.audit.log("gate_input_unavailable", reason="stdin_missing_or_closed")
            return "DENIED: No interactive stdin available (stdin missing or closed)."

        wait_limit = (
            max(0.0, float(timeout_seconds))
            if timeout_seconds is not None
            else self.prompt_timeout_seconds
        )
        clock_fn = self._clock_fn()
        deadline = clock_fn() + wait_limit

        self._request_input_line()

        while True:
            check_failsafe(pya)
            if is_killed(self.kill):
                if self.audit:
                    self.audit.log("gate_aborted_kill")
                return "ABORTED: Kill switch triggered while waiting for human input."

            remaining = deadline - clock_fn()
            step = min(self._chunk_seconds, MAX_ASK_HUMAN_POLL_SECONDS)
            if remaining > 0.0:
                step = min(step, remaining)

            try:
                if self._sleep is not None:
                    kind, payload = self._reply_queue.get(timeout=0.005)
                else:
                    kind, payload = self._reply_queue.get(timeout=max(0.005, step))
            except queue.Empty:
                if self._sleep is not None and remaining > 0.0:
                    self._sleep(step)
                check_failsafe(pya)
                if is_killed(self.kill):
                    if self.audit:
                        self.audit.log("gate_aborted_kill")
                    return "ABORTED: Kill switch triggered while waiting for human input."
                if clock_fn() >= deadline:
                    print(
                        f"[!] Human input timed out after {int(wait_limit)}s: denying by default."
                    )
                    if self.audit:
                        self.audit.log("gate_timeout", timeout_seconds=wait_limit)
                    return f"DENIED: Human input timed out after {int(wait_limit)}s."
                continue

            check_failsafe(pya)
            if is_killed(self.kill):
                if self.audit:
                    self.audit.log("gate_aborted_kill")
                return "ABORTED: Kill switch triggered while waiting for human input."

            if kind == "ok":
                return f"Human replied: {payload}"

            exc = payload
            if isinstance(exc, (EOFError, OSError, RuntimeError, ValueError)):
                print(
                    f"[!] Human input unavailable ({type(exc).__name__}): denying by default."
                )
                if self.audit:
                    self.audit.log("gate_input_unavailable", reason=type(exc).__name__)
                return f"DENIED: Human input unavailable ({type(exc).__name__})."
            raise exc
