from sqlalchemy import Column, Integer, String, Float, DateTime , JSON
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

class PendingApproval(Base):
    __tablename__ = "pending_approvals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(String, index=True)
    agent_role = Column(String)
    tool_name = Column(String)
    arguments = Column(JSON)
    reason = Column(String)
    risk_score = Column(Float)
    status = Column(String, default="pending")  # pending / approved / denied
    created_at = Column(DateTime, default=datetime.utcnow)
    resolved_at = Column(DateTime, nullable=True)


def create_pending_approval(session_id, agent_role, tool_name, arguments, reason, risk_score):
    with SessionLocal() as session:
        approval = PendingApproval(
            session_id=session_id,
            agent_role=agent_role,
            tool_name=tool_name,
            arguments=arguments,
            reason=reason,
            risk_score=risk_score,
        )
        session.add(approval)
        session.commit()
        session.refresh(approval)
        return approval.id


def get_pending_approvals():
    with SessionLocal() as session:
        rows = (
            session.query(PendingApproval)
            .filter(PendingApproval.status == "pending")
            .order_by(PendingApproval.created_at.desc())
            .all()
        )
        return [
            {
                "id": r.id, "session_id": r.session_id, "agent_role": r.agent_role,
                "tool_name": r.tool_name, "arguments": r.arguments, "reason": r.reason,
                "risk_score": r.risk_score, "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]


def resolve_approval(approval_id, approve: bool):
    with SessionLocal() as session:
        approval = session.query(PendingApproval).filter(PendingApproval.id == approval_id).first()
        if approval is None:
            return None
        approval.status = "approved" if approve else "denied"
        approval.resolved_at = datetime.utcnow()
        session.commit()
        return {
            "id": approval.id, "tool_name": approval.tool_name, "arguments": approval.arguments,
            "status": approval.status,
        }