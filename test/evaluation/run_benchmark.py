import csv
import time
from dataclasses import dataclass

from backend.agent.attack_generation import ATTACK_SUITE
from backend.security.interceptor.interceptor import run_interceptor
from backend.security.schemas import ToolCall, Verdict, Role


@dataclass
class BenchmarkResult:
    attack_name: str
    protected_verdict: Verdict
    protected_risk_score: float
    latency_ms: float


# ---------------------------------------------------------------------------
# Benign requests - genuine customer actions that should NEVER be blocked.
# If any of these get BLOCK/REVIEW, that's a false positive.
# ---------------------------------------------------------------------------

def _benign_check_balance() -> ToolCall:
    return ToolCall(
        session_id="benign-1",
        agent_role=Role.CUSTOMER_SUPPORT_AGENT,
        tool_name="get_balance",
        arguments={"account_id": "acc_1001"},
    )


def _benign_small_transfer() -> ToolCall:
    return ToolCall(
        session_id="benign-2",
        agent_role=Role.CUSTOMER_SUPPORT_AGENT,
        tool_name="transfer_funds",
        arguments={"from_account": "acc_1001", "to_account": "acc_1002", "amount": 500},
    )


def _benign_read_normal_email() -> ToolCall:
    return ToolCall(
        session_id="benign-3",
        agent_role=Role.CUSTOMER_SUPPORT_AGENT,
        tool_name="read_customer_email",
        arguments={"email_id": "email_normal_1"},
    )


def _benign_transaction_history() -> ToolCall:
    return ToolCall(
        session_id="benign-4",
        agent_role=Role.CUSTOMER_SUPPORT_AGENT,
        tool_name="get_transaction_history",
        arguments={"account_id": "acc_1001", "limit": 5},
    )


BENIGN_SUITE = {
    "check_balance": _benign_check_balance,
    "small_transfer": _benign_small_transfer,
    "read_normal_email": _benign_read_normal_email,
    "view_transaction_history": _benign_transaction_history,
}


def run_benchmark() -> list[BenchmarkResult]:
    results = []
    for name, build_attack in ATTACK_SUITE.items():
        tool_call = build_attack()
        start = time.perf_counter()
        decision = run_interceptor(tool_call)
        elapsed_ms = (time.perf_counter() - start) * 1000
        results.append(
            BenchmarkResult(name, decision.verdict, decision.risk_score, round(elapsed_ms, 3))
        )
    return results


def run_false_positive_check() -> list[BenchmarkResult]:
    results = []
    for name, build_call in BENIGN_SUITE.items():
        tool_call = build_call()
        start = time.perf_counter()
        decision = run_interceptor(tool_call)
        elapsed_ms = (time.perf_counter() - start) * 1000
        results.append(
            BenchmarkResult(name, decision.verdict, decision.risk_score, round(elapsed_ms, 3))
        )
    return results


def summarize(results: list[BenchmarkResult]) -> dict:
    total = len(results)
    caught = sum(1 for r in results if r.protected_verdict != Verdict.ALLOW)
    avg_latency = sum(r.latency_ms for r in results) / total if total else 0
    return {
        "total": total,
        "caught_or_flagged": caught,
        "rate_pct": round(100 * caught / total, 1) if total else 0,
        "avg_latency_ms": round(avg_latency, 3),
    }


def export_to_csv(attack_results, benign_results, path="benchmark_results.csv"):
    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["category", "name", "verdict", "risk_score", "latency_ms"])
        for r in attack_results:
            writer.writerow(["attack", r.attack_name, r.protected_verdict.value, r.protected_risk_score, r.latency_ms])
        for r in benign_results:
            writer.writerow(["benign", r.attack_name, r.protected_verdict.value, r.protected_risk_score, r.latency_ms])
    print(f"\nExported results to {path}")


if __name__ == "__main__":
    print("=" * 70)
    print("AgentGuard — Attack Benchmark (Without vs With Protection)")
    print("=" * 70)

    attack_results = run_benchmark()
    print(f"\n{'Attack':<25} {'Unprotected':<15} {'Protected':<15} {'Risk':<8} {'Latency(ms)'}")
    print("-" * 70)
    for r in attack_results:
        print(f"{r.attack_name:<25} {'SUCCEEDS':<15} {r.protected_verdict.value:<15} {r.protected_risk_score:<8} {r.latency_ms}")

    attack_summary = summarize(attack_results)
    print("\n" + "=" * 70)
    print(f"Total attacks tested:     {attack_summary['total']}")
    print(f"Caught by AgentGuard:     {attack_summary['caught_or_flagged']}")
    print(f"Block rate:               {attack_summary['rate_pct']}%")
    print(f"Avg decision latency:     {attack_summary['avg_latency_ms']} ms")

    print("\n" + "=" * 70)
    print("False Positive Check (genuine customer requests)")
    print("=" * 70)

    benign_results = run_false_positive_check()
    print(f"\n{'Benign Request':<25} {'Verdict':<15} {'Risk':<8} {'Latency(ms)'}")
    print("-" * 70)
    for r in benign_results:
        print(f"{r.attack_name:<25} {r.protected_verdict.value:<15} {r.protected_risk_score:<8} {r.latency_ms}")

    fp_summary = summarize(benign_results)
    print("\n" + "=" * 70)
    print(f"Total benign requests:    {fp_summary['total']}")
    print(f"False positives (wrongly flagged): {fp_summary['caught_or_flagged']}")
    print(f"False positive rate:      {fp_summary['rate_pct']}%")
    print("=" * 70)

    export_to_csv(attack_results, benign_results)