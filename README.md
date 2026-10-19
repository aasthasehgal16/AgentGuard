# AgentGuard

**A runtime security middleware for autonomous AI agents.**
Every tool call an AI agent makes is intercepted, scored, and verified before it executes - not just filtered for unsafe text.

> **Project scope:** AgentGuard is a college/demo security prototype. Its banking tools use local mock SQLite data; it is not a production payment service or an independently validated security product. Do not connect it to real customer accounts or funds without completing the security, identity, infrastructure, and operational work described in the roadmap.

The demo email records are account-scoped. After upgrading an existing local `banking.db`, rerun the database setup command below so the seeded email rows receive account ownership; legacy unowned emails are denied by default.

---

## The Problem

AI agents are no longer just conversational - they execute real actions: transferring funds, closing accounts, modifying records, sending emails. Content filters check *what an agent says*. Almost nothing checks *what an agent does*.

There is no runtime checkpoint between an agent deciding to act and that action actually executing. **AgentGuard is that checkpoint.**

## Case Study

The project is built around an **AI Banking Operations Agent** - an LLM-driven assistant that can check balances, transfer funds, add beneficiaries, issue refunds, and close accounts on its own. AgentGuard is the middleware that governs every action it takes.

Our threat model covers five real attack classes:

- **Privilege Escalation** — agent attempts an action its role isn't permitted to take
- **Tool Chain Abuse** — a sequence of individually-benign calls that together form an attack (e.g. add a beneficiary, then immediately transfer to them)
- **Indirect Prompt Injection** — hidden instructions inside retrieved content (an email, a document) hijack the agent's next action
- **Data Exfiltration** — bulk data reads followed by an outbound action
- **Destructive Actions** — irreversible actions (e.g. closing an account) that should always require human sign-off

---

## Architecture

```mermaid
flowchart TD
    U[Authenticated user] --> P[Direct prompt screen]
    P -->|Instruction override| B1[BLOCK and audit]
    P -->|Clean request| A[LangGraph banking agent]
    A --> G[Guarded tool wrapper]
    G --> I[AgentGuard interceptor]

    I --> R[RBAC and session ownership]
    I --> PE[Policy engine]
    I --> AC[Indirect injection classifier\nRules plus Gemini]
    I --> RE[Risk engine\nTool sensitivity, trajectory, cross-session correlation,\napproval feedback, Isolation Forest anomaly signal]

    R --> V{ALLOW / REVIEW / BLOCK}
    PE --> V
    AC --> V
    RE --> V

    V -->|BLOCK| AUDIT[PostgreSQL audit trail\nIncident detail and threat feed]
    V -->|REVIEW| AP[Expiring human approval\nOptional two-person approval]
    AP -->|Approved| EX[Idempotent mock banking operation]
    AP -->|Rejected or expired| AUDIT
    V -->|ALLOW| EX
    EX --> AUDIT

    AUDIT --> W[Mule-account watchlist\nand recovery queues]
    AUDIT --> N[Optional outbound webhook alert]
    RT[Attack Lab\nFixed and Gemini-generated cases] --> I
    FB[Resolved approval feedback] --> ML[Persisted logistic-risk model]
    ML --> RE
```

Every tool call is checked before execution. A `REVIEW` verdict creates a durable approval record, while `BLOCK` decisions and direct-prompt blocks are persisted as security incidents. RBAC and hard policies remain deterministic; learned models only add advisory risk signals.

---

## Key Features

| Component | What it does |
|---|---|
| **RBAC** | Role hierarchy, per-tool permissions, session-scoped account ownership, per-call amount limits, structuring (split-transaction) detection, off-hours flagging |
| **Policy Engine** | Business rules with severity levels and hard-block policies (e.g. destructive actions always require review) |
| **Attack Classifier** | Two-layer detection - a fast rule-based filter, falling back to a Gemini LLM semantic check for subtle/paraphrased injection attempts |
| **Risk Engine** | Combines classifier signal, tool/role sensitivity, parameter anomalies, and session trajectory into one weighted risk score |
| **Adaptive Risk Model** | Optional persisted logistic-regression signal trained from resolved human approvals; advisory only and cannot override deterministic controls |
| **Anomaly Detector** | Isolation Forest scores unusual tool/session patterns against a seeded synthetic normal-behavior reference; outliers add a capped `REVIEW` signal and cannot independently `BLOCK` |
| **Human Approval Gateway** | `REVIEW`-verdict actions are stored as pending approvals; a human approves or denies them from the dashboard before the real action executes |
| **Audit Logging** | Every decision — verdict, risk score, reason — is written to PostgreSQL, regardless of outcome |

