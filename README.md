###AGENTGUARD
---
##REALTIME SECURITY MIDDLEWARE FOR AI AUTONOMOUS AGNETS
---

## Durable audit and approvals

Tool decisions are written to PostgreSQL before a banking tool executes.
Audit rows include the complete tool arguments, agent role, retrieved content,
security verdict, and execution status. Session bindings, prior tool calls, and
the most recently retrieved email content are stored in PostgreSQL as well.

`REVIEW` decisions create expiring approval requests. Use `GET /approvals` to
list pending requests, `GET /approvals/{id}` to review the request and its
decision history, and `POST /approvals/{id}/decision` with an `APPROVE` or
`REJECT` outcome to record a decision. `GET /decisions/{id}` returns the full
authenticated audit record, including tool arguments. The approval and full
audit GET endpoints require
`X-Approver-Identity` and `X-Approver-Token` headers; the POST body carries the
approver identity and token. Configure `AGENTGUARD_APPROVER_TOKENS` as a JSON object
mapping each approver identity to a unique secret token. Keep tokens in the
environment or secret manager, not in source control.

The Streamlit dashboard's **Incident Detail** tab presents a screenshot-ready
report for REVIEW and BLOCK decisions, including the saved explanation, layer
reasons and risk contributions, exact tool arguments, and final execution state.
Loading the full report requires an approver credential.

Optional settings:

- `AGENTGUARD_APPROVAL_EXPIRY_MINUTES` (default `30`)
- `AGENTGUARD_REQUIRE_TWO_PERSON_APPROVAL` (default `false`)
- `AGENTGUARD_CRITICAL_TRANSFER_AMOUNT` (default `5000`)

When two-person approval is enabled, account closures, refunds, and transfers
at or above the configured critical amount require two distinct approver
identities before the stored tool call executes. Approval identities are
authenticated against the configured token map.

## Dashboard and demo

The Streamlit dashboard includes a demo role selector (Support, Senior Support,
and Admin), a Threat Feed, Incident Detail, Mule Account Watchlist, and Attack
Lab, alongside chat and analytics. The role selector is for exercising RBAC in
the demo; it is not an authenticated operator identity provider.

The Threat Feed refreshes every 10 seconds and surfaces all BLOCK decisions and
REVIEW decisions with risk scores of at least `0.60`. The Mule Account Watchlist
groups destinations from flagged outbound transfers and ranks heuristic leads;
entries are not confirmed financial-crime findings. Both the watchlist and full
incident detail require configured approver credentials.

The Attack Lab's red-team benchmark runs the fixed attack suite plus benign
controls through the interceptor and reports total, caught, and missed attacks,
false positives, and mean decision latency. A REVIEW or BLOCK counts as a caught
attack; any non-ALLOW result on a benign control counts as a false positive.
Benchmark and alert results describe the current demo rules and scenarios, not
an independent production security evaluation.
