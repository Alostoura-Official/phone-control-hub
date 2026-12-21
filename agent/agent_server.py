#!/usr/bin/env python3
"""Phone Control Hub v3.0.0 — Agent Core server (REST + WS + discovery).

Run:
    python agent/agent_server.py --port 8443 [--token x] [--open]

The Agent is a full superset of the v2.1.0 server:
  * every v1 endpoint (16) and every v2 endpoint is available unchanged,
  * plus v3: /api/scrcpy/* (mirroring+control), /api/pair, /api/auth/*,
    /api/agent/info, /api/sessions/scrcpy, /api/relay/*, /api/discover.

A dashboard on GitHub Pages connects to http://<lan-ip>:<port> directly
(the mixed-content exemption for literal private IPs + the optional
?token= handshake); a dashboard on the same machine uses localhost.
"""
from __future__ import annotations

import argparse
import ipaddress
import json
import os
import re
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
for p in (_ROOT, _HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

from pro.engine import events                                  # noqa: E402
from pro.engine.agent_hub import AgentHub, AgentError           # noqa: E402
from pro.engine.autoconnect import AutoConnector               # noqa: E402
from pro.engine.device_registry import DeviceRegistry           # noqa: E402
from pro.engine.mirror_engine import MirrorEngine, MirrorError  # noqa: E402
from pro.engine.orchestrator import Orchestrator               # noqa: E402
from pro.engine.stream_gateway import StreamGateway             # noqa: E402
from pro.engine.websocket import (OP_CLOSE, OP_TEXT, OP_BINARY,  # noqa: E402
                                  WebSocketConnection)

from agent import agent as core                                # noqa: E402
from agent.agent import (AdbManager, Security, SecurityError,   # noqa: E402
                          ScrcpyManager, ScrcpyError, VERSION,
                          SC_ACTION_DOWN, SC_ACTION_UP, SC_ACTION_MOVE)

BUILD = VERSION


# ---------------------------------------------------------------------------
# LAN discovery — UDP beacon so dashboards can list Agents on the network
# ---------------------------------------------------------------------------

class Discovery:
    """Broadcasts a small JSON beacon every 5s on the LAN broadcast address.

    Dashboards (and future tools) listen on UDP 47473 and render the list
    "Agents on this network". No ports are opened inbound; this is
    send-only from the Agent.
    """

    PORT = 47473
    MAGIC = "PCHV3AGENT"

    def __init__(self, agent_core: "AgentCore"):
        self.core = agent_core
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self):
        if self._thread:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True,
                                        name="discovery-beacon")
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _beacon(self) -> bytes:
        return json.dumps({
            "magic": self.MAGIC, "app": "phone-control-hub",
            "version": VERSION,
            "name": self.core.machine_name,
            "host": self.core.lan_ip, "port": self.core.port,
            "open": not self.core.security.require_token,
            "devices": self.core.quick_device_count(),
            "boot": int(self.core.boot_id),
        }).encode("utf-8")

    def _loop(self):
        import socket as _sock
        while not self._stop.is_set():
            try:
                for bc in self.core.broadcast_addrs():
                    with _sock.socket(_sock.AF_INET, _sock.SOCK_DGRAM) as s:
                        s.setsockopt(_sock.SOL_SOCKET, _sock.SO_BROADCAST, 1)
                        s.settimeout(2)
                        s.sendto(self._beacon(), (bc, self.PORT))
            except OSError:
                pass
            self._stop.wait(5.0)


def socket_ip4():
    import socket as _s
    return _s.socket(_s.AF_INET, _s.SOCK_DGRAM)


# ---------------------------------------------------------------------------
# Relay client — outbound-only tunnel for remote access
# ---------------------------------------------------------------------------

