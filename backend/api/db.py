from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Session

from backend.database import Base, SessionLocal, engine

_initialized = False


class DecisionLog(Base):
    __tablename__ = "decisions"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String, index=True, nullable=False)
    tool_name = Column(String, nullable=False)
    agent_role = Column(String, nullable=False)
    arguments = Column(JSON, nullable=False, default=dict)
    retrieved_content = Column(Text, nullable=True)
    verdict = Column(String, nullable=False)
    risk_score = Column(Float, nullable=False)
    reason = Column(Text, nullable=False)
    explanation = Column(Text, nullable=True)
    layer_results = Column(JSON, nullable=False, default=list)
    timestamp = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    approval_id = Column(Integer, nullable=True)
    execution_status = Column(String, nullable=True)
    execution_result = Column(JSON, nullable=True)


class ApprovalRequest(Base):
    __tablename__ = "approval_requests"

    id = Column(Integer, primary_key=True, index=True)
    decision_id = Column(Integer, ForeignKey("decisions.id"), nullable=False, unique=True)
    session_id = Column(String, index=True, nullable=False)
    tool_name = Column(String, nullable=False)
    agent_role = Column(String, nullable=False)
    arguments = Column(JSON, nullable=False)
    retrieved_content = Column(Text, nullable=True)
    status = Column(String, nullable=False, default="PENDING", index=True)
    required_approvals = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    decided_at = Column(DateTime(timezone=True), nullable=True)
    outcome = Column(String, nullable=True)
    comments = Column(Text, nullable=True)


class ApprovalAction(Base):
    __tablename__ = "approval_actions"
    __table_args__ = (
        UniqueConstraint("approval_id", "approver_identity", name="uq_approval_approver"),
    )

    id = Column(Integer, primary_key=True, index=True)
    approval_id = Column(Integer, ForeignKey("approval_requests.id"), nullable=False, index=True)
    approver_identity = Column(String, nullable=False)
    outcome = Column(String, nullable=False)
    comments = Column(Text, nullable=True)
    decided_at = Column(DateTime(timezone=True), nullable=False)


class AgentSession(Base):
    __tablename__ = "agent_sessions"

    session_id = Column(String, primary_key=True)
    role = Column(String, nullable=False)
    customer_account_id = Column(String, nullable=False)
    last_retrieved_content = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)
    ended_at = Column(DateTime(timezone=True), nullable=True)


class SessionToolCall(Base):
    __tablename__ = "session_tool_calls"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String, nullable=False, index=True)
    agent_role = Column(String, nullable=False)
    tool_name = Column(String, nullable=False)
    arguments = Column(JSON, nullable=False)
    retrieved_content = Column(Text, nullable=True)
    called_at = Column(DateTime(timezone=True), nullable=False)


def init_db() -> None:
    """Create tables and add new audit fields to pre-existing PostgreSQL DBs."""
    global _initialized
    Base.metadata.create_all(bind=engine)
    if engine.dialect.name == "postgresql":
        # create_all does not migrate an existing table; keep this small migration
        # idempotent so existing decisions remain readable after deployment.
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE decisions ADD COLUMN IF NOT EXISTS agent_role VARCHAR NOT NULL DEFAULT 'customer_support_agent'"))
            connection.execute(text("ALTER TABLE decisions ADD COLUMN IF NOT EXISTS arguments JSON NOT NULL DEFAULT '{}'::json"))
            connection.execute(text("ALTER TABLE decisions ADD COLUMN IF NOT EXISTS retrieved_content TEXT"))
            connection.execute(text("ALTER TABLE decisions ADD COLUMN IF NOT EXISTS approval_id INTEGER"))
            connection.execute(text("ALTER TABLE decisions ADD COLUMN IF NOT EXISTS execution_status VARCHAR"))
            connection.execute(text("ALTER TABLE decisions ADD COLUMN IF NOT EXISTS execution_result JSON"))
            connection.execute(text("ALTER TABLE decisions ADD COLUMN IF NOT EXISTS explanation TEXT"))
            connection.execute(text("ALTER TABLE decisions ADD COLUMN IF NOT EXISTS layer_results JSON NOT NULL DEFAULT '[]'::json"))
            connection.execute(text("ALTER TABLE agent_sessions ADD COLUMN IF NOT EXISTS ended_at TIMESTAMP WITH TIME ZONE"))
            connection.execute(text("""
                UPDATE decisions
                SET explanation = verdict || ': ' || COALESCE(reason, 'no reason recorded')
                    || ' Final risk score: ' || COALESCE(risk_score, 0)::text || '.'
                WHERE explanation IS NULL AND verdict IN ('REVIEW', 'BLOCK')
            """))
    _initialized = True


