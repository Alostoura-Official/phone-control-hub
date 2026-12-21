#!/usr/bin/env python3
"""Phone Control Hub v3.0.0 — Relay Server.

A tiny message relay that lets dashboards reach Agents from outside the
LAN WITHOUT opening any inbound port on the machine running the Agent:

    Agent ──(outbound WS)──► Relay ◄──(outbound WS)── Dashboard

Protocol (JSON text frames, same on both sides):
  agent  → relay : {"type":"hello","role":"agent","agent_id":…}
  client → relay : {"type":"hello","role":"client","agent_id":…}
  relay  → *     : {"type":"welcome","agents":[…]}       (after hello)
  relay  → agent : {"type":"client","client_id":…}       (a client attached)
  relay  → agent : {"type":"client_gone","client_id":…}
  *      → relay : {"type":"frame","client_id":…,"data":"…"}   (tunnel bytes)
  relay  → *     : forward to the other side verbatim

The relay is deliberately blind: it never parses or stores the tunneled
payloads (each client still authenticates with the Agent's own pairing
system through the tunnel). Deployable on any host with Python 3.10+:
    python tools/relay_server.py --port 9000 [--auth file]

Stdlib only.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys  # noqa: E402
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from pro.engine.websocket import WebSocketConnection, OP_CLOSE, OP_TEXT  # noqa


class RelayState:
    """Registry of connected agents and clients."""

    def __init__(self, auth_tokens: set[str] | None = None):
        self.agents: dict[str, WebSocketConnection] = {}     # agent_id → ws
        self.agent_meta: dict[str, dict] = {}
        self.clients: dict[str, WebSocketConnection] = {}     # client_id → ws
        self.client_agent: dict[str, str] = {}                # client_id → agent_id
        self.lock = threading.Lock()
        self.auth_tokens = auth_tokens or set()
        self.log: deque[dict] = deque(maxlen=500)
        self.stats = {"agents_total": 0, "clients_total": 0,
                      "frames_relayed": 0, "started": time.time()}

    def note(self, kind: str, detail: str = ""):
        self.log.append({"ts": round(time.time(), 3), "kind": kind,
                         "detail": detail[:200]})

    def list_agents(self) -> list[dict]:
        with self.lock:
            return [{"agent_id": aid, "since": meta.get("since"),
                     "lan_hint": meta.get("lan_hint"),
                     "version": meta.get("version")}
                    for aid, meta in self.agent_meta.items()]

    def attach_agent(self, agent_id: str, ws: WebSocketConnection,
                     meta: dict) -> bool:
        with self.lock:
            if agent_id in self.agents:          # replace old connection
                try:
                    self.agents[agent_id].close()
                except Exception:
                    pass
            self.agents[agent_id] = ws
            self.agent_meta[agent_id] = dict(meta or {}, since=time.time())
            self.stats["agents_total"] += 1
        self.note("agent_up", agent_id)
        return True

    def detach_agent(self, agent_id: str):
        with self.lock:
            self.agents.pop(agent_id, None)
            self.agent_meta.pop(agent_id, None)
            # drop that agent's clients too
            for cid in [c for c, a in self.client_agent.items()
                        if a == agent_id]:
                self.clients.pop(cid, None)
                self.client_agent.pop(cid, None)
        self.note("agent_down", agent_id)

    def attach_client(self, client_id: str, agent_id: str,
                      ws: WebSocketConnection) -> bool:
        with self.lock:
            if agent_id not in self.agents:
                return False
            self.clients[client_id] = ws
            self.client_agent[client_id] = agent_id
            self.stats["clients_total"] += 1
        # tell the agent a client arrived
        agent_ws = self.agents.get(agent_id)
        if agent_ws:
            try:
                agent_ws.send_text(json.dumps(
                    {"type": "client", "client_id": client_id}))
            except Exception:
                pass
        self.note("client_up", f"{client_id}→{agent_id}")
        return True

    def detach_client(self, client_id: str):
        agent_id = None
        with self.lock:
            if client_id in self.clients:
                agent_id = self.client_agent.pop(client_id)
                self.clients.pop(client_id, None)
        if agent_id and agent_id in self.agents:
            try:
                self.agents[agent_id].send_text(json.dumps(
                    {"type": "client_gone", "client_id": client_id}))
            except Exception:
                pass
        self.note("client_down", client_id)

    def route_frame(self, from_agent: bool, client_id: str, data) -> None:
        """Forward a tunneled frame to the other side."""
        with self.lock:
            if from_agent:
                ws = self.clients.get(client_id)
            else:
                agent_id = self.client_agent.get(client_id)
                ws = self.agents.get(agent_id or "")
        if ws is not None:
            try:
                ws.send_text(json.dumps({"type": "frame",
                                         "client_id": client_id,
                                         "data": data}))
                self.stats["frames_relayed"] += 1
            except Exception:
                pass


class RelayHandler(BaseHTTPRequestHandler):
    state: RelayState
    protocol_version = "HTTP/1.1"

    def _cors(self):
        return [("Access-Control-Allow-Origin", "*"),
                ("Access-Control-Allow-Headers", "Content-Type, Authorization"),
                ("Access-Control-Allow-Methods", "GET, POST, OPTIONS")]

    def do_OPTIONS(self):
        self.send_response(204)
        for k, v in self._cors():
            self.send_header(k, v)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        import urllib.parse
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/status"):
            s = self.state.stats
            s["uptime"] = round(time.time() - s["started"], 1)
            payload = json.dumps({
                "relay": "phone-control-hub", "version": "3.0.0",
                "stats": s,
                "agents": self.state.list_agents(),
                "log": list(self.state.log)[-50:],
            }).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            for k, v in self._cors():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(payload)
            return
        # WebSocket endpoint
        if path != "/relay":
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        # optional bearer auth
        auth = self.headers.get("Authorization") or ""
        import urllib.parse as up
        qs = up.parse_qs(up.urlparse(self.path).query)
        tok = qs.get("token", [None])[0] or ""
        if self.state.auth_tokens:
            provided = auth.removeprefix("Bearer ").strip() or tok
            if provided not in self.state.auth_tokens:
                body = json.dumps({"error": "unauthorized"}).encode()
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

        ws = WebSocketConnection(self.connection, self.rfile)
        if not ws.handshake(self.headers):
            self.send_response(400)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        role = None            # "agent" | "client"
        agent_id = None
        client_id = None
        try:
            while True:
                msg = ws.recv_message(timeout=30)
                if msg is None or msg[0] == OP_CLOSE:
                    break
                if msg[0] != OP_TEXT:
                    continue
                try:
                    data = json.loads(msg[1].decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    continue
                mtype = data.get("type")
                if mtype == "hello" and role is None:
                    role = data.get("role")
                    if role == "agent":
                        agent_id = str(data.get("agent_id", "") or "")
                        if not agent_id:
                            ws.send_text(json.dumps({"type": "error",
                                                     "detail": "agent_id required"}))
                            break
                        self.state.attach_agent(
                            agent_id, ws,
                            {"lan_hint": data.get("lan_hint"),
                             "version": data.get("version")})
                        ws.send_text(json.dumps({"type": "welcome"}))
                    elif role == "client":
                        want = str(data.get("agent_id", "") or "")
                        client_id = "c" + base64.urlsafe_b64encode(
                            os.urandom(8)).decode().rstrip("=")
                        if self.state.attach_client(client_id, want, ws):
                            ws.send_text(json.dumps(
                                {"type": "welcome", "client_id": client_id,
                                 "agent_id": want}))
                        else:
                            ws.send_text(json.dumps(
                                {"type": "error", "detail": "agent not connected",
                                 "agents": self.state.list_agents()}))
                            break
                    else:
                        ws.send_text(json.dumps({"type": "error",
                                                 "detail": "role must be agent|client"}))
                        break
                elif mtype == "frame" and client_id:
                    self.state.route_frame(from_agent=False,
                                            client_id=client_id,
                                            data=data.get("data"))
                elif mtype == "frame" and agent_id:
                    self.state.route_frame(from_agent=True,
                                            client_id=str(data.get("client_id", "")),
                                            data=data.get("data"))
                elif mtype == "list":
                    ws.send_text(json.dumps({"type": "agents",
                                             "agents": self.state.list_agents()}))
                elif mtype == "ping":
                    ws.send_text(json.dumps({"type": "pong"}))
        finally:
            if role == "agent" and agent_id:
                self.state.detach_agent(agent_id)
            if role == "client" and client_id:
                self.state.detach_client(client_id)
            try:
                ws.close()
            except Exception:
                pass

    def log_message(self, fmt, *args):
        pass


def main():
    ap = argparse.ArgumentParser(description="Phone Control Hub relay")
    ap.add_argument("--port", type=int, default=9000)
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--auth", default=None,
                    help="file with one bearer token per line")
    args = ap.parse_args()

    tokens: set[str] = set()
    if args.auth and os.path.isfile(args.auth):
        with open(args.auth, encoding="utf-8") as f:
            tokens = {ln.strip() for ln in f if ln.strip()}
    RelayHandler.state = RelayState(auth_tokens=tokens)
    server = ThreadingHTTPServer((args.host, args.port), RelayHandler)
    print(f"Phone Control Hub relay v3.0.0")
    print(f"  listening : ws://{args.host}:{args.port}/relay")
    print(f"  status    : http://{args.host}:{args.port}/status")
    print(f"  auth      : {'bearer token' if tokens else 'OPEN (set --auth for production)'}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
