"""Failure scenarios supported in Step 1 (pass-through and rate-limit)."""

from __future__ import annotations

import json
import random
from dataclasses import dataclass

IMPLEMENTED_SCENARIOS = ("none", "rate-limit")

PLANNED_SCENARIOS = (
    "slow",
    "server-error",
    "cut-off",
    "bad-json",
    "missing-field",
    "stream-stop",
)

SCENARIO_TIPS: dict[str, str] = {
    "none": (
        "Pass-through mode sends every request straight to the target API without "
        "changing it. Use it first to confirm your app works normally through the proxy."
    ),
    "rate-limit": (
        "When an API replies with 429 Too Many Requests, read the Retry-After header, "
        "wait at least that long, then retry a limited number of times (with a small "
        "random jitter if many clients share the limit). Never retry in a tight loop."
    ),
    "slow": "Planned next: add request timeouts and show a loading state instead of hanging.",
    "server-error": "Planned next: retry temporary 500/503 errors with backoff, then fail gracefully.",
    "cut-off": "Planned next: catch incomplete reads and avoid saving partial responses.",
    "bad-json": "Planned next: wrap JSON parsing in error handling and check Content-Type.",
    "missing-field": "Planned next: validate response fields and handle missing data safely.",
    "stream-stop": "Planned next: handle mid-stream disconnects and allow resume or retry.",
}


@dataclass(frozen=True)
class ScenarioDecision:
    """Decision made for a single incoming HTTP request."""

    scenario_applied: str
    injected: bool
    status_code: int | None = None
    headers: tuple[tuple[str, str], ...] = ()
    body: bytes = b""
    detail: str = ""


class ScenarioEngine:
    """Decides whether to inject a failure using a repeatable random generator."""

    def __init__(
        self,
        scenario: str,
        failure_rate: float = 1.0,
        seed: int | None = None,
        retry_after: int = 1,
    ) -> None:
        if scenario in PLANNED_SCENARIOS:
            raise ValueError(
                f"Scenario {scenario!r} is planned for a later step. "
                f"Currently implemented in Step 1: {', '.join(IMPLEMENTED_SCENARIOS)}."
            )
        if scenario not in IMPLEMENTED_SCENARIOS:
            raise ValueError(
                f"Unknown scenario {scenario!r}. "
                f"Choose one of: {', '.join(IMPLEMENTED_SCENARIOS)}."
            )
        if not 0.0 <= failure_rate <= 1.0:
            raise ValueError("Failure rate must be between 0.0 and 1.0 (or 0% to 100%).")
        if retry_after < 0:
            raise ValueError("--retry-after must be 0 or greater.")

        self.scenario = scenario
        self.failure_rate = failure_rate
        self.seed = seed
        self.retry_after = retry_after
        self._rng = random.Random(seed)

    def decide(self) -> ScenarioDecision:
        """Choose pass-through or injected failure for the next request."""
        if self.scenario == "none":
            return ScenarioDecision(
                scenario_applied="none",
                injected=False,
                detail="passed through unchanged",
            )

        roll = self._rng.random()
        if roll >= self.failure_rate:
            return ScenarioDecision(
                scenario_applied="none",
                injected=False,
                detail=f"passed through (rate={self.failure_rate:.0%})",
            )

        if self.scenario == "rate-limit":
            payload = {
                "error": "rate_limited",
                "message": "Too many requests (injected by api-badday for local testing)",
                "retry_after": self.retry_after,
            }
            body = json.dumps(payload).encode("utf-8")
            return ScenarioDecision(
                scenario_applied="rate-limit",
                injected=True,
                status_code=429,
                headers=(
                    ("Content-Type", "application/json; charset=utf-8"),
                    ("Retry-After", str(self.retry_after)),
                ),
                body=body,
                detail=f"429 Too Many Requests (Retry-After: {self.retry_after}s)",
            )

        raise RuntimeError(f"Unhandled scenario: {self.scenario}")
