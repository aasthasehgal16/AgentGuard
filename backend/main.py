from fastapi import FastAPI
from sqlalchemy import text
from database import engine, Base, SessionLocal
from api.db import get_recent_decisions
from pydantic import BaseModel

app = FastAPI()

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


# ── /chat endpoint: abhi ke liye placeholder hai ──
@app.post("/chat")
def chat(request: ChatRequest):
    # TODO: Member 1 ka LangGraph agent ready hote hi yahan wire karna hai
    return {
        "session_id": request.session_id,
        "reply": f"[Placeholder] Aapka message mila: '{request.message}'. Agent abhi ready nahi hai."
    }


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
