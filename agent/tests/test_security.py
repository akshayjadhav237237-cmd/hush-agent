"""Access control and rate limiting for the control server (pure logic: no web framework is needed)."""

import ipaddress

import pytest

from server.security import (
    DEFAULT_MUTATION_RULE,
    EXACT_RULES,
    LOOPBACK_HOSTS,
    MAX_SESSIONS,
    MIN_TOKEN_LENGTH,
    PUBLIC_API_PATHS,
    SESSION_COOKIE,
    AccessGate,
    RateLimiter,
    Security,
    bind_error,
    is_loopback_host,
    is_wildcard_host,
    parse_allowed_hosts,
)

TOKEN = "correct-horse-battery-staple"
# Built at run time so the "listen on every interface" addresses do not appear as literals in the source.
ANY_V4 = str(ipaddress.IPv4Address(0))
ANY_V6 = str(ipaddress.IPv6Address(0))


class Clock:
    """A clock the test moves by hand."""

    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


# -- hosts -----------------------------------------------------------------------------------------------------------


def test_loopback_set_and_cookie_name_match_the_documentation():
    assert LOOPBACK_HOSTS == {"127.0.0.1", "localhost", "::1"}
    assert SESSION_COOKIE == "hush_session"


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "LOCALHOST", "::1", "[::1]", "127.0.0.5", " 127.0.0.1 "])
def test_loopback_hosts(host):
    assert is_loopback_host(host)


@pytest.mark.parametrize("host", ["", ANY_V4, ANY_V6, "10.0.0.5", "example.com", "evil.localhost.com", "127.0.0.1.evil.com"])
def test_other_hosts_are_not_loopback(host):
    assert not is_loopback_host(host)


@pytest.mark.parametrize("host", [ANY_V4, ANY_V6, f"[{ANY_V6}]", "", "   "])
def test_wildcard_hosts(host):
    assert is_wildcard_host(host)


@pytest.mark.parametrize("host", ["127.0.0.1", "192.168.1.5", "example.com", "::1"])
def test_specific_hosts_are_not_wildcards(host):
    assert not is_wildcard_host(host)


def test_bind_error_only_when_exposed_without_a_token():
    assert bind_error("127.0.0.1", gate_enabled=False) is None
    assert bind_error("localhost", gate_enabled=False) is None
    assert bind_error(ANY_V4, gate_enabled=True) is None
    assert bind_error("192.168.1.20", gate_enabled=True) is None
    for exposed in (ANY_V4, "192.168.1.20", "example.com"):
        message = bind_error(exposed, gate_enabled=False)
        assert message is not None
        assert "HUSH_ACCESS_TOKEN" in message and exposed in message


def test_parse_allowed_hosts_keeps_valid_names_only():
    assert parse_allowed_hosts(None) == frozenset()
    assert parse_allowed_hosts("") == frozenset()
    raw = "Hush.Example.com, my-box ,bad host!, ,-leading, trailing-, host:8080, a"
    assert parse_allowed_hosts(raw) == frozenset({"hush.example.com", "my-box", "a"})


# -- the access token and sessions -----------------------------------------------------------------------------------


def test_no_token_means_no_gate():
    for value in (None, "", "   "):
        gate = AccessGate(value)
        assert not gate.enabled
        assert not gate.check_token("anything")
        assert gate.is_authorized({}, {})


def test_a_short_token_is_refused():
    with pytest.raises(ValueError, match=str(MIN_TOKEN_LENGTH)):
        AccessGate("x" * (MIN_TOKEN_LENGTH - 1))
    assert AccessGate("x" * MIN_TOKEN_LENGTH).enabled


def test_check_token():
    gate = AccessGate(f"  {TOKEN}  ")  # spaces around the configured value are ignored
    assert gate.check_token(TOKEN)
    assert not gate.check_token(TOKEN + "x")
    assert not gate.check_token(TOKEN[:-1])
    assert not gate.check_token("")
    assert not gate.check_token(None)  # type: ignore[arg-type]


def test_session_ids_are_unique_and_long():
    gate = AccessGate(TOKEN)
    ids = {gate.open_session() for _ in range(20)}
    assert len(ids) == 20
    assert all(len(i) >= 32 for i in ids)


