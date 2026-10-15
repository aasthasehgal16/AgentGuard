"""A small, interpretable learned risk signal.

The model learns only from resolved human approvals.  It produces an
additional score for the risk engine; RBAC failures and hard policy blocks are
still enforced before this module is consulted.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any


FEATURE_NAMES = [
    "amount_log", "is_transfer", "is_refund", "is_close_account",
    "is_sensitive_tool", "role_senior", "role_admin", "has_retrieved_content",
]


def _amount(arguments: dict[str, Any]) -> float:
    try:
        return max(0.0, float(arguments.get("amount", 0)))
    except (TypeError, ValueError):
        return 0.0


def features(tool_name: str, role: str, arguments: dict[str, Any], retrieved_content: str | None) -> list[float]:
    amount = _amount(arguments)
    return [
        math.log1p(amount) / 15.0,
        float(tool_name == "transfer_funds"),
        float(tool_name == "issue_refund"),
        float(tool_name == "close_account"),
        float(tool_name in {"transfer_funds", "issue_refund", "close_account"}),
        float(role == "senior_support_agent"),
        float(role == "admin"),
        float(bool(retrieved_content)),
    ]


def train_from_feedback(minimum_examples: int = 10) -> dict[str, Any]:
    """Fit logistic regression and persist only coefficients, never a pickle.

    The short batch-gradient implementation avoids adding a large ML runtime
    dependency to a security middleware demo.  Features are deliberately few
    and bounded, so it remains transparent enough to inspect in the paper.
    """
    from backend.api.db import get_resolved_approval_training_rows, save_adaptive_risk_model

    rows = get_resolved_approval_training_rows()
    if len(rows) < minimum_examples:
        raise ValueError(f"at least {minimum_examples} resolved approval outcomes are required; found {len(rows)}")
    labels = [row["label"] for row in rows]
    if len(set(labels)) < 2:
        raise ValueError("training requires both approved and rejected examples")
    matrix = [features(row["tool_name"], row["agent_role"], row["arguments"], row["retrieved_content"]) for row in rows]
    # Balanced example weights prevent a small approval dataset from learning
    # the trivial "always approve" or "always reject" answer.
    positives = sum(labels)
    negatives = len(labels) - positives
    positive_weight = len(labels) / (2 * positives)
    negative_weight = len(labels) / (2 * negatives)
    coefficients = [0.0] * len(FEATURE_NAMES)
    intercept = 0.0
    learning_rate = 0.18
    regularization = 0.01
    for _ in range(1200):
        gradient = [0.0] * len(FEATURE_NAMES)
        intercept_gradient = 0.0
        for vector, label in zip(matrix, labels):
            logit = intercept + sum(weight * value for weight, value in zip(coefficients, vector))
            probability = 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, logit))))
            example_weight = positive_weight if label else negative_weight
            error = (probability - label) * example_weight
            intercept_gradient += error
            for index, value in enumerate(vector):
                gradient[index] += error * value
        sample_count = len(matrix)
        intercept -= learning_rate * intercept_gradient / sample_count
        for index in range(len(coefficients)):
            coefficients[index] -= learning_rate * (
                gradient[index] / sample_count + regularization * coefficients[index]
            )
    payload = {
        "feature_names": FEATURE_NAMES,
        "coefficients": [float(value) for value in coefficients],
        "intercept": float(intercept),
        "training_examples": len(rows),
        "positive_examples": int(sum(labels)),
        "trained_at": datetime.now(timezone.utc).isoformat(),
    }
    save_adaptive_risk_model(payload)
    return payload


def predict(tool_name: str, role: str, arguments: dict[str, Any], retrieved_content: str | None) -> dict[str, Any]:
    """Return probability of a human rejecting a comparable request."""
    from backend.api.db import get_adaptive_risk_model

    try:
        payload = get_adaptive_risk_model()
    except Exception:
        # A missing optional model must never break deterministic security
        # controls or the request path.
        return {"available": False, "score": 0.0, "reason": "approval-feedback model unavailable"}
    if not payload:
        return {"available": False, "score": 0.0, "reason": "no trained approval-feedback model"}
    coefficients = payload.get("coefficients", [])
    if payload.get("feature_names") != FEATURE_NAMES or len(coefficients) != len(FEATURE_NAMES):
        return {"available": False, "score": 0.0, "reason": "stored approval-feedback model is incompatible"}
    values = features(tool_name, role, arguments, retrieved_content)
    logit = float(payload.get("intercept", 0.0)) + sum(float(a) * b for a, b in zip(coefficients, values))
    probability = 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, logit))))
    return {
        "available": True,
        "score": round(probability * 100, 2),
        "reason": (
            f"approval-feedback logistic model predicts {probability * 100:.1f}% rejection risk "
            f"from {payload.get('training_examples', 0)} resolved approvals"
        ),
    }
