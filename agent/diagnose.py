import json
from datetime import datetime, timezone
from pathlib import Path

FAIL_FILE = Path("logs/latest_failure.json")
OUT_FILE = Path("logs/diagnosis.json")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _route(team: str, priority: str, reason_code: str) -> dict:
    return {"target_team": team, "priority": priority, "reason_code": reason_code}


def classify_failure(f: dict) -> dict:
    err_raw = (f.get("error") or "")
    err = err_raw.lower()
    err_type_raw = (f.get("error_type") or "")
    err_type = err_type_raw.lower()
    sample = f.get("record_sample") or {}
    stack_tail = "\n".join(f.get("stacktrace_tail") or []).lower()

    # Defaults
    category = "unknown"
    risk = "medium"
    confidence = 0.55
    recommended_action = "escalate"
    rationale = []
    fix_plan = []

    automation_decision = {
        "safety_to_act": "unsafe",         # safe | gated | unsafe
        "remediation_type": "manual",      # auto_fix | guided_fix | manual | retry_only | ignore
        "why": "No known safe remediation."
    }
    routing = _route("PLATFORM_TEAM", "P3", "NO_PLAYBOOK_MATCH")

    # --- 1) Access/Security ---
    if ("accessdenied" in err) or ("permission" in err) or ("unauthorized" in err):
        category = "access_security"
        risk = "high"
        confidence = 0.85
        recommended_action = "escalate"
        rationale.append("Access/security related failure (permission/unauthorized pattern).")

        automation_decision = {
            "safety_to_act": "unsafe",
            "remediation_type": "manual",
            "why": "Never auto-change IAM/ACLs; requires security review."
        }
        routing = _route("SECURITY_TEAM", "P1", "AUTOMATION_NOT_ALLOWED")

    # --- 2) Forced demo failure ---
    elif ("forced failure for demo" in err) or (sample.get("force_fail") is True):
        category = "forced_demo_failure"
        risk = "low"
        confidence = 0.99
        recommended_action = "escalate"
        rationale.append("Failure was intentionally forced for demo via force_fail=true.")
        rationale.append("No automated remediation should run for a forced-demo incident.")

        automation_decision = {
            "safety_to_act": "unsafe",
            "remediation_type": "manual",
            "why": "Test signal; remediation is intentionally blocked."
        }
        routing = _route("ETL_OWNER", "P4", "AUTOMATION_NOT_ALLOWED")

    # --- 3) Schema drift ---
    elif ("schema drift" in err) or ("schema_version=2" in err) or ("unexpected field" in err):
        category = "schema_drift"
        risk = "high"
        confidence = 0.92
        recommended_action = "propose_mapping_update"
        rationale.append("Error indicates schema drift / new field introduced.")
        if "discount" in json.dumps(sample).lower():
            rationale.append("Record sample contains new field 'discount'.")

        automation_decision = {
            "safety_to_act": "gated",
            "remediation_type": "guided_fix",
            "why": "Schema changes can cause silent corruption; require human approval + verification."
        }
        routing = _route("DATA_TEAM", "P2", "HIGH_BLAST_RADIUS")

        fix_plan = [
            "Update transform to accept schema_version=2 (add discount field handling).",
            "Ensure idempotent write strategy using event_id (prevent duplicates on replay).",
            "Replay from last safe offset (bounded) OR re-run consumer from earliest in dev.",
            "Run verification: schema checks + row-count + duplicate event_id check."
        ]

    # --- 4) Connectivity ---
    elif ("timeout" in err) or ("connection refused" in err) or ("could not connect" in err):
        category = "infra_connectivity"
        risk = "medium"
        confidence = 0.75
        recommended_action = "retry_or_escalate"
        rationale.append("Connectivity/timeout pattern detected (infra/network).")

        automation_decision = {
            "safety_to_act": "safe",
            "remediation_type": "retry_only",
            "why": "Bounded retry is safe; escalate if persistent."
        }
        routing = _route("PLATFORM_TEAM", "P3", "REPEATED_FAILURE")

        fix_plan = [
            "Retry with exponential backoff (bounded).",
            "Check broker/service health and DNS.",
            "Escalate if retries exceed threshold or blast radius is high."
        ]

    diagnosis = {
        "diagnosed_at": utc_now(),
        "job_id": f.get("job_id"),
        "category": category,
        "risk_level": risk,
        "confidence": confidence,
        "recommended_action": recommended_action,
        "rationale": rationale,
        "proposed_fix_plan": fix_plan,
        "automation_decision": automation_decision,
        "routing": routing,
        "failure_ref": {
            "topic": f.get("topic"),
            "partition": f.get("partition"),
            "offset": f.get("offset"),
            "error_type": f.get("error_type"),
        },
    }

    # Add escalation details when escalation is required
    if recommended_action == "escalate":
        diagnosis["escalation_reason"] = (
            f"Automation blocked. reason_code={routing['reason_code']} "
            f"error_type={err_type_raw}"
        )
        diagnosis["escalation_context"] = {
            "error": err_raw,
            "error_type": f.get("error_type"),
            "topic": f.get("topic"),
            "partition": f.get("partition"),
            "offset": f.get("offset"),
            "job_id": f.get("job_id"),
        }

    return diagnosis


def main():
    if not FAIL_FILE.exists():
        raise FileNotFoundError(f"Missing {FAIL_FILE}. Run ETL to generate failure first.")

    failure = json.loads(FAIL_FILE.read_text(encoding="utf-8"))
    diagnosis = classify_failure(failure)

    OUT_FILE.write_text(json.dumps(diagnosis, indent=2), encoding="utf-8")
    print(f"Wrote {OUT_FILE}")


if __name__ == "__main__":
    main()