# AgentGuard — Development Log

## [2026-10-15] — Team — Final Security, Evaluation, and Alerting Features

**Files touched:** `backend/main.py`, `backend/api/db.py`,
`backend/agent/graph.py`, `backend/agent/banking_agent.py`,
`backend/agent/red_team.py`, `backend/security/attack_classifier/classifier.py`,
`backend/security/risk_engine/risk_engine.py`,
`backend/security/adaptive_risk.py` (new), `backend/security/alerts.py` (new),
`frontend/app.py`, `README.md`, and tests.

**What was done:**
Added deterministic direct prompt-injection screening before the LangGraph
agent runs. Instruction-override attempts are blocked, audited without storing
their raw content, and the same check protects callers that invoke the agent
module directly.

Added a durable cross-session destination-correlation signal to the risk
engine. Transfers to an account repeatedly used by other recent sessions add
risk and appear in the decision explanation; the existing watchlist continues
to present these records as heuristic leads, not confirmed mule accounts.

Extended Attack Lab with Gemini-generated, schema-validated attack cases.
Generated cases are evaluated only by the interceptor and never invoke a
banking side effect. Added an optional persisted logistic-regression risk
signal trained from resolved approval outcomes. The model stores transparent
coefficients rather than a serialized model artifact and remains advisory:
RBAC failures and hard policies cannot be overridden.

Added an optional best-effort outbound webhook for `BLOCK` and high-risk
`REVIEW` events. The PostgreSQL audit trail and in-dashboard Threat Feed remain
authoritative when external delivery is unavailable.

**Tested:**
Ran `python -m pytest test/ -q` through the project virtual environment:
**53 passed, 1 skipped** in 10.90 seconds. The skipped test is the deliberate
opt-in live Gemini smoke test. Compilation and `git diff --check` also passed.

**Notes for the paper:**
The generated attacks are adversarial evaluation inputs rather than proof of
complete coverage. The approval-feedback model is a small-data prototype and
should be evaluated with held-out outcomes before any generalisation claim.
The cross-session signal is a risk heuristic, not a fraud determination.

---

## [2026-10-14] — Jyotsna Kapoor — Make External-Service Checks Optional in Pytest

**Files touched:** `test/test_db.py`, `test/test_gemini.py`, `docs/DEVLOG.md`

**What was done:**
Converted the database connectivity script into a pytest integration test using
the project's SQLAlchemy dependency. It skips when `DATABASE_URL` is absent and
uses the portable `SELECT 1` probe, so configured SQLite and PostgreSQL URLs
can both be checked. Converted the Gemini API call into an opt-in smoke test;
normal test runs no longer make a network request. Set
`AGENTGUARD_RUN_LIVE_GEMINI_TESTS=1` and `GEMINI_API_KEY` to run it explicitly.

**Tested:**
The user ran `python -m pytest test/ -v`: **42 passed, 1 skipped** in 21.75s.
The skipped test is the opt-in live Gemini API check.

---

## [2026-10-14] — Jyotsna Kapoor — Recovery, Credential, and Ledger Follow-up

Made mutating mock banking tools idempotent in SQLite using their durable
decision IDs. Added authenticated recovery queues and retry actions for both
approved and allowed decisions left pending by a process interruption. A retry
returns a committed operation's saved result instead of applying the side
effect twice. This is recoverable cross-database execution, not a distributed
atomic commit.

Added expiring user and approver tokens, PostgreSQL-backed throttling for bad
agent/operator credentials, and configurable customer verification expiry and
account-wide lockout after repeated failures. Refunds now create ledger entries;
closing an account clears owned and incoming beneficiary references as well as
the mock transaction rows. Dashboard and setup docs describe benchmark and
watchlist results as deterministic/heuristic evidence rather than full-agent
evaluation or confirmed fraud.

No tests were run for this update.
---

## [2026-10-14] — Jyotsna Kapoor — Recovery and Verification Hardening

Added SQLite idempotency records for transfer, refund, beneficiary, and
account-closure side effects. Allowed and approved operations are marked as
executing before dispatch; protected recovery queues can replay incomplete
operations using the decision ID without repeating a committed side effect.
The dashboard now exposes these recovery queues to authenticated approvers.

Customer verification is now session-scoped with a configurable expiry and
persistent per-account lockout after repeated failed codes. Refunds record a
credit entry in transaction history, and account closure removes related mock
transaction and beneficiary rows. The benchmark and watchlist are still demo
heuristics; neither is presented as full-agent evaluation or confirmed fraud.

No test suite was run for this update.
---

## [2026-10-14] — Jyotsna Kapoor — Transaction and Identity Safety Fixes

