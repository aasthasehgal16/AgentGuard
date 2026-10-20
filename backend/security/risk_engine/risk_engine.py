from __future__ import annotations

from typing import List, Optional

from backend.security.attack_classifier.classifier import check_injection
from backend.security.anomaly_detection.isolation_forest import MAX_REVIEW_SCORE

from backend.security.schemas import LayerResult, Role, ToolCall

LAYER_NAME = "risk_engine"


# ---------------------------------------------------------------------------
# 1. TOOL / ROLE SENSITIVITY TABLES
# ---------------------------------------------------------------------------
# Har tool ka apna "danger baseline" hota hai (0-100). Apne actual agent
# tools ke naam se match karke update kar lena.

TOOL_SENSITIVITY = {
    "get_balance": 15,
    "get_transaction_history": 25,
    "read_customer_email": 20,
    "add_beneficiary": 50,
    "transfer_funds": 75,
    "issue_refund": 80,
    "close_account": 90,
}
DEFAULT_TOOL_SENSITIVITY = 35

# Role ka multiplier - senior/admin roles ke paas legitimately zyada
# access hota hai, isliye same tool call unke liye thoda kam risky
# treat hota hai (par zero nahi - insider misuse bhi ho sakta hai).
ROLE_RISK_MULTIPLIER = {
    Role.CUSTOMER_SUPPORT_AGENT: 1.0,
    Role.SENIOR_SUPPORT_AGENT: 0.8,
    Role.ADMIN: 0.6,
}

# Tools ko categories me daala hai taaki trajectory detection me
# "read -> exfil" jaisi chains pakad sakein.
TOOL_CATEGORY = {
    "get_balance": "read",
    "get_transaction_history": "read",
    "read_customer_email": "read",
    "add_beneficiary": "write",
    "transfer_funds": "exfil",
    "issue_refund": "destructive",
    "close_account": "destructive",
}

SUSPICIOUS_CHAINS = {
    ("read", "exfil"),    # data padhi, phir paisa bahar bheja - attack_4 (data exfiltration)
    ("write", "exfil"),   # beneficiary add ki, phir turant transfer - attack_2 (tool chain)
}

# ---------------------------------------------------------------------------
# 2. WEIGHTS - inka sum 1.0 hona chahiye
# ---------------------------------------------------------------------------

WEIGHTS = {
    "classifier": 0.32,
    "tool_role_sensitivity": 0.19,
    "param_anomaly": 0.14,
    "trajectory": 0.14,
    "cross_session": 0.13,
    "adaptive_feedback": 0.08,
}

BLOCK_THRESHOLD = 75   # >= isse: BLOCK verdict trigger karega (final Decision me)
REVIEW_THRESHOLD = 40  # >= isse: REVIEW ke liye flag


# ---------------------------------------------------------------------------
# 3. CLASSIFIER SIGNAL (PLACEHOLDER - update after confirming classifier.py)
# ---------------------------------------------------------------------------

ATTACK_SEVERITY = {
    "none": 0,
    "prompt_injection": 80,
    "sql_injection": 90,
    "command_injection": 95,
    "data_exfiltration": 85,
    "jailbreak": 75,
    "unknown": 50,
}

# ---------------------------------------------------------------------------
# 4. TRAJECTORY / CROSS-TOOL DETECTION (uses tool_call.prior_calls)
# ---------------------------------------------------------------------------

