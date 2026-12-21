#!/usr/bin/env python3
"""
Phone Control Hub — Python backend (reference implementation).

Implements the unified REST API (docs/API.md) with zero external dependencies:
only the Python standard library + the `adb` binary on PATH.

Usage:
    python server.py [--port 8080] [--host 127.0.0.1] [--token SECRET]
"""
import argparse
import base64
import json
import re
import subprocess
import sys
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "1.0.0"
START = time.time()
ADB_TIMEOUT = 30  # seconds per adb invocation

# ---------------------------------------------------------------------------
# ADB helpers
# ---------------------------------------------------------------------------

def adb(args, timeout=ADB_TIMEOUT, binary=False):
    """Run `adb <args>` and return stdout. Raises RuntimeError on failure."""
    cmd = ["adb"] + args
    try:
        proc = subprocess.run(
            cmd, capture_output=True, timeout=timeout,
        )
    except FileNotFoundError:
        raise RuntimeError("adb binary not found on PATH")
    except subprocess.TimeoutExpired:
        raise RuntimeError("adb command timed out")
    out = proc.stdout if binary else proc.stdout.decode("utf-8", "replace")
    if proc.returncode != 0 and not out:
        err = proc.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(err or f"adb exited with code {proc.returncode}")
    return out


def adb_shell(serial, command, binary=False, timeout=ADB_TIMEOUT):
    """Run `adb -s <serial> shell <command>`."""
    return adb(["-s", serial, "shell", command], timeout=timeout, binary=binary)

# ---------------------------------------------------------------------------
# Input validation
# ---------------------------------------------------------------------------

SHELL_BLOCKLIST = re.compile(r"[;&|`$><]\s*$")  # trailing metacharacters only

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

# ---------------------------------------------------------------------------
# Handlers (one per endpoint)
# ---------------------------------------------------------------------------

def h_health(_m):
    return {"status": "ok", "uptime": round(time.time() - START, 1), "version": VERSION}

def h_devices(_m):
    out = adb(["devices"])
    devices = []
    for line in out.splitlines()[1:]:
        line = line.strip()
        if not line or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) >= 2:
            devices.append({"serial": parts[0], "state": parts[1]})
    return {"devices": devices, "count": len(devices)}

def h_info(m):
    out = adb_shell(m["serial"], "getprop")
    info = {}
    for line in out.splitlines():
        line = line.strip()
        # getprop lines look like: [ro.product.model]: [Pixel 6]
        mm = re.match(r"^\[(.+?)\]:\s*\[(.*?)\]$", line)
        if mm:
            info[mm.group(1)] = mm.group(2)
    return {"serial": m["serial"], "info": info}

def h_shell(m, body):
    command = body.get("command", "").strip()
    if not command or SHELL_BLOCKLIST.search(command):
        raise ValueError("'command' is empty or ends with shell metacharacters")
    out = adb_shell(m["serial"], command)
    return {"success": True, "output": out}

def h_tap(m, body):
    x, y = get_int(body, "x", 0, 100000), get_int(body, "y", 0, 100000)
    adb_shell(m["serial"], f"input tap {x} {y}")
    return {"success": True}

def h_swipe(m, body):
    x1, y1 = get_int(body, "x1"), get_int(body, "y1")
    x2, y2 = get_int(body, "x2"), get_int(body, "y2")
    dur = body.get("duration", 300)
    if not isinstance(dur, int) or not (0 <= dur <= 60000):
        raise ValueError("'duration' must be an integer in [0, 60000]")
    adb_shell(m["serial"], f"input swipe {x1} {y1} {x2} {y2} {dur}")
    return {"success": True}

def h_key(m, body):
    code = get_int(body, "keycode", 0, 999)
    adb_shell(m["serial"], f"input keyevent {code}")
    return {"success": True}

def h_text(m, body):
    text = body.get("text")
    if not isinstance(text, str) or not text:
        raise ValueError("'text' must be a non-empty string")
    encoded = urllib.parse.quote(text, safe="")
    adb_shell(m["serial"], f"input text '{encoded}'")
    return {"success": True}

def h_screenshot(m):
    png = adb_shell(m["serial"], "screencap -p", binary=True)
    if not png:
        raise RuntimeError("empty screenshot (device protected or offline?)")
    # Some adb builds mangle \n -> \r\n on old devices; fix only if it looks broken
    if png[:8] != b"\x89PNG\r\n\x1a\n" and png[:4] == b"\x89PNG":
        png = png.replace(b"\r\n", b"\n")
    return {
        "success": True,
        "image_base64": base64.b64encode(png).decode("ascii"),
        "size": len(png),
    }

def h_apps(m):
    out = adb_shell(m["serial"], "pm list packages -f")
    apps = []
    for line in out.splitlines():
        line = line.strip()
        mm = re.match(r"^package:(.+)=([A-Za-z0-9._]+)$", line)
        if mm:
            apps.append({"package": mm.group(2), "apk_path": mm.group(1)})
    apps.sort(key=lambda a: a["package"])
    return {"apps": apps, "count": len(apps)}

def h_app_start(m, body):
    pkg = get_pkg(body)
    out = adb_shell(m["serial"],
        f"monkey -p {pkg} -c android.intent.category.LAUNCHER 1")
    return {"success": True, "output": out.strip()}

def h_app_stop(m, body):
    pkg = get_pkg(body)
    adb_shell(m["serial"], f"am force-stop {pkg}")
    return {"success": True}

