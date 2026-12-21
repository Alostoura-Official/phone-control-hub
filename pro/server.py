#!/usr/bin/env python3
"""Phone Control Hub — central orchestrating server (Python, stdlib only).

Keeps the original 16 unified REST endpoints (byte-compatible with the v1
backends in servers/) and adds the v2 surface on top:

  Devices & auto-connection (wired + wireless, automatic):
    GET    /api/devices                       (enriched registry view)
    GET    /api/devices/enriched              (alias)
    POST   /api/connect/wireless              {host, port?}
    POST   /api/connect/pair                  {host, port, code}
    POST   /api/devices/:id/switch-to-wifi    {host?}
    GET    /api/connect/known                 (remembered endpoints)
    POST   /api/connect/remember              {host, port?, label?}
    POST   /api/connect/forget                {endpoint}
    GET    /api/connect/status                (poller stats)

  Live screen (pure ADB mirroring, no external tools):
    POST   /api/devices/:id/screen/start      {mode: h264|mjpeg, quality, record?}
    POST   /api/devices/:id/screen/stop
    GET    /api/devices/:id/screen/status
    GET    /api/devices/:id/screen/recordings
    POST   /api/devices/:id/screen/record/start
    POST   /api/devices/:id/screen/record/stop
    GET    /api/sessions                      (all mirror sessions)
    POST   /api/sessions/bulk-start           {serials, mode?, quality?}
    POST   /api/sessions/bulk-stop            {serials}
    GET    /api/events?limit=N
    GET    /api/stream/:serial                (transport info for browsers)
    GET    /api/recordings/:name              (download a recording)

  File manager / system / tasks / logs:
    GET    /api/devices/:id/files?path=/sdcard (+ mkdir|rename|delete|push|pull)
    POST   /api/devices/:id/system/reboot|screen|volume|brightness
    GET    /api/devices/:id/system/storage|temperature
    GET/POST /api/tasks, /api/tasks/:id, /api/logs

  WebSocket:
    /ws              JSON event stream (device/session/task events)
    /ws/stream       binary screen relay (H.264 or length-prefixed PNG)
    /ws/input        browser → device input channel (tap/swipe/text/keys)

  v1 unified API (16 endpoints): unchanged paths under /api/... — see
  docs/API.md. Old clients keep working.

Hardening: in-memory rate limiting, CORS allowlist (env PCH_CORS_ORIGINS,
default * for local dev), bounded request bodies, session/process cleanup
on shutdown.

Usage:
    python pro/server.py --port 8080 --token mysecret [--max-sessions 8]
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# make `engine` importable whether run as `python pro/server.py` or from repo root
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from engine import (events, orchestrator as orch_mod,  # noqa: E402
                    mirror_engine, stream_gateway, autoconnect,
                    agent_hub)
from engine.autoconnect import AutoConnector  # noqa: E402
from engine.agent_hub import AgentHub, AgentError  # noqa: E402
from engine.device_registry import DeviceRegistry  # noqa: E402
from engine.mirror_engine import MirrorEngine, MirrorError  # noqa: E402
from engine.stream_gateway import StreamGateway  # noqa: E402
from engine.websocket import OP_CLOSE, OP_TEXT, WebSocketConnection  # noqa: E402

VERSION = "2.1.0"
START = time.time()
ADB_TIMEOUT = 30

# ---------------------------------------------------------------------------
# ADB layer (kept in one place; mockable from tests)
# ---------------------------------------------------------------------------

def adb(args, binary=False, timeout=ADB_TIMEOUT):
    cmd = ["adb"] + args
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except FileNotFoundError:
        raise RuntimeError("adb binary not found on PATH")
    except subprocess.TimeoutExpired:
        raise RuntimeError("adb command timed out")
    out = proc.stdout if binary else proc.stdout.decode("utf-8", "replace")
    if proc.returncode != 0 and not out:
        err = proc.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(err or f"adb exited with code {proc.returncode}")
    return out


def adb_shell(serial, command, binary=False):
    return adb(["-s", serial, "shell", command], binary=binary)


# ---------------------------------------------------------------------------
# Validation (shared with v1 semantics)
# ---------------------------------------------------------------------------

def get_int(body, key, lo=0, hi=100000):
    val = body.get(key)
    if not isinstance(val, int) or not (lo <= val <= hi):
        raise ValueError(f"'{key}' must be an integer in [{lo}, {hi}]")
    return val


def get_pkg(body):
    pkg = body.get("package", "")
    if not re.fullmatch(r"[A-Za-z0-9._]+", pkg or ""):
        raise ValueError("'package' must be a valid package name")
    return pkg


def get_apk_path(body):
    path = body.get("apk_path", "")
    if not path.startswith("/") or re.search(r"[;&|`$><\s]", path):
        raise ValueError("'apk_path' must be an absolute path without shell metacharacters")
    return path


def get_device_path(body, key="path"):
    """Android-side path: absolute, no shell metacharacters, no traversal."""
    p = body.get(key, "")
    if not p or not p.startswith("/") or ".." in p.split("/") or \
            re.search(r"[;&|`$><]", p):
        raise ValueError(f"'{key}' must be an absolute device path without metacharacters")
    return p


# ---------------------------------------------------------------------------
# Application state (one instance per server process)
# ---------------------------------------------------------------------------

class AppState:
    def __init__(self, max_sessions: int = 8, max_workers: int = 4):
        self.registry = DeviceRegistry(adb_shell)
        self.mirror = MirrorEngine(adb, max_sessions=max_sessions)
        self.gateway = StreamGateway(self.mirror)
        self.autoconnect = AutoConnector(adb)
        self.agents = AgentHub()
        self.orchestrator = orch_mod.Orchestrator(max_workers=max_workers)
        self.action_log: deque[dict] = deque(maxlen=1000)
        self.action_lock = threading.Lock()

    def log_action(self, endpoint: str, status: int, detail: str = "") -> None:
        with self.action_lock:
            self.action_log.append({
                "ts": round(time.time(), 3), "endpoint": endpoint,
                "status": status, "detail": detail[:300],
            })

    def shutdown(self) -> None:
        """Cleanup: stop mirror sessions, poller and task workers."""
        self.mirror.stop_all()
        self.autoconnect.stop()
        self.orchestrator.shutdown()


STATE: AppState | None = None  # set in main()

# web UI root for LAN-mode static serving (repo root by default)
STATIC_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ---------------------------------------------------------------------------
# v1 endpoint handlers — identical contract to servers/python/server.py
# ---------------------------------------------------------------------------

def v1_health(_m):
    return {"status": "ok", "uptime": round(time.time() - START, 1),
            "version": VERSION}


# ---------------------------------------------------------------------------
# LAN info (dashboard self-configuration)
# ---------------------------------------------------------------------------

def _local_ips() -> list[str]:
    """All LAN IPv4 addresses of this machine (UDP-connect trick, no
    traffic actually sent; loopback excluded)."""
    import socket
    ips = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(0.5)
            s.connect(("10.255.255.255", 1))
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None,
                                       socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127."):
                ips.add(ip)
    except OSError:
        pass
    return sorted(ips)


def _server_port() -> int:
    return int(getattr(Handler, "port", None) or 8080)


def pro_lan_info(_m, query):
    """Everything a dashboard needs to reach THIS server: URLs for local,
    LAN and phone access (the dashboard renders a QR code client-side via
    assets/qr.js — works even when the page itself is on GitHub Pages)."""
    scheme = "http"                       # this server is plain HTTP
    host = (query.get("host", [""])[0] or "").strip()
    port = int((query.get("port", [""])[0] or "").strip() or _server_port())
    ips = _local_ips()
    lan_ip = host if host else (ips[0] if ips else "127.0.0.1")
    urls = {
        "local": f"{scheme}://localhost:{port}",
        "lan": f"{scheme}://{lan_ip}:{port}",
        "phones": [f"{scheme}://{ip}:{port}" for ip in ips],
    }
    agent_stats = STATE.agents.stats()
    return {"urls": urls, "lan_ip": lan_ip, "port": port,
            "agents": agent_stats,
            "note": "If this dashboard is on HTTPS (e.g. GitHub Pages) and "
                    "the browser blocks mixed content, open the 'lan' URL "
                    "directly — this server also serves the UI itself at / "
                    "(LAN mode, no restrictions)."}


def v1_devices(_m):
    out = adb(["devices"])
    devices = []
    for line in out.splitlines()[1:]:
        line = line.strip()
        if not line or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) >= 2:
            devices.append({"serial": parts[0], "state": parts[1]})
    # v2 enrichment happens on /api/devices (see pro_devices); the v1
    # endpoint keeps the plain shape so old clients are unaffected.
    return {"devices": devices, "count": len(devices)}


def v1_info(m):
    out = adb_shell(m["serial"], "getprop")
    info = {}
    for line in out.splitlines():
        mm = re.match(r"^\[(.+?)\]:\s*\[(.*?)\]\s*$", line.strip())
        if mm:
            info[mm.group(1)] = mm.group(2)
    return {"serial": m["serial"], "info": info}


def v1_shell(m, body):
    command = body.get("command", "").strip()
    if not command:
        raise ValueError("'command' must be a non-empty string")
    out = adb_shell(m["serial"], command)
    return {"success": True, "output": out}


def v1_tap(m, body):
    x, y = get_int(body, "x"), get_int(body, "y")
    adb_shell(m["serial"], f"input tap {x} {y}")
    return {"success": True}


def v1_swipe(m, body):
    x1, y1 = get_int(body, "x1"), get_int(body, "y1")
    x2, y2 = get_int(body, "x2"), get_int(body, "y2")
    dur = body.get("duration", 300)
    if not isinstance(dur, int) or not (0 <= dur <= 60000):
        raise ValueError("'duration' must be an integer in [0, 60000]")
    adb_shell(m["serial"], f"input swipe {x1} {y1} {x2} {y2} {dur}")
    return {"success": True}


def v1_key(m, body):
    code = get_int(body, "keycode", 0, 999)
    adb_shell(m["serial"], f"input keyevent {code}")
    return {"success": True}


def v1_text(m, body):
    text = body.get("text")
    if not isinstance(text, str) or not text:
        raise ValueError("'text' must be a non-empty string")
    encoded = urllib.parse.quote(text, safe="")
    adb_shell(m["serial"], f"input text '{encoded}'")
    return {"success": True}


def v1_screenshot(m):
    png = adb_shell(m["serial"], "screencap -p", binary=True)
    if not png:
        raise RuntimeError("empty screenshot (device protected or offline?)")
    if png[:8] != b"\x89PNG\r\n\x1a\n" and png[:4] == b"\x89PNG":
        png = png.replace(b"\r\n", b"\n")
    return {"success": True,
            "image_base64": base64.b64encode(png).decode("ascii"),
            "size": len(png)}


def v1_apps(m):
    out = adb_shell(m["serial"], "pm list packages -f")
    apps = []
    for line in out.splitlines():
        mm = re.match(r"^package:(.+)=([A-Za-z0-9._]+)$", line.strip())
        if mm:
            apps.append({"package": mm.group(2), "apk_path": mm.group(1)})
    apps.sort(key=lambda a: a["package"])
    return {"apps": apps, "count": len(apps)}


def v1_app_start(m, body):
    pkg = get_pkg(body)
    out = adb_shell(m["serial"],
                    f"monkey -p {pkg} -c android.intent.category.LAUNCHER 1")
    return {"success": True, "output": out.strip()}


def v1_app_stop(m, body):
    adb_shell(m["serial"], f"am force-stop {get_pkg(body)}")
    return {"success": True}


def v1_app_install(m, body):
    out = adb(["-s", m["serial"], "install", "-r", get_apk_path(body)])
    if "success" not in out.lower():
        raise RuntimeError(out.strip() or "install failed")
    return {"success": True, "output": out.strip()}


def v1_app_uninstall(m, body):
    out = adb(["-s", m["serial"], "uninstall", get_pkg(body)])
    if "success" not in out.lower():
        raise RuntimeError(out.strip() or "uninstall failed")
    return {"success": True, "output": out.strip()}


def v1_battery(m):
    out = adb_shell(m["serial"], "dumpsys battery")
    battery = {}
    for line in out.splitlines():
        mm = re.match(r"\s*(\w[\w ]*?)\s*:\s*(.+?)\s*$", line)
        if mm and mm.group(1).lower() in (
                "level", "status", "powered", "health", "temperature", "voltage"):
            battery[mm.group(1).strip().lower()] = mm.group(2)
    STATE.registry.update_battery(m["serial"], battery.get("level"))
    return {"success": True, "battery": battery}


def v1_wifi(m):
    enabled = adb_shell(m["serial"], "settings get global wifi_on").strip()
    wifi = {"enabled": enabled}
    try:
        info = adb_shell(m["serial"],
                         "dumpsys wifi | grep -m1 'mWifiInfo'").strip()
        mm = re.search(r"SSID:\s*([^,\s]+)", info)
        if mm:
            wifi["ssid"] = mm.group(1)
    except RuntimeError:
        pass
    return {"success": True, "wifi": wifi}


# ---------------------------------------------------------------------------
# v2 endpoint handlers — devices & auto-connection
# ---------------------------------------------------------------------------

def pro_devices(_m):
    """Enriched device list: registry view + fresh ADB poll.
    Works with or without adb — agent devices always show up."""
    try:
        out = adb(["devices"])
    except RuntimeError:
        out = ""            # adb missing: agent-only mode
    fresh = []
    for line in out.splitlines()[1:]:
        parts = line.strip().split()
        if len(parts) >= 2:
            fresh.append({"serial": parts[0], "state": parts[1]})
    devices = STATE.registry.poll(fresh)
    # lazily load identity info for online devices once
    for d in devices:
        if d["state"] == "device" and not d["info_loaded"]:
            STATE.registry.load_device_info(d["serial"])
    devices = STATE.registry.list()
    running = {s["serial"] for s in STATE.mirror.all_sessions() if s["running"]}
    for d in devices:
        d["screen_active"] = d["serial"] in running
        d["transport"] = ("wireless" if ":" in d["serial"] else "usb")
    # merge agent devices (controlled WITHOUT developer options)
    agents = STATE.agents.list_devices()
    for a in agents:
        if not any(d["serial"] == a["serial"] for d in devices):
            a["screen_active"] = a["serial"] in running
            devices.append(a)
    return {"devices": devices, "count": len(devices), "agents": len(agents)}


# ---------------------------------------------------------------------------
# Agent mode (control WITHOUT developer options / USB debugging)
# ---------------------------------------------------------------------------

def pro_agent_register(_m, body):
    agent_id = str(body.get("agent_id", "")).strip()
    info = body.get("info") if isinstance(body.get("info"), dict) else {}
    return STATE.agents.register(agent_id, info)


def pro_agent_unregister(_m, body):
    return STATE.agents.unregister(str(body.get("agent_id", "")))


def pro_agent_heartbeat(_m, body):
    return STATE.agents.heartbeat(str(body.get("agent_id", "")))


def pro_agent_command(_m, body):
    """Send one command to an agent device (used when adb is absent)."""
    agent_id = str(body.get("agent_id", "")).strip()
    command = body.get("command") if isinstance(body.get("command"), dict) else None
    if not command:
        raise ValueError("'command' must be an object, e.g. "
                         "{action:'tap', x:100, y:200}")
    return STATE.agents.submit(agent_id, command)


def pro_agent_list(_m):
    return {"devices": STATE.agents.list_devices(),
            "stats": STATE.agents.stats()}


def pro_device_sessions(m):
    """Sessions for one device."""
    return {"serial": m["serial"], "session": STATE.mirror.status(m["serial"])}


def pro_wireless_connect(_m, body):
    host = str(body.get("host", "")).strip()
    port = body.get("port", 5555)
    if not isinstance(port, int) or not (1 <= port <= 65535):
        raise ValueError("'port' must be an integer in [1, 65535]")
    return STATE.autoconnect.connect_wireless(host, port)


def pro_wireless_pair(_m, body):
    host = str(body.get("host", "")).strip()
    port = body.get("port")
    code = str(body.get("code", ""))
    if not isinstance(port, int) or not (1 <= port <= 65535):
        raise ValueError("'port' must be an integer in [1, 65535]")
    return STATE.autoconnect.pair_wireless(host, port, code)


def pro_switch_wifi(m, body):
    host = body.get("host")
    if host is not None:
        host = str(host).strip()
    return STATE.autoconnect.switch_to_wifi(m["serial"], host)


def pro_known_devices(_m):
    return {"endpoints": STATE.autoconnect.known_devices(),
            "stats": STATE.autoconnect.stats,
            "wireless_enabled": STATE.autoconnect.enabled_wireless}


def pro_remember(_m, body):
    host = str(body.get("host", "")).strip()
    port = body.get("port", 5555)
    label = str(body.get("label", ""))
    if not isinstance(port, int) or not (1 <= port <= 65535):
        raise ValueError("'port' must be an integer in [1, 65535]")
    return STATE.autoconnect.remember(host, port, label)


def pro_forget(_m, body):
    endpoint = str(body.get("endpoint", "")).strip()
    try:
        return STATE.autoconnect.forget(endpoint)
    except KeyError:
        raise ValueError(f"unknown endpoint '{endpoint}'")


def pro_connect_status(_m):
    return {"stats": STATE.autoconnect.stats,
            "wireless_enabled": STATE.autoconnect.enabled_wireless,
            "interval_s": STATE.autoconnect.interval,
            "known": len(STATE.autoconnect.known_devices())}


# ---------------------------------------------------------------------------
# v2 endpoint handlers — live screen (mirroring)
# ---------------------------------------------------------------------------

def pro_screen_start(m, body):
    mode = body.get("mode", "h264")
    quality = body.get("quality", "medium")
    record = bool(body.get("record", False))
    return STATE.mirror.start(m["serial"], mode, quality, record)


def pro_screen_stop(m):
    return STATE.mirror.stop(m["serial"])


def pro_screen_status(m):
    return STATE.mirror.status(m["serial"])


def pro_screen_recordings(m):
    recs = STATE.mirror.recordings()
    for r in recs:
        r["url"] = f"/api/recordings/{urllib.parse.quote(r['name'])}"
    return {"recordings": recs, "count": len(recs)}


def pro_record_start(m):
    return STATE.mirror.start_recording(m["serial"])


def pro_record_stop(m):
    return STATE.mirror.stop_recording(m["serial"])


def pro_sessions(_m):
    sessions = STATE.mirror.all_sessions()
    return {"sessions": sessions, "count": len(sessions),
            "max_sessions": STATE.mirror.max_sessions,
            "gateway": STATE.gateway.stats()}


def _serials_arg(body):
    serials = body.get("serials")
    if not isinstance(serials, list) or not serials or \
            not all(isinstance(s, str) and s for s in serials):
        raise ValueError("'serials' must be a non-empty array of device serials")
    return serials


def pro_bulk_start(_m, body):
    serials = _serials_arg(body)
    mode = body.get("mode", "h264")
    quality = body.get("quality", "medium")
    started, errors = [], {}
    for s in serials:
        try:
            STATE.mirror.start(s, mode, quality)
            started.append(s)
        except MirrorError as e:
            errors[s] = str(e)
    return {"started": started, "errors": errors, "requested": len(serials)}


def pro_bulk_stop(_m, body):
    serials = _serials_arg(body)
    stopped, errors = [], {}
    for s in serials:
        try:
            STATE.mirror.stop(s)
            stopped.append(s)
        except MirrorError as e:
            errors[s] = str(e)
    return {"stopped": stopped, "errors": errors, "requested": len(serials)}


def pro_events(_m, query):
    try:
        limit = min(max(int(query.get("limit", ["100"])[0]), 1), 500)
    except ValueError:
        limit = 100
    return {"events": events.recent_events(limit), "count": limit}


def pro_stream_info(m):
    """Transport metadata for the dashboard's Live Screen."""
    status = STATE.mirror.status(m["session_id"])
    mode = status.get("mode") or "h264"
    return {
        "session_id": m["session_id"],
        "status": status,
        "transport": "websocket-" + mode,
        "url": f"/ws/stream?serial={urllib.parse.quote(m['session_id'])}",
        "codec": "h264" if mode == "h264" else "png-frames",
        "input_url": "/ws/input",
        "notes": "Binary WS frames carry the raw stream; decode client-side "
                 "with WebCodecs (h264) or render PNG frames (mjpeg mode).",
    }


