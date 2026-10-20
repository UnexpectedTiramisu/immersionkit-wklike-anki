from collections import defaultdict
from collections.abc import Callable
from typing import Any


HOMOPHONE_CREATED = "homophone_created"
RADICAL_ASSIGNMENT_COMPLETED = "radical_assignment_completed"

_subscribers: dict[str, list[Callable[..., None]]] = defaultdict(list)


def subscribe(event_name: str, handler: Callable[..., None]) -> None:
    if handler not in _subscribers[event_name]:
        _subscribers[event_name].append(handler)


def unsubscribe(event_name: str, handler: Callable[..., None]) -> None:
    if handler in _subscribers[event_name]:
        _subscribers[event_name].remove(handler)


def publish(event_name: str, **payload: Any) -> None:
    for handler in list(_subscribers[event_name]):
        handler(**payload)