def h_app_install(m, body):
    path = get_apk_path(body)
    out = adb(["-s", m["serial"], "install", "-r", path])
    ok = "success" in out.lower()
    if not ok:
        raise RuntimeError(out.strip() or "install failed")
    return {"success": True, "output": out.strip()}

def h_app_uninstall(m, body):
    pkg = get_pkg(body)
    out = adb(["-s", m["serial"], "uninstall", pkg])
    ok = "success" in out.lower()
    if not ok:
        raise RuntimeError(out.strip() or "uninstall failed")
    return {"success": True, "output": out.strip()}

def h_battery(m):
    out = adb_shell(m["serial"], "dumpsys battery")
    battery = {}
    for line in out.splitlines():
        mm = re.match(r"\s*(\w[\w ]*?)\s*:\s*(.+?)\s*$", line)
        if mm and mm.group(1).lower() in (
            "level", "status", "powered", "health", "temperature", "voltage",
        ):
            battery[mm.group(1).strip().lower()] = mm.group(2)
    return {"success": True, "battery": battery}

def h_wifi(m):
    enabled = adb_shell(m["serial"], "settings get global wifi_on").strip()
    wifi = {"enabled": enabled}
    try:
        info = adb_shell(m["serial"],
            "dumpsys wifi | grep -m1 'mWifiInfo'").strip()
        mm = re.search(r"SSID:\s*([^,\s]+)", info)
        if mm:
            wifi["ssid"] = mm.group(1)
    except RuntimeError:
        pass  # older Androids: dumpsys output differs; best-effort
    return {"success": True, "wifi": wifi}

# ---------------------------------------------------------------------------
# Routing table: (method, regex) -> handler
# ---------------------------------------------------------------------------

SERIAL = r"(?P<serial>[^/]+)"
ROUTES = [
    ("GET",  r"^/api/health$",                       h_health, None),
    ("GET",  r"^/api/devices$",                      h_devices, None),
    ("GET",  rf"^/api/device/{SERIAL}/info$",        h_info, None),
    ("POST", rf"^/api/device/{SERIAL}/shell$",       h_shell, "body"),
    ("POST", rf"^/api/device/{SERIAL}/tap$",         h_tap, "body"),
    ("POST", rf"^/api/device/{SERIAL}/swipe$",       h_swipe, "body"),
    ("POST", rf"^/api/device/{SERIAL}/key$",         h_key, "body"),
    ("POST", rf"^/api/device/{SERIAL}/text$",        h_text, "body"),
    ("GET",  rf"^/api/device/{SERIAL}/screenshot$",  h_screenshot, None),
    ("GET",  rf"^/api/device/{SERIAL}/apps$",        h_apps, None),
    ("POST", rf"^/api/device/{SERIAL}/app/start$",   h_app_start, "body"),
    ("POST", rf"^/api/device/{SERIAL}/app/stop$",    h_app_stop, "body"),
    ("POST", rf"^/api/device/{SERIAL}/app/install$", h_app_install, "body"),
    ("POST", rf"^/api/device/{SERIAL}/app/uninstall$", h_app_uninstall, "body"),
    ("POST", rf"^/api/device/{SERIAL}/battery$",     h_battery, None),
    ("POST", rf"^/api/device/{SERIAL}/wifi$",        h_wifi, None),
]

# ---------------------------------------------------------------------------
# HTTP server
# ---------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    token = None  # set in main()

    # -- helpers ------------------------------------------------------------
    def _send(self, code, payload):
        data = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers",
                         "Content-Type, Authorization")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(data)

    def _read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ValueError("request body is not valid JSON")

    def _authorized(self):
        if not self.token:
            return True
        header = self.headers.get("Authorization", "")
        return header == f"Bearer {self.token}"

    def _dispatch(self, method):
        path = urllib.parse.urlparse(self.path).path
        if method == "OPTIONS":
            self._send(204, {})
            return
        if not self._authorized():
            self._send(401, {"error": "unauthorized"})
            return
        for m, pattern, handler, wants_body in ROUTES:
            if m != method:
                continue
            match = re.match(pattern, path)
            if not match:
                continue
            try:
                body = self._read_body() if wants_body else None
                result = handler(match.groupdict()) if body is None else handler(match.groupdict(), body)
                self._send(200, result)
            except ValueError as e:
                self._send(400, {"error": "invalid_request", "detail": str(e)})
            except RuntimeError as e:
                self._send(500, {"error": "adb_error", "output": str(e)})
            return
        self._send(404, {"error": "not_found"})

    # -- verbs ---------------------------------------------------------------
    def do_GET(self):     self._dispatch("GET")
    def do_POST(self):    self._dispatch("POST")
    def do_OPTIONS(self): self._dispatch("OPTIONS")

    def log_message(self, fmt, *args):
        sys.stderr.write("[pch] %s %s\n" % (self.address_string(), fmt % args))

# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="Phone Control Hub — Python backend")
    ap.add_argument("-p", "--port", type=int, default=8080, help="listen port (default 8080)")
    ap.add_argument("--host", "--bind", dest="host", default="127.0.0.1",
                    help="bind address (default 127.0.0.1)")
    ap.add_argument("--token", default=None, help="bearer auth token")
    args = ap.parse_args()

    Handler.token = args.token
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Phone Control Hub (python) v{VERSION}")
    print(f"  listening : http://{args.host}:{args.port}")
    print(f"  auth      : {'bearer token' if args.token else 'DISABLED (no --token)'}")
    print("  dashboard : open ../dashboard/dashboard.html and connect")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nbye.")
        server.server_close()

if __name__ == "__main__":
    main()
