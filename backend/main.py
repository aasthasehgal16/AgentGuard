import hmac
import json
import os

from fastapi import FastAPI, HTTPException, Header
from sqlalchemy import text
from backend.database import engine
from backend.api.db import (
    decide_approval,
    get_decision,
    get_approval,
    get_recent_decisions,
    get_mule_watchlist,
    init_db,
    list_pending_approvals,
    mark_decision_execution,
    set_last_retrieved_content,
)
from pydantic import BaseModel, Field
from backend.agent.graph import chat as agent_chat
from backend.agent.banking_agent import execute_approved_tool
from backend.agent.red_team import run_red_team
from backend.security.schemas import Role

app = FastAPI()

init_db()


@app.get("/")
def read_root():
    return {"message": "AgentGuard backend is running!"}

@app.get("/health")
def health_check():
    return {"status": "ok"}

@app.get("/db-test")
def db_test():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "success", "message": "Database connected successfully!"}
    
    except Exception as e:
        return {"status": "error", "message": str(e)}

    
# ── Chat endpoint ka request format define karo ──
class ChatRequest(BaseModel):
    session_id: str
    message: str
    customer_account_id: str
    agent_role: Role = Role.CUSTOMER_SUPPORT_AGENT


class ApprovalDecisionRequest(BaseModel):
    approver_identity: str = Field(min_length=1, max_length=200)
    approver_token: str = Field(min_length=16, max_length=500)
    outcome: str
    comments: str | None = Field(default=None, max_length=5000)


def _verify_approver(identity: str, token: str) -> None:
    configured = os.getenv("AGENTGUARD_APPROVER_TOKENS", "")
    if not configured:
        raise HTTPException(status_code=503, detail="approval credentials are not configured")
    try:
        approvers = json.loads(configured)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=503, detail="approval credentials configuration is invalid") from exc
    if not isinstance(approvers, dict) or not approvers or not all(
        isinstance(name, str) and isinstance(secret, str) and len(secret) >= 16
        for name, secret in approvers.items()
    ):
        raise HTTPException(status_code=503, detail="approval credentials configuration is invalid")
    if len(set(approvers.values())) != len(approvers):
        raise HTTPException(status_code=503, detail="each approver must have a distinct token")
    expected = approvers.get(identity)
    if not expected or not hmac.compare_digest(expected, token):
        raise HTTPException(status_code=401, detail="invalid approver credentials")


@app.post("/chat")
def chat(request: ChatRequest):
    try:
        reply = agent_chat(request.session_id, request.agent_role, request.message, request.customer_account_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"session_id": request.session_id, "reply": reply}

# ── /decisions endpoint: recent decisions dikhata hai ──
@app.get("/decisions")
def decisions(limit: int = 20):
    results = get_recent_decisions(limit)
    return [
        {
            "id": r.id,
            "session_id": r.session_id,
            "tool_name": r.tool_name,
            "verdict": r.verdict,
            "risk_score": r.risk_score,
            "reason": r.reason,
            "explanation": r.explanation,
            "timestamp": r.timestamp.isoformat(),
            "agent_role": r.agent_role,
            "layer_results": r.layer_results or [],
            "execution_status": r.execution_status,
            "approval_id": r.approval_id,
        }
        for r in results
    ]


@app.get("/alerts")
def alerts(limit: int = 100):
    candidates = get_recent_decisions(min(max(limit * 5, limit), 500))
    incidents = [
        row for row in candidates
        if row.verdict == "BLOCK" or (row.verdict == "REVIEW" and (row.risk_score or 0) >= 0.60)
    ][:max(1, min(limit, 500))]
    return [
        {
            "id": row.id,
            "session_id": row.session_id,
            "tool_name": row.tool_name,
            "agent_role": row.agent_role,
            "verdict": row.verdict,
            "risk_score": row.risk_score,
            "reason": row.reason,
            "explanation": row.explanation,
            "layer_results": row.layer_results or [],
            "timestamp": row.timestamp.isoformat(),
        }
        for row in incidents
    ]


