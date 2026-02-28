from pydantic import BaseModel, Field

class OrderV1(BaseModel):
    event_id: str
    ts: str
    order_id: int
    customer_id: int
    amount: float
    currency: str
    schema_version: int = Field(1)

class OrderV2(OrderV1):
    discount: float

def transform_to_silver(record: dict) -> dict:
    sv = int(record.get("schema_version", 1))

    if sv == 1:
        obj = OrderV1(**record)
        discount = 0.0
    elif sv == 2:
        obj = OrderV2(**record)
        discount = obj.discount
    else:
        raise ValueError(f"Unsupported schema_version={sv}")

    net_amount = max(obj.amount - discount, 0.0)

    return {
        "event_id": obj.event_id,
        "ts": obj.ts,
        "order_id": obj.order_id,
        "customer_id": obj.customer_id,
        "gross_amount": obj.amount,
        "discount": discount,
        "net_amount": net_amount,
        "currency": obj.currency,
        "schema_version": sv,
    }