class RelayClient:
    """Connects OUT to a Relay Server; the dashboard then reaches the Agent
    through the relay without any inbound port on the home network.

    Protocol (JSON text frames over one WS):
      agent → relay : {"type":"hello","role":"agent","agent_id":…,
                       "auth":sha256(pairing_code+salt),"version":…}
      relay  → agent : {"type":"welcome","lan_hint":…}
                     {"type":"client","client_id":…}   # a dashboard attached
                     {"type":"frame","client_id":…,"data":b64}  # client→agent
      agent  → relay : {"type":"frame","client_id":…,"data":b64}  # agent→client
    The relay never sees plaintext bearer tokens: each client must pair
    with the Agent through the relay as if it were local (the relay just
    tunnels bytes).
    """

    def __init__(self, agent_core: "AgentCore"):
        self.core = agent_core
        self.url: str | None = None
        self.agent_id: str | None = None
        self._ws = None
        self._sock: "socket.socket | None" = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.connected = False
        self.last_error: str | None = None
        self._clients: dict[str, dict] = {}    # relay client_id -> session state
        self._lock = threading.Lock()

    def configure(self, url: str, agent_id: str) -> None:
        self.url, self.agent_id = url, agent_id

    def start(self):
        if not self.url:
            raise ValueError("relay url not configured")
        if self._thread:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True,
                                        name="relay-client")
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._close_ws()

    def status(self) -> dict:
        return {"configured": bool(self.url), "connected": self.connected,
                "agent_id": self.agent_id, "url": self.url,
                "clients": len(self._clients), "last_error": self.last_error}

    # ---- minimal WS client (reuse pro/engine/websocket frame codec) ------
    def _close_ws(self):
        self.connected = False
        try:
            if self._sock:
                self._sock.close()
        except OSError:
            pass
        self._sock = None

    def _connect(self) -> bool:
        import socket as s
        from pro.engine.websocket import (client_handshake as _unused,  # noqa
                                          )
        # do a raw WS client handshake
        parsed = urllib.parse.urlparse(self.url)
        host, port = parsed.hostname, parsed.port or 443
        use_tls = parsed.scheme == "wss"
        try:
            raw = s.create_connection((host, port), timeout=10)
            if use_tls:
                import ssl
                ctx = ssl.create_default_context()
                raw = ctx.wrap_socket(raw, server_hostname=host)
        except OSError as e:
            self.last_error = f"relay unreachable: {e}"
            return False
        key = base64_key()
        req = (f"GET {parsed.path or '/'} HTTP/1.1\r\n"
               f"Host: {host}\r\n"
               "Upgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\n"
               "Sec-WebSocket-Version: 13\r\n\r\n")
        raw.sendall(req.encode())
        resp = b""
        while b"\r\n\r\n" not in resp:
            chunk = raw.recv(4096)
            if not chunk:
                self.last_error = "relay closed during handshake"
                raw.close()
                return False
            resp += chunk
        if b"101" not in resp.split(b"\r\n", 1)[0]:
            self.last_error = "relay refused WS upgrade"
            raw.close()
            return False
        self._sock = raw
        # reuse WebSocketConnection: it speaks server-side framing but the
        # frame codec is symmetric for text/binary; we use it for sends and
        # implement client unmask on receive here (relay sends unmasked).
        self._ws = WebSocketConnection(raw, raw.makefile("rb"))
        self._ws.handshake_done = True
        return True

    def _send_json(self, obj: dict) -> None:
        if self._ws:
            try:
                self._ws.send_text(json.dumps(obj))
            except OSError:
                self.connected = False

    def _loop(self):
        while not self._stop.is_set():
            if not self._connect():
                self._stop.wait(5.0)
                continue
            self.connected = True
            self.last_error = None
            self._send_json({"type": "hello", "role": "agent",
                             "agent_id": self.agent_id,
                             "version": VERSION,
                             "lan_hint": f"{self.core.lan_ip}:{self.core.port}"})
            try:
                while not self._stop.is_set():
                    buf = b""
                    # minimal client-side frame read (server→client unmasked)
                    hdr = self._recv_exact_ws(2)
                    if hdr is None:
                        break
                    fin = hdr[0] & 0x80
                    opcode = hdr[0] & 0x0F
                    masked = hdr[1] & 0x80
                    ln = hdr[1] & 0x7F
                    if ln == 126:
                        ext = self._recv_exact_ws(2)
                        if ext is None:
                            break
                        ln = struct.unpack(">H", ext)[0]
                    elif ln == 127:
                        ext = self._recv_exact_ws(8)
                        if ext is None:
                            break
                        ln = struct.unpack(">Q", ext)[0]
                    if ln > 1 << 20:
                        break
                    payload = self._recv_exact_ws(ln) if ln else b""
                    if payload is None:
                        break
                    if masked:
                        mask = self._recv_exact_ws(4)
                        if mask is None:
                            break
                        payload = bytes(b ^ mask[i % 4]
                                        for i, b in enumerate(payload))
                    if opcode == 0x8:
                        break
                    if opcode != 0x1:
                        continue
                    try:
                        msg = json.loads(payload.decode("utf-8"))
                    except (ValueError, UnicodeDecodeError):
                        continue
                    self._handle_relay(msg)
            except OSError as e:
                self.last_error = str(e)
            self.connected = False
            self._close_ws()
            self._stop.wait(3.0)

    def _recv_exact_ws(self, n):
        try:
            buf = b""
            while len(buf) < n:
                chunk = self._sock.recv(n - len(buf))
                if not chunk:
                    return None
                buf += chunk
            return buf
        except OSError:
            return None

    def _handle_relay(self, msg: dict) -> None:
        mtype = msg.get("type")
        if mtype == "welcome":
            events.publish("relay_up", url=self.url)
        elif mtype == "client":
            cid = str(msg.get("client_id", ""))
            with self._lock:
                self._clients[cid] = {"since": time.time()}
            events.publish("relay_client", client_id=cid)
            self._send_json({"type": "hello_agent", "client_id": cid,
                             "version": VERSION,
                             "endpoints": ["/api/health", "/api/pair"]})
        elif mtype == "client_gone":
            cid = str(msg.get("client_id", ""))
            with self._lock:
                self._clients.pop(cid, None)
        elif mtype == "frame":
            cid = str(msg.get("client_id", ""))
            try:
                data = json.loads(msg.get("data", "{}"))
            except ValueError:
                return
            self._on_tunneled(cid, data)


