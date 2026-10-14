from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from backend.security.schemas import Role
from backend.api.db import (
    end_session as _end_session,
    get_session as _get_session,
    start_session as _start_session,
)


@dataclass
class AgentSessionContext:
    session_id: str
    role: Role
    customer_account_id: str
    created_at: datetime


def start_session(session_id: str, role: Role, customer_account_id: str) -> AgentSessionContext:
    row = _start_session(session_id, role.value, customer_account_id)
    created_at = row.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return AgentSessionContext(session_id, role, customer_account_id, created_at)


def get_session(session_id: str) -> Optional[AgentSessionContext]:
    row = _get_session(session_id)
    if row is None:
        return None
    created_at = row.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return AgentSessionContext(row.session_id, Role(row.role), row.customer_account_id, created_at)


def end_session(session_id: str) -> None:
    # Mark the session closed while retaining its history for auditability.
    _end_session(session_id)
