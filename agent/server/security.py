"""Access control and abuse limits for the Hush control server.

On your own computer the server listens on 127.0.0.1 only and needs no sign-in: the Host and Origin checks already stop other
websites in your browser from talking to it. As soon as the server can be reached from somewhere else (Docker, a spare
machine, a tunnel, a reverse proxy) it must be protected by an access token, because the server can start runs that spend
API credits and write files.

This module holds the pieces, free of FastAPI so they are easy to test:

* ``AccessGate``: one shared access token (``HUSH_ACCESS_TOKEN``), compared in constant time, exchanged for a random
  HttpOnly, SameSite=Strict session cookie. Scripts may send ``Authorization: Bearer <token>`` instead.
* ``RateLimiter``: a sliding-window limit per client and action, so a stolen cookie or a guessing script cannot hammer
  expensive or sensitive endpoints.
* ``Security``: reads the settings from the environment and decides which rule applies to a request.
"""

from __future__ import annotations

import hmac
import ipaddress
import re
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
SESSION_COOKIE = "hush_session"
SESSION_TTL_SECONDS = 12 * 60 * 60
MAX_SESSIONS = 100
MIN_TOKEN_LENGTH = 16

# Answered without signing in: the dashboard needs them to know whether to show the sign-in screen.
PUBLIC_API_PATHS = frozenset({"/api/auth/status", "/api/auth/login", "/api/auth/logout", "/api/version"})

_HOSTNAME_RE = re.compile(r"^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?$")


def is_loopback_host(host: str) -> bool:
    """True for 127.0.0.1, localhost, ::1 and any other loopback address."""
    h = (host or "").strip().lower().strip("[]")
    if h in LOOPBACK_HOSTS:
        return True
    try:
        return ipaddress.ip_address(h).is_loopback
    except ValueError:
        return False


def is_wildcard_host(host: str) -> bool:
    """True for the "listen on every network interface" addresses (IPv4 and IPv6), or an empty value."""
    h = (host or "").strip().strip("[]")
    if not h:
        return True
    try:
        return ipaddress.ip_address(h).is_unspecified
    except ValueError:
        return False


def bind_error(host: str, gate_enabled: bool) -> str | None:
    """Why the server must not start on ``host`` with this configuration, or None when it is fine."""
    if is_loopback_host(host) or gate_enabled:
        return None
    return (
        f"Refusing to listen on {host} without an access token. Anyone who can reach that address could start runs "
        "and read your results. Set HUSH_ACCESS_TOKEN to a long random value "
        '(python -c "import secrets; print(secrets.token_urlsafe(32))"), or listen on 127.0.0.1.'
    )


class AccessGate:
    """Shared-token sign-in with in-memory sessions."""

    def __init__(
        self,
        token: str | None,
        ttl: float = SESSION_TTL_SECONDS,
        clock: Callable[[], float] = time.time,
    ) -> None:
        cleaned = (token or "").strip()
        if cleaned and len(cleaned) < MIN_TOKEN_LENGTH:
            raise ValueError(f"HUSH_ACCESS_TOKEN must be at least {MIN_TOKEN_LENGTH} characters long.")
        self._token = cleaned.encode("utf-8")
        self._ttl = ttl
        self._clock = clock
        self._sessions: dict[str, float] = {}
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return bool(self._token)

    def check_token(self, candidate: str) -> bool:
        """Constant-time comparison. Always False when no token is configured."""
        return self.enabled and hmac.compare_digest((candidate or "").encode("utf-8"), self._token)

    def open_session(self) -> str:
        sid = secrets.token_urlsafe(32)
        now = self._clock()
        with self._lock:
            self._sessions = {s: exp for s, exp in self._sessions.items() if exp > now}
            while len(self._sessions) >= MAX_SESSIONS:
                self._sessions.pop(min(self._sessions, key=lambda s: self._sessions[s]))
            self._sessions[sid] = now + self._ttl
        return sid

    def valid_session(self, sid: str | None) -> bool:
        if not sid:
            return False
        with self._lock:
            expires = self._sessions.get(sid)
            if expires is None:
                return False
            if expires <= self._clock():
                self._sessions.pop(sid, None)
                return False
            return True

    def close_session(self, sid: str | None) -> None:
        if sid:
            with self._lock:
                self._sessions.pop(sid, None)

    def is_authorized(self, headers: Mapping[str, str], cookies: Mapping[str, str]) -> bool:
        """True when no token is set, or the request carries the token or a live session cookie."""
        if not self.enabled:
            return True
        auth = headers.get("authorization", "")
        if auth[:7].lower() == "bearer " and self.check_token(auth[7:].strip()):
            return True
        return self.valid_session(cookies.get(SESSION_COOKIE))


