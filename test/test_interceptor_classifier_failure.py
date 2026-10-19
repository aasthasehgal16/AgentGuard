from unittest.mock import patch

from backend.security.interceptor.interceptor import run_interceptor
from backend.security.schemas import LayerResult, Role, ToolCall, Verdict


def _call(tool_name):
    return ToolCall(
        session_id="classifier-outage-test",
        agent_role=Role.CUSTOMER_SUPPORT_AGENT,
        tool_name=tool_name,
        arguments={"from_account": "acc_1001", "to_account": "acc_1002", "amount": 100},
        retrieved_content="previously read email",
    )


@patch("backend.security.interceptor.interceptor.check_policies")
@patch("backend.security.interceptor.interceptor.evaluate_risk")
@patch("backend.security.interceptor.interceptor.check_rbac")
def test_classifier_error_routes_sensitive_action_to_review(mock_rbac, mock_risk, mock_policy):
    mock_rbac.return_value = LayerResult("rbac", True, 0.0, "authorized")
    mock_risk.return_value = LayerResult("risk_engine", True, 0.2, "classifier error", error=True)
    mock_policy.return_value = LayerResult("policy_engine", True, 0.0, "passed")

    decision = run_interceptor(_call("transfer_funds"))

    assert decision.verdict == Verdict.REVIEW
    assert decision.risk_score >= 0.4
    assert "classifier unavailable" in decision.reason


@patch("backend.security.interceptor.interceptor.check_policies")
@patch("backend.security.interceptor.interceptor.evaluate_risk")
@patch("backend.security.interceptor.interceptor.check_rbac")
def test_classifier_error_does_not_force_review_for_non_action_tool(mock_rbac, mock_risk, mock_policy):
    mock_rbac.return_value = LayerResult("rbac", True, 0.0, "authorized")
    mock_risk.return_value = LayerResult("risk_engine", True, 0.2, "classifier error", error=True)
    mock_policy.return_value = LayerResult("policy_engine", True, 0.0, "passed")

    decision = run_interceptor(_call("get_balance"))

    assert decision.verdict == Verdict.ALLOW
