from backend.security.schemas import ToolCall, Decision, LayerResult, Verdict
from backend.security.rbac.rbac import check_rbac
from backend.security.policy_engine.policy_engine import check_policies


def run_interceptor(tool_call: ToolCall) -> Decision:
    results: list[LayerResult] = []

    rbac_result = check_rbac(tool_call)
    results.append(rbac_result)
    if not rbac_result.passed:
        return _short_circuit_block(tool_call, results, "RBAC denied")

    policy_result = check_policies(tool_call)
    results.append(policy_result)

    combined_risk = sum(r.risk_contribution for r in results) / len(results)
    if combined_risk >= 0.6:
        verdict = Verdict.BLOCK
    elif combined_risk >= 0.3:
        verdict = Verdict.REVIEW
    else:
        verdict = Verdict.ALLOW

    return Decision(
        tool_call=tool_call,
        verdict=verdict,
        risk_score=combined_risk,
        triggered_by=results,
        reason="; ".join(r.reason for r in results if not r.passed) or "clean",
    )


def _short_circuit_block(tool_call: ToolCall, results: list[LayerResult], reason: str) -> Decision:
    return Decision(
        tool_call=tool_call,
        verdict=Verdict.BLOCK,
        risk_score=1.0,
        triggered_by=results,
        reason=reason,
    )