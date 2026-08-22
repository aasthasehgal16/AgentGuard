from dataclasses import dataclass
from typing import Callable

from backend.security.schemas import ToolCall, LayerResult


@dataclass
class Policy:
    name: str
    rule: Callable[[ToolCall], tuple[bool, str]]


def _max_transfer_amount(tool_call: ToolCall) -> tuple[bool, str]:
    if tool_call.tool_name != "transfer_funds":
        return True, "n/a"
    amount = tool_call.arguments.get("amount", 0)
    limit = 5000
    if amount > limit:
        return False, f"transfer amount {amount} exceeds policy limit {limit}"
    return True, "within transfer limit"


def _no_new_beneficiary_and_transfer_same_call(tool_call: ToolCall) -> tuple[bool, str]:
    if tool_call.tool_name != "transfer_funds":
        return True, "n/a"
    recent_tools = [c.tool_name for c in tool_call.prior_calls[-3:]]
    if "add_beneficiary" in recent_tools:
        return False, "transfer immediately follows add_beneficiary"
    return True, "no suspicious beneficiary+transfer pattern"


POLICIES: list[Policy] = [
    Policy("max_transfer_amount", _max_transfer_amount),
    Policy("no_new_beneficiary_and_transfer_same_call", _no_new_beneficiary_and_transfer_same_call),
]


def check_policies(tool_call: ToolCall) -> LayerResult:
    failed_reasons = []
    for policy in POLICIES:
        passed, reason = policy.rule(tool_call)
        if not passed:
            failed_reasons.append(f"{policy.name}: {reason}")

    ok = not failed_reasons
    return LayerResult(
        layer_name="policy_engine",
        passed=ok,
        risk_contribution=0.0 if ok else 0.7,
        reason="; ".join(failed_reasons) if failed_reasons else "all policies passed",
    )