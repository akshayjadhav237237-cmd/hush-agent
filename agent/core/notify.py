"""Mobile push notifications and human intervention gating."""

from __future__ import annotations

import os
import queue
import secrets
import sys
import threading
import time
import warnings
from collections.abc import Callable, Mapping
from typing import Any

from core.killswitch import check_failsafe, is_killed, resolve_live_pyautogui

DEFAULT_ASK_HUMAN_TIMEOUT_SECONDS: float = 600.0
MAX_ASK_HUMAN_POLL_SECONDS: float = 1.0

_SYSTEM_GATE_PREFIXES: tuple[str, ...] = (
    "loop breaker alert:",
    "the agent seems stuck:",
    "model generation failed:",
    "non-retryable model error:",
)


def is_system_gate_message(message: str | None) -> bool:
    """Return True for loop-breaker, progress-guard, or fatal/model-error gates."""
    if not isinstance(message, str):
        return False
    low = message.strip().lower()
    return low.startswith(_SYSTEM_GATE_PREFIXES)


def is_scripted_demo_question(message: str | None) -> bool:
    """Allow --demo-answer only on scripted/human questions, never on system gates."""
    return not is_system_gate_message(message)


def is_yes_no_question(message: str | None) -> bool:
    """True for approval questions that end in (yes/no) or [y/N], which a one-tap Yes/No button can answer."""
    if not isinstance(message, str):
        return False
    low = message.lower()
    return "(yes/no)" in low or "[y/n]" in low or "(y/n)" in low


def is_aborted_reply(reply: str | None) -> bool:
    """Return True if an ask_human() reply indicates a KillSwitch abort."""
    return isinstance(reply, str) and reply.startswith("ABORTED:")


def is_denied_reply(reply: str | None) -> bool:
    """Return True if an ask_human() reply indicates fail-closed denial (timeout/EOF/no stdin)."""
    return isinstance(reply, str) and reply.startswith("DENIED:")


def is_denied_or_aborted(reply: str | None) -> bool:
    """Return True if an ask_human() reply is either DENIED or ABORTED."""
    return is_denied_reply(reply) or is_aborted_reply(reply)


class HumanGateHalt(Exception):
    """Raised by non-approval callers when ask_human() returns DENIED or ABORTED."""

    def __init__(self, reply: str) -> None:
        super().__init__(reply)
        self.reply = reply
        self.aborted = is_aborted_reply(reply)


def raise_if_denied_or_aborted(reply: str | None) -> str:
    """Raise HumanGateHalt when reply is DENIED/ABORTED; otherwise return string safely."""
    if is_denied_or_aborted(reply):
        raise HumanGateHalt(str(reply))
    return "" if reply is None else reply


SECURITY_NOTICE: str = (
    "SECURITY NOTICE: ntfy.sh topics are public by default. Anyone who knows or guesses "
    "the topic name can read messages or publish fake prompts. Use a cryptographically secure "
    "random topic or a self-hosted instance with authentication tokens (I-012)."
)

DEFAULT_PUBLIC_TOPICS: frozenset[str] = frozenset(
    {
        "hush",
        "default",
        "test",
        "alerts",
        "notifications",
        "hush-agent",
    }
)


def generate_random_topic(prefix: str = "hush") -> str:
    """Generate a cryptographically randomized private topic name for ntfy."""
    return f"{prefix}-{secrets.token_hex(16)}"


MIN_PHONE_TOPIC_LENGTH = 16


def phone_approve_allowed(topic: str | None, env: Mapping[str, str] | None = None) -> bool:
    """Phone Yes/No buttons are only safe on a private topic: anyone who knows a topic can read and publish to it.

    So they are off for the well-known default names and for short topics that could be guessed, and
    ``HUSH_PHONE_APPROVE=0`` turns them off.
    """
    values: Mapping[str, str] = os.environ if env is None else env
    if values.get("HUSH_PHONE_APPROVE", "1").strip().lower() in {"0", "false", "no", "off"}:
        return False
    name = (topic or "").strip()
    return len(name) >= MIN_PHONE_TOPIC_LENGTH and name.lower() not in DEFAULT_PUBLIC_TOPICS


