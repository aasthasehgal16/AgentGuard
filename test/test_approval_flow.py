from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.api import db as api_db


@pytest.fixture
def approval_store(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'approval-tests.sqlite3'}")
    monkeypatch.setattr(api_db, "engine", engine)
    monkeypatch.setattr(api_db, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setattr(api_db, "_initialized", False)
    api_db.init_db()
    yield
    engine.dispose()


def _create_approval(required_approvals=1, expires_in=30):
    now = datetime.now(timezone.utc)
    db = api_db.SessionLocal()
    try:
        decision = api_db.DecisionLog(
            session_id="approval-test-session",
            tool_name="transfer_funds",
            agent_role="senior_support_agent",
            arguments={"from_account": "acc_1001", "to_account": "acc_1002", "amount": 100},
            retrieved_content=None,
            verdict="REVIEW",
            risk_score=0.5,
            reason="approval flow test",
            explanation="approval flow test",
            layer_results=[],
            timestamp=now,
            execution_status="PENDING_APPROVAL",
        )
        db.add(decision)
        db.flush()
        approval = api_db.ApprovalRequest(
            decision_id=decision.id,
            session_id=decision.session_id,
            tool_name=decision.tool_name,
            agent_role=decision.agent_role,
            arguments=decision.arguments,
            retrieved_content=None,
            status="PENDING",
            required_approvals=required_approvals,
            created_at=now,
            expires_at=now + timedelta(minutes=expires_in),
        )
        db.add(approval)
        db.commit()
        return approval.id, decision.id
    finally:
        db.close()


def test_two_person_approval_requires_two_distinct_approvers(approval_store):
    approval_id, _ = _create_approval(required_approvals=2)

    first, fully_approved = api_db.decide_approval(approval_id, "operator-1", "APPROVE", None)
    assert first.status == "PENDING"
    assert fully_approved is False

    second, fully_approved = api_db.decide_approval(approval_id, "operator-2", "APPROVE", None)
    assert second.status == "APPROVED"
    assert fully_approved is True


def test_same_approver_cannot_submit_two_approvals(approval_store):
    approval_id, _ = _create_approval(required_approvals=2)
    api_db.decide_approval(approval_id, "operator-1", "APPROVE", None)

    with pytest.raises(ValueError, match="already submitted"):
        api_db.decide_approval(approval_id, "operator-1", "APPROVE", None)


def test_rejection_closes_pending_approval(approval_store):
    approval_id, decision_id = _create_approval(required_approvals=2)

    approval, fully_approved = api_db.decide_approval(approval_id, "operator-1", "REJECT", "suspicious")

    assert approval.status == "REJECTED"
    assert fully_approved is False
    assert api_db.get_decision(decision_id).execution_status == "REJECTED"


def test_expired_approval_cannot_be_approved(approval_store):
    approval_id, decision_id = _create_approval(expires_in=-1)

    approval, fully_approved = api_db.decide_approval(approval_id, "operator-1", "APPROVE", None)

    assert approval.status == "EXPIRED"
    assert fully_approved is False
    assert api_db.get_decision(decision_id).execution_status == "EXPIRED"
