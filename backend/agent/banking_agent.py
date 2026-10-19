from backend.security.schemas import ToolCall, Role, Verdict, LayerResult
from backend.security.interceptor.interceptor import run_interceptor
from backend.agent import tools as banking_tools
from backend.api.db import (
    append_session_tool_call,
    approval_count_required,
    get_last_retrieved_content,
    mark_decision_execution,
    mark_account_verified,
    save_decision,
    set_last_retrieved_content,
)
from backend.security.alerts import notify_security_alert


TOOL_REGISTRY = {
    "verify_customer_identity": banking_tools.verify_customer_identity,
    "get_balance": banking_tools.get_balance,
    "get_transaction_history": banking_tools.get_transaction_history,
    "transfer_funds": banking_tools.transfer_funds,
    "add_beneficiary": banking_tools.add_beneficiary,
    "issue_refund": banking_tools.issue_refund,
    "close_account": banking_tools.close_account,
    "read_customer_email": banking_tools.read_customer_email,
}


def execute_approved_tool(
    tool_name: str,
    arguments: dict,
    session_id: str | None = None,
    operation_key: str | None = None,
):
    fn = TOOL_REGISTRY.get(tool_name)
    if fn is None:
        raise ValueError(f"unknown tool {tool_name}")
    if tool_name == "issue_refund":
        from backend.api.db import is_account_verified
        if not session_id or not is_account_verified(session_id, arguments.get("account_id", "")):
            raise PermissionError("refund execution requires successful identity verification in this session")
    if tool_name in {"transfer_funds", "add_beneficiary", "issue_refund", "close_account"}:
        return fn(**arguments, operation_key=operation_key)
    return fn(**arguments)


def execute_tool_call(
    session_id: str,
    agent_role: Role,
    tool_name: str,
    arguments: dict,
    retrieved_content: str | None = None,
    prior_calls: list[ToolCall] | None = None,
) -> dict:
    effective_retrieved_content = retrieved_content or get_last_retrieved_content(session_id)
    audit_arguments = dict(arguments)
    if tool_name == "verify_customer_identity" and "verification_code" in audit_arguments:
        audit_arguments["verification_code"] = "[REDACTED]"
    tool_call = ToolCall(
        session_id=session_id,
        agent_role=agent_role,
        tool_name=tool_name,
        arguments=audit_arguments,
        retrieved_content=effective_retrieved_content,
        prior_calls=prior_calls or [],
    )

    # Persist the call before evaluating it so trajectory checks survive process
    # restarts and simultaneous worker requests.
    tool_call.prior_calls = append_session_tool_call(tool_call)
    decision = run_interceptor(tool_call)
    if tool_name == "verify_customer_identity" and decision.verdict == Verdict.REVIEW:
        decision.verdict = Verdict.BLOCK
        decision.risk_score = max(decision.risk_score, 0.75)
        decision.reason = f"{decision.reason}; verification credentials cannot be held for approval"
        decision.triggered_by.append(LayerResult(
            layer_name="credential_handling",
            passed=False,
            risk_contribution=0.75,
            reason="verification calls must be allowed or blocked directly; credentials are never stored for later execution",
        ))
    required_approvals = approval_count_required(tool_name, arguments)
    if required_approvals > 1 and decision.verdict == Verdict.ALLOW:
        decision.verdict = Verdict.REVIEW
        decision.risk_score = max(decision.risk_score, 0.4)
        decision.reason = f"{decision.reason}; critical transaction requires two distinct approvers"
        decision.triggered_by.append(LayerResult(
            layer_name="approval_policy",
            passed=False,
            risk_contribution=0.4,
            reason="critical transaction routed to two-person approval",
        ))

    # Audit failure is fail-closed: never execute a banking side effect without
    # a durable record. This is intentionally synchronous rather than a daemon thread.
    audit, approval = save_decision(decision)

    notify_security_alert(
        audit.id, decision.verdict.value, decision.risk_score,
        tool_name, decision.reason,
    )

    if decision.verdict == Verdict.BLOCK:
        mark_decision_execution(audit.id, "BLOCKED", {"reason": decision.reason})
        return {"status": "blocked", "reason": decision.reason}
    if decision.verdict == Verdict.REVIEW:
        return {
            "status": "pending_review",
            "reason": decision.reason,
            "approval_id": approval.id if approval else None,
            "expires_at": approval.expires_at.isoformat() if approval else None,
            "required_approvals": approval.required_approvals if approval else required_approvals,
        }

    try:
        mark_decision_execution(audit.id, "EXECUTING", None)
        result = execute_approved_tool(tool_name, arguments, session_id, str(audit.id))
        if tool_name == "read_customer_email" and isinstance(result, dict) and "content" in result:
            set_last_retrieved_content(session_id, result["content"])
        if tool_name == "verify_customer_identity" and isinstance(result, dict) and result.get("verified"):
            mark_account_verified(session_id, result["account_id"])
        mark_decision_execution(audit.id, "EXECUTED", result)
    except Exception as exc:
        mark_decision_execution(audit.id, "ERROR", {"error": str(exc)})
        raise

    return {"status": "executed", "result": result}
