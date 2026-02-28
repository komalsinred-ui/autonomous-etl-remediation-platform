import json
import os
import traceback
from datetime import datetime, timezone

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from confluent_kafka import Consumer

from etl_job.transform import transform_to_silver

BOOTSTRAP = "localhost:9092"
TOPIC = "orders"
GROUP = "etl_agent_group_run1"   # change per run to avoid offset confusion

BRONZE_DIR = "storage/bronze"
SILVER_DIR = "storage/silver"
LOG_FILE = "logs/etl_job.log"
FAIL_EVENT_FILE = "logs/latest_failure.json"

os.makedirs(BRONZE_DIR, exist_ok=True)
os.makedirs(SILVER_DIR, exist_ok=True)
os.makedirs("logs", exist_ok=True)


def log(line: str):
    stamp = datetime.now(timezone.utc).isoformat()
    msg = f"{stamp} {line}"
    print(msg, flush=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(msg + "\n")


def write_failure_event(payload: dict):
    with open(FAIL_EVENT_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)


def append_bronze(record: dict):
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    path = os.path.join(BRONZE_DIR, f"orders_{day}.jsonl")
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def write_silver_parquet(rows: list[dict]):
    if not rows:
        return
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    path = os.path.join(SILVER_DIR, f"orders_{day}.parquet")

    new_df = pd.DataFrame(rows)

    if os.path.exists(path):
        existing_df = pq.read_table(path).to_pandas()
        combined_df = pd.concat([existing_df, new_df], ignore_index=True)
    else:
        combined_df = new_df

    # Idempotency: dedupe by event_id, keep latest by ts
    if "ts" in combined_df.columns:
        combined_df = combined_df.sort_values("ts")
    if "event_id" in combined_df.columns:
        combined_df = combined_df.drop_duplicates(subset=["event_id"], keep="last")

    table = pa.Table.from_pandas(combined_df, preserve_index=False)
    pq.write_table(table, path)


def safe_decode_json(msg_bytes: bytes) -> dict | None:
    if msg_bytes is None or len(msg_bytes) == 0:
        return None
    try:
        return json.loads(msg_bytes.decode("utf-8"))
    except Exception:
        return None


if __name__ == "__main__":
    c = Consumer(
        {
            "bootstrap.servers": BOOTSTRAP,
            "group.id": GROUP,
            "auto.offset.reset": "earliest",
            "enable.auto.commit": True,
        }
    )
    c.subscribe([TOPIC])

    log(f"ETL consumer started. topic={TOPIC} group={GROUP}")

    batch: list[dict] = []
    BATCH_SIZE = 10

    try:
        while True:
            msg = c.poll(1.0)
            if msg is None:
                continue
            if msg.error():
                log(f"Kafka error: {msg.error()}")
                continue

            record = safe_decode_json(msg.value())
            if record is None:
                raw = msg.value() or b""
                log(f"WARNING: non-JSON/empty message; skipping. raw_tail={raw[:200]!r}")
                continue

            try:
                # ✅ IMPORTANT: failures must happen INSIDE this try so we write latest_failure.json
                if record.get("force_fail") is True:
                    raise RuntimeError("Forced failure for demo: force_fail=true")

                append_bronze(record)

                if int(record.get("schema_version", 1)) >= 2:
                    log("NOTICE: schema_version>=2 detected (schema drift). Proceeding with v2 transform.")

                silver = transform_to_silver(record)
                batch.append(silver)

                if len(batch) >= BATCH_SIZE:
                    write_silver_parquet(batch)
                    log(f"Wrote {len(batch)} rows to silver parquet.")
                    batch = []

            except Exception as e:
                tb = traceback.format_exc()
                log(f"FAILURE: {repr(e)}")
                log(tb)

                failure_event = {
                    "job_id": "local_orders_etl",
                    "run_ts": datetime.now(timezone.utc).isoformat(),
                    "topic": TOPIC,
                    "partition": msg.partition(),
                    "offset": msg.offset(),
                    "error": str(e),
                    "error_type": e.__class__.__name__,
                    "record_sample": record,
                    "stacktrace_tail": tb.splitlines()[-15:],
                }
                write_failure_event(failure_event)
                log("Wrote logs/latest_failure.json (controller should pick this up).")
                break

    finally:
        c.close()