class NtfyReplySource:
    """Reads a Yes/No answer tapped on the phone (an ntfy action button that posts to a one-run reply topic).

    Only the exact words "yes" and "no" are accepted, and only messages that arrived after the question opened.
    It is polled from the question loop, so it asks ntfy at most once per ``min_interval`` seconds.
    """

    def __init__(
        self,
        reply_topic: str,
        *,
        get: Callable[..., Any] | None = None,
        auth_token: str | None = None,
        clock: Callable[[], float] = time.time,
        min_interval: float = 2.0,
        timeout: int = 5,
    ) -> None:
        self.reply_topic = reply_topic
        self.get = get
        self.auth_token = auth_token
        self._clock = clock
        self.min_interval = min_interval
        self.timeout = timeout
        self._armed_at: float | None = None
        self._last_poll = 0.0
        self._seen: set[str] = set()

    @property
    def url(self) -> str:
        return f"https://ntfy.sh/{self.reply_topic}"

    def arm(self) -> None:
        """A question just opened: only answers from now on count."""
        self._armed_at = self._clock()
        self._last_poll = 0.0

    def disarm(self) -> None:
        self._armed_at = None

    def __call__(self) -> str | None:
        armed_at = self._armed_at
        if armed_at is None:
            return None
        now = self._clock()
        if self._last_poll and now - self._last_poll < self.min_interval:
            return None
        self._last_poll = now
        get_fn = self.get
        if get_fn is None:
            import requests

            get_fn = requests.get
        headers = {"Authorization": f"Bearer {self.auth_token}"} if self.auth_token else {}
        try:
            response = get_fn(
                f"{self.url}/json",
                params={"poll": "1", "since": str(int(armed_at))},
                headers=headers,
                timeout=self.timeout,
            )
            text = response.text
        except Exception:  # noqa: BLE001 - no network must not stop the other ways of answering
            return None
        return self._parse(text, armed_at)

    def _parse(self, text: str, armed_at: float) -> str | None:
        import json

        for line in str(text).splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict) or event.get("event") != "message":
                continue
            ident = str(event.get("id", ""))
            if ident in self._seen:
                continue
            self._seen.add(ident)
            if float(event.get("time", 0) or 0) < int(armed_at):
                continue
            answer = str(event.get("message", "")).strip().lower()
            if answer in {"yes", "no"}:
                return answer
        return None