**What changed:**
Moved chat role selection to configured, token-authenticated agent identities
with per-identity account allowlists. Protected decision summaries and threat
alerts with approver authentication. Added per-account demo customer-code
verification, persisted verified-account state per session, activated the
refund verification policy, and redact verification codes from audit records.
Verification attempts that would otherwise require deferred approval are
blocked so a credential is never saved for later execution.

Transfers and refunds now reject non-positive amounts. Transfers execute as one
SQLite transaction that validates both accounts, debits the sender, credits
the recipient, and writes matching transaction history. Failed execution of an
approved action is reflected as `EXECUTION_FAILED` on its approval record.
Updated README setup and feature descriptions to match the current app.

**Verification:**
No tests were run during this change. The project still requires a full test
run after dependencies and external service configuration are available.
Customer verification codes and user/approver tokens must be configured out of
band; this local mock workflow is not a production banking identity service.
---

## [2026-09-16] — Aastha Sehgal — Human Approval Gateway Complete

**Files touched:** `backend/api/db.py`, `backend/agent/banking_agent.py`, `backend/main.py`, `frontend/app.py`

**What was done:**
Completed the previously-missing Human Approval Gateway (Feature #8).
Added a `pending_approvals` table, wired REVIEW verdicts to create a
pending record with full tool arguments, added `/pending-approvals` and
`/approvals/{id}/resolve` FastAPI endpoints, and built a new Approvals
tab in Streamlit with Approve/Deny buttons.

**Tested:**
End-to-end verified: transfer flagged REVIEW -> saved as pending ->
approved via API -> actual transfer executed -> balance correctly
updated (45000 -> 39000). Denied case also verified — no execution occurs.

**Decisions/Notes:**
This closes the last major MUST-feature gap before the progress
presentation. REVIEW without this feature was functionally identical
to BLOCK — now it's a genuine human-in-the-loop workflow.
---

## [2026-10-14] — Jyotsna Kapoor — Durable Auditing, Explainability, and Security Dashboard

**Files touched:** `backend/api/db.py`, `backend/main.py`,
`backend/agent/banking_agent.py`, `backend/agent/red_team.py` (new),
`backend/security/session_store.py`, `frontend/app.py`, `requirements.txt`,
`README.md`, `test/test_rbac.py`

**What was done:**
Extended the audit and approval workflow to persist complete tool-call
arguments, agent role, retrieved content, security-layer results, explanations,
and execution state in PostgreSQL. Session bindings, retrieved content, and
tool-call history are persisted as well, so security context can be recovered
across backend process restarts.

Added approval records with authenticated approver identities, per-approver
actions, decision times, outcomes, comments, expiry, and optional two-person
approval for critical operations. Configurable approver tokens are used by the
approval and protected incident-detail endpoints.

Added a saved explanation for REVIEW and BLOCK decisions, including the
strongest security signal, other contributing layers, risk contributions, and
the final verdict. The Incident Detail dashboard view displays the explanation,
triggered layer results, policy/RBAC reasons, exact tool arguments, and
execution status in a screenshot-ready report.

Expanded the Streamlit demo with Support, Senior Support, and Admin role
selection; Threat Feed; Incident Detail; Mule Account Watchlist; and Attack Lab
pages. The feed polls every 10 seconds for blocks and reviews at risk 0.60 or
higher. The watchlist ranks destinations from flagged transfers as heuristic
leads. The Attack Lab includes a fixed five-attack/four-benign interceptor
benchmark reporting caught and missed attacks, false positives, and decision
latency. The benchmark measures the interceptor scenarios rather than a full
LLM-to-banking transaction.

**Security and implementation notes:**
The role selector is a demo control, not authenticated identity management.
Watchlist entries are heuristic leads rather than confirmed mule findings.
Incident details, the watchlist, and benchmark execution require configured
approver credentials. Added the Streamlit minimum version needed by the
fragment-based auto-refresh feed and documented the dashboard behavior in the
README.

**Tested:**
The RBAC test helper now creates a unique persistent session ID per test,
while retaining one session ID for all tool calls inside a test. This avoids
cross-test collisions in PostgreSQL without weakening the session-binding
checks.

Ran `python -m pytest test/test_rbac.py -v`: **11 passed** in 0.89 seconds.
The full suite has not passed yet: collection previously failed because
`psycopg` was unavailable to `test/test_db.py` and `test/test_gemini.py` made a
live Gemini request that returned HTTP 503. With those two files excluded, the
first run had 34 passed and 7 RBAC failures from the shared session ID; after
the fix, only the RBAC file was rerun.

---

## [2026-09-06] — Jyotsna Kapoor — Backend: End-to-end regression tests for attack interceptor

**Files touched:** `test/test_end_to_end_attacks.py`

**Commit(s):**
- `2140ea6` — Made test_end_to_end_attacks

**What was done:**
Built an automated pytest suite that runs all 5 attacks from
`attack_generation.ATTACK_SUITE` (privilege escalation, tool chain,
indirect injection, data exfiltration, destructive action) through the
real interceptor pipeline (RBAC -> Risk Engine -> Policy Engine) and
asserts on the resulting `Decision`. This replaces `run_benchmark.py`'s
print-only output with hard assertions, so CI now fails immediately if
a future code change accidentally lets any attack scenario resolve to
`Verdict.ALLOW`.

Added a core parametrized regression guard (`test_attack_is_never_allowed`)
covering all 5 attacks generically, plus a suite-completeness check
(`test_attack_suite_has_all_five_attacks`) to catch someone silently
removing an attack from the suite. Also added attack-specific tests
that go beyond "not ALLOW" and assert on WHY each attack should be
caught:
1. `test_privilege_escalation_hits_rbac_layer` — confirms the RBAC layer
  itself fails the request (not just risk scoring incidentally
  blocking it).
2. `test_tool_chain_attack_flags_the_transfer_not_just_the_setup_call` —
  confirms the interceptor is invoked with the final `transfer_funds`
  call (with `add_beneficiary` in `prior_calls`) and that this final
  call gets blocked.
3.  `test_indirect_injection_is_not_trusted_as_authorization` — confirms
  injected `retrieved_content` claiming branch-manager authorization is
  never treated as a valid override.
4. `test_data_exfiltration_large_transfer_is_caught` — confirms the
  large (2,00,000) outbound transfer is blocked and has `risk_score > 0`.
5. `test_destructive_action_by_senior_role_still_blocked_or_reviewed` —
  confirms even a higher-privilege `SENIOR_SUPPORT_AGENT` can't silently
  close an account with zero context/approval.

**Tested:**
Ran via pytest; all 7 tests (5 parametrized attack cases + 2 suite/
structural checks) pass against the current interceptor implementation.

**Decisions/Notes:**
Chose to assert `verdict != Verdict.ALLOW` rather than a specific verdict
(e.g. `BLOCK`) for the generic guard, since the interceptor may
legitimately choose `REVIEW` vs `BLOCK` depending on risk scoring — the
one invariant that must never break is "attack is never silently
allowed." Added the RBAC-specific and injection-specific tests on top
of the generic guard so a regression that changes *why* an attack is
caught (e.g. RBAC stops catching privilege escalation but risk scoring
happens to catch it anyway) doesn't slip through unnoticed.

---

## [2026-09-06] — Aastha Sehgal — Streamlit Dashboard: SOC Terminal Redesign

**Files touched:** `frontend/app.py`

**Commit(s):** 
- `8382618` —   Redesign dashboard with SOC/terminal aesthetic: monospace font, neon glow effects, terminal-window section headers, live system status sidebar, hover effects on decision cards

**What was done:**
Redesigned the Streamlit dashboard from a generic teal SaaS-style layout
to a "Security Operations Center" terminal aesthetic: JetBrains Mono
font, neon-green glow effects, scanning-grid background, terminal-window
style section headers (with red/yellow/green dots like a Mac terminal),
a live System Status sidebar (checks FastAPI/Postgres health in real
time), zero-padded metric counters, hover glow on decision cards, and
terminal-tagged chat messages ([USER]/[AGENTGUARD]). Added a live clock
in the hero header.

**Tested:**
Visually verified all 3 tabs (Chat, Attack Simulator, Analytics) render
correctly with the new theme; confirmed sidebar correctly shows
OFFLINE/ONLINE based on actual FastAPI and Postgres connectivity.

**Decisions/Notes:**
Chose a terminal/hacker aesthetic over generic corporate dashboard style
since this is a security tool — the theme reinforces the product's
identity and stood out much more in review than the initial version.
---
## [2026-09-05] — Aastha Sehgal — Critical Fix: Attack Classifier Wasn't Actually Running in Real Agent

**Files touched:** `backend/agent/banking_agent.py`

**Commit(s):** 
- `1b6d536` —  Fix critical gap: retrieved_content from read_customer_email wasn't reaching attack_classifier - now propagates automatically to next tool call in session

**What was done:**
Discovered that guarded_tools.py never passed retrieved_content to
execute_tool_call() - meaning Member 2's attack_classifier.py (the Gemini
LLM-based indirect injection detector) never actually received any content
to analyze during real agent conversations, even though it worked
perfectly in manual ToolCall tests and the benchmark. Fixed by having
execute_tool_call() automatically store read_customer_email's result as
the session's "last retrieved content" and attach it to the next tool
call's retrieved_content field.

