# approval_ui/dashboard.py
import json
from datetime import datetime, timezone
from pathlib import Path

import streamlit as st

INCIDENTS = Path("logs/incidents")
INDEX = INCIDENTS / "index.json"
ESCALATION_FILE = "escalation.json"


def read_json(p: Path):
    if not p.exists():
        return None
    txt = p.read_text(encoding="utf-8").strip()
    if not txt:
        return None
    try:
        return json.loads(txt)
    except json.JSONDecodeError:
        # File may be mid-write; treat as missing rather than crashing UI
        return None


def write_json(p: Path, obj: dict):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2), encoding="utf-8")


def utc_now():
    return datetime.now(timezone.utc).isoformat()


st.set_page_config(page_title="ETL Agent Dashboard", layout="wide")
st.title("ETL Agent Dashboard")

idx = read_json(INDEX) or {"incidents": []}
incidents = idx.get("incidents", [])

if not incidents:
    st.info("No incidents yet. Generate a failure (etl_consumer) and keep controller running.")
    st.stop()

# Summary tiles
statuses = {}
for inc in incidents:
    s = inc.get("status", "UNKNOWN")
    statuses[s] = statuses.get(s, 0) + 1

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Total", len(incidents))
c2.metric("Awaiting approval", statuses.get("AWAITING_APPROVAL", 0))
c3.metric("Awaiting escalation", statuses.get("AWAITING_ESCALATION", 0))
c4.metric("Ready to close", statuses.get("READY_TO_CLOSE", 0))
c5.metric("Escalated", statuses.get("ESCALATED", 0))

st.divider()

# List incidents
st.subheader("Incidents Queue")
table_rows = []
for inc in reversed(incidents):
    table_rows.append(
        {
            "incident_id": inc.get("incident_id"),
            "job_id": inc.get("job_id"),
            "status": inc.get("status"),
            "category": inc.get("category"),
            "risk": inc.get("risk"),
            "confidence": inc.get("confidence"),
            "created_at": inc.get("created_at"),
        }
    )

st.dataframe(table_rows, use_container_width=True, hide_index=True)

selected = st.selectbox(
    "Select incident",
    [r["incident_id"] for r in table_rows],
    key="select_incident",
)

inc_path = INCIDENTS / selected
failure = read_json(inc_path / "failure.json")
diag = read_json(inc_path / "diagnosis.json")
approval = read_json(inc_path / "approval.json")
verification = read_json(inc_path / "verification.json")
status_obj = read_json(inc_path / "status.json")
escalation = read_json(inc_path / ESCALATION_FILE)

st.divider()
st.subheader(f"Incident Detail — {selected}")

# ---- Status banner ----
st_state = (status_obj or {}).get("status", "UNKNOWN")
if st_state in ("AWAITING_APPROVAL", "OPEN", "DIAGNOSING", "AWAITING_ESCALATION"):
    st.warning(f"Status: {st_state}")
elif st_state in ("READY_TO_CLOSE", "CLOSED"):
    st.success(f"Status: {st_state}")
elif st_state in ("ESCALATED", "EXECUTION_FAILED"):
    st.error(f"Status: {st_state}")
else:
    st.info(f"Status: {st_state}")

note = (status_obj or {}).get("note", "")
if note:
    st.caption(note)

# ---- Top metrics row ----
m1, m2, m3, m4 = st.columns(4)
m1.metric("Job", (failure or {}).get("job_id", "—"))
m2.metric("Category", (diag or {}).get("category", "—"))
m3.metric("Risk", (diag or {}).get("risk_level", "—"))
m4.metric("Confidence", (diag or {}).get("confidence", 0.0) if diag else 0.0)

# ---- Failure card ----
st.write("### Failure Summary")
err = (failure or {}).get("error", "—")
err_type = (failure or {}).get("error_type", "—")
topic = (failure or {}).get("topic", "—")
part = (failure or {}).get("partition", "—")
offset = (failure or {}).get("offset", "—")

