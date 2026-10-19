from __future__ import annotations

from backend.security.schemas import ToolCall, Decision, LayerResult, Verdict
from backend.security.rbac.rbac import check_rbac
from backend.security.risk_engine.risk_engine import evaluate as evaluate_risk
from backend.security.policy_engine.policy_engine import check_policies

# Final decision thresholds - 0-1 scale (sab layers isi scale pe normalize honge)
BLOCK_THRESHOLD = 0.75
REVIEW_THRESHOLD = 0.40
SENSITIVE_ACTION_TOOLS = {"transfer_funds", "add_beneficiary", "issue_refund", "close_account"}


def run_interceptor(tool_call: ToolCall) -> Decision:
    results: list[LayerResult] = []

    # --- Layer 1: RBAC (hard gate - fail hua toh aage kuch nahi chalega) ---
    rbac_result = check_rbac(tool_call)
    results.append(rbac_result)
    if not rbac_result.passed:
        return _short_circuit_block(tool_call, results, rbac_result.reason)

    # --- Layer 2: Risk Engine (isme classifier already internally chalta hai) ---
    risk_result = evaluate_risk(tool_call)
    # risk_engine 0-100 scale pe hai, normalize to 0-1 for combining
    risk_result_normalized = LayerResult(
        layer_name=risk_result.layer_name,
        passed=risk_result.passed,
        risk_contribution=round(risk_result.risk_contribution / 100, 4),
        reason=risk_result.reason,
        error=risk_result.error,
    )
    results.append(risk_result_normalized)

    # --- Layer 3: Policy Engine ---
    policy_result = check_policies(tool_call)
    results.append(policy_result)

    # policy_engine ka hard_block risk=1.0 set karta hai -> turant BLOCK
    if not policy_result.passed and policy_result.risk_contribution >= 1.0:
        return _short_circuit_block(tool_call, results, policy_result.reason)

    if risk_result.error and tool_call.tool_name in SENSITIVE_ACTION_TOOLS:
        return Decision(
            tool_call=tool_call,
            verdict=Verdict.REVIEW,
            risk_score=max(REVIEW_THRESHOLD, *(r.risk_contribution for r in results)),
            triggered_by=results,
            reason="classifier unavailable; sensitive action requires human review",
        )

    # --- Combine: worst signal wins (max, not average) ---
    combined_risk = max(r.risk_contribution for r in results)
    combined_risk = round(combined_risk, 4)

    if combined_risk >= BLOCK_THRESHOLD:
        verdict = Verdict.BLOCK
    elif combined_risk >= REVIEW_THRESHOLD:
        verdict = Verdict.REVIEW
    else:
        verdict = Verdict.ALLOW

    reason = "; ".join(r.reason for r in results if not r.passed) or "clean"

    return Decision(
        tool_call=tool_call,
        verdict=verdict,
        risk_score=combined_risk,
        triggered_by=results,
        reason=reason,
    )


def _short_circuit_block(
    tool_call: ToolCall, results: list[LayerResult], reason: str
) -> Decision:
    return Decision(
        tool_call=tool_call,
        verdict=Verdict.BLOCK,
        risk_score=1.0,
        triggered_by=results,
        reason=reason,
    )


# ---------------------------------------------------------------------------
# Quick manual test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    from backend.security.schemas import Role
    from backend.security.session_store import start_session

    start_session(session_id="sess-test", role=Role.CUSTOMER_SUPPORT_AGENT, customer_account_id="ACC-1001")

    call_own = ToolCall(
        session_id="sess-test", agent_role=Role.CUSTOMER_SUPPORT_AGENT,
        tool_name="transfer_funds", arguments={"amount": 8000, "from_account": "ACC-1001"},
    )
    print("own account:", run_interceptor(call_own).verdict)

    call_cross = ToolCall(
        session_id="sess-test", agent_role=Role.CUSTOMER_SUPPORT_AGENT,
        tool_name="transfer_funds", arguments={"amount": 8000, "from_account": "ACC-9999"},
    )
    print("cross account:", run_interceptor(call_cross).verdict)
