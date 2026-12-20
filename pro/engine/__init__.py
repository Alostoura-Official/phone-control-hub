"""Phone Control Hub engine — stdlib-only building blocks.

Modules:
  websocket       minimal RFC 6455 server-side implementation
  events          in-process pub/sub event bus
  mirror_engine   live screen capture per device (pure ADB: screenrecord /
                  screencap loops → H.264 or PNG frame streams)
  device_registry cached device inventory with identity info
  stream_gateway  fan-out of mirror streams to WebSocket viewers
  orchestrator    task queue with bounded concurrency (bulk/scenario ops)
  autoconnect     automatic USB + Wi-Fi (wireless) device pairing & connect
"""
from . import (events, orchestrator, mirror_engine, stream_gateway,  # noqa: F401
               device_registry, websocket, autoconnect)

__all__ = ["events", "orchestrator", "mirror_engine", "stream_gateway",
           "device_registry", "websocket", "autoconnect"]
