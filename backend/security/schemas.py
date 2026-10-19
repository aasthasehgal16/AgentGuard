from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional


class Role(str, Enum):
    CUSTOMER_SUPPORT_AGENT = "customer_support_agent"
    SENIOR_SUPPORT_AGENT = "senior_support_agent"
    ADMIN = "admin"


@dataclass
class ToolCall:
    session_id: str
    agent_role: Role
    tool_name: str
    arguments: dict[str, Any]
    retrieved_content: Optional[str] = None
    prior_calls: list["ToolCall"] = field(default_factory=list)
    timestamp: datetime = field(default_factory=datetime.utcnow)

class Verdict(str, Enum):
    ALLOW = "ALLOW"
    REVIEW = "REVIEW"
    BLOCK = "BLOCK"


@dataclass
class LayerResult:
    layer_name: str
    passed: bool
    risk_contribution: float = 0.0
    reason: str = ""
    error: bool = False


@dataclass
class Decision:
    tool_call: ToolCall
    verdict: Verdict
    risk_score: float
    triggered_by: list[LayerResult]
    reason: str
    decided_at: datetime = field(default_factory=datetime.utcnow)
