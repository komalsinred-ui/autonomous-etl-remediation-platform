import json
from datetime import datetime, timezone
from pathlib import Path

APPROVAL_FILE = Path("logs/approval.json")
DIAG_FILE = Path("logs/diagnosis.json")
VERIFY_FILE = Path("logs/verification.json")
CLOSURE_FILE = Path("logs/closure.json")

def read_json(p: Path) -> dict:
    if not p.exists():
        raise FileNotFoundError(f"Missing {p}")
    return json.loads(p.read_text(encoding="utf-8"))

def write_json(p: Path, obj: dict):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2), encoding="utf-8")

def main():
    approval = read_json(APPROVAL_FILE)
    diag = read_json(DIAG_FILE)
    verify = read_json(VERIFY_FILE)

    if approval.get("decision") != "approve":
        raise SystemExit("Cannot close: approval decision is not 'approve'.")
    if verify.get("status") != "pass":
        raise SystemExit("Cannot close: verification status is not 'pass'.")

    closure = {
        "closed_at": datetime.now(timezone.utc).isoformat(),
        "status": "closed",
        "summary": {
            "job_id": approval.get("failure_ref", {}).get("job_id"),
            "category": diag.get("category"),
            "risk_level": diag.get("risk_level"),
            "confidence": diag.get("confidence"),
        },
        "audit_chain": {
            "approval": approval,
            "diagnosis": diag,
            "verification": verify,
        },
        "final_action": "incident_closed_after_successful_verification",
    }

    write_json(CLOSURE_FILE, closure)
    print(f"Wrote {CLOSURE_FILE}")

if __name__ == "__main__":
    main()