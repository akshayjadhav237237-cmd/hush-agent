"""Tests for SSRF-safe webhook notifications."""

from __future__ import annotations

import hashlib
import hmac
import json
import urllib.error
import urllib.request

import pytest

from core.webhooks import (
    SUPPORTED_FORMATS,
    format_payload,
    send_webhook,
    sign_payload,
    validate_webhook_url,
)


def _fake_api_secret() -> str:
    return "sk-" + "live-" + "1234567890" + "abcdefghij"


def _fake_signing_secret() -> str:
    return "whsec_" + "runtime_" + "secret_" + "value_99"


def _fake_query_token() -> str:
    return "tok_" + "query_" + "sensitive_" + "abc123"


def _public_resolver(_host: str) -> list[str]:
    return ["93.184.216.34"]


class _FakeResponse:
    def __init__(self, status: int = 204) -> None:
        self.status = status

    def getcode(self) -> int:
        return self.status

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        return None


def test_supported_formats() -> None:
    assert SUPPORTED_FORMATS == ("generic", "slack", "discord")


def test_validate_webhook_url_allows_public_https() -> None:
    url = "https://hooks.example.com/notify"
    assert validate_webhook_url(url, resolver=_public_resolver) == url


def test_validate_webhook_url_allows_http_only_when_enabled() -> None:
    url = "http://hooks.example.com/notify"
    with pytest.raises(ValueError):
        validate_webhook_url(url, resolver=_public_resolver)
    assert validate_webhook_url(url, allow_http=True, resolver=_public_resolver) == url


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "http://93.184.216.34/hook",
        "ftp://93.184.216.34/hook",
        "https:///no-host",
        "https://user:pass@93.184.216.34/hook",
        "https://localhost/hook",
        "https://sub.localhost/hook",
        "https://printer.local/hook",
        "https://metadata.google.internal/computeMetadata/v1/",
        "https://127.0.0.1/hook",
        "https://10.0.0.5/hook",
        "https://192.168.1.10/hook",
        "https://169.254.169.254/latest/meta-data/",
        "https://[::1]/hook",
        "https://[::ffff:127.0.0.1]/hook",
    ],
)
def test_validate_webhook_url_rejects_unsafe_urls(bad_url: str) -> None:
    with pytest.raises(ValueError):
        validate_webhook_url(bad_url, resolver=_public_resolver)


def test_validate_webhook_url_rejects_dns_resolving_to_private_ip() -> None:
    with pytest.raises(ValueError):
        validate_webhook_url(
            "https://internal.example.com/hook",
            resolver=lambda _host: ["10.20.30.40"],
        )


def test_validate_webhook_url_rejects_dns_resolving_to_ipv4_mapped_loopback() -> None:
    with pytest.raises(ValueError):
        validate_webhook_url(
            "https://mapped.example.com/hook",
            resolver=lambda _host: ["::ffff:127.0.0.1"],
        )


def test_format_payload_redacts_secrets_for_all_formats() -> None:
    secret = _fake_api_secret()
    title = f"Run finished with {secret}"
    detail = f"Detail leaked {secret}"
    meta = {"token": f"Header {secret}", "step": 3}

    discord = format_payload("discord", "finish", title, detail, meta=meta)
    assert "embeds" in discord and len(discord["embeds"]) == 1
    embed = discord["embeds"][0]
    assert isinstance(embed["color"], int)
    assert secret not in json.dumps(discord)
    assert "[REDACTED]" in embed["title"]
    assert "[REDACTED]" in embed["description"]
    assert any("[REDACTED]" in f["value"] for f in embed["fields"])

    slack = format_payload("slack", "finish", title, detail, meta=meta)
    assert "text" in slack and "blocks" in slack
    assert secret not in json.dumps(slack)
    assert "[REDACTED]" in slack["text"]

    generic = format_payload("generic", "finish", title, detail, meta=meta)
    assert generic["event"] == "finish"
    assert secret not in json.dumps(generic)
    assert "[REDACTED]" in generic["title"]
    assert "[REDACTED]" in generic["detail"]
    assert "[REDACTED]" in generic["meta"]["token"]
    assert generic["meta"]["step"] == 3


def test_format_payload_rejects_unknown_format() -> None:
    with pytest.raises(ValueError):
        format_payload("teams", "finish", "Title")


def test_sign_payload_matches_hmac_sha256() -> None:
    secret = _fake_signing_secret()
    body = b'{"event":"finish","title":"ok"}'
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    assert sign_payload(body, secret) == expected


@pytest.mark.parametrize("status_code", [204, 200])
def test_send_webhook_success_and_headers(status_code: int) -> None:
    signing_secret = _fake_signing_secret()
    captured: dict[str, object] = {}

    def _opener(req: urllib.request.Request, timeout: float = 5.0) -> _FakeResponse:
        captured["req"] = req
        captured["timeout"] = timeout
        return _FakeResponse(status=status_code)

    result = send_webhook(
        "https://hooks.example.com/events",
        "finish",
        "Task complete",
        "All checks passed",
        fmt="generic",
        signing_secret=signing_secret,
        meta={"run": "r1"},
        timeout_s=3.5,
        opener=_opener,
        resolver=_public_resolver,
    )

    assert result == {"ok": True, "status": status_code, "error": None}
    req = captured["req"]
    assert isinstance(req, urllib.request.Request)
    assert captured["timeout"] == 3.5
    assert req.get_header("X-hush-event") == "finish"
    expected_sig = sign_payload(req.data or b"", signing_secret)
    assert req.get_header("X-hush-signature") == expected_sig


def test_send_webhook_blocks_invalid_url_without_calling_opener() -> None:
    called = False

    def _opener(_req: urllib.request.Request, timeout: float = 5.0) -> _FakeResponse:
        nonlocal called
        called = True
        return _FakeResponse(200)

    result = send_webhook(
        "https://127.0.0.1/hook",
        "kill",
        "Aborted",
        opener=_opener,
        resolver=_public_resolver,
    )

    assert called is False
    assert result["ok"] is False
    assert result["status"] is None
    assert result["error"]


def test_send_webhook_handles_http_500_without_leaking_secrets() -> None:
    signing_secret = _fake_signing_secret()
    query_token = _fake_query_token()
    url = f"https://hooks.example.com/events?token={query_token}"

    def _opener(_req: urllib.request.Request, timeout: float = 5.0) -> _FakeResponse:
        return _FakeResponse(status=500)

    result = send_webhook(
        url,
        "error",
        "Boom",
        signing_secret=signing_secret,
        opener=_opener,
        resolver=_public_resolver,
    )

    assert result == {"ok": False, "status": 500, "error": "HTTP 500"}
    assert signing_secret not in str(result)
    assert query_token not in str(result)


def test_send_webhook_handles_urlerror_without_leaking_secrets() -> None:
    signing_secret = _fake_signing_secret()
    query_token = _fake_query_token()
    url = f"https://hooks.example.com/events?token={query_token}"

    def _opener(_req: urllib.request.Request, timeout: float = 5.0) -> _FakeResponse:
        raise urllib.error.URLError(f"Failed for {url} with key {signing_secret}")

    result = send_webhook(
        url,
        "error",
        "Network down",
        signing_secret=signing_secret,
        opener=_opener,
        resolver=_public_resolver,
    )

    assert result["ok"] is False
    assert result["status"] is None
    assert result["error"] is not None
    assert signing_secret not in result["error"]
    assert query_token not in result["error"]
