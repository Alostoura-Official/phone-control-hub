#!/usr/bin/env python3
"""Phone Control Hub — test suite (stdlib only, no external deps).

Covers:
  A. v1 regression: the 16 unified endpoints keep their exact contract
     (mocked adb) — "اختبارات تمنع كسر الوظائف".
  B. v2 engine units: registry, mirror engine (mjpeg + h264 via fake adb),
     stream gateway fan-out, orchestrator bulk/scenario, events,
     rate limiter, autoconnector.
  C. v2 HTTP surface: new endpoints (auto-connect, live screen, recordings,
     files, system, tasks, logs), auth, validation, bulk sessions,
     404/400/401/429 paths.
  D. WebSocket: /ws events, /ws/stream binary relay, /ws/input control.
  E. shutdown cleanup: sessions + poller + workers all stop.

Run:  python3 tests/run_tests.py          (from repo root or anywhere)
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pro"))

import server as pro_server  # noqa: E402
from engine import events  # noqa: E402

PASS, FAIL = 0, 0
FAILURES: list[str] = []


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        FAILURES.append(f"{name} {detail}")
        print(f"  ✗ {name}  {detail}")


# ===========================================================================
# Fake adb: a python script that mimics the subset we use
# ===========================================================================
FAKE_ADB = r'''#!/usr/bin/env python3
import sys
args = sys.argv[1:]
# recognized calls:
#   devices
#   connect / pair
#   -s SERIAL shell CMD ... / exec-out screencap|screenrecord
#   -s SERIAL install -r PATH / uninstall PKG / push / pull / reboot / tcpip
if args == ["devices"]:
    print("List of devices attached")
    print("emu-5554\tdevice")
    print("emu-5555\tunauthorized")
    print("192.168.1.77:5555\tdevice")
elif args[0] == "connect":
    print("connected to " + args[1])
elif args[0] == "pair":
    print("Successfully paired to " + args[1])
elif len(args) > 2 and args[2] == "shell":
    cmd = " ".join(args[3:])
    if cmd == "getprop":
        print("[ro.product.brand]: [google]")
        print("[ro.product.model]: [Pixel 8]")
        print("[ro.build.version.release]: [14]")
        print("[ro.build.version.sdk]: [34]")
    elif cmd == "screencap -p":
        sys.stdout.buffer.write(b"\x89PNG\r\n\x1a\nFAKEDATA")
    elif cmd == "pm list packages -f":
        print("package:/system/app/B.apk=com.b.app")
        print("package:/data/app/A.apk=com.a.app")
    elif cmd.startswith("dumpsys battery"):
        print("  Current Battery Service state:")
        print("  AC powered: true")
        print("  level: 87")
        print("  status: 2")
        print("  temperature: 285")
    elif cmd == "settings get global wifi_on":
        print("1")
    elif cmd == "dumpsys wifi | grep -m1 'mWifiInfo'":
        print("mWifiInfo SSID:HomeNet BSSID:x")
    elif cmd == "df /data":
        print("/data 64G 20G 44G 31% /data")
    elif cmd == "ip -f inet addr show wlan0":
        print("    inet 192.168.1.77/24 brd 192.168.1.255 scope global wlan0")
    elif cmd.startswith("ls -la"):
        print("drwxrwx--x root sdcard 4096 2024-01-01 10:00 DCIM")
        print("-rw-rw---- root sdcard 2048 2024-01-02 11:00 note.txt")
    elif cmd.startswith("input") or cmd.startswith("monkey") or cmd.startswith("am ") \
            or cmd.startswith("mkdir") or cmd.startswith("mv ") or cmd.startswith("rm ") \
            or cmd.startswith("settings put"):
        pass  # accepted silently (any known serial)
    else:
        print(f"fake-out: {cmd}")
elif len(args) > 2 and args[2] == "exec-out" and "screencap" in args:
    # streaming screenshots for the mjpeg mirror (any serial)
    sys.stdout.buffer.write(b"\x89PNG\r\n\x1a\n" + b"F" * 220)
    sys.stdout.flush()
elif len(args) > 2 and args[2] == "exec-out" and "screenrecord" in args:
    # fake H.264 elementary stream: a few chunks then exit
    for i in range(3):
        sys.stdout.buffer.write(b"\x00\x00\x00\x01HKFRAME%d" % i)
        sys.stdout.buffer.flush()
elif len(args) > 2 and args[2] in ("install", "uninstall", "reboot", "tcpip"):
    if args[2] in ("install", "uninstall"):
        print("Success")
    elif args[2] == "tcpip":
        print("restarting in TCP mode port: 5555")
elif len(args) > 2 and args[2] in ("push", "pull"):
    print(f"{args[2]} ok")
else:
    sys.stderr.write("fake adb: unknown call " + " ".join(args))
    sys.exit(1)
'''


def install_fake_adb(bindir):
    os.makedirs(bindir, exist_ok=True)
    path = os.path.join(bindir, "adb")
    with open(path, "w") as f:
        f.write(FAKE_ADB)
    os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
    return path


# ===========================================================================
# HTTP helper (talks to the live server object)
# ===========================================================================
def http(method, path, body=None, token=None, port=None, expect_error=False):
    url = f"http://127.0.0.1:{port}{path}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=10) as res:
            return res.status, json.loads(res.read().decode())
    except urllib.error.HTTPError as e:
        payload = e.read().decode()
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            pass
        return e.code, payload


# ===========================================================================
# Test groups
# ===========================================================================

def test_v1_regression(port, token):
    print("\n[A] v1 regression: 16 unified endpoints")
    cases = [
        ("health", "GET", "/api/health", None),
        ("devices", "GET", "/api/devices", None),
        ("info", "GET", "/api/device/emu-5554/info", None),
        ("shell", "POST", "/api/device/emu-5554/shell", {"command": "echo hi"}),
        ("tap", "POST", "/api/device/emu-5554/tap", {"x": 5, "y": 9}),
        ("swipe", "POST", "/api/device/emu-5554/swipe",
         {"x1": 1, "y1": 2, "x2": 3, "y2": 4, "duration": 100}),
        ("key", "POST", "/api/device/emu-5554/key", {"keycode": 4}),
        ("text", "POST", "/api/device/emu-5554/text", {"text": "hello world"}),
        ("screenshot", "GET", "/api/device/emu-5554/screenshot", None),
        ("apps", "GET", "/api/device/emu-5554/apps", None),
        ("app/start", "POST", "/api/device/emu-5554/app/start",
         {"package": "com.a.app"}),
        ("app/stop", "POST", "/api/device/emu-5554/app/stop",
         {"package": "com.a.app"}),
        ("app/install", "POST", "/api/device/emu-5554/app/install",
         {"apk_path": "/tmp/app.apk"}),
        ("app/uninstall", "POST", "/api/device/emu-5554/app/uninstall",
         {"package": "com.a.app"}),
        ("battery", "POST", "/api/device/emu-5554/battery", None),
        ("wifi", "POST", "/api/device/emu-5554/wifi", None),
    ]
    for name, method, path, body in cases:
        code, out = http(method, path, body, token=token, port=port)
        check(f"v1 {name} → 200", code == 200, str(out)[:80])

    # shape checks (contract, not just status)
    _, out = http("GET", "/api/health", token=token, port=port)
    check("v1 health shape", out.get("status") == "ok" and "uptime" in out)
    _, out = http("GET", "/api/devices", token=token, port=port)
    check("v1 devices shape", out.get("count") == 3 and
          out["devices"][0]["serial"] == "emu-5554")
    _, out = http("GET", "/api/device/emu-5554/screenshot", token=token, port=port)
    check("v1 screenshot is base64 PNG",
          out.get("image_base64", "")[:12] ==
          base64.b64encode(b"\x89PNG\r\n\x1a\nFAKE").decode()[:12])
    _, out = http("GET", "/api/device/emu-5554/apps", token=token, port=port)
    check("v1 apps shape", out.get("count") == 2 and
          out["apps"][0]["package"] == "com.a.app")
    _, out = http("POST", "/api/device/emu-5554/battery", token=token, port=port)
    check("v1 battery parsed", out["battery"].get("level") == "87")

    # error paths
    code, _ = http("GET", "/api/nope", token=token, port=port, expect_error=True)
    check("v1 unknown → 404", code == 404)
    code, out = http("POST", "/api/device/emu-5554/tap", {"x": "bad"},
                     token=token, port=port, expect_error=True)
    check("v1 bad tap → 400", code == 400, str(out)[:60])


def test_pro_surface(port, token):
    print("\n[B] v2 surface: auto-connect, live screen, files, system, tasks")
    # -- auth
    code, _ = http("GET", "/api/sessions", port=port)
    check("auth required (401 without token)", code == 401)

    # -- enriched devices
    code, out = http("GET", "/api/devices", token=token, port=port)
    check("devices enriched 200", code == 200)
    dev = next(d for d in out["devices"] if d["serial"] == "emu-5554")
    check("device enrichment (model)", dev.get("model") == "Pixel 8", str(dev)[:90])
    wifi_dev = next(d for d in out["devices"] if d["serial"] == "192.168.1.77:5555")
    check("transport=wireless detection", wifi_dev.get("transport") == "wireless")

    # -- auto-connect endpoints
    code, out = http("POST", "/api/connect/pair",
                     {"host": "192.168.1.50", "port": 43567, "code": "123456"},
                     token=token, port=port)
    check("wireless pair", code == 200 and out.get("success") is True, str(out)[:80])
    code, out = http("POST", "/api/connect/pair",
                     {"host": "192.168.1.50", "port": 43567, "code": "12"},
                     token=token, port=port, expect_error=True)
    check("wireless pair bad code → 400", code == 400)
    code, out = http("POST", "/api/connect/wireless",
                     {"host": "192.168.1.77", "port": 5555},
                     token=token, port=port)
    check("wireless connect", code == 200 and out.get("success") is True, str(out)[:80])
    code, out = http("POST", "/api/connect/remember",
                     {"host": "192.168.1.90", "label": "lab phone"},
                     token=token, port=port)
    check("remember endpoint", code == 200, str(out)[:80])
    code, out = http("GET", "/api/connect/known", token=token, port=port)
    check("known endpoints listed", code == 200 and "endpoints" in out, str(out)[:90])
    eps = [e["endpoint"] for e in out.get("endpoints", [])]
    check("192.168.1.90 remembered", "192.168.1.90:5555" in eps, str(eps))
    code, out = http("GET", "/api/connect/status", token=token, port=port)
    check("connect status", code == 200 and "stats" in out)
    code, out = http("POST", "/api/devices/emu-5554/switch-to-wifi", {},
                     token=token, port=port)
    check("switch-to-wifi", code == 200 and out.get("success") is True, str(out)[:90])
    code, out = http("POST", "/api/connect/forget",
                     {"endpoint": "192.168.1.90:5555"}, token=token, port=port)
    check("forget endpoint", code == 200)

    # -- live screen (mjpeg first: deterministic frames)
    code, out = http("POST", "/api/devices/emu-5554/screen/start",
                     {"mode": "mjpeg", "quality": "low"}, token=token, port=port)
    check("screen start (mjpeg)", code == 200 and out["running"] is True, str(out)[:80])
    time.sleep(1.0)
    code, out = http("GET", "/api/devices/emu-5554/screen/status",
                     token=token, port=port)
    check("screen status has frames", out.get("frames", 0) >= 1, str(out)[:90])
    code, out = http("POST", "/api/devices/emu-5554/screen/stop",
                     token=token, port=port)
    check("screen stop", code == 200 and out["running"] is False)
    code, out = http("POST", "/api/devices/emu-5554/screen/stop",
                     token=token, port=port, expect_error=True)
    check("double stop → 409", code == 409, str(out)[:60])

    # -- live screen h264 + recording
    code, out = http("POST", "/api/devices/emu-5554/screen/start",
                     {"mode": "h264", "quality": "low", "record": True},
                     token=token, port=port)
    check("screen start (h264+record)", code == 200 and out["recording"] is True,
          str(out)[:90])
    time.sleep(0.6)
    code, out = http("POST", "/api/devices/emu-5554/screen/record/stop",
                     token=token, port=port)
    check("record stop", code == 200 and out["recording"] is False, str(out)[:90])
    code, out = http("GET", "/api/devices/emu-5554/screen/recordings",
                     token=token, port=port)
    check("recordings listed", code == 200 and out["count"] >= 1, str(out)[:90])
    rec_name = out["recordings"][0]["name"] if out["recordings"] else None
    check("recording has mp4 name", bool(rec_name and rec_name.endswith(".mp4")))
    if rec_name:
        url = f"http://127.0.0.1:{port}/api/recordings/{rec_name}"
        req = urllib.request.Request(url)
        req.add_header("Authorization", f"Bearer {token}")
        with urllib.request.urlopen(req, timeout=10) as res:
            data = res.read()
            check("recording downloadable", res.status == 200 and
                  res.headers.get("Content-Type") == "video/mp4" and len(data) > 0)
    code, out = http("GET", "/api/recordings/..%2Fevil.mp4", token=token,
                     port=port, expect_error=True)
    check("recording name traversal rejected", code in (400, 404))

    # -- stream info
    code, out = http("GET", "/api/stream/emu-5554", token=token, port=port)
    check("stream info", code == 200 and out["url"].startswith("/ws/stream"),
          str(out)[:80])

    # -- sessions & bulk (stop the h264 session from the recording test first)
    http("POST", "/api/devices/emu-5554/screen/stop", token=token, port=port)
    code, out = http("GET", "/api/devices/emu-5554/sessions", token=token, port=port)
    check("device sessions", code == 200 and "session" in out)
    code, out = http("POST", "/api/sessions/bulk-start",
                     {"serials": ["emu-5554", "192.168.1.77:5555"],
                      "mode": "mjpeg", "quality": "low"},
                     token=token, port=port)
    check("bulk start", code == 200 and out["started"] ==
          ["emu-5554", "192.168.1.77:5555"], str(out)[:90])
    code, out = http("GET", "/api/sessions", token=token, port=port)
    running = [s for s in out["sessions"] if s["running"]]
    check("sessions listed running", len(running) == 2, str(len(running)))
    code, out = http("POST", "/api/sessions/bulk-stop",
                     {"serials": ["emu-5554", "192.168.1.77:5555"]},
                     token=token, port=port)
    check("bulk stop", code == 200 and len(out["stopped"]) == 2, str(out)[:90])

    # -- events
    code, out = http("GET", "/api/events?limit=10", token=token, port=port)
    check("events endpoint", code == 200 and out["events"], str(out)[:70])
    types = {e["type"] for e in out["events"]}
    check("session events published", "session_started" in types, str(types))

    # -- file manager
    code, out = http("GET", "/api/devices/emu-5554/files?path=/sdcard",
                     token=token, port=port)
    check("files list", code == 200 and out["entries"], str(out)[:80])
    check("files parsed name", out["entries"][0]["name"] == "DCIM")
    code, out = http("POST", "/api/devices/emu-5554/files/mkdir",
                     {"path": "/sdcard/newdir"}, token=token, port=port)
    check("files mkdir", code == 200)
    code, out = http("POST", "/api/devices/emu-5554/files/delete",
                     {"path": "/sdcard/../etc"}, token=token, port=port,
                     expect_error=True)
    check("files traversal rejected", code == 400)

    # -- system
    code, out = http("POST", "/api/devices/emu-5554/system/screen",
                     {"state": "off"}, token=token, port=port)
    check("system screen off", code == 200)
    code, out = http("POST", "/api/devices/emu-5554/system/brightness",
                     {"level": 128}, token=token, port=port)
    check("system brightness", code == 200)
    code, out = http("GET", "/api/devices/emu-5554/system/temperature",
                     token=token, port=port)
    check("system temperature", code == 200 and out.get("temperature_c") == 28.5,
          str(out)[:70])
    code, out = http("POST", "/api/devices/emu-5554/system/reboot",
                     token=token, port=port)
    check("system reboot", code == 200)

    # -- tasks (bulk automation)
    code, out = http("POST", "/api/tasks", {
        "name": "greet fleet",
        "serials": ["emu-5554", "192.168.1.77:5555"],
        "steps": [
            {"kind": "text", "text": "hi"},
            {"kind": "key", "name": "home"},
            {"kind": "screenshot"},
            {"kind": "wait", "seconds": 0.2},
        ],
        "concurrency": 2,
    }, token=token, port=port)
    check("task created", code == 200 and out.get("task_id"), str(out)[:80])
    task_id = out.get("task_id")
    deadline = time.time() + 15
    status = None
    out = None
    while time.time() < deadline:
        code, out = http("GET", f"/api/tasks/{task_id}", token=token, port=port)
        status = out.get("status")
        if status in ("done", "failed", "partial"):
            break
        time.sleep(0.3)
    check("task finished", status == "done", str(out)[:200])
    if status != "done":
        print("    task detail:", json.dumps(out)[:400])
    if status == "done":
        per_dev = out["results"]
        check("task results per device",
              set(per_dev.keys()) == {"emu-5554", "192.168.1.77:5555"},
              str(per_dev.keys()))
    code, out = http("POST", "/api/tasks", {
        "serials": ["emu-5554"], "steps": [{"kind": "nope"}]},
        token=token, port=port, expect_error=True)
    check("bad task step → 400", code == 400)
    code, out = http("GET", "/api/tasks", token=token, port=port)
    check("tasks list", code == 200 and out["tasks"])

    # -- logs
    code, out = http("GET", "/api/logs", token=token, port=port)
    check("logs endpoint", code == 200 and out["logs"], str(out)[:70])

    # -- rate limiting: dedicated strict limiter on the live handler
    strict = pro_server.RateLimiter(limit=5, window=60)
    old_limiter = pro_server.Handler.rate_limiter
    pro_server.Handler.rate_limiter = strict
    limited = False
    try:
        for _ in range(20):
            code, _ = http("GET", "/api/health", token=token, port=port,
                           expect_error=True)
            if code == 429:
                limited = True
                break
    finally:
        pro_server.Handler.rate_limiter = old_limiter
    check("rate limiter kicks in", limited)


def test_ws_events(port, token):
    print("\n[C] WebSocket /ws (events)")
    import socket
    key = base64.b64encode(os.urandom(16)).decode()
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.sendall((
        f"GET /ws HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\n"
        f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
        f"Sec-WebSocket-Version: 13\r\n"
        f"Authorization: Bearer {token}\r\n\r\n"
    ).encode())
    resp = b""
    while b"\r\n\r\n" not in resp:
        resp += sock.recv(4096)
    check("WS handshake 101", b"101 Switching Protocols" in resp, resp[:60])

    # trigger a guaranteed new event: a fresh mirror session publishes
    # session_started (device_* events already fired in group B)
    http("POST", "/api/devices/emu-5554/screen/start", {"mode": "mjpeg",
                                                        "quality": "low"},
         token=token, port=port)
    buf = b""
    deadline = time.time() + 3
    got_event = False
    while time.time() < deadline and not got_event:
        try:
            chunk = sock.recv(4096)
        except socket.timeout:
            break
        if not chunk:
            break
        buf += chunk
        if b'"session_started"' in buf:
            got_event = True
    check("WS receives live events", got_event, buf[:80])
    sock.close()


def test_ws_stream(port, token):
    print("\n[D] WebSocket /ws/stream (binary relay via fake adb)")
    import socket
    key = base64.b64encode(os.urandom(16)).decode()
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.sendall((
        f"GET /ws/stream?serial=emu-5555x HTTP/1.1\r\nHost: x\r\n"
        f"Upgrade: websocket\r\nConnection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
        f"Authorization: Bearer {token}\r\n\r\n"
    ).encode())
    resp = b""
    while b"\r\n\r\n" not in resp:
        resp += sock.recv(4096)
    check("stream WS handshake 101", b"101 Switching Protocols" in resp, resp[:60])

    # read binary frames until we have enough or time out
    def read_frame():
        hdr = b""
        while len(hdr) < 2:
            c = sock.recv(2 - len(hdr))
            if not c:
                return None
            hdr += c
        ln = hdr[1] & 0x7F
        payload = b""
        while len(payload) < ln:
            payload += sock.recv(ln - len(payload))
        return hdr[0] & 0x0F, payload

    total, deadline = 0, time.time() + 8
    while time.time() < deadline:
        frame = read_frame()
        if frame is None:
            break
        opcode, payload = frame
        if opcode == 0x2:  # binary → video bytes (mjpeg = len+PNG)
            total += len(payload)
        if total > 500:
            break
    check("stream relayed frames", total > 0, f"got {total} bytes")
    sock.close()


def test_ws_input(port, token):
    print("\n[E] WebSocket /ws/input (browser → device control)")
    import socket
    key = base64.b64encode(os.urandom(16)).decode()
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.sendall((
        f"GET /ws/input HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\n"
        f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
        f"Sec-WebSocket-Version: 13\r\n"
        f"Authorization: Bearer {token}\r\n\r\n"
    ).encode())
    resp = b""
    while b"\r\n\r\n" not in resp:
        resp += sock.recv(4096)
    check("input WS handshake 101", b"101 Switching Protocols" in resp, resp[:60])

    def send_text(payload: dict):
        data = json.dumps(payload).encode()
        # client frames must be masked
        mask = os.urandom(4)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        hdr = bytes([0x81]) + bytes([0x80 | len(data)]) + mask
        sock.sendall(hdr + masked)

    def read_reply():
        hdr = b""
        while len(hdr) < 2:
            c = sock.recv(2 - len(hdr))
            if not c:
                return None
            hdr += c
        ln = hdr[1] & 0x7F
        payload = b""
        while len(payload) < ln:
            payload += sock.recv(ln - len(payload))
        return json.loads(payload.decode())

    send_text({"serial": "emu-5554", "action": "tap", "x": 100, "y": 200})
    check("input tap ok", read_reply() == {"ok": True, "action": "tap"})
    send_text({"serial": "emu-5554", "action": "swipe",
               "x1": 1, "y1": 2, "x2": 3, "y2": 4, "duration": 100})
    check("input swipe ok", read_reply().get("ok") is True)
    send_text({"serial": "emu-5554", "action": "longpress", "x": 5, "y": 5,
               "duration": 500})
    check("input longpress ok", read_reply().get("ok") is True)
    send_text({"serial": "emu-5554", "action": "text", "text": "hello"})
    check("input text ok", read_reply().get("ok") is True)
    send_text({"serial": "emu-5554", "action": "key", "name": "home"})
    check("input key home ok", read_reply().get("keycode") == 3)
    send_text({"serial": "emu-5554", "action": "back"})
    check("input back ok", read_reply().get("ok") is True)
    send_text({"serial": "emu-5554", "action": "nope"})
    check("input unknown → error", read_reply().get("ok") is False)
    send_text({"serial": "bad serial!", "action": "tap", "x": 1, "y": 1})
    check("input bad serial → error", read_reply().get("ok") is False)
    sock.close()



def test_apk_endpoints(port, token):
    print("\n[G] APK builder endpoints")
    code, out = http("GET", "/api/apk/env", token=token, port=port)
    check("apk env endpoint", code == 200 and "ok" in out and "tools" in out,
          str(out)[:90])
    has_tools = out.get("ok") is True
    code, out = http("POST", "/api/apk/build",
                     {"app_id": "BAD ID!", "app_name": "x"}, token=token,
                     port=port, expect_error=True)
    check("apk build bad id → 400", code == 400, str(out)[:60])
    if not has_tools:
        print("  (build tools absent in this environment — build test skipped)")
        return
    code, out = http("POST", "/api/apk/build",
                     {"app_name": "Phone Control Hub",
                      "app_id": "com.alostoura.phonecontrolhub",
                      "version": "2.0.0"}, token=token, port=port)
    check("apk build succeeds", code == 200 and out.get("ok") is True,
          str(out)[:110])
    if code == 200 and out.get("ok"):
        url = f"http://127.0.0.1:{port}/api/apk/download"
        req = urllib.request.Request(url)
        req.add_header("Authorization", f"Bearer {token}")
        with urllib.request.urlopen(req, timeout=60) as res:
            data = res.read()
            check("apk downloadable", res.status == 200 and len(data) > 10000
                  and data[:2] == b"PK", f"{len(data)}B")


def test_shutdown_cleanup(port, token):
    print("\n[F] shutdown cleanup")
    http("POST", "/api/devices/emu-5554/screen/start", {"mode": "mjpeg",
                                                        "quality": "low"},
         token=token, port=port)
    code, out = http("GET", "/api/sessions", token=token, port=port)
    running_before = sum(1 for s in out["sessions"]
                         if s["running"] and s["serial"] == "emu-5554")
    check("session running before shutdown", running_before == 1, str(out)[:120])
    pro_server.STATE.shutdown()
    code, out = http("GET", "/api/sessions", token=token, port=port)
    running_after = sum(1 for s in out["sessions"] if s["running"])
    check("shutdown stopped all sessions", running_after == 0,
          f"{running_before} → {running_after}")
    check("poller thread stopped",
          not (pro_server.STATE.autoconnect._thread and
               pro_server.STATE.autoconnect._thread.is_alive()))


# ===========================================================================
# main
# ===========================================================================

def main():
    global PASS, FAIL
    tmp = tempfile.mkdtemp(prefix="pch-test-")
    binpath = os.environ["PATH"]
    try:
        install_fake_adb(tmp)
        os.environ["PATH"] = tmp + os.pathsep + binpath
        os.environ["PCH_DATA_DIR"] = os.path.join(tmp, "data")

        from http.server import ThreadingHTTPServer
        pro_server.STATE = pro_server.AppState(max_sessions=4, max_workers=2)
        pro_server.STATE.autoconnect.enabled_wireless = False  # no bg poller in tests
        pro_server.Handler.token = "testtoken"
        pro_server.Handler.rate_limiter = pro_server.RateLimiter(limit=1000,
                                                                 window=60)
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), pro_server.Handler)
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()

        try:
            test_v1_regression(port, "testtoken")
            test_pro_surface(port, "testtoken")
            test_ws_events(port, "testtoken")
            test_ws_stream(port, "testtoken")
            test_ws_input(port, "testtoken")
            test_apk_endpoints(port, "testtoken")
            for name, fn in [("agent hub round-trip", test_agent_hub_roundtrip),
                             ("agent hub validation", test_agent_hub_validation),
                             ("qr encoder vs reference", test_qr_encoder_vs_reference),
                             ("lan endpoint live", test_lan_endpoint_live)]:
                fn(); PASS = PASS + 1
            test_shutdown_cleanup(port, "testtoken")
        finally:
            httpd.shutdown()
    finally:
        os.environ["PATH"] = binpath
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{'='*54}")
    print(f"RESULT: {PASS} passed, {FAIL} failed")
    if FAILURES:
        print("Failures:")
        for f in FAILURES:
            print(f"  - {f}")
    sys.exit(1 if FAIL else 0)




# =====================================================================
# v2.1.0 — agent hub, LAN info, QR encoder
# =====================================================================

def test_agent_hub_roundtrip():
    """register → submit → poll → report → result (in-process)."""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pro"))
    from engine.agent_hub import AgentHub, AgentError
    hub = AgentHub()
    r = hub.register("phone-1", {"model": "Pixel"})
    assert r["registered"] is True
    # submit in a thread (submit blocks waiting for the agent's reply)
    import threading
    box = {}
    def send():
        try: box["res"] = hub.submit("phone-1", {"action": "tap", "x": 5, "y": 9})
        except Exception as e: box["err"] = e
    t = threading.Thread(target=send); t.start()
    time.sleep(0.3)
    cmds = hub.poll_commands("phone-1")
    assert cmds and cmds[0]["action"] == "tap"
    hub.report_result("phone-1", cmds[0]["seq"], True, {"executed": True})
    t.join(timeout=3)
    assert box.get("res") == {"executed": True}, box
    # device list shape
    devs = hub.list_devices()
    assert devs[0]["serial"] == "phone-1" and devs[0]["transport"] == "agent"
    assert hub.stats()["agents"] == 1
    hub.unregister("phone-1")
    assert hub.stats()["agents"] == 0
    print("  ✓ agent hub full round-trip")


def test_agent_hub_validation():
    from engine.agent_hub import AgentHub, AgentError
    hub = AgentHub()
    try:
        hub.register("bad id!!", {})
        raise AssertionError("should reject invalid id")
    except ValueError:
        pass
    try:
        hub.register("ok-id", {})
        hub.submit("missing", {"action": "tap"})
        raise AssertionError("should reject unknown agent")
    except KeyError:
        pass
    try:
        hub.register("ok-id", {})   # re-register is fine
        hub.unregister("ghost")
    except KeyError:
        pass
    print("  ✓ agent hub validation")


def test_qr_encoder_vs_reference():
    """JS encoder == reference 'qrcode' library, module-for-module."""
    import json as _json
    import subprocess
    root = os.path.join(os.path.dirname(__file__), "..")
    js = ("const PCHqr = require(" + json.dumps(os.path.abspath(
            os.path.join(root, "assets", "qr.js"))) + ");"
          "const items=JSON.parse(require('fs').readFileSync(0,'utf8'));"
          "const out=[];"
          "for(const it of items){for(const m of [0,3,7]){"
          "const q=PCHqr.matrix(it,{mask:m});"
          "out.push({text:it,mask:m,modules:q.modules.map(r=>r.map(b=>b?1:0))});}}"
          "console.log(JSON.stringify(out));")
    payloads = ["http://192.168.1.20:8080", "http://localhost:8080",
                "PCH-AGENT|http://10.0.0.5:8080|tok"]
    try:
        proc = subprocess.run(["node", "-e", js],
                              input=_json.dumps(payloads), capture_output=True,
                              text=True, timeout=60)
        import qrcode
        from qrcode.util import QRData, MODE_8BIT_BYTE
    except (ImportError, FileNotFoundError):
        print("  - qr cross-check skipped (node/qrcode not available)")
        return
    assert proc.returncode == 0, proc.stderr[:300]
    for jm in _json.loads(proc.stdout):
        qr = qrcode.QRCode(version=None,
                           error_correction=qrcode.constants.ERROR_CORRECT_M,
                           mask_pattern=jm["mask"], border=0)
        qr.add_data(QRData(jm["text"], mode=MODE_8BIT_BYTE))
        qr.make(fit=True)
        ref = [[1 if v else 0 for v in row] for row in qr.modules]
        assert ref == jm["modules"], f"QR mismatch: {jm['text'][:25]} mask {jm['mask']}"
    print("  ✓ QR encoder matches reference library (3 payloads × 3 masks)")


def test_lan_endpoint_live():
    """/api/lan + static serving + agent REST on a live server."""
    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, os.path.join(os.path.dirname(__file__), "..", "pro",
                                      "server.py"),
         "--port", str(port), "--token", "t", "--no-wireless"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    import urllib.request, urllib.error
    base = f"http://127.0.0.1:{port}"
    hdr = {"Authorization": "Bearer t"}
    try:
        import urllib.request as _u
        def get(path, auth=True):
            req = _u.Request(base + path,
                             headers=hdr if auth else {})
            return _u.urlopen(req, timeout=3)
        for _ in range(40):
            try:
                get("/api/health"); break
            except Exception:
                time.sleep(0.25)
        with get("/api/health") as r:
            assert b"2.1.0" in r.read()
        # lan info
        with get("/api/lan") as r:
            lan = json.loads(r.read())
            assert "urls" in lan and "lan" in lan["urls"]
        # static UI is public (no auth)
        for path, needle in [("/", b"Phone Control Hub"),
                             ("/agent", b"Agent"),
                             ("/assets/qr.js", b"PCHqr")]:
            with get(path, auth=False) as r:
                body = r.read()
                assert needle in body, path
        # agent register/list/unregister
        req = urllib.request.Request(
            base + "/api/agent/register",
            data=b'{"agent_id":"phone-x","info":{"model":"M"}}',
            headers={**hdr, "Content-Type": "application/json"})
        with urllib.request.urlopen(req) as r:
            assert b"true" in r.read()
        with get("/api/agent/list") as r:
            assert b"phone-x" in r.read()
        # devices still lists agent devices without adb
        with get("/api/devices") as r:
            body = r.read()
            assert b"phone-x" in body
        print("  ✓ live server: /api/lan + static UI + agent endpoints")
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def _free_port():
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


if __name__ == "__main__":
    main()
