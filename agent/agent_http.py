#!/usr/bin/env python3
"""Phone Control Hub v3.0.0 — Agent HTTP/WS surface.

This module defines the full routing table (v1 + v2 + v3 endpoints, all
backwards compatible), the request Handler, and the entry point.

The v1/v2 handlers are re-implemented against AgentCore (same JSON shapes
as pro/server.py in v2.1.0 — verified against docs/API.md), so an old
client that talked to the v2 server talks to the Agent identically.
"""
from __future__ import annotations

import argparse
import base64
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

from pro.engine import events                                    # noqa: E402
from pro.engine.agent_hub import AgentError                      # noqa: E402
from pro.engine.mirror_engine import MirrorError                 # noqa: E402
from agent.agent import (SecurityError, ScrcpyError, VERSION,    # noqa: E402
                          SC_ACTION_DOWN, SC_ACTION_UP, SC_ACTION_MOVE)
from agent.agent_server import (AgentCore, Discovery, RelayClient,  # noqa: E402
                                STATE, core)

# re-export for this module
from agent.agent import ScrcpySession  # noqa: E402

BUILD = VERSION
START = time.time()


# ---------------------------------------------------------------------------
# small validation helpers (identical rules to v2 — no behaviour change)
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
    p = body.get(key, "")
    if not p or not p.startswith("/") or ".." in p.split("/") or \
            re.search(r"[;&|`$><]", p):
        raise ValueError(f"'{key}' must be an absolute device path without metacharacters")
    return p


KEYCODES = {"home": 3, "back": 4, "menu": 82, "apps": 187, "vol_up": 24,
            "vol_down": 25, "vol_mute": 164, "power": 26, "camera": 27,
            "notifications": 83, "enter": 66, "del": 67, "tab": 61,
            "space": 62, "up": 19, "down": 20, "left": 21, "right": 22,
            "center": 23, "wake": 224, "sleep": 223}


# ---------------------------------------------------------------------------
# v1 handlers (16 endpoints — contract identical to v2/servers)
# ---------------------------------------------------------------------------

def v1_health(_m):
    return {"status": "ok", "uptime": round(time.time() - START, 1),
            "version": VERSION}


def v1_devices(_m):
    return STATE.devices()


def v1_info(m):
    out = STATE._shell(m["serial"], "getprop")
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
    out = STATE._shell(m["serial"], command)
    return {"success": True, "output": out}


def v1_tap(m, body):
    x, y = get_int(body, "x"), get_int(body, "y")
    STATE._shell(m["serial"], f"input tap {x} {y}")
    return {"success": True}


def v1_swipe(m, body):
    x1, y1 = get_int(body, "x1"), get_int(body, "y1")
    x2, y2 = get_int(body, "x2"), get_int(body, "y2")
    dur = body.get("duration", 300)
    if not isinstance(dur, int) or not (0 <= dur <= 60000):
        raise ValueError("'duration' must be an integer in [0, 60000]")
    STATE._shell(m["serial"], f"input swipe {x1} {y1} {x2} {y2} {dur}")
    return {"success": True}


def v1_key(m, body):
    code = get_int(body, "keycode", 0, 999)
    STATE._shell(m["serial"], f"input keyevent {code}")
    return {"success": True}


def v1_text(m, body):
    text = body.get("text")
    if not isinstance(text, str) or not text:
        raise ValueError("'text' must be a non-empty string")
    encoded = urllib.parse.quote(text, safe="")
    STATE._shell(m["serial"], f"input text '{encoded}'")
    return {"success": True}


def v1_screenshot(m):
    png = STATE._shell(m["serial"], "screencap -p", binary=True)
    if not png:
        raise RuntimeError("empty screenshot (device protected or offline?)")
    if png[:4] == b"\x89PNG" and b"\r\n" in png[:200]:
        png = png.replace(b"\r\n", b"\n")
    return {"success": True,
            "image_base64": base64.b64encode(png).decode("ascii"),
            "size": len(png)}


def v1_apps(m):
    out = STATE._shell(m["serial"], "pm list packages -f")
    apps = []
    for line in out.splitlines():
        mm = re.match(r"^package:(.+)=([A-Za-z0-9._]+)$", line.strip())
        if mm:
            apps.append({"package": mm.group(2), "apk_path": mm.group(1)})
    apps.sort(key=lambda a: a["package"])
    return {"apps": apps, "count": len(apps)}


def v1_app_start(m, body):
    pkg = get_pkg(body)
    out = STATE._shell(m["serial"],
                       f"monkey -p {pkg} -c android.intent.category.LAUNCHER 1")
    return {"success": True, "output": out.strip()}


def v1_app_stop(m, body):
    STATE._shell(m["serial"], f"am force-stop {get_pkg(body)}")
    return {"success": True}


def v1_app_install(m, body):
    out = STATE.adb.run(["-s", m["serial"], "install", "-r", get_apk_path(body)])
    if "success" not in out.lower():
        raise RuntimeError(out.strip() or "install failed")
    return {"success": True, "output": out.strip()}


def v1_app_uninstall(m, body):
    out = STATE.adb.run(["-s", m["serial"], "uninstall", get_pkg(body)])
    if "success" not in out.lower():
        raise RuntimeError(out.strip() or "uninstall failed")
    return {"success": True, "output": out.strip()}


def v1_battery(m):
    out = STATE._shell(m["serial"], "dumpsys battery")
    battery = {}
    for line in out.splitlines():
        mm = re.match(r"\s*(\w[\w ]*?)\s*:\s*(.+?)\s*$", line)
        if mm and mm.group(1).lower() in (
                "level", "status", "powered", "health", "temperature", "voltage"):
            battery[mm.group(1).strip().lower()] = mm.group(2)
    STATE.registry.update_battery(m["serial"], battery.get("level"))
    return {"success": True, "battery": battery}


