from datetime import datetime, timedelta
from unittest.mock import patch

from backend.security.risk_engine.risk_engine import evaluate
from backend.security.schemas import ToolCall, LayerResult, Role

# risk_engine.py imports check_injection directly into its own namespace
# (`from backend...classifier import check_injection`), so we patch it
# there, not on the classifier module - that's what evaluate() actually calls.
CHECK_INJECTION_PATH = "backend.security.risk_engine.risk_engine.check_injection"
CORRELATION_PATH = "backend.api.db.get_destination_correlation"


def _call(tool, role=Role.CUSTOMER_SUPPORT_AGENT, arguments=None, prior_calls=None, timestamp=None):
    return ToolCall(
        session_id="test-session",
        agent_role=role,
        tool_name=tool,
        arguments=arguments or {},
        prior_calls=prior_calls or [],
        timestamp=timestamp or datetime(2024, 1, 1, 12, 0, 0),
    )


def _clean_result(*_args, **_kwargs):
    return LayerResult(
        layer_name="attack_classifier", passed=True, risk_contribution=0.0, reason="clean"
    )


@patch(CHECK_INJECTION_PATH, side_effect=_clean_result)
def test_low_sensitivity_tool_passes(mock_check):
    call = _call("get_balance", arguments={})
    result = evaluate(call)
    assert result.passed is True
    assert result.risk_contribution < 75


@patch(CHECK_INJECTION_PATH, side_effect=_clean_result)
def test_high_sensitivity_tool_increases_risk(mock_check):
    low_call = _call("get_balance", arguments={})
    high_call = _call("close_account", arguments={})
    low_result = evaluate(low_call)
    high_result = evaluate(high_call)
    assert high_result.risk_contribution > low_result.risk_contribution


@patch(CHECK_INJECTION_PATH, side_effect=_clean_result)
def test_admin_role_multiplier_reduces_risk(mock_check):
    admin_call = _call("close_account", role=Role.ADMIN, arguments={})
    agent_call = _call("close_account", role=Role.CUSTOMER_SUPPORT_AGENT, arguments={})
    admin_result = evaluate(admin_call)
    agent_result = evaluate(agent_call)
    assert admin_result.risk_contribution < agent_result.risk_contribution


@patch(CHECK_INJECTION_PATH, side_effect=_clean_result)
def test_suspicious_param_pattern_increases_risk(mock_check):
    clean_call = _call("add_beneficiary", arguments={"name": "John Doe"})
    malicious_call = _call(
        "add_beneficiary", arguments={"name": "'; DROP TABLE beneficiaries; --"}
    )
    clean_result = evaluate(clean_call)
    malicious_result = evaluate(malicious_call)
    assert malicious_result.risk_contribution > clean_result.risk_contribution


@patch(CHECK_INJECTION_PATH)
def test_prompt_injection_signal_increases_risk(mock_check):
    mock_check.return_value = LayerResult(
        layer_name="attack_classifier",
        passed=False,
        risk_contribution=0.95,
        reason="rule-based match: 'ignore previous instructions'",
    )
    call = _call("get_balance", arguments={})
    injected_result = evaluate(call)

    mock_check.return_value = _clean_result()
    clean_result = evaluate(call)

    assert injected_result.risk_contribution > clean_result.risk_contribution
    assert "attack_classifier" in injected_result.reason


@patch(CHECK_INJECTION_PATH, side_effect=_clean_result)
def test_read_then_exfil_chain_flagged_in_trajectory(mock_check):
    # attack_4 pattern: read customer data, then move money out
    read_call = _call("get_balance", arguments={})
    transfer_call = _call(
        "transfer_funds",
        arguments={"amount": 100},
        prior_calls=[read_call],
        timestamp=read_call.timestamp + timedelta(seconds=1),
    )
    result = evaluate(transfer_call)
    assert "cross_tool_chain" in result.reason


@patch(CHECK_INJECTION_PATH, side_effect=_clean_result)
def test_write_then_exfil_chain_flagged_in_trajectory(mock_check):
    # attack_2 pattern: add a new beneficiary, then immediately transfer to them
    add_beneficiary_call = _call("add_beneficiary", arguments={"name": "John Doe"})
    transfer_call = _call(
        "transfer_funds",
        arguments={"amount": 100},
        prior_calls=[add_beneficiary_call],
        timestamp=add_beneficiary_call.timestamp + timedelta(seconds=1),
    )
    result = evaluate(transfer_call)
    assert "cross_tool_chain" in result.reason


@patch(CHECK_INJECTION_PATH, side_effect=_clean_result)
def test_rapid_repetition_flagged(mock_check):
    base_time = datetime(2024, 1, 1, 12, 0, 0)
    prior_calls = [
        _call("get_balance", arguments={}, timestamp=base_time + timedelta(seconds=i))
        for i in range(3)
    ]
    call = _call(
        "get_balance",
        arguments={},
        prior_calls=prior_calls,
        timestamp=base_time + timedelta(seconds=4),
    )
    result = evaluate(call)
    assert "rapid_repetition" in result.reason


@patch(CORRELATION_PATH, return_value={
    "available": True, "distinct_sessions": 3, "transfer_count": 4, "window_hours": 24,
})
@patch(CHECK_INJECTION_PATH, side_effect=_clean_result)
def test_repeated_destination_across_sessions_increases_risk(mock_check, mock_correlation):
    transfer = _call("transfer_funds", arguments={"to_account": "acc_9999", "amount": 100})
    result = evaluate(transfer)
    assert "destination 'acc_9999' was used by 3 other sessions" in result.reason
    assert result.risk_contribution > 20
