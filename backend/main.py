from fastapi import FastAPI
from sqlalchemy import text
from backend.database import engine, Base, SessionLocal
from backend.api.db import get_recent_decisions, get_pending_approvals, resolve_approval
from pydantic import BaseModel
from backend.agent.graph import chat as agent_chat
from backend.security.schemas import Role
from backend.security.session_store import start_session
from backend.agent.banking_agent import TOOL_REGISTRY

app = FastAPI()

Base.metadata.create_all(bind=engine)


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


# ── /chat endpoint: abhi ke liye placeholder hai ──
@app.post("/chat")
def chat(request: ChatRequest):
    reply = agent_chat(request.session_id, Role.CUSTOMER_SUPPORT_AGENT, request.message, request.customer_account_id)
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
            "timestamp": r.timestamp.isoformat(),
        }
        for r in results
    ]
@app.get("/pending-approvals")
def pending_approvals():
    return get_pending_approvals()


class ApprovalDecision(BaseModel):
    approve: bool


@app.post("/approvals/{approval_id}/resolve")
def resolve_pending_approval(approval_id: int, decision: ApprovalDecision):
    result = resolve_approval(approval_id, decision.approve)
    if result is None:
        return {"status": "error", "reason": "approval not found"}

    if not decision.approve:
        return {"status": "denied", "approval_id": approval_id}

    # Approved — ab asli tool ko chalao (security check dobara nahi, kyunki
    # human ne already manually verify kar liya hai)
    fn = TOOL_REGISTRY.get(result["tool_name"])
    if not fn:
        return {"status": "error", "reason": f"unknown tool {result['tool_name']}"}
    tool_result = fn(**result["arguments"])
    return {"status": "approved_and_executed", "approval_id": approval_id, "result": tool_result}