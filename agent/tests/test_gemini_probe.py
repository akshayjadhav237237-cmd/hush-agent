"""Mocked unit tests for Gemini API diagnostic probing, retries, classification, and JSON evidence."""

from __future__ import annotations

import json
import os
import ssl
import types
from typing import Any

import pytest


def _runtime_fake_key() -> str:
    return "AIza" + "SyMockKey_" + "AlphaBetaGamma1234567890"


def _runtime_aq_key() -> str:
    return "AQ." + "Ab8RN6MockTokenForTesting" + "123456"


def test_gemini_probe_classifies_all_error_types_and_never_leaks_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ClientError, ServerError, network/TLS, and generic errors map to exact status/detail/hints with redaction."""
    from google.genai import errors as genai_errors

    from core.gemini_probe import OVERLOADED_5XX_HINT, probe_gemini_model

    fake_key = _runtime_fake_key()
    aq_key = _runtime_aq_key()
    sleep_calls: list[float] = []

    cases = [
        (
            genai_errors.ClientError(
                401,
                {"error": {"code": 401, "message": f"Unauthorized key={fake_key}", "status": "UNAUTHENTICATED"}},
            ),
            "FAIL",
            401,
            "auth_invalid_key",
            "rejected",
            "ClientError",
            "UNAUTHENTICATED",
        ),
        (
            genai_errors.ClientError(
                403,
                {"error": {"code": 403, "message": "Permission denied for key", "status": "PERMISSION_DENIED"}},
            ),
            "FAIL",
            403,
            "auth_invalid_key",
            "rejected",
            "ClientError",
            "PERMISSION_DENIED",
        ),
        (
            genai_errors.ClientError(
                400,
                {"error": {"code": 400, "message": f"API key not valid ({aq_key})", "status": "INVALID_ARGUMENT"}},
            ),
            "FAIL",
            400,
            "auth_invalid_key",
            "rejected",
            "ClientError",
            "INVALID_ARGUMENT",
        ),
        (
            genai_errors.ClientError(
                404,
                {
                    "error": {
                        "code": 404,
                        "message": "Model gemini-old is no longer available to new users",
                        "status": "NOT_FOUND",
                    }
                },
            ),
            "FAIL",
            404,
            "model_not_found",
            "list available models",
            "ClientError",
            "NOT_FOUND",
        ),
        (
            genai_errors.ClientError(
                429,
                {"error": {"code": 429, "message": "Quota exceeded for project", "status": "RESOURCE_EXHAUSTED"}},
            ),
            "WARN",
            429,
            "rate_limited",
            "quota or rate limit",
            "ClientError",
            "RESOURCE_EXHAUSTED",
        ),
        (
            ssl.SSLCertVerificationError("certificate verify failed"),
            "FAIL",
            None,
            "network_error",
            "network or tls",
            "SSLCertVerificationError",
            None,
        ),
        (
            ConnectionError("Temporary connection failure"),
            "FAIL",
            None,
            "network_error",
            "network or tls",
            "ConnectionError",
            None,
        ),
    ]

    for exc, exp_status, exp_code, exp_cls, hint_needle, exc_name, status_str in cases:

        class _FailModels:
            def __init__(self, err: BaseException) -> None:
                self._err = err

            def generate_content(self, **kw: Any) -> Any:
                raise self._err

        fake_client = types.SimpleNamespace(models=_FailModels(exc))
        res = probe_gemini_model(
            fake_client,
            model="gemma-4-26b-a4b-it",
            api_key=fake_key,
            sleep=sleep_calls.append,
        )
        assert res.status == exp_status
        assert res.status_code == exp_code
        assert res.classification == exp_cls
        assert exc_name in res.detail
        if exp_code is not None:
            assert str(exp_code) in res.detail
        if status_str is not None:
            assert status_str in res.detail
        assert hint_needle in (res.hint or "").lower()
        assert fake_key not in res.detail and aq_key not in res.detail
        assert fake_key not in (res.hint or "") and aq_key not in (res.hint or "")
        assert sleep_calls == []

    # 503 UNAVAILABLE retries up to 3 times (4 total calls), caps wait <= 15s, returns WARN
    calls_503 = 0

    class _OverloadedModels:
        def generate_content(self, **kw: Any) -> Any:
            nonlocal calls_503
            calls_503 += 1
            raise genai_errors.ServerError(
                503,
                {
                    "error": {
                        "code": 503,
                        "message": f"model is currently experiencing high demand token={fake_key}",
                        "status": "UNAVAILABLE",
                    }
                },
            )

    res_503 = probe_gemini_model(
        types.SimpleNamespace(models=_OverloadedModels()),
        model="gemma-4-26b-a4b-it",
        api_key=fake_key,
        sleep=sleep_calls.append,
    )
    assert calls_503 == 4  # 1 initial + 3 retries
    assert len(sleep_calls) == 3
    assert sum(sleep_calls) <= 15.0
    assert res_503.status == "WARN"
    assert res_503.status_code == 503
    assert res_503.classification == "transient_server_error"
    assert "ServerError" in res_503.detail
    assert "503" in res_503.detail
    assert "UNAVAILABLE" in res_503.detail
    assert res_503.hint == OVERLOADED_5XX_HINT
    assert fake_key not in res_503.detail


def test_gemini_probe_503_recovers_on_second_attempt_with_pass() -> None:
    """503 on first attempt followed by success on second attempt returns PASS."""
    from google.genai import errors as genai_errors

    from core.gemini_probe import probe_gemini_model

    sleeps: list[float] = []
    attempts = 0

    class _FlakyModels:
        def generate_content(self, **kw: Any) -> Any:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise genai_errors.ServerError(
                    503,
                    {"error": {"code": 503, "message": "high demand", "status": "UNAVAILABLE"}},
                )
            return types.SimpleNamespace(text="OK")

    res = probe_gemini_model(
        types.SimpleNamespace(models=_FlakyModels()),
        model="gemma-4-26b-a4b-it",
        sleep=sleeps.append,
    )
    assert attempts == 2
    assert len(sleeps) == 1
    assert res.status == "PASS"
    assert res.status_code == 200
    assert res.classification == "ok"
    assert res.attempts == 2


def test_doctor_and_selftest_record_api_probe_metadata_without_key_leak(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """doctor_{stamp}.json and selftest_{stamp}.json store status_code and classification safely."""
    from google.genai import errors as genai_errors

    import core.doctor as doc_mod
    import core.selftest as st

    fake_key = _runtime_fake_key()
    monkeypatch.setenv("GEMINI_API_KEY", fake_key)

    class _Always503Client:
        def __init__(self, api_key: str) -> None:
            assert api_key == fake_key
            self.models = self

        def generate_content(self, **kw: Any) -> Any:
            raise genai_errors.ServerError(
                503,
                {"error": {"code": 503, "message": f"overloaded for {fake_key}", "status": "UNAVAILABLE"}},
            )

    monkeypatch.setattr("google.genai.Client", _Always503Client)
    monkeypatch.setattr(doc_mod.time, "sleep", lambda _s: None)
    monkeypatch.setattr(st.time, "sleep", lambda _s: None)

    # Mock non-API hardware/desktop checks in run_doctor for fast hermetic execution
    from core.desktop_session import DesktopSessionInfo

    monkeypatch.setattr(
        doc_mod,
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
    monkeypatch.setattr(
        doc_mod,
        "_check_ntfy",
        lambda: {"name": "Push Notifications (ntfy.sh)", "status": "WARN", "detail": "unset", "fix_hint": None},
    )
    monkeypatch.setattr(
        doc_mod,
        "_check_display_and_dpi",
        lambda: (
            {"name": "Display Scaling & DPI", "status": "PASS", "detail": "ok", "fix_hint": None},
            {"name": "Monitor Count", "status": "PASS", "detail": "1", "fix_hint": None},
        ),
    )
    monkeypatch.setattr(
        doc_mod,
        "_check_screenshot_capture",
        lambda: {"name": "Screenshot Capture", "status": "PASS", "detail": "ok", "fix_hint": None},
    )
    monkeypatch.setattr(
        doc_mod,
        "_check_keyboard_hook",
        lambda desktop_info=None: {
            "name": "Emergency Kill Hotkey (Ctrl+Alt+K)",
            "status": "PASS",
            "detail": "ok",
            "fix_hint": None,
        },
    )
    monkeypatch.setattr(
        doc_mod,
        "_check_pyautogui_failsafe",
        lambda desktop_info=None: {
            "name": "Mouse-Corner Hardware Failsafe",
            "status": "PASS",
            "detail": "ok",
            "fix_hint": None,
        },
    )
    monkeypatch.setattr(
        doc_mod, "_check_chrome", lambda: {"name": "Google Chrome", "status": "PASS", "detail": "ok", "fix_hint": None}
    )
    monkeypatch.setattr(
        doc_mod, "_check_clipboard", lambda: {"name": "Clipboard", "status": "PASS", "detail": "ok", "fix_hint": None}
    )
    monkeypatch.setattr(
        doc_mod,
        "_check_antigravity",
        lambda: {"name": "Antigravity CLI", "status": "PASS", "detail": "ok", "fix_hint": None},
    )
    monkeypatch.setattr(
        doc_mod, "_check_graphify", lambda: {"name": "Graphify", "status": "PASS", "detail": "ok", "fix_hint": None}
    )

    ver_dir = tmp_path / "ver_doc"
    doc_code, doc_payload = doc_mod.run_doctor(str(tmp_path), verification_dir=str(ver_dir))
    assert doc_code == 0  # WARN does not fail overall exit code when no FAIL check exists
    gem_row = next(c for c in doc_payload["checks"] if c["name"] == "Gemini API Credentials")
    assert gem_row["status"] == "WARN"
    assert gem_row["status_code"] == 503
    assert gem_row["classification"] == "transient_server_error"
    assert doc_payload["api_probe"]["status_code"] == 503
    assert doc_payload["api_probe"]["classification"] == "transient_server_error"

    doc_files = os.listdir(ver_dir)
    assert len(doc_files) == 1
    doc_raw = (ver_dir / doc_files[0]).read_text(encoding="utf-8")
    assert fake_key not in doc_raw

    # Selftest model stage also records status_code + classification in selftest_{stamp}.json
    st_dir = tmp_path / "ver_st"
    st_code = st.run_selftest("model", out_dir=str(st_dir))
    assert st_code == 0  # WARN (transient 503) is not counted as FAIL
    st_files = [f for f in os.listdir(st_dir) if f.startswith("selftest_")]
    assert len(st_files) == 1
    st_raw = (st_dir / st_files[0]).read_text(encoding="utf-8")
    assert fake_key not in st_raw
    st_json = json.loads(st_raw)
    assert st_json["api_probe"]["status_code"] == 503
    assert st_json["api_probe"]["classification"] == "transient_server_error"
    assert st_json["results"][0]["status_code"] == 503
    assert st_json["results"][0]["classification"] == "transient_server_error"
    assert fake_key not in capsys.readouterr().out


def test_model_and_provider_env_overrides_and_doctor_probe_line(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Env vars and CLI flags override probed provider/model without altering defaults, and doctor prints the probe line."""
    import core.doctor as doc_mod
    from core import cli as cli_mod
    from core import constants
    from core.desktop_session import DesktopSessionInfo

    for var in ("HUSH_PROVIDER", "HUSH_MODEL", "GEMMA_MODEL", "GEMMA_FALLBACK_MODEL", "OPENAI_MODEL"):
        monkeypatch.delenv(var, raising=False)

    assert constants.DEFAULT_PROVIDER == "gemma"
    assert constants.DEFAULT_MODEL == "gemma-4-26b-a4b-it"
    assert constants.get_configured_provider() == "gemma"
    assert constants.get_configured_model() == "gemma-4-26b-a4b-it"

    # Runtime env override for Gemma model
    monkeypatch.setenv("GEMMA_MODEL", "gemini-3.5-flash-lite")
    assert constants.get_configured_model("gemma") == "gemini-3.5-flash-lite"

    seen_models: list[str] = []
    fake_key = _runtime_fake_key()
    monkeypatch.setenv("GEMINI_API_KEY", fake_key)

    class _OkClient:
        def __init__(self, api_key: str) -> None:
            self.models = self

        def generate_content(self, model: str, **kw: Any) -> Any:
            seen_models.append(model)
            return types.SimpleNamespace(text="OK")

    monkeypatch.setattr("google.genai.Client", _OkClient)
    monkeypatch.setattr(
        doc_mod,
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
    monkeypatch.setattr(
        doc_mod,
        "_check_ntfy",
        lambda: {"name": "Push Notifications (ntfy.sh)", "status": "WARN", "detail": "unset", "fix_hint": None},
    )
    monkeypatch.setattr(
        doc_mod,
        "_check_display_and_dpi",
        lambda: (
            {"name": "Display Scaling & DPI", "status": "PASS", "detail": "ok", "fix_hint": None},
            {"name": "Monitor Count", "status": "PASS", "detail": "1", "fix_hint": None},
        ),
    )
    monkeypatch.setattr(
        doc_mod,
        "_check_screenshot_capture",
        lambda: {"name": "Screenshot Capture", "status": "PASS", "detail": "ok", "fix_hint": None},
    )
    monkeypatch.setattr(
        doc_mod,
        "_check_keyboard_hook",
        lambda desktop_info=None: {
            "name": "Emergency Kill Hotkey (Ctrl+Alt+K)",
            "status": "PASS",
            "detail": "ok",
            "fix_hint": None,
        },
    )
    monkeypatch.setattr(
        doc_mod,
        "_check_pyautogui_failsafe",
        lambda desktop_info=None: {
            "name": "Mouse-Corner Hardware Failsafe",
            "status": "PASS",
            "detail": "ok",
            "fix_hint": None,
        },
    )
    monkeypatch.setattr(
        doc_mod, "_check_chrome", lambda: {"name": "Google Chrome", "status": "PASS", "detail": "ok", "fix_hint": None}
    )
    monkeypatch.setattr(
        doc_mod, "_check_clipboard", lambda: {"name": "Clipboard", "status": "PASS", "detail": "ok", "fix_hint": None}
    )
    monkeypatch.setattr(
        doc_mod,
        "_check_antigravity",
        lambda: {"name": "Antigravity CLI", "status": "PASS", "detail": "ok", "fix_hint": None},
    )
    monkeypatch.setattr(
        doc_mod, "_check_graphify", lambda: {"name": "Graphify", "status": "PASS", "detail": "ok", "fix_hint": None}
    )

    doc_code, doc_payload = doc_mod.run_doctor(str(tmp_path), verification_dir=str(tmp_path / "ver"))
    assert doc_code == 0
    assert seen_models == ["gemini-3.5-flash-lite"]
    assert doc_payload["provider"] == "gemma"
    assert doc_payload["model"] == "gemini-3.5-flash-lite"
    assert doc_payload["api_probe"]["model"] == "gemini-3.5-flash-lite"
    cfg_row = next(c for c in doc_payload["checks"] if c["name"] == "Model Configuration")
    assert cfg_row["detail"] == "provider=gemma, model=gemini-3.5-flash-lite"
    out = capsys.readouterr().out
    assert "Probe Model: gemma / gemini-3.5-flash-lite" in out
    assert "Model Configuration" in out

    # CLI --doctor --model overrides env var
    recorded_cli_calls: list[tuple[Any, Any]] = []
    monkeypatch.setattr("core.dpi.make_dpi_aware", lambda: "ok")
    monkeypatch.setattr(
        doc_mod,
        "run_doctor",
        lambda project_dir, verification_dir="verification", provider=None, model_name=None: (
            recorded_cli_calls.append((provider, model_name)) or (0, {})
        ),
    )
    assert cli_mod.main(["--doctor", "--model", "gemini-2.5-flash"]) == 0
    assert recorded_cli_calls == [("gemma", "gemini-2.5-flash")]

    # HUSH_PROVIDER and HUSH_MODEL env overrides
    monkeypatch.delenv("GEMMA_MODEL", raising=False)
    monkeypatch.setenv("HUSH_MODEL", "gemma-custom-local")
    assert constants.get_configured_model("gemma") == "gemma-custom-local"
    monkeypatch.setenv("HUSH_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-4o-mini")
    assert constants.get_configured_provider() == "openai"
    assert constants.get_configured_model() == "gpt-4o-mini"
    assert cli_mod.parse_args(["build"]).provider == "openai"
