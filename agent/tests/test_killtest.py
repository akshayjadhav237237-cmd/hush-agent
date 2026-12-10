"""Mocked unit tests for --selftest killtest wait and approval-gate modes."""

from __future__ import annotations

import json
import os
from typing import Any
from unittest.mock import MagicMock, patch

import pytest


class FailSafeException(Exception):
    pass


def test_killtest_wait_kill_failsafe_timeout_and_latency(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Wait-mode killtest maps kill/failsafe/timeout to exit codes, prints/records latency, and stays passive."""
    import core.selftest as st
    from core import constants
    from core.desktop_session import DesktopSessionInfo

    monkeypatch.setattr(
        st,
        "get_desktop_session",
        lambda: DesktopSessionInfo(
            platform="win32",
            session_id=1,
            session_name="Console",
            desktop_name="Default",
            interactive=True,
            detail="session=1, SESSIONNAME=Console, desktop=Default",
        ),
    )

    # 1. Kill triggered during wait -> EXIT_KILL (3) with < 1s latency in JSON
    clock_now = [0.0]
    callbacks: list[Any] = []

    class FakeKill:
        def __init__(self) -> None:
            self.flag = False
            self.checks = 0

        def add_callback(self, cb: Any) -> None:
            callbacks.append(cb)

        def is_set(self) -> bool:
            self.checks += 1
            return self.flag

    kill = FakeKill()

    def fake_sleep_trigger_on_3rd(sec: float) -> None:
        clock_now[0] += sec
        if abs(clock_now[0] - 1.5) < 1e-6:
            kill.flag = True
            for cb in callbacks:
                cb()
            clock_now[0] += 0.25  # 0.25s detection-to-loop-exit latency

    monkeypatch.setitem(
        st.RUNNERS,
        "killtest",
        lambda kill=None, _meta=None: st.check_killtest(
            kill=kill,
            timeout_seconds=60.0,
            sleep=fake_sleep_trigger_on_3rd,
            clock=lambda: clock_now[0],
            pyautogui=False,
            _meta=_meta,
        ),
    )
    out_kill = tmp_path / "kill"
    code_kill = st.run_selftest("killtest", out_dir=str(out_kill), kill=kill)
    assert code_kill == constants.EXIT_KILL
    stdout_kill = capsys.readouterr().out
    assert "Waiting up to 60s." in stdout_kill
    assert "reaction latency:" in stdout_kill.lower()
    kill_json = json.loads((out_kill / os.listdir(out_kill)[0]).read_text(encoding="utf-8"))
    assert kill_json["outcome"] == "kill"
    assert kill_json["latency_seconds"] == pytest.approx(0.25, abs=1e-4)
    assert kill_json["desktop_session"]["desktop_name"] == "Default"
    assert kill_json["timestamp"]

    # 2. Failsafe raised mid-wait -> EXIT_FAILSAFE (2) with latency recorded
    clock_fs = [0.0]

    class FakePyAutoGUI:
        FAILSAFE = True
        calls = 0

        def failSafeCheck(self) -> None:
            self.calls += 1
            if self.calls >= 3:
                clock_fs[0] += 0.1
                raise FailSafeException("corner slam")

    def fake_sleep_fs(sec: float) -> None:
        clock_fs[0] += sec

    monkeypatch.setitem(
        st.RUNNERS,
        "killtest",
        lambda kill=None, _meta=None: st.check_killtest(
            kill=kill,
            timeout_seconds=60.0,
            sleep=fake_sleep_fs,
            clock=lambda: clock_fs[0],
            pyautogui=FakePyAutoGUI(),
            _meta=_meta,
        ),
    )
    out_fs = tmp_path / "failsafe"
    code_fs = st.run_selftest("killtest", out_dir=str(out_fs), kill=MagicMock(is_set=lambda: False))
    assert code_fs == constants.EXIT_FAILSAFE
    capsys.readouterr()
    fs_json = json.loads((out_fs / os.listdir(out_fs)[0]).read_text(encoding="utf-8"))
    assert fs_json["outcome"] == "failsafe"
    assert isinstance(fs_json["latency_seconds"], float)
    assert fs_json["latency_seconds"] < 1.0

    # 3. Full timeout -> EXIT_KILLTEST_TIMEOUT (7) + "no kill or failsafe observed"
    clock_to = [0.0]

    def fake_sleep_to(sec: float) -> None:
        clock_to[0] += sec

    monkeypatch.setitem(
        st.RUNNERS,
        "killtest",
        lambda kill=None, _meta=None: st.check_killtest(
            kill=kill,
            timeout_seconds=3.0,
            sleep=fake_sleep_to,
            clock=lambda: clock_to[0],
            pyautogui=False,
            _meta=_meta,
        ),
    )
    out_to = tmp_path / "timeout"
    code_to = st.run_selftest("killtest", out_dir=str(out_to), kill=MagicMock(is_set=lambda: False))
    assert code_to == constants.EXIT_KILLTEST_TIMEOUT
    assert code_to not in (
        0,
        constants.EXIT_ERROR,
        constants.EXIT_FAILSAFE,
        constants.EXIT_KILL,
        constants.EXIT_HUMAN_TIMEOUT,
    )
    assert "no kill or failsafe observed" in capsys.readouterr().out
    to_json = json.loads((out_to / os.listdir(out_to)[0]).read_text(encoding="utf-8"))
    assert to_json["outcome"] == "timeout"
    assert to_json["latency_seconds"] is None


def test_killtest_refuses_non_interactive_and_has_no_browser_desktop_network_side_effects(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """killtest refuses off Default desktop and never invokes browser, mouse/keyboard clicks, or network APIs."""
    import core.selftest as st
    from core import cli as cli_mod
    from core import constants
    from core.desktop_session import DesktopSessionInfo

    monkeypatch.delenv("HUSH_ALLOW_NON_INTERACTIVE", raising=False)
    isolated = DesktopSessionInfo(
        platform="win32",
        session_id=3,
        session_name="Console",
        desktop_name="exebox-ISOLATED",
        interactive=False,
        detail="session=3, SESSIONNAME=Console, desktop=exebox-ISOLATED",
    )
    monkeypatch.setattr("core.desktop_session.get_desktop_session", lambda: isolated)
    monkeypatch.setattr(st, "get_desktop_session", lambda: isolated)

    # 1. CLI guard rejects before starting KillSwitch or touching DPI
    with patch("core.killswitch.KillSwitch") as mock_ks, patch("core.dpi.make_dpi_aware") as mock_dpi:
        assert cli_mod.main(["--selftest", "killtest"]) == constants.EXIT_NO_INTERACTIVE_DESKTOP
    mock_ks.assert_not_called()
    mock_dpi.assert_not_called()
    assert "isolated desktop (exebox-ISOLATED)" in capsys.readouterr().out

    # 2. Direct run_selftest("killtest") also refuses on non-interactive desktop
    assert st.run_selftest("killtest", out_dir=str(tmp_path)) == constants.EXIT_NO_INTERACTIVE_DESKTOP

    # 3. Interactive execution invokes KillSwitch cleanly and never touches Chrome/Antigravity/mouse/network
    interactive = DesktopSessionInfo(
        platform="win32",
        session_id=1,
        session_name="Console",
        desktop_name="Default",
        interactive=True,
        detail="session=1, SESSIONNAME=Console, desktop=Default",
    )
    monkeypatch.setattr("core.desktop_session.get_desktop_session", lambda: interactive)
    monkeypatch.setattr(st, "get_desktop_session", lambda: interactive)
    monkeypatch.setattr(st, "AGENT_DIR", str(tmp_path / "agent"))

    class _FakeKill:
        def start(self) -> bool:
            return True

        def stop(self) -> None:
            pass

        def add_callback(self, _cb: Any) -> None:
            pass

        def is_set(self) -> bool:
            return True

    with (
        patch("core.dpi.make_dpi_aware", return_value="ok"),
        patch("core.killswitch.KillSwitch", return_value=_FakeKill()),
        patch("core.browser_driver.BrowserDriver") as mock_bd,
        patch("core.antigravity_driver.AntigravityDriver") as mock_ag,
        patch("core.desktop_tools.DesktopTools") as mock_dt,
        patch("requests.post") as mock_req,
        patch("google.genai.Client") as mock_genai,
    ):
        code = cli_mod.main(["--selftest", "killtest"])
    assert code == constants.EXIT_KILL
    mock_bd.assert_not_called()
    mock_ag.assert_not_called()
    mock_dt.assert_not_called()
    mock_req.assert_not_called()
    mock_genai.assert_not_called()


def test_killtest_gate_outcomes_kill_failsafe_deny_approve_timeout(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Gate-mode killtest tests kill, failsafe, typed n, typed y, and HUSH_ASK_HUMAN_TIMEOUT via real Notifier."""
    import threading

    import core.selftest as st
    from core import constants
    from core.desktop_session import DesktopSessionInfo

    monkeypatch.setattr(
        st,
        "get_desktop_session",
        lambda: DesktopSessionInfo(
            platform="win32",
            session_id=1,
            session_name="Console",
            desktop_name="Default",
            interactive=True,
            detail="session=1, SESSIONNAME=Console, desktop=Default",
        ),
    )

    def _run_gate_case(name: str, **kwargs: Any) -> tuple[int, dict[str, Any], str]:
        kill_arg = kwargs.pop("kill_arg", None)
        monkeypatch.setitem(
            st.RUNNERS,
            "killtest_gate",
            lambda kill=None, _meta=None: st.check_killtest_gate(
                kill=kill,
                _meta=_meta,
                **kwargs,
            ),
        )
        sub_dir = tmp_path / name
        code = st.run_selftest("killtest_gate", out_dir=str(sub_dir), kill=kill_arg)
        payload = json.loads((sub_dir / os.listdir(sub_dir)[0]).read_text(encoding="utf-8"))
        return code, payload, capsys.readouterr().out

    # 1. Kill triggered inside Notifier.ask_human -> "ABORTED" -> EXIT_KILL (3)
    block_abort = threading.Event()
    now_kill = [0.0]
    kill_cb: list[Any] = []

    class _KillDuringGate:
        flag = False

        def add_callback(self, cb: Any) -> None:
            kill_cb.append(cb)

        def is_set(self) -> bool:
            return self.flag

    k_obj = _KillDuringGate()

    def _sleep_kill(sec: float) -> None:
        now_kill[0] += sec
        if now_kill[0] >= 0.5:
            k_obj.flag = True
            for cb in kill_cb:
                cb()
            now_kill[0] += 0.15

    code_k, js_k, out_k = _run_gate_case(
        "gate_kill",
        kill_arg=k_obj,
        input_fn=lambda: (block_abort.wait(2.0), "y")[1],
        sleep=_sleep_kill,
        clock=lambda: now_kill[0],
        pyautogui=False,
    )
    block_abort.set()
    assert code_k == constants.EXIT_KILL
    assert js_k["outcome"] == "kill"
    assert js_k["latency_seconds"] == pytest.approx(0.15, abs=1e-4)
    assert "Type nothing; press Ctrl+Alt+K" in out_k

    # 2. Failsafe during Notifier.ask_human -> EXIT_FAILSAFE (2)
    block_fs = threading.Event()
    now_fs = [0.0]

    class _GatePyAutoGUI:
        FAILSAFE = True
        calls = 0

        def failSafeCheck(self) -> None:
            self.calls += 1
            if self.calls >= 3:
                raise FailSafeException("corner")

    def _sleep_fs(sec: float) -> None:
        now_fs[0] += sec

    code_fs, js_fs, _ = _run_gate_case(
        "gate_failsafe",
        kill_arg=MagicMock(is_set=lambda: False),
        input_fn=lambda: (block_fs.wait(2.0), "y")[1],
        sleep=_sleep_fs,
        clock=lambda: now_fs[0],
        pyautogui=_GatePyAutoGUI(),
    )
    block_fs.set()
    assert code_fs == constants.EXIT_FAILSAFE
    assert js_fs["outcome"] == "failsafe"
    assert isinstance(js_fs["latency_seconds"], float)

    # 3. Typed "n" -> exit 0 + "gate denied correctly"
    code_n, js_n, out_n = _run_gate_case(
        "gate_deny",
        kill_arg=MagicMock(is_set=lambda: False),
        input_fn=lambda: "n",
        sleep=None,
        clock=lambda: 10.0,
        pyautogui=False,
    )
    assert code_n == 0
    assert js_n["outcome"] == "denied"
    assert "gate denied correctly" in out_n

    # 4. Typed "y" -> exit 0 + "gate approved", nothing sent
    with (
        patch("core.browser_driver.BrowserDriver") as mock_bd,
        patch("core.antigravity_driver.AntigravityDriver") as mock_ag,
        patch("core.desktop_tools.DesktopTools") as mock_dt,
    ):
        code_y, js_y, out_y = _run_gate_case(
            "gate_approve",
            kill_arg=MagicMock(is_set=lambda: False),
            input_fn=lambda: "y",
            sleep=None,
            clock=lambda: 10.0,
            pyautogui=False,
        )
    assert code_y == 0
    assert js_y["outcome"] == "approved"
    assert "gate approved" in out_y
    mock_bd.assert_not_called()
    mock_ag.assert_not_called()
    mock_dt.assert_not_called()

    # 5. Timeout respecting HUSH_ASK_HUMAN_TIMEOUT -> "DENIED" -> EXIT_HUMAN_TIMEOUT (5)
    monkeypatch.setenv("HUSH_ASK_HUMAN_TIMEOUT", "1.5")
    block_to = threading.Event()
    now_to = [0.0]

    def _sleep_to(sec: float) -> None:
        now_to[0] += sec

    code_to, js_to, out_to = _run_gate_case(
        "gate_timeout",
        kill_arg=MagicMock(is_set=lambda: False),
        input_fn=lambda: (block_to.wait(2.0), "")[1],
        sleep=_sleep_to,
        clock=lambda: now_to[0],
        pyautogui=False,
    )
    block_to.set()
    assert code_to == constants.EXIT_HUMAN_TIMEOUT
    assert js_to["outcome"] == "timeout"
    assert "DENIED:" in out_to


def test_killtest_gate_cli_dispatch_extra_arg_error_and_non_interactive_guard(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CLI parses '--selftest killtest gate', rejects stray args, and enforces interactive guard."""
    from core import cli as cli_mod
    from core import constants
    from core.desktop_session import DesktopSessionInfo

    parsed_gate = cli_mod.parse_args(["--selftest", "killtest", "gate"])
    assert parsed_gate.selftest == "killtest_gate"
    assert parsed_gate.idea == []

    assert cli_mod.main(["--selftest", "killtest", "bogus"]) == constants.EXIT_ERROR
    assert "Unknown --selftest killtest subcommand" in capsys.readouterr().out

    monkeypatch.delenv("HUSH_ALLOW_NON_INTERACTIVE", raising=False)
    monkeypatch.setattr(
        "core.desktop_session.get_desktop_session",
        lambda: DesktopSessionInfo(
            platform="win32",
            session_id=3,
            session_name="Console",
            desktop_name="exebox-NOPE",
            interactive=False,
            detail="session=3, SESSIONNAME=Console, desktop=exebox-NOPE",
        ),
    )
    with patch("core.selftest.run_selftest") as mock_st:
        assert cli_mod.main(["--selftest", "killtest", "gate"]) == constants.EXIT_NO_INTERACTIVE_DESKTOP
    mock_st.assert_not_called()
    assert "isolated desktop (exebox-NOPE)" in capsys.readouterr().out

    monkeypatch.setenv("HUSH_ALLOW_NON_INTERACTIVE", "1")
    with (
        patch("core.dpi.make_dpi_aware", return_value="ok"),
        patch("core.killswitch.KillSwitch") as mock_ks_cls,
        patch("core.selftest.run_selftest", return_value=0) as mock_st,
    ):
        fake_ks = MagicMock()
        fake_ks.is_set.return_value = False
        mock_ks_cls.return_value = fake_ks
        assert cli_mod.main(["--selftest", "killtest", "gate"]) == 0
    mock_st.assert_called_once_with("killtest_gate", kill=fake_ks)
