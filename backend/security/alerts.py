"""Best-effort outbound alerting for security operations integrations."""
from __future__ import annotations

import os
from typing import Any

import requests


def notify_security_alert(decision_id: int, verdict: str, risk_score: float, tool_name: str, reason: str) -> None:
    """Post a minimal alert payload when a webhook has been configured.

    Alert delivery never affects the security verdict or tool execution.  The
    persisted audit record and dashboard Threat Feed remain the source of
    truth if an external receiver is unavailable.
    """
    url = os.getenv("AGENTGUARD_ALERT_WEBHOOK_URL", "").strip()
    try:
        minimum_risk = float(os.getenv("AGENTGUARD_ALERT_REVIEW_MIN_RISK", "0.60"))
    except ValueError:
        minimum_risk = 0.60
    if not url or (verdict != "BLOCK" and not (verdict == "REVIEW" and risk_score >= minimum_risk)):
        return
    payload: dict[str, Any] = {
        "event": "agentguard.security_alert",
        "decision_id": decision_id,
        "verdict": verdict,
        "risk_score": risk_score,
        "tool_name": tool_name,
        "reason": reason,
    }
    try:
        requests.post(url, json=payload, timeout=3)
    except requests.RequestException:
        # Delivery is intentionally best effort; do not leak receiver errors
        # to an agent user or weaken the already-persisted security decision.
        return
