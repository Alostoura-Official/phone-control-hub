"""Phone Control Hub PRO — central event bus (in-process pub/sub).

Everything interesting that happens in the PRO engine (device added/removed,
session started/stopped, task progress, errors) is published here, and two
kinds of consumers read from it:

  * the WebSocket ``/ws`` hub → forwards events to browser clients,
  * the in-memory ring buffer   → backs ``GET /api/events`` polling.

Thread-safe; stdlib only.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from typing import Callable

_LISTENERS: list[Callable[[dict], None]] = []
_LOCK = threading.Lock()
_BUFFER: deque[dict] = deque(maxlen=500)  # last 500 events for polling


def publish(event_type: str, **fields) -> dict:
    """Broadcast an event. ``fields`` become the JSON payload keys."""
    event = {"type": event_type, "ts": round(time.time(), 3), **fields}
    with _LOCK:
        _BUFFER.append(event)
        listeners = list(_LISTENERS)
    for listener in listeners:
        try:
            listener(event)
        except Exception:  # a broken listener must never kill the engine
            pass
    return event


def subscribe(listener: Callable[[dict], None]) -> Callable[[], None]:
    """Register a listener; returns an unsubscribe function."""
    with _LOCK:
        _LISTENERS.append(listener)

    def _unsubscribe() -> None:
        with _LOCK:
            if listener in _LISTENERS:
                _LISTENERS.remove(listener)

    return _unsubscribe


def recent_events(limit: int = 100) -> list[dict]:
    """Return the newest events (oldest first) for ``GET /api/events``."""
    with _LOCK:
        events = list(_BUFFER)
    return events[-limit:]