def _ensure_db() -> None:
    if not _initialized:
        init_db()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _is_critical(tool_name: str, arguments: dict[str, Any]) -> bool:
    if tool_name in {"close_account", "issue_refund"}:
        return True
    if tool_name == "transfer_funds":
        try:
            return float(arguments.get("amount", 0)) >= float(os.getenv("AGENTGUARD_CRITICAL_TRANSFER_AMOUNT", "5000"))
        except (TypeError, ValueError):
            return True
    return False


def approval_count_required(tool_name: str, arguments: dict[str, Any]) -> int:
    two_person = os.getenv("AGENTGUARD_REQUIRE_TWO_PERSON_APPROVAL", "false").lower() in {"1", "true", "yes", "on"}
    return 2 if two_person and _is_critical(tool_name, arguments) else 1


def _decision_explanation(decision) -> str:
    verdict = decision.verdict.value
    active_layers = sorted(
        (layer for layer in decision.triggered_by if not layer.passed or layer.risk_contribution > 0),
        key=lambda layer: layer.risk_contribution,
        reverse=True,
    )
    if not active_layers:
        return f"{verdict}: all security layers passed. Final risk score: {decision.risk_score:.2f}."

    primary = active_layers[0]
    action = "Blocked" if verdict == "BLOCK" else "Held for human review" if verdict == "REVIEW" else "Allowed"
    parts = [
        f"{action} because {primary.layer_name} raised the strongest signal "
        f"(risk contribution {primary.risk_contribution:.2f}): {primary.reason}"
    ]
    if len(active_layers) > 1:
        other_signals = "; ".join(
            f"{layer.layer_name} {layer.risk_contribution:.2f}: {layer.reason}"
            for layer in active_layers[1:]
        )
        parts.append(f"Other contributing layers: {other_signals}")
    parts.append(f"Final risk score: {decision.risk_score:.2f}; verdict: {verdict}.")
    return " ".join(parts)


def save_decision(decision) -> tuple[DecisionLog, ApprovalRequest | None]:
    """Persist a complete tool-call audit and create an approval request for REVIEW."""
    _ensure_db()
    db: Session = SessionLocal()
    try:
        call = decision.tool_call
        now = decision.decided_at
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        layer_results = [
            {
                "layer_name": layer.layer_name,
                "passed": layer.passed,
                "risk_contribution": layer.risk_contribution,
                "reason": layer.reason,
            }
            for layer in decision.triggered_by
        ]
        entry = DecisionLog(
            session_id=call.session_id,
            tool_name=call.tool_name,
            agent_role=call.agent_role.value,
            arguments=call.arguments,
            retrieved_content=call.retrieved_content,
            verdict=decision.verdict.value,
            risk_score=decision.risk_score,
            reason=decision.reason,
            explanation=_decision_explanation(decision),
            layer_results=layer_results,
            timestamp=now,
            execution_status=(
                "PENDING_APPROVAL" if decision.verdict.value == "REVIEW"
                else "BLOCKED" if decision.verdict.value == "BLOCK"
                else "PENDING_EXECUTION"
            ),
        )
        db.add(entry)
        db.flush()

        approval = None
        if decision.verdict.value == "REVIEW":
            required = approval_count_required(call.tool_name, call.arguments)
            expiry_minutes = max(1, int(os.getenv("AGENTGUARD_APPROVAL_EXPIRY_MINUTES", "30")))
            approval = ApprovalRequest(
                decision_id=entry.id,
                session_id=call.session_id,
                tool_name=call.tool_name,
                agent_role=call.agent_role.value,
                arguments=call.arguments,
                retrieved_content=call.retrieved_content,
                status="PENDING",
                required_approvals=required,
                created_at=now,
                expires_at=now + timedelta(minutes=expiry_minutes),
            )
            db.add(approval)
            db.flush()
            entry.approval_id = approval.id
        db.commit()
        db.refresh(entry)
        if approval is not None:
            db.refresh(approval)
        return entry, approval
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def get_recent_decisions(limit: int = 20):
    _ensure_db()
    db: Session = SessionLocal()
    try:
        return db.query(DecisionLog).order_by(DecisionLog.timestamp.desc()).limit(max(1, min(limit, 500))).all()
    finally:
        db.close()


