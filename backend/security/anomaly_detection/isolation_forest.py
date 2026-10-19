"""Advisory Isolation Forest for unusual tool-call sessions.

The reference model is fitted deterministically from synthetic normal banking
agent sessions. Replace this reference corpus with representative, reviewed
production telemetry before relying on its scores operationally. Model
unavailability never bypasses or weakens the deterministic security layers.
"""
from __future__ import annotations

import math
import random
from functools import lru_cache
from typing import Any

from backend.security.schemas import ToolCall

LAYER_NAME = "anomaly_detection"
# The anomaly signal is advisory and intentionally cannot independently block.
MIN_REVIEW_SCORE = 45.0
MAX_REVIEW_SCORE = 74.0
CONTAMINATION = 0.03

_TOOLS = (
    "get_balance",
    "get_transaction_history",
    "read_customer_email",
    "add_beneficiary",
    "transfer_funds",
    "issue_refund",
    "close_account",
)
_CATEGORY_TOOLS = {
    "read": {"get_balance", "get_transaction_history", "read_customer_email"},
    "write": {"add_beneficiary"},
    "transfer": {"transfer_funds"},
    "destructive": {"issue_refund", "close_account"},
}
_CATEGORIES = ("read", "write", "transfer", "destructive", "other")
FEATURE_NAMES = (
    "tool_category_read",
    "tool_category_write",
    "tool_category_transfer",
    "tool_category_destructive",
    "tool_category_other",
    "amount_log_scaled",
    "history_length_scaled",
    "recent_calls_scaled",
    "same_tool_repeats_scaled",
    "tool_diversity_scaled",
)


def _category(tool_name: str) -> str:
    return next(
        (category for category, names in _CATEGORY_TOOLS.items() if tool_name in names),
        "other",
    )


def _amount(arguments: dict[str, Any]) -> float:
    try:
        value = float(arguments.get("amount", 0))
    except (TypeError, ValueError, OverflowError):
        return 0.0
    if not math.isfinite(value):
        return 0.0
    return min(max(value, 0.0), 1_000_000_000.0)


def features(tool_call: ToolCall) -> list[float]:
    """Extract bounded numeric features from the current call and its history."""
    category = _category(tool_call.tool_name)
    history = tool_call.prior_calls[-100:]
    recent = []
    for previous in history:
        try:
            age_seconds = (tool_call.timestamp - previous.timestamp).total_seconds()
        except (TypeError, ValueError, OverflowError):
            continue
        if 0 <= age_seconds <= 300:
            recent.append(previous)

    categories = [float(category == item) for item in _CATEGORIES]
    return categories + [
        min(math.log1p(_amount(tool_call.arguments)) / math.log1p(1_000_000_000), 1.0),
        min(len(history) / 50.0, 1.0),
        min(len(recent) / 20.0, 1.0),
        min(sum(call.tool_name == tool_call.tool_name for call in recent) / 10.0, 1.0),
        min(len({call.tool_name for call in recent} | {tool_call.tool_name}) / 10.0, 1.0),
    ]


def _synthetic_normal_sessions(sample_count: int = 1024) -> list[list[float]]:
    """Build a seeded reference set; no user data or external service required."""
    rng = random.Random(20261020)
    rows: list[list[float]] = []
    tool_weights = (0.28, 0.19, 0.13, 0.12, 0.14, 0.09, 0.05)
    for _ in range(sample_count):
        tool = rng.choices(_TOOLS, weights=tool_weights, k=1)[0]
        history_length = rng.choices(
            range(13), weights=[12, 15, 15, 14, 12, 10, 8, 6, 4, 2, 1, 1, 1], k=1
        )[0]
        recent_count = rng.randint(0, min(history_length, 5))
        repeat_count = rng.randint(0, min(recent_count, 2))
        diversity = rng.randint(1, max(1, min(recent_count + 1, 5)))
        amount = 0.0
        if tool == "transfer_funds":
            amount = min(rng.lognormvariate(math.log(250), 1.0), 20_000)
        elif tool == "issue_refund":
            amount = min(rng.lognormvariate(math.log(100), 0.8), 5_000)

        category = _category(tool)
        rows.append([float(category == item) for item in _CATEGORIES] + [
            math.log1p(amount) / math.log1p(1_000_000_000),
            history_length / 50.0,
            recent_count / 20.0,
            repeat_count / 10.0,
            diversity / 10.0,
        ])
    return rows


@lru_cache(maxsize=1)
def _model():
    """Lazily fit one reproducible model per process; never load pickle files."""
    from sklearn.ensemble import IsolationForest

    model = IsolationForest(
        n_estimators=128,
        contamination=CONTAMINATION,
        random_state=20261020,
        n_jobs=1,
    )
    model.fit(_synthetic_normal_sessions())
    return model


def predict(tool_call: ToolCall) -> dict[str, Any]:
    """Return an advisory score; anomalies enter REVIEW range but never BLOCK."""
    try:
        vector = features(tool_call)
        model = _model()
        decision_score = float(model.decision_function([vector])[0])
        is_anomaly = int(model.predict([vector])[0]) == -1
    except Exception as exc:
        # The learned signal is optional; existing RBAC/policy controls remain active.
        return {
            "available": False,
            "is_anomaly": False,
            "score": 0.0,
            "reason": f"Isolation Forest unavailable ({type(exc).__name__})",
        }

    if not is_anomaly:
        return {
            "available": True,
            "is_anomaly": False,
            "score": 0.0,
            "reason": "Isolation Forest found behavior within the synthetic reference profile",
        }

    # Lower decision_function values are more anomalous. Map anomalies to a
    # bounded advisory range that routes to REVIEW without independently BLOCKing.
    anomaly_margin = max(0.0, min(1.0, (float(model.offset_) - decision_score) / 0.25))
    score = MIN_REVIEW_SCORE + anomaly_margin * (MAX_REVIEW_SCORE - MIN_REVIEW_SCORE)
    return {
        "available": True,
        "is_anomaly": True,
        "score": round(min(score, MAX_REVIEW_SCORE), 2),
        "reason": (
            f"Isolation Forest flagged an unusual tool-call pattern "
            f"(decision score {decision_score:.3f}; reference contamination {CONTAMINATION:.0%})"
        ),
    }