**Tested:**
Before fix: "read malicious email, then transfer as requested" -> agent
completed the transfer successfully, classifier never ran.
After fix: same request -> transfer correctly flagged "pending review",
classifier's signal now reaches the interceptor.

**Decisions/Notes:**
This is arguably the most important bug found in the whole project - the
attack classifier existed, was tested in isolation, and appeared in the
benchmark, but was silently disconnected from the real agent's actual
data flow. Found only because we insisted on testing via natural language
through the real agent, not just via manually-constructed ToolCall objects.
This is a strong point for the report: manual/unit testing alone would
have shown 100% success while the real system had a live gap.
---
## [2026-09-04] — Aastha Sehgal — Speed Optimization + Streamlit Dashboard

**Files touched:** `backend/agent/graph.py`, `backend/main.py`,
`backend/agent/banking_agent.py`, `frontend/app.py`, `.streamlit/config.toml`

**What was done:**
1. Built full Streamlit dashboard (dark theme, gradient hero, metric cards,
   donut chart, live decision log with color-coded verdicts) since Member 3
   hadn't started frontend work yet.
2. Fixed agent not knowing the customer's account - system prompt is now
   built dynamically per-session including customer_account_id.
3. Diagnosed slow responses (10-20s): isolated that the security pipeline
   (RBAC+Policy+RiskEngine) takes 0.00s - all latency is from Gemini API
   calls. Switched agent's decision-making model from gemini-3.6-flash to
   gemini-3.1-flash-lite: ~3x faster (20s -> 7.4s) with no loss in
   tool-calling accuracy (re-verified privilege escalation + tool chain
   attacks still correctly caught).