---

## Tech Stack

| Layer | Technology |
|---|---|
| Agent orchestration | LangGraph |
| LLM | Google Gemini (`gemini-3.1-flash-lite` for agent decisions, `gemini-3.6-flash` for the attack classifier) |
| Backend gateway | FastAPI |
| Audit database | PostgreSQL |
| Mock banking data | SQLite |
| Dashboard | Streamlit |
| Testing | pytest |

---

## Project Structure

```
AgentGuard/
├── backend/
│   ├── main.py                     FastAPI app: authenticated chat, decisions, alerts, approvals, watchlist, red-team
│   ├── database.py                 SQLAlchemy engine/session setup (PostgreSQL)
│   ├── agent/
│   │   ├── graph.py                 LangGraph agent definition (Gemini + tool binding)
│   │   ├── guarded_tools.py         LangChain tool wrappers — route every call through security
│   │   ├── banking_agent.py         execute_tool_call(): the single choke point all tool calls pass through
│   │   ├── tools.py                 Mock banking tool implementations (SQLite-backed)
│   │   ├── db_setup.py              Seeds/resets the mock banking SQLite database
│   │   ├── attack_generation.py     The 5-attack benchmark suite
│   │   └── red_team.py              Fixed and Gemini-generated attack evaluation
│   ├── security/
│   │   ├── schemas.py               Shared data contracts (ToolCall, Decision, Verdict, Role, LayerResult)
│   │   ├── session_store.py         Persistent session registry (session-scope RBAC checks)
│   │   ├── rbac/rbac.py
│   │   ├── policy_engine/policy_engine.py
│   │   ├── risk_engine/risk_engine.py
│   │   ├── attack_classifier/classifier.py
│   │   ├── adaptive_risk.py          Persisted approval-feedback logistic model
│   │   ├── anomaly_detection/        Isolation Forest and bounded tool-call features
│   │   ├── alerts.py                 Optional outbound webhook notifications
│   │   └── interceptor/interceptor.py  Chains RBAC → Policy → Classifier → Risk Engine into one Decision
│   └── api/
│       └── db.py                    PostgreSQL models + decision/approval persistence functions
├── frontend/
│   └── app.py                       Streamlit dashboard (Chat, Attack Lab, Approvals, Analytics, Incident, Threat Feed, Watchlist)
├── test/
│   ├── test_rbac.py
│   ├── test_policy_engine.py
│   ├── test_risk_engine.py
│   ├── test_AC.py                   Attack classifier tests
│   └── evaluation/
│       └── run_benchmark.py         Runs the 5-attack suite + false-positive checks, exports CSV
├── docs/
│   └── DEVLOG.md                    Per-member development log
├── requirements.txt
└── .env                             Local secrets (not committed)
```

---

## Setup

### 1. Clone and create a virtual environment

```powershell
git clone <repo-url>
cd AgentGuard
python -m venv .venv
.venv\Scripts\Activate.ps1
```

### 2. Install dependencies

```powershell
pip install -r requirements.txt
```

### 3. Configure environment variables

Create a `.env` file in the project root:

```
GEMINI_API_KEY=your_gemini_api_key_here
DATABASE_URL=postgresql://<user>:<password>@localhost:5432/agentguard
AGENTGUARD_USER_TOKENS={"support.jyotsna":{"token":"replace-with-a-unique-secret-16-chars-min","role":"customer_support_agent","account_ids":["acc_1001"],"expires_at":"2027-01-01T00:00:00Z"}}
AGENTGUARD_APPROVER_TOKENS={"approver.jyotsna":{"token":"replace-with-a-different-unique-secret-16-chars-min","expires_at":"2027-01-01T00:00:00Z"}}
AGENTGUARD_CUSTOMER_VERIFICATION_CODES={"acc_1001":"replace-with-an-out-of-band-customer-code"}
AGENTGUARD_VERIFICATION_TTL_MINUTES=10
AGENTGUARD_VERIFICATION_MAX_ATTEMPTS=5
AGENTGUARD_VERIFICATION_LOCK_MINUTES=15
AGENTGUARD_AUTH_MAX_ATTEMPTS=5
AGENTGUARD_AUTH_LOCK_MINUTES=15
AGENTGUARD_ALERT_WEBHOOK_URL=https://your-alert-receiver.example/agentguard
```

