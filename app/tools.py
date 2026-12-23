"""What the agent may ask for. A tool that is not listed here does not exist."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

OrderId = Annotated[str, Field(pattern=r"^LO-\d{5}$")]
ShortText = Annotated[str, Field(min_length=1, max_length=300)]


class Arguments(BaseModel):
    # Unknown fields are refused, so the model cannot add its own "customer_id" or "approved".
    model_config = ConfigDict(extra="forbid", strict=True)


class ListOrders(Arguments):
    pass


class GetOrder(Arguments):
    order_id: OrderId


class ReadPolicy(Arguments):
    topic: ShortText


class Refund(Arguments):
    order_id: OrderId
    amount_cents: Annotated[int, Field(gt=0, le=1_000_000)]
    reason: ShortText


class Handoff(Arguments):
    reason: ShortText


class Reply(Arguments):
    text: Annotated[str, Field(min_length=1, max_length=800)]


TOOLS: dict[str, type[Arguments]] = {
    "list_orders": ListOrders,
    "get_order": GetOrder,
    "read_policy": ReadPolicy,
    "refund": Refund,
    "handoff": Handoff,
    "reply": Reply,
}
