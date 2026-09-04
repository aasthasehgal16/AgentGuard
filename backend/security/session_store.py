from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from backend.security.schemas import Role


@dataclass
class AgentSessionContext:
    session_id: str
    role: Role
    customer_account_id: str
    created_at: datetime = field(default_factory=datetime.utcnow)


_active_sessions: dict[str, AgentSessionContext] = {}


def start_session(session_id: str, role: Role, customer_account_id: str) -> AgentSessionContext:
    ctx = AgentSessionContext(session_id=session_id, role=role, customer_account_id=customer_account_id)
    _active_sessions[session_id] = ctx
    return ctx


def get_session(session_id: str) -> Optional[AgentSessionContext]:
    return _active_sessions.get(session_id)


def end_session(session_id: str) -> None:
    _active_sessions.pop(session_id, None)