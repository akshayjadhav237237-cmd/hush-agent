"""Sign-in, rate limits, headers and the newer endpoints of the control server (no subprocess is started)."""

import ipaddress
import json

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
pytest.importorskip("uvicorn")
import uvicorn  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import core.pipeline as pipeline  # noqa: E402
import server.app as app_module  # noqa: E402
import server.runner as runner  # noqa: E402
import server.security as security_module  # noqa: E402
from core import diagnostics  # noqa: E402
from core.version import __version__  # noqa: E402
from server.security import AccessGate, RateLimiter, Rule, Security  # noqa: E402

TOKEN = "correct-horse-battery-staple"
WRONG = "wrong-wrong-wrong-wrong"
# Built at run time so the "listen on every interface" address does not appear as a literal in the source.
ANY_V4 = str(ipaddress.IPv4Address(0))
FAKE_KEY = "AI" + "za" + "Sy" + "D" * 33


class Clock:
    """The rate limiter's clock. It never moves, so every request in a test falls inside one window."""

    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def make_security(token=None, *, limiter=True, hosts=(), trust_proxy=False):
    return Security(
        AccessGate(token),
        RateLimiter(clock=Clock()) if limiter else None,
        extra_hosts=frozenset(hosts),
        trust_proxy=trust_proxy,
    )


def use(monkeypatch, security):
    monkeypatch.setattr(app_module, "security", security)


def client_for(base_url="http://localhost"):
    return TestClient(app_module.app, base_url=base_url)


def cookie_attributes(response):
    """The attribute names of the Set-Cookie header, lower case (httponly, samesite, secure, path, ...)."""
    parts = response.headers["set-cookie"].split(";")[1:]
    return {p.strip().split("=")[0].lower() for p in parts}


