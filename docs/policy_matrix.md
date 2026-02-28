# ETL Agent Policy Matrix (Risk vs Confidence vs Permission)

## Key Concepts (do not mix these)
### Risk Level (Impact if wrong)
- **LOW**: dev/test only, reversible, no downstream consumers
- **MEDIUM**: limited blast radius; non-prod shared env or bounded prod impact
- **HIGH**: production data correctness/security/compliance/finance/customer impact

### Confidence (How sure the diagnosis is)
- High: >= 0.90
- Medium: 0.70–0.89
- Low: < 0.70

### Automation Permission (What is allowed to execute)
This is the policy decision. An incident can be LOW risk but still not safe to auto-fix if no playbook exists.

## Failure Categories (5 common ETL failure categories)
1. **schema_drift** — upstream contract change (new/removed/renamed fields)
2. **infra_connectivity** — network/timeouts/DNS/broker unreachable
3. **access_security** — auth failures, permission denied, secrets/roles issues
4. **resource_exhaustion** — OOM, disk full, throttle, quota limits
5. **data_quality_integrity** — constraint failures, duplicates, invalid ranges, silent corruption risk

## Never Auto-Fix (hard policy)
These require escalation or explicit approval with strict guardrails:
- **access_security** (privileges/secrets)
- **code_bug** (requires code change + review)
- **schema_drift in prod** unless a pre-approved schema registry/contract workflow exists
- **offset resets/rewinds in prod** without approval (duplicate processing risk)
- any action with **HIGH blast radius** or unknown downstream effects

## Default Policy Table
| Category | Typical Risk | Default Action | Why |
|---|---:|---|---|
| schema_drift | HIGH | propose + HITL | can cause silent data corruption downstream |
| infra_connectivity | MED | retry (bounded) then escalate | retries safe if capped; persistent issues need platform |
| access_security | HIGH | escalate | security posture + least privilege |
| resource_exhaustion | MED | propose + HITL | scaling costs + stability; needs human approval |
| data_quality_integrity | MED/HIGH | verify-first, then propose | correctness risks; must validate before closing |

## Decision Rules (Recommended Action)
Diagnosis outputs:
- `recommended_action = propose_mapping_update` (or similar) → go to `AWAITING_APPROVAL`
- `recommended_action = retry_or_escalate` → controller may retry bounded times, else escalate
- `recommended_action = escalate` → go to `AWAITING_ESCALATION` with routing info

## Escalation Triggers (even if risk is LOW)
- no known playbook / `NO_PLAYBOOK_MATCH`
- confidence < 0.70
- verification failed
- repeated failure within N minutes
- blast radius exceeds threshold
- any security-related signal

## Kill Switch
At any time, disable:
- execution workflow
- offset rewind/replay
- retries beyond 1
When kill switch is ON, the system can still diagnose + escalate, but not execute.