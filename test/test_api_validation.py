import pytest
from pydantic import ValidationError

from backend.api.schemas import ApprovalDecisionRequest, ChatRequest, CustomerVerificationRequest


def test_chat_request_accepts_valid_bounded_fields():
    request = ChatRequest(
        session_id="session-1",
        message="Check my balance",
        customer_account_id="acc_1001",
    )
    assert request.message == "Check my balance"


@pytest.mark.parametrize(
    "field,value",
    [
        ("session_id", "s" * 129),
        ("message", "m" * 4001),
        ("customer_account_id", "a" * 101),
        ("message", "   "),
    ],
)
def test_chat_request_rejects_oversized_or_blank_fields(field, value):
    values = {
        "session_id": "session-1",
        "message": "Check my balance",
        "customer_account_id": "acc_1001",
    }
    values[field] = value
    with pytest.raises(ValidationError):
        ChatRequest(**values)


def test_approval_request_normalizes_outcome_and_identity():
    request = ApprovalDecisionRequest(
        approver_identity=" operator-1 ",
        approver_token="x" * 16,
        outcome=" approve ",
    )
    assert request.approver_identity == "operator-1"
    assert request.outcome == "APPROVE"


def test_approval_request_rejects_unknown_outcome():
    with pytest.raises(ValidationError):
        ApprovalDecisionRequest(
            approver_identity="operator-1",
            approver_token="x" * 16,
            outcome="maybe",
        )


def test_customer_verification_code_has_a_size_limit():
    with pytest.raises(ValidationError):
        CustomerVerificationRequest(
            session_id="session-1",
            customer_account_id="acc_1001",
            verification_code="1" * 129,
        )
