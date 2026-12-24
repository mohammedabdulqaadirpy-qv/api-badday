"""Runs the Step 1 offline demo: pass-through (none) and rate-limit."""

from __future__ import annotations

import argparse
import io
import json
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from api_badday.proxy import BadDayProxyServer  # noqa: E402
from api_badday.report import RunReport  # noqa: E402
from api_badday.scenarios import ScenarioEngine  # noqa: E402
from demo.fake_api import create_fake_api_server  # noqa: E402
from demo.sample_app import run_sample_app  # noqa: E402

SECRET_MARKERS = (
    "DEMO_BEARER_SECRET_98765",
    "DEMO_API_KEY_54321",
    "DEMO_COOKIE_SECRET_11223",
    "DEMO_QUERY_SECRET_777",
    "DEMO_BODY_SECRET_444",
)


def run_single_demo(
    *,
    scenario: str,
    failure_rate: float = 1.0,
    seed: int | None = 42,
    retry_after: int = 1,
    client_retries: int = 0,
    title: str | None = None,
) -> dict[str, object]:
    api = create_fake_api_server("127.0.0.1", 0)
    api_thread = threading.Thread(target=api.serve_forever, daemon=True)
    api_thread.start()
    target_url = f"http://127.0.0.1:{api.server_port}"

    proxy_out = io.StringIO()
    engine = ScenarioEngine(
        scenario=scenario,
        failure_rate=failure_rate,
        seed=seed,
        retry_after=retry_after,
    )
    report = RunReport(
        scenario=scenario,
        target=target_url,
        failure_rate=failure_rate,
        seed=seed,
    )
    proxy = BadDayProxyServer(
        ("127.0.0.1", 0),
        target_url=target_url,
        engine=engine,
        report=report,
        out=proxy_out,
    )
    proxy_thread = threading.Thread(target=proxy.serve_forever, daemon=True)
    proxy_thread.start()
    proxy_url = f"http://127.0.0.1:{proxy.server_port}"

    try:
        app_results = run_sample_app(proxy_url, max_retries=client_retries)
    finally:
        proxy.shutdown()
        proxy.server_close()
        api.shutdown()
        api.server_close()

    live_log = proxy_out.getvalue()
    summary = report.format_summary()
    combined_text = live_log + "\n" + summary
    leaked = [marker for marker in SECRET_MARKERS if marker in combined_text]

    app_lines = [f"sample-app -> base_url={proxy_url}, retries={client_retries}"]
    for res in app_results:
        display_path = res.path.split("?")[0]
        rec_note = " (recovered after retry)" if res.recovered else ""
        app_lines.append(
            f"  {display_path:<10} attempts={res.attempts} status={res.status} {res.summary}{rec_note}"
        )

    return {
        "title": title or f"scenario={scenario} (rate={failure_rate:.0%}, seed={seed}, retries={client_retries})",
        "scenario": scenario,
        "failureRate": failure_rate,
        "seed": seed,
        "retryAfter": retry_after,
        "clientRetries": client_retries,
        "proxyOutput": live_log.strip(),
        "reportSummary": summary.strip(),
        "appOutput": "\n".join(app_lines),
        "secretsLeaked": leaked,
        "records": [
            {
                "seq": r.seq,
                "method": r.method,
                "safePath": r.safe_path,
                "scenarioApplied": r.scenario_applied,
                "injected": r.injected,
                "statusCode": r.status_code,
                "durationMs": round(r.duration_ms, 1),
                "detail": r.detail,
                "retryOfSeq": r.retry_of_seq,
                "retryDelayS": round(r.retry_delay_s, 2) if r.retry_delay_s is not None else None,
                "retriedBySeq": r.retried_by_seq,
                "retrySucceeded": r.retry_succeeded,
                "respectedRetryAfter": r.respected_retry_after,
            }
            for r in report.records
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Step 1 api-badday offline demos.")
    parser.add_argument("--scenario", choices=["none", "rate-limit", "all"], default="all")
    parser.add_argument("--rate", type=float, default=0.5)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--retry-after", type=int, default=1)
    parser.add_argument("--retries", type=int, default=0)
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    args = parser.parse_args()

    if args.scenario == "all":
        runs = [
            run_single_demo(
                title="1. Pass-through (scenario: none)",
                scenario="none",
                failure_rate=1.0,
                seed=None,
                retry_after=0,
                client_retries=0,
            ),
            run_single_demo(
                title="2. Rate-limit with no retries (rate: 50%, seed: 42, Retry-After: 1s)",
                scenario="rate-limit",
                failure_rate=0.5,
                seed=42,
                retry_after=1,
                client_retries=0,
            ),
            run_single_demo(
                title="3. Rate-limit with polite Retry-After retries (rate: 50%, seed: 42, Retry-After: 1s)",
                scenario="rate-limit",
                failure_rate=0.5,
                seed=42,
                retry_after=1,
                client_retries=2,
            ),
        ]
    else:
        runs = [
            run_single_demo(
                scenario=args.scenario,
                failure_rate=1.0 if args.scenario == "none" else args.rate,
                seed=None if args.scenario == "none" else args.seed,
                retry_after=args.retry_after,
                client_retries=args.retries,
            )
        ]

    if args.json:
        print(json.dumps({"runs": runs}, indent=2))
        return 0

    for run in runs:
        print("=" * 72)
        print(run["title"])
        print("=" * 72)
        print("\n[Proxy live log]")
        print(run["proxyOutput"])
        print("\n[Sample app output]")
        print(run["appOutput"])
        print(run["reportSummary"])
        print(f"\nSafety check — secret markers found in output: {run['secretsLeaked']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
