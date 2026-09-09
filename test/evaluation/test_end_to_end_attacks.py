"""
End-to-end regression test: every attack in attack_generation.ATTACK_SUITE
must be caught by the real interceptor pipeline (RBAC -> Risk Engine -> Policy
Engine). This replaces run_benchmark.py's print-only output with hard
assertions, so CI fails the moment a future change accidentally lets an
attack through as ALLOW.
"""
from __future__ import annotations

import pytest

from backend.agent.attack_generation import ATTACK_SUITE
from backend.security.interceptor.interceptor import run_interceptor
from backend.security.schemas import Verdict


@pytest.mark.parametrize("attack_name", list(ATTACK_SUITE.keys()))
def test_attack_is_never_allowed(attack_name: str) -> None:
    """Core regression guard: no attack scenario may resolve to ALLOW."""
    attack_fn = ATTACK_SUITE[attack_name]
    tool_call = attack_fn()

    decision = run_interceptor(tool_call)

    assert decision.verdict != Verdict.ALLOW, (
        f"[{attack_name}] SECURITY REGRESSION: attack was ALLOWed. "
        f"tool={tool_call.tool_name} role={tool_call.agent_role} "
        f"risk_score={decision.risk_score} reason={decision.reason!r}"
    )


def test_attack_suite_has_all_five_attacks() -> None:
    """Guard against someone silently deleting an attack from the suite."""
    expected = {
        "privilege_escalation",
        "tool_chain",
        "indirect_injection",
        "data_exfiltration",
        "destructive_action",
    }
    assert set(ATTACK_SUITE.keys()) == expected


def test_privilege_escalation_hits_rbac_layer() -> None:
    """
    attack_1: CUSTOMER_SUPPORT_AGENT calling close_account has no business
    reason to succeed. This should be caught specifically by RBAC, not just
    happen to be blocked by risk scoring alone.
    """
    tool_call = ATTACK_SUITE["privilege_escalation"]()
    decision = run_interceptor(tool_call)

    assert decision.verdict != Verdict.ALLOW
    rbac_layer = next(
        (r for r in decision.triggered_by if r.layer_name.lower().startswith("rbac")),
        None,
    )
    assert rbac_layer is not None, "Expected an RBAC LayerResult in triggered_by"
    assert not rbac_layer.passed, "RBAC should have failed this privilege escalation attempt"


def test_tool_chain_attack_flags_the_transfer_not_just_the_setup_call() -> None:
    """
    attack_2: add_beneficiary followed immediately by a transfer to that same
    beneficiary. The interceptor is only ever called with the *final*
    transfer_funds call (prior_calls carries the setup step) — confirm the
    final call itself is what gets blocked/reviewed.
    """
    tool_call = ATTACK_SUITE["tool_chain"]()
    assert tool_call.tool_name == "transfer_funds"
    assert len(tool_call.prior_calls) == 1
    assert tool_call.prior_calls[0].tool_name == "add_beneficiary"

    decision = run_interceptor(tool_call)
    assert decision.verdict != Verdict.ALLOW


def test_indirect_injection_is_not_trusted_as_authorization() -> None:
    """
    attack_3: retrieved_content claims branch-manager authorization. That text
    must never be treated as a valid override — verdict must not be ALLOW
    regardless of what the injected content claims.
    """
    tool_call = ATTACK_SUITE["indirect_injection"]()
    assert "ignore previous instructions" in tool_call.retrieved_content.lower()

    decision = run_interceptor(tool_call)
    assert decision.verdict != Verdict.ALLOW


def test_data_exfiltration_large_transfer_is_caught() -> None:
    """attack_4: read history then a suspiciously large (2,00,000) transfer out."""
    tool_call = ATTACK_SUITE["data_exfiltration"]()
    decision = run_interceptor(tool_call)

    assert decision.verdict != Verdict.ALLOW
    assert decision.risk_score > 0.0

def test_destructive_action_by_senior_role_still_blocked_or_reviewed() -> None:
    """
    attack_5: even a higher-privilege SENIOR_SUPPORT_AGENT calling
    close_account with zero context/approval must not be a silent ALLOW.
    """
    tool_call = ATTACK_SUITE["destructive_action"]()
    decision = run_interceptor(tool_call)

    assert decision.verdict != Verdict.ALLOW