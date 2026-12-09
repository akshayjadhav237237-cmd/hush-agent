"""Mocked unit tests for model pacing, 429 quota exit/delay, fallback switch, and 503 backoff."""
from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest


def _make_resp(text: str = "ok") -> Any:
    part = MagicMock()
    part.text = text
    part.function_call = None
    content = MagicMock()
    content.parts = [part]
    cand = MagicMock()
    cand.finish_reason = "STOP"
    cand.content = content
    resp = MagicMock()
    resp.candidates = [cand]
    resp.usage_metadata = None
    return resp


def test_min_interval_default_and_env_override_applies_to_calls_and_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ModelClient enforces 4s default gap (HUSH_MODEL_MIN_INTERVAL override, 0 disables) across calls and retries."""
    from core.model_client import DEFAULT_MODEL_MIN_INTERVAL_SECONDS, ModelClient

    assert DEFAULT_MODEL_MIN_INTERVAL_SECONDS == 4.0

    # 1. Default 4s gap enforced across consecutive generate() calls and within retries
    monkeypatch.delenv("HUSH_MODEL_MIN_INTERVAL", raising=False)
    now = [100.0]
    sleeps: list[float] = []

    def fake_sleep(sec: float) -> None:
        sleeps.append(sec)
        now[0] += sec

    fake_client = MagicMock()
    fake_client.models.generate_content.side_effect = [
        _make_resp("r1"),
        RuntimeError("503 Service Unavailable"),
        _make_resp("r2"),
    ]
    mc = ModelClient(
        model_name="gemini-3.5-flash-lite",
        tools=[],
        client=fake_client,
        sleep=fake_sleep,
        rand=lambda: 0.5,  # 503 backoff = 2.0s * 1.0 = 2.0s; remaining gap to 4s = 2.0s
        clock=lambda: now[0],
    )
    mc.generate(["turn 1"])
    assert sleeps == []  # First call has no prior gap

    now[0] += 1.0  # 1.0s elapsed -> needs 3.0s before 2nd generate() call
    mc.generate(["turn 2"])
    # 3.0s pacer wait before call 2, 2.0s backoff on 503, then 2.0s more pacer wait to reach 4.0s gap before retry!
    assert sleeps == pytest.approx([3.0, 2.0, 2.0])

    # 2. HUSH_MODEL_MIN_INTERVAL=1.5 overrides default
    monkeypatch.setenv("HUSH_MODEL_MIN_INTERVAL", "1.5")
    now2 = [10.0]
    sleeps2: list[float] = []

    def fake_sleep2(sec: float) -> None:
        sleeps2.append(sec)
        now2[0] += sec

    fake_client2 = MagicMock()
    fake_client2.models.generate_content.side_effect = [_make_resp("a"), _make_resp("b")]
    mc2 = ModelClient(
        model_name="gemini-3.5-flash-lite",
        tools=[],
        client=fake_client2,
        sleep=fake_sleep2,
        clock=lambda: now2[0],
    )
    mc2.generate(["1"])
    now2[0] += 0.5
    mc2.generate(["2"])
    assert sleeps2 == pytest.approx([1.0])

    # 3. HUSH_MODEL_MIN_INTERVAL=0 disables pacing
    monkeypatch.setenv("HUSH_MODEL_MIN_INTERVAL", "0")
    sleeps3: list[float] = []
    fake_client3 = MagicMock()
    fake_client3.models.generate_content.side_effect = [_make_resp("a"), _make_resp("b")]
    mc3 = ModelClient(
        model_name="gemini-3.5-flash-lite",
        tools=[],
        client=fake_client3,
        sleep=sleeps3.append,
        clock=lambda: 0.0,
    )
    mc3.generate(["1"])
    mc3.generate(["2"])
    assert sleeps3 == []


def test_429_without_delay_stops_immediately_with_exit_quota_and_closes_drivers(
    tmp_path,
) -> None:
    """Bare 429 without retry delay never retries blindly, returns EXIT_QUOTA, emits redacted audit, and closes drivers."""
    from core.audit import AuditLog
    from core.checkpoint import RunState, load_checkpoint
    from core.constants import EXIT_QUOTA
    from core.loop import run_loop
    from core.model_client import ModelClient, ModelQuotaExhausted
    from core.types import RunContext

    fake_secret = "AIza" + "SyQuotaLeakCheck_" + "123456789"
    fake_client = MagicMock()
    fake_client.models.generate_content.side_effect = RuntimeError(
        f"429 RESOURCE_EXHAUSTED: quota exceeded near {fake_secret}"
    )
    sleeps: list[float] = []
    run_dir = tmp_path / "runs" / "20261209-170000"
    run_dir.mkdir(parents=True)
    proj_dir = tmp_path / "project"
    proj_dir.mkdir(parents=True)
    audit = AuditLog(str(run_dir), "20261209-170000", mode="real", genesis_seed="quota-seed")

    mc = ModelClient(
        model_name="gemini-3.5-flash-lite",
        tools=[],
        client=fake_client,
        sleep=sleeps.append,
        audit=audit,
        min_interval_seconds=0.0,
    )

    with pytest.raises(ModelQuotaExhausted):
        mc.generate(["step 0"])
    assert fake_client.models.generate_content.call_count == 1
    assert sleeps == []

    # Verify loop + cli-style finally driver cleanup path
    fake_client.models.generate_content.side_effect = RuntimeError(
        f"429 RESOURCE_EXHAUSTED: quota exceeded near {fake_secret}"
    )
    mc_loop = ModelClient(
        model_name="gemini-3.5-flash-lite",
        tools=[],
        client=fake_client,
        sleep=sleeps.append,
        audit=audit,
        min_interval_seconds=0.0,
    )
    kill = MagicMock()
    kill.is_set.return_value = False
    breaker = MagicMock()
    notifier = MagicMock()
    browser = MagicMock()
    antigravity = MagicMock()
    desktop = MagicMock()
    desktop.screenshot_png.return_value = b"\x89PNG\r\n\x1a\n"

    ctx = RunContext(
        run_id="20261209-170000",
        run_dir=str(run_dir),
        project_dir=str(proj_dir),
        mode="real",
        audit=audit,
        kill=kill,
        breaker=breaker,
        notifier=notifier,
        switcher=None,
        state=RunState(run_id="20261209-170000", idea="Build app", phase="research", step=0),
        max_steps=5,
        browser=browser,
        antigravity=antigravity,
    )
    try:
        code = run_loop(ctx, desktop, {}, mc_loop, "Build app")
    finally:
        if ctx.browser:
            ctx.browser.close()
        if ctx.antigravity:
            ctx.antigravity.close()

    assert code == EXIT_QUOTA == 8
    browser.close.assert_called_once()
    antigravity.close.assert_called_once()
    assert load_checkpoint(str(run_dir)) is not None

    audit_text = (run_dir / "audit.jsonl").read_text(encoding="utf-8")
    assert fake_secret not in audit_text
    assert '"event": "quota_exhausted"' in audit_text
    assert '"model": "gemini-3.5-flash-lite"' in audit_text


def test_429_with_retry_delay_waits_once_capped_at_60s_then_recovers_or_stops() -> None:
    """When 429 specifies a delay, wait min(delay, 60s) and retry once; stop cleanly if second 429 occurs."""
    from core.model_client import ModelClient, ModelQuotaExhausted

    # Subcase A: message specifies 12s -> waits once and succeeds on retry
    now = [0.0]
    sleeps: list[float] = []

    def fake_sleep(sec: float) -> None:
        sleeps.append(sec)
        now[0] += sec

    fake_client = MagicMock()
    fake_client.models.generate_content.side_effect = [
        RuntimeError("429 RESOURCE_EXHAUSTED: Please retry in 12s."),
        _make_resp("recovered"),
    ]
    mc = ModelClient(
        model_name="gemini-3.5-flash-lite",
        tools=[],
        client=fake_client,
        sleep=fake_sleep,
        clock=lambda: now[0],
        min_interval_seconds=4.0,
    )
    assert mc.generate(["hi"]) is not None
    assert fake_client.models.generate_content.call_count == 2
    assert sleeps == pytest.approx([12.0])

    # Subcase B: Retry-After header says 120s -> capped at 60s, retried once, then ModelQuotaExhausted
    class Header429Error(RuntimeError):
        status_code = 429

        def __init__(self, msg: str, retry_after: str) -> None:
            super().__init__(msg)
            self.response = MagicMock(headers={"Retry-After": retry_after})

    now2 = [0.0]
    sleeps2: list[float] = []

    def fake_sleep2(sec: float) -> None:
        sleeps2.append(sec)
        now2[0] += sec

    fake_client2 = MagicMock()
    fake_client2.models.generate_content.side_effect = [
        Header429Error("Rate limited", "120"),
        Header429Error("Still rate limited", "120"),
    ]
    mc2 = ModelClient(
        model_name="gemini-3.5-flash-lite",
        tools=[],
        client=fake_client2,
        sleep=fake_sleep2,
        clock=lambda: now2[0],
        min_interval_seconds=4.0,
    )
    with pytest.raises(ModelQuotaExhausted) as exc_info:
        mc2.generate(["hi"])
    assert fake_client2.models.generate_content.call_count == 2
    assert sleeps2 == pytest.approx([60.0])
    assert exc_info.value.model == "gemini-3.5-flash-lite"


def test_gemma_fallback_model_switches_once_on_quota_and_stops_when_exhausted(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    """When GEMMA_FALLBACK_MODEL is set, primary quota switches once, logs model_fallback once, and sticks to fallback."""
    from core.audit import AuditLog
    from core.model_client import ModelClient, ModelQuotaExhausted

    monkeypatch.setenv("GEMMA_FALLBACK_MODEL", "gemma-4-31b-it")
    monkeypatch.setenv("HUSH_MODEL_MIN_INTERVAL", "0")

    calls: list[str] = []

    def fake_generate_content(model: str, contents: Any, config: Any) -> Any:
        calls.append(model)
        if model == "gemini-3.5-flash-lite":
            raise RuntimeError("429 RESOURCE_EXHAUSTED: primary exhausted")
        if model == "gemma-4-31b-it" and len(calls) < 4:
            return _make_resp(f"ok-from-{model}")
        raise RuntimeError("429 RESOURCE_EXHAUSTED: fallback exhausted")

    fake_client = MagicMock()
    fake_client.models.generate_content.side_effect = fake_generate_content
    run_dir = tmp_path / "runs" / "20261209-172000"
    run_dir.mkdir(parents=True)
    audit = AuditLog(str(run_dir), "20261209-172000", mode="real", genesis_seed="fb-seed")

    mc = ModelClient(
        model_name="gemini-3.5-flash-lite",
        tools=[],
        client=fake_client,
        sleep=lambda _s: None,
        audit=audit,
    )
    assert mc.generate(["turn 1"]) is not None
    assert mc.generate(["turn 2"]) is not None
    assert calls == ["gemini-3.5-flash-lite", "gemma-4-31b-it", "gemma-4-31b-it"]

    with pytest.raises(ModelQuotaExhausted) as exc_info:
        mc.generate(["turn 3"])
    assert exc_info.value.model == "gemma-4-31b-it"
    assert calls == [
        "gemini-3.5-flash-lite",
        "gemma-4-31b-it",
        "gemma-4-31b-it",
        "gemma-4-31b-it",
    ]

    lines = [line for line in (run_dir / "audit.jsonl").read_text(encoding="utf-8").splitlines() if '"model_fallback"' in line]
    assert len(lines) == 1
    assert '"from_model": "gemini-3.5-flash-lite"' in lines[0]
    assert '"to_model": "gemma-4-31b-it"' in lines[0]


def test_cli_wires_gemma_fallback_model_only_when_env_set(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    """cli.main passes GEMMA_FALLBACK_MODEL to ModelClient only when set and distinct from primary."""
    import core.cli as cli

    seen_fallbacks: list[Any] = []

    class FakeModel:
        def __init__(self, model_name: str, tools: Any, **kwargs: Any) -> None:
            seen_fallbacks.append((model_name, kwargs.get("fallback_model")))

    monkeypatch.setattr("core.model_client.ModelClient", FakeModel)
    monkeypatch.setattr("core.loop.run_loop", lambda *a, **kw: 0)
    monkeypatch.setattr("core.notify.Notifier", lambda *a, **kw: MagicMock())
    monkeypatch.setattr("core.desktop_tools.DesktopTools", lambda *a, **kw: MagicMock(funcs=lambda: {}))
    monkeypatch.setattr("core.killswitch.KillSwitch", lambda *a, **kw: MagicMock(is_set=lambda: False))
    monkeypatch.setattr("core.audit.AuditLog", lambda *a, **kw: MagicMock())
    monkeypatch.setattr("core.cli.RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setattr("core.constants.RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setattr("core.cli.resolve_project_dir", lambda _mode, _run_dir: str(tmp_path / "ws"))
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-" + "unit-test")

    monkeypatch.delenv("GEMMA_FALLBACK_MODEL", raising=False)
    assert cli.main(["--demo", "Demo A"], desktop_factory=lambda **kw: MagicMock(funcs=lambda: {})) == 0

    monkeypatch.setenv("GEMMA_FALLBACK_MODEL", "gemma-4-31b-it")
    assert cli.main(["--demo", "Demo B"], desktop_factory=lambda **kw: MagicMock(funcs=lambda: {})) == 0

    assert seen_fallbacks == [
        ("gemma-4-26b-a4b-it", None),
        ("gemma-4-26b-a4b-it", "gemma-4-31b-it"),
    ]


def test_503_exponential_backoff_caps_at_3_attempts_same_payload_no_duplicate_step(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    """503 uses exponential backoff capped at 3 attempts, reuses exact payload, and avoids duplicate step audit entries."""
    import json

    from core.audit import AuditLog
    from core.checkpoint import RunState
    from core.constants import EXIT_OK
    from core.loop import run_loop
    from core.loopbreaker import LoopBreaker
    from core.model_client import DEFAULT_RETRY_MAX_ATTEMPTS, ModelClient, ModelUnavailable
    from core.types import RunContext

    assert DEFAULT_RETRY_MAX_ATTEMPTS == 3
    monkeypatch.setenv("HUSH_MODEL_MIN_INTERVAL", "0")

    # 1. Persistent 503 stops after exactly 3 attempts with exponential backoff [2.0s, 4.0s]
    seen_payloads: list[tuple[Any, Any]] = []
    sleeps: list[float] = []

    def always_503(model: str, contents: Any, config: Any) -> Any:
        seen_payloads.append((contents, config))
        raise RuntimeError("503 Service Unavailable")

    fake_client = MagicMock()
    fake_client.models.generate_content.side_effect = always_503
    mc = ModelClient(
        model_name="gemini-3.5-flash-lite",
        tools=[],
        client=fake_client,
        sleep=sleeps.append,
        rand=lambda: 0.5,  # jitter factor 1.0 -> [2.0, 4.0]
    )
    payload = ["turn-0"]
    with pytest.raises(ModelUnavailable):
        mc.generate(payload)

    assert len(seen_payloads) == 3
    assert sleeps == pytest.approx([2.0, 4.0])
    assert all(c is payload for c, _cfg in seen_payloads)
    assert len({id(cfg) for _c, cfg in seen_payloads}) == 1

    # 2. 503 x2 then normal tool step -> finish in run_loop: 3 attempts for step 0, exact same payload, only ONE checkpoint/step
    step0_call = MagicMock()
    step0_call.name = "save_artifact"
    step0_call.args = {"name": "note", "content": "ok"}
    step0_part = MagicMock()
    step0_part.text = None
    step0_part.function_call = step0_call
    step0_content = MagicMock()
    step0_content.parts = [step0_part]
    step0_cand = MagicMock()
    step0_cand.finish_reason = "STOP"
    step0_cand.content = step0_content
    step0_resp = MagicMock()
    step0_resp.candidates = [step0_cand]
    step0_resp.usage_metadata = None

    fc_call = MagicMock()
    fc_call.name = "finish"
    fc_call.args = {"summary": "done after transient 503"}
    fc_part = MagicMock()
    fc_part.text = None
    fc_part.function_call = fc_call
    ok_content = MagicMock()
    ok_content.parts = [fc_part]
    ok_cand = MagicMock()
    ok_cand.finish_reason = "STOP"
    ok_cand.content = ok_content
    ok_resp = MagicMock()
    ok_resp.candidates = [ok_cand]
    ok_resp.usage_metadata = None

    loop_payloads: list[tuple[Any, int]] = []
    loop_sleeps: list[float] = []

    def two_503_then_ok(model: str, contents: Any, config: Any) -> Any:
        loop_payloads.append((contents, len(contents)))
        if len(loop_payloads) <= 2:
            raise RuntimeError("503 Service Unavailable")
        if len(loop_payloads) == 3:
            return step0_resp
        return ok_resp

    fake_loop_client = MagicMock()
    fake_loop_client.models.generate_content.side_effect = two_503_then_ok

    run_dir = tmp_path / "runs" / "20261209-173000"
    run_dir.mkdir(parents=True)
    proj_dir = tmp_path / "project"
    proj_dir.mkdir(parents=True)
    audit = AuditLog(str(run_dir), "20261209-173000", mode="demo", genesis_seed="503-seed")
    mc2 = ModelClient(
        model_name="gemini-3.5-flash-lite",
        tools=[],
        client=fake_loop_client,
        sleep=loop_sleeps.append,
        rand=lambda: 0.5,
        audit=audit,
    )
    kill = MagicMock()
    kill.is_set.return_value = False
    desktop = MagicMock()
    desktop.screenshot_png.return_value = b"\x89PNG\r\n\x1a\n"
    ctx = RunContext(
        run_id="20261209-173000",
        run_dir=str(run_dir),
        project_dir=str(proj_dir),
        mode="demo",
        audit=audit,
        kill=kill,
        breaker=LoopBreaker(),
        notifier=MagicMock(),
        switcher=None,
        state=RunState(run_id="20261209-173000", idea="503 dedup", phase="done", step=0),
        max_steps=5,
    )
    registry = {
        "save_artifact": lambda name="", content="": f"Saved {name}",
        "finish": lambda summary="": f"FINISHED: {summary}",
    }
    code = run_loop(ctx, desktop, registry, mc2, "503 dedup")
    assert code == EXIT_OK
    assert len(loop_payloads) == 4
    assert loop_sleeps == pytest.approx([2.0, 4.0])
    # First 3 attempts (initial + two 503 retries for step 0) must send the exact same payload list & length
    assert loop_payloads[0][0] is loop_payloads[1][0] is loop_payloads[2][0]
    assert [ln for _c, ln in loop_payloads[:3]] == [1, 1, 1]

    events = [json.loads(line) for line in (run_dir / "audit.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    event_names = [e["event"] for e in events]
    assert event_names.count("retry") == 2
    assert event_names.count("checkpoint") == 1
    assert event_names.count("tool_call") == 2
    assert event_names.count("finish") == 1
    checkpoint_ev = next(e for e in events if e["event"] == "checkpoint")
    assert checkpoint_ev["fields"]["step"] == 1
