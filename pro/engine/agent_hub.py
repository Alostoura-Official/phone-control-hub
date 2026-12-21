"""Phone Control Hub — agent mode (control WITHOUT developer options).

How it works
------------
The target Android phone installs the companion APK (Phone Control Hub
Agent, built by tools/build_agent_apk.sh). On launch the agent:

  1. connects to the control server just like a browser dashboard does
     (plain HTTP + WebSocket — the same token auth);
  2. registers itself as an "agent device" via /api/agent/register;
  3. keeps a WebSocket open and receives control commands
     (tap / swipe / text / keys / screenshots / app launch …);
  4. executes them locally through an AccessibilityService — NO developer
     options, NO USB debugging, NO adb on the phone.

The server-side part lives here: a registry of connected agents and the
command relay between dashboards and agents. An agent device appears in
the regular /api/devices list with transport "agent", so every existing
feature (live screen, tasks, bulk ops) keeps working.

Adb devices and agent devices are merged transparently.

Stdlib only.
"""
from __future__ import annotations

import re
import threading
import time

from . import events

MAX_AGENTS = 16          # concurrent agent devices per server
AGENT_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
RATE_WINDOW = 60.0       # seconds
RATE_MAX_COMMANDS = 600  # per agent per window


class AgentError(Exception):
    """Registration / relay failures (surfaced as HTTP 409)."""


class AgentDevice:
    """One connected agent phone."""

    def __init__(self, agent_id: str, info: dict):
        self.id = agent_id
        self.info = info or {}
        self.connected_at = time.time()
        self.last_seen = time.time()
        self.command_seq = 0
        self.pending = {}          # seq -> {"cmd":…, "event":Event, "ts":…}
        self.results = {}          # seq -> result dict (kept briefly)
        self.lock = threading.Lock()
        self.command_times = []    # sliding window for rate limiting

    def touch(self):
        self.last_seen = time.time()

    def allowed(self) -> bool:
        """Simple sliding-window rate limit per agent."""
        now = time.time()
        self.command_times = [t for t in self.command_times
                              if now - t < RATE_WINDOW]
        if len(self.command_times) >= RATE_MAX_COMMANDS:
            return False
        self.command_times.append(now)
        return True


class AgentHub:
    """All agents connected to this server + the command relay."""

    def __init__(self):
        self._agents: dict[str, AgentDevice] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ #
    # registration
    # ------------------------------------------------------------------ #
    def register(self, agent_id: str, info: dict | None = None) -> dict:
        if not AGENT_ID_RE.match(agent_id or ""):
            raise ValueError("'agent_id' must be 1-64 chars "
                             "[A-Za-z0-9._-]")
        with self._lock:
            if agent_id in self._agents:
                # re-register (agent restarted) — keep the same slot
                agent = self._agents[agent_id]
                agent.info = info or agent.info
                agent.touch()
            else:
                if len(self._agents) >= MAX_AGENTS:
                    raise AgentError("agent limit reached "
                                     f"(max {MAX_AGENTS})")
                agent = AgentDevice(agent_id, info or {})
                self._agents[agent_id] = agent
        events.publish("agent_registered", agent=agent_id)
        return {"agent_id": agent_id, "registered": True,
                "server_time": time.time()}

    def unregister(self, agent_id: str) -> dict:
        with self._lock:
            if agent_id not in self._agents:
                raise KeyError(agent_id)
            del self._agents[agent_id]
        events.publish("agent_unregistered", agent=agent_id)
        return {"agent_id": agent_id, "removed": True}

    def heartbeat(self, agent_id: str) -> dict:
        with self._lock:
            agent = self._agents.get(agent_id)
            if not agent:
                raise KeyError(agent_id)
            agent.touch()
            # deliver pending command results reported by the agent
            return {"ok": True, "last_seen": agent.last_seen}

    # ------------------------------------------------------------------ #
    # listing (merged into the regular device list)
    # ------------------------------------------------------------------ #
    def list_devices(self) -> list[dict]:
        """Agent devices in the same shape as adb devices, so the
        dashboards and every /api/device/... endpoint treat them
        uniformly."""
        now = time.time()
        out = []
        with self._lock:
            for agent in self._agents.values():
                info = agent.info
                out.append({
                    "serial": agent.id,
                    "state": "device" if now - agent.last_seen < 30 else "offline",
                    "transport": "agent",
                    "model": info.get("model", "Android (agent)"),
                    "brand": info.get("brand", ""),
                    "android_version": info.get("android_version", ""),
                    "battery": info.get("battery"),
                    "last_seen": round(agent.last_seen, 1),
                    "agent": True,
                })
        return out

    def is_agent(self, serial: str) -> bool:
        with self._lock:
            return serial in self._agents

    # ------------------------------------------------------------------ #
    # command relay (dashboard → agent → result)
    # ------------------------------------------------------------------ #
    def submit(self, agent_id: str, command: dict,
               timeout: float = 12.0) -> dict:
        """Queue one command, wait for the agent's reply, return it."""
        with self._lock:
            agent = self._agents.get(agent_id)
            if not agent:
                raise KeyError(agent_id)
            if time.time() - agent.last_seen > 30:
                raise AgentError("agent offline (no heartbeat in 30 s)")
            if not agent.allowed():
                raise AgentError("agent rate limit exceeded")
            with agent.lock:
                agent.command_seq += 1
                seq = agent.command_seq
                import threading as _t
                waiter = _t.Event()
                agent.pending[seq] = {"cmd": command, "event": waiter,
                                      "ts": time.time()}
        events.publish("agent_command", agent=agent_id, seq=seq,
                       action=str(command.get("action", "?")))
        # the agent picks the command up on its WebSocket
        if not waiter.wait(timeout):
            with agent.lock:
                agent.pending.pop(seq, None)
            raise AgentError(f"agent did not answer within {timeout:.0f}s "
                             "(is the app open on the phone?)")
        with agent.lock:
            result = agent.results.pop(seq, None)
        if result is None:
            raise AgentError("agent connection lost")
        if not result.get("ok"):
            raise RuntimeError(str(result.get("error") or "agent error"))
        return result.get("data") or {"ok": True}

    # ---- agent-side WebSocket protocol -------------------------------- #
    def poll_commands(self, agent_id: str) -> list[dict]:
        """Called by the /ws/agent handler: commands waiting for delivery."""
        with self._lock:
            agent = self._agents.get(agent_id)
            if not agent:
                raise KeyError(agent_id)
            agent.touch()
        out = []
        with agent.lock:
            for seq in list(agent.pending):
                entry = agent.pending[seq]
                out.append({"seq": seq, **entry["cmd"]})
                entry["delivered"] = time.time()
        return out

    def report_result(self, agent_id: str, seq: int, ok: bool,
                      data: dict | None = None, error: str | None = None):
        with self._lock:
            agent = self._agents.get(agent_id)
            if not agent:
                raise KeyError(agent_id)
            agent.touch()
        with agent.lock:
            entry = agent.pending.pop(seq, None)
            agent.results[seq] = {"ok": ok, "data": data, "error": error}
            if entry:
                entry["event"].set()
        if ok:
            events.publish("agent_result", agent=agent_id, seq=seq)

    def stats(self) -> dict:
        with self._lock:
            return {"agents": len(self._agents),
                    "ids": sorted(self._agents.keys())}