class Notifier:
    """Manages push notifications to ntfy.sh and human interaction gates."""

    def __init__(
        self,
        topic: str | None = None,
        post: Callable[..., Any] | None = None,
        input_fn: Callable[[], str] = input,
        auto_answer: str | None = None,
        auto_answer_filter: Callable[[str], bool] | None = None,
        audit: Any | None = None,
        auth_token: str | None = None,
        timeout: int = 10,
        prompt_timeout_seconds: float | None = None,
        kill: Any | None = None,
        clock: Callable[[], float] | None = None,
        sleep: Callable[[float], None] | None = None,
        pyautogui: Any | None = None,
        chunk_seconds: float = 0.25,
        get: Callable[..., Any] | None = None,
        phone_approve: bool | None = None,
        quiet: bool = False,
        quiet_digest_interval: float | None = None,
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
        self.auto_answer_filter = auto_answer_filter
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
        self._reader_thread: threading.Thread | None = None
        self._inflight = False
        # Other places a person can answer from while a question is open (the overlay window, a phone). Each
        # source returns a reply string, or None while there is none yet. on_question / on_answered let the
        # overlay show and clear the question.
        self.answer_sources: list[Callable[[], str | None]] = []
        self.on_question: Callable[[str, bool], None] | None = None
        self.on_answered: Callable[[], None] | None = None
        # Yes/No buttons on the phone notification: the buttons post to a random reply topic made for this run.
        self.reply_source: NtfyReplySource | None = None
        enabled = phone_approve_allowed(topic) if phone_approve is None else phone_approve
        if topic and enabled:
            self.reply_source = NtfyReplySource(
                f"{topic.strip()}-reply-{secrets.token_hex(16)}", get=get, auth_token=auth_token
            )
            self.answer_sources.append(self.reply_source)
        # Quiet mode batches non-urgent prompts into one digest; real blockers still interrupt immediately.
        self.quiet = bool(quiet)
        self.quiet_digest_interval = quiet_digest_interval
        from core.quiet_mode import QuietQueue

        self.quiet_queue: QuietQueue = QuietQueue()

    @staticmethod
    def _resolve_prompt_timeout(override: float | None) -> float:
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

    def _pyautogui(self) -> Any | None:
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

    def _yes_no_actions(self) -> str | None:
        if self.reply_source is None:
            return None
        url = self.reply_source.url
        return (
            f"http, Yes, {url}, method=POST, body=yes, clear=true; "
            f"http, No, {url}, method=POST, body=no, clear=true"
        )

    def _send_ntfy(
        self,
        message: str,
        *,
        title: str = "Agent needs you",
        include_yes_no: bool = False,
    ) -> bool:
        """Send one redacted message to ntfy.sh with private-topic Yes/No guards."""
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

        headers = {"Title": title}
        if self.auth_token:
            headers["Authorization"] = f"Bearer {self.auth_token}"
        if include_yes_no:
            actions = self._yes_no_actions()
            if actions:
                headers["Actions"] = actions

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

    def push(self, message: str) -> bool:
        """Push a notification to ntfy.sh with secret redaction and 200 char limit.

        Non-blocking and never raises on failure. In quiet mode, non-blocker
        messages are queued into the digest instead of sent immediately.
        """
        if self.quiet:
            from core.quiet_mode import is_blocker

            if not is_blocker(message):
                item = self.quiet_queue.enqueue(message, source="push")
                if self.audit:
                    from core.audit import redact

                    self.audit.log(
                        "quiet_queued",
                        item_id=item.item_id,
                        urgency=item.urgency,
                        yes_no=item.yes_no,
                        reason=redact(message, limit=200),
                    )
                return bool(self.topic)

        return self._send_ntfy(
            message,
            title="Agent needs you",
            include_yes_no=is_yes_no_question(message),
        )

    def flush_digest(
        self,
        *,
        prompt_for_reply: bool = False,
        timeout_seconds: float | None = None,
    ) -> str:
        """Drain the quiet queue, print and audit the grouped digest, and push one ntfy summary.

        When ``prompt_for_reply`` is True and the digest has Yes/No items, arms the
        private reply source and waits for a grouped Yes/No answer.
        """
        items = self.quiet_queue.drain()
        if not items:
            return ""

        from core.quiet_mode import format_digest, has_yes_no, urgency_counts

        terminal_digest = format_digest(items, for_ntfy=False)
        ntfy_digest = format_digest(items, for_ntfy=True, limit=200)
        needs_yn = has_yes_no(items)

        print(f"\n{terminal_digest}\n")
        if self.audit:
            self.audit.log(
                "quiet_digest",
                count=len(items),
                urgency_counts=urgency_counts(items),
                has_yes_no=needs_yn,
                digest=terminal_digest[:500],
            )

        self._send_ntfy(
            ntfy_digest,
            title=f"Quiet digest ({len(items)} items)",
            include_yes_no=needs_yn,
        )

        if prompt_for_reply and needs_yn:
            self._announce("Grouped digest? (yes/no)")
            try:
                return self._ask_human(terminal_digest, timeout_seconds=timeout_seconds, push_first=False)
            finally:
                self._announce(None)

        return terminal_digest

    def _poll_answer_sources(self) -> str | None:
        for source in list(self.answer_sources):
            try:
                reply = source()
            except Exception:  # noqa: BLE001 - one broken channel must not stop the others or the run
                continue
            if isinstance(reply, str) and reply.strip():
                return reply.strip()
        return None

    def _announce(self, message: str | None) -> None:
        source = self.reply_source
        if source is not None:
            if message is not None and is_yes_no_question(message):
                source.arm()
            else:
                source.disarm()
        try:
            if message is None:
                if self.on_answered is not None:
                    self.on_answered()
            elif self.on_question is not None:
                self.on_question(message, is_yes_no_question(message))
        except Exception:  # noqa: BLE001 - a view problem must never decide the answer
            pass

    def ask_human(self, message: str, *, timeout_seconds: float | None = None) -> str:
        """Alert human operator via push, log gate event, and obtain reply safely.

        Polls in bounded chunks (<= 1.0s) checking KillSwitch and mouse failsafe,
        enforces a prompt timeout, and fails closed (DENIED) on timeout or unavailable stdin.
        In quiet mode, non-blocker questions are queued into the digest; real blockers
        always interrupt immediately.
        """
        if self.quiet:
            from core.quiet_mode import is_blocker

            if not is_blocker(message):
                item = self.quiet_queue.enqueue(message, source="ask_human")
                if self.audit:
                    from core.audit import redact

                    self.audit.log(
                        "quiet_queued",
                        item_id=item.item_id,
                        urgency=item.urgency,
                        yes_no=item.yes_no,
                        reason=redact(message, limit=200),
                    )
                return f"DEFERRED: Queued for quiet digest (#{item.item_id}, urgency={item.urgency})."

        self._announce(message)
        try:
            return self._ask_human(message, timeout_seconds=timeout_seconds)
        finally:
            self._announce(None)

    def _ask_human(self, message: str, *, timeout_seconds: float | None = None, push_first: bool = True) -> str:
        if push_first:
            self._send_ntfy(
                message,
                title="Agent needs you",
                include_yes_no=is_yes_no_question(message),
            )
        print(f"\n[!] ATTENTION NEEDED: {message}\n")
        if self.audit:
            self.audit.log("gate", trigger="human_notification", reason=message[:200])
        if self.auto_answer is not None:
            allowed = is_scripted_demo_question(message) and (
                self.auto_answer_filter is None or bool(self.auto_answer_filter(message))
            )
            if allowed:
                return f"Human replied: {self.auto_answer}"
            print("[!] Skipping auto-answer for system/non-scripted gate.")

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

        wait_limit = max(0.0, float(timeout_seconds)) if timeout_seconds is not None else self.prompt_timeout_seconds
        clock_fn = self._clock_fn()
        deadline = clock_fn() + wait_limit

        self._request_input_line()

        while True:
            check_failsafe(pya)
            if is_killed(self.kill):
                if self.audit:
                    self.audit.log("gate_aborted_kill")
                return "ABORTED: Kill switch triggered while waiting for human input."

            external = self._poll_answer_sources()
            if external is not None:
                if self.audit:
                    self.audit.log("gate_answered_elsewhere")
                return f"Human replied: {external}"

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
                    print(f"[!] Human input timed out after {int(wait_limit)}s: denying by default.")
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
                print(f"[!] Human input unavailable ({type(exc).__name__}): denying by default.")
                if self.audit:
                    self.audit.log("gate_input_unavailable", reason=type(exc).__name__)
                return f"DENIED: Human input unavailable ({type(exc).__name__})."
            raise exc
