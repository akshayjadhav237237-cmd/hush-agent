"""SSRF-safe optional webhook notifications for Slack, Discord, and generic signed JSON."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

from core.audit import redact

SUPPORTED_FORMATS: tuple[str, ...] = ("generic", "slack", "discord")

_BLOCKED_HOSTS: frozenset[str] = frozenset(
    {
        "localhost",
        "metadata.google.internal",
        "169.254.169.254",
    }
)

_BLOCKED_SUFFIXES: tuple[str, ...] = (
    ".localhost",
    ".local",
)

_EVENT_COLORS: dict[str, int] = {
    "finish": 0x2ECC71,
    "checkpoint": 0x3498DB,
    "gate": 0xF39C12,
    "limit": 0xE67E22,
    "retry": 0xF1C40F,
    "kill": 0xE74C3C,
    "failsafe_abort": 0xC0392B,
    "error": 0xE74C3C,
}
_DEFAULT_EMBED_COLOR: int = 0x5865F2


def _default_resolver(hostname: str) -> list[str]:
    """Resolve hostname to a list of unique IP address strings via getaddrinfo."""
    infos = socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)
    ips: list[str] = []
    seen: set[str] = set()
    for info in infos:
        addr = info[4][0]
        if isinstance(addr, str) and addr not in seen:
            seen.add(addr)
            ips.append(addr)
    return ips


def _is_blocked_ip(ip_str: str) -> bool:
    """Return True if the IP is invalid, non-public, or an IPv4-mapped blocked IPv6 address."""
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True

    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        mapped = ip.ipv4_mapped
        if (
            mapped.is_private
            or mapped.is_loopback
            or mapped.is_link_local
            or mapped.is_multicast
            or mapped.is_reserved
            or mapped.is_unspecified
        ):
            return True

    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_webhook_url(
    url: str,
    *,
    allow_http: bool = False,
    resolver: Callable[[str], list[str]] | None = None,
) -> str:
    """Validate a webhook URL against SSRF and scheme rules, returning the cleaned URL."""
    if not isinstance(url, str) or not url.strip():
        raise ValueError("Webhook URL must be a non-empty string")

    cleaned = url.strip()
    parsed = urllib.parse.urlparse(cleaned)

    allowed_schemes = ("https", "http") if allow_http else ("https",)
    if parsed.scheme.lower() not in allowed_schemes:
        raise ValueError(f"Unsupported webhook URL scheme: {parsed.scheme or '<missing>'}")

    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise ValueError("Webhook URL must not contain userinfo")

    if not parsed.hostname:
        raise ValueError("Webhook URL is missing a hostname")

    host = parsed.hostname.rstrip(".").lower()
    if host in _BLOCKED_HOSTS or host.endswith(_BLOCKED_SUFFIXES):
        raise ValueError(f"Blocked webhook host: {host}")

    # Check literal IP addresses directly before invoking DNS resolution.
    try:
        ipaddress.ip_address(host)
    except ValueError:
        resolve_fn = resolver if resolver is not None else _default_resolver
        try:
            resolved_ips = resolve_fn(host)
        except OSError as exc:
            raise ValueError(f"Could not resolve webhook host {host}: {exc}") from None
        if not resolved_ips:
            raise ValueError(f"Webhook host {host} resolved to no IP addresses") from None
        for ip_str in resolved_ips:
            if _is_blocked_ip(ip_str):
                raise ValueError(f"Webhook host {host} resolved to a blocked IP address") from None
    else:
        if _is_blocked_ip(host):
            raise ValueError(f"Blocked webhook IP address: {host}")

    return cleaned


def _redact_meta(value: Any) -> Any:
    """Recursively redact string values inside metadata structures."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {str(k): _redact_meta(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact_meta(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_meta(item) for item in value)
    return value


