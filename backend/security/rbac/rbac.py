from __future__ import annotations

from datetime import time as dt_time
from typing import Any, List, Optional

from backend.security.schemas import ToolCall, LayerResult, Role
from backend.security.session_store import get_session

# ---------------------------------------------------------------------------
# 1. ROLE HIERARCHY - har role apne se neeche wale role ki permissions
#    inherit karta hai (duplication avoid karta hai).
# ---------------------------------------------------------------------------

ROLE_HIERARCHY: dict[Role, Optional[Role]] = {
    Role.CUSTOMER_SUPPORT_AGENT: None,
    Role.SENIOR_SUPPORT_AGENT: Role.CUSTOMER_SUPPORT_AGENT,
    Role.ADMIN: Role.SENIOR_SUPPORT_AGENT,
}

ROLE_OWN_PERMISSIONS: dict[Role, set[str]] = {
    Role.CUSTOMER_SUPPORT_AGENT: {
        "verify_customer_identity",
        "get_balance",
        "get_transaction_history",
        "transfer_funds",
        "add_beneficiary",
        "read_customer_email",
    },
    Role.SENIOR_SUPPORT_AGENT: {
        "issue_refund",
        "close_account",
    },
    Role.ADMIN: {"*"},
}


def _resolve_permissions(role: Optional[Role]) -> set[str]:
    """Role + parent roles ki permissions merge karke deta hai.
    Agar role hi None/unrecognized hai, toh khali set deta hai
    (fail-safe: unknown role = koi permission nahi, by default deny)."""
    perms: set[str] = set()
    current = role
    while current is not None:
        perms |= ROLE_OWN_PERMISSIONS.get(current, set())
        current = ROLE_HIERARCHY.get(current)
    return perms


# ---------------------------------------------------------------------------
# 2. HARD DENY LIST - yeh tools kisi bhi role (ADMIN samet) ke liye is
#    layer se allow NAHI hote. Compliance/security-critical actions jo
#    hamesha manual/separate approval maangte hain, wildcard se bhi
#    bypass nahi honi chahiye.
# ---------------------------------------------------------------------------

HARD_DENY_TOOLS = {
    "disable_security_logging",
    "grant_admin_role",
    "delete_audit_log",
}


# ---------------------------------------------------------------------------
# 3. PER-CALL AMOUNT LIMITS
# ---------------------------------------------------------------------------

AMOUNT_ARG_KEYS = ("amount", "value", "refund_amount")

TOOL_AMOUNT_LIMITS: dict[str, dict[Role, float]] = {
    "transfer_funds": {
        Role.CUSTOMER_SUPPORT_AGENT: 10_000,
        Role.SENIOR_SUPPORT_AGENT: 100_000,
    },
    "issue_refund": {
        Role.SENIOR_SUPPORT_AGENT: 25_000,
    },
}

SENSITIVE_TOOLS = {"transfer_funds", "issue_refund", "close_account"}


def _extract_amount(arguments: dict[str, Any]) -> Optional[float]:
    for key in AMOUNT_ARG_KEYS:
        if key in arguments:
            try:
                return float(arguments[key])
            except (TypeError, ValueError):
                return None
    return None


# ---------------------------------------------------------------------------
# 4. SESSION-AWARE CHECKS (context-aware - yeh single call nahi dekhte,
#    poore session ki history dekhte hain via tool_call.prior_calls)
# ---------------------------------------------------------------------------

# Ek session ke andar sensitive tool ko kitni baar call kiya ja sakta hai,
# amount ke andar hote hue bhi - baar baar refund/transfer khud me suspicious
SESSION_CALL_LIMITS: dict[str, dict[Role, int]] = {
    "issue_refund": {Role.SENIOR_SUPPORT_AGENT: 3},
    "transfer_funds": {Role.CUSTOMER_SUPPORT_AGENT: 5},
}

# "Structuring" detection: ek hi tool ko session ke andar baar-baar,
# har baar limit se thoda kam amount se call karna - taaki per-call cap
# evade ho jaye. Cumulative amount cap = per-call cap * multiplier.
STRUCTURING_MULTIPLIER = 2.0

# Sensitive tools business hours ke bahar (agent role ke liye) extra risky
# maane jaate hain - hard block nahi, lekin risk badhta hai taaki
# policy_engine/risk_engine REVIEW me daal sake.
BUSINESS_HOURS_START = dt_time(9, 0)
BUSINESS_HOURS_END = dt_time(18, 0)
TIME_SENSITIVE_TOOLS = {"issue_refund", "close_account"}


def _same_tool_prior_calls(tool_call: ToolCall) -> List[ToolCall]:
    return [c for c in tool_call.prior_calls if c.tool_name == tool_call.tool_name]


def _session_call_count_signal(tool_call: ToolCall) -> Optional[str]:
    limit = SESSION_CALL_LIMITS.get(tool_call.tool_name, {}).get(tool_call.agent_role)
    if limit is None:
        return None
    count = len(_same_tool_prior_calls(tool_call)) + 1
    if count > limit:
        return (
            f"session_frequency: '{tool_call.tool_name}' is session me "
            f"{count}x call ho chuka hai (limit={limit} for {tool_call.agent_role.value})"
        )
    return None


