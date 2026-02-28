cd ~/projects/etl-agent
cat > README.md << 'EOF'
# Autonomous ETL Remediation Platform (HITL Agentic System)

An incident-driven, human-in-the-loop (HITL) agentic system that detects ETL failures, produces a structured diagnosis, proposes remediation, enforces approvals, executes bounded fixes, verifies outcomes, and escalates when automation is unsafe.

This project is built to demonstrate **AI Product Lead** readiness: governance-first agentic design, measurable KPIs, auditability, kill-switches, and a clear path to AWS production deployment.

---

## What this is solving

ETL failures in production are expensive because:
- failures are detected late
- diagnosis is manual and inconsistent
- fixes are applied without guardrails
- “fixes” can introduce silent data corruption

This system reduces **MTTR** while protecting correctness and security by:
- **separating diagnosis, execution, and verification**
- requiring **human approval** for impactful actions
- making every step **auditable and reproducible**
- escalating when automation is unsafe

---

## System Overview

### Components
- **ETL Runtime (`etl_job/etl_consumer.py`)**
  - consumes events (Kafka/Redpanda)
  - writes Bronze + Silver
  - on failure writes `logs/latest_failure.json`

- **Controller / Orchestrator (`controller.py`)**
  - converts failures into incident folders
  - runs diagnosis automatically
  - waits for human decision (approval or escalation)
  - triggers execute + verify when approved
  - updates incident status state machine

- **Diagnosis Agent (`agent/diagnose.py`)**
  - classifies failure category
  - assigns risk + confidence
  - proposes action + plan
  - blocks unsafe automation and produces escalation routing

- **Execution Workflow (`agent/execute_fix.py`)**
  - applies bounded, playbook-style remediation
  - never runs without approval

- **Verification Agent (`agent/verify.py`)**
  - validates remediation results
  - detects duplicates / data-quality issues
  - recommends close or escalation

- **Dashboard (Streamlit) (`dashboard.py`)**
  - incident queue + details
  - approval gate
  - escalation form
  - verification and closure

---

## Incident Lifecycle (State Machine)

`OPEN → DIAGNOSING → AWAITING_APPROVAL → EXECUTING → VERIFYING → READY_TO_CLOSE → CLOSED`

Escalation path:
`OPEN → DIAGNOSING → AWAITING_ESCALATION → ESCALATED`

Verification-fail path:
`... → VERIFYING (fail) → ESCALATED`

All state changes happen via `status.json` per incident.

---

## KPIs (Product Metrics)

- **MTTD** (Mean Time To Detect): failure → incident created
- **MTTR** (Mean Time To Remediate): failure → verification pass
- **Diagnosis Accuracy**: correct category + actionable plan
- **Verification Pass Rate**: % of approved fixes that pass verification
- **Escalation Precision**: % of escalations that were truly not automatable
- **Safety Metrics**:
  - duplicate rate after replay
  - silent corruption indicators (schema + constraints)
  - kill-switch activation rate

---

## Guardrails / Safety Controls

- **HITL Approval required** for impactful actions (replay/rewind, schema changes, production fixes)
- **Kill switch**: disable execution globally (diagnosis + escalation still allowed)
- **Bounded remediation**: cap retries/replay windows
- **Structured logs**: prevent LLM hallucinations; enforce deterministic diagnosis inputs
- **Audit chain**: every decision and artifact is stored per incident folder

---

## Local Setup (WSL + Docker)

### Prereqs
- WSL Ubuntu
- Docker Engine
- Python 3.12 + venv

### Start Kafka (Redpanda) + UI
```bash
cd docker
docker-compose up -d

Kafka UI: http://localhost:8080

Create topic
docker exec -it etl_kafka rpk topic create orders -p 1 -r 1
Run the System (4 terminals)
Terminal A — ETL Consumer
cd ~/projects/etl-agent
source .venv/bin/activate
python -m etl_job.etl_consumer
Terminal B — Controller
cd ~/projects/etl-agent
source .venv/bin/activate
python controller.py
Terminal C — Dashboard
cd ~/projects/etl-agent
source .venv/bin/activate
streamlit run dashboard.py
Terminal D — Produce events / simulate failure

Normal events:

python -m producer.produce_events

Forced failure (via Redpanda CLI):

docker exec -it etl_kafka rpk topic produce orders
{"event_id":"evt_force_001","ts":"2026-02-26T12:45:00Z","order_id":9999,"customer_id":1,"amount":10.0,"currency":"INR","schema_version":2,"force_fail":true}
What’s “AI” here (and why it’s not hype)

This system can run with heuristics locally. In production, GenAI is valuable because:

failures are messy and logs are huge

mapping symptoms → root cause requires context + history

recommended fix plans need to reference playbooks, past incidents, and data contracts

Planned GenAI integration (AWS Bedrock):

LLM-based diagnosis summarization + classification (with structured inputs)

retrieval from runbooks / past incidents (RAG)

deterministic policy engine to enforce constraints and permissions

AWS Production Roadmap (Next)

Redpanda → Amazon MSK

Local files → S3 (Bronze/Silver)

Consumer → Glue / EMR / ECS

Controller → Step Functions + Lambda

Dashboard → Streamlit on ECS / Amplify

Incidents store → DynamoDB

Ticketing escalation → ServiceNow/Jira integration

Model inference → Bedrock

Monitoring → CloudWatch + OpenTelemetry

Repo Structure (simplified)

etl_job/ — ETL consumer + transforms

agent/ — diagnose, execute_fix, verify, close_incident

dashboard.py — Streamlit UI

controller.py — orchestrator

docker/ — Redpanda + Kafka UI

docs/ — ops model, policy matrix, data contracts