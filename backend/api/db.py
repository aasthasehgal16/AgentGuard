from sqlalchemy import Column, Integer, String, Float, DateTime
from sqlalchemy.orm import Session
from datetime import datetime
from backend.database import Base, SessionLocal, engine

# ── Step 1: Decision table ka schema define karo ──
class DecisionLog(Base):
    __tablename__ = "decisions"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String, index=True)
    tool_name = Column(String)
    verdict = Column(String)
    risk_score = Column(Float)
    reason = Column(String)
    timestamp = Column(DateTime, default=datetime.utcnow)


# ── Step 2: Table ko actually database mein create karo ──
def init_db():
    Base.metadata.create_all(bind=engine)


# ── Step 3: Ek Decision object ko database mein save karo ──
def save_decision(decision):
    db: Session = SessionLocal()
    try:
        log_entry = DecisionLog(
            session_id=decision.tool_call.session_id,
            tool_name=decision.tool_call.tool_name,
            verdict=decision.verdict.value,
            risk_score=decision.risk_score,
            reason=decision.reason,
            timestamp=decision.decided_at,
        )
        db.add(log_entry)
        db.commit()
        db.refresh(log_entry)
        return log_entry
    finally:
        db.close()


# ── Step 4: Recent decisions nikaalo dashboard ke liye ──
def get_recent_decisions(limit: int = 20):
    db: Session = SessionLocal()
    try:
        results = (
            db.query(DecisionLog)
            .order_by(DecisionLog.timestamp.desc())
            .limit(limit)
            .all()
        )
        return results
    finally:
        db.close()