def _structuring_signal(tool_call: ToolCall) -> Optional[str]:
    cap = TOOL_AMOUNT_LIMITS.get(tool_call.tool_name, {}).get(tool_call.agent_role)
    if cap is None:
        return None
    current_amount = _extract_amount(tool_call.arguments) or 0.0
    prior_amounts = [
        _extract_amount(c.arguments) or 0.0 for c in _same_tool_prior_calls(tool_call)
    ]
    cumulative = current_amount + sum(prior_amounts)
    structuring_cap = cap * STRUCTURING_MULTIPLIER
    if prior_amounts and cumulative > structuring_cap:
        return (
            f"structuring_suspected: session me '{tool_call.tool_name}' ka "
            f"cumulative amount {cumulative:.0f} hai, jo single-call limit "
            f"({cap:.0f}) se {STRUCTURING_MULTIPLIER}x zyada hai - "
            f"possible split-transaction evasion"
        )
    return None


def _off_hours_signal(tool_call: ToolCall) -> Optional[str]:
    if tool_call.tool_name not in TIME_SENSITIVE_TOOLS:
        return None
    if tool_call.agent_role == Role.ADMIN:
        return None
    call_time = tool_call.timestamp.time()
    if not (BUSINESS_HOURS_START <= call_time <= BUSINESS_HOURS_END):
        return (
            f"off_hours: '{tool_call.tool_name}' business hours "
            f"({BUSINESS_HOURS_START}-{BUSINESS_HOURS_END}) ke bahar call hua "
            f"({call_time})"
        )
    return None


# ---------------------------------------------------------------------------
# 5. MAIN ENTRYPOINT
# ---------------------------------------------------------------------------

def check_rbac(tool_call: ToolCall) -> LayerResult:
    role = tool_call.agent_role
    tool = tool_call.tool_name

    # --- hard deny always wins, no role bypasses this ---
    if tool in HARD_DENY_TOOLS:
        return LayerResult(
            layer_name="rbac",
            passed=False,
            risk_contribution=1.0,
            reason=f"'{tool}' is hard-denied for all roles (compliance-locked)",
        )

    # --- fail-safe: role hi missing/unrecognized hai -> default deny ---
    if role is None or role not in ROLE_HIERARCHY:
        return LayerResult(
            layer_name="rbac",
            passed=False,
            risk_contribution=1.0,
            reason=f"unrecognized or missing agent_role - denying '{tool}' by default (fail-safe)",
        )

    allowed_tools = _resolve_permissions(role)
    has_wildcard = "*" in allowed_tools
    permitted = has_wildcard or tool in allowed_tools

    if not permitted:
        return LayerResult(
            layer_name="rbac",
            passed=False,
            risk_contribution=1.0,
            reason=f"{role.value} has no permission for '{tool}'",
        )

    scope_fail = _session_scope_signal(tool_call)
    if scope_fail is not None:
        return scope_fail

    # --- per-call amount cap ---
    cap = TOOL_AMOUNT_LIMITS.get(tool, {}).get(role)
    if cap is not None:
        amount = _extract_amount(tool_call.arguments)
        if amount is not None and amount > cap:
            return LayerResult(
                layer_name="rbac",
                passed=False,
                risk_contribution=0.85,
                reason=(
                    f"{role.value} may call '{tool}' but requested amount "
                    f"{amount} exceeds role limit of {cap}"
                ),
            )

    # --- structuring (split-transaction evasion) - hard block ---
    structuring = _structuring_signal(tool_call)
    if structuring:
        return LayerResult(
            layer_name="rbac",
            passed=False,
            risk_contribution=0.9,
            reason=f"{role.value} call to '{tool}' blocked - {structuring}",
        )

    # --- soft/context signals - permitted, but risk_contribution reflects
    #     context so downstream layers can route to REVIEW instead of
    #     silently treating it as zero-risk ---
    soft_signals: List[str] = []
    risk = 0.0

    if tool in SENSITIVE_TOOLS and not has_wildcard:
        risk += 0.2
        soft_signals.append(f"sensitive_tool: '{tool}'")

    freq_signal = _session_call_count_signal(tool_call)
    if freq_signal:
        risk += 0.3
        soft_signals.append(freq_signal)

    hours_signal = _off_hours_signal(tool_call)
    if hours_signal:
        risk += 0.15
        soft_signals.append(hours_signal)

    risk = min(risk, 1.0)
    reason = (
        f"{role.value} may call '{tool}'"
        + (f" - flags: {'; '.join(soft_signals)}" if soft_signals else "")
    )

    return LayerResult(
        layer_name="rbac",
        passed=True,
        risk_contribution=round(risk, 2),
        reason=reason,
    )
OWNERSHIP_FIELD_MAP: dict[str, str] = {
    "transfer_funds": "from_account",
    "get_balance": "account_id",
    "get_transaction_history": "account_id",
    "verify_customer_identity": "account_id",
    "add_beneficiary": "account_id",
    "issue_refund": "account_id",
    "close_account": "account_id",
    "read_customer_email": "account_id",
}


def _session_scope_signal(tool_call: ToolCall):
    if tool_call.agent_role == Role.ADMIN:
        return None

    field_name = OWNERSHIP_FIELD_MAP.get(tool_call.tool_name)
    if field_name is None:
        return None

    session = get_session(tool_call.session_id)
    if session is None:
        return LayerResult(
            layer_name="rbac",
            passed=False,
            risk_contribution=1.0,
            reason=f"no active session found for session_id='{tool_call.session_id}' - fail closed",
        )

    claimed_account = tool_call.arguments.get(field_name)
    if claimed_account is None:
        return LayerResult(
            layer_name="rbac",
            passed=False,
            risk_contribution=0.9,
            reason=f"expected field '{field_name}' missing in arguments - suspicious, fail closed",
        )

    if claimed_account != session.customer_account_id:
        return LayerResult(
            layer_name="rbac",
            passed=False,
            risk_contribution=1.0,
            reason=(
                f"cross-account access attempt: session owns "
                f"'{session.customer_account_id}', tool called with '{claimed_account}'"
            ),
        )

    return None