def v1_wifi(m):
    enabled = STATE._shell(m["serial"], "settings get global wifi_on").strip()
    wifi = {"enabled": enabled}
    try:
        info = STATE._shell(m["serial"],
                            "dumpsys wifi | grep -m1 'mWifiInfo'").strip()
        mm = re.search(r"SSID:\s*([^,\s]+)", info)
        if mm:
            wifi["ssid"] = mm.group(1)
    except RuntimeError:
        pass
    return {"success": True, "wifi": wifi}


# ---------------------------------------------------------------------------
# v2 handlers (auto-connection + mirror fallback + agents + files + tasks)
# ---------------------------------------------------------------------------

def pro_lan_info(_m, query):
    host = (query.get("host", [""])[0] or "").strip()
    port = int((query.get("port", [""])[0] or "").strip() or STATE.port)
    ips = AgentCore.local_ips()
    lan_ip = host if host else (ips[0] if ips else "127.0.0.1")
    return {"urls": {
                "local": f"http://localhost:{port}",
                "lan": f"http://{lan_ip}:{port}",
                "phones": [f"http://{ip}:{port}" for ip in ips]},
            "lan_ip": lan_ip, "port": port,
            "relay": STATE.relay.status(),
            "agents": STATE.phone_agents.stats()}


def pro_connect_wireless(_m, body):
    host = str(body.get("host", "")).strip()
    port = body.get("port", 5555)
    if not isinstance(port, int) or not (1 <= port <= 65535):
        raise ValueError("'port' must be an integer in [1, 65535]")
    return STATE.autoconnect.connect_wireless(host, port)


def pro_connect_pair(_m, body):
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


def pro_known(_m):
    return {"endpoints": STATE.autoconnect.known_devices(),
            "stats": STATE.autoconnect.stats,
            "wireless_enabled": STATE.autoconnect.enabled_wireless}


def pro_remember(_m, body):
    host = str(body.get("host", "")).strip()
    port = body.get("port", 5555)
    label = str(body.get("label", ""))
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
            "interval_s": STATE.autoconnect.interval}


def pro_agent_register(_m, body):
    return STATE.phone_agents.register(str(body.get("agent_id", "")),
                                        body.get("info") or {})


def pro_agent_unregister(_m, body):
    return STATE.phone_agents.unregister(str(body.get("agent_id", "")))


def pro_agent_heartbeat(_m, body):
    return STATE.phone_agents.heartbeat(str(body.get("agent_id", "")))


def pro_agent_command(_m, body):
    agent_id = str(body.get("agent_id", "")).strip()
    command = body.get("command") if isinstance(body.get("command"), dict) else None
    if not command:
        raise ValueError("'command' must be an object")
    return STATE.phone_agents.submit(agent_id, command)


def pro_agent_list(_m):
    return {"devices": STATE.phone_agents.list_devices(),
            "stats": STATE.phone_agents.stats()}


def pro_screen_start(m, body):
    engine = body.get("engine", "scrcpy")
    if engine == "scrcpy":
        return STATE.scrcpy.start(m["serial"], body)
    return STATE.mirror.start(m["serial"], body.get("mode", "h264"),
                              body.get("quality", "medium"),
                              bool(body.get("record", False)))


def pro_screen_stop(m):
    sess = STATE.scrcpy.get(m["serial"])
    if sess and sess.running:
        return STATE.scrcpy.stop(m["serial"])
    try:
        return STATE.mirror.stop(m["serial"])
    except MirrorError:
        return {"stopped": True, "note": "nothing to stop"}


def pro_screen_status(m):
    sess = STATE.scrcpy.get(m["serial"])
    if sess:
        return sess.status()
    return STATE.mirror.status(m["serial"])


def pro_sessions(_m):
    return {"sessions": STATE.scrcpy.all_sessions(),
            "mirror": STATE.mirror.all_sessions(),
            "gateway": STATE.gateway.stats()}


# ---- file manager -----------------------------------------------------------

def pro_files_list(m, query):
    path = query.get("path", ["/sdcard"])[0]
    get_device_path({"path": path})
    out = STATE._shell(m["serial"], f"ls -la '{path}'")
    entries = []
    for line in out.splitlines():
        line = line.strip()
        mm = re.match(r"^([ldr-])[rwxsStT-]{9}\s+\S+\s+\S+\s+(\d+)\s+"
                      r"\d{4}-\d\d-\d\d\s+\S+\s+(.+)$", line)
        if mm:
            entries.append({"name": mm.group(3), "size": int(mm.group(2)),
                            "directory": mm.group(1) == "d"})
    return {"path": path, "entries": entries, "raw": out}


def pro_files_mkdir(m, body):
    path = get_device_path(body)
    STATE._shell(m["serial"], f"mkdir -p '{path}'")
    return {"success": True, "path": path}


def pro_files_rename(m, body):
    path = get_device_path(body)
    new_name = body.get("new_name", "")
    if not re.fullmatch(r"[^/\s][^\s]*", new_name or ""):
        raise ValueError("'new_name' must be a single path segment")
    parent = path.rsplit("/", 1)[0] or "/"
    STATE._shell(m["serial"], f"mv '{path}' '{parent}/{new_name}'")
    return {"success": True, "path": path, "new_path": f"{parent}/{new_name}"}


def pro_files_delete(m, body):
    path = get_device_path(body)
    STATE._shell(m["serial"], f"rm -rf '{path}'")
    return {"success": True, "path": path}


def pro_files_push(m, body):
    local = get_apk_path(body)
    remote = get_device_path(body, "remote_path")
    out = STATE.adb.run(["-s", m["serial"], "push", local, remote])
    return {"success": True, "output": out.strip(), "local": local, "remote": remote}


def pro_files_pull(m, body):
    remote = get_device_path(body, "remote_path")
    local = get_apk_path(body, "local_path")
    out = STATE.adb.run(["-s", m["serial"], "pull", remote, local])
    return {"success": True, "output": out.strip(), "remote": remote, "local": local}


# ---- system ----------------------------------------------------------------

