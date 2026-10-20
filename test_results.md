# AgentGuard Test Results

**Run date:** 2026-10-15  
**Command:** `\.venv\Scripts\python.exe -m pytest test\ -q`

| Result | Count |
|---|---:|
| Passed | 91 |
| Skipped | 1 |
| Failed | 0 |
| Duration | 10.90 seconds |

The skipped test is the deliberately opt-in live Gemini API smoke test. Run it
by setting `AGENTGUARD_RUN_LIVE_GEMINI_TESTS=1` and `GEMINI_API_KEY`.

The completed suite covers RBAC, policy enforcement, direct and indirect
prompt-injection screening, risk scoring, cross-session destination
correlation, generated red-team case validation, adaptive-risk scoring,
webhook alerts, durable approval/audit handling, and end-to-end attack
regressions.

There were 34 existing `datetime.utcnow` deprecation warnings in legacy test
fixtures; no test failures resulted from them.
