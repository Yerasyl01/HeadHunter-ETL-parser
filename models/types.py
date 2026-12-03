from typing import TypeAlias
from dataclasses import dataclass

JSONValue: TypeAlias = (
    dict[str, "JSONValue"]
    | list["JSONValue"]
    | str
    | int
    | float
    | bool
    | None
)
JSONObject: TypeAlias = dict[str, JSONValue]
Vacancy = JSONObject

@dataclass(frozen=True)
class QueueClosed:
    """Signal that the queue has been closed."""
    pass
QUEUE_SENTINEL = QueueClosed()