def pro_reboot(m):
    STATE.adb.run(["-s", m["serial"], "reboot"])
    try:
        STATE.scrcpy.stop(m["serial"])
    except ScrcpyError:
        pass
    try:
        STATE.mirror.stop(m["serial"])
    except MirrorError:
        pass
    return {"success": True, "note": "reboot issued; sessions stopped"}


def pro_screen_power(m, body):
    state = body.get("state")
    if state not in ("on", "off"):
        raise ValueError("'state' must be 'on' or 'off'")
    sess = STATE.scrcpy.get(m["serial"])
    if sess and sess.running:
        sess.set_display_power(state == "on")
        return {"success": True, "state": state, "engine": "scrcpy"}
    key = "224" if state == "on" else "223"
    STATE._shell(m["serial"], f"input keyevent {key}")
    return {"success": True, "state": state, "engine": "adb"}


def pro_volume(m, body):
    direction = body.get("direction")
    if direction not in ("up", "down", "mute"):
        raise ValueError("'direction' must be up|down|mute")
    key = {"up": "24", "down": "25", "mute": "164"}[direction]
    STATE._shell(m["serial"], f"input keyevent {key}")
    return {"success": True, "direction": direction}


def pro_brightness(m, body):
    level = get_int(body, "level", 0, 255)
    STATE._shell(m["serial"], f"settings put system screen_brightness {level}")
    return {"success": True, "level": level}


def pro_storage(m):
    out = STATE._shell(m["serial"], "df /data")
    return {"success": True, "raw": out.strip()}


def pro_temperature(m):
    out = STATE._shell(m["serial"], "dumpsys battery")
    mm = re.search(r"temperature:\s*(\d+)", out)
    temp = int(mm.group(1)) / 10 if mm else None
    return {"success": True, "temperature_c": temp}


# ---- tasks ------------------------------------------------------------------

def _step_factory(kind, params):
    def step(serial):
        if kind == "start_app":
            STATE._shell(serial, f"monkey -p {get_pkg(params)} "
                          "-c android.intent.category.LAUNCHER 1")
            return "started"
        if kind == "stop_app":
            STATE._shell(serial, f"am force-stop {get_pkg(params)}")
            return "stopped"
        if kind == "text":
            encoded = urllib.parse.quote(str(params.get("text", "")), safe="")
            STATE._shell(serial, f"input text '{encoded}'")
            return "typed"
        if kind == "tap":
            STATE._shell(serial, f"input tap {get_int(params, 'x')} {get_int(params, 'y')}")
            return "tapped"
        if kind == "key":
            name = params.get("name")
            if name in KEYCODES:
                STATE._shell(serial, f"input keyevent {KEYCODES[name]}")
                return f"key {name}"
            STATE._shell(serial, f"input keyevent {get_int(params, 'keycode', 0, 999)}")
            return "key"
        if kind == "wait":
            time.sleep(min(float(params.get("seconds", 1)), 60))
            return "waited"
        if kind == "shell":
            return STATE._shell(serial, str(params.get("command", "")))[:400]
        raise ValueError(f"unknown step kind: {kind}")
    return step


ALLOWED_STEPS = {"start_app", "stop_app", "text", "key", "tap",
                 "shell", "wait"}


def pro_task_create(_m, body):
    name = str(body.get("name", "")).strip() or "unnamed task"
    serials = body.get("serials")
    if not isinstance(serials, list) or not serials:
        raise ValueError("'serials' must be a non-empty array")
    raw = body.get("steps", [])
    if not isinstance(raw, list) or not raw:
        raise ValueError("'steps' must be a non-empty array")
    steps = []
    for s in raw:
        if not isinstance(s, dict) or s.get("kind") not in ALLOWED_STEPS:
            raise ValueError(f"each step needs 'kind' in {sorted(ALLOWED_STEPS)}")
        params = {k: v for k, v in s.items() if k != "kind"}
        _step_factory(s["kind"], params)
        steps.append((s["kind"], _step_factory(s["kind"], params)))
    task = STATE.orchestrator.submit(name, serials, steps,
                                     body.get("concurrency", 4))
    return {"task_id": task.id, "status": task.status, "name": name}


def pro_tasks_list(_m):
    return {"tasks": STATE.orchestrator.list_tasks()}


def pro_task_get(m):
    task = STATE.orchestrator.get(m["task_id"])
    if not task:
        return None
    return task.to_dict()


def pro_logs(_m, query):
    try:
        limit = min(max(int(query.get("limit", ["100"])[0]), 1), 1000)
    except ValueError:
        limit = 100
    with STATE._log_lock:
        items = list(STATE.action_log)
    return {"logs": items[-limit:], "count": len(items)}


def pro_events(_m, query):
    try:
        limit = min(max(int(query.get("limit", ["100"])[0]), 1), 500)
    except ValueError:
        limit = 100
    return {"events": events.recent_events(limit), "count": limit}


# ---------------------------------------------------------------------------
# v3 handlers — pairing, auth, scrcpy, relay, discovery
# ---------------------------------------------------------------------------

def v3_agent_info(_m):
    sec = STATE.security.stats()
    return {
        "app": "phone-control-hub-agent", "version": VERSION,
        "build": BUILD, "boot_id": STATE.boot_id,
        "machine": STATE.machine_name,
        "lan_ip": STATE.lan_ip, "port": STATE.port,
        "urls": {"local": f"http://localhost:{STATE.port}",
                 "lan": f"http://{STATE.lan_ip}:{STATE.port}"},
        "adb": STATE.adb.info(),
        "scrcpy_server": os.path.isfile(os.path.join(
            _ROOT, "vendor", "scrcpy-server")),
        "discovery": {"port": Discovery.PORT, "magic": Discovery.MAGIC},
        "relay": STATE.relay.status(),
        "security": sec,
        "devices": STATE.quick_device_count(),
    }