def get_mule_watchlist(limit: int = 100):
    """Heuristic watchlist from flagged transfers; these are leads, not determinations."""
    _ensure_db()
    db: Session = SessionLocal()
    try:
        rows = (
            db.query(DecisionLog)
            .filter(
                DecisionLog.tool_name == "transfer_funds",
                DecisionLog.verdict.in_(["REVIEW", "BLOCK"]),
            )
            .order_by(DecisionLog.timestamp.desc())
            .limit(max(1, min(limit * 20, 2000)))
            .all()
        )
        accounts: dict[str, dict[str, Any]] = {}
        for row in rows:
            destination = (row.arguments or {}).get("to_account")
            if not destination:
                continue
            item = accounts.setdefault(str(destination), {
                "account_id": str(destination),
                "flagged_transfer_count": 0,
                "max_risk_score": 0.0,
                "last_flagged_at": row.timestamp.isoformat(),
                "latest_verdict": row.verdict,
                "latest_session_id": row.session_id,
                "incident_ids": [],
                "reasons": [],
            })
            item["flagged_transfer_count"] += 1
            item["max_risk_score"] = max(item["max_risk_score"], row.risk_score or 0.0)
            if len(item["incident_ids"]) < 5:
                item["incident_ids"].append(row.id)
            if row.reason and row.reason not in item["reasons"] and len(item["reasons"]) < 3:
                item["reasons"].append(row.reason)

        watchlist = []
        for item in accounts.values():
            repeat_signal = min(item["flagged_transfer_count"] - 1, 4) * 7.5
            item["watch_score"] = round(min(100.0, item["max_risk_score"] * 70 + repeat_signal), 1)
            watchlist.append(item)
        return sorted(watchlist, key=lambda item: (item["watch_score"], item["flagged_transfer_count"]), reverse=True)[:limit]
    finally:
        db.close()


def get_decision(decision_id: int):
    _ensure_db()
    db: Session = SessionLocal()
    try:
        return db.get(DecisionLog, decision_id)
    finally:
        db.close()


def mark_decision_execution(decision_id: int, status: str, result: Any = None) -> None:
    _ensure_db()
    db: Session = SessionLocal()
    try:
        entry = db.get(DecisionLog, decision_id, with_for_update=True)
        if entry is None:
            raise LookupError(f"decision {decision_id} not found")
        entry.execution_status = status
        entry.execution_result = result
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def start_session(session_id: str, role: str, customer_account_id: str):
    _ensure_db()
    db: Session = SessionLocal()
    try:
        ctx = db.get(AgentSession, session_id, with_for_update=True)
        now = _utcnow()
        if ctx is None:
            ctx = AgentSession(
                session_id=session_id, role=role, customer_account_id=customer_account_id,
                created_at=now, updated_at=now,
            )
            db.add(ctx)
        elif ctx.ended_at is not None:
            raise ValueError("session has ended and cannot be resumed")
        elif ctx.role != role or ctx.customer_account_id != customer_account_id:
            raise ValueError("session identity is already bound and cannot be changed")
        else:
            ctx.updated_at = now
        db.commit()
        db.refresh(ctx)
        return ctx
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def get_session(session_id: str):
    _ensure_db()
    db: Session = SessionLocal()
    try:
        ctx = db.get(AgentSession, session_id)
        return None if ctx is None or ctx.ended_at is not None else ctx
    finally:
        db.close()


def set_last_retrieved_content(session_id: str, content: str | None) -> None:
    _ensure_db()
    db: Session = SessionLocal()
    try:
        ctx = db.get(AgentSession, session_id, with_for_update=True)
        if ctx is None:
            raise LookupError(f"unknown session_id '{session_id}'")
        ctx.last_retrieved_content = content
        ctx.updated_at = _utcnow()
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def end_session(session_id: str) -> None:
    _ensure_db()
    db: Session = SessionLocal()
    try:
        ctx = db.get(AgentSession, session_id, with_for_update=True)
        if ctx is not None and ctx.ended_at is None:
            ctx.ended_at = _utcnow()
            ctx.updated_at = ctx.ended_at
            db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def append_session_tool_call(tool_call) -> list:
    """Persist a call and return its durable prior-call history, oldest first."""
    _ensure_db()
    from backend.security.schemas import Role, ToolCall

    db: Session = SessionLocal()
    try:
        # Serialize tool-call ordering for a live session across API workers.
        db.query(AgentSession).filter_by(session_id=tool_call.session_id).with_for_update().one_or_none()
        prior_rows = (
            db.query(SessionToolCall).filter_by(session_id=tool_call.session_id)
            .order_by(SessionToolCall.id.asc()).all()
        )
        called_at = tool_call.timestamp
        if called_at.tzinfo is None:
            called_at = called_at.replace(tzinfo=timezone.utc)
        db.add(SessionToolCall(
            session_id=tool_call.session_id,
            agent_role=tool_call.agent_role.value,
            tool_name=tool_call.tool_name,
            arguments=tool_call.arguments,
            retrieved_content=tool_call.retrieved_content,
            called_at=called_at,
        ))
        db.commit()
        return [ToolCall(
            session_id=row.session_id,
            agent_role=Role(row.agent_role),
            tool_name=row.tool_name,
            arguments=row.arguments,
            retrieved_content=row.retrieved_content,
            timestamp=row.called_at,
        ) for row in prior_rows]
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def get_last_retrieved_content(session_id: str) -> str | None:
    ctx = get_session(session_id)
    return ctx.last_retrieved_content if ctx else None


