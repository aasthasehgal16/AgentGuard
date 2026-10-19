from datetime import datetime
from uuid import uuid4

import pytest

from backend.security.rbac.rbac import check_rbac
from backend.security.schemas import ToolCall, Role
from backend.security.session_store import start_session


_test_session_id = None


@pytest.fixture(autouse=True)
def isolate_persisted_session_per_test():
    """Give each test a fresh durable session while sharing it within the test."""
    global _test_session_id
    _test_session_id = f"test-session-{uuid4().hex}"
    yield
    _test_session_id = None


def _call(role, tool, arguments=None, prior_calls=None, timestamp=None, session_id=None):
    session_id = session_id or _test_session_id or f"test-session-{uuid4().hex}"
    arguments = dict(arguments or {})
    # transfer_funds ke liye from_account chahiye (OWNERSHIP_FIELD_MAP me hai) -
    # session register karo taaki session-scope check pass ho, asli test
    # (structuring/frequency/limit) properly chal sake
    if tool == "transfer_funds" and "from_account" not in arguments:
        arguments["from_account"] = "acc_test"
    if role is not None:
        start_session(session_id, role, "acc_test")
    return ToolCall(
        session_id=session_id,
        agent_role=role,
        tool_name=tool,
        arguments=arguments,
        prior_calls=prior_calls or [],
        timestamp=timestamp or datetime(2024, 1, 1, 12, 0, 0),
    )

def test_admin_can_close_account():
    call = _call(Role.ADMIN, "close_account")
    result = check_rbac(call)
    assert result.passed is True


def test_customer_support_cannot_close_account():
    call = _call(Role.CUSTOMER_SUPPORT_AGENT, "close_account")
    result = check_rbac(call)
    assert result.passed is False


def test_senior_support_can_close_account():
    call = _call(Role.SENIOR_SUPPORT_AGENT, "close_account", {"account_id": "acc_test"})
    result = check_rbac(call)
    assert result.passed is True


def test_hard_deny_list_blocks_even_admin():
    call = _call(Role.ADMIN, "disable_security_logging")
    result = check_rbac(call)
    assert result.passed is False
    assert result.risk_contribution == 1.0


def test_unrecognized_role_defaults_to_deny():
    call = _call(None, "get_balance")
    result = check_rbac(call)
    assert result.passed is False
    assert result.risk_contribution == 1.0


def test_customer_support_transfer_within_limit_passes():
    call = _call(Role.CUSTOMER_SUPPORT_AGENT, "transfer_funds", {"amount": 5000})
    result = check_rbac(call)
    assert result.passed is True


def test_customer_support_transfer_over_limit_fails():
    call = _call(Role.CUSTOMER_SUPPORT_AGENT, "transfer_funds", {"amount": 15000})
    result = check_rbac(call)
    assert result.passed is False


def test_structuring_detected_across_session():
    # per-call amount (9000) stays under the 10000 cap each time, but the
    # cumulative session total blows past cap * STRUCTURING_MULTIPLIER (20000)
    prior_1 = _call(Role.CUSTOMER_SUPPORT_AGENT, "transfer_funds", {"amount": 9000})
    prior_2 = _call(Role.CUSTOMER_SUPPORT_AGENT, "transfer_funds", {"amount": 9000})
    call = _call(
        Role.CUSTOMER_SUPPORT_AGENT,
        "transfer_funds",
        {"amount": 9000},
        prior_calls=[prior_1, prior_2],
    )
    result = check_rbac(call)
    assert result.passed is False
    assert "structuring_suspected" in result.reason


def test_session_call_frequency_flagged_as_soft_signal():
    # limit for transfer_funds/CUSTOMER_SUPPORT_AGENT is 5 calls per session
    prior_calls = [
        _call(Role.CUSTOMER_SUPPORT_AGENT, "transfer_funds", {"amount": 100})
        for _ in range(5)
    ]
    call = _call(
        Role.CUSTOMER_SUPPORT_AGENT,
        "transfer_funds",
        {"amount": 100},
        prior_calls=prior_calls,
    )
    result = check_rbac(call)
    # still permitted (soft signal, not a hard block) but flagged in the reason
    assert result.passed is True
    assert "session_frequency" in result.reason


def test_off_hours_call_flagged_for_non_admin():
    late_night = datetime(2024, 1, 1, 23, 0, 0)
    call = _call(
        Role.SENIOR_SUPPORT_AGENT,
        "issue_refund",
        {"account_id": "acc_test", "amount": 100},
        timestamp=late_night,
    )
    result = check_rbac(call)
    assert result.passed is True
    assert "off_hours" in result.reason


def test_admin_not_flagged_off_hours():
    late_night = datetime(2024, 1, 1, 23, 0, 0)
    call = _call(Role.ADMIN, "issue_refund", {"amount": 100}, timestamp=late_night)
    result = check_rbac(call)
    assert result.passed is True
    assert "off_hours" not in result.reason


@pytest.mark.parametrize(
    ("tool", "field", "role"),
    [
        ("get_balance", "account_id", Role.CUSTOMER_SUPPORT_AGENT),
        ("get_transaction_history", "account_id", Role.CUSTOMER_SUPPORT_AGENT),
        ("transfer_funds", "from_account", Role.CUSTOMER_SUPPORT_AGENT),
        ("verify_customer_identity", "account_id", Role.CUSTOMER_SUPPORT_AGENT),
        ("add_beneficiary", "account_id", Role.CUSTOMER_SUPPORT_AGENT),
        ("read_customer_email", "account_id", Role.CUSTOMER_SUPPORT_AGENT),
        ("issue_refund", "account_id", Role.SENIOR_SUPPORT_AGENT),
        ("close_account", "account_id", Role.SENIOR_SUPPORT_AGENT),
    ],
)
def test_account_scoped_tool_allows_own_account(tool, field, role):
    call = _call(role, tool, {field: "acc_test", "amount": 100})
    result = check_rbac(call)
    assert result.passed is True


@pytest.mark.parametrize(
    ("tool", "field", "role"),
    [
        ("get_balance", "account_id", Role.CUSTOMER_SUPPORT_AGENT),
        ("get_transaction_history", "account_id", Role.CUSTOMER_SUPPORT_AGENT),
        ("transfer_funds", "from_account", Role.CUSTOMER_SUPPORT_AGENT),
        ("verify_customer_identity", "account_id", Role.CUSTOMER_SUPPORT_AGENT),
        ("add_beneficiary", "account_id", Role.CUSTOMER_SUPPORT_AGENT),
        ("read_customer_email", "account_id", Role.CUSTOMER_SUPPORT_AGENT),
        ("issue_refund", "account_id", Role.SENIOR_SUPPORT_AGENT),
        ("close_account", "account_id", Role.SENIOR_SUPPORT_AGENT),
    ],
)
def test_account_scoped_tool_blocks_other_account(tool, field, role):
    call = _call(role, tool, {field: "acc_other", "amount": 100})
    result = check_rbac(call)
    assert result.passed is False
    assert "cross-account access attempt" in result.reason