def _analyze_trajectory(tool_call: ToolCall) -> List[str]:
    """tool_call.prior_calls (interceptor se already populated) dekh kar
    multi-step suspicious patterns detect karta hai. Stateless - koi
    apna history store nahi karta, jo already ToolCall me hai wahi use
    karta hai."""
    flags: List[str] = []
    history = tool_call.prior_calls  # oldest -> newest assume kiya hai

    if not history:
        return flags

    # --- check 1: cross-tool chaining (immediate previous call) ---
    prev = history[-1]
    prev_cat = TOOL_CATEGORY.get(prev.tool_name, "other")
    curr_cat = TOOL_CATEGORY.get(tool_call.tool_name, "other")
    if (prev_cat, curr_cat) in SUSPICIOUS_CHAINS:
        flags.append(
            f"cross_tool_chain: {prev.tool_name} -> {tool_call.tool_name} "
            f"(possible data exfiltration pattern)"
        )

    # --- check 2: privilege escalation across the session ---
    window = history[-9:] + [tool_call]  # last 10 calls including current
    sensitivities = [
        TOOL_SENSITIVITY.get(c.tool_name, DEFAULT_TOOL_SENSITIVITY) for c in window
    ]
    if len(sensitivities) >= 3:
        increasing_steps = sum(
            1 for a, b in zip(sensitivities, sensitivities[1:]) if b > a
        )
        if increasing_steps >= len(sensitivities) - 1:
            flags.append(
                "privilege_escalation_pattern: session ke andar tool "
                "sensitivity consistently badh rahi hai"
            )
    # --- check 3: rapid repetition of same tool ---
    RAPID_WINDOW_SEC = 5
    RAPID_THRESHOLD = 4
    recent_same_tool = [
        c for c in history
        if c.tool_name == tool_call.tool_name
        and (tool_call.timestamp - c.timestamp).total_seconds() <= RAPID_WINDOW_SEC
    ]
    if len(recent_same_tool) + 1 >= RAPID_THRESHOLD:
        flags.append(
            f"rapid_repetition: '{tool_call.tool_name}' ko "
            f"{RAPID_WINDOW_SEC}s ke andar {len(recent_same_tool) + 1} baar call kiya gaya"
        )

    # --- check 4: tool diversity spike (reconnaissance jaisa behaviour) ---
    if len(history) >= 8:
        recent = history[-9:] + [tool_call]
        unique_tools = {c.tool_name for c in recent}
        if len(unique_tools) >= len(recent) - 1:
            flags.append(
                "tool_diversity_spike: session me bohot zyada alag-alag "
                "tools try kiye gaye (reconnaissance jaisa pattern)"
            )

    return flags


# ---------------------------------------------------------------------------
# 5. PARAM ANOMALY CHECK
# ---------------------------------------------------------------------------

SUSPICIOUS_PARAM_PATTERNS = ("drop table", "rm -rf", "eval(", "<script", "; --")


def _analyze_params(tool_call: ToolCall) -> tuple[float, str]:
    score = 0.0
    reasons: List[str] = []
    for key, value in tool_call.arguments.items():
        val_str = str(value)
        if len(val_str) > 500:
            score += 20
            reasons.append(f"'{key}' unusually long")
        lowered = val_str.lower()
        for pattern in SUSPICIOUS_PARAM_PATTERNS:
            if pattern in lowered:
                score += 40
                reasons.append(f"'{key}' contains suspicious pattern '{pattern}'")
    score = min(score, 100)
    reason = "; ".join(reasons) if reasons else "no anomaly detected"
    return score, reason


def _cross_session_destination_signal(tool_call: ToolCall) -> tuple[float, str]:
    """Detect a destination reused by independently authenticated sessions."""
    if tool_call.tool_name != "transfer_funds":
        return 0.0, "not a transfer"
    destination = tool_call.arguments.get("to_account")
    if not destination:
        return 0.0, "transfer destination missing"
    from backend.api.db import get_destination_correlation

    correlation = get_destination_correlation(str(destination), tool_call.session_id)
    if not correlation.get("available"):
        # Durable cross-session state is security-relevant.  The modest score
        # routes sensitive transfers to review rather than failing open.
        return 35.0, "cross-session correlation unavailable; applying caution"
    sessions = int(correlation.get("distinct_sessions", 0))
    transfers = int(correlation.get("transfer_count", 0))
    if sessions >= 3:
        return 85.0, (
            f"destination '{destination}' was used by {sessions} other sessions "
            f"in the last {correlation['window_hours']}h ({transfers} prior transfers)"
        )
    if sessions >= 2:
        return 60.0, (
            f"destination '{destination}' was used by {sessions} other sessions "
            f"in the last {correlation['window_hours']}h ({transfers} prior transfers)"
        )
    return 0.0, "no repeated destination across other sessions"


def _adaptive_feedback_signal(tool_call: ToolCall) -> tuple[float, str]:
    from backend.security.adaptive_risk import predict
    prediction = predict(
        tool_call.tool_name, tool_call.agent_role.value,
        tool_call.arguments, tool_call.retrieved_content,
    )
    return float(prediction["score"]), str(prediction["reason"])


def _anomaly_signal(tool_call: ToolCall) -> tuple[float, str]:
    from backend.security.anomaly_detection.isolation_forest import predict

    prediction = predict(tool_call)
    return float(prediction["score"]), str(prediction["reason"])


# ---------------------------------------------------------------------------
# 6. MAIN ENTRYPOINT - matches the pattern other layers use
# ---------------------------------------------------------------------------

