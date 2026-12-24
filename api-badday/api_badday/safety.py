"""Safety helpers to keep api-badday strictly local and free of logged secrets."""

from __future__ import annotations

import ipaddress
from urllib.parse import parse_qsl, urlsplit

LOCAL_HOSTNAMES = {"localhost", "127.0.0.1", "::1"}

SENSITIVE_HEADER_NAMES = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "cookie",
        "set-cookie",
        "x-api-key",
        "api-key",
        "x-auth-token",
        "x-access-token",
        "x-secret",
        "x-csrf-token",
        "x-xsrf-token",
    }
)


def is_localhost_address(host: str) -> bool:
    """Return True only when host binds strictly to the loopback interface."""
    normalized = host.strip().lower().strip("[]")
    if normalized in LOCAL_HOSTNAMES:
        return True
    try:
        ip = ipaddress.ip_address(normalized)
    except ValueError:
        return False
    return ip.is_loopback


def validate_listen_host(host: str) -> str:
    """Reject non-localhost bind addresses."""
    if not is_localhost_address(host):
        raise ValueError(
            f"Refusing to bind to {host!r}. api-badday is for local development only "
            "and must listen on localhost (127.0.0.1, ::1, or localhost)."
        )
    return host.strip().strip("[]")


def validate_target_url(target_url: str) -> str:
    """Validate that the target base URL uses http or https and has a host."""
    cleaned = target_url.strip().rstrip("/")
    parsed = urlsplit(cleaned)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(
            f"Invalid target URL scheme {parsed.scheme!r}. Use http:// or https://."
        )
    if not parsed.hostname:
        raise ValueError("Invalid target URL: missing hostname.")
    if parsed.username or parsed.password:
        raise ValueError(
            "Do not put credentials inside --target. Pass auth headers from your app instead."
        )
    return cleaned


def sanitize_path_for_log(raw_target: str) -> str:
    """Return only the path and redacted query key names — never query values.

    Example: '/items?page=2&api_key=abc123' -> '/items?page=[redacted]&api_key=[redacted]'
    Fragments, usernames, and raw secret values are never kept.
    """
    parsed = urlsplit(raw_target)
    path = parsed.path or "/"
    if not parsed.query:
        return path
    keys = [key for key, _ in parse_qsl(parsed.query, keep_blank_values=True)]
    if not keys:
        return f"{path}?[redacted]"
    redacted_pairs = "&".join(f"{key}=[redacted]" for key in keys)
    return f"{path}?{redacted_pairs}"