st.write(f"**Error**: `{err_type}` — {err}")
st.write(f"**Kafka position**: topic `{topic}`, partition `{part}`, offset `{offset}`")

with st.expander("Record sample (raw)"):
    st.json((failure or {}).get("record_sample", {}))

# ---- Diagnosis card ----
st.write("### Diagnosis")
recommended = (diag or {}).get("recommended_action", "")
requires_escalation = (recommended == "escalate")
already_escalated = (st_state == "ESCALATED") or bool(escalation)

if requires_escalation:
    st.error("Automation blocked: escalation required.")
    st.write("**Reason:**", (diag or {}).get("escalation_reason", "No reason provided"))
else:
    st.success(f"Recommended action: {recommended or '—'}")

rationale = (diag or {}).get("rationale", []) or []
if rationale:
    st.write("**Rationale**")
    for r in rationale:
        st.write(f"- {r}")

plan = (diag or {}).get("proposed_fix_plan", []) or []
if plan:
    st.write("**Proposed fix plan**")
    for s in plan:
        st.write(f"- {s}")

with st.expander("Diagnosis (raw JSON)"):
    st.json(diag or {})

# ---- Escalation section (UI writes escalation.json ONLY; controller owns status.json) ----
st.write("### Escalation")

if escalation:
    st.error("Escalation submitted ✅")
    e1, e2, e3 = st.columns(3)
    e1.metric("Target team", escalation.get("target_team", "—"))
    e2.metric("Priority", escalation.get("priority", "—"))
    e3.metric("Reason code", escalation.get("reason_code", "—"))
    st.write(f"**Comment**: {escalation.get('comment','')}")
    with st.expander("Escalation (raw JSON)"):
        st.json(escalation)
else:
    if requires_escalation and not already_escalated:
        st.warning("This incident requires escalation. Submit to route it to the right team.")
        default_team = ((diag or {}).get("routing") or {}).get("target_team", "DATA_TEAM")
        default_priority = ((diag or {}).get("routing") or {}).get("priority", "P3")
        default_reason_code = ((diag or {}).get("routing") or {}).get("reason_code", "NO_PLAYBOOK_MATCH")

        teams = ["DATA_TEAM", "ETL_OWNER", "PLATFORM_TEAM", "SECURITY_TEAM"]
        prios = ["P1", "P2", "P3", "P4"]
        reason_codes = [
            "AUTOMATION_NOT_ALLOWED",
            "NO_PLAYBOOK_MATCH",
            "LOW_CONFIDENCE",
            "HIGH_BLAST_RADIUS",
            "VERIFICATION_FAILED",
            "REPEATED_FAILURE",
        ]

        team = st.selectbox(
            "Target team",
            teams,
            index=teams.index(default_team) if default_team in teams else 0,
            key=f"esc_team_{selected}",
        )
        priority = st.selectbox(
            "Priority",
            prios,
            index=prios.index(default_priority) if default_priority in prios else 2,
            key=f"esc_priority_{selected}",
        )
        reason_code = st.selectbox(
            "Reason code",
            reason_codes,
            index=reason_codes.index(default_reason_code) if default_reason_code in reason_codes else 1,
            key=f"esc_reason_{selected}",
        )
        comment = st.text_area(
            "Escalation comment (required)",
            value=(diag or {}).get("escalation_reason", "Escalating for human investigation."),
            key=f"esc_comment_{selected}",
        )

        if st.button("Escalate incident", type="primary", key=f"esc_btn_{selected}"):
            if not comment.strip():
                st.error("Escalation comment required.")
            else:
                obj = {
                    "escalated_at": utc_now(),
                    "incident_id": selected,
                    "target_team": team,
                    "priority": priority,
                    "reason_code": reason_code,
                    "comment": comment.strip(),
                    "context": {
                        "job_id": (failure or {}).get("job_id"),
                        "diagnosis": (diag or {}).get("category"),
                        "risk_level": (diag or {}).get("risk_level"),
                        "confidence": (diag or {}).get("confidence"),
                        "verification": (verification or {}).get("status"),
                        "verification_reasons": (verification or {}).get("reasons", []),
                    },
                }
                write_json(inc_path / ESCALATION_FILE, obj)
                st.success("Escalation submitted. Controller will mark incident ESCALATED.")
                st.rerun()
    else:
        st.info("No escalation required for this incident.")

