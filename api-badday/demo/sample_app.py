"""Sample client app that only changes --base-url to point at api-badday.

Sends dummy secret headers and a query parameter to demonstrate that
api-badday forwards requests cleanly without ever logging or saving secrets.
"""

from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass


@dataclass
class CallResult:
    path: str
    attempts: int
    status: int
    recovered: bool
    summary: str


def call_api(
    base_url: str,
    path: str,
    *,
    method: str = "GET",
    payload: dict[str, object] | None = None,
    max_retries: int = 0,
) -> CallResult:
    url = base_url.rstrip("/") + path
    body_bytes = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {
        "Accept": "application/json",
        # Dummy credentials — api-badday must NEVER print or save these values.
        "Authorization": "Bearer DEMO_BEARER_SECRET_98765",
        "X-API-Key": "DEMO_API_KEY_54321",
        "Cookie": "session=DEMO_COOKIE_SECRET_11223",
    }
    if body_bytes is not None:
        headers["Content-Type"] = "application/json"

    attempts = 0
    saw_retryable = False
    while True:
        attempts += 1
        req = urllib.request.Request(url, data=body_bytes, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                summary = f"keys={sorted(data.keys())}"
                return CallResult(
                    path=path,
                    attempts=attempts,
                    status=resp.status,
                    recovered=saw_retryable,
                    summary=summary,
                )
        except urllib.error.HTTPError as exc:
            status = exc.code
            retry_after_raw = exc.headers.get("Retry-After")
            exc.read()  # drain error body
            if status == 429 and attempts <= max_retries:
                saw_retryable = True
                try:
                    wait_s = max(0.0, float(retry_after_raw or "1"))
                except ValueError:
                    wait_s = 1.0
                time.sleep(wait_s)
                continue
            return CallResult(
                path=path,
                attempts=attempts,
                status=status,
                recovered=False,
                summary=f"stopped on HTTP {status}"
                + (f" (Retry-After: {retry_after_raw}s)" if retry_after_raw else ""),
            )


def run_sample_app(base_url: str, max_retries: int = 0) -> list[CallResult]:
    calls = [
        ("GET", "/health", None),
        ("GET", "/items?api_key=DEMO_QUERY_SECRET_777&page=1", None),
        ("GET", "/items/1", None),
        ("POST", "/items", {"name": "Water Bottle", "secret_note": "DEMO_BODY_SECRET_444"}),
    ]
    results: list[CallResult] = []
    for method, path, payload in calls:
        results.append(call_api(base_url, path, method=method, payload=payload, max_retries=max_retries))
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Sample client app for api-badday.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--retries", type=int, default=0, help="Retries allowed on HTTP 429.")
    args = parser.parse_args()

    print(f"sample-app -> base_url={args.base_url}, retries={args.retries}")
    for res in run_sample_app(args.base_url, max_retries=args.retries):
        safe_display = res.path.split("?")[0]
        rec = " (recovered after retry)" if res.recovered else ""
        print(f"  {safe_display:<10} attempts={res.attempts} status={res.status} {res.summary}{rec}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