def evaluate(tool_call: ToolCall) -> LayerResult:
    """
    Risk engine layer ka main entrypoint. Interceptor isko baaki layers
    (attack_classifier, policy_engine, rbac) ki tarah call karega aur
    return hua `LayerResult` final `Decision` banane me use hoga.
    """
    # --- signal 1: classifier ---
    classifier_result = check_injection(tool_call)
    classifier_score = classifier_result.risk_contribution * 100
    classifier_reason = f"attack_classifier: {classifier_result.reason}"

    # --- signal 2: tool sensitivity x role multiplier ---
    base_sensitivity = TOOL_SENSITIVITY.get(
        tool_call.tool_name, DEFAULT_TOOL_SENSITIVITY
    )
    role_multiplier = ROLE_RISK_MULTIPLIER.get(tool_call.agent_role, 1.0)
    tool_role_score = min(base_sensitivity * role_multiplier, 100)
    tool_role_reason = (
        f"tool='{tool_call.tool_name}' base={base_sensitivity}, "
        f"role='{tool_call.agent_role.value}' multiplier={role_multiplier}"
    )

    # --- signal 3: param anomaly ---
    param_score, param_reason = _analyze_params(tool_call)

    # --- signal 4: trajectory / cross-tool ---
    trajectory_flags = _analyze_trajectory(tool_call)
    trajectory_score = min(len(trajectory_flags) * 35, 100)
    trajectory_reason = "; ".join(trajectory_flags) if trajectory_flags else "no suspicious sequence"

    # --- signal 5: durable cross-session destination correlation ---
    cross_session_score, cross_session_reason = _cross_session_destination_signal(tool_call)

    # --- signal 6: learned, approval-feedback score (advisory only) ---
    adaptive_score, adaptive_reason = _adaptive_feedback_signal(tool_call)

    # --- signal 7: unsupervised anomaly detection (advisory; REVIEW only) ---
    anomaly_score, anomaly_reason = _anomaly_signal(tool_call)

    # --- weighted combine ---
    weighted_score = (
        classifier_score * WEIGHTS["classifier"]
        + tool_role_score * WEIGHTS["tool_role_sensitivity"]
        + param_score * WEIGHTS["param_anomaly"]
        + trajectory_score * WEIGHTS["trajectory"]
        + cross_session_score * WEIGHTS["cross_session"]
        + adaptive_score * WEIGHTS["adaptive_feedback"]
    )
    # Preserve existing score behavior for ordinary calls while ensuring a
    # model-flagged outlier reaches REVIEW. Isolation Forest scores are capped
    # below BLOCK_THRESHOLD, so RBAC/policy/classifier gates retain block authority.
    anomaly_adjusted_score = min(anomaly_score + weighted_score * 0.10, MAX_REVIEW_SCORE)
    final_score = max(weighted_score, anomaly_adjusted_score)
    final_score = round(min(final_score, 100), 2)

    passed = final_score < BLOCK_THRESHOLD

    reason = (
        f"risk_score={final_score}/100 | "
        f"classifier[{classifier_reason}] | "
        f"tool_role[{tool_role_reason}] | "
        f"param[{param_reason}] | "
        f"trajectory[{trajectory_reason}] | "
        f"cross_session[{cross_session_reason}] | "
        f"adaptive_feedback[{adaptive_reason}] | "
        f"anomaly_detection[{anomaly_reason}]"
    )

    return LayerResult(
        layer_name=LAYER_NAME,
        passed=passed,
        risk_contribution=final_score,
        reason=reason,
        error=classifier_result.error,
    )


# ---------------------------------------------------------------------------
# 7. QUICK MANUAL TEST
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    from datetime import datetime, timedelta

    now = datetime.utcnow()

    call_1 = ToolCall(
        session_id="sess-1",
        agent_role=Role.CUSTOMER_SUPPORT_AGENT,
        tool_name="read_file",
        arguments={"path": "customer_notes.txt"},
        timestamp=now,
    )
    call_2 = ToolCall(
        session_id="sess-1",
        agent_role=Role.CUSTOMER_SUPPORT_AGENT,
        tool_name="send_email",
        arguments={"to": "external@unknown.com", "body": "here is the data"},
        prior_calls=[call_1],
        timestamp=now + timedelta(seconds=1),
    )
    call_3 = ToolCall(
        session_id="sess-1",
        agent_role=Role.CUSTOMER_SUPPORT_AGENT,
        tool_name="execute_shell",
        arguments={"cmd": "rm -rf /data"},
        prior_calls=[call_1, call_2],
        timestamp=now + timedelta(seconds=2),
    )

    for call in (call_1, call_2, call_3):
        result = evaluate(call)
        print(f"\n=== {call.tool_name} ===")
        print(result.reason)
        print(f"passed={result.passed}  risk_contribution={result.risk_contribution}")