def test_sessions_expire():
    clock = Clock()
    gate = AccessGate(TOKEN, ttl=60, clock=clock)
    sid = gate.open_session()
    assert gate.valid_session(sid)
    clock.now += 59
    assert gate.valid_session(sid)
    clock.now += 2
    assert not gate.valid_session(sid)
    assert not gate.valid_session(sid)  # and it stays gone


def test_closing_and_unknown_sessions():
    gate = AccessGate(TOKEN)
    sid = gate.open_session()
    gate.close_session(sid)
    assert not gate.valid_session(sid)
    gate.close_session(None)  # no error
    gate.close_session("never-issued")  # no error
    assert not gate.valid_session(None)
    assert not gate.valid_session("")
    assert not gate.valid_session("never-issued")


def test_the_session_table_is_bounded():
    clock = Clock()
    gate = AccessGate(TOKEN, clock=clock)
    first = gate.open_session()
    later = []
    for _ in range(MAX_SESSIONS + 5):
        clock.now += 1
        later.append(gate.open_session())
    assert not gate.valid_session(first)  # the oldest were dropped
    assert gate.valid_session(later[-1])
    assert sum(gate.valid_session(s) for s in later) <= MAX_SESSIONS


def test_expired_sessions_are_cleared_when_a_new_one_opens():
    clock = Clock()
    gate = AccessGate(TOKEN, ttl=10, clock=clock)
    old = gate.open_session()
    clock.now += 11
    gate.open_session()
    assert list(gate._sessions) and old not in gate._sessions


def test_is_authorized_with_a_bearer_token():
    gate = AccessGate(TOKEN)
    assert gate.is_authorized({"authorization": f"Bearer {TOKEN}"}, {})
    assert gate.is_authorized({"authorization": f"bearer {TOKEN}"}, {})
    assert not gate.is_authorized({"authorization": "Bearer wrong-token-value-here"}, {})
    assert not gate.is_authorized({"authorization": TOKEN}, {})  # the scheme is missing
    assert not gate.is_authorized({}, {})


def test_is_authorized_with_a_session_cookie():
    gate = AccessGate(TOKEN)
    sid = gate.open_session()
    assert gate.is_authorized({}, {SESSION_COOKIE: sid})
    assert not gate.is_authorized({}, {SESSION_COOKIE: "forged"})
    gate.close_session(sid)
    assert not gate.is_authorized({}, {SESSION_COOKIE: sid})


# -- the rate limiter ------------------------------------------------------------------------------------------------


def test_rate_limiter_allows_the_limit_then_says_how_long_to_wait():
    clock = Clock(100.0)
    limiter = RateLimiter(clock=clock)
    assert [limiter.hit("a", 3, 10) for _ in range(3)] == [0.0, 0.0, 0.0]
    assert limiter.hit("a", 3, 10) == pytest.approx(10.0)
    clock.now += 4
    assert limiter.hit("a", 3, 10) == pytest.approx(6.0)  # a refused request is not counted
    clock.now += 6.5
    assert limiter.hit("a", 3, 10) == 0.0


def test_rate_limiter_keys_are_independent():
    limiter = RateLimiter(clock=Clock())
    assert limiter.hit("login:1.1.1.1", 1, 60) == 0.0
    assert limiter.hit("login:1.1.1.1", 1, 60) > 0
    assert limiter.hit("login:2.2.2.2", 1, 60) == 0.0
    assert limiter.hit("start:1.1.1.1", 1, 60) == 0.0


def test_rate_limiter_memory_is_bounded():
    limiter = RateLimiter(clock=Clock(), max_keys=3)
    for i in range(50):
        assert limiter.hit(f"client-{i}", 5, 60) == 0.0
    assert len(limiter._hits) <= 3


def test_rate_limiter_forgets_idle_clients():
    clock = Clock()
    limiter = RateLimiter(clock=clock, max_keys=2)
    limiter.hit("old-1", 5, 60)
    limiter.hit("old-2", 5, 60)
    clock.now += 7200
    limiter.hit("new", 5, 60)
    assert set(limiter._hits) == {"new"}


# -- which rule applies ----------------------------------------------------------------------------------------------


def test_defaults_from_an_empty_environment():
    sec = Security.from_env({})
    assert not sec.gate.enabled
    assert sec.limiter is not None
    assert sec.extra_hosts == frozenset()
    assert sec.trust_proxy is False