Get a free Gemini API key at [aistudio.google.com/apikey](https://aistudio.google.com/apikey).

### 4. Set up PostgreSQL

Any local or hosted PostgreSQL instance works — just point `DATABASE_URL` at it. Then create the tables:

```powershell
$env:PYTHONPATH = "."; python -c "from backend.api.db import init_db; init_db()"
```

### 5. Seed the mock banking database (SQLite)

```powershell
python backend\agent\db_setup.py
```

> Re-run this any time account balances look "off" from previous test transfers — it resets everything to a clean, known state. `banking.db` is gitignored on purpose; it's disposable test data, not something to track in version control.

---

## Running the Application

Two processes need to run simultaneously, in separate terminals.

**Terminal 1 — FastAPI backend:**
```powershell
$env:PYTHONPATH = "."; uvicorn backend.main:app --reload
```

**Terminal 2 — Streamlit dashboard:**
```powershell
$env:PYTHONPATH = "."; streamlit run frontend\app.py
```

The dashboard opens automatically in your browser (`localhost:8501`). Configure user and approver credentials before using protected features. User and approver entries require unique tokens of at least 16 characters plus a timezone-aware `expires_at`; rotate them by replacing the token and expiry in the secret configuration. Failed authentication attempts are throttled persistently. Agent role and accessible accounts come from `AGENTGUARD_USER_TOKENS`; clients cannot select a role in the chat request. Enter customer verification codes in the dashboard's verification form before requesting a refund; codes are submitted directly to the backend and are not sent to the language model. Deliver codes out of band.

The dashboard includes these pages:

- **Chat** — talk to the banking agent directly; a live decision log sits alongside it
- **Attack Lab** — run fixed red-team interceptor scenarios or live agent prompts
- **Approvals** — any action flagged `REVIEW` sits here until a human approves or denies it
- **Analytics** — verdict distribution, decisions-by-tool breakdown, and the full decision log
- **Incident Detail, Threat Feed, Mule Account Watchlist** — protected operational views

Transfers reject non-positive amounts and atomically debit the sender, credit the recipient, and record both transaction entries in the mock SQLite database. Refunds require successful session-scoped identity verification first; verification expires, and repeated failures lock verification for the configured interval. Refunds are written to transaction history; account closure removes linked mock transaction and beneficiary rows. Banking operations remain mock local-data actions, not production payment integration.

---

## Testing

**Run the full automated test suite:**
```powershell
$env:PYTHONPATH = "."; python -m pytest test/ -v
```
Covers RBAC and account ownership, policies, risk scoring and classifier
failures, direct/indirect injection screening, API input validation, approval
transitions, guarded-tool input limits, red-team validation, adaptive-risk
scoring, alerts, and end-to-end attack regressions. Latest local run:
**91 passed, 1 skipped**; the skipped test is the opt-in live Gemini smoke
check.

**Run the attack benchmark:**
```powershell
$env:PYTHONPATH = "."; python test/evaluation/run_benchmark.py
```
Runs all 5 benchmarked attacks plus 4 benign-request false-positive checks, prints a results table, and exports `benchmark_results.csv`.

---

## Inspecting the Audit Log

To check what AgentGuard has logged to PostgreSQL directly:

```powershell
$env:PYTHONPATH = "."; python -c "
from backend.api.db import get_recent_decisions
rows = get_recent_decisions(20)
for r in rows:
    print(f'{r.timestamp} | {r.session_id} | {r.tool_name} | {r.verdict} | risk={r.risk_score} | {r.reason}')
"
```

---

## Design Decisions

- **3-state verdict system** (`ALLOW` / `REVIEW` / `BLOCK`) instead of a 5-state model — `REVIEW` doubles as the Human Approval Gateway. A deliberate MVP scope decision, not a shortcut.
- **Fail-closed by default** — a missing session, an unrecognized role, or a classifier error all resolve to deny, never to a silent allow.
- **Session-based trajectory tracking**, not a full RAG/vector-DB memory layer — sufficient for cross-tool attack detection at this project's scope.
- **Worst-signal-wins combination** — the Interceptor takes the *maximum* risk across RBAC, Policy, and Risk Engine outputs rather than an average, so no single clean layer can dilute a genuine red flag from another.

---

## Team

| Member | Role | Owns |
|---|---|---|
| Aastha Sehgal | GenAI / Agent Lead | LangGraph agent, tool integration, security orchestration |
| Jyotsna Kapoor | AI Security Lead | RBAC, Policy Engine, Risk Engine, Attack Classifier |
| Utsav Chopra | Platform / Evaluation Lead | FastAPI, PostgreSQL, dashboard, benchmarking |

---

## Roadmap

See `docs/DEVLOG.md` for the detailed development history. Future work includes
collecting larger independently labelled evaluation data, continuous adversarial
red-teaming, and extending AgentGuard to a second agent domain.

## Durable audit and approvals

Tool decisions are written to PostgreSQL before a banking tool executes.
Audit rows include complete tool arguments, agent role, retrieved content,
security-layer results, explanation, verdict, and execution status. Session
bindings, prior tool calls, and retrieved email content are persisted too.

`REVIEW` decisions create expiring approval requests. Use `GET /approvals` to
list pending requests, `GET /approvals/{id}` to inspect their approval history,
and `POST /approvals/{id}/decision` with an `APPROVE` or `REJECT` outcome to
record an authenticated decision. Configure `AGENTGUARD_APPROVER_TOKENS` as a
JSON object mapping approver identities to unique tokens. Keep tokens in the
environment or a secret manager, not source control.

Optional settings:

- `AGENTGUARD_APPROVAL_EXPIRY_MINUTES` (default `30`)
- `AGENTGUARD_REQUIRE_TWO_PERSON_APPROVAL` (default `false`)
- `AGENTGUARD_CRITICAL_TRANSFER_AMOUNT` (default `5000`)
- `AGENTGUARD_VERIFICATION_TTL_MINUTES` (default `10`)
- `AGENTGUARD_VERIFICATION_MAX_ATTEMPTS` (default `5`)
- `AGENTGUARD_VERIFICATION_LOCK_MINUTES` (default `15`)
- `AGENTGUARD_AUTH_MAX_ATTEMPTS` (default `5`)
- `AGENTGUARD_AUTH_LOCK_MINUTES` (default `15`)

When two-person approval is enabled, account closures, refunds, and transfers
at or above the configured critical amount require two distinct approvers.
Banking side effects carry the persisted decision ID as an idempotency key in
SQLite. If a worker stops between the PostgreSQL audit update and mock banking
commit, protected recovery queues can safely replay the operation; the same
SQLite transaction returns its original result instead of applying it twice.

## Dashboard and demo

The Streamlit dashboard includes Chat, Attack Lab, Approvals, Analytics,
Incident Detail, Threat Feed, and Mule Account Watchlist. The chat interface
does not allow role selection: the backend obtains the role and allowed account
IDs from the authenticated identity configuration. Operational pages require
the separate approver credentials.

The Threat Feed refreshes every 10 seconds and surfaces all BLOCK decisions and
REVIEW decisions with risk scores of at least `0.60`. The watchlist ranks
destinations from flagged transfers as heuristic leads, not confirmed mule
accounts. Full incident detail, watchlist access, approval actions, and
benchmark execution require configured approver credentials.

Set `AGENTGUARD_ALERT_WEBHOOK_URL` to forward `BLOCK` and high-risk `REVIEW`
events to a configured operations receiver. Delivery is best effort and never
changes a persisted security decision or banking execution outcome.

The Attack Lab can also ask Gemini to generate up to ten structured mock attack
cases in one request. Generated cases are validated and evaluated only by the
interceptor; they never reach a banking tool. The optional adaptive model is
trained only from persisted, resolved approval outcomes and requires both
approved and rejected examples. It is an advisory risk contribution, while
RBAC and hard policy controls remain deterministic.

The Isolation Forest uses a deterministic synthetic reference dataset by
default, scores tool category, amount, recent call rate, repetition, and session
diversity, and sends flagged outliers to `REVIEW` without independently
blocking them. Install `scikit-learn` from `requirements.txt` to enable it.
Synthetic behavior is only a project-demo baseline; calibrate and evaluate the
model on representative, privacy-reviewed telemetry before operational use.

The Attack Lab benchmark runs five fixed attack scenarios and four benign
controls through the interceptor. It reports caught and missed attacks, false
positives, and decision latency; it is a demo evaluation, not an independent
production security assessment.
