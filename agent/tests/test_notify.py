"""Unit tests for the Notifier class and human intervention gating."""
from __future__ import annotations

from typing import Any
import pytest

from core.notify import Notifier


class DummyAudit:
    """Mock audit log recorder for test verification."""

    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    def log(self, event: str, **fields: Any) -> dict[str, Any]:
        """Record event and fields."""
        self.events.append((event, fields))
        return {"event": event, "fields": fields}


def test_push_with_no_topic_returns_false() -> None:
    """Verify push returns False and makes no network call when topic is missing."""
    calls: list[dict[str, Any]] = []
    notifier = Notifier(topic=None, post=lambda *a, **kw: calls.append({"a": a, "kw": kw}))
    assert notifier.push("Notification content") is False
    assert len(calls) == 0

    notifier_empty = Notifier(topic="", post=lambda *a, **kw: calls.append({"a": a, "kw": kw}))
    assert notifier_empty.push("Notification content") is False
    assert len(calls) == 0


def test_push_calls_injected_post_with_redacted_bytes_and_timeout() -> None:
    """Verify push invokes post with UTF-8 bytes, correct endpoint, headers, and timeout."""
    calls: list[dict[str, Any]] = []

    def mock_post(url: str, data: bytes, headers: dict[str, str], timeout: int) -> None:
        calls.append({"url": url, "data": data, "headers": headers, "timeout": timeout})

    notifier = Notifier(topic="urgent-alerts", post=mock_post)
    success = notifier.push("Task completed successfully")

    assert success is True
    assert len(calls) == 1
    assert calls[0]["url"] == "https://ntfy.sh/urgent-alerts"
    assert calls[0]["data"] == b"Task completed successfully"
    assert calls[0]["headers"] == {"Title": "Agent needs you"}
    assert calls[0]["timeout"] == 10