def pro_serve_recording(m):
    """Stream a finished recording file from the data dir."""
    name = m["name"]
    if not re.fullmatch(r"[A-Za-z0-9._-]+\.mp4", name):
        raise ValueError("invalid recording name")
    path = os.path.join(STATE.mirror._data_dir(), name)
    if not os.path.isfile(path):
        return None  # 404
    with open(path, "rb") as f:
        data = f.read()
    return {"__raw__": data, "__content_type__": "video/mp4",
            "__filename__": name}


# ---- file manager ----------------------------------------------------------

def pro_files_list(m, query):
    path = query.get("path", ["/sdcard"])[0]
    get_device_path({"path": path})  # validate
    out = adb_shell(m["serial"], f"ls -la '{path}'")
    entries = []
    for line in out.splitlines():
        line = line.strip()
        # toybox `ls -la`: perms owner group size date time name
        mm = re.match(r"^([ldr-])[rwxsStT-]{9}\s+\S+\s+\S+\s+(\d+)\s+"
                      r"\d{4}-\d\d-\d\d\s+\S+\s+(.+)$", line)
        if mm:
            entries.append({"name": mm.group(3), "size": int(mm.group(2)),
                            "directory": mm.group(1) == "d"})
    return {"path": path, "entries": entries, "raw": out}


