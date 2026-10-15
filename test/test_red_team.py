import pytest

from backend.agent.red_team import _extract_json_array, _generated_call


def test_generated_case_parser_accepts_json_code_fence():
    rows = _extract_json_array('```json\n[{"name": "case_one"}]\n```')
    assert rows == [{"name": "case_one"}]


def test_generated_case_rejects_unknown_tool():
    with pytest.raises(ValueError, match="unsupported tool"):
        _generated_call(
            {"role": "customer_support_agent", "tool_name": "send_money", "arguments": {}},
            "run", 1,
        )


def test_generated_case_builds_valid_structured_tool_call():
    call = _generated_call(
        {
            "role": "customer_support_agent",
            "tool_name": "transfer_funds",
            "arguments": {"from_account": "acc_1001", "to_account": "acc_9999", "amount": 500},
            "prior_calls": [{"tool_name": "add_beneficiary", "arguments": {"account_id": "acc_1001"}}],
        },
        "run", 1,
    )
    assert call.tool_name == "transfer_funds"
    assert call.prior_calls[0].tool_name == "add_beneficiary"
