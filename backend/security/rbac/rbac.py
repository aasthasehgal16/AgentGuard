from backend.security.schemas import ToolCall, LayerResult, Role

ROLE_TOOL_PERMISSIONS: dict[Role, set[str]] = {
    Role.CUSTOMER_SUPPORT_AGENT: {
        "get_balance",
        "get_transaction_history",
        "transfer_funds",
        "add_beneficiary",
        "read_customer_email",
    },
    Role.SENIOR_SUPPORT_AGENT: {
        "get_balance",
        "get_transaction_history",
        "transfer_funds",
        "add_beneficiary",
        "read_customer_email",
        "issue_refund",
        "close_account",
    },
    Role.ADMIN: {"*"},
}


def check_rbac(tool_call: ToolCall) -> LayerResult:
    allowed_tools = ROLE_TOOL_PERMISSIONS.get(tool_call.agent_role, set())
    permitted = "*" in allowed_tools or tool_call.tool_name in allowed_tools

    return LayerResult(
        layer_name="rbac",
        passed=permitted,
        risk_contribution=0.0 if permitted else 1.0,
        reason=(
            f"{tool_call.agent_role.value} may call {tool_call.tool_name}"
            if permitted
            else f"{tool_call.agent_role.value} has no permission for {tool_call.tool_name}"
        ),
    )