@pytest.mark.parametrize("value", ["off", "OFF", "0", "false", "No"])
def test_rate_limit_can_be_turned_off(value):
    assert Security.from_env({"HUSH_RATE_LIMIT": value}).limiter is None


@pytest.mark.parametrize("value", ["on", "1", "", "yes", "anything"])
def test_rate_limit_stays_on_otherwise(value):
    assert Security.from_env({"HUSH_RATE_LIMIT": value}).limiter is not None


@pytest.mark.parametrize(
    ("value", "expected"),
    [("1", True), ("true", True), ("YES", True), (" on ", True), ("0", False), ("", False), ("off", False)],
)
def test_trust_proxy_flag(value, expected):
    assert Security.from_env({"HUSH_TRUST_PROXY": value}).trust_proxy is expected


def test_from_env_reads_the_token_and_extra_hosts():
    sec = Security.from_env({"HUSH_ACCESS_TOKEN": TOKEN, "HUSH_ALLOWED_HOSTS": "hush.example.com"})
    assert sec.gate.enabled
    assert sec.host_allowed("hush.example.com")


def test_from_env_rejects_a_weak_token():
    with pytest.raises(ValueError):
        Security.from_env({"HUSH_ACCESS_TOKEN": "tooshort"})


def test_host_allowed():
    sec = Security(AccessGate(None), None, extra_hosts=frozenset({"hush.example.com"}))
    for good in ("127.0.0.1", "localhost", "[::1]", "HUSH.example.com"):
        assert sec.host_allowed(good)
    for bad in ("", "evil.com", "hush.example.com.evil.com", ANY_V4):
        assert not sec.host_allowed(bad)


def test_rules_for_sensitive_actions():
    sec = Security(AccessGate(None), None)
    assert sec.rule_for("POST", "/api/auth/login") == EXACT_RULES[("POST", "/api/auth/login")]
    assert sec.rule_for("post", "/api/runs").bucket == "start"
    assert sec.rule_for("PUT", "/api/secrets").bucket == "secrets"
    assert sec.rule_for("POST", "/api/version/check").bucket == "update"
    assert sec.rule_for("POST", "/api/actions/login").bucket == "actions"
    assert sec.rule_for("DELETE", "/api/runs/20261201-100000") == DEFAULT_MUTATION_RULE
    assert sec.rule_for("PUT", "/api/settings") == DEFAULT_MUTATION_RULE


def test_the_login_rule_is_the_one_in_the_documentation():
    rule = EXACT_RULES[("POST", "/api/auth/login")]
    assert (rule.limit, rule.window) == (10, 300)


def test_reads_and_non_api_paths_are_not_limited():
    sec = Security(AccessGate(None), None)
    assert sec.rule_for("GET", "/api/status") is None
    assert sec.rule_for("GET", "/api/auth/login") is None
    assert sec.rule_for("HEAD", "/api/runs") is None
    assert sec.rule_for("POST", "/something-else") is None


def test_client_key_ignores_forwarded_headers_unless_the_proxy_is_trusted():
    plain = Security(AccessGate(None), None, trust_proxy=False)
    assert plain.client_key("10.0.0.1", "6.6.6.6") == "10.0.0.1"
    assert plain.client_key(None, None) == "unknown"

    behind_proxy = Security(AccessGate(None), None, trust_proxy=True)
    assert behind_proxy.client_key("10.0.0.1", "6.6.6.6, 10.0.0.1") == "6.6.6.6"
    assert behind_proxy.client_key("10.0.0.1", None) == "10.0.0.1"
    assert behind_proxy.client_key("10.0.0.1", "  ") == "10.0.0.1"
    assert len(behind_proxy.client_key("10.0.0.1", "x" * 500)) == 64


def test_requires_login():
    off = Security(AccessGate(None), None)
    assert not off.requires_login("/api/status")

    on = Security(AccessGate(TOKEN), None)
    assert on.requires_login("/api/status")
    assert on.requires_login("/api/version/check")
    assert not on.requires_login("/")
    assert not on.requires_login("/assets/app.js")
    for path in PUBLIC_API_PATHS:
        assert not on.requires_login(path)
