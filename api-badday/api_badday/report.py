"""Secret-free request log and honest retry report generator."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

from .scenarios import SCENARIO_TIPS


@dataclass
class RequestRecord:
    """Metadata stored per proxied request. Contains NO headers, NO body, NO secrets."""

    seq: int
    timestamp: float
    method: str
    safe_path: str
    scenario_applied: str
    injected: bool
    status_code: int
    duration_ms: float
    detail: str
    retry_of_seq: int | None = None
    retry_delay_s: float | None = None
    retried_by_seq: int | None = None
    retry_succeeded: bool | None = None
    retry_after_s: int | None = None
    respected_retry_after: bool | None = None
    notes: list[str] = field(default_factory=list)


class RunReport:
    """Tracks requests in memory and produces a plain-language summary report."""

    def __init__(
        self,
        scenario: str,
        target: str,
        failure_rate: float,
        seed: int | None,
        retry_window_s: float = 15.0,
    ) -> None:
        self.scenario = scenario
        self.target = target
        self.failure_rate = failure_rate
        self.seed = seed
        self.retry_window_s = retry_window_s
        self._lock = threading.Lock()
        self.records: list[RequestRecord] = []
        self._pending_failures: dict[tuple[str, str], RequestRecord] = {}

    def record(
        self,
        *,
        method: str,
        safe_path: str,
        scenario_applied: str,
        injected: bool,
        status_code: int,
        duration_ms: float,
        detail: str,
        retry_after_s: int | None = None,
        now: float | None = None,
    ) -> RequestRecord:
        ts = time.monotonic() if now is None else now
        key = (method.upper(), safe_path)

        with self._lock:
            seq = len(self.records) + 1
            rec = RequestRecord(
                seq=seq,
                timestamp=ts,
                method=method.upper(),
                safe_path=safe_path,
                scenario_applied=scenario_applied,
                injected=injected,
                status_code=status_code,
                duration_ms=duration_ms,
                detail=detail,
                retry_after_s=retry_after_s,
            )

            prev = self._pending_failures.get(key)
            if prev is not None and (ts - prev.timestamp) <= self.retry_window_s:
                wait_s = max(0.0, ts - prev.timestamp)
                rec.retry_of_seq = prev.seq
                rec.retry_delay_s = wait_s
                prev.retried_by_seq = rec.seq
                if 200 <= status_code < 300:
                    prev.retry_succeeded = True
                elif injected:
                    prev.retry_succeeded = False
                if prev.retry_after_s is not None:
                    # Allow a tiny 0.05s clock/scheduling tolerance.
                    rec.respected_retry_after = wait_s + 0.05 >= prev.retry_after_s
                    prev.respected_retry_after = rec.respected_retry_after

            if injected:
                self._pending_failures[key] = rec
            elif prev is not None and 200 <= status_code < 300:
                self._pending_failures.pop(key, None)

            self.records.append(rec)
            return rec

    def format_line(self, rec: RequestRecord) -> str:
        """Format a single request line for live terminal output."""
        kind = f"INJECTED:{rec.scenario_applied}" if rec.injected else "PASS"
        retry_note = ""
        if rec.retry_of_seq is not None and rec.retry_delay_s is not None:
            retry_note = f" | retry of #{rec.retry_of_seq} after {rec.retry_delay_s:.2f}s"
            if rec.respected_retry_after is True:
                retry_note += " (waited for Retry-After)"
            elif rec.respected_retry_after is False:
                retry_note += " (retried sooner than Retry-After)"
        return (
            f"#{rec.seq:02d} {rec.method:<6} {rec.safe_path} -> "
            f"{rec.status_code} ({rec.duration_ms:5.1f}ms) [{kind}] {rec.detail}{retry_note}"
        )

    def format_summary(self) -> str:
        """Format the final summary without overclaiming what the proxy observed."""
        with self._lock:
            records = list(self.records)

        total = len(records)
        injected_recs = [r for r in records if r.injected]
        retried_recs = [r for r in injected_recs if r.retried_by_seq is not None]
        recovered_recs = [r for r in injected_recs if r.retry_succeeded is True]
        unretried_recs = [r for r in injected_recs if r.retried_by_seq is None]

        lines = [
            "",
            "=== api-badday report ===",
            f"Target:        {self.target}",
            f"Scenario:      {self.scenario}",
            f"Failure rate:  {self.failure_rate:.0%}",
            f"Random seed:   {self.seed if self.seed is not None else 'random'}",
            f"Requests seen: {total}",
            f"Injected:      {len(injected_recs)}",
            f"Retries seen:  {len(retried_recs)}",
            "",
            "Requests:",
        ]

        if not records:
            lines.append("  (no requests received)")
        else:
            for rec in records:
                status_tag = ""
                if rec.injected:
                    if rec.retried_by_seq is not None:
                        outcome = (
                            "later reply succeeded"
                            if rec.retry_succeeded is True
                            else "retry did not succeed yet"
                        )
                        status_tag = f" [retried at #{rec.retried_by_seq}: {outcome}]"
                    else:
                        status_tag = " [no retry observed]"
                elif rec.retry_of_seq is not None and rec.retry_delay_s is not None:
                    ra_text = ""
                    if rec.respected_retry_after is True:
                        ra_text = ", respected Retry-After"
                    elif rec.respected_retry_after is False:
                        ra_text = ", shorter than Retry-After"
                    status_tag = (
                        f" [retry of #{rec.retry_of_seq} after "
                        f"{rec.retry_delay_s:.2f}s{ra_text}]"
                    )
                lines.append(
                    f"  #{rec.seq:02d} {rec.method:<6} {rec.safe_path} -> "
                    f"{rec.status_code} ({rec.duration_ms:.1f}ms) | "
                    f"{'injected ' + rec.scenario_applied if rec.injected else 'pass-through'}"
                    f"{status_tag}"
                )

        lines.append("")
        lines.append("Observation:")
        if total == 0:
            lines.append("  No requests passed through the proxy, so nothing was observed.")
        elif not injected_recs:
            lines.append(
                "  No failure was injected in this run, so your app's failure handling was not tested."
            )
        else:
            lines.append(
                f"  Injected {len(injected_recs)} failure(s): observed a retry after "
                f"{len(retried_recs)}, no retry after {len(unretried_recs)}, and "
                f"{len(recovered_recs)} followed by a 2xx response."
            )
            if unretried_recs:
                lines.append(
                    "  Note: api-badday cannot see inside your app, so an unretried request "
                    "does not prove whether your app showed a good error or crashed."
                )

        tip = SCENARIO_TIPS.get(self.scenario)
        if tip:
            lines.append("")
            lines.append(f"Tip ({self.scenario}): {tip}")

        return "\n".join(lines)
