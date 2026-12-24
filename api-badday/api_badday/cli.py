"""Command-line interface for api-badday."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from . import __version__
from .proxy import BadDayProxyServer
from .report import RunReport
from .safety import validate_listen_host, validate_target_url
from .scenarios import IMPLEMENTED_SCENARIOS, PLANNED_SCENARIOS, ScenarioEngine


def _parse_rate(raw: str) -> float:
    """Parse a failure rate as either 0.0-1.0 (e.g. 0.3) or percentage (e.g. 30%)."""
    text = raw.strip()
    if text.endswith("%"):
        value = float(text[:-1]) / 100.0
    else:
        value = float(text)
    if not 0.0 <= value <= 1.0:
        raise argparse.ArgumentTypeError(
            "Rate must be between 0 and 1 (e.g. 0.3) or 0% and 100% (e.g. 30%)."
        )
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="api-badday",
        description=(
            "A local development proxy that deliberately causes API failures "
            "so you can see how your app copes. (Development only — never use in production.)"
        ),
        epilog=(
            f"Step 1 implemented scenarios: {', '.join(IMPLEMENTED_SCENARIOS)}. "
            f"Planned next: {', '.join(PLANNED_SCENARIOS)}."
        ),
    )
    parser.add_argument(
        "--target",
        required=True,
        help="Target API base URL (for example http://127.0.0.1:9000 or https://example.com).",
    )
    parser.add_argument(
        "--scenario",
        default="none",
        help=f"Failure scenario to run ({', '.join(IMPLEMENTED_SCENARIOS)}).",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Localhost address to listen on (default: 127.0.0.1). Non-localhost values are rejected.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Local port to listen on (default: 8000).",
    )
    parser.add_argument(
        "--rate",
        type=_parse_rate,
        default=1.0,
        help="Fraction or percent of requests to fail, e.g. 0.3 or 30%% (default: 1.0).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Random seed so failure patterns can be repeated exactly.",
    )
    parser.add_argument(
        "--retry-after",
        type=int,
        default=1,
        help="Retry-After header value in seconds for rate-limit responses (default: 1).",
    )
    parser.add_argument(
        "--max-requests",
        type=int,
        default=None,
        help="Optional: stop automatically and print the report after N requests.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        host = validate_listen_host(args.host)
        target = validate_target_url(args.target)
        engine = ScenarioEngine(
            scenario=args.scenario,
            failure_rate=args.rate,
            seed=args.seed,
            retry_after=args.retry_after,
        )
    except ValueError as exc:
        print(f"api-badday error: {exc}", file=sys.stderr)
        return 2

    if not 1 <= args.port <= 65535:
        print("api-badday error: --port must be between 1 and 65535.", file=sys.stderr)
        return 2

    report = RunReport(
        scenario=args.scenario,
        target=target,
        failure_rate=args.rate,
        seed=args.seed,
    )

    try:
        server = BadDayProxyServer(
            (host, args.port),
            target_url=target,
            engine=engine,
            report=report,
            out=sys.stdout,
            max_requests=args.max_requests,
        )
    except OSError as exc:
        print(f"api-badday error: could not bind to {host}:{args.port} ({exc})", file=sys.stderr)
        return 1

    print("api-badday — local development only (do not use in production)")
    print(f"Listening:     http://{host}:{server.server_port}")
    print(f"Target API:    {target}")
    print(f"Scenario:      {args.scenario} (rate={args.rate:.0%}, seed={args.seed if args.seed is not None else 'random'})")
    if args.scenario == "rate-limit":
        print(f"Retry-After:   {args.retry_after}s")
    print("Safety:        headers, cookies, query values, and request bodies are never logged or saved.")
    print("Point your app's base URL to the listening address above. Press Ctrl+C for the report.\n", flush=True)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping api-badday...", flush=True)
    finally:
        server.server_close()

    print(report.format_summary(), flush=True)
    return 0