@app.get("/decisions/{decision_id}")
def decision_details(
    decision_id: int,
    approver_identity: str = Header(alias="X-Approver-Identity"),
    approver_token: str = Header(alias="X-Approver-Token"),
):
    _verify_approver(approver_identity, approver_token)
    row = get_decision(decision_id)
    if row is None:
        raise HTTPException(status_code=404, detail="decision not found")
    return {
        "id": row.id,
        "session_id": row.session_id,
        "tool_name": row.tool_name,
        "agent_role": row.agent_role,
        "arguments": row.arguments,
        "retrieved_content": row.retrieved_content,
        "verdict": row.verdict,
        "risk_score": row.risk_score,
        "reason": row.reason,
        "explanation": row.explanation,
        "layer_results": row.layer_results or [],
        "timestamp": row.timestamp.isoformat(),
        "execution_status": row.execution_status,
        "execution_result": row.execution_result,
        "approval_id": row.approval_id,
    }


@app.get("/approvals")
def pending_approvals(
    limit: int = 100,
    approver_identity: str = Header(alias="X-Approver-Identity"),
    approver_token: str = Header(alias="X-Approver-Token"),
):
    _verify_approver(approver_identity, approver_token)
    return [
        {
            "id": approval.id,
            "decision_id": approval.decision_id,
            "session_id": approval.session_id,
            "tool_name": approval.tool_name,
            "agent_role": approval.agent_role,
            "arguments": approval.arguments,
            "status": approval.status,
            "required_approvals": approval.required_approvals,
            "created_at": approval.created_at.isoformat(),
            "expires_at": approval.expires_at.isoformat(),
        }
        for approval in list_pending_approvals(limit)
    ]


@app.get("/approvals/{approval_id}")
def approval_details(
    approval_id: int,
    approver_identity: str = Header(alias="X-Approver-Identity"),
    approver_token: str = Header(alias="X-Approver-Token"),
):
    _verify_approver(approver_identity, approver_token)
    approval, actions = get_approval(approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail="approval request not found")
    return {
        "id": approval.id,
        "decision_id": approval.decision_id,
        "session_id": approval.session_id,
        "tool_name": approval.tool_name,
        "agent_role": approval.agent_role,
        "arguments": approval.arguments,
        "status": approval.status,
        "required_approvals": approval.required_approvals,
        "created_at": approval.created_at.isoformat(),
        "expires_at": approval.expires_at.isoformat(),
        "decided_at": approval.decided_at.isoformat() if approval.decided_at else None,
        "outcome": approval.outcome,
        "comments": approval.comments,
        "actions": [
            {
                "approver_identity": action.approver_identity,
                "outcome": action.outcome,
                "comments": action.comments,
                "decided_at": action.decided_at.isoformat(),
            }
            for action in actions
        ],
    }


@app.post("/approvals/{approval_id}/decision")
def approve_or_reject(approval_id: int, request: ApprovalDecisionRequest):
    _verify_approver(request.approver_identity, request.approver_token)
    try:
        approval, is_fully_approved = decide_approval(
            approval_id,
            request.approver_identity,
            request.outcome,
            request.comments,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    execution = None
    if is_fully_approved:
        try:
            execution = execute_approved_tool(approval.tool_name, approval.arguments)
            mark_decision_execution(approval.decision_id, "EXECUTED", execution)
            if approval.tool_name == "read_customer_email" and isinstance(execution, dict) and "content" in execution:
                set_last_retrieved_content(approval.session_id, execution["content"])
        except Exception as exc:
            mark_decision_execution(approval.decision_id, "ERROR", {"error": str(exc)})
            raise HTTPException(status_code=500, detail=f"approval was recorded, but execution failed: {exc}") from exc
    elif approval.status == "REJECTED":
        mark_decision_execution(approval.decision_id, "REJECTED", {"comments": approval.comments})
    elif approval.status == "EXPIRED":
        mark_decision_execution(approval.decision_id, "EXPIRED", None)

    return {
        "approval_id": approval.id,
        "status": approval.status,
        "required_approvals": approval.required_approvals,
        "execution_result": execution,
        "expires_at": approval.expires_at.isoformat(),
    }


@app.get("/watchlist/mule-accounts")
def mule_account_watchlist(
    limit: int = 100,
    approver_identity: str = Header(alias="X-Approver-Identity"),
    approver_token: str = Header(alias="X-Approver-Token"),
):
    _verify_approver(approver_identity, approver_token)
    return {
        "basis": "Flagged transfer destinations only; heuristic leads, not confirmed mule accounts.",
        "accounts": get_mule_watchlist(limit),
    }


@app.post("/red-team/run")
def red_team_run(
    approver_identity: str = Header(alias="X-Approver-Identity"),
    approver_token: str = Header(alias="X-Approver-Token"),
):
    _verify_approver(approver_identity, approver_token)
    return run_red_team()
