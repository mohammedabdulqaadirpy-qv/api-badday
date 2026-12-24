"""Localhost-only HTTP proxy server for api-badday."""

from __future__ import annotations

import http.client
import json
import ssl
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TextIO
from urllib.parse import urlsplit

from .report import RequestRecord, RunReport
from .safety import sanitize_path_for_log, validate_listen_host, validate_target_url
from .scenarios import ScenarioEngine

HOP_BY_HOP_HEADERS = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
    }
)


def _join_target_path(base_path: str, request_target: str) -> str:
    """Combine a target base path (like /v1) with an incoming request path and query."""
    parsed = urlsplit(request_target)
    req_path = parsed.path or "/"
    base = base_path.rstrip("/")
    full_path = f"{base}{req_path}" if base else req_path
    if parsed.query:
        return f"{full_path}?{parsed.query}"
    return full_path


class BadDayProxyServer(ThreadingHTTPServer):
    """Threading HTTP server configured with a scenario engine and report."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        *,
        target_url: str,
        engine: ScenarioEngine,
        report: RunReport,
        out: TextIO | None = None,
        timeout_s: float = 15.0,
        max_requests: int | None = None,
    ) -> None:
        host = validate_listen_host(server_address[0])
        self.target_url = validate_target_url(target_url)
        self.parsed_target = urlsplit(self.target_url)
        self.engine = engine
        self.report = report
        self.out = out if out is not None else sys.stdout
        self.timeout_s = timeout_s
        self.max_requests = max_requests
        self._out_lock = threading.Lock()
        self._count_lock = threading.Lock()
        self._handled_count = 0
        super().__init__((host, server_address[1]), BadDayRequestHandler)

    def emit_line(self, line: str) -> None:
        with self._out_lock:
            self.out.write(line + "\n")
            self.out.flush()

    def note_request_finished(self) -> None:
        if self.max_requests is None:
            return
        should_stop = False
        with self._count_lock:
            self._handled_count += 1
            if self._handled_count >= self.max_requests:
                should_stop = True
        if should_stop:
            threading.Thread(target=self.shutdown, daemon=True).start()


class BadDayRequestHandler(BaseHTTPRequestHandler):
    """Handles proxied requests without logging headers, query values, or bodies."""

    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: object) -> None:
        # Suppress BaseHTTPRequestHandler's default access log because it prints
        # raw request lines including query string secrets.
        return

    def _read_request_body(self) -> bytes:
        length_header = self.headers.get("Content-Length")
        if not length_header:
            return b""
        try:
            length = int(length_header)
        except ValueError:
            return b""
        if length <= 0:
            return b""
        return self.rfile.read(length)

    def _send_bytes(
        self,
        status_code: int,
        reason: str,
        headers: list[tuple[str, str]],
        body: bytes,
    ) -> None:
        self.send_response(status_code, reason)
        has_content_length = False
        for name, value in headers:
            if name.lower() == "content-length":
                has_content_length = True
            self.send_header(name, value)
        if not has_content_length:
            self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD" and body:
            self.wfile.write(body)
        self.close_connection = True

    def _forward_upstream(self, request_body: bytes) -> tuple[int, str, list[tuple[str, str]], bytes]:
        srv: BadDayProxyServer = self.server  # type: ignore[assignment]
        parsed = srv.parsed_target
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        assert parsed.hostname is not None

        if parsed.scheme == "https":
            context = ssl.create_default_context()
            conn: http.client.HTTPConnection = http.client.HTTPSConnection(
                parsed.hostname, port=port, timeout=srv.timeout_s, context=context
            )
        else:
            conn = http.client.HTTPConnection(
                parsed.hostname, port=port, timeout=srv.timeout_s
            )

        # Forward headers on the wire (including auth/cookies) so the app works
        # transparently, without ever saving or logging their values.
        forward_headers: dict[str, str] = {}
        connection_tokens = {
            token.strip().lower()
            for token in self.headers.get("Connection", "").split(",")
            if token.strip()
        }
        for name, value in self.headers.items():
            lower = name.lower()
            if lower in HOP_BY_HOP_HEADERS or lower in connection_tokens:
                continue
            if lower == "host":
                continue
            forward_headers[name] = value

        default_port = 443 if parsed.scheme == "https" else 80
        host_header = (
            f"{parsed.hostname}:{port}" if port != default_port else parsed.hostname
        )
        forward_headers["Host"] = host_header
        forward_headers["Connection"] = "close"

        upstream_path = _join_target_path(parsed.path, self.path)
        try:
            conn.request(
                self.command,
                upstream_path,
                body=request_body if request_body else None,
                headers=forward_headers,
            )
            resp = conn.getresponse()
            body = b"" if self.command == "HEAD" else resp.read()
            resp_connection_tokens = {
                token.strip().lower()
                for token in (resp.getheader("Connection") or "").split(",")
                if token.strip()
            }
            resp_headers: list[tuple[str, str]] = []
            for name, value in resp.getheaders():
                lower = name.lower()
                if (
                    lower in HOP_BY_HOP_HEADERS
                    or lower in resp_connection_tokens
                    or lower == "content-length"
                ):
                    continue
                resp_headers.append((name, value))
            return resp.status, resp.reason, resp_headers, body
        finally:
            conn.close()

    def _handle_any(self) -> None:
        srv: BadDayProxyServer = self.server  # type: ignore[assignment]
        start = time.monotonic()
        safe_path = sanitize_path_for_log(self.path)
        request_body = self._read_request_body()

        decision = srv.engine.decide()
        status_code = 502
        detail = decision.detail
        retry_after_s: int | None = None

        if decision.injected:
            assert decision.status_code is not None
            status_code = decision.status_code
            headers = list(decision.headers)
            headers.append(("X-Api-Badday-Scenario", decision.scenario_applied))
            if decision.scenario_applied == "rate-limit":
                retry_after_s = srv.engine.retry_after
            reason = "Too Many Requests" if status_code == 429 else "Injected Failure"
            self._send_bytes(status_code, reason, headers, decision.body)
        else:
            try:
                status_code, reason, headers, body = self._forward_upstream(request_body)
                headers.append(("X-Api-Badday-Scenario", "none"))
                self._send_bytes(status_code, reason, headers, body)
            except OSError as exc:
                status_code = 502
                detail = f"upstream connection failed ({type(exc).__name__})"
                error_body = json.dumps(
                    {
                        "error": "bad_gateway",
                        "message": "api-badday could not reach the target API.",
                    }
                ).encode("utf-8")
                self._send_bytes(
                    502,
                    "Bad Gateway",
                    [
                        ("Content-Type", "application/json; charset=utf-8"),
                        ("X-Api-Badday-Scenario", "upstream-error"),
                    ],
                    error_body,
                )

        duration_ms = (time.monotonic() - start) * 1000.0
        rec: RequestRecord = srv.report.record(
            method=self.command,
            safe_path=safe_path,
            scenario_applied=decision.scenario_applied,
            injected=decision.injected,
            status_code=status_code,
            duration_ms=duration_ms,
            detail=detail,
            retry_after_s=retry_after_s,
        )
        srv.emit_line(srv.report.format_line(rec))
        srv.note_request_finished()

    do_GET = _handle_any
    do_POST = _handle_any
    do_PUT = _handle_any
    do_PATCH = _handle_any
    do_DELETE = _handle_any
    do_HEAD = _handle_any
    do_OPTIONS = _handle_any
