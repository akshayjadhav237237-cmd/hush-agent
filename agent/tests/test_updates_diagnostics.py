"""The opt-in update check and the diagnostics bundle people paste into bug reports."""

import datetime
import json

import pytest

from core import diagnostics, updates
from core.version import LATEST_RELEASE_API, RELEASES_URL, __version__

# Built at run time so no key-shaped string sits in the source for secret scanners to flag.
FAKE_KEY = "AI" + "za" + "Sy" + "C" * 33
NOW = datetime.datetime(2026, 12, 11, 12, 0, tzinfo=datetime.timezone.utc)


def fetching(status, data=None, calls=None):
    def fetch(url, timeout):
        if calls is not None:
            calls.append((url, timeout))
        return status, data or {}

    return fetch


# -- version numbers -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1.2.3", (1, 2, 3, False)),
        ("v1.2.3", (1, 2, 3, False)),
        (" v10.0.1 ", (10, 0, 1, False)),
        ("1.2.3-beta.1", (1, 2, 3, True)),
        ("v0.9.0-rc1", (0, 9, 0, True)),
        ("1.2", None),
        ("latest", None),
        ("", None),
    ],
)
def test_parse_version(text, expected):
    assert updates.parse_version(text) == expected


@pytest.mark.parametrize(
    ("latest", "current", "newer"),
    [
        ("1.0.0", "0.9.0", True),
        ("v0.10.0", "0.9.0", True),  # compared as numbers, not text
        ("0.9.1", "0.9.0", True),
        ("0.9.0", "0.9.0", False),
        ("0.8.0", "0.9.0", False),
        ("1.0.0", "1.0.0-rc.1", True),  # the final release beats its own pre-release
        ("1.0.0-rc.1", "1.0.0", False),
        ("nightly", "0.9.0", False),
        ("1.0.0", "unknown", False),
    ],
)
def test_is_newer(latest, current, newer):
    assert updates.is_newer(latest, current) is newer


# -- asking GitHub ---------------------------------------------------------------------------------------------------


def test_a_newer_release_is_reported():
    calls = []
    data = {"tag_name": "v1.2.0", "html_url": "https://github.com/example/hush/releases/tag/v1.2.0"}
    out = updates.check_latest(fetching(200, data, calls), current="1.1.0", timeout=3.0)
    assert out["ok"] is True
    assert out["update_available"] is True
    assert out["latest"] == "1.2.0"
    assert out["current"] == "1.1.0"
    assert out["url"] == "https://github.com/example/hush/releases/tag/v1.2.0"
    assert "1.2.0" in out["detail"]
    assert calls == [(LATEST_RELEASE_API, 3.0)]


def test_being_up_to_date():
    out = updates.check_latest(fetching(200, {"tag_name": "v0.9.0"}), current="0.9.0")
    assert out["ok"] is True and out["update_available"] is False
    assert out["latest"] == "0.9.0"
    assert "newest" in out["detail"]


def test_no_release_yet_is_not_an_error():
    out = updates.check_latest(fetching(404), current="0.9.0")
    assert out["ok"] is True and out["update_available"] is False
    assert out["latest"] is None
    assert out["url"] == RELEASES_URL
    assert "No release" in out["detail"]


def test_other_status_codes_say_so():
    out = updates.check_latest(fetching(503), current="0.9.0")
    assert out["ok"] is False and out["update_available"] is False
    assert "503" in out["detail"]


def test_a_network_failure_never_raises_and_leaks_nothing():
    def broken(url, timeout):
        raise OSError("secret internal detail")

    out = updates.check_latest(broken, current="0.9.0")
    assert out["ok"] is False
    assert "Could not reach GitHub" in out["detail"]
    assert "secret internal detail" not in json.dumps(out)


def test_an_unreadable_tag_is_reported():
    out = updates.check_latest(fetching(200, {"tag_name": "nightly"}), current="0.9.0")
    assert out["ok"] is False and out["update_available"] is False
    assert out["latest"] is None


def test_only_github_links_are_passed_on():
    data = {"tag_name": "v2.0.0", "html_url": "https://evil.example/download"}
    out = updates.check_latest(fetching(200, data), current="1.0.0")
    assert out["update_available"] is True
    assert out["url"] == RELEASES_URL


def test_the_default_request_is_anonymous(monkeypatch):
    requests = pytest.importorskip("requests")
    seen = {}

    class Reply:
        status_code = 200

        def json(self):
            return {"tag_name": "v9.9.9"}

    def fake_get(url, headers=None, timeout=None, **extra):
        seen.update(url=url, headers=headers or {}, timeout=timeout, extra=extra)
        return Reply()

    monkeypatch.setattr(requests, "get", fake_get)
    assert updates._fetch(LATEST_RELEASE_API, 2.5) == (200, {"tag_name": "v9.9.9"})
    assert seen["url"] == LATEST_RELEASE_API
    assert seen["timeout"] == 2.5
    assert {h.lower() for h in seen["headers"]} == {"accept", "user-agent"}
    assert not seen["extra"]  # no cookies, no credentials, no body


def test_the_default_request_does_not_parse_error_pages(monkeypatch):
    requests = pytest.importorskip("requests")

    class Reply:
        status_code = 500

        def json(self):
            raise AssertionError("an error page must not be parsed")

    monkeypatch.setattr(requests, "get", lambda *a, **k: Reply())
    assert updates._fetch(LATEST_RELEASE_API, 1.0) == (500, {})


def test_the_default_request_ignores_a_non_object_answer(monkeypatch):
    requests = pytest.importorskip("requests")

    class Reply:
        status_code = 200

        def json(self):
            return ["unexpected", "list"]

    monkeypatch.setattr(requests, "get", lambda *a, **k: Reply())
    assert updates._fetch(LATEST_RELEASE_API, 1.0) == (200, {})


