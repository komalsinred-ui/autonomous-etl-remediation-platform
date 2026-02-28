import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys

ROOT = Path(".")
LOGS = ROOT / "logs"
INCIDENTS = LOGS / "incidents"

LATEST_FAILURE = LOGS / "latest_failure.json"

# Single-latest artifacts (legacy)
LATEST_DIAG = LOGS / "diagnosis.json"
LATEST_APPROVAL = LOGS / "approval.json"
LATEST_EXEC = LOGS / "execution.json"
LATEST_VERIFY = LOGS / "verification.json"
LATEST_CLOSURE = LOGS / "closure.json"

INDEX_FILE = INCIDENTS / "index.json"
POLL_SECONDS = 2


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def read_json(p: Path):
    if not p.exists():
        return None
    txt = p.read_text(encoding="utf-8").strip()
    if not txt:
        return None
    try:
        return json.loads(txt)
    except json.JSONDecodeError:
        # file may be mid-write; treat as missing for this poll cycle
        return None


def write_json(p: Path, obj: dict):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2), encoding="utf-8")


def load_index():
    idx = read_json(INDEX_FILE)
    if not idx:
        return {"next_id": 1, "incidents": []}
    if "incidents" not in idx:
        idx["incidents"] = []
    if "next_id" not in idx:
        idx["next_id"] = 1
    return idx


def save_index(idx: dict):
    write_json(INDEX_FILE, idx)


def next_incident_id(idx: dict) -> str:
    n = int(idx.get("next_id", 1))
    idx["next_id"] = n + 1
    return f"INC-{n:06d}"


def incident_dir(inc_id: str) -> Path:
    return INCIDENTS / inc_id


def status_file(inc_id: str) -> Path:
    return incident_dir(inc_id) / "status.json"


def get_status(inc_id: str) -> str:
    st = read_json(status_file(inc_id)) or {}
    return st.get("status", "OPEN")


def set_status(inc_id: str, status: str, note: str = ""):
    # Avoid noisy rewrites
    current = read_json(status_file(inc_id)) or {}
    if current.get("status") == status and (not note or current.get("note") == note):
        return

    st = {
        "incident_id": inc_id,
        "status": status,
        "note": note,
        "updated_at": utc_now(),
    }
    write_json(status_file(inc_id), st)


def run_module(mod: str):
    # Runs: python -m <mod> using the same interpreter (venv-safe)
    subprocess.run([sys.executable, "-m", mod], check=True)


def ingest_latest_failure_into_incident(idx: dict) -> str | None:
    """
    If latest_failure.json exists and is new (by signature), create a new incident.
    """
    if not LATEST_FAILURE.exists():
        return None

    failure = read_json(LATEST_FAILURE)
    if not failure:
        return None

    signature = (
        f"{failure.get('job_id')}|{failure.get('topic')}|{failure.get('partition')}|"
        f"{failure.get('offset')}|{failure.get('error_type')}|{failure.get('error')}"
    )

    for inc in idx["incidents"]:
        if inc.get("signature") == signature:
            return None

    inc_id = next_incident_id(idx)
    inc_path = incident_dir(inc_id)
    inc_path.mkdir(parents=True, exist_ok=True)

    shutil.copy2(LATEST_FAILURE, inc_path / "failure.json")

    set_status(inc_id, "OPEN", "Failure ingested; awaiting diagnosis")

    idx["incidents"].append(
        {
            "incident_id": inc_id,
            "created_at": utc_now(),
            "job_id": failure.get("job_id"),
            "category": None,
            "risk": None,
            "confidence": None,
            "status": "OPEN",
            "signature": signature,
        }
    )
    save_index(idx)
    return inc_id


def refresh_incident_summary(idx: dict, inc_id: str):
    inc_path = incident_dir(inc_id)
    diag = read_json(inc_path / "diagnosis.json")
    st = read_json(inc_path / "status.json")

    for inc in idx["incidents"]:
        if inc["incident_id"] == inc_id:
            if st:
                inc["status"] = st.get("status", inc.get("status"))
            if diag:
                inc["category"] = diag.get("category")
                inc["risk"] = diag.get("risk_level")
                inc["confidence"] = diag.get("confidence")
            break

    save_index(idx)