def format_payload(
    fmt: str,
    event: str,
    title: str,
    detail: str = "",
    *,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Format and redact a webhook notification payload for the target format."""
    if fmt not in SUPPORTED_FORMATS:
        raise ValueError(f"Unsupported webhook format: {fmt!r}")

    safe_title = redact(title)
    safe_detail = redact(detail)
    safe_meta: dict[str, Any] = _redact_meta(meta) if meta else {}

    if fmt == "discord":
        fields = [
            {"name": k, "value": str(v), "inline": True}
            for k, v in safe_meta.items()
        ]
        return {
            "embeds": [
                {
                    "title": safe_title,
                    "description": safe_detail,
                    "color": _EVENT_COLORS.get(event, _DEFAULT_EMBED_COLOR),
                    "fields": fields,
                }
            ]
        }

    if fmt == "slack":
        text = f"{safe_title}\n{safe_detail}".strip()
        blocks: list[dict[str, Any]] = [
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": text},
            }
        ]
        if safe_meta:
            blocks.append(
                {
                    "type": "section",
                    "fields": [
                        {"type": "mrkdwn", "text": f"*{k}*\n{v}"}
                        for k, v in safe_meta.items()
                    ],
                }
            )
        return {"text": text, "blocks": blocks}

    return {
        "event": event,
        "title": safe_title,
        "detail": safe_detail,
        "meta": safe_meta,
    }


def sign_payload(body_bytes: bytes, secret: str) -> str:
    """Compute HMAC-SHA256 webhook signature header value."""
    digest = hmac.new(secret.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def _sanitize_error(message: str, url: str = "", signing_secret: str | None = None) -> str:
    """Remove signing secrets and URL query tokens from error messages."""
    sanitized = message
    if signing_secret:
        sanitized = sanitized.replace(signing_secret, "[REDACTED]")
    if url:
        parsed = urllib.parse.urlparse(url)
        if parsed.query:
            sanitized = sanitized.replace(parsed.query, "[REDACTED]")
        if "?" in url:
            sanitized = sanitized.replace(url, f"{parsed.scheme}://{parsed.netloc}{parsed.path}?[REDACTED]")
    return redact(sanitized)


def send_webhook(
    url: str,
    event: str,
    title: str,
    detail: str = "",
    *,
    fmt: str = "generic",
    signing_secret: str | None = None,
    meta: dict[str, Any] | None = None,
    timeout_s: float = 5.0,
    allow_http: bool = False,
    opener: Callable[..., Any] | None = None,
    resolver: Callable[[str], list[str]] | None = None,
) -> dict[str, Any]:
    """Validate, format, optionally sign, and deliver a webhook without raising."""
    try:
        validated_url = validate_webhook_url(url, allow_http=allow_http, resolver=resolver)
        payload = format_payload(fmt, event, title, detail, meta=meta)
    except Exception as exc:
        return {
            "ok": False,
            "status": None,
            "error": _sanitize_error(str(exc), url, signing_secret),
        }

    body_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    headers: dict[str, str] = {
        "Content-Type": "application/json",
        "X-Hush-Event": event,
        "User-Agent": "Hush-Webhook/1.0",
    }
    if signing_secret:
        headers["X-Hush-Signature"] = sign_payload(body_bytes, signing_secret)

    req = urllib.request.Request(  # noqa: S310 - scheme validated to https/http by validate_webhook_url()
        validated_url,
        data=body_bytes,
        headers=headers,
        method="POST",
    )

    try:
        if opener is not None:
            resp = opener(req, timeout=timeout_s)
        else:
            context = ssl.create_default_context()
            resp = urllib.request.urlopen(req, timeout=timeout_s, context=context)  # noqa: S310  # nosec B310 - scheme validated above

        with resp:
            status = getattr(resp, "status", None)
            if status is None and hasattr(resp, "getcode"):
                status = resp.getcode()
        if isinstance(status, int):
            ok = 200 <= status < 300
            return {
                "ok": ok,
                "status": status,
                "error": None if ok else f"HTTP {status}",
            }
        return {"ok": True, "status": None, "error": None}
    except urllib.error.HTTPError as exc:
        err_text = _sanitize_error(f"HTTP {exc.code}: {exc.reason}", validated_url, signing_secret)
        return {"ok": False, "status": exc.code, "error": err_text}
    except Exception as exc:
        return {
            "ok": False,
            "status": None,
            "error": _sanitize_error(str(exc), validated_url, signing_secret),
        }