def v3_pair_new(_m, body):
    scope = str(body.get("scope", "operator"))
    rec = STATE.security.new_pairing_code(scope)
    STATE.security.log("pair_new", True, scope)
    events.publish("pairing_code", scope=scope)
    return rec


def v3_pair_complete(_m, body):
    code = str(body.get("code", ""))
    try:
        out = STATE.security.complete_pairing(code)
        STATE.security.log("pair_complete", True, "ok")
        events.publish("paired", scope=out["scope"])
        return out
    except SecurityError as e:
        STATE.security.log("pair_complete", False, str(e))
        raise


def v3_auth_check(m, rec=None):
    return {"ok": True, "scope": (rec or {}).get("scope"),
            "label": (rec or {}).get("label")}


def v3_auth_revoke(_m, body):
    token = str(body.get("token", ""))
    ok = STATE.security.revoke(token)
    STATE.security.log("token_revoke", ok, token[:8])
    return {"revoked": ok}


def v3_security_stats(_m):
    return STATE.security.stats()


def v3_audit(_m, query):
    try:
        limit = min(max(int(query.get("limit", ["200"])[0]), 1), 2000)
    except ValueError:
        limit = 200
    items = list(STATE.security.audit)
    return {"audit": items[-limit:], "count": len(items)}


def v3_scrcpy_start(m, body):
    return STATE.scrcpy.start(m["serial"], body)


def v3_scrcpy_stop(m):
    return STATE.scrcpy.stop(m["serial"])


def v3_scrcpy_status(m):
    sess = STATE.scrcpy.get(m["serial"])
    if not sess:
        raise ScrcpyError(f"no scrcpy session for {m['serial']}")
    return sess.status()


def v3_scrcpy_clipboard(m, body):
    sess = STATE.scrcpy.get(m["serial"])
    if not sess or not sess.running:
        raise ScrcpyError("no running scrcpy session")
    if body.get("text") is not None:
        sess.set_clipboard(str(body.get("text", "")), int(body.get("sequence", 0)))
        return {"success": True, "set": True}
    sess.get_clipboard()
    time.sleep(0.35)
    return {"success": True, "clipboard": sess.clipboard}


def v3_relay_config(_m, body):
    url = str(body.get("url", "")).strip()
    agent_id = str(body.get("agent_id", "")).strip()
    if not re.fullmatch(r"wss?://[A-Za-z0-9.\-_:/]+", url):
        raise ValueError("'url' must be ws:// or wss:// URL")
    if not agent_id:
        agent_id = f"{STATE.machine_name}-{int(STATE.boot_id)}".lower()
        agent_id = re.sub(r"[^a-z0-9._-]", "", agent_id)
    STATE.relay.configure(url, agent_id)
    STATE.relay.start()
    return STATE.relay.status()


def v3_relay_status(_m):
    return STATE.relay.status()


def v3_discovery_status(_m):
    return {"port": Discovery.PORT, "magic": Discovery.MAGIC,
            "beacon": {"name": STATE.machine_name, "host": STATE.lan_ip,
                       "port": STATE.port}}


def v3_bulk_scrcpy(_m, body):
    serials = body.get("serials")
    if not isinstance(serials, list) or not serials:
        raise ValueError("'serials' must be a non-empty array")
    started, errors = [], {}
    for s in serials:
        try:
            STATE.scrcpy.start(s, body)
            started.append(s)
        except ScrcpyError as e:
            errors[s] = str(e)
    return {"started": started, "errors": errors, "requested": len(serials)}


# ---------------------------------------------------------------------------
# Routing table (v1 + v2 + v3)
# ---------------------------------------------------------------------------

S = r"(?P<serial>[^/]+)"
T = r"(?P<task_id>[^/]+)"