def maybe_run_diagnosis(idx: dict, inc_id: str):
    inc_path = incident_dir(inc_id)
    if (inc_path / "diagnosis.json").exists():
        return

    # Sync incident failure -> logs/latest_failure.json for existing diagnose module
    shutil.copy2(inc_path / "failure.json", LATEST_FAILURE)

    set_status(inc_id, "DIAGNOSING", "Running diagnosis agent")
    run_module("agent.diagnose")

    if not LATEST_DIAG.exists():
        # if diagnose didn't write, keep as diagnosing (or open) and retry next cycle
        set_status(inc_id, "OPEN", "Diagnosis did not produce output; will retry")
        return

    shutil.copy2(LATEST_DIAG, inc_path / "diagnosis.json")

    diag = read_json(inc_path / "diagnosis.json") or {}
    recommended = diag.get("recommended_action", "")

    if recommended == "escalate":
        set_status(inc_id, "AWAITING_ESCALATION", "Diagnosis requires escalation; waiting human escalation")
    else:
        diag = read_json(inc_path / "diagnosis.json") or {}
        if diag.get("recommended_action") == "escalate":
            set_status(inc_id, "AWAITING_ESCALATION", "Diagnosis requires escalation (no safe remediation).")
        else:
            set_status(inc_id, "AWAITING_APPROVAL", "Diagnosis ready; waiting human approval")

    refresh_incident_summary(idx, inc_id)


def maybe_promote_escalation(idx: dict, inc_id: str):
    """
    If escalation.json exists (written by dashboard), mark status ESCALATED.
    """
    inc_path = incident_dir(inc_id)
    esc = read_json(inc_path / "escalation.json")
    if not esc:
        return
    set_status(inc_id, "ESCALATED", "Escalated by human; handoff to on-call / ticketing")
    refresh_incident_summary(idx, inc_id)


def incident_requires_escalation(inc_id: str) -> bool:
    inc_path = incident_dir(inc_id)
    diag = read_json(inc_path / "diagnosis.json") or {}
    return diag.get("recommended_action") == "escalate"


def maybe_run_execution_and_verification(idx: dict, inc_id: str):
    """
    If approved, run execute_fix and verify. DO NOT run for escalation-required incidents.
    """
    if incident_requires_escalation(inc_id):
        # Never run auto-fix for escalation-required incidents
        return

    inc_path = incident_dir(inc_id)
    approval = read_json(inc_path / "approval.json")
    if not approval or approval.get("decision") != "approve":
        return

    # execution
    if not (inc_path / "execution.json").exists():
        set_status(inc_id, "EXECUTING", "Running execution workflow")

        # Sync approval+diagnosis into legacy locations for execute_fix
        shutil.copy2(inc_path / "approval.json", LATEST_APPROVAL)
        shutil.copy2(inc_path / "diagnosis.json", LATEST_DIAG)

        try:
            run_module("agent.execute_fix")
        except Exception as e:
            set_status(inc_id, "EXECUTION_FAILED", f"Execution failed: {e}")
            refresh_incident_summary(idx, inc_id)
            return

        if LATEST_EXEC.exists():
            shutil.copy2(LATEST_EXEC, inc_path / "execution.json")

    # verification
    if not (inc_path / "verification.json").exists():
        set_status(inc_id, "VERIFYING", "Running verification agent")
        try:
            run_module("agent.verify")
        except Exception as e:
            set_status(inc_id, "AWAITING_ESCALATION", f"Verification crashed; needs escalation. err={e}")
            refresh_incident_summary(idx, inc_id)
            return

        if LATEST_VERIFY.exists():
            shutil.copy2(LATEST_VERIFY, inc_path / "verification.json")

    ver = read_json(inc_path / "verification.json")
    if ver and ver.get("status") == "pass":
        set_status(inc_id, "READY_TO_CLOSE", "Verification passed; human can close")
    else:
        # Keep it actionable: not escalated yet, waiting for human escalation action
        reasons = (ver or {}).get("reasons", [])
        note = "Verification failed; escalation required."
        if reasons:
            note += " Reasons: " + "; ".join(reasons[:3])
        set_status(inc_id, "AWAITING_ESCALATION", note)

    refresh_incident_summary(idx, inc_id)


def main():
    INCIDENTS.mkdir(parents=True, exist_ok=True)
    idx = load_index()

    print("Controller started. Polling for failures...")

    while True:
        idx = load_index()

        new_id = ingest_latest_failure_into_incident(idx)
        if new_id:
            print(f"Ingested new incident: {new_id}")

        for inc in list(idx["incidents"]):
            inc_id = inc["incident_id"]
            inc_path = incident_dir(inc_id)
            inc_path.mkdir(parents=True, exist_ok=True)

            status = get_status(inc_id)

            # 1) If diagnosis not present, run it
            if status in {"OPEN", "DIAGNOSING"}:
                maybe_run_diagnosis(idx, inc_id)
                status = get_status(inc_id)

            # 2) If awaiting escalation, check if human escalated
            if status in {"AWAITING_ESCALATION"}:
                maybe_promote_escalation(idx, inc_id)
                continue

            # 3) If already escalated or closed, do nothing
            if status in {"ESCALATED", "CLOSED"}:
                continue

            # 4) If awaiting approval or mid-run, try execute+verify
            if status in {"AWAITING_APPROVAL", "EXECUTING", "VERIFYING", "EXECUTION_FAILED"}:
                maybe_run_execution_and_verification(idx, inc_id)

        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()