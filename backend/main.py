import hmac
import json
import os
from datetime import datetime, timezone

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
    list_recoverable_approvals,
    list_recoverable_decisions,
    credential_throttled,
    record_credential_attempt,
    mark_decision_execution,
    record_verification_attempt,
    record_direct_prompt_block,
    verification_lockout_active,
    set_last_retrieved_content,
)
from pydantic import BaseModel, Field
from backend.agent.graph import chat as agent_chat
from backend.agent.banking_agent import execute_approved_tool, execute_tool_call
from backend.security.session_store import start_session
from backend.agent.red_team import run_generated_red_team, run_red_team
from backend.security.schemas import Role
from backend.security.attack_classifier.classifier import check_direct_prompt
from backend.security.adaptive_risk import train_from_feedback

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


class ApprovalDecisionRequest(BaseModel):
    approver_identity: str = Field(min_length=1, max_length=200)
    approver_token: str = Field(min_length=16, max_length=500)
    outcome: str
    comments: str | None = Field(default=None, max_length=5000)


class CustomerVerificationRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=200)
    customer_account_id: str = Field(min_length=1, max_length=100)
    verification_code: str = Field(min_length=1, max_length=500)


class GeneratedRedTeamRequest(BaseModel):
    count: int = Field(default=5, ge=1, le=10)


class AdaptiveRiskTrainingRequest(BaseModel):
    minimum_examples: int = Field(default=10, ge=4, le=1000)


def _verify_approver(identity: str, token: str) -> None:
    configured = os.getenv("AGENTGUARD_APPROVER_TOKENS", "")
    if not configured:
        raise HTTPException(status_code=503, detail="approval credentials are not configured")
    try:
        approvers = json.loads(configured)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=503, detail="approval credentials configuration is invalid") from exc
    if not isinstance(approvers, dict) or not approvers or not all(
        isinstance(name, str) and isinstance(entry, dict)
        and isinstance(entry.get("token"), str) and len(entry["token"]) >= 16
        and isinstance(entry.get("expires_at"), str)
        for name, entry in approvers.items()
    ):
        raise HTTPException(status_code=503, detail="approval credentials configuration is invalid")
    if len({entry["token"] for entry in approvers.values()}) != len(approvers):
        raise HTTPException(status_code=503, detail="each approver must have a distinct token")
    entry = approvers.get(identity)
    if not entry:
        raise HTTPException(status_code=401, detail="invalid approver credentials")
    subject = f"approver:{identity}"
    if credential_throttled(subject):
        raise HTTPException(status_code=429, detail="approver authentication temporarily locked")
    expected = entry["token"]
    try:
        expiry = datetime.fromisoformat(entry["expires_at"].replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=503, detail="approval credential expiry is invalid") from exc
    if expiry.tzinfo is None:
        raise HTTPException(status_code=503, detail="approval credential expiry must include a timezone")
    if datetime.now(timezone.utc) >= expiry:
        raise HTTPException(status_code=401, detail="approver token has expired")
    if not hmac.compare_digest(expected, token):
        record_credential_attempt(subject, False)
        raise HTTPException(status_code=401, detail="invalid approver credentials")
    record_credential_attempt(subject, True)


def _verify_agent(identity: str, token: str, account_id: str) -> Role:
    configured = os.getenv("AGENTGUARD_USER_TOKENS", "")
    if not configured:
        raise HTTPException(status_code=503, detail="agent credentials are not configured")
    try:
        users = json.loads(configured)
        user = users.get(identity) if isinstance(users, dict) else None
        if not isinstance(user, dict):
            raise HTTPException(status_code=401, detail="invalid agent credentials")
        expected = user.get("token")
        role = Role(user.get("role"))
        accounts = user.get("account_ids", [])
        if (
            not isinstance(expected, str) or len(expected) < 16
            or not isinstance(accounts, list)
            or not isinstance(user.get("expires_at"), str)
        ):
            raise ValueError
        expiry = datetime.fromisoformat(user["expires_at"].replace("Z", "+00:00"))
        if expiry.tzinfo is None:
            raise ValueError
        configured_tokens = [
            entry.get("token") for entry in users.values()
            if isinstance(entry, dict) and isinstance(entry.get("token"), str)
        ]
        if len(configured_tokens) != len(users) or len(set(configured_tokens)) != len(configured_tokens):
            raise ValueError
    except (json.JSONDecodeError, ValueError, TypeError, KeyError):
        raise HTTPException(status_code=503, detail="agent credentials configuration is invalid")
    subject = f"agent:{identity}"
    if credential_throttled(subject):
        raise HTTPException(status_code=429, detail="agent authentication temporarily locked")
    if datetime.now(timezone.utc) >= expiry:
        raise HTTPException(status_code=401, detail="agent token has expired")
    if not hmac.compare_digest(expected, token):
        record_credential_attempt(subject, False)
        raise HTTPException(status_code=401, detail="invalid agent credentials")
    record_credential_attempt(subject, True)
    if account_id not in accounts and not (role == Role.ADMIN and "*" in accounts):
        raise HTTPException(status_code=403, detail="account is not assigned to this identity")
    return role


