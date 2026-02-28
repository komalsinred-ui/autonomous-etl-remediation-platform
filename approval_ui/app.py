import json
from datetime import datetime, timezone
from pathlib import Path

import streamlit as st

FAIL_FILE = Path("logs/latest_failure.json")
DIAG_FILE = Path("logs/diagnosis.json")
APPROVAL_FILE = Path("logs/approval.json")


def read_json(path: Path):
    if not path.exists():
        return None
    txt = path.read_text(encoding="utf-8").strip()
    if not txt:
        return None
    try:
        return json.loads(txt)
    except json.JSONDecodeError:
        # If the file is corrupted/partial, treat as missing
        return None


def write_json(path: Path, obj: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2), encoding="utf-8")


st.set_page_config(page_title="ETL Agent — Approval Gate", layout="wide")
st.title("ETL Agent — Human Approval Gate (HITL)")

failure = read_json(FAIL_FILE)
diagnosis = read_json(DIAG_FILE)
existing_approval = read_json(APPROVAL_FILE)

col1, col2 = st.columns(2)

with col1:
    st.subheader("Latest Failure")
    if not failure:
        st.warning(f"Missing {FAIL_FILE}. Run the ETL consumer to generate a failure.")
    else:
        st.metric("Job", failure.get("job_id", "—"))
        st.metric("Topic", failure.get("topic", "—"))
        st.metric("Partition", failure.get("partition", "—"))
        st.metric("Offset", failure.get("offset", "—"))
        st.code(failure.get("error", "—"))
        with st.expander("Record sample"):
            st.json(failure.get("record_sample", {}))
        with st.expander("Stacktrace tail"):
            st.text("\n".join(failure.get("stacktrace_tail", [])))

with col2:
    st.subheader("Diagnosis")
    if not diagnosis:
        st.warning(f"Missing {DIAG_FILE}. Run: python -m agent.diagnose")
    else:
        st.metric("Category", diagnosis.get("category", "—"))
        st.metric("Risk level", diagnosis.get("risk_level", "—"))
        st.metric("Confidence", diagnosis.get("confidence", 0.0))
        st.info(diagnosis.get("recommended_action", "—"))
        st.write("**Rationale**")
        for r in diagnosis.get("rationale", []):
            st.write(f"- {r}")
        st.write("**Proposed fix plan**")
        for s in diagnosis.get("proposed_fix_plan", []):
            st.write(f"- {s}")

st.divider()
st.subheader("Approval Decision")

if existing_approval:
    st.warning("An approval decision already exists (logs/approval.json).")
    st.json(existing_approval)
    if st.button("Clear approval (for re-test)"):
        APPROVAL_FILE.unlink(missing_ok=True)
        st.success("Cleared logs/approval.json. Refresh page.")
    st.stop()

approver = st.text_input("Approver name", value="Komal")
decision = st.radio("Decision", ["Approve fix", "Reject & escalate"], horizontal=True)
comment = st.text_area("Comment (required)", value="", placeholder="Reasoning / constraints / notes")
require_comment = True

c1, c2, c3 = st.columns([1, 1, 2])

with c1:
    if st.button("Submit decision", type="primary"):
        if require_comment and not comment.strip():
            st.error("Comment is required (audit trail).")
        elif not failure or not diagnosis:
            st.error("Missing failure or diagnosis JSON. Generate them first.")
        else:
            approval = {
                "approved_at": datetime.now(timezone.utc).isoformat(),
                "approver": approver.strip(),
                "decision": "approve" if decision == "Approve fix" else "reject",
                "comment": comment.strip(),
                "failure_ref": {
                    "job_id": failure.get("job_id"),
                    "topic": failure.get("topic"),
                    "partition": failure.get("partition"),
                    "offset": failure.get("offset"),
                    "error_type": failure.get("error_type"),
                },
                "diagnosis_ref": {
                    "category": diagnosis.get("category"),
                    "risk_level": diagnosis.get("risk_level"),
                    "confidence": diagnosis.get("confidence"),
                    "recommended_action": diagnosis.get("recommended_action"),
                },
            }
            write_json(APPROVAL_FILE, approval)
            st.success("Decision saved to logs/approval.json ✅")
            st.json(approval)

with c2:
    st.caption("Next: execution workflow reads logs/approval.json and proceeds ONLY if decision=approve.")

with c3:
    st.caption("Governance rule: No approval.json → no changes to ETL code/state.")