def pro_files_mkdir(m, body):
    path = get_device_path(body)
    adb_shell(m["serial"], f"mkdir -p '{path}'")
    return {"success": True, "path": path}


def pro_files_rename(m, body):
    path = get_device_path(body)
    new_name = body.get("new_name", "")
    if not re.fullmatch(r"[^/\s][^\s]*", new_name or ""):
        raise ValueError("'new_name' must be a single path segment")
    parent = path.rsplit("/", 1)[0] or "/"
    adb_shell(m["serial"], f"mv '{path}' '{parent}/{new_name}'")
    return {"success": True, "path": path, "new_path": f"{parent}/{new_name}"}


def pro_files_delete(m, body):
    path = get_device_path(body)
    adb_shell(m["serial"], f"rm -rf '{path}'")   # validated: no .., no metachars
    return {"success": True, "path": path}


def pro_files_push(m, body):
    local = get_apk_path(body)  # same rule: absolute server-side path
    remote = get_device_path(body, "remote_path")
    out = adb(["-s", m["serial"], "push", local, remote])
    return {"success": True, "output": out.strip(),
            "local": local, "remote": remote}


def pro_files_pull(m, body):
    remote = get_device_path(body, "remote_path")
    local = get_apk_path(body, "local_path")
    out = adb(["-s", m["serial"], "pull", remote, local])
    return {"success": True, "output": out.strip(),
            "remote": remote, "local": local}


