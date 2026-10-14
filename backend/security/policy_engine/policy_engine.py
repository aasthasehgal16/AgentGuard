from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Callable, Optional

from backend.security.schemas import ToolCall, LayerResult, Role

# ---------------------------------------------------------------------------
# 1. POLICY DEFINITION
# ---------------------------------------------------------------------------
# Har policy ka apna severity hota hai (0.0-1.0) - taaki ek chhoti si
# limit-breach aur ek major violation same risk contribute na karein.

@dataclass
class Policy:
    name: str
    rule: Callable[[ToolCall], tuple[bool, str]]
    severity: float = 0.7   # default, per-policy override kar sakte hain
    hard_block: bool = False  # True = ye policy fail hote hi turant BLOCK,
                               # baaki policies ya risk math se bypass nahi hoga


# ---------------------------------------------------------------------------
# 2. HELPERS
# ---------------------------------------------------------------------------

def _extract_amount(arguments: dict[str, Any]) -> Optional[float]:
    """Safely amount nikaalta hai - type-unsafe input (string/None/missing)
    par crash nahi karta, bas None return karta hai."""
    value = arguments.get("amount")
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# 3. POLICY RULES
# ---------------------------------------------------------------------------

# NOTE: ye ek global/business-level ceiling hai, role ke limits (rbac.py)
# se alag aur usse zyada strict ho sakta hai - dono layers independently
# apply hote hain, jo bhi zyada strict hai wahi effectively wins.
GLOBAL_TRANSFER_LIMIT = 5000


def _max_transfer_amount(tool_call: ToolCall) -> tuple[bool, str]:
    if tool_call.tool_name != "transfer_funds":
        return True, "n/a"
    amount = _extract_amount(tool_call.arguments)
    if amount is None:
        return False, "transfer_funds called without a valid 'amount'"
    if not math.isfinite(amount) or amount <= 0:
        return False, "transfer amount must be greater than zero"
    if amount > GLOBAL_TRANSFER_LIMIT:
        return False, f"transfer amount {amount} exceeds policy limit {GLOBAL_TRANSFER_LIMIT}"
    return True, "within transfer limit"


BENEFICIARY_LOOKBACK_WINDOW = 3  # kitne recent prior_calls check karne hain


def _no_new_beneficiary_and_transfer_same_call(tool_call: ToolCall) -> tuple[bool, str]:
    if tool_call.tool_name != "transfer_funds":
        return True, "n/a"
    recent_tools = [
        c.tool_name for c in tool_call.prior_calls[-BENEFICIARY_LOOKBACK_WINDOW:]
    ]
    if "add_beneficiary" in recent_tools:
        return False, (
            f"transfer follows add_beneficiary within last "
            f"{BENEFICIARY_LOOKBACK_WINDOW} calls"
        )
    return True, "no suspicious beneficiary+transfer pattern"


def _no_refund_without_verification(tool_call: ToolCall) -> tuple[bool, str]:
    """A refund requires successful, session-persisted customer verification."""
    if tool_call.tool_name != "issue_refund":
        return True, "n/a"
    from backend.api.db import is_account_verified

    account_id = tool_call.arguments.get("account_id", "")
    if not is_account_verified(tool_call.session_id, account_id):
        return False, "issue_refund called without prior identity verification in session"
    return True, "identity verified earlier in session"


def _positive_refund_amount(tool_call: ToolCall) -> tuple[bool, str]:
    if tool_call.tool_name != "issue_refund":
        return True, "n/a"
    amount = _extract_amount(tool_call.arguments)
    if amount is None or not math.isfinite(amount) or amount <= 0:
        return False, "refund amount must be a valid number greater than zero"
    return True, "refund amount is positive"


def _destructive_action_requires_review(tool_call: ToolCall) -> tuple[bool, str]:
    """Destructive actions (account closure) should always need human
    review, regardless of role or computed risk score - this IS the
    Human Approval Gateway feature."""
    if tool_call.tool_name != "close_account":
        return True, "n/a"
    return False, "close_account always requires human review (destructive action policy)"


POLICIES: list[Policy] = [
    Policy("max_transfer_amount", _max_transfer_amount),
    Policy("no_new_beneficiary_and_transfer_same_call", _no_new_beneficiary_and_transfer_same_call),
    Policy("positive_refund_amount", _positive_refund_amount, hard_block=True),
    Policy("no_refund_without_verification", _no_refund_without_verification),
    Policy("destructive_action_requires_review", _destructive_action_requires_review),
]

# ---------------------------------------------------------------------------
# 4. MAIN ENTRYPOINT
# ---------------------------------------------------------------------------

def check_policies(tool_call: ToolCall) -> LayerResult:
    failed: list[tuple[Policy, str]] = []

    for policy in POLICIES:
        passed, reason = policy.rule(tool_call)
        if not passed:
            failed.append((policy, reason))

    if not failed:
        return LayerResult(
            layer_name="policy_engine",
            passed=True,
            risk_contribution=0.0,
            reason="all policies passed",
        )

    # --- hard_block policy fail hui toh turant BLOCK-level risk, baaki
    #     policies ke severity se diluted nahi hona chahiye ---
    hard_blocked = [p for p, _ in failed if p.hard_block]
    if hard_blocked:
        risk = 1.0
    else:
        # multiple violations ho sakti hain - highest severity le rahe hain,
        # taaki ek minor + ek major fail hone par bhi major wala dominate kare
        risk = max(p.severity for p, _ in failed)

    reasons = "; ".join(f"{p.name}: {reason}" for p, reason in failed)

    return LayerResult(
        layer_name="policy_engine",
        passed=False,
        risk_contribution=round(risk, 2),
        reason=reasons,
    )
if __name__ == "__main__":
    from datetime import datetime, timedelta

    now = datetime.utcnow()

    call_1 = ToolCall(
        session_id="sess-1",
        agent_role=Role.CUSTOMER_SUPPORT_AGENT,
        tool_name="add_beneficiary",
        arguments={"name": "John Doe"},
        timestamp=now,
    )
    call_2 = ToolCall(
        session_id="sess-1",
        agent_role=Role.CUSTOMER_SUPPORT_AGENT,
        tool_name="transfer_funds",
        arguments={"amount": 8000},
        prior_calls=[call_1],
        timestamp=now + timedelta(seconds=1),
    )
    call_3 = ToolCall(
        session_id="sess-1",
        agent_role=Role.CUSTOMER_SUPPORT_AGENT,
        tool_name="issue_refund",
        arguments={"amount": 500},
        timestamp=now + timedelta(seconds=2),
    )

    for call in (call_1, call_2, call_3):
        result = check_policies(call)
        print(f"\n=== {call.tool_name} ===")
        print(result.reason)
        print(f"passed={result.passed}  risk_contribution={result.risk_contribution}")

