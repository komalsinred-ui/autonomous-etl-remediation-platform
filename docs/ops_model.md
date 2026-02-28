# ETL Agent Operating Model (HITL)

## Goal
Reduce time to detect, diagnose, and remediate ETL failures while preventing unsafe automated changes in production.

## Actors
- **ETL Runtime (Job/Consumer)**: runs ETL, writes `failure.json` when a run fails.
- **Controller (Orchestrator)**: creates/updates incidents, runs agents, enforces policy gates, moves incident state.
- **Diagnosis Agent**: classifies failure, sets risk/confidence, proposes next action (never executes fixes).
- **Human Approver (HITL)**: approves/rejects remediation or escalates to another team.
- **Execution Workflow**: applies bounded, playbook-based remediation only after approval.
- **Verification Agent**: validates remediation and detects silent data corruption.
- **Ticketing/Escalation (Prod)**: ServiceNow/Jira/PagerDuty (stubbed locally).

## Incident States (single source of truth = status.json)
- `OPEN` — failure ingested
- `DIAGNOSING` — diagnosis running
- `AWAITING_APPROVAL` — diagnosis done; eligible for human approval path
- `EXECUTING` — remediation workflow running
- `VERIFYING` — verification running
- `READY_TO_CLOSE` — verification pass; human can close
- `AWAITING_ESCALATION` — diagnosis says no safe automation; needs escalation action
- `ESCALATED` — escalation recorded (ticket created/routed)
- `EXECUTION_FAILED` — remediation workflow errored; requires escalation
- `CLOSED` — closed by human

## State Transition Rules
Only the **Controller** may change state. UI writes decision artifacts; Controller reacts.

### Normal (Approval) Path
1. ETL fails → Controller creates incident → `OPEN`
2. Controller runs diagnosis → `DIAGNOSING` → writes `diagnosis.json`
3. If remediation is allowed by policy → `AWAITING_APPROVAL`
4. Human approves → UI writes `approval.json`
5. Controller runs execution → `EXECUTING` → writes `execution.json`
6. Controller runs verification → `VERIFYING` → writes `verification.json`
7. If verification pass → `READY_TO_CLOSE`
8. Human closes → UI writes `closure.json` → Controller sets `CLOSED`

### Escalation Path
- If diagnosis is not safely actionable OR confidence too low OR blast radius too high:
  - Controller sets `AWAITING_ESCALATION`
  - Human escalates → UI writes `escalation.json`
  - Controller sets `ESCALATED`

### Verification-Failed Path
- If verification fails after approved remediation:
  - Controller sets `ESCALATED` (or `AWAITING_ESCALATION` depending on your policy)
  - Human routes to appropriate team (ticketing)

## Human-in-the-loop (HITL) Policy
- The system may **diagnose**, **propose**, **route**, and **verify** autonomously.
- The system must **not** apply production-impacting fixes without **explicit approval**.
- Approval is required for:
  - offset rewinds/resets
  - schema mappings/transform changes
  - reprocessing/replay beyond bounded window
  - any action with possible downstream data impact

## Auditability Guarantees
Each incident folder contains an append-only chain of artifacts:
`failure → diagnosis → (approval|escalation) → execution → verification → closure`

The dashboard must render these artifacts and the current status deterministically.