# ---- Approval section ----
st.write("### Approval")

if requires_escalation:
    st.info("Approval disabled because this incident requires escalation.")
else:
    if approval:
        st.success("Approval exists")
        a1, a2, a3 = st.columns(3)
        a1.metric("Decision", approval.get("decision", "—"))
        a2.metric("Approver", approval.get("approver", "—"))
        a3.metric("Approved at", approval.get("approved_at", "—"))
        st.write(f"**Comment**: {approval.get('comment','')}")
        with st.expander("Approval (raw JSON)"):
            st.json(approval)
    else:
        st.warning("No approval yet")
        approver = st.text_input("Approver", value="Komal", key=f"approver_{selected}")
        decision = st.radio("Decision", ["approve", "reject"], horizontal=True, key=f"decision_{selected}")
        comment = st.text_area(
            "Comment (required)",
            value="Approve in dev only. Require verification",
            key=f"comment_{selected}",
        )

        if st.button("Submit approval", type="primary", key=f"approve_btn_{selected}"):
            if not comment.strip():
                st.error("Comment required.")
            else:
                obj = {
                    "approved_at": utc_now(),
                    "approver": approver.strip(),
                    "decision": decision,
                    "comment": comment.strip(),
                    "incident_id": selected,
                }
                write_json(inc_path / "approval.json", obj)
                st.success("Saved approval.json. Controller will auto-run execute + verify.")
                st.rerun()

# ---- Verification section ----
st.write("### Verification")
if verification:
    v_state = verification.get("status", "—")
    if v_state == "pass":
        st.success("Verification PASSED ✅")
    else:
        st.error("Verification FAILED ❌")

    vm = verification.get("metrics", {}) or {}
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Rows", vm.get("total_rows", "—"))
    c2.metric("Dup event_id", vm.get("duplicate_event_ids", "—"))
    c3.metric("net<0", vm.get("bad_net_lt_0", "—"))
    c4.metric("net>gross", vm.get("bad_net_gt_gross", "—"))

    with st.expander("Verification (raw JSON)"):
        st.json(verification)
else:
    if requires_escalation:
        st.info("Verification will not run because incident requires escalation.")
    else:
        st.info("No verification yet (will run after approval).")

# ---- Close incident ----
st.write("### Close Incident")
if status_obj and status_obj.get("status") == "READY_TO_CLOSE":
    close_comment = st.text_input(
        "Closure comment",
        value="Verified pass. Closing incident.",
        key=f"close_comment_{selected}",
    )
    if st.button("Close incident", key=f"close_btn_{selected}"):
        closure = {
            "closed_at": utc_now(),
            "status": "closed",
            "comment": close_comment.strip(),
            "incident_id": selected,
        }
        write_json(inc_path / "closure.json", closure)
        # NOTE: UI may close the incident locally for demo. Controller could also promote this.
        write_json(
            inc_path / "status.json",
            {
                "incident_id": selected,
                "status": "CLOSED",
                "note": "Closed by human from dashboard",
                "updated_at": utc_now(),
            },
        )
        st.success("Closed. Refresh list.")
        st.rerun()
elif status_obj and status_obj.get("status") == "CLOSED":
    st.success("Incident is CLOSED ✅")
elif status_obj and status_obj.get("status") == "ESCALATED":
    st.error("Incident is ESCALATED — closure must happen in external workflow (ticket/on-call).")
else:
    st.info("Not ready to close yet (verification must pass).")