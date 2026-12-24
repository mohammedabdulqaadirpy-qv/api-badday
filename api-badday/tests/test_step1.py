"""Unit and integration tests for api-badday Step 1 (pass-through & rate-limit)."""

from __future__ import annotations

import io
import json
import sys
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from api_badday.cli import _parse_rate  # noqa: E402
from api_badday.proxy import BadDayProxyServer  # noqa: E402
from api_badday.report import RunReport  # noqa: E402
from api_badday.safety import (  # noqa: E402
    sanitize_path_for_log,
    validate_listen_host,
    validate_target_url,
)
from api_badday.scenarios import ScenarioEngine  # noqa: E402
from demo.fake_api import create_fake_api_server  # noqa: E402


class SafetyTests(unittest.TestCase):
    def test_accepts_localhost_addresses(self) -> None:
        self.assertEqual(validate_listen_host("127.0.0.1"), "127.0.0.1")
        self.assertEqual(validate_listen_host("localhost"), "localhost")
        self.assertEqual(validate_listen_host("::1"), "::1")

    def test_rejects_non_localhost_addresses(self) -> None:
        for bad in ("0.0.0.0", "192.168.1.5", "example.com"):
            with self.assertRaises(ValueError):
                validate_listen_host(bad)

    def test_validate_target_url_rules(self) -> None:
        self.assertEqual(validate_target_url("https://example.com/"), "https://example.com")
        with self.assertRaises(ValueError):
            validate_target_url("ftp://example.com")
        with self.assertRaises(ValueError):
            validate_target_url("https://user:pass@example.com")

    def test_sanitize_path_redacts_all_query_values(self) -> None:
        raw = "/items?page=2&api_key=TOP_SECRET_123&token=XYZ#frag"
        cleaned = sanitize_path_for_log(raw)
        self.assertEqual(cleaned, "/items?page=[redacted]&api_key=[redacted]&token=[redacted]")
        self.assertNotIn("TOP_SECRET_123", cleaned)
        self.assertNotIn("XYZ", cleaned)
        self.assertNotIn("frag", cleaned)


class ScenarioTests(unittest.TestCase):
    def test_parse_rate_accepts_decimal_and_percent(self) -> None:
        self.assertAlmostEqual(_parse_rate("0.3"), 0.3)
        self.assertAlmostEqual(_parse_rate("30%"), 0.3)

    def test_seeded_rate_limit_is_repeatable(self) -> None:
        e1 = ScenarioEngine("rate-limit", failure_rate=0.4, seed=123, retry_after=2)
        e2 = ScenarioEngine("rate-limit", failure_rate=0.4, seed=123, retry_after=2)
        seq1 = [e1.decide().injected for _ in range(20)]
        seq2 = [e2.decide().injected for _ in range(20)]
        self.assertEqual(seq1, seq2)

    def test_none_never_injects(self) -> None:
        engine = ScenarioEngine("none", failure_rate=1.0, seed=1)
        self.assertFalse(any(engine.decide().injected for _ in range(10)))

    def test_planned_scenarios_report_clear_message(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            ScenarioEngine("slow")
        self.assertIn("Step 1", str(ctx.exception))


class ReportTests(unittest.TestCase):
    def test_honest_observation_for_pass_through(self) -> None:
        report = RunReport("none", "http://127.0.0.1:9000", 1.0, None)
        report.record(
            method="GET",
            safe_path="/health",
            scenario_applied="none",
            injected=False,
            status_code=200,
            duration_ms=4.2,
            detail="passed through unchanged",
            now=10.0,
        )
        summary = report.format_summary()
        self.assertIn("not tested", summary)
        self.assertNotIn("passed", summary.lower().replace("pass-through", ""))

    def test_detects_retry_and_retry_after_compliance(self) -> None:
        report = RunReport("rate-limit", "http://127.0.0.1:9000", 1.0, 7)
        r1 = report.record(
            method="GET",
            safe_path="/items",
            scenario_applied="rate-limit",
            injected=True,
            status_code=429,
            duration_ms=0.5,
            detail="429",
            retry_after_s=1,
            now=100.0,
        )
        r2 = report.record(
            method="GET",
            safe_path="/items",
            scenario_applied="none",
            injected=False,
            status_code=200,
            duration_ms=5.0,
            detail="pass",
            now=101.05,
        )
        self.assertEqual(r1.retried_by_seq, r2.seq)
        self.assertTrue(r1.retry_succeeded)
        self.assertTrue(r2.respected_retry_after)
        self.assertIn("observed a retry after 1", report.format_summary())


class ProxyIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.api = create_fake_api_server("127.0.0.1", 0)
        self.api_thread = threading.Thread(target=self.api.serve_forever, daemon=True)
        self.api_thread.start()
        self.target = f"http://127.0.0.1:{self.api.server_port}"

    def tearDown(self) -> None:
        self.api.shutdown()
        self.api.server_close()

    def _start_proxy(self, scenario: str, rate: float = 1.0, retry_after: int = 1) -> tuple[BadDayProxyServer, io.StringIO]:
        out = io.StringIO()
        engine = ScenarioEngine(scenario, failure_rate=rate, seed=42, retry_after=retry_after)
        report = RunReport(scenario, self.target, rate, 42)
        proxy = BadDayProxyServer(
            ("127.0.0.1", 0),
            target_url=self.target,
            engine=engine,
            report=report,
            out=out,
        )
        threading.Thread(target=proxy.serve_forever, daemon=True).start()
        return proxy, out

    def test_pass_through_forwards_and_never_logs_secrets(self) -> None:
        proxy, out = self._start_proxy("none")
        try:
            url = f"http://127.0.0.1:{proxy.server_port}/items?api_key=MY_QUERY_SECRET"
            req = urllib.request.Request(
                url,
                data=json.dumps({"name": "Pen", "secret": "MY_BODY_SECRET"}).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": "Bearer MY_AUTH_SECRET",
                    "Cookie": "sid=MY_COOKIE_SECRET",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.status, 201)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(data["item"]["name"], "Pen")
            logged = out.getvalue() + "\n" + proxy.report.format_summary()
            for secret in ("MY_QUERY_SECRET", "MY_BODY_SECRET", "MY_AUTH_SECRET", "MY_COOKIE_SECRET"):
                self.assertNotIn(secret, logged)
            self.assertIn("api_key=[redacted]", logged)
        finally:
            proxy.shutdown()
            proxy.server_close()

    def test_rate_limit_returns_429_with_retry_after(self) -> None:
        proxy, _ = self._start_proxy("rate-limit", rate=1.0, retry_after=2)
        try:
            url = f"http://127.0.0.1:{proxy.server_port}/items"
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(url, timeout=5)
            self.assertEqual(ctx.exception.code, 429)
            self.assertEqual(ctx.exception.headers.get("Retry-After"), "2")
            payload = json.loads(ctx.exception.read().decode("utf-8"))
            self.assertEqual(payload["error"], "rate_limited")
        finally:
            proxy.shutdown()
            proxy.server_close()


if __name__ == "__main__":
    unittest.main()
