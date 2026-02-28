import json
import time
import random
from datetime import datetime, timezone
from confluent_kafka import Producer

BOOTSTRAP = "localhost:9092"
TOPIC = "orders"

producer = Producer({"bootstrap.servers": BOOTSTRAP})

def make_event(schema_version: int) -> dict:
    base = {
        "event_id": f"evt_{random.randint(100000, 999999)}",
        "ts": datetime.now(timezone.utc).isoformat(),
        "order_id": random.randint(1, 5000),
        "customer_id": random.randint(1, 2000),
        "amount": round(random.uniform(10, 5000), 2),
        "currency": "INR",
        "schema_version": schema_version,
    }
    # schema drift: v2 adds a new field
    if schema_version >= 2:
        base["discount"] = round(random.uniform(0, 500), 2)
    return base

if __name__ == "__main__":
    print(f"Producing to {TOPIC} on {BOOTSTRAP}")

    schema_version = 1
    drift_after_seconds = 15
    start = time.time()

    while True:
        if time.time() - start > drift_after_seconds:
            schema_version = 2

        evt = make_event(schema_version)
        producer.produce(TOPIC, value=json.dumps(evt).encode("utf-8"))
        producer.poll(0)
        print("sent:", evt)
        time.sleep(1)