@dataclass(frozen=True)
class Rule:
    """Allow ``limit`` requests per ``window`` seconds for one client in one bucket."""

    bucket: str
    limit: int
    window: float


# Exact (method, path) rules, then prefix rules, then the default for anything else that changes state.
EXACT_RULES: dict[tuple[str, str], Rule] = {
    ("POST", "/api/auth/login"): Rule("login", 10, 300),
    ("POST", "/api/runs"): Rule("start", 60, 60),
    ("PUT", "/api/secrets"): Rule("secrets", 60, 60),
    ("POST", "/api/ideas/refine"): Rule("refine", 30, 60),
    ("POST", "/api/readiness/model"): Rule("model", 30, 60),
    ("POST", "/api/doctor"): Rule("doctor", 20, 60),
    ("POST", "/api/version/check"): Rule("update", 10, 300),
}
PREFIX_RULES: tuple[tuple[str, Rule], ...] = (("/api/actions/", Rule("actions", 30, 60)),)
DEFAULT_MUTATION_RULE = Rule("mutate", 240, 60)
MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class RateLimiter:
    """Sliding-window limiter. ``hit`` records a request and says how long to wait when the limit is used up."""

    def __init__(self, clock: Callable[[], float] = time.monotonic, max_keys: int = 4096) -> None:
        self._clock = clock
        self._max_keys = max_keys
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, window: float) -> float:
        """Return 0.0 when the request is allowed (and count it), else the seconds to wait."""
        now = self._clock()
        with self._lock:
            if len(self._hits) >= self._max_keys:
                self._hits = {k: q for k, q in self._hits.items() if q and q[-1] > now - 3600}
                if len(self._hits) >= self._max_keys:
                    self._hits.clear()
            q = self._hits.setdefault(key, deque())
            while q and q[0] <= now - window:
                q.popleft()
            if len(q) >= limit:
                return max(q[0] + window - now, 0.001)
            q.append(now)
            return 0.0


def parse_allowed_hosts(raw: str | None) -> frozenset[str]:
    """Extra host names the server answers to, from a comma-separated list. Invalid entries are dropped."""
    hosts: set[str] = set()
    for part in (raw or "").split(","):
        name = part.strip().lower()
        if name and _HOSTNAME_RE.match(name):
            hosts.add(name)
    return frozenset(hosts)


class Security:
    """The server's access settings, read once from the environment."""

    def __init__(
        self,
        gate: AccessGate,
        limiter: RateLimiter | None,
        extra_hosts: frozenset[str] = frozenset(),
        trust_proxy: bool = False,
    ) -> None:
        self.gate = gate
        self.limiter = limiter
        self.extra_hosts = extra_hosts
        self.trust_proxy = trust_proxy

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Security:
        limited = (env.get("HUSH_RATE_LIMIT", "on") or "on").strip().lower() not in ("0", "off", "false", "no")
        return cls(
            gate=AccessGate(env.get("HUSH_ACCESS_TOKEN")),
            limiter=RateLimiter() if limited else None,
            extra_hosts=parse_allowed_hosts(env.get("HUSH_ALLOWED_HOSTS")),
            trust_proxy=(env.get("HUSH_TRUST_PROXY", "") or "").strip().lower() in ("1", "true", "yes", "on"),
        )

    def host_allowed(self, host: str) -> bool:
        h = (host or "").strip().lower().strip("[]")
        return is_loopback_host(h) or h in self.extra_hosts

    def rule_for(self, method: str, path: str) -> Rule | None:
        """The limit that applies to a request, or None for reads (the dashboard polls them every second)."""
        m = method.upper()
        if (m, path) in EXACT_RULES:
            return EXACT_RULES[(m, path)]
        if m not in MUTATING_METHODS or not path.startswith("/api/"):
            return None
        for prefix, rule in PREFIX_RULES:
            if path.startswith(prefix):
                return rule
        return DEFAULT_MUTATION_RULE

    def client_key(self, client_host: str | None, forwarded_for: str | None) -> str:
        """Who is asking. The ``X-Forwarded-For`` header is believed only when ``HUSH_TRUST_PROXY`` is on."""
        if self.trust_proxy and forwarded_for:
            first = forwarded_for.split(",")[0].strip()
            if first:
                return first[:64]
        return client_host or "unknown"

    def requires_login(self, path: str) -> bool:
        return self.gate.enabled and path.startswith("/api/") and path not in PUBLIC_API_PATHS