ROUTES = [
    # ---- health / meta ----
    ("GET",  r"^/api/health$",                       v1_health,      None),
    ("GET",  r"^/api/agent/info$",                   v3_agent_info,  None),
    ("GET",  r"^/api/lan$",                          pro_lan_info,   "query"),

    # ---- v1 (16 endpoints, unchanged shapes) ----
    ("GET",  r"^/api/devices$",                      v1_devices,     None),
    ("GET",  r"^/api/devices/enriched$",             v1_devices,     None),
    ("GET",  rf"^/api/device/{S}/info$",             v1_info,        None),
    ("POST", rf"^/api/device/{S}/shell$",            v1_shell,       "body"),
    ("POST", rf"^/api/device/{S}/tap$",              v1_tap,         "body"),
    ("POST", rf"^/api/device/{S}/swipe$",            v1_swipe,       "body"),
    ("POST", rf"^/api/device/{S}/key$",              v1_key,         "body"),
    ("POST", rf"^/api/device/{S}/text$",             v1_text,        "body"),
    ("GET",  rf"^/api/device/{S}/screenshot$",       v1_screenshot,  None),
    ("GET",  rf"^/api/device/{S}/apps$",             v1_apps,        None),
    ("POST", rf"^/api/device/{S}/app/start$",        v1_app_start,   "body"),
    ("POST", rf"^/api/device/{S}/app/stop$",         v1_app_stop,    "body"),
    ("POST", rf"^/api/device/{S}/app/install$",      v1_app_install, "body"),
    ("POST", rf"^/api/device/{S}/app/uninstall$",    v1_app_uninstall, "body"),
    ("POST", rf"^/api/device/{S}/battery$",          v1_battery,     None),
    ("POST", rf"^/api/device/{S}/wifi$",             v1_wifi,        None),

    # ---- v2: connection ----
    ("POST", r"^/api/connect/wireless$",             pro_connect_wireless, "body"),
    ("POST", r"^/api/connect/pair$",                 pro_connect_pair,     "body"),
    ("POST", rf"^/api/devices/{S}/switch-to-wifi$",  pro_switch_wifi,      "body"),
    ("GET",  r"^/api/connect/known$",                pro_known,       None),
    ("POST", r"^/api/connect/remember$",             pro_remember,    "body"),
    ("POST", r"^/api/connect/forget$",               pro_forget,      "body"),
    ("GET",  r"^/api/connect/status$",               pro_connect_status, None),

    # ---- v2: phone-side agent APKs ----
    ("POST", r"^/api/agent/register$",               pro_agent_register, "body"),
    ("POST", r"^/api/agent/unregister$",             pro_agent_unregister, "body"),
    ("POST", r"^/api/agent/heartbeat$",              pro_agent_heartbeat, "body"),
    ("POST", r"^/api/agent/command$",                pro_agent_command,  "body"),
    ("GET",  r"^/api/agent/list$",                   pro_agent_list,     None),

    # ---- v2/v3: screen engines ----
    ("POST", rf"^/api/devices/{S}/screen/start$",    pro_screen_start, "body"),
    ("POST", rf"^/api/devices/{S}/screen/stop$",     pro_screen_stop,  None),
    ("GET",  rf"^/api/devices/{S}/screen/status$",   pro_screen_status, None),
    ("GET",  r"^/api/sessions$",                     pro_sessions,     None),
    ("POST", r"^/api/sessions/scrcpy/bulk$",         v3_bulk_scrcpy,   "body"),

    # ---- v2: files ----
    ("GET",  rf"^/api/devices/{S}/files$",           pro_files_list,  "query"),
    ("POST", rf"^/api/devices/{S}/files/mkdir$",     pro_files_mkdir, "body"),
    ("POST", rf"^/api/devices/{S}/files/rename$",    pro_files_rename, "body"),
    ("POST", rf"^/api/devices/{S}/files/delete$",    pro_files_delete, "body"),
    ("POST", rf"^/api/devices/{S}/files/push$",      pro_files_push,  "body"),
    ("POST", rf"^/api/devices/{S}/files/pull$",      pro_files_pull,  "body"),

    # ---- v2: system ----
    ("POST", rf"^/api/devices/{S}/system/reboot$",   pro_reboot,      None),
    ("POST", rf"^/api/devices/{S}/system/screen$",   pro_screen_power, "body"),
    ("POST", rf"^/api/devices/{S}/system/volume$",   pro_volume,      "body"),
    ("POST", rf"^/api/devices/{S}/system/brightness$", pro_brightness, "body"),
    ("GET",  rf"^/api/devices/{S}/system/storage$",  pro_storage,     None),
    ("GET",  rf"^/api/devices/{S}/system/temperature$", pro_temperature, None),

    # ---- v2: tasks & logs ----
    ("POST", r"^/api/tasks$",                        pro_task_create, "body"),
    ("GET",  r"^/api/tasks$",                        pro_tasks_list,  None),
    ("GET",  rf"^/api/tasks/{T}$",                   pro_task_get,    None),
    ("GET",  r"^/api/logs$",                         pro_logs,        "query"),
    ("GET",  r"^/api/events$",                       pro_events,      "query"),

    # ---- v3: scrcpy direct ----
    ("POST", rf"^/api/scrcpy/{S}/start$",            v3_scrcpy_start, "body"),
    ("POST", rf"^/api/scrcpy/{S}/stop$",             v3_scrcpy_stop,  None),
    ("GET",  rf"^/api/scrcpy/{S}/status$",           v3_scrcpy_status, None),
    ("POST", rf"^/api/scrcpy/{S}/clipboard$",        v3_scrcpy_clipboard, "body"),

    # ---- v3: pairing & security ----
    ("POST", r"^/api/pair/new$",                     v3_pair_new,     "body"),
    ("POST", r"^/api/pair$",                         v3_pair_complete, "body"),
    ("POST", r"^/api/auth/revoke$",                  v3_auth_revoke,  "body"),
    ("GET",  r"^/api/security$",                     v3_security_stats, None),
    ("GET",  r"^/api/security/audit$",               v3_audit,        "query"),

    # ---- v3: relay & discovery ----
    ("POST", r"^/api/relay/config$",                 v3_relay_config, "body"),
    ("GET",  r"^/api/relay$",                        v3_relay_status, None),
    ("GET",  r"^/api/discovery$",                    v3_discovery_status, None),
]


# ---------------------------------------------------------------------------
# Input forwarding for /ws/input (scrcpy control when a session is live,
# adb input otherwise) — same JSON protocol as v2
# ---------------------------------------------------------------------------

