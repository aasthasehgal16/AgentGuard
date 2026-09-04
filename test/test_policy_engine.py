from datetime import datetime

from backend.security.policy_engine.policy_engine import check_policies
from backend.security.schemas import ToolCall, Role


def _call(tool, arguments=None, prior_calls=None):
    return ToolCall(
        session_id="test-session",
        agent_role=Role.CUSTOMER_SUPPORT_AGENT,
        tool_name=tool,
        arguments=arguments or {},
        prior_calls=prior_calls or [],
        timestamp=datetime(2024, 1, 1, 12, 0, 0),
    )


def test_transfer_within_global_limit_passes():
    call = _call("transfer_funds", {"amount": 3000})
    result = check_policies(call)
    assert result.passed is True
    assert result.risk_contribution == 0.0


def test_transfer_over_global_limit_fails():
    call = _call("transfer_funds", {"amount": 6000})
    result = check_policies(call)
    assert result.passed is False
    assert result.risk_contribution == 0.7
    assert "max_transfer_amount" in result.reason


def test_transfer_missing_amount_fails():
    call = _call("transfer_funds", {})
    result = check_policies(call)
    assert result.passed is False


def test_beneficiary_then_transfer_fails():
    # all POLICIES currently default to hard_block=False, so this is a
    # normal (non-pinned) severity failure, not a forced risk=1.0
    add_beneficiary = _call("add_beneficiary", {"name": "John Doe"})
    transfer = _call(
        "transfer_funds", {"amount": 1000}, prior_calls=[add_beneficiary]
    )
    result = check_policies(transfer)
    assert result.passed is False
    assert result.risk_contribution == 0.7
    assert "no_new_beneficiary_and_transfer_same_call" in result.reason


def test_close_account_always_requires_review():
    # destructive_action_requires_review always fails for close_account,
    # regardless of role or session history - this is the human approval gate
    call = _call("close_account", {})
    result = check_policies(call)
    assert result.passed is False
    assert result.risk_contribution == 0.7
    assert "destructive_action_requires_review" in result.reason


def test_unrelated_tool_passes_all_policies():
    call = _call("get_balance", {})
    result = check_policies(call)
    assert result.passed is True
    assert result.risk_contribution == 0.0