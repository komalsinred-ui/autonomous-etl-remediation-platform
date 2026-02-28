import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

SILVER_DIR = Path("storage/silver")
VERIFY_FILE = Path("logs/verification.json")

REQUIRED_COLS = [
    "event_id",
    "ts",
    "order_id",
    "customer_id",
    "gross_amount",
    "discount",
    "net_amount",
    "currency",
    "schema_version",
]

def latest_parquet_file() -> Path | None:
    files = sorted(SILVER_DIR.glob("*.parquet"), key=lambda p: p.stat().st_mtime, reverse=True)
    return files[0] if files else None

def write_json(path: Path, obj: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2), encoding="utf-8")

def main():
    SILVER_DIR.mkdir(parents=True, exist_ok=True)
    fp = latest_parquet_file()

    if not fp:
        write_json(VERIFY_FILE, {
            "verified_at": datetime.now(timezone.utc).isoformat(),
            "status": "fail",
            "reason": "No silver parquet found in storage/silver",
            "recommended_action": "escalate",
        })
        print(f"No parquet found. Wrote {VERIFY_FILE}")
        return

    table = pq.read_table(fp)
    df = table.to_pandas()

    missing = [c for c in REQUIRED_COLS if c not in df.columns]

    # Duplicate checks
    total_rows = len(df)
    dup_event_ids = int(df["event_id"].duplicated().sum()) if "event_id" in df.columns else None

    # Sanity constraints
    bad_net_lt_0 = int((df["net_amount"] < 0).sum()) if "net_amount" in df.columns else None
    bad_disc_lt_0 = int((df["discount"] < 0).sum()) if "discount" in df.columns else None
    bad_net_gt_gross = int((df["net_amount"] > df["gross_amount"]).sum()) if all(
        c in df.columns for c in ["net_amount", "gross_amount"]
    ) else None

    status = "pass"
    reasons = []

    if missing:
        status = "fail"
        reasons.append(f"Missing required columns: {missing}")

    # We allow some duplicates in dev, but we flag it
    if dup_event_ids is not None and dup_event_ids > 0:
        status = "fail"
        reasons.append(f"Duplicate event_id detected: {dup_event_ids}")

    # Hard failures
    if bad_net_lt_0 is not None and bad_net_lt_0 > 0:
        status = "fail"
        reasons.append(f"net_amount < 0 rows: {bad_net_lt_0}")
    if bad_disc_lt_0 is not None and bad_disc_lt_0 > 0:
        status = "fail"
        reasons.append(f"discount < 0 rows: {bad_disc_lt_0}")
    if bad_net_gt_gross is not None and bad_net_gt_gross > 0:
        status = "fail"
        reasons.append(f"net_amount > gross_amount rows: {bad_net_gt_gross}")

    result = {
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "silver_file": str(fp),
        "metrics": {
            "total_rows": total_rows,
            "duplicate_event_ids": dup_event_ids,
            "bad_net_lt_0": bad_net_lt_0,
            "bad_disc_lt_0": bad_disc_lt_0,
            "bad_net_gt_gross": bad_net_gt_gross,
        },
        "reasons": reasons,
        "recommended_action": "close_incident" if status == "pass" else "escalate",
    }

    write_json(VERIFY_FILE, result)
    print(f"Wrote {VERIFY_FILE} ({status})")

if __name__ == "__main__":
    main()