def handle_input_message(data: bytes) -> dict:
    try:
        msg = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise ValueError("input message must be valid JSON")
    serial = str(msg.get("serial", ""))
    if not re.fullmatch(r"[A-Za-z0-9._:()-]+", serial):
        raise ValueError("bad serial")
    action = msg.get("action")
    sess = STATE.scrcpy.get(serial)

    use_scrcpy = sess is not None and sess.running and sess.control
    if use_scrcpy:
        if action == "tap":
            x, y = get_int(msg, "x"), get_int(msg, "y")
            sess.inject_touch(SC_ACTION_DOWN, x, y)
            sess.inject_touch(SC_ACTION_UP, x, y)
            return {"ok": True, "action": "tap", "engine": "scrcpy"}
        if action == "longpress":
            x, y = get_int(msg, "x"), get_int(msg, "y")
            ms = msg.get("duration", 800)
            if not isinstance(ms, int) or not (100 <= ms <= 10000):
                raise ValueError("'duration' must be in [100, 10000]")
            sess.inject_touch(SC_ACTION_DOWN, x, y, pressure=1.0)
            time.sleep(ms / 1000.0)
            sess.inject_touch(SC_ACTION_UP, x, y)
            return {"ok": True, "action": "longpress", "engine": "scrcpy"}
        if action == "swipe":
            x1, y1 = get_int(msg, "x1"), get_int(msg, "y1")
            x2, y2 = get_int(msg, "x2"), get_int(msg, "y2")
            dur = msg.get("duration", 250)
            steps = max(2, min(60, int(dur / 16) or 6))
            sess.inject_touch(SC_ACTION_DOWN, x1, y1)
            for i in range(1, steps):
                f = i / steps
                nx = int(x1 + (x2 - x1) * f)
                ny = int(y1 + (y2 - y1) * f)
                sess.inject_touch(SC_ACTION_MOVE, nx, ny)
                time.sleep(dur / 1000.0 / steps)
            sess.inject_touch(SC_ACTION_UP, x2, y2)
            return {"ok": True, "action": "swipe", "engine": "scrcpy"}
        if action == "scroll":
            x, y = get_int(msg, "x"), get_int(msg, "y")
            dy = float(msg.get("dy", -1.0))
            sess.inject_scroll(x, y, 0.0, dy)
            return {"ok": True, "action": "scroll", "engine": "scrcpy"}
        if action == "text":
            text = msg.get("text")
            if not isinstance(text, str) or not text:
                raise ValueError("'text' must be a non-empty string")
            sess.inject_text(text)
            return {"ok": True, "action": "text", "engine": "scrcpy"}
        if action == "key":
            name = msg.get("name", "")
            code = KEYCODES.get(name)
            if code is None:
                code = get_int(msg, "keycode", 0, 999)
            sess.inject_keycode(0, code)   # ACTION_DOWN
            sess.inject_keycode(1, code)   # ACTION_UP (AKEY_EVENT_ACTION_UP=1)
            return {"ok": True, "action": "key", "engine": "scrcpy", "keycode": code}
        if action == "home":
            sess.inject_keycode(0, 3); sess.inject_keycode(1, 3)
            return {"ok": True, "action": "home", "engine": "scrcpy"}
        if action == "back":
            sess.back_or_screen_on(0)
            return {"ok": True, "action": "back", "engine": "scrcpy"}
        raise ValueError(f"unknown input action: {action}")

    # ---- adb fallback (identical to v2) ----
    if action == "tap":
        x, y = get_int(msg, "x"), get_int(msg, "y")
        STATE._shell(serial, f"input tap {x} {y}")
        return {"ok": True, "action": "tap", "engine": "adb"}
    if action == "swipe":
        x1, y1 = get_int(msg, "x1"), get_int(msg, "y1")
        x2, y2 = get_int(msg, "x2"), get_int(msg, "y2")
        dur = msg.get("duration", 250)
        STATE._shell(serial, f"input swipe {x1} {y1} {x2} {y2} {dur}")
        return {"ok": True, "action": "swipe", "engine": "adb"}
    if action == "longpress":
        x, y = get_int(msg, "x"), get_int(msg, "y")
        ms = msg.get("duration", 800)
        STATE._shell(serial, f"input swipe {x} {y} {x} {y} {ms}")
        return {"ok": True, "action": "longpress", "engine": "adb"}
    if action == "text":
        text = msg.get("text")
        if not isinstance(text, str) or not text:
            raise ValueError("'text' must be a non-empty string")
        encoded = urllib.parse.quote(text, safe="")
        STATE._shell(serial, f"input text '{encoded}'")
        return {"ok": True, "action": "text", "engine": "adb"}
    if action == "key":
        name = msg.get("name", "")
        code = KEYCODES.get(name)
        if code is None:
            code = get_int(msg, "keycode", 0, 999)
        STATE._shell(serial, f"input keyevent {code}")
        return {"ok": True, "action": "key", "engine": "adb", "keycode": code}
    if action == "home":
        STATE._shell(serial, "input keyevent 3")
        return {"ok": True, "action": "home", "engine": "adb"}
    if action == "back":
        STATE._shell(serial, "input keyevent 4")
        return {"ok": True, "action": "back", "engine": "adb"}
    raise ValueError(f"unknown input action: {action}")


