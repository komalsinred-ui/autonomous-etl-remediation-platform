import json
from datetime import datetime, timezone
from pathlib import Path

APPROVAL_FILE = Path("logs/approval.json")
DIAG_FILE = Path("logs/diagnosis.json")
EXEC_FILE = Path("logs/execution.json")

ETL_FILE = Path("etl_job/etl_consumer.py")

FAIL_MARKER = "INTENTIONAL FAILURE: fail as soon as schema v2 appears"
FAIL_LINE = 'raise ValueError("Schema drift detected: schema_version=2 introduced new field(s)")'

def read_json(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))

def write_json(p: Path, obj: dict):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2), encoding="utf-8")

def main():
    if not APPROVAL_FILE.exists():
        raise SystemExit("No logs/approval.json found. Execution blocked (HITL required).")
    approval = read_json(APPROVAL_FILE)
    if approval.get("decision") != "approve":
        raise SystemExit("Approval decision is not 'approve'. Execution blocked.")

    if not DIAG_FILE.exists():
        raise SystemExit("Missing logs/diagnosis.json. Run diagnosis first.")
    diag = read_json(DIAG_FILE)
    if diag.get("category") != "schema_drift":
        raise SystemExit(f"Unsupported diagnosis category: {diag.get('category')}")

    if not ETL_FILE.exists():
        raise SystemExit(f"Missing {ETL_FILE}")

    txt = ETL_FILE.read_text(encoding="utf-8")

    if FAIL_LINE not in txt:
        # Already fixed or different code
        exec_event = {
            "executed_at": datetime.now(timezone.utc).isoformat(),
            "status": "no_change",
            "reason": "Expected failure line not found; ETL may already be patched.",
        }
        write_json(EXEC_FILE, exec_event)
        print("No change applied. (Maybe already fixed.)")
        return

    # Replace only the raise line with a log notice (minimal safe patch)
    patched = txt.replace(
        FAIL_LINE,
        'log("NOTICE: schema_version>=2 detected (schema drift). Proceeding with v2 transform.")'
    )

    ETL_FILE.write_text(patched, encoding="utf-8")

    exec_event = {
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "status": "patched",
        "patch": {
            "file": str(ETL_FILE),
            "replaced": FAIL_LINE,
            "with": "log(NOTICE...)",
        },
        "approval_ref": {
            "approved_at": approval.get("approved_at"),
            "approver": approval.get("approver"),
            "comment": approval.get("comment"),
        },
        "diagnosis_ref": {
            "category": diag.get("category"),
            "risk_level": diag.get("risk_level"),
            "confidence": diag.get("confidence"),
        },
    }
    write_json(EXEC_FILE, exec_event)
    print(f"Patched {ETL_FILE}. Wrote {EXEC_FILE}")

if __name__ == "__main__":
    main()