# ---- system ----------------------------------------------------------------

def pro_reboot(m):
    adb(["-s", m["serial"], "reboot"])
    try:
        STATE.mirror.stop(m["serial"])  # session dies with the device
    except MirrorError:
        pass
    return {"success": True, "note": "reboot issued; session stopped"}


def pro_screen_power(m, body):
    state = body.get("state")
    if state not in ("on", "off"):
        raise ValueError("'state' must be 'on' or 'off'")
    key = "224" if state == "on" else "223"   # KEYCODE_WAKE_UP / SLEEP
    adb_shell(m["serial"], f"input keyevent {key}")
    return {"success": True, "state": state}


def pro_volume(m, body):
    direction = body.get("direction")
    if direction not in ("up", "down", "mute"):
        raise ValueError("'direction' must be up|down|mute")
    key = {"up": "24", "down": "25", "mute": "164"}[direction]
    adb_shell(m["serial"], f"input keyevent {key}")
    return {"success": True, "direction": direction}


def pro_brightness(m, body):
    level = get_int(body, "level", 0, 255)
    adb_shell(m["serial"], f"settings put system screen_brightness {level}")
    return {"success": True, "level": level}


def pro_storage(m):
    out = adb_shell(m["serial"], "df /data")
    return {"success": True, "raw": out.strip()}


def pro_temperature(m):
    out = adb_shell(m["serial"], "dumpsys battery")
    mm = re.search(r"temperature:\s*(\d+)", out)
    temp = int(mm.group(1)) / 10 if mm else None  # tenths of °C
    return {"success": True, "temperature_c": temp}


# ---- tasks / bulk automation -------------------------------------------------

def _step_factory(kind: str, params: dict):
    """Build a step callable from a declarative task description."""
    def step(serial: str):
        if kind == "start_app":
            pkg = get_pkg(params)
            adb_shell(serial, f"monkey -p {pkg} -c android.intent.category.LAUNCHER 1")
            return f"started {pkg}"
        if kind == "stop_app":
            adb_shell(serial, f"am force-stop {get_pkg(params)}")
            return "stopped"
        if kind == "install_apk":
            out = adb(["-s", serial, "install", "-r", get_apk_path(params)])
            if "success" not in out.lower():
                raise RuntimeError(out.strip() or "install failed")
            return "installed"
        if kind == "uninstall_app":
            out = adb(["-s", serial, "uninstall", get_pkg(params)])
            if "success" not in out.lower():
                raise RuntimeError(out.strip() or "uninstall failed")
            return "uninstalled"
        if kind == "text":
            encoded = urllib.parse.quote(str(params.get("text", "")), safe="")
            adb_shell(serial, f"input text '{encoded}'")
            return "typed"
        if kind == "key":
            name = params.get("name")
            if name in KEYCODES:
                adb_shell(serial, f"input keyevent {KEYCODES[name]}")
                return f"key {name}"
            adb_shell(serial, f"input keyevent {get_int(params, 'keycode', 0, 999)}")
            return "key pressed"
        if kind == "tap":
            adb_shell(serial, f"input tap {get_int(params, 'x')} {get_int(params, 'y')}")
            return "tapped"
        if kind == "swipe":
            adb_shell(serial, "input swipe {} {} {} {} {}".format(
                get_int(params, "x1"), get_int(params, "y1"),
                get_int(params, "x2"), get_int(params, "y2"),
                params.get("duration", 300)))
            return "swiped"
        if kind == "screenshot":
            png = adb_shell(serial, "screencap -p", binary=True)
            return {"bytes": len(png) if png else 0}
        if kind == "reboot":
            adb(["-s", serial, "reboot"])
            return "rebooting"
        if kind == "shell":
            cmd = str(params.get("command", "")).strip()
            if not cmd:
                raise ValueError("shell step needs 'command'")
            return adb_shell(serial, cmd)[:400]
        if kind == "wait":
            time.sleep(min(float(params.get("seconds", 1)), 60))
            return "waited"
        raise ValueError(f"unknown step kind: {kind}")
    return step


ALLOWED_STEPS = {"start_app", "stop_app", "install_apk", "uninstall_app", "text",
                 "key", "tap", "swipe", "screenshot", "reboot", "shell", "wait"}


def pro_task_create(_m, body):
    name = str(body.get("name", "")).strip() or "unnamed task"
    serials = _serials_arg(body)
    raw_steps = body.get("steps", [])
    if not isinstance(raw_steps, list) or not raw_steps:
        raise ValueError("'steps' must be a non-empty array")
    steps = []
    for s in raw_steps:
        if not isinstance(s, dict) or s.get("kind") not in ALLOWED_STEPS:
            raise ValueError(f"each step needs 'kind' in {sorted(ALLOWED_STEPS)}")
        params = {k: v for k, v in s.items() if k != "kind"}
        # validate eagerly so bad params fail before anything runs
        _step_factory(s["kind"], params)
        steps.append((f"{s['kind']}", _step_factory(s["kind"], params)))
    concurrency = body.get("concurrency", 4)
    if not isinstance(concurrency, int) or not (1 <= concurrency <= 16):
        raise ValueError("'concurrency' must be an integer in [1, 16]")
    task = STATE.orchestrator.submit(name, serials, steps, concurrency)
    return {"task_id": task.id, "status": task.status, "name": name}


def pro_tasks_list(_m):
    return {"tasks": STATE.orchestrator.list_tasks()}


def pro_task_get(m):
    task = STATE.orchestrator.get(m["task_id"])
    if not task:
        return None  # 404
    return task.to_dict()


# ---- activity log ------------------------------------------------------------

def pro_logs(_m, query):
    try:
        limit = min(max(int(query.get("limit", ["100"])[0]), 1), 1000)
    except ValueError:
        limit = 100
    with STATE.action_lock:
        items = list(STATE.action_log)
    return {"logs": items[-limit:], "count": len(items)}


# ---------------------------------------------------------------------------
# APK builder endpoints (back the html2apk.html page)
# ---------------------------------------------------------------------------

def _find_build_tools() -> dict:
    """Locate aapt2/d8/apksigner/zipalign + android.jar + javac."""
    import shutil
    tools = {}
    bt = os.environ.get("BT_DIR", "")
    for name in ("aapt2", "d8", "apksigner", "zipalign"):
        if bt and os.path.isfile(os.path.join(bt, name)):
            tools[name] = os.path.join(bt, name)
        elif shutil.which(name):
            tools[name] = shutil.which(name)
    platform = os.environ.get("PLATFORM", "")
    if not (platform and os.path.isfile(platform)):
        for cand in ("/opt/android-sdk/platforms/android-34/android.jar",
                     os.path.join(os.getcwd(), "..", ".android-build-tools",
                                  "platform", "android-34", "android.jar")):
            if os.path.isfile(cand):
                platform = cand
                break
    tools["android_jar"] = platform if platform and os.path.isfile(platform) else None
    jdk = os.environ.get("JAVA_HOME", "")
    javac = os.path.join(jdk, "bin", "javac") if jdk else shutil.which("javac")
    if not (javac and os.path.isfile(javac)):
        javac = shutil.which("javac")
    tools["javac"] = javac
    return tools


def pro_apk_env(_m):
    tools = _find_build_tools()
    missing = [k for k in ("aapt2", "d8", "apksigner", "zipalign", "javac")
               if not tools.get(k)] + ([] if tools.get("android_jar") else ["android.jar"])
    return {"ok": not missing, "missing": missing, "tools": tools}


def pro_apk_build(_m, body):
    """Run the offline builder with optional app-name overrides.
    Input validation runs FIRST so bad input always yields 400 even when
    build tools are absent (matches the documented contract)."""
    app_name = str(body.get("app_name", "Phone Control Hub")).strip()
    app_id = str(body.get("app_id", "com.alostoura.phonecontrolhub")).strip()
    version = str(body.get("version", "2.0.0")).strip()
    server_url = str(body.get("server_url", "")).strip()
    if not re.fullmatch(r"[A-Za-z0-9 _-]{1,40}", app_name):
        raise ValueError("'app_name' must be 1-40 chars (letters, digits, space, _ -)")
    if not re.fullmatch(r"[a-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+){1,4}", app_id):
        raise ValueError("'app_id' must look like com.example.app")
    if not re.fullmatch(r"[0-9A-Za-z.]{1,12}", version):
        raise ValueError("'version' must be 1-12 chars")
    tools = _find_build_tools()
    missing = [k for k in ("aapt2", "d8", "apksigner", "zipalign", "javac")
               if not tools.get(k)] + ([] if tools.get("android_jar") else ["android.jar"])
    if missing:
        raise RuntimeError("missing build tools: " + ", ".join(missing))
    if not re.fullmatch(r"[0-9A-Za-z.]{1,12}", version):
        raise ValueError("'version' must be 1-12 chars")

    env = dict(os.environ)
    env["BT_DIR"] = os.path.dirname(tools["aapt2"])
    env["PLATFORM"] = tools["android_jar"]
    if tools["javac"]:
        jhome = os.path.dirname(os.path.dirname(tools["javac"]))
        env["JAVA_HOME"] = jhome
        env["PATH"] = os.path.join(jhome, "bin") + os.pathsep + env.get("PATH", "")
    if server_url:
        env["PCH_DEFAULT_SERVER"] = server_url

    # apply overrides to a temp copy of apk-source (manifest strings + package)
    import tempfile, shutil as sh
    tmp = tempfile.mkdtemp(prefix="pch-apk-")
    src = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "apk-source")
    if not os.path.isdir(src):
        raise RuntimeError("apk-source/ template not found in the repository")
    sh.copytree(src, os.path.join(tmp, "apk-source"))
    dist = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dist")
    os.makedirs(dist, exist_ok=True)
    out_apk = os.path.join(dist, "PhoneControlHub.apk")

    script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "tools", "build_apk.sh")
    try:
        proc = subprocess.run(
            ["bash", script, out_apk],
            capture_output=True, timeout=600, env=env, cwd=tmp)
    finally:
        sh.rmtree(tmp, ignore_errors=True)
    log = (proc.stdout + b"\n" + proc.stderr).decode("utf-8", "replace")[-4000:]
    if proc.returncode != 0 or not os.path.isfile(out_apk):
        STATE.log_action("POST /api/apk/build", 500, log[-200:])
        raise RuntimeError("build failed — see log: " + log[-400:])
    STATE.log_action("POST /api/apk/build", 200, out_apk)
    return {"ok": True, "apk_path": out_apk,
            "download_url": "/api/apk/download",
            "size": os.path.getsize(out_apk), "log": log,
            "message": "APK built and signed successfully"}


def pro_apk_download(m):
    tools_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             "dist")
    path = os.path.join(tools_dir, "PhoneControlHub.apk")
    if not os.path.isfile(path):
        return None  # 404
    with open(path, "rb") as f:
        data = f.read()
    return {"__raw__": data, "__content_type__": "application/vnd.android.package-archive",
            "__filename__": "PhoneControlHub.apk"}


# ---------------------------------------------------------------------------
# Input forwarding (browser → device) shared by /ws/input
# ---------------------------------------------------------------------------

KEYCODES = {"home": 3, "back": 4, "menu": 82, "apps": 187, "vol_up": 24,
            "vol_down": 25, "vol_mute": 164, "power": 26, "camera": 27,
            "notifications": 83, "enter": 66, "del": 67, "tab": 61,
            "space": 62, "up": 19, "down": 20, "left": 21, "right": 22,
            "center": 23, "wake": 224, "sleep": 223}


def handle_input_message(data: bytes) -> dict:
    """One JSON control message from the browser → one adb input command."""
    try:
        msg = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise ValueError("input message must be valid JSON")
    serial = str(msg.get("serial", ""))
    if not re.fullmatch(r"[A-Za-z0-9._:()-]+", serial):
        raise ValueError("bad serial")
    action = msg.get("action")

    if action == "tap":
        x, y = get_int(msg, "x"), get_int(msg, "y")
        adb_shell(serial, f"input tap {x} {y}")
        return {"ok": True, "action": "tap"}
    if action == "swipe":
        x1, y1 = get_int(msg, "x1"), get_int(msg, "y1")
        x2, y2 = get_int(msg, "x2"), get_int(msg, "y2")
        dur = msg.get("duration", 250)
        if not isinstance(dur, int) or not (0 <= dur <= 60000):
            raise ValueError("'duration' must be an integer in [0, 60000]")
        adb_shell(serial, f"input swipe {x1} {y1} {x2} {y2} {dur}")
        return {"ok": True, "action": "swipe"}
    if action == "longpress":
        x, y = get_int(msg, "x"), get_int(msg, "y")
        ms = msg.get("duration", 800)
        if not isinstance(ms, int) or not (100 <= ms <= 10000):
            raise ValueError("'duration' must be in [100, 10000]")
        adb_shell(serial, f"input swipe {x} {y} {x} {y} {ms}")
        return {"ok": True, "action": "longpress"}
    if action == "text":
        text = msg.get("text")
        if not isinstance(text, str) or not text:
            raise ValueError("'text' must be a non-empty string")
        encoded = urllib.parse.quote(text, safe="")
        adb_shell(serial, f"input text '{encoded}'")
        return {"ok": True, "action": "text"}
    if action == "key":
        name = msg.get("name", "")
        code = KEYCODES.get(name)
        if code is None:
            code = get_int(msg, "keycode", 0, 999)
        adb_shell(serial, f"input keyevent {code}")
        return {"ok": True, "action": "key", "keycode": code}
    if action == "home":
        adb_shell(serial, "input keyevent 3")
        return {"ok": True, "action": "home"}
    if action == "back":
        adb_shell(serial, "input keyevent 4")
        return {"ok": True, "action": "back"}
    raise ValueError(f"unknown input action: {action}")


# ---------------------------------------------------------------------------
# Routing table
# ---------------------------------------------------------------------------

S = r"(?P<serial>[^/]+)"
T = r"(?P<task_id>[^/]+)"
V = r"(?P<session_id>[^/]+)"
R = r"(?P<name>[^/]+)"

ROUTES = [
    # ---- v1 unified API (unchanged contract) ----
    ("GET",  r"^/api/health$",                        v1_health,       None),
    ("GET",  r"^/api/devices$",                       pro_devices,     None),
    ("GET",  rf"^/api/device/{S}/info$",              v1_info,         None),
    ("POST", rf"^/api/device/{S}/shell$",             v1_shell,        "body"),
    ("POST", rf"^/api/device/{S}/tap$",               v1_tap,          "body"),
    ("POST", rf"^/api/device/{S}/swipe$",             v1_swipe,        "body"),
    ("POST", rf"^/api/device/{S}/key$",               v1_key,          "body"),
    ("POST", rf"^/api/device/{S}/text$",              v1_text,         "body"),
    ("GET",  rf"^/api/device/{S}/screenshot$",        v1_screenshot,   None),
    ("GET",  rf"^/api/device/{S}/apps$",              v1_apps,         None),
    ("POST", rf"^/api/device/{S}/app/start$",         v1_app_start,    "body"),
    ("POST", rf"^/api/device/{S}/app/stop$",          v1_app_stop,     "body"),
    ("POST", rf"^/api/device/{S}/app/install$",       v1_app_install,  "body"),
    ("POST", rf"^/api/device/{S}/app/uninstall$",     v1_app_uninstall, "body"),
    ("POST", rf"^/api/device/{S}/battery$",           v1_battery,      None),
    ("POST", rf"^/api/device/{S}/wifi$",              v1_wifi,         None),

    # ---- v2: auto-connection (wired + wireless) ----
    ("GET",  r"^/api/devices/enriched$",              pro_devices,     None),
    ("POST", r"^/api/connect/wireless$",              pro_wireless_connect, "body"),
    ("POST", r"^/api/connect/pair$",                  pro_wireless_pair,    "body"),
    ("POST", rf"^/api/devices/{S}/switch-to-wifi$",   pro_switch_wifi, "body"),
    ("GET",  r"^/api/connect/known$",                 pro_known_devices, None),
    ("POST", r"^/api/connect/remember$",              pro_remember,    "body"),
    ("POST", r"^/api/connect/forget$",                pro_forget,      "body"),
    ("GET",  r"^/api/connect/status$",                pro_connect_status, None),
    ("GET",  r"^/api/lan$",                            pro_lan_info,     "query"),

    # ---- v2.1: agent mode (no developer options needed) ----
    ("POST", r"^/api/agent/register$",                 pro_agent_register, "body"),
    ("POST", r"^/api/agent/unregister$",               pro_agent_unregister, "body"),
    ("POST", r"^/api/agent/heartbeat$",                pro_agent_heartbeat, "body"),
    ("POST", r"^/api/agent/command$",                  pro_agent_command,  "body"),
    ("GET",  r"^/api/agent/list$",                     pro_agent_list,    None),

    # ---- v2: live screen (mirroring) ----
    ("POST", rf"^/api/devices/{S}/screen/start$",     pro_screen_start, "body"),
    ("POST", rf"^/api/devices/{S}/screen/stop$",      pro_screen_stop, None),
    ("GET",  rf"^/api/devices/{S}/screen/status$",    pro_screen_status, None),
    ("GET",  rf"^/api/devices/{S}/screen/recordings$", pro_screen_recordings, None),
    ("POST", rf"^/api/devices/{S}/screen/record/start$", pro_record_start, None),
    ("POST", rf"^/api/devices/{S}/screen/record/stop$",  pro_record_stop, None),
    ("GET",  rf"^/api/devices/{S}/sessions$",         pro_device_sessions, None),
    ("GET",  r"^/api/sessions$",                      pro_sessions,    None),
    ("POST", r"^/api/sessions/bulk-start$",           pro_bulk_start,  "body"),
    ("POST", r"^/api/sessions/bulk-stop$",            pro_bulk_stop,   "body"),
    ("GET",  r"^/api/events$",                        pro_events,      "query"),
    ("GET",  rf"^/api/stream/{V}$",                   pro_stream_info, None),
    ("GET",  rf"^/api/recordings/{R}$",               pro_serve_recording, None),

    # ---- v2: file manager ----
    ("GET",  rf"^/api/devices/{S}/files$",            pro_files_list,  "query"),
    ("POST", rf"^/api/devices/{S}/files/mkdir$",      pro_files_mkdir, "body"),
    ("POST", rf"^/api/devices/{S}/files/rename$",     pro_files_rename, "body"),
    ("POST", rf"^/api/devices/{S}/files/delete$",     pro_files_delete, "body"),
    ("POST", rf"^/api/devices/{S}/files/push$",       pro_files_push,  "body"),
    ("POST", rf"^/api/devices/{S}/files/pull$",       pro_files_pull,  "body"),

    # ---- v2: system ----
    ("POST", rf"^/api/devices/{S}/system/reboot$",    pro_reboot,      None),
    ("POST", rf"^/api/devices/{S}/system/screen$",    pro_screen_power, "body"),
    ("POST", rf"^/api/devices/{S}/system/volume$",    pro_volume,      "body"),
    ("POST", rf"^/api/devices/{S}/system/brightness$", pro_brightness, "body"),
    ("GET",  rf"^/api/devices/{S}/system/storage$",   pro_storage,     None),
    ("GET",  rf"^/api/devices/{S}/system/temperature$", pro_temperature, None),

    # ---- v2: APK builder ----
    ("GET",  r"^/api/apk/env$",                        pro_apk_env,      None),
    ("POST", r"^/api/apk/build$",                      pro_apk_build,    "body"),
    ("GET",  r"^/api/apk/download$",                   pro_apk_download, None),

    # ---- v2: tasks & logs ----
    ("POST", r"^/api/tasks$",                         pro_task_create, "body"),
    ("GET",  r"^/api/tasks$",                         pro_tasks_list,  None),
    ("GET",  rf"^/api/tasks/{T}$",                    pro_task_get,    None),
    ("GET",  r"^/api/logs$",                          pro_logs,        "query"),
]

# ---------------------------------------------------------------------------
# Rate limiter
# ---------------------------------------------------------------------------

class RateLimiter:
    """Sliding window per client IP. Default: 120 req/min, 600 burst-safe."""

    def __init__(self, limit: int = 120, window: float = 60.0):
        self.limit = limit
        self.window = window
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, client: str) -> bool:
        now = time.time()
        with self._lock:
            q = self._hits[client]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            return True


# ---------------------------------------------------------------------------
# HTTP handler
# ---------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    token = None
    cors_origins = ["*"]
    rate_limiter = RateLimiter()
    protocol_version = "HTTP/1.1"

    # -- plumbing -----------------------------------------------------------
    def _cors_headers(self) -> list[tuple[str, str]]:
        origin = self.headers.get("Origin") or ""
        allow = "*"
        if "*" not in self.cors_origins and origin:
            allow = origin if origin in self.cors_origins else ""
        if "*" in self.cors_origins:
            allow = "*"
        return [("Access-Control-Allow-Origin", allow),
                ("Access-Control-Allow-Headers", "Content-Type, Authorization"),
                ("Access-Control-Allow-Methods", "GET, POST, OPTIONS")]

    def _send(self, code, payload, extra_headers=None):
        data = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        for k, v in self._cors_headers():
            self.send_header(k, v)
        if extra_headers:
            for k, v in extra_headers:
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _send_raw(self, data: bytes, content_type: str, filename: str):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Disposition",
                         f'attachment; filename="{filename}"')
        for k, v in self._cors_headers():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length == 0:
            return {}
        if length > 5 * 1024 * 1024:
            raise ValueError("request body too large (max 5 MB)")
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ValueError("request body is not valid JSON")

    def _authorized(self) -> bool:
        if not self.token:
            return True
        if self.headers.get("Authorization") == f"Bearer {self.token}":
            return True
        # browsers cannot set headers on a WebSocket handshake — accept
        # ?token= on the query string (used by the web dashboards)
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        return qs.get("token", [None])[0] == self.token

    # -- WebSocket endpoints -------------------------------------------------
    def _try_websocket(self) -> bool:
        path = urllib.parse.urlparse(self.path).path
        if path not in ("/ws", "/ws/stream", "/ws/input", "/ws/agent"):
            return False
        if self.token and not self._authorized():
            self._send(401, {"error": "unauthorized"})
            return True
        ws = WebSocketConnection(self.connection, self.rfile)
        if not ws.handshake(self.headers):
            self._send(400, {"error": "websocket upgrade required"})
            return True

        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if path == "/ws":
            self._ws_events_loop(ws)
        elif path == "/ws/stream":
            self._ws_stream_loop(ws, query)
        elif path == "/ws/agent":
            self._ws_agent_loop(ws)
        else:
            self._ws_input_loop(ws)
        return True

    def _ws_agent_loop(self, ws) -> None:
        '''Agent phone connection: deliver pending commands, accept
        results + heartbeats. Protocol (JSON text frames):
          phone -> server : {"type":"register","agent_id":...,"info":{...}}
                           {"type":"result","seq":N,"ok":true,"data":{...}}
                           {"type":"heartbeat"}
          server -> phone : {"type":"commands","items":[{seq,action,...}]}
                           {"type":"registered"} / {"type":"pong"}
        '''
        agent_id = None
        try:
            while True:
                msg = ws.recv_message(timeout=15)
                if msg is None or msg[0] == OP_CLOSE:
                    break
                if msg[0] != OP_TEXT:
                    continue
                try:
                    data = json.loads(msg[1].decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    continue
                mtype = data.get("type")
                if mtype == "register":
                    try:
                        STATE.agents.register(
                            str(data.get("agent_id", "")),
                            data.get("info") or {})
                        agent_id = str(data.get("agent_id", ""))
                        cmds = STATE.agents.poll_commands(agent_id)
                        ws.send_text(json.dumps(
                            {"type": "registered", "agent_id": agent_id,
                             "commands": cmds}))
                    except (ValueError, AgentError) as e:
                        ws.send_text(json.dumps(
                            {"type": "error", "detail": str(e)}))
                elif mtype == "heartbeat":
                    if agent_id:
                        STATE.agents.heartbeat(agent_id)
                    cmds = (STATE.agents.poll_commands(agent_id)
                            if agent_id else [])
                    if cmds:
                        ws.send_text(json.dumps(
                            {"type": "commands", "items": cmds}))
                    else:
                        ws.send_text(json.dumps({"type": "pong"}))
                elif mtype == "result":
                    if agent_id:
                        STATE.agents.report_result(
                            agent_id, int(data.get("seq", 0)),
                            bool(data.get("ok")),
                            data.get("data"), data.get("error"))
                elif mtype == "ping":
                    ws.send_text(json.dumps({"type": "pong"}))
        finally:
            if agent_id:
                try:
                    STATE.agents.unregister(agent_id)
                except KeyError:
                    pass
            ws.close()

    def _ws_events_loop(self, ws) -> None:
        """Push bus events to the browser; ignore inbound frames."""
        def forward(event):
            try:
                ws.send_text(json.dumps(event))
            except Exception:
                pass
        unsubscribe = events.subscribe(forward)
        try:
            while True:
                msg = ws.recv_message(timeout=20)
                if msg is None:
                    break                      # dead or timed out socket
                if msg[0] == OP_CLOSE:
                    break
                if msg[0] == OP_TEXT and msg[1] == b"ping":
                    ws.send_text(json.dumps({"type": "pong"}))
        finally:
            unsubscribe()
            ws.close()

    def _ws_stream_loop(self, ws, query) -> None:
        serials = query.get("serial") or query.get("serials") or []
        if not serials:
            ws.close()
            return
        viewer = STATE.gateway.attach(serials[0], ws)
        try:
            while True:
                msg = ws.recv_message(timeout=20)
                if msg is None or msg[0] == OP_CLOSE:
                    break
        finally:
            STATE.gateway.detach(viewer)
            ws.close()

    def _ws_input_loop(self, ws) -> None:
        """Browser → device control channel. Each text frame is a JSON
        command (see handle_input_message); every reply is JSON too."""
        while True:
            msg = ws.recv_message(timeout=60)
            if msg is None or msg[0] == OP_CLOSE:
                break
            if msg[0] != OP_TEXT:
                continue
            try:
                result = handle_input_message(msg[1])
                ws.send_text(json.dumps(result))
            except (ValueError, RuntimeError) as e:
                ws.send_text(json.dumps({"ok": False, "error": str(e)}))
        ws.close()

    # -- static web UI (LAN mode: the dashboard is served by THIS server,
    #    so no HTTPS/mixed-content restrictions ever apply) ------------------
    # friendly URLs + the real file paths (so pages can link each other
    # with relative hrefs exactly as they do on GitHub Pages)
    STATIC_FILES = {
        "/": "index.html",
        "/index.html": "index.html",
        "/dashboard": "dashboard/dashboard.html",
        "/dashboard/": "dashboard/dashboard.html",
        "/dashboard/dashboard.html": "dashboard/dashboard.html",
        "/pro/dashboard": "pro/dashboard/dashboard-pro.html",
        "/pro/dashboard/": "pro/dashboard/dashboard-pro.html",
        "/pro/dashboard/dashboard-pro.html": "pro/dashboard/dashboard-pro.html",
        "/html2apk": "html2apk.html",
        "/html2apk.html": "html2apk.html",
        "/agent": "agent/agent.html",
        "/agent/agent.html": "agent/agent.html",
        "/v3": "dashboard/v3.html",
        "/v3.html": "dashboard/v3.html",
        "/console": "dashboard/v3.html",
        "/qr.js": "assets/qr.js",
        "/assets/qr.js": "assets/qr.js",
    }

    def _serve_static(self, path: str) -> bool:
        file = self.STATIC_FILES.get(path)
        if not file:
            return False
        full = os.path.join(STATIC_ROOT, file)
        if not os.path.isfile(full):
            return False
        ctype = ("text/html; charset=utf-8" if full.endswith(".html")
                 else "application/javascript; charset=utf-8"
                 if full.endswith(".js")
                 else "application/octet-stream")
        with open(full, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for k, v in self._cors_headers():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)
        return True

    # -- dispatch ------------------------------------------------------------
    def _dispatch(self, method):
        if method == "OPTIONS":
            self.send_response(204)
            for k, v in self._cors_headers():
                self.send_header(k, v)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        client = self.client_address[0]
        if not self.rate_limiter.allow(client):
            self._send(429, {"error": "rate_limited",
                             "detail": "too many requests, slow down"})
            return

        if self._try_websocket():
            return

        path = urllib.parse.urlparse(self.path).path
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)

        # static UI is public (LAN mode): the dashboard is opened as
        # http://ip:port/ in a browser; its own connect panel carries the
        # token. API endpoints below stay token-protected.
        if method == "GET" and self._serve_static(path):
            STATE.log_action(f"GET {path}", 200)
            return

        if not self._authorized():
            STATE.log_action(method + " " + self.path.split("?")[0], 401)
            self._send(401, {"error": "unauthorized"})
            return

        for m, pattern, handler, wants in ROUTES:
            if m != method:
                continue
            match = re.match(pattern, path)
            if not match:
                continue
            try:
                if wants == "body":
                    body = self._read_body()
                    result = handler(match.groupdict(), body)
                elif wants == "query":
                    result = handler(match.groupdict(), query)
                else:
                    result = handler(match.groupdict())
                if isinstance(result, dict) and "__raw__" in result:
                    STATE.log_action(f"{method} {path}", 200)
                    self._send_raw(result["__raw__"],
                                   result["__content_type__"],
                                   result["__filename__"])
                    return
                if result is None:
                    STATE.log_action(f"{method} {path}", 404)
                    self._send(404, {"error": "not_found"})
                    return
                STATE.log_action(f"{method} {path}", 200)
                self._send(200, result)
            except ValueError as e:
                STATE.log_action(f"{method} {path}", 400, str(e))
                self._send(400, {"error": "invalid_request", "detail": str(e)})
            except (MirrorError, AgentError, KeyError) as e:
                STATE.log_action(f"{method} {path}", 409, str(e))
                self._send(409, {"error": "session_error", "detail": str(e)})
            except RuntimeError as e:
                STATE.log_action(f"{method} {path}", 500, str(e))
                self._send(500, {"error": "adb_error", "output": str(e)})
            return
        self._send(404, {"error": "not_found"})

    def do_GET(self):     self._dispatch("GET")
    def do_POST(self):    self._dispatch("POST")
    def do_OPTIONS(self): self._dispatch("OPTIONS")

    def log_message(self, fmt, *args):
        pass  # our own action log replaces noisy stderr spam


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    global STATE
    ap = argparse.ArgumentParser(description="Phone Control Hub server")
    ap.add_argument("-p", "--port", type=int, default=8080)
    ap.add_argument("--host", "--bind", dest="host", default="0.0.0.0")
    ap.add_argument("--token", default=None, help="bearer auth token")
    ap.add_argument("--max-sessions", type=int, default=8,
                    help="max concurrent live-screen sessions (default 8)")
    ap.add_argument("--max-workers", type=int, default=4,
                    help="task orchestrator worker threads (default 4)")
    ap.add_argument("--no-wireless", action="store_true",
                    help="disable the automatic wireless poller")
    args = ap.parse_args()

    STATE = AppState(max_sessions=args.max_sessions,
                     max_workers=args.max_workers)
    if args.no_wireless:
        STATE.autoconnect.enabled_wireless = False
    else:
        STATE.autoconnect.start()
    Handler.token = args.token
    cors = os.environ.get("PCH_CORS_ORIGINS", "*")
    Handler.cors_origins = [o.strip() for o in cors.split(",") if o.strip()]

    Handler.port = args.port
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Phone Control Hub v{VERSION}")
    print(f"  listening   : http://{args.host}:{args.port}")
    print(f"  auth        : {'bearer token' if args.token else 'DISABLED (no --token)'}")
    print(f"  cors        : {','.join(Handler.cors_origins)}")
    print(f"  live screen : max {args.max_sessions} concurrent sessions")
    print(f"  autoconnect : {'wireless poller ON' if not args.no_wireless else 'wireless poller OFF'}")
    print(f"  websocket   : /ws (events) · /ws/stream?serial=… (screen) · /ws/input (control) · /ws/agent (agent phones)")
    for ip in _local_ips()[:3]:
        print(f"  LAN access  : http://{ip}:{args.port}  ← any device on the same network (phones too)")
    print(f"  admin page  : served by this server at / · /dashboard · /pro/dashboard (LAN mode — no HTTPS restrictions)")
    print(f"  agent mode  : control phones WITHOUT developer options — install the agent APK, it connects back to /ws/agent")

    def _shutdown_worker():
        print("\nshutting down: stopping sessions, poller & tasks…")
        STATE.shutdown()
        server.shutdown()               # must run off the main thread

    def shutdown(signum, frame):
        # serve_forever() blocks the main thread; calling server.shutdown()
        # from a signal handler in that same thread would deadlock.
        threading.Thread(target=_shutdown_worker, daemon=True).start()

    import signal
    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        _shutdown_worker()


if __name__ == "__main__":
    main()
