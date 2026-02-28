# ETL Agent Data Contracts (Incident Artifacts)

## Folder Layout
Each incident lives in:
`logs/incidents/INC-xxxxxx/`

Artifacts are JSON and must be valid at all times (write atomically).

---

## 1) failure.json (written by ETL runtime)
Required fields:
- job_id: string
- env: string (dev/test/prod)
- run_ts: ISO-8601 UTC string
- topic: string (if streaming)
- partition: int
- offset: int
- error_type: string
- error: string
- record_sample: object (redacted)
- stacktrace_tail: string[] (last N lines)
Optional:
- run_id: string
- upstream_schema_version: int
- downstream_targets: string[]

---

## 2) diagnosis.json (written by Diagnosis Agent)
Required:
- diagnosed_at: ISO-8601 UTC
- job_id: string
- category: string
- risk_level: LOW|MEDIUM|HIGH
- confidence: float (0..1)
- recommended_action: string (e.g., propose_mapping_update | retry_or_escalate | escalate)
- rationale: string[]
- proposed_fix_plan: string[]
- failure_ref: { topic, partition, offset, error_type }
Optional (when escalation required):
- escalation_reason: string
- routing:
  - target_team: string
  - priority: P1|P2|P3|P4
  - reason_code: string

---

## 3) approval.json (written by UI / Human)
Required:
- approved_at: ISO-8601 UTC
- approver: string
- decision: approve|reject
- comment: string (required)
- incident_id: string

Optional:
- constraints:
  - max_replay_events: int
  - allow_offset_rewind: bool
  - allowed_actions: string[]

---

## 4) execution.json (written by Execution Workflow)
Required:
- executed_at: ISO-8601 UTC
- incident_id: string
- status: success|failed|no_change
- actions_taken: string[]
- artifacts_updated: string[]
Optional:
- reason: string
- bounded_replay: { from_offset, to_offset, events }
- errors: string[]

---

## 5) verification.json (written by Verification Agent)
Required:
- verified_at: ISO-8601 UTC
- incident_id: string
- status: pass|fail
- metrics: object
- reasons: string[]
- recommended_action: close_incident|escalate

Example metrics:
- total_rows: int
- duplicate_event_ids: int
- bad_net_lt_0: int
- bad_disc_lt_0: int
- bad_net_gt_gross: int

---

## 6) escalation.json (written by UI / Human)
Required:
- escalated_at: ISO-8601 UTC
- incident_id: string
- escalator: string
- target_team: string
- priority: P1|P2|P3|P4
- reason_code: string
- comment: string
- context: object (diagnosis + verification summary)

---

## 7) status.json (written by Controller only)
Required:
- updated_at: ISO-8601 UTC
- incident_id: string
- status: one of the defined states
- note: string

---

## 8) closure.json (written by UI / Human)
Required:
- closed_at: ISO-8601 UTC
- incident_id: string
- status: closed
- comment: string

---

## Redaction Rules (must follow)
Never store:
- secrets, tokens, passwords
- raw PII (names, emails, phone) unless masked
- full payloads if they contain sensitive fields (store a sampled + redacted subset)