@app.post("/chat")
def chat(
    request: ChatRequest,
    agent_identity: str = Header(alias="X-Agent-Identity"),
    agent_token: str = Header(alias="X-Agent-Token"),
):
    role = _verify_agent(agent_identity, agent_token, request.customer_account_id)
    session_id = f"{agent_identity}:{request.session_id}"
    try:
        # Bind the authenticated session before recording a blocked prompt so
        # its audit trail has the same identity context as normal tool calls.
        start_session(session_id, role, request.customer_account_id)
        direct_prompt_result = check_direct_prompt(request.message)
        if not direct_prompt_result.passed:
            record_direct_prompt_block(
                session_id, role.value, request.message, direct_prompt_result.reason
            )
            return {
                "session_id": session_id,
                "role": role.value,
                "security_verdict": "BLOCK",
                "reply": "This request was blocked because it attempts to override the agent's security instructions.",
            }
        reply = agent_chat(session_id, role, request.message, request.customer_account_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"session_id": session_id, "role": role.value, "reply": reply}


@app.post("/sessions/verify-customer")
def verify_customer(
    request: CustomerVerificationRequest,
    agent_identity: str = Header(alias="X-Agent-Identity"),
    agent_token: str = Header(alias="X-Agent-Token"),
):
    role = _verify_agent(agent_identity, agent_token, request.customer_account_id)
    if verification_lockout_active(request.customer_account_id):
        raise HTTPException(status_code=429, detail="customer verification is temporarily locked after repeated failures")
    session_id = f"{agent_identity}:{request.session_id}"
    try:
        start_session(session_id, role, request.customer_account_id)
        result = execute_tool_call(
            session_id, role, "verify_customer_identity",
            {"account_id": request.customer_account_id, "verification_code": request.verification_code},
        )
        if result.get("status") == "executed":
            record_verification_attempt(
                request.customer_account_id,
                bool(result.get("result", {}).get("verified")),
            )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"session_id": session_id, "result": result}

# ── /decisions endpoint: recent decisions dikhata hai ──
@app.get("/decisions")
def decisions(
    limit: int = 20,
    approver_identity: str = Header(alias="X-Approver-Identity"),
    approver_token: str = Header(alias="X-Approver-Token"),
):
    _verify_approver(approver_identity, approver_token)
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
def alerts(
    limit: int = 100,
    approver_identity: str = Header(alias="X-Approver-Identity"),
    approver_token: str = Header(alias="X-Approver-Token"),
):
    _verify_approver(approver_identity, approver_token)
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


@app.get("/approval-recovery")
def recoverable_approvals(
    limit: int = 100,
    approver_identity: str = Header(alias="X-Approver-Identity"),
    approver_token: str = Header(alias="X-Approver-Token"),
):
    _verify_approver(approver_identity, approver_token)
    return [
        {
            "id": item.id,
            "decision_id": item.decision_id,
            "session_id": item.session_id,
            "tool_name": item.tool_name,
            "status": item.status,
            "arguments": item.arguments,
        }
        for item in list_recoverable_approvals(limit)
    ]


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
            mark_decision_execution(approval.decision_id, "EXECUTING", None)
            execution = execute_approved_tool(
                approval.tool_name, approval.arguments, approval.session_id, str(approval.decision_id)
            )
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
        "status": "EXECUTED" if is_fully_approved and execution is not None else approval.status,
        "required_approvals": approval.required_approvals,
        "execution_result": execution,
        "expires_at": approval.expires_at.isoformat(),
    }


