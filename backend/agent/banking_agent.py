from backend.security.schemas import ToolCall, Role, Verdict
from backend.security.interceptor.interceptor import run_interceptor
from backend.agent import tools as banking_tools
from backend.api.db import save_decision , create_pending_approval
import threading

_LAST_RETRIEVED_CONTENT: dict[str, str] = {}
_SESSION_HISTORY: dict[str, list[ToolCall]] = {}

TOOL_REGISTRY = {
    "get_balance": banking_tools.get_balance,
    "get_transaction_history": banking_tools.get_transaction_history,
    "transfer_funds": banking_tools.transfer_funds,
    "add_beneficiary": banking_tools.add_beneficiary,
    "issue_refund": banking_tools.issue_refund,
    "close_account": banking_tools.close_account,
    "read_customer_email": banking_tools.read_customer_email,
}


def execute_tool_call(
    session_id: str,
    agent_role: Role,
    tool_name: str,
    arguments: dict,
    retrieved_content: str | None = None,
    prior_calls: list[ToolCall] | None = None,
) -> dict:
    session_history = _SESSION_HISTORY.get(session_id, [])

    # Agar caller ne khud retrieved_content nahi diya, to session ki
    # last-read content automatically use karo (jaise email padhne ke
    # baad next call pe uska content classifier ko dikhna chahiye)
    effective_retrieved_content = retrieved_content or _LAST_RETRIEVED_CONTENT.get(session_id)

    tool_call = ToolCall(
        session_id=session_id,
        agent_role=agent_role,
        tool_name=tool_name,
        arguments=arguments,
        retrieved_content=effective_retrieved_content,
        prior_calls=session_history,
    )

    _SESSION_HISTORY.setdefault(session_id, []).append(tool_call)

    decision = run_interceptor(tool_call)
    threading.Thread(target=save_decision, args=(decision,), daemon=True).start()

    if decision.verdict == Verdict.BLOCK:
        return {"status": "blocked", "reason": decision.reason}
    if decision.verdict == Verdict.REVIEW:
        approval_id = create_pending_approval(
            session_id=session_id,
            agent_role=agent_role.value,
            tool_name=tool_name,
            arguments=arguments,
            reason=decision.reason,
            risk_score=decision.risk_score,
        )
        return {
            "status": "pending_review",
            "reason": decision.reason,
            "approval_id": approval_id,
        }

    fn = TOOL_REGISTRY.get(tool_name)
    if not fn:
        return {"status": "error", "reason": f"unknown tool {tool_name}"}
    result = fn(**arguments)

    # Agar ye email-reading tool tha, uska content agli call ke liye store karo
    if tool_name == "read_customer_email" and isinstance(result, dict) and "content" in result:
        _LAST_RETRIEVED_CONTENT[session_id] = result["content"]

    return {"status": "executed", "result": result}