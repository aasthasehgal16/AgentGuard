from backend.security.schemas import ToolCall, Role, Verdict
from backend.security.interceptor.interceptor import run_interceptor
from backend.agent import tools as banking_tools
from backend.api.db import save_decision
import threading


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

    tool_call = ToolCall(
        session_id=session_id,
        agent_role=agent_role,
        tool_name=tool_name,
        arguments=arguments,
        retrieved_content=retrieved_content,
        prior_calls=session_history,
    )

    # Security check se PEHLE hi history mein add kar do - taaki agar
    # LLM ne isi turn mein aur bhi tool calls bheji hain (parallel calls),
    # unhe ye call turant dikhe, result complete hone ka wait na karna pade.
    _SESSION_HISTORY.setdefault(session_id, []).append(tool_call)

    decision = run_interceptor(tool_call)
    # Database write ko background thread mein bhejo - user ko response
    # milne mein Postgres write ka wait nahi karna padega
    threading.Thread(target=save_decision, args=(decision,), daemon=True).start()

    if decision.verdict == Verdict.BLOCK:
        return {"status": "blocked", "reason": decision.reason}

    if decision.verdict == Verdict.REVIEW:
        return {"status": "pending_review", "reason": decision.reason}

    fn = TOOL_REGISTRY.get(tool_name)
    if not fn:
        return {"status": "error", "reason": f"unknown tool {tool_name}"}
    result = fn(**arguments)
    return {"status": "executed", "result": result}