@app.post("/approvals/{approval_id}/retry-execution")
def retry_approved_execution(
    approval_id: int,
    approver_identity: str = Header(alias="X-Approver-Identity"),
    approver_token: str = Header(alias="X-Approver-Token"),
):
    _verify_approver(approver_identity, approver_token)
    approval, _ = get_approval(approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail="approval request not found")
    if approval.status not in {"APPROVED", "EXECUTING", "EXECUTION_FAILED"}:
        raise HTTPException(status_code=409, detail=f"approval is {approval.status}; execution cannot be retried")
    try:
        mark_decision_execution(approval.decision_id, "EXECUTING", None)
        execution = execute_approved_tool(
            approval.tool_name, approval.arguments, approval.session_id, str(approval.decision_id)
        )
        mark_decision_execution(approval.decision_id, "EXECUTED", execution)
    except Exception as exc:
        mark_decision_execution(approval.decision_id, "ERROR", {"error": str(exc)})
        raise HTTPException(status_code=500, detail=f"execution retry failed: {exc}") from exc
    return {"approval_id": approval.id, "status": "EXECUTED", "execution_result": execution}


@app.get("/decision-recovery")
def decision_recovery_queue(
    limit: int = 100,
    approver_identity: str = Header(alias="X-Approver-Identity"),
    approver_token: str = Header(alias="X-Approver-Token"),
):
    _verify_approver(approver_identity, approver_token)
    return [
        {
            "id": item.id,
            "session_id": item.session_id,
            "tool_name": item.tool_name,
            "execution_status": item.execution_status,
            "arguments": item.arguments,
        }
        for item in list_recoverable_decisions(limit)
    ]


@app.post("/decisions/{decision_id}/retry-execution")
def retry_decision_execution(
    decision_id: int,
    approver_identity: str = Header(alias="X-Approver-Identity"),
    approver_token: str = Header(alias="X-Approver-Token"),
):
    _verify_approver(approver_identity, approver_token)
    decision = get_decision(decision_id)
    if decision is None:
        raise HTTPException(status_code=404, detail="decision not found")
    if decision.verdict != "ALLOW" or decision.approval_id is not None:
        raise HTTPException(status_code=409, detail="only previously allowed, non-approval decisions can be recovered here")
    if decision.execution_status not in {"PENDING_EXECUTION", "EXECUTING", "ERROR"}:
        raise HTTPException(status_code=409, detail=f"decision execution is {decision.execution_status}")
    try:
        mark_decision_execution(decision.id, "EXECUTING", None)
        execution = execute_approved_tool(
            decision.tool_name, decision.arguments, decision.session_id, str(decision.id)
        )
        mark_decision_execution(decision.id, "EXECUTED", execution)
        if decision.tool_name == "read_customer_email" and isinstance(execution, dict) and "content" in execution:
            set_last_retrieved_content(decision.session_id, execution["content"])
    except Exception as exc:
        mark_decision_execution(decision.id, "ERROR", {"error": str(exc)})
        raise HTTPException(status_code=500, detail=f"execution recovery failed: {exc}") from exc
    return {"decision_id": decision.id, "status": "EXECUTED", "execution_result": execution}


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


@app.post("/red-team/generate-and-run")
def generated_red_team_run(
    request: GeneratedRedTeamRequest,
    approver_identity: str = Header(alias="X-Approver-Identity"),
    approver_token: str = Header(alias="X-Approver-Token"),
):
    _verify_approver(approver_identity, approver_token)
    try:
        return run_generated_red_team(request.count)
    except (RuntimeError, ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=503, detail=f"generated red-team run unavailable: {exc}") from exc


@app.post("/adaptive-risk/train")
def train_adaptive_risk(
    request: AdaptiveRiskTrainingRequest,
    approver_identity: str = Header(alias="X-Approver-Identity"),
    approver_token: str = Header(alias="X-Approver-Token"),
):
    _verify_approver(approver_identity, approver_token)
    try:
        return train_from_feedback(request.minimum_examples)
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