def list_pending_approvals(limit: int = 100):
    _ensure_db()
    db: Session = SessionLocal()
    try:
        now = _utcnow()
        expired_ids = [row.id for row in db.query(ApprovalRequest).filter(
            ApprovalRequest.status == "PENDING", ApprovalRequest.expires_at <= now
        ).all()]
        if expired_ids:
            db.query(ApprovalRequest).filter(ApprovalRequest.id.in_(expired_ids)).update(
                {"status": "EXPIRED", "outcome": "EXPIRED", "decided_at": now},
                synchronize_session=False,
            )
            db.query(DecisionLog).filter(DecisionLog.approval_id.in_(expired_ids)).update(
                {"execution_status": "EXPIRED"}, synchronize_session=False
            )
            db.commit()
        return db.query(ApprovalRequest).filter_by(status="PENDING").order_by(ApprovalRequest.created_at.asc()).limit(max(1, min(limit, 500))).all()
    finally:
        db.close()


def decide_approval(approval_id: int, approver_identity: str, outcome: str, comments: str | None):
    """Record one distinct approver action and transition the request atomically."""
    from sqlalchemy.exc import IntegrityError

    _ensure_db()

    outcome = outcome.upper()
    if outcome not in {"APPROVE", "REJECT"}:
        raise ValueError("outcome must be APPROVE or REJECT")
    if not approver_identity.strip():
        raise ValueError("approver_identity is required")

    db: Session = SessionLocal()
    try:
        approval = db.query(ApprovalRequest).filter_by(id=approval_id).with_for_update().one_or_none()
        if approval is None:
            raise LookupError("approval request not found")
        now = _utcnow()
        expires_at = approval.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if approval.status != "PENDING":
            raise ValueError(f"approval request is already {approval.status.lower()}")
        if now >= expires_at:
            approval.status = "EXPIRED"
            approval.outcome = "EXPIRED"
            approval.decided_at = now
            db.query(DecisionLog).filter_by(id=approval.decision_id).update({"execution_status": "EXPIRED"})
            db.commit()
            return approval, False

        action = ApprovalAction(
            approval_id=approval.id,
            approver_identity=approver_identity.strip(),
            outcome=outcome,
            comments=comments,
            decided_at=now,
        )
        db.add(action)
        db.flush()
        approval.comments = "\n".join(filter(None, [approval.comments, f"{approver_identity.strip()}: {comments or ''}" ])) or None
        if outcome == "REJECT":
            approval.status = "REJECTED"
            approval.outcome = "REJECTED"
            approval.decided_at = now
            db.query(DecisionLog).filter_by(id=approval.decision_id).update({"execution_status": "REJECTED"})
        else:
            approved_count = db.query(ApprovalAction).filter_by(approval_id=approval.id, outcome="APPROVE").count()
            if approved_count >= approval.required_approvals:
                approval.status = "APPROVED"
                approval.outcome = "APPROVED"
                approval.decided_at = now
        db.commit()
        db.refresh(approval)
        return approval, approval.status == "APPROVED"
    except IntegrityError as exc:
        db.rollback()
        raise ValueError("this identity has already submitted an approval decision") from exc
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def get_approval(approval_id: int):
    _ensure_db()
    db: Session = SessionLocal()
    try:
        approval = db.query(ApprovalRequest).filter_by(id=approval_id).with_for_update().one_or_none()
        if approval is None:
            return None, []
        expires_at = approval.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if approval.status == "PENDING" and _utcnow() >= expires_at:
            approval.status = "EXPIRED"
            approval.outcome = "EXPIRED"
            approval.decided_at = _utcnow()
            db.query(DecisionLog).filter_by(id=approval.decision_id).update({"execution_status": "EXPIRED"})
            db.commit()
            db.refresh(approval)
        actions = db.query(ApprovalAction).filter_by(approval_id=approval_id).order_by(ApprovalAction.decided_at.asc()).all()
        return approval, actions
    finally:
        db.close()