def test_push_handles_network_exceptions_silently() -> None:
    """Verify push catches any exception during HTTP request and returns False."""
    def failing_post(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("Connection dropped")

    notifier = Notifier(topic="error-channel", post=failing_post)
    result = notifier.push("Critical alert")
    assert result is False


def test_ask_human_pushes_logs_gate_and_reads_input() -> None:
    """Verify ask_human triggers push, logs gate event to audit, and reads input."""
    pushed: list[bytes] = []

    def mock_post(url: str, data: bytes, headers: dict[str, str], timeout: int) -> None:
        pushed.append(data)

    audit = DummyAudit()
    input_queue = ["continue execution"]

    def mock_input() -> str:
        return input_queue.pop(0)

    notifier = Notifier(
        topic="approvals",
        post=mock_post,
        input_fn=mock_input,
        audit=audit,
    )

    answer = notifier.ask_human("Approve database reset?")

    assert answer == "Human replied: continue execution"
    assert len(pushed) == 1
    assert pushed[0] == b"Approve database reset?"
    assert len(audit.events) == 1
    event_name, fields = audit.events[0]
    assert event_name == "gate"
    assert fields["trigger"] == "human_notification"
    assert fields["reason"] == "Approve database reset?"


def test_auto_answer_returns_canned_response_without_reading_input() -> None:
    """Verify auto_answer bypasses input_fn entirely."""
    def uncalled_input() -> str:
        raise AssertionError("input_fn must not be called when auto_answer is set")

    notifier = Notifier(
        topic="bypass-test",
        post=lambda *a, **kw: None,
        input_fn=uncalled_input,
        auto_answer="proceed immediately",
    )

    response = notifier.ask_human("Requesting permission")
    assert response == "Human replied: proceed immediately"


def test_push_redacts_api_keys_and_secrets() -> None:
    """Verify sensitive tokens and keys are redacted in the pushed payload."""
    delivered: list[str] = []

    def mock_post(url: str, data: bytes, headers: dict[str, str], timeout: int) -> None:
        delivered.append(data.decode("utf-8"))

    notifier = Notifier(topic="audit-gate", post=mock_post)
    secret_msg = "Google key AIzaSyA12345678901234567890123456789012 and sk-abc123456789012345678901"

    notifier.push(secret_msg)

    assert len(delivered) == 1
    assert "AIza" not in delivered[0]
    assert "sk-" not in delivered[0]
    assert "[REDACTED]" in delivered[0]


def test_push_truncates_payload_to_200_chars() -> None:
    """Verify push caps output at 200 characters limit."""
    delivered: list[str] = []

    def mock_post(url: str, data: bytes, headers: dict[str, str], timeout: int) -> None:
        delivered.append(data.decode("utf-8"))

    notifier = Notifier(topic="long-channel", post=mock_post)
    notifier.push("X" * 350)

    assert len(delivered) == 1
    assert len(delivered[0]) == 200


def test_ask_human_without_audit_object() -> None:
    """Verify ask_human behaves correctly when audit is None."""
    notifier = Notifier(
        topic="no-audit",
        post=lambda *a, **kw: None,
        input_fn=lambda: "manual OK",
        audit=None,
    )
    reply = notifier.ask_human("Prompt message")
    assert reply == "Human replied: manual OK"


def test_lazy_import_requests_when_post_is_none(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify push imports requests lazily only when post is None."""
    import sys
    import core.notify as notify_module

    assert "requests" not in dir(notify_module)

    calls: list[str] = []

    class FakeRequests:
        @staticmethod
        def post(url: str, data: bytes, headers: dict[str, str], timeout: int) -> None:
            calls.append(url)

    monkeypatch.setitem(sys.modules, "requests", FakeRequests)
    notifier = Notifier(topic="lazy-test", post=None)
    assert notifier.push("hello") is True
    assert calls == ["https://ntfy.sh/lazy-test"]


def test_warns_on_default_public_topic() -> None:
    """Verify Notifier warns when configured with well-known public topic (I-012)."""
    with pytest.warns(UserWarning, match="well-known public default topic"):
        Notifier(topic="hush")


def test_generate_random_topic() -> None:
    """Verify generate_random_topic returns secure randomized topic name (I-012)."""
    from core.notify import generate_random_topic

    t1 = generate_random_topic()
    t2 = generate_random_topic()
    assert t1.startswith("hush-")
    assert len(t1) >= 30
    assert t1 != t2


def test_ask_human_fail_closed_on_timeout_and_env_override(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Notifier.ask_human enforces timeout with <=1s poll chunks and denies cleanly on timeout."""
    import threading
    from core.desktop_tools import request_escalation_approval

    class FakeClock:
        def __init__(self) -> None:
            self.now = 0.0
            self.slept: list[float] = []

        def time(self) -> float:
            return self.now

        def sleep(self, dt: float) -> None:
            self.slept.append(dt)
            self.now += dt

    release = threading.Event()

    def hung_input() -> str:
        release.wait(timeout=2.0)
        return "yes"

    try:
        clock = FakeClock()
        audit = DummyAudit()
        notifier = Notifier(
            input_fn=hung_input,
            audit=audit,
            prompt_timeout_seconds=3.5,
            clock=clock.time,
            sleep=clock.sleep,
            pyautogui=False,
        )
        res = notifier.ask_human("Proceed with login?")
        assert res.startswith("DENIED:")
        assert all(dt <= 1.0 for dt in clock.slept)
        assert ("gate_timeout", {"timeout_seconds": 3.5}) in audit.events
        assert "timed out" in capsys.readouterr().out.lower()

        # Env var HUSH_ASK_HUMAN_TIMEOUT configures default when prompt_timeout_seconds omitted.
        monkeypatch.setenv("HUSH_ASK_HUMAN_TIMEOUT", "2.0")
        clock2 = FakeClock()
        notifier_env = Notifier(
            input_fn=hung_input,
            audit=audit,
            clock=clock2.time,
            sleep=clock2.sleep,
            pyautogui=False,
        )
        assert notifier_env.prompt_timeout_seconds == 2.0
        allowed, msg = request_escalation_approval(
            "Enter password now",
            target="browser:claude",
            ask_human=notifier_env.ask_human,
            pyautogui_mod=None,
        )
        assert allowed is False
        assert msg is not None and "BLOCKED:" in msg
    finally:
        release.set()


def test_ask_human_fail_closed_on_eof_oserror_runtime_and_stdin_none(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Notifier.ask_human catches EOFError/OSError/RuntimeError and missing sys.stdin cleanly."""
    import sys
    from core.desktop_tools import request_escalation_approval

    audit = DummyAudit()
    for exc_cls in (EOFError, OSError, RuntimeError):
        def _raising(e: type[BaseException] = exc_cls) -> str:
            raise e("no tty")

        notifier = Notifier(input_fn=_raising, audit=audit, pyautogui=False)
        res = notifier.ask_human("Approve?")
        assert res.startswith("DENIED:")
        assert exc_cls.__name__ in res
        out = capsys.readouterr().out
        assert "denying by default" in out.lower()

        allowed, msg = request_escalation_approval(
            "Enter credentials",
            target="antigravity",
            ask_human=notifier.ask_human,
        )
        assert allowed is False
        assert msg is not None and "BLOCKED:" in msg

    monkeypatch.setattr(sys, "stdin", None)
    notifier_none = Notifier(audit=audit, pyautogui=False)
    res_none = notifier_none.ask_human("Need password?")
    assert res_none.startswith("DENIED:")
    assert "stdin missing or closed" in res_none.lower()
    assert ("gate_input_unavailable", {"reason": "stdin_missing_or_closed"}) in audit.events


def test_ask_human_kill_and_failsafe_abort_during_wait() -> None:
    """Notifier.ask_human polls KillSwitch and check_failsafe in <=1s chunks and aborts immediately."""
    import threading
    from core.desktop_tools import request_escalation_approval

    class FakeKill:
        def __init__(self) -> None:
            self._set = False

        def trigger(self) -> None:
            self._set = True

        def is_set(self) -> bool:
            return self._set

    class FakeClock:
        def __init__(self, on_tick: Any = None) -> None:
            self.now = 0.0
            self.calls = 0
            self.on_tick = on_tick

        def time(self) -> float:
            return self.now

        def sleep(self, dt: float) -> None:
            self.calls += 1
            self.now += dt
            if self.on_tick is not None:
                self.on_tick(self.calls)

    release = threading.Event()

    def blocked_input() -> str:
        release.wait(timeout=2.0)
        return "yes"

    try:
        kill = FakeKill()
        clock = FakeClock(on_tick=lambda n: kill.trigger() if n >= 2 else None)
        audit = DummyAudit()
        notifier = Notifier(
            input_fn=blocked_input,
            audit=audit,
            prompt_timeout_seconds=60.0,
            kill=kill,
            clock=clock.time,
            sleep=clock.sleep,
            pyautogui=False,
        )
        allowed, msg = request_escalation_approval(
            "Enter credentials",
            target="browser:claude",
            ask_human=notifier.ask_human,
            kill=kill,
        )
        assert allowed is False
        assert msg is not None and "kill switch triggered" in msg.lower()
        assert ("gate_aborted_kill", {}) in audit.events

        class FailSafeException(Exception):
            pass

        pya = type(
            "FakePyA",
            (),
            {
                "FAILSAFE": True,
                "failSafeCheck": staticmethod(
                    lambda: (_ for _ in ()).throw(FailSafeException("corner hit"))
                ),
            },
        )()
        notifier_fs = Notifier(
            input_fn=blocked_input,
            prompt_timeout_seconds=60.0,
            pyautogui=pya,
        )
        with pytest.raises(FailSafeException):
            notifier_fs.ask_human("Approve?")
    finally:
        release.set()


def test_ask_human_timeout_reader_cannot_swallow_next_answer() -> None:
    """A late answer arriving after Q1 times out is drained so it never swaps/swallows Q2's answer."""
    import threading

    gate_q1 = threading.Event()
    calls: list[str] = []

    def fake_input() -> str:
        if not calls:
            calls.append("q1")
            gate_q1.wait(timeout=2.0)
            return "stale Q1 answer"
        calls.append("q2")
        return "fresh Q2 answer"

    class FakeClock:
        def __init__(self) -> None:
            self.now = 0.0

        def time(self) -> float:
            return self.now

        def sleep(self, dt: float) -> None:
            self.now += dt

    clock = FakeClock()
    notifier = Notifier(
        input_fn=fake_input,
        prompt_timeout_seconds=0.5,
        clock=clock.time,
        sleep=clock.sleep,
        pyautogui=False,
    )

    try:
        res1 = notifier.ask_human("Question 1?")
        assert res1.startswith("DENIED:")

        # Simulate late Q1 answer completing after timeout, before Q2 begins.
        gate_q1.set()
        assert notifier._reader_thread is not None
        # Wait briefly until the single persistent worker finishes Q1 into queue.
        deadline = __import__("time").monotonic() + 1.0
        while notifier._inflight and __import__("time").monotonic() < deadline:
            __import__("time").sleep(0.01)

        res2 = notifier.ask_human("Question 2?")
        assert res2 == "Human replied: fresh Q2 answer"
        assert calls == ["q1", "q2"]
    finally:
        gate_q1.set()