# -- the diagnostics bundle ------------------------------------------------------------------------------------------


def redact(text):
    return text.replace(FAKE_KEY, "[REDACTED]")


def make_bundle(**overrides):
    args = {
        "settings": {
            "engine": "api",
            "provider": "gemma",
            "model": "",
            "max_steps": 80,
            "demo": False,
            "demo_answer": "my private answer",
            "evil": 1,
        },
        "readiness": {
            "ready": True,
            "passed": 2,
            "total": 2,
            "checks": [
                {"id": "key", "status": "pass", "required": True, "detail": f"{FAKE_KEY} is set"},
                {"id": "long", "status": "warn", "required": False, "detail": "d" * 500},
                "not a check",
            ],
        },
        "status": {
            "state": "idle",
            "step": 3,
            "pipeline_phase": "build",
            "paused": False,
            "exit_code": None,
            "idea": "A secret startup idea",
            "console": [f"console line {i}" for i in range(40)],
        },
        "keys_present": {"GEMINI_API_KEY": True, "OPENAI_API_KEY": 0},
        "last_run": {"run_id": "20261201-100000", "mode": "api", "outcome": "finished", "step": 9, "events": 12},
        "last_events": [],
        "redact": redact,
        "now": NOW,
    }
    args.update(overrides)
    return diagnostics.build_bundle(**args)


def test_the_bundle_has_versions_and_a_timestamp():
    bundle = make_bundle()
    assert bundle["hush_version"] == __version__
    assert bundle["generated_at"] == "2026-12-11T12:00:00+00:00"
    assert bundle["python"] and bundle["platform"]
    assert "No API keys" in bundle["note"]
    json.dumps(bundle)  # everything in it can be written out as JSON


def test_only_safe_settings_are_included():
    settings = make_bundle()["settings"]
    assert settings == {"engine": "api", "provider": "gemma", "model": "", "max_steps": 80, "demo": False}
    assert set(settings) <= set(diagnostics.SAFE_SETTINGS)


def test_keys_are_reported_as_present_or_not_never_as_values():
    assert make_bundle()["keys_present"] == {"GEMINI_API_KEY": True, "OPENAI_API_KEY": False}


def test_the_idea_and_private_settings_never_appear():
    text = json.dumps(make_bundle())
    assert "A secret startup idea" not in text
    assert "my private answer" not in text
    assert FAKE_KEY not in text


def test_setup_checks_are_redacted_clipped_and_filtered():
    setup = make_bundle()["setup"]
    assert (setup["ready"], setup["passed"], setup["total"]) == (True, 2, 2)
    assert [c["id"] for c in setup["checks"]] == ["key", "long"]  # the junk entry is dropped
    assert setup["checks"][0]["detail"] == "[REDACTED] is set"
    assert len(setup["checks"][1]["detail"]) == 200


def test_console_is_the_last_lines_and_redacted():
    console = [f"console line {i} {FAKE_KEY}" for i in range(40)] + ["x" * 1000]
    tail = make_bundle(status={"console": console})["console_tail"]
    assert len(tail) == diagnostics.MAX_CONSOLE_LINES
    assert tail[-1] == "x" * diagnostics.MAX_TEXT
    assert tail[-2].startswith("console line 39 ")
    assert all(FAKE_KEY not in line for line in tail)


def test_server_state_is_summarised():
    status = {"state": "running", "step": 7, "pipeline_phase": "plan", "paused": True, "exit_code": None, "console": []}
    assert make_bundle(status=status)["server"] == {
        "state": "running",
        "step": 7,
        "pipeline_phase": "plan",
        "paused": True,
        "exit_code": None,
    }


def test_events_show_names_and_tools_not_prompts_or_model_text():
    events = [
        {"seq": 1, "event": "tool_call", "fields": {"tool": "write_file", "args": {"content": "secret source code"}}},
        {"seq": 2, "event": "tool_result", "fields": {"tool": "read_file", "result": "r" * 500}},
        {"seq": 3, "event": "model_text", "fields": {"text": "something the model said in private"}},
        {"seq": 4, "event": "gate", "fields": {"trigger": f"login {FAKE_KEY}"}},
        {"seq": 5, "event": "stuck", "fields": {"reason": "no progress"}},
        {"seq": 6, "event": "limit", "fields": {"trigger": "t" * 400}},
        {"seq": 7, "event": "tool_call", "fields": None},
    ]
    shown = {e["seq"]: e for e in make_bundle(last_events=events)["last_events"]}
    assert shown[1]["detail"] == "write_file"
    assert shown[2]["detail"] == "read_file: " + "r" * 120
    assert shown[3]["detail"] == ""
    assert shown[4]["detail"] == "login [REDACTED]"
    assert shown[5]["detail"] == "no progress"
    assert len(shown[6]["detail"]) == 160
    assert shown[7]["detail"] == ""
    text = json.dumps(shown)
    assert "secret source code" not in text
    assert "something the model said in private" not in text


def test_only_the_newest_events_are_kept():
    events = [{"seq": i, "event": "tool_call", "fields": {"tool": "x"}} for i in range(40)]
    shown = make_bundle(last_events=events)["last_events"]
    assert len(shown) == diagnostics.MAX_EVENT_LINES
    assert shown[-1]["seq"] == 39


def test_the_last_run_is_passed_through_or_absent():
    assert make_bundle()["last_run"]["run_id"] == "20261201-100000"
    assert make_bundle(last_run=None)["last_run"] is None


def test_defaults_do_not_need_a_clock_argument():
    bundle = make_bundle(now=None)
    assert bundle["generated_at"].endswith("+00:00")