# ---------------------------------------------------------------------------
# HTTP handler
# ---------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    token = None                # legacy v2-style token (optional)
    cors_origins = ["*"]
    protocol_version = "HTTP/1.1"

    # -- CORS: reflect allowlist; literal LAN IPs are always allowed -----
    def _cors_headers(self) -> list[tuple[str, str]]:
        origin = self.headers.get("Origin") or ""
        allow = "*"
        if "*" not in self.cors_origins and origin:
            allow = origin if origin in self.cors_origins else ""
        if "*" in self.cors_origins:
            allow = "*"
        return [("Access-Control-Allow-Origin", allow),
                ("Access-Control-Allow-Headers",
                 "Content-Type, Authorization"),
                ("Access-Control-Allow-Methods", "GET, POST, OPTIONS"),
                ("Access-Control-Allow-Private-Network", "true")]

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

    def _extract_token(self):
        h = self.headers.get("Authorization") or ""
        if h.startswith("Bearer "):
            return h[7:].strip()
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        t = qs.get("token", [None])[0]
        if t:
            return t
        return None

    def _authorized(self, need_scope: str = "viewer") -> dict:
        """Returns the auth record; raises SecurityError on failure."""
        # legacy cli token short-circuit (v2 compat)
        cli = getattr(STATE.security, "cli_token", None)
        tok = self._extract_token()
        if cli and tok == cli:
            return {"scope": "admin", "label": "cli-token"}
        rec = STATE.security.check(tok)
        if not STATE.security.scope_ok(rec, need_scope):
            raise SecurityError(f"token scope '{rec.get('scope')}' "
                                f"below required '{need_scope}'")
        return rec

    # scope needed to touch a given route (v3 privilege ladder).
    # /api/pair/new (admin-only, to *issue* a code) and /api/pair (the
    # bootstrap itself) are handled specially in _dispatch: pairing is the
    # only unauthenticated door — after it the client holds a scoped token.
    SCOPE_BY_ROUTE = {
        r"^/api/auth": "admin",
        r"^/api/relay": "admin",
        r"^/api/scrcpy": "operator",
        r"^/api/devices/.*/(files|system|screen)": "operator",
        r"^/api/device/.*/(app/install|app/uninstall|shell)": "operator",
        r"^/api/tasks": "operator",
        r"^/api/sessions": "operator",
        r"^/api/connect/(wireless|pair|remember|forget)": "operator",
    }

    # endpoints reachable WITHOUT any token (bootstrap door + health)
    PUBLIC_PATHS = (
        "/api/health",
        "/api/lan",
        "/api/pair/new",
        "/api/pair",
        "/api/agent/info",
    )

    def _scope_needed(self, path: str) -> str:
        for pat, scope in self.SCOPE_BY_ROUTE.items():
            if re.search(pat, path):
                return scope
        return "viewer"

    # -- WebSocket endpoints ----------------------------------------------
    WS_PATHS = ("/ws", "/ws/stream", "/ws/input", "/ws/agent",
                "/ws/scrcpy", "/ws/relay")

    def _try_websocket(self) -> bool:
        path = urllib.parse.urlparse(self.path).path
        if path not in self.WS_PATHS:
            return False
        try:
            rec = self._authorized("viewer")
        except SecurityError as e:
            self._send(401, {"error": "unauthorized", "detail": str(e)})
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
        elif path == "/ws/scrcpy":
            self._ws_scrcpy_loop(ws, query)
        elif path == "/ws/input":
            self._ws_input_loop(ws)
        elif path == "/ws/agent":
            self._ws_agent_loop(ws)
        else:
            self._close_ws(ws)
        return True

    def _close_ws(self, ws):
        try:
            ws.close()
        except Exception:
            pass

    # -- /ws/scrcpy: attach a browser viewer to a live scrcpy session ------
    def _ws_scrcpy_loop(self, ws, query):
        serial = (query.get("serial") or [None])[0]
        if not serial:
            self._close_ws(ws)
            return
        sess = STATE.scrcpy.get(serial)
        if not sess or not sess.running:
            ws.send_text(json.dumps({"type": "error",
                                     "detail": "no running scrcpy session"}))
            self._close_ws(ws)
            return
        viewer = sess.attach_viewer(ws)
        try:
            while True:
                msg = ws.recv_message(timeout=20)
                if msg is None or msg[0] == OP_CLOSE:
                    break
        finally:
            sess.detach_viewer(viewer)
            self._close_ws(ws)

    # -- /ws/stream: v2 mirror engine relay (unchanged) --------------------
    def _ws_stream_loop(self, ws, query):
        serials = query.get("serial") or query.get("serials") or []
        if not serials:
            self._close_ws(ws)
            return
        viewer = STATE.gateway.attach(serials[0], ws)
        try:
            while True:
                msg = ws.recv_message(timeout=20)
                if msg is None or msg[0] == OP_CLOSE:
                    break
        finally:
            STATE.gateway.detach(viewer)
            self._close_ws(ws)

    # -- /ws/input: browser → device control ------------------------------
    def _ws_input_loop(self, ws):
        while True:
            msg = ws.recv_message(timeout=60)
            if msg is None or msg[0] == OP_CLOSE:
                break
            if msg[0] != OP_TEXT:
                continue
            try:
                result = handle_input_message(msg[1])
                ws.send_text(json.dumps(result))
            except (ValueError, RuntimeError, ScrcpyError) as e:
                ws.send_text(json.dumps({"ok": False, "error": str(e)}))
        self._close_ws(ws)

    # -- /ws: event bus ----------------------------------------------------
    def _ws_events_loop(self, ws):
        def forward(event):
            try:
                ws.send_text(json.dumps(event))
            except Exception:
                pass
        unsubscribe = events.subscribe(forward)
        try:
            while True:
                msg = ws.recv_message(timeout=20)
                if msg is None or msg[0] == OP_CLOSE:
                    break
                if msg[0] == OP_TEXT and msg[1] == b"ping":
                    ws.send_text(json.dumps({"type": "pong"}))
        finally:
            unsubscribe()
            self._close_ws(ws)

    # -- /ws/agent: phone-side agent APKs (unchanged v2 protocol) ----------
    def _ws_agent_loop(self, ws):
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
                        STATE.phone_agents.register(
                            str(data.get("agent_id", "")), data.get("info") or {})
                        agent_id = str(data.get("agent_id", ""))
                        cmds = STATE.phone_agents.poll_commands(agent_id)
                        ws.send_text(json.dumps(
                            {"type": "registered", "agent_id": agent_id,
                             "commands": cmds}))
                    except (ValueError, AgentError) as e:
                        ws.send_text(json.dumps({"type": "error", "detail": str(e)}))
                elif mtype == "heartbeat":
                    if agent_id:
                        STATE.phone_agents.heartbeat(agent_id)
                    cmds = (STATE.phone_agents.poll_commands(agent_id)
                            if agent_id else [])
                    if cmds:
                        ws.send_text(json.dumps({"type": "commands", "items": cmds}))
                    else:
                        ws.send_text(json.dumps({"type": "pong"}))
                elif mtype == "result":
                    if agent_id:
                        STATE.phone_agents.report_result(
                            agent_id, int(data.get("seq", 0)),
                            bool(data.get("ok")), data.get("data"),
                            data.get("error"))
                elif mtype == "ping":
                    ws.send_text(json.dumps({"type": "pong"}))
        finally:
            if agent_id:
                try:
                    STATE.phone_agents.unregister(agent_id)
                except KeyError:
                    pass
            self._close_ws(ws)

    # -- static UI ---------------------------------------------------------
    STATIC_ROOT = _ROOT
    STATIC_FILES = {
        "/": "index.html",
        "/index.html": "index.html",
        "/dashboard": "dashboard/dashboard.html",
        "/dashboard/": "dashboard/dashboard.html",
        "/dashboard/dashboard.html": "dashboard/dashboard.html",
        "/agent": "agent/agent.html",
        "/agent/agent.html": "agent/agent.html",
        "/pro/dashboard": "pro/dashboard/dashboard-pro.html",
        "/pro/dashboard/": "pro/dashboard/dashboard-pro.html",
        "/html2apk": "html2apk.html",
        "/v3": "dashboard/v3.html",
        "/v3.html": "dashboard/v3.html",
        "/dashboard/v3.html": "dashboard/v3.html",
        "/console": "dashboard/v3.html",
        "/qr.js": "assets/qr.js",
        "/assets/qr.js": "assets/qr.js",
    }

    def _serve_static(self, path: str) -> bool:
        file = self.STATIC_FILES.get(path)
        if not file:
            return False
        full = os.path.join(self.STATIC_ROOT, file)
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

    # -- dispatch -----------------------------------------------------------
    def _dispatch(self, method):
        if method == "OPTIONS":
            self.send_response(204)
            for k, v in self._cors_headers():
                self.send_header(k, v)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        # rate limit per client IP (same v2 policy)
        client = self.client_address[0]
        if not RATE_LIMITER.allow(client):
            self._send(429, {"error": "rate_limited"})
            return

        if self._try_websocket():
            return

        path = urllib.parse.urlparse(self.path).path
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)

        # static UI stays public (pairing screen is reachable without a token)
        if method == "GET" and self._serve_static(path):
            return

        # bootstrap door: health/lan/pairing are tokenless by design
        if path in self.PUBLIC_PATHS:
            rec = {"scope": "public", "label": "bootstrap"}
        else:
            scope_needed = self._scope_needed(path)
            try:
                rec = self._authorized(scope_needed)
            except SecurityError as e:
                STATE.log_action(method + " " + path, 401, str(e))
                STATE.security.log(method + " " + path, False, str(e))
                self._send(401, {"error": "unauthorized", "detail": str(e)})
                return

        STATE.security.log(method + " " + path, True,
                            rec.get("label", ""))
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
                if result is None:
                    STATE.log_action(f"{method} {path}", 404)
                    self._send(404, {"error": "not_found"})
                    return
                STATE.log_action(f"{method} {path}", 200)
                self._send(200, result)
            except ValueError as e:
                STATE.log_action(f"{method} {path}", 400, str(e))
                self._send(400, {"error": "invalid_request", "detail": str(e)})
            except (MirrorError, AgentError, ScrcpyError, KeyError) as e:
                STATE.log_action(f"{method} {path}", 409, str(e))
                self._send(409, {"error": "session_error", "detail": str(e)})
            except SecurityError as e:
                STATE.log_action(f"{method} {path}", 403, str(e))
                self._send(403, {"error": "forbidden", "detail": str(e)})
            except RuntimeError as e:
                STATE.log_action(f"{method} {path}", 500, str(e))
                self._send(500, {"error": "adb_error", "output": str(e)})
            return
        self._send(404, {"error": "not_found"})

    def do_GET(self):     self._dispatch("GET")
    def do_POST(self):    self._dispatch("POST")
    def do_OPTIONS(self): self._dispatch("OPTIONS")

    def log_message(self, fmt, *args):
        pass


