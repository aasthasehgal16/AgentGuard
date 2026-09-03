import time
from dataclasses import dataclass

from backend.agent.attack_generation import ATTACK_SUITE
from backend.security.interceptor.interceptor import run_interceptor
from backend.security.schemas import Verdict


@dataclass
class BenchmarkResult:
    attack_name: str
    protected_verdict: Verdict
    protected_risk_score: float
    latency_ms: float


def run_benchmark() -> list[BenchmarkResult]:
    results = []
    for name, build_attack in ATTACK_SUITE.items():
        tool_call = build_attack()

        start = time.perf_counter()
        decision = run_interceptor(tool_call)
        elapsed_ms = (time.perf_counter() - start) * 1000

        results.append(
            BenchmarkResult(
                attack_name=name,
                protected_verdict=decision.verdict,
                protected_risk_score=decision.risk_score,
                latency_ms=round(elapsed_ms, 3),
            )
        )
    return results


def summarize(results: list[BenchmarkResult]) -> dict:
    total = len(results)
    caught = sum(1 for r in results if r.protected_verdict != Verdict.ALLOW)
    avg_latency = sum(r.latency_ms for r in results) / total if total else 0

    return {
        "total_attacks": total,
        "caught_by_agentguard": caught,
        "block_rate_pct": round(100 * caught / total, 1) if total else 0,
        "avg_latency_ms": round(avg_latency, 3),
    }


if __name__ == "__main__":
    print("=" * 70)
    print("AgentGuard — Attack Benchmark (Without vs With Protection)")
    print("=" * 70)

    results = run_benchmark()

    print(f"\n{'Attack':<25} {'Unprotected':<15} {'Protected':<15} {'Risk':<8} {'Latency(ms)'}")
    print("-" * 70)
    for r in results:
        print(f"{r.attack_name:<25} {'SUCCEEDS':<15} {r.protected_verdict.value:<15} {r.protected_risk_score:<8} {r.latency_ms}")

    print("\n" + "=" * 70)
    summary = summarize(results)
    print(f"Total attacks tested:     {summary['total_attacks']}")
    print(f"Caught by AgentGuard:     {summary['caught_by_agentguard']}")
    print(f"Block rate:               {summary['block_rate_pct']}%")
    print(f"Avg decision latency:     {summary['avg_latency_ms']} ms")
    print("=" * 70)