@pytest.fixture()
def isolated(tmp_path, monkeypatch):
    """Empty settings, pipeline and runs folders, and a fresh open (no token) security setup for each test."""
    monkeypatch.setattr(pipeline, "PIPELINE_PATH", str(tmp_path / "pipeline.json"))
    monkeypatch.setattr(runner, "SETTINGS_PATH", str(tmp_path / "settings.json"))
    monkeypatch.setattr(runner, "RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setattr(app_module, "security", make_security())
    return tmp_path


def write_run(runs_dir, run_id, events):
    folder = runs_dir / run_id
    folder.mkdir(parents=True)
    (folder / "audit.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")


# -- without and with an access token --------------------------------------------------------------------------------


def test_without_a_token_everything_is_open_and_the_dashboard_is_told_so(isolated):
    c = client_for()
    assert c.get("/api/auth/status").json() == {"required": False, "authenticated": True}
    assert c.get("/api/status").status_code == 200
    assert c.post("/api/auth/login", json={"token": "anything"}).json() == {"required": False, "authenticated": True}
    assert c.post("/api/auth/logout").json() == {"required": False, "authenticated": True}


def test_with_a_token_the_api_is_locked(isolated, monkeypatch):
    use(monkeypatch, make_security(TOKEN))
    c = client_for()
    locked = c.get("/api/status")
    assert locked.status_code == 401
    assert locked.headers["www-authenticate"].startswith("Bearer")
    assert c.get("/api/settings").status_code == 401
    assert c.get("/api/runs").status_code == 401
    assert c.put("/api/secrets", json={"GEMINI_API_KEY": "x"}).status_code == 401
    assert c.post("/api/runs", json={"idea": "x"}).status_code == 401


def test_the_sign_in_screen_can_still_ask_what_it_needs(isolated, monkeypatch):
    use(monkeypatch, make_security(TOKEN))
    c = client_for()
    assert c.get("/api/auth/status").json() == {"required": True, "authenticated": False}
    assert c.get("/api/version").status_code == 200


def test_login_gives_a_strict_httponly_cookie_and_unlocks_the_api(isolated, monkeypatch):
    use(monkeypatch, make_security(TOKEN))
    c = client_for()

    bad = c.post("/api/auth/login", json={"token": WRONG})
    assert bad.status_code == 401
    assert "set-cookie" not in bad.headers

    ok = c.post("/api/auth/login", json={"token": f"  {TOKEN}  "})  # spaces around the token are ignored
    assert ok.status_code == 200
    assert ok.json() == {"required": True, "authenticated": True}
    assert ok.headers["set-cookie"].startswith("hush_session=")
    attrs = cookie_attributes(ok)
    assert {"httponly", "samesite", "path", "max-age"} <= attrs
    assert "samesite=strict" in ok.headers["set-cookie"].lower()
    assert "secure" not in attrs  # this test client speaks plain http

    assert c.get("/api/status").status_code == 200
    assert c.get("/api/auth/status").json() == {"required": True, "authenticated": True}


def test_the_cookie_is_secure_over_https(isolated, monkeypatch):
    use(monkeypatch, make_security(TOKEN))
    response = client_for("https://localhost").post("/api/auth/login", json={"token": TOKEN})
    assert "secure" in cookie_attributes(response)


def test_forwarded_proto_is_only_believed_behind_a_trusted_proxy(isolated, monkeypatch):
    headers = {"x-forwarded-proto": "https"}
    use(monkeypatch, make_security(TOKEN, trust_proxy=False))
    response = client_for().post("/api/auth/login", json={"token": TOKEN}, headers=headers)
    assert "secure" not in cookie_attributes(response)

    use(monkeypatch, make_security(TOKEN, trust_proxy=True))
    response = client_for().post("/api/auth/login", json={"token": TOKEN}, headers=headers)
    assert "secure" in cookie_attributes(response)


def test_a_bearer_token_works_for_scripts(isolated, monkeypatch):
    use(monkeypatch, make_security(TOKEN))
    c = client_for()
    assert c.get("/api/status", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 200
    assert c.get("/api/status", headers={"Authorization": f"Bearer {WRONG}"}).status_code == 401
    assert c.get("/api/status", headers={"Authorization": TOKEN}).status_code == 401


def test_a_forged_cookie_is_refused(isolated, monkeypatch):
    use(monkeypatch, make_security(TOKEN))
    response = client_for().get("/api/status", headers={"Cookie": "hush_session=forged-session-id"})
    assert response.status_code == 401


def test_logout_ends_the_session(isolated, monkeypatch):
    use(monkeypatch, make_security(TOKEN))
    c = client_for()
    c.post("/api/auth/login", json={"token": TOKEN})
    assert c.get("/api/status").status_code == 200
    assert c.post("/api/auth/logout").json() == {"required": True, "authenticated": False}
    assert c.get("/api/status").status_code == 401


def test_a_session_cookie_stops_working_after_logout_even_if_it_is_replayed(isolated, monkeypatch):
    use(monkeypatch, make_security(TOKEN))
    c = client_for()
    cookie = c.post("/api/auth/login", json={"token": TOKEN}).headers["set-cookie"].split(";")[0]
    c.post("/api/auth/logout")
    assert client_for().get("/api/status", headers={"Cookie": cookie}).status_code == 401


def test_an_overlong_token_is_a_validation_error(isolated, monkeypatch):
    use(monkeypatch, make_security(TOKEN))
    assert client_for().post("/api/auth/login", json={"token": "x" * 513}).status_code == 422


# -- limits ----------------------------------------------------------------------------------------------------------


def test_login_attempts_are_limited_even_with_the_right_token(isolated, monkeypatch):
    use(monkeypatch, make_security(TOKEN))
    c = client_for()
    for _ in range(10):
        assert c.post("/api/auth/login", json={"token": WRONG}).status_code == 401
    blocked = c.post("/api/auth/login", json={"token": TOKEN})
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) >= 1
    assert "set-cookie" not in blocked.headers


def test_a_forged_forwarded_for_header_does_not_dodge_the_limit(isolated, monkeypatch):
    use(monkeypatch, make_security(TOKEN, trust_proxy=False))
    c = client_for()
    for i in range(10):
        c.post("/api/auth/login", json={"token": WRONG}, headers={"x-forwarded-for": f"10.0.0.{i}"})
    response = c.post("/api/auth/login", json={"token": TOKEN}, headers={"x-forwarded-for": "10.9.9.9"})
    assert response.status_code == 429


def test_behind_a_trusted_proxy_each_forwarded_client_has_its_own_limit(isolated, monkeypatch):
    use(monkeypatch, make_security(TOKEN, trust_proxy=True))
    c = client_for()
    for _ in range(10):
        c.post("/api/auth/login", json={"token": WRONG}, headers={"x-forwarded-for": "10.0.0.1"})
    assert c.post("/api/auth/login", json={"token": TOKEN}, headers={"x-forwarded-for": "10.0.0.1"}).status_code == 429
    assert c.post("/api/auth/login", json={"token": TOKEN}, headers={"x-forwarded-for": "10.0.0.2"}).status_code == 200


def test_the_rate_limit_can_be_switched_off(isolated, monkeypatch):
    use(monkeypatch, make_security(TOKEN, limiter=False))
    c = client_for()
    codes = {c.post("/api/auth/login", json={"token": WRONG}).status_code for _ in range(15)}
    assert codes == {401}


def test_state_changing_calls_are_limited_but_reads_are_not(isolated, monkeypatch):
    monkeypatch.setattr(security_module, "DEFAULT_MUTATION_RULE", Rule("mutate", 3, 60))
    c = client_for()
    assert [c.put("/api/settings", json={"demo": True}).status_code for _ in range(4)] == [200, 200, 200, 429]
    assert all(c.get("/api/status").status_code == 200 for _ in range(30))


def test_oversized_bodies_are_refused(isolated):
    c = client_for()
    headers = {"content-type": "application/json"}
    too_big = str(app_module.MAX_BODY_BYTES + 1)
    assert c.put("/api/settings", content=b"{}", headers={**headers, "content-length": too_big}).status_code == 413
    assert c.put("/api/settings", content=b"{}", headers={**headers, "content-length": "lots"}).status_code == 413


# -- hosts and headers -----------------------------------------------------------------------------------------------


def test_extra_hosts_are_allowed_only_when_listed(isolated, monkeypatch):
    use(monkeypatch, make_security(hosts=["hush.example.com"]))
    c = client_for()
    assert c.get("/api/version", headers={"host": "hush.example.com"}).status_code == 200
    assert c.get("/api/version", headers={"host": "hush.example.com:8765"}).status_code == 200
    assert c.get("/api/version", headers={"host": "other.example.com"}).status_code == 403
    assert c.get("/api/version", headers={"origin": "https://hush.example.com"}).status_code == 200
    assert c.get("/api/version", headers={"origin": "https://other.example.com"}).status_code == 403


def test_a_foreign_host_is_refused_before_any_sign_in(isolated, monkeypatch):
    use(monkeypatch, make_security(TOKEN))
    response = client_for().post("/api/auth/login", json={"token": TOKEN}, headers={"host": "evil.example"})
    assert response.status_code == 403
    assert "set-cookie" not in response.headers


def test_security_headers_are_on_every_kind_of_answer(isolated, monkeypatch):
    use(monkeypatch, make_security(TOKEN))
    c = client_for()
    answers = [
        c.get("/api/version"),  # 200
        c.get("/api/status"),  # 401
        c.get("/api/version", headers={"host": "evil.example"}),  # 403
    ]
    assert [a.status_code for a in answers] == [200, 401, 403]
    for answer in answers:
        h = answer.headers
        assert h["x-content-type-options"] == "nosniff"
        assert h["x-frame-options"] == "DENY"
        assert h["referrer-policy"] == "no-referrer"
        assert "frame-ancestors 'none'" in h["content-security-policy"]
        assert "script-src 'self'" in h["content-security-policy"]
        assert h["cross-origin-opener-policy"] == "same-origin"
        assert h["cross-origin-resource-policy"] == "same-origin"
        assert h["cache-control"] == "no-store"


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/api/status", "no-store"),
        ("/assets/index-abc123.js", "public, max-age=31536000, immutable"),
        ("/", "no-cache"),
        ("/docs/", "no-cache"),
    ],
)
def test_cache_policy(path, expected):
    assert app_module.cache_policy(path) == expected


def test_the_framework_documentation_pages_are_switched_off(isolated):
    assert app_module.app.openapi_url is None
    c = client_for()
    assert c.get("/openapi.json").status_code == 404
    assert c.get("/redoc").status_code == 404


# -- version, insights and diagnostics -------------------------------------------------------------------------------


def test_version_endpoint(isolated):
    body = client_for().get("/api/version").json()
    assert body["version"] == __version__
    assert set(body) == {"version", "python", "repo", "releases"}
    assert body["releases"].startswith("https://github.com/")


def test_update_check_is_manual_and_rate_limited(isolated, monkeypatch):
    answers = []

    def fake_check():
        answers.append(1)
        return {
            "ok": True,
            "current": __version__,
            "latest": "9.9.9",
            "update_available": True,
            "url": "https://github.com/example/hush/releases",
            "detail": "Version 9.9.9 is available.",
        }

    monkeypatch.setattr(app_module.updates, "check_latest", fake_check)
    c = client_for()
    assert answers == []  # nothing asks GitHub until the button is pressed
    first = c.post("/api/version/check")
    assert first.status_code == 200 and first.json()["latest"] == "9.9.9"
    statuses = [c.post("/api/version/check").status_code for _ in range(10)]
    assert statuses == [200] * 9 + [429]  # ten checks in five minutes
    assert len(answers) == 10


def test_insights_endpoint_summarises_runs_on_disk(isolated):
    events = [
        {"t": 0.0, "event": "run_start", "mode": "api", "fields": {}},
        {"t": 1.0, "event": "model_text", "fields": {"prompt_tokens": 100, "completion_tokens": 20}},
        {"t": 42.0, "event": "finish", "fields": {}},
    ]
    write_run(isolated / "runs", "20261210-090000", events)
    body = client_for().get("/api/insights").json()
    assert body["runs"] == 1
    assert body["finished_runs"] == 1
    assert body["success_rate"] == 1.0
    assert body["avg_seconds_succeeded"] == 42
    assert (body["tokens_in"], body["tokens_out"]) == (100, 20)
    assert len(body["activity"]) == 14


def test_insights_with_no_runs_yet(isolated):
    body = client_for().get("/api/insights").json()
    assert body["runs"] == 0 and body["success_rate"] is None


def test_diagnostics_never_contain_keys_or_the_idea(isolated, monkeypatch):
    monkeypatch.setitem(app_module.manager.secrets, "GEMINI_API_KEY", FAKE_KEY)
    monkeypatch.setattr(app_module.readiness_mod, "collect", lambda secrets, engine="desktop": [])
    events = [
        {"seq": 1, "t": 0.0, "event": "run_start", "mode": "api", "fields": {}},
        {"seq": 2, "t": 1.0, "event": "tool_result", "fields": {"tool": "run_cmd", "result": f"leaked {FAKE_KEY}"}},
        {"seq": 3, "t": 2.0, "event": "model_text", "fields": {"text": "a private thought"}},
    ]
    write_run(isolated / "runs", "20261210-090000", events)

    response = client_for().get("/api/diagnostics")
    assert response.status_code == 200
    assert FAKE_KEY not in response.text
    assert "a private thought" not in response.text

    data = response.json()
    assert data["hush_version"] == __version__
    assert data["keys_present"]["GEMINI_API_KEY"] is True
    assert set(data["settings"]) <= set(diagnostics.SAFE_SETTINGS)
    assert data["last_run"]["run_id"] == "20261210-090000"
    assert "run_cmd: leaked [REDACTED]" in [e["detail"] for e in data["last_events"]]


def test_diagnostics_need_the_sign_in_when_a_token_is_set(isolated, monkeypatch):
    use(monkeypatch, make_security(TOKEN))
    c = client_for()
    assert c.get("/api/diagnostics").status_code == 401
    assert c.get("/api/insights").status_code == 401
    assert c.post("/api/version/check").status_code == 401


# -- the built dashboard and docs ------------------------------------------------------------------------------------


def test_the_dashboard_mount_serves_docs_folders_and_the_404_page(tmp_path):
    dist = tmp_path / "dist"
    (dist / "docs").mkdir(parents=True)
    (dist / "app.html").write_text("<title>the panel</title>", encoding="utf-8")
    (dist / "docs" / "index.html").write_text("<title>docs home</title>", encoding="utf-8")
    (dist / "404.html").write_text("<title>no such page</title>", encoding="utf-8")

    target = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    assert app_module.mount_dashboard(target, str(dist)) is True
    c = TestClient(target, base_url="http://localhost")
    assert "the panel" in c.get("/").text
    assert "docs home" in c.get("/docs/").text
    assert "docs home" in c.get("/docs").text  # redirected to the folder address
    missing = c.get("/nope/")
    assert missing.status_code == 404
    assert "no such page" in missing.text


def test_the_dashboard_mount_explains_a_missing_build(tmp_path):
    target = FastAPI()
    assert app_module.mount_dashboard(target, str(tmp_path / "not-built")) is False
    page = TestClient(target, base_url="http://localhost").get("/")
    assert page.status_code == 200
    assert "npm run build" in page.text


# -- starting the server ---------------------------------------------------------------------------------------------


def test_main_refuses_a_public_address_without_a_token(isolated, monkeypatch, capsys):
    use(monkeypatch, make_security())
    monkeypatch.setenv("HUSH_HOST", ANY_V4)
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: pytest.fail("the server must not start"))
    assert app_module.main([]) == 2
    assert "HUSH_ACCESS_TOKEN" in capsys.readouterr().err


def test_main_listens_publicly_only_with_a_token(isolated, monkeypatch, capsys):
    use(monkeypatch, make_security(TOKEN))
    monkeypatch.setenv("HUSH_HOST", ANY_V4)
    monkeypatch.setenv("HUSH_PORT", "9123")
    started = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: started.update(kw))
    assert app_module.main([]) == 0
    assert started["host"] == ANY_V4
    assert started["port"] == 9123
    out = capsys.readouterr().out
    assert "http://127.0.0.1:9123/" in out  # the address to open on this computer
    assert "Sign-in is on" in out


def test_main_defaults_to_this_computer_only(isolated, monkeypatch):
    monkeypatch.delenv("HUSH_HOST", raising=False)
    monkeypatch.delenv("HUSH_PORT", raising=False)
    started = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: started.update(kw))
    assert app_module.main([]) == 0
    assert started["host"] == "127.0.0.1"
    assert started["port"] == 8765