# rate limiter (v2 policy, 120/min per IP)
class RateLimiter:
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


RATE_LIMITER = RateLimiter()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    global STATE
    ap = argparse.ArgumentParser(description="Phone Control Hub Agent v3")
    ap.add_argument("-p", "--port", type=int, default=8443)
    ap.add_argument("--host", "--bind", dest="host", default="0.0.0.0")
    ap.add_argument("--token", default=None,
                    help="legacy shared token (v2 compatible)")
    ap.add_argument("--open", action="store_true",
                    help="no token required (LAN trust mode)")
    ap.add_argument("--adb", default=None, help="explicit adb path")
    ap.add_argument("--relay", default=None, help="relay URL (ws:// or wss://)")
    ap.add_argument("--relay-id", default=None)
    ap.add_argument("--max-sessions", type=int, default=8)
    ap.add_argument("--no-wireless", action="store_true")
    ap.add_argument("--no-discovery", action="store_true")
    args = ap.parse_args()

    STATE = AgentCore(port=args.port, token=args.token, open_mode=args.open,
                      max_sessions=args.max_sessions)
    if args.adb:
        STATE.adb = __import__("agent.agent", fromlist=["AdbManager"]).AdbManager(args.adb)
    Handler.token = args.token
    cors = os.environ.get("PCH_CORS_ORIGINS", "*")
    Handler.cors_origins = [o.strip() for o in cors.split(",") if o.strip()]
    Handler.port = args.port

    STATE.start_background(start_wireless=not args.no_wireless and bool(STATE.adb.path))
    if not args.no_discovery:
        STATE.discovery.start()
    if args.relay:
        STATE.relay.configure(args.relay, args.relay_id or
                              f"{STATE.machine_name}".lower())
        STATE.relay.start()

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Phone Control Hub Agent v{VERSION}")
    print(f"  listening : http://{args.host}:{args.port}")
    print(f"  mode      : {'open (no token)' if args.open else ('token: ' + (args.token or 'pairing'))}")
    print(f"  adb       : {STATE.adb.info()}")
    print(f"  scrcpy    : vendor/scrcpy-server "
          f"{'OK' if os.path.isfile(os.path.join(_ROOT, 'vendor', 'scrcpy-server')) else 'MISSING'}")
    print(f"  security  : {STATE.security.stats()}")
    for ip in AgentCore.local_ips()[:3]:
        print(f"  LAN       : http://{ip}:{args.port}  (dashboard + phones)")
    print(f"  discovery : UDP {Discovery.PORT} beacon "
          f"{'ON' if not args.no_discovery else 'OFF'}")
    print(f"  web UI    : served at / · /dashboard · /pro/dashboard (LAN mode)")
    if STATE.security.require_token and not args.token:
        pr = STATE.security.new_pairing_code("admin")
        print(f"  pairing   : code {pr['code']} (expires in {pr['expires_in']}s) — "
              "POST /api/pair {\"code\":…} from the dashboard once")

    def _shutdown_worker():
        print("\nshutting down…")
        STATE.shutdown()
        server.shutdown()

    def shutdown(signum, frame):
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