def base64_key():
    import base64 as _b64, os as _os
    return _b64.b64encode(_os.urandom(16)).decode()


# ---------------------------------------------------------------------------
# AgentCore — composition root
# ---------------------------------------------------------------------------

class AgentCore:
    """All moving parts of the desktop Agent, wired together."""

    def __init__(self, port: int, token: str | None, open_mode: bool,
                 max_sessions: int = 8, max_workers: int = 4):
        self.port = port
        self.boot_id = time.time()
        import platform
        self.machine_name = platform.node() or "pc"
        self.adb = AdbManager()
        self.security = Security()
        if token:
            # v2-style single shared token: register it as an admin token
            self.security.require_token = True
            self.security._tokens["legacy-" + token[:6]] = {
                "scope": "admin", "label": "cli-token",
                "created": time.time(),
                "secret_check": ""}
            # direct match by value:
            self.security.cli_token = token
        if open_mode:
            self.security.require_token = False
        # v2 engines keep working inside the Agent
        self.registry = DeviceRegistry(self._shell)
        self.autoconnect = AutoConnector(self._adb_run)
        self.phone_agents = AgentHub()
        self.orchestrator = Orchestrator(max_workers=max_workers)
        self.mirror = MirrorEngine(self._adb_run, max_sessions=max_sessions)
        self.gateway = StreamGateway(self.mirror)
        self.scrcpy = ScrcpyManager(self, max_sessions=max_sessions)
        self.discovery = Discovery(self)
        self.relay = RelayClient(self)
        self.action_log: deque[dict] = deque(maxlen=1000)
        self._log_lock = threading.Lock()

    # ---- plumbing passed to v2 engines -------------------------------
    def _adb_run(self, args, binary=False, timeout=30):
        return self.adb.run(args, binary=binary, timeout=timeout)

    def _shell(self, serial, command, binary=False):
        return self.adb.shell(serial, command, binary=binary)

    # ---- network identity ------------------------------------------------
    @staticmethod
    def local_ips() -> list[str]:
        ips = set()
        try:
            import socket as s
            with s.socket(s.AF_INET, s.SOCK_DGRAM) as sock:
                sock.settimeout(0.5)
                sock.connect(("10.255.255.255", 1))
                ips.add(sock.getsockname()[0])
        except OSError:
            pass
        try:
            import socket as s
            for info in s.getaddrinfo(s.gethostname(), None, s.AF_INET):
                ip = info[4][0]
                if not ip.startswith("127."):
                    ips.add(ip)
        except OSError:
            pass
        return sorted(ips)

    @property
    def lan_ip(self) -> str:
        ips = self.local_ips()
        return ips[0] if ips else "127.0.0.1"

    @staticmethod
    def broadcast_addrs() -> list[str]:
        """255.255.255.255 + one broadcast per LAN interface."""
        out = {"255.255.255.255"}
        try:
            import socket as s
            for info in s.getaddrinfo(s.gethostname(), None, s.AF_INET):
                ip = info[4][0]
                if ip.startswith("127."):
                    continue
                try:
                    net = ipaddress.ip_interface(ip + "/24").network
                    out.add(str(net.broadcast_address))
                except ValueError:
                    pass
        except OSError:
            pass
        return sorted(out)

    def quick_device_count(self) -> int:
        return len(self.adb.list_devices()) + len(self.phone_agents.list_devices())

    # ---- merged device list (adb + agent-APK phones + scrcpy state) ------
    def devices(self) -> dict:
        fresh = self.adb.list_devices()
        devices = self.registry.poll(fresh)
        for d in devices:
            if d["state"] == "device" and not d["info_loaded"]:
                self.registry.load_device_info(d["serial"])
        devices = self.registry.list()
        for d in devices:
            d["transport"] = ("wireless" if ":" in d["serial"] else "usb")
            active = bool(d.get("screen_active"))
            sess = self.scrcpy.get(d["serial"])
            if sess is not None and sess.running:
                active = True
            d["screen_engine"] = ("scrcpy" if sess and sess.running else
                                  "adb" if active else None)
            d["screen_active"] = active
        for a in self.phone_agents.list_devices():
            if not any(d["serial"] == a["serial"] for d in devices):
                a["transport"] = "agent"
                devices.append(a)
        return {"devices": devices, "count": len(devices),
                "agents": len(self.phone_agents.list_devices()),
                "adb": self.adb.info()}

    # ---- lifecycle ---------------------------------------------------------
    def start_background(self, start_wireless=True):
        if start_wireless and self.adb.path:
            self.autoconnect.start()
        self.discovery.start()

    def shutdown(self):
        self.scrcpy.stop_all()
        self.mirror.stop_all()
        self.autoconnect.stop()
        self.orchestrator.shutdown()
        self.relay.stop()
        self.discovery.stop()

    def log_action(self, endpoint: str, status: int, detail: str = ""):
        with self._log_lock:
            self.action_log.append({"ts": round(time.time(), 3),
                                    "endpoint": endpoint, "status": status,
                                    "detail": detail[:300]})


STATE: AgentCore | None = None
