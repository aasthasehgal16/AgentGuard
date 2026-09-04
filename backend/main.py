from fastapi import FastAPI
from sqlalchemy import text
from backend.database import engine, Base, SessionLocal
from backend.api.db import get_recent_decisions
from pydantic import BaseModel
from backend.agent.graph import chat as agent_chat
from backend.security.schemas import Role
from backend.security.session_store import start_session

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
    start_session(request.session_id, Role.CUSTOMER_SUPPORT_AGENT, request.customer_account_id)
    reply = agent_chat(request.session_id, Role.CUSTOMER_SUPPORT_AGENT, request.message)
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
