"""Phone Control Hub PRO — WebSocket support (RFC 6455, minimal, stdlib only).

Implements just enough of the WebSocket protocol for the PRO server:
  * HTTP Upgrade handshake (Sec-WebSocket-Key/Accept)
  * text (0x1), binary (0x2), close (0x8), ping (0x9), pong (0xA) frames
  * masked client frames are unmasked; server frames sent unmasked

No external dependencies — consistent with the rest of the project.
"""
from __future__ import annotations

import base64
import hashlib
import struct
import threading

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

OP_CONT, OP_TEXT, OP_BINARY, OP_CLOSE, OP_PING, OP_PONG = 0x0, 0x1, 0x2, 0x8, 0x9, 0xA


class WsError(Exception):
    """Protocol violation — the connection must be dropped."""


class WebSocketConnection:
    """One upgraded socket. Thread-safe sends; blocking receives."""

    def __init__(self, sock, rfile):
        self.sock = sock
        self.rfile = rfile
        self._send_lock = threading.Lock()
        self.closed = False

    # ------------------------------------------------------------------ #
    # Handshake
    # ------------------------------------------------------------------ #
    def handshake(self, headers) -> bool:
        """Perform the server side of the upgrade. Returns False if the
        request is not a valid WebSocket upgrade (caller should fall back
        to normal HTTP handling)."""
        key = headers.get("Sec-WebSocket-Key")
        if not key or "websocket" not in (headers.get("Upgrade") or "").lower():
            return False
        accept = base64.b64encode(
            hashlib.sha1((key + GUID).encode()).digest()
        ).decode()
        self.sock.sendall(
            (
                "HTTP/1.1 101 Switching Protocols\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Accept: {accept}\r\n"
                "\r\n"
            ).encode()
        )
        return True

    # ------------------------------------------------------------------ #
    # Sending
    # ------------------------------------------------------------------ #
    def _send_frame(self, opcode: int, payload: bytes) -> None:
        if self.closed:
            raise WsError("connection closed")
        header = bytes([0x80 | opcode])  # FIN + opcode
        n = len(payload)
        if n < 126:
            header += bytes([n])
        elif n < 1 << 16:
            header += bytes([126]) + struct.pack(">H", n)
        else:
            header += bytes([127]) + struct.pack(">Q", n)
        with self._send_lock:
            self.sock.sendall(header + payload)

    def send_text(self, text: str) -> None:
        self._send_frame(OP_TEXT, text.encode("utf-8"))

    def send_binary(self, data: bytes) -> None:
        self._send_frame(OP_BINARY, data)

    def send_ping(self) -> None:
        self._send_frame(OP_PING, b"")

    def close(self, code: int = 1000) -> None:
        if not self.closed:
            try:
                self._send_frame(OP_CLOSE, struct.pack(">H", code))
            except OSError:
                pass
            self.closed = True
            try:
                self.sock.close()
            except OSError:
                pass

    # ------------------------------------------------------------------ #
    # Receiving
    # ------------------------------------------------------------------ #
    def recv_message(self, timeout: float | None = None):
        """Block for one message. Returns (opcode, payload) for data frames
        (TEXT/BINARY); automatically answers pings; returns (OP_CLOSE, code)
        when the peer closes; returns None on socket error/timeout-exhausted
        (connection is then considered dead)."""
        try:
            if timeout is not None:
                self.sock.settimeout(timeout)
            b1, b2 = self._read_exact(2)
            fin = bool(b1 & 0x80)
            opcode = b1 & 0x0F
            masked = bool(b2 & 0x80)
            length = b2 & 0x7F
            if length == 126:
                (length,) = struct.unpack(">H", self._read_exact(2))
            elif length == 127:
                (length,) = struct.unpack(">Q", self._read_exact(8))
            if length > 32 * 1024 * 1024:  # 32 MB guard
                raise WsError("frame too large")
            mask = self._read_exact(4) if masked else b"\x00\x00\x00\x00"
            payload = bytearray(self._read_exact(length)) if length else bytearray()
            if masked:
                for i in range(len(payload)):
                    payload[i] ^= mask[i % 4]

            if opcode == OP_PING:
                self._send_frame(OP_PONG, bytes(payload))
                return self.recv_message(timeout)  # control handled, keep reading
            if opcode == OP_CLOSE:
                self.closed = True
                return (OP_CLOSE, 0)
            if opcode == OP_PONG:
                return self.recv_message(timeout)
            if not fin:
                # fragmentation unsupported for v1 — treat as protocol error
                raise WsError("fragmented frames not supported")
            return (opcode, bytes(payload))
        except (TimeoutError, OSError, WsError):
            return None

    def _read_exact(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self.rfile.read(n - len(buf))
            if not chunk:
                raise WsError("socket closed mid-frame")
            buf += chunk
        return buf
