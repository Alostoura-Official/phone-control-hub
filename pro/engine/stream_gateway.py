"""Phone Control Hub — stream gateway.

Bridges mirror-engine output (H.264 screenrecord stream or PNG frames) to
browser WebSocket connections.

Transport:
  * **WebSocket binary relay** on ``/ws/stream?serial=...`` — the browser
    receives the raw H.264 elementary stream and feeds it to WebCodecs
    ``VideoDecoder`` (Chromium). In ``mjpeg`` mode each binary message is a
    4-byte big-endian length + complete PNG payload, rendered to a canvas.
  * One capture loop serves *all* viewers of a device: the gateway fans
    each chunk out to every subscribed client, so N viewers cost one
    adb capture, not N.

Stdlib only.
"""
from __future__ import annotations

import threading

from . import events
from .mirror_engine import MirrorEngine


class Viewer:
    """One browser subscribed to one device stream."""

    def __init__(self, serial: str, ws):
        self.serial = serial
        self.ws = ws
        self.sent_bytes = 0


class StreamGateway:
    """Fan-out layer between the mirror engine and browser websockets."""

    def __init__(self, engine: MirrorEngine):
        self.engine = engine
        self._viewers: dict[str, list[Viewer]] = {}   # serial -> viewers
        self._lock = threading.Lock()
        # every chunk the engine emits is pushed through here
        engine.sink = self._on_chunk

    # ------------------------------------------------------------------ #
    def _on_chunk(self, serial: str, chunk: bytes) -> None:
        with self._lock:
            viewers = list(self._viewers.get(serial, []))
        for v in viewers:
            self._safe_send(v, chunk)

    def attach(self, serial: str, ws) -> Viewer:
        """Subscribe a websocket to a device stream, starting the capture
        loop if needed. Returns the Viewer handle."""
        viewer = Viewer(serial, ws)
        with self._lock:
            self._viewers.setdefault(serial, []).append(viewer)
            count = len(self._viewers[serial])
        sess = self.engine.status(serial)
        if not sess.get("running"):
            # first viewer for this device → start the source (h264 default)
            self.engine.start(serial)
        self.engine._sessions[serial].viewers = count
        events.publish("viewer_attached", serial=serial, viewers=count)
        return viewer

    def detach(self, viewer: Viewer) -> None:
        """Unsubscribe; stop the capture when the last viewer leaves."""
        with self._lock:
            viewers = self._viewers.get(viewer.serial, [])
            if viewer in viewers:
                viewers.remove(viewer)
            remaining = len(viewers)
            if remaining == 0:
                self._viewers.pop(viewer.serial, None)
        sess = self.engine._sessions.get(viewer.serial)
        if sess is not None:
            sess.viewers = remaining
        if remaining == 0:
            try:
                if self.engine.status(viewer.serial).get("running"):
                    self.engine.stop(viewer.serial)
            except Exception:
                pass
        events.publish("viewer_detached", serial=viewer.serial, viewers=remaining)

    # ------------------------------------------------------------------ #
    @staticmethod
    def _safe_send(viewer: Viewer, chunk: bytes) -> None:
        try:
            viewer.ws.send_binary(chunk)
            viewer.sent_bytes += len(chunk)
        except Exception:
            pass  # dead client; detach happens on its reader thread

    def _viewer_count(self, serial: str) -> int:
        return len(self._viewers.get(serial, []))

    def stats(self) -> dict:
        with self._lock:
            return {
                "devices_with_viewers": len(self._viewers),
                "total_viewers": sum(len(v) for v in self._viewers.values()),
            }