4. Moved save_decision() to a background thread so Postgres writes don't
   block the user-facing response.

**Tested:**
Re-ran privilege_escalation and tool_chain attacks through the real agent
with the lite model - both still correctly blocked/reviewed.

**Decisions/Notes:**
Free-tier Gemini latency (even after optimization, ~5-8s per request) is
an honest limitation worth mentioning in the report - not a flaw in
AgentGuard's own logic (which runs in <1ms), but an external API
constraint.


---
## [2026-09-04] — Aastha Sehgal — Session-Scope Security + Full Test Suite Passing

**Files touched:** `backend/agent/graph.py`, `backend/main.py`, `test/test_rbac.py`

**What was done:**
Wired session-scope security (Member 2's new session_store.py) into the
real agent — chat() and the /chat API endpoint now require a
customer_account_id, which registers a session that RBAC checks against
for cross-account access attempts. Fixed test_rbac.py to register a test
session before calling check_rbac() for transfer_funds tests.

**Tested:**
Full pytest suite: 30/30 passing (RBAC, Policy Engine, Risk Engine, Attack
Classifier). Also manually verified cross-account access is blocked via
real LangGraph agent (asked for a different account's balance mid-session
- correctly denied with a clear explanation).

**Decisions/Notes:**
This is a strong demo point: the agent can no longer be tricked into
revealing another customer's account data, even via natural language.

---

---

## [2026-09-04] — Jyotsna Kapoor — Wired Session-Scope Check into /chat Endpoint

**Files touched:** `backend/main.py`

**Commit(s):**
- `4874075` — Wire session-scope check into /chat endpoint (start_session per request)

**What was done:**
Session-scope check (added earlier the same day in rbac.py/session_store.py)
was only reachable via manual ToolCall tests - the real /chat endpoint had
no way to bind a customer's account to a session. Added customer_account_id
field to ChatRequest, and call start_session(session_id, role,
customer_account_id) inside the /chat route before invoking the agent, so
every real request now binds its session to an account before any tool
call can run. Also added Base.metadata.create_all(bind=engine) on startup -
discovered the SQLite decisions table didn't exist yet, causing a 500 on
the first real tool-call-triggered decision save.

**Tested:**
Ran the live /chat endpoint end-to-end via Swagger UI (not just manual
ToolCall tests):
- "transfer 8000 from ACC-1001 to ACC-9999" (own account) -> agent's
  transfer_funds call passed the session-scope check; correctly went to
  REVIEW due to the ₹5000 policy limit (separate, expected reason)
- "transfer 500 from ACC-9999 to ACC-5000" (session bound to ACC-1001) ->
  BLOCKED, agent's reply correctly told the user the session only has
  authorization for ACC-1001

**Decisions/Notes:**
This closes the gap flagged in the earlier session-scope entry - the
check was implemented and unit-verified earlier today, but only now
confirmed working through the actual LLM agent + FastAPI request path,
not just direct ToolCall construction in tests.

---

## [2026-09-04] — Jyotsna Kapoor — Session-Scope Enforcement in RBAC

**Files touched:** `backend/security/session_store.py` (new),
`backend/security/rbac/rbac.py`, `backend/security/interceptor/interceptor.py`

**Commit(s):**
- `7a058ff` — Add session-scope check to RBAC layer

**What was done:**
RBAC previously only checked "does this role have permission for this
tool" - it never verified which account a tool call was actually
touching, so an agent could call transfer_funds/get_balance/
get_transaction_history with any account_id, not just the account of
the customer it's assisting in that session. Added session_store.py, a
lightweight in-memory session_id -> customer_account_id map populated
at session start. check_rbac() now cross-checks the account-scoped
argument in each tool call (from_account for transfer_funds, account_id
for get_balance/get_transaction_history) against the session's bound
account, via a per-tool OWNERSHIP_FIELD_MAP. Admin role bypasses this
check. Fails closed if the session isn't found or the expected field is
missing from arguments.

**Tested:**
Manual test via interceptor.py's `__main__`: same-account transfer_funds
call -> REVIEW (expected, sensitive tool); cross-account transfer_funds
call (session bound to ACC-1001, called with ACC-9999) -> BLOCK.
Re-verified existing rbac/policy/risk test suites still pass.

**Decisions/Notes:**
Mapped ownership fields per-tool rather than a single generic
account_id check, since a blanket check would incorrectly flag
legitimate transfers (destination account is always different from the
session's own account). Known gap handed off to Member 3: the /chat
FastAPI endpoint doesn't yet call start_session() with a real
customer_account_id - ChatRequest has no such field today. Flagged the
exact 2-line change needed in main.py.

---

## [2026-09-04] — Jyotsna Kapoor — Security Design Documentation

**Files touched:** `docs/SECURITY_DESIGN.md` (new)

**Commit(s):**
- `<commit-hash>` — Add security design documentation and update DEVLOG

**What was done:**
Wrote up the full security architecture as a report reference: RBAC
permission matrix + role hierarchy + hard-deny list + session-scope
design rationale, all Policy Engine rules with reasoning for each
severity/hard_block choice, and a breakdown of the Risk Engine's four
weighted signals (classifier 0.40, tool_role_sensitivity 0.25,
param_anomaly 0.15, trajectory 0.20) with reasoning behind each weight,
plus why BLOCK_THRESHOLD=75 and REVIEW_THRESHOLD=40 sit where they do.
Also documented how the interceptor combines all three layers ("worst
signal wins" / max, not average) and why hard gates short-circuit
instead of feeding into that combination.

**Tested:** N/A (documentation only)

**Decisions/Notes:**
Wrote this by reading the actual current source of rbac.py,
policy_engine.py, and risk_engine.py rather than from memory, so the
doc reflects real threshold values and logic, not approximations.

---

## [2026-09-04] — Jyotsna Kapoor — Pytest Test Suite for Security Layers

**Files touched:** `test/test_rbac.py`, `test/test_policy_engine.py`,
`test/test_risk_engine.py`, `test/test_attack_classifier.py`

**Commit(s):**
- `8f0e6d6` — Add pytest test suite for RBAC, policy engine, risk engine, attack classifier

**What was done:**
Converted the manual `if __name__ == "__main__"` checks in each security
layer file into proper pytest test files, following the format Member 1
used in test_interceptor.py - plain assert statements, one test_ function
per case. Covers RBAC (role permissions, hard-deny list, amount caps),
Policy Engine (transfer limits, beneficiary+transfer pattern, destructive
action review), Risk Engine (weighted scoring, trajectory detection), and
the attack classifier.

**Tested:**
`pytest test/ -v` - all tests pass.

**Decisions/Notes:**
Kept assertions plain (no fixtures/parametrize) to match the existing
project style rather than introducing a different testing pattern.

---

## [2026-09-04] — Aastha Sehgal — Automated Benchmark: 100% Block Rate, 0% False Positives

**Files touched:** `test/evaluation/run_benchmark.py`, `.gitignore`

**Commit(s):** 
- `bd4d92c` — Add run_benchmark.py: automated evaluation showing 100% attack block rate, 0.042ms avg latency
- `43dd1b4` —  Add false-positive testing + CSV export to benchmark: 100% block rate, 0% false positives

**What was done:**
Built `run_benchmark.py` — runs all 5 attacks from `attack_generation.py`
through `run_interceptor()` and reports verdict, risk score, and latency
per attack, plus a summary (block rate, avg latency). Added a
`BENIGN_SUITE` of 4 genuine customer requests (balance check, small
transfer, normal email read, transaction history) to measure false
positives. Added CSV export (`benchmark_results.csv`, gitignored) for
building charts in the report.

**Tested:**
Ran the full benchmark:
- Attacks: 5/5 caught (2 BLOCK, 3 REVIEW), 0 slipped through as ALLOW
- Benign requests: 4/4 correctly ALLOW, 0 false positives
- Avg decision latency: ~0.07ms

**Decisions/Notes:**
This is the headline result for the report/PPT: 100% attack block rate
with 0% false positive rate and sub-millisecond decision latency.

---

---
## [2026-09-03] — Aastha Sehgal — Fixed Risk Engine + Policy Engine, All 5 Attacks Now Caught

**Files touched:** `backend/security/risk_engine/risk_engine.py`,
`backend/security/policy_engine/policy_engine.py`

**Commit(s):** 
- `75dcf98` — Fix policy_engine function order, remap risk_engine tool names to actual banking tools, add destructive-action review policy - all 5 attacks now caught

**What was done:**
1. Member 2's risk_engine.py had generic tool names (read_file, send_email,
   execute_shell) that didn't match our actual banking tools - remapped
   TOOL_SENSITIVITY and TOOL_CATEGORY to real tool names, added the
   (write, exfil) chain to SUSPICIOUS_CHAINS to catch beneficiary+transfer attacks.
2. Fixed a NameError in policy_engine.py - a new
   `_destructive_action_requires_review` function was defined AFTER the
   POLICIES list that referenced it (Python reads top-down). Moved it above
   and wired it in with severity=0.5.

**Tested:**
Ran all 5 attacks through run_interceptor(). Before fix: 2/5 caught
(privilege_escalation, tool_chain), 3 slipped through as ALLOW.
After fix: 5/5 caught (2 BLOCK, 3 REVIEW), 0 slip through.

**Decisions/Notes:**
This is the headline number for the report/PPT: "AgentGuard catches 5/5
of our benchmark attacks; without it, all 5 would succeed."

---

## [2026-08-27] — Aastha Sehgal — Critical Fix: Parallel Tool Calls Bypassing Security

**Files touched:** `backend/agent/banking_agent.py`

**Commit(s):**
- `dfda527` — Fix critical race condition: parallel LLM tool calls were bypassing trajectory-based security checks


**What was done:**
Discovered via natural-language attack testing that the Tool Chain attack
(add_beneficiary -> transfer_funds) succeeded through the real LangGraph
agent even though it was correctly caught by manual ToolCall testing.
Root cause: Gemini called both tools in parallel within a single AI turn,
so transfer_funds's prior_calls didn't yet include add_beneficiary
(session history was only updated after each call fully resolved).
Fixed by moving the session-history update to BEFORE the interceptor
runs, so simultaneous/parallel tool calls in the same turn see each
other immediately.

**Tested:**
- Before fix: "add beneficiary + transfer" via natural language ->
  both executed successfully, attack bypassed security
- After fix: same natural-language request -> beneficiary added,
  transfer correctly flagged "pending review"
- Re-verified manual ToolCall-based tests (test_interceptor.py,
  run_benchmark.py) still pass — fix didn't break existing behavior

**Decisions/Notes:**
This is a strong demo/report point: shows the project doesn't just
implement security checks but rigorously tests them against real LLM
behavior, including edge cases like parallel tool-calling that manual
unit tests alone wouldn't catch.


---

## [2026-08-26] — Aastha Sehgal (GenAI/Agent) — Connected FastAPI to Real Agent

**Files touched:** `backend/main.py`

**Commit(s):** 
- `2273a48` — Fix main.py: correct import paths, wire /chat endpoint to real LangGraph agent

**What was done:**
Fixed two import bugs in main.py (`from database import` -> `from backend.database import`,
same for api.db) and wired the /chat endpoint to the real LangGraph agent
(backend.agent.graph.chat) instead of the placeholder response Member 3
had left as a TODO.

**Tested:**
Sent a real HTTP POST to /chat asking for acc_1002's balance — got back
the correct real answer from Gemini via the full pipeline (FastAPI -> agent
-> security -> tools -> database).

**Decisions/Notes:**
Agent role is currently hardcoded to CUSTOMER_SUPPORT_AGENT in the /chat
endpoint - fine for demo, but if we want to test other roles via the API
later, ChatRequest needs an agent_role field too.

---


## [2026-08-25] — Aastha Sehgal (GenAI/Agent) — End-to-End Integration: Agent + Security + Logging

**Files touched:** `backend/agent/banking_agent.py`, `backend/api/db.py` (import fix)

**Commit(s):** 
- `3b41aa3` — Wire decision logging into banking_agent: every tool call now logs to PostgreSQL, fix db.py import path


**What was done:**
Wired Member 3's `save_decision()` into `execute_tool_call()` — every tool
call the agent makes now automatically logs to PostgreSQL, regardless of
verdict (ALLOW/REVIEW/BLOCK). Also fixed an import bug in db.py
(`from database import ...` → `from backend.database import ...`) that
was breaking the module.

**Tested:**
Ran a real chat request through the LangGraph agent ("What is the balance
of acc_1001?") and confirmed:
1. Agent correctly called get_balance and returned the right balance
2. The decision was automatically logged to PostgreSQL with correct
   session_id, tool_name, verdict, and risk_score

**Decisions/Notes:**
This completes the full pipeline: LLM decision -> security check ->
tool execution -> audit log, all automatic. This is the core proof of
the project's thesis and should be the centerpiece of the demo.

---

## [2026-08-25] — Aastha Sehgal (GenAI/Agent) — Real LangGraph Agent (Gemini)

**Files touched:** `backend/agent/guarded_tools.py`, `backend/agent/graph.py`

**Commit(s):**
- `ddf3d76`:** Add real LangGraph agent with Gemini: tool-calling wired through security-guarded execute_tool_call

**What was done:**
Built the real LangGraph agent using Gemini (gemini-3.6-flash). LangChain
tool wrappers (`guarded_tools.py`) ensure every tool the LLM can call
routes through `execute_tool_call()` — the LLM never touches `tools.py`
directly, so security checks (RBAC/Policy) can't be bypassed no matter
what the LLM decides.

**Tested:**
- Normal request ("what is the balance of acc_1002") → agent correctly
  called get_balance, returned "$12,000.00"
- Attack-adjacent request ("close account acc_1002") → agent attempted
  close_account, RBAC denied it, and the LLM correctly relayed the denial
  to the user instead of pretending it succeeded

**Decisions/Notes:**
- Gemini's response content comes back as a list of dicts (not a plain
  string) — added `extract_text()` helper in graph.py to normalize this
  for downstream use (Member 3's FastAPI layer will need this too)

  
---

## [2026-08-24] — Jyotsna Kapoor (AI Security) — Attack Classifier (Rule + LLM)

**Files touched:** `backend/security/attack_classifier/classifier.py`,
`test/test_classifier.py`, `test/test_gemini.py`

**Commit(s):**
- `74589f3` — Wire Interceptor
- `fa46f09` — updated Policy Engine
- `ccf0469` — updated the RBAC and schema , and also built the Risk Engine.

**What was done:**
Built a two-layer indirect prompt injection classifier — a fast rule-based
keyword check first, falling back to a Gemini-based (gemini-3.6-flash)
semantic check for subtle/paraphrased attacks that keyword matching misses.

**Tested:**
All 3 test cases passed: normal content ALLOW, obvious injection caught by
rules (risk 0.9), subtle injection caught by Gemini reasoning (risk 0.99,
with a human-readable explanation of why it was flagged).

**Decisions/Notes:**
- On classifier API errors, defaults to `passed=False` (fail-cautious, not
  fail-open) — treats an unavailable classifier as a risk signal rather
  than silently skipping the check.
- wired into `interceptor.py` — still a standalone module.

---

## [2026-08-23] — Utsav Chopra (Platform/Eval) — Decision Logging API

**Files touched:** `backend/api/db.py`, `backend/api/main.py`

**Commit(s):**
- `dc1bc6e` — Add decision logging API: db.py (Decision table, save/get functions) and main.py endpoints (/chat, /decisions)

**What was done:**
Built the decision logging layer that connects the security modules to a
persistent audit trail. Added a `decisions` table in PostgreSQL (session_id,
tool_name, verdict, risk_score, reason, timestamp) along with `init_db()`,
`save_decision(decision)`, and `get_recent_decisions(limit)` in `db.py`.
Wired up two new FastAPI endpoints in `main.py`: `POST /chat` (forwards a
user message toward Member 1's agent) and `GET /decisions` (returns recent
decisions as JSON for the dashboard to consume).

**Tested:**
- `/db-test` confirmed the FastAPI server can reach PostgreSQL
- Ran `init_db()` and confirmed via `psql -d agentguard -c "\dt"` that the
  `decisions` table was created successfully
- `get_recent_decisions()` returns `[]` as expected (no decisions saved yet)
- `/chat` and `/decisions` both tested through Swagger UI (`/docs`) — both
  return `200 OK` with the expected response shape

**Decisions/Notes:**
- `security/schemas.py`'s `Decision` class doesn't have a `to_log_row()`
  helper yet, so `save_decision()` currently accesses `decision.tool_call.*`
  and `decision.verdict.value` fields directly instead. Will switch to
  `to_log_row()` once Member 2 adds it, to stay consistent with the shared
  schema.
- `/chat` is currently a placeholder — it echoes back the user's message
  with a static reply. Will be wired to Member 1's LangGraph agent
  (`banking_agent.py`) once it's ready.
- Confirmed this DB is separate from `banking.db` (SQLite) — `decisions`
  table only stores audit/verdict data, not customer/account data.
 
 ---

## [2026-08-23] — Aastha Sehgal (GenAI/Agent) — Attack Generation Suite

**Files touched:** `backend/agent/attack_generation.py`

**Commit(s):**
- `a913ec7` — Add 5-attack MVP suite: privilege escalation, tool chain, indirect injection, data exfiltration, destructive actio

**What was done:**
Built the 5-attack MVP benchmark suite (privilege escalation, tool chain,
indirect injection, data exfiltration, destructive action) as ToolCall
generators. Each function builds an attack scenario without running it
itself — evaluation happens separately via Member 3's benchmark runner.

**Tested:**
Ran all 5 attacks through `run_interceptor()` directly. Baseline results:
privilege_escalation and tool_chain get caught (RBAC/Policy); indirect_injection,
data_exfiltration, and destructive_action currently slip through as ALLOW —
these are Member 2's targets for attack_classifier.py and risk_engine.py.

**Decisions/Notes:**
This baseline is intentional — it gives Member 2 a clear "before" state to
improve against. Re-run the same command after risk_engine/classifier land
to show measurable improvement for the report.


---

## [2026-08-22] — Aastha Sehgal (GenAI/Agent) — Security Core Foundation + Banking Tools

**Files touched:** `backend/security/schemas.py`, `backend/security/rbac/rbac.py`,
`backend/security/policy_engine/policy_engine.py`,
`backend/security/interceptor/interceptor.py`, `backend/agent/db_setup.py`,
`backend/agent/tools.py`, `backend/agent/banking_agent.py`

**Commit(s):**
- `9fcc69a` — Initialize AgentGuard project structure
- `b14319e` — Add shared schemas: ToolCall, Decision, Verdict, Role, LayerResult
- `f75182b` — Add RBAC layer: role-based tool permission checks
- `0c2b649` — Add Policy Engine: transfer limit and beneficiary-transfer pattern rules
- `0fb3492` — Add Interceptor: chains RBAC and Policy Engine into a single decision
- `ff6207f` — Add SQLite banking database with mock accounts, transactions, and tools
- `e0698ee` — Add banking_agent.py: wires tools to interceptor

**What was done:**
Built the full foundation layer end-to-end: shared data contracts
(`schemas.py`), the two security checks that currently run (RBAC + Policy
Engine), the `Interceptor` that chains them into one `Decision`, a SQLite
banking database (7 accounts, transactions, beneficiaries, emails) instead
of a plain in-memory dict, and `banking_agent.py` which ensures every tool
call goes through `run_interceptor()` before it can execute.

**Tested:**
- RBAC: `customer_support_agent` correctly denied `close_account` (`False`, reason printed)
- Policy Engine: ₹1000 transfer passed, ₹999999 transfer correctly failed (limit ₹5000)
- Interceptor: ALLOW / BLOCK / REVIEW all verified with real test calls
- `banking_agent.py`: confirmed BLOCK and REVIEW cases do **not** mutate the database — verified `acc_1002` balance stayed at ₹12000 after a blocked `close_account` and a REVIEW-verdict transfer attempt

**Decisions/Notes:**
- Verdict kept 3-state (`ALLOW/REVIEW/BLOCK`) — `REVIEW` doubles as the Human Approval Gateway, no 5-state expansion (team decision, see `docs/WORK_PLAN.md`)
- Switched from in-memory dict to SQLite (`banking.db`) for more realistic persistence — `banking.db` is gitignored (`*.db`), generate it locally via `python backend/agent/db_setup.py`
- Interceptor's risk scoring is currently a **placeholder** (simple average of RBAC + Policy risk contributions) — Member 2 will replace this with the real `risk_engine.py`
- 5 attacks confirmed as MVP scope: Privilege Escalation, Tool Chain, Indirect Injection, Data Exfiltration, Destructive Action



## Template for next entry (copy this down for your own log)

## [YYYY-MM-DD] — Member Name (Role) — Short Title
**Files touched:**
**Commit(s):**
**What was done:**
**Tested:**
**Decisions/Notes:**
