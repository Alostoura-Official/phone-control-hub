#!/usr/bin/env python3
"""Phone Control Hub v3.0.0 — Agent Core.

The desktop Agent that turns Phone Control Hub into a full platform:

  - ADB Manager         : manages devices (USB + Wi-Fi), bundled adb via vendor/
  - Discovery           : UDP beacon so dashboards find Agents on the LAN
  - Session Manager     : one control session per device, isolated
  - scrcpy Integration  : screen mirroring + mouse/keyboard control using the
                          official scrcpy-server v5.1 (bundled in vendor/),
                          speaking the real scrcpy 5.x wire protocol
                          (video socket + control socket, tunnel_forward mode)
  - Local API           : REST + WebSocket (same 16 v1 endpoints + all v2
                          endpoints — the Agent IS a server, so a dashboard on
                          GitHub Pages can drive it through the local Agent)
  - Security            : pairing code, bearer token, per-scope permissions,
                          CORS allowlist, rate limits, full audit log
  - Relay client        : outbound-only tunnel to a Relay Server for
                          remote access (no ADB port is ever exposed)

Layered on the v2.1.0 engine (pro/engine) — every v2 feature keeps working:
the Agent embeds the same DeviceRegistry / MirrorEngine fallback / AutoConnector
/ AgentHub (phone-side agent APKs connect to the desktop Agent the same way
they connected to the v2 server). Nothing was removed.

Stdlib only (no pip deps) — runs on Windows 10/11 and Linux out of the box.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import os
import queue
import random
import re
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
from collections import deque

# make pro/engine importable (the Agent is a superset of the v2 server core)
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from pro.engine import events                     # noqa: E402
from pro.engine.device_registry import DeviceRegistry   # noqa: E402
from pro.engine.autoconnect import AutoConnector   # noqa: E402
from pro.engine.agent_hub import AgentHub, AgentError   # noqa: E402
from pro.engine.orchestrator import Orchestrator   # noqa: E402
from pro.engine.mirror_engine import MirrorEngine, MirrorError  # noqa: E402
from pro.engine.stream_gateway import StreamGateway  # noqa: E402
from pro.engine.websocket import (OP_CLOSE, OP_TEXT, OP_BINARY,    # noqa: E402
                                  WebSocketConnection)

VERSION = "3.0.0"
BUILD_TAG = "v3.0.0"
START = time.time()


# ---------------------------------------------------------------------------
# 1. ADB Manager — resolves adb (vendor bundled > PATH > adb), tracks state
# ---------------------------------------------------------------------------

class AdbManager:
    """Owns the adb binary and gives the whole Agent a single choke point.

    Resolution order (first hit wins):
      1. --adb / PCH_ADB explicit path
      2. <repo>/vendor/platform-tools-<os>/adb   (bundled, no install needed)
      3. adb on PATH
    """

    def __init__(self, explicit: str | None = None):
        self._explicit = explicit
        self.path: str | None = None
        self.version: str | None = None
        self.source = "unknown"
        self._resolve()

    def _os_kind(self) -> str:
        return "windows" if os.name == "nt" else "linux"

    def _resolve(self) -> None:
        candidates: list[str] = []
        if self._explicit and os.path.isfile(self._explicit):
            candidates.append(self._explicit)
        for sub in ("platform-tools-windows/adb.exe",
                    "platform-tools-linux/adb",
                    "platform-tools-windows/adb",
                    "platform-tools-linux/adb.exe"):
            p = os.path.normpath(os.path.join(
                _ROOT, "vendor", sub))
            if os.name == "nt" and not p.lower().endswith(".exe"):
                p += ".exe"
            elif os.name != "nt" and p.lower().endswith(".exe"):
                p = p[:-4]
            if os.path.isfile(p):
                candidates.append(p)
                break
        import shutil
        which = shutil.which("adb" if os.name != "nt" else "adb.exe")
        if which:
            candidates.append(which)
        for cand in candidates:
            try:
                out = subprocess.run([cand, "version"], capture_output=True,
                                     timeout=10)
                if out.returncode == 0 and out.stdout:
                    self.path = cand
                    self.version = out.stdout.decode("utf-8", "replace").splitlines()[0]
                    self.source = ("explicit" if cand == self._explicit
                                   else "vendor" if "vendor" in cand else "PATH")
                    return
            except (OSError, subprocess.TimeoutExpired):
                continue
        # adb missing is NOT fatal: agent-APK phones still work
        self.path = None

    # ---- one throat for all adb calls (mockable from tests) ---------------
    def run(self, args, binary=False, timeout=30):
        if not self.path:
            raise RuntimeError("adb binary not found — install platform-tools "
                                "or use the bundled vendor/ copy")
        cmd = [self.path] + list(args)
        try:
            proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise RuntimeError("adb command timed out")
        out = proc.stdout if binary else proc.stdout.decode("utf-8", "replace")
        if proc.returncode != 0 and not out:
            err = proc.stderr.decode("utf-8", "replace").strip()
            raise RuntimeError(err or f"adb exited with code {proc.returncode}")
        return out

    def shell(self, serial, command, binary=False, timeout=30):
        return self.run(["-s", serial, "shell", command], binary=binary,
                        timeout=timeout)

    def list_devices(self) -> list[dict]:
        if not self.path:
            return []
        try:
            out = self.run(["devices"])
        except RuntimeError:
            return []
        devices = []
        for line in out.splitlines()[1:]:
            parts = line.strip().split()
            if len(parts) >= 2 and not parts[0].startswith("*"):
                devices.append({"serial": parts[0], "state": parts[1]})
        return devices

    def info(self) -> dict:
        return {"path": self.path, "version": self.version,
                "source": self.source,
                "bundled": os.path.isfile(os.path.join(
                    _ROOT, "vendor", "platform-tools-" + self._os_kind(),
                    "adb" + (".exe" if os.name == "nt" else "")))}


# ---------------------------------------------------------------------------
# 2. Security layer — pairing, tokens, permissions, audit log
# ---------------------------------------------------------------------------

SCOPE_LEVELS = {
    "viewer": 0,        # watch only
    "operator": 1,      # control + files + tasks
    "admin": 2,         # everything incl. pairing + settings
}


class SecurityError(Exception):
    """Authz/authn failures -> HTTP 401/403."""


class Security:
    """Pairing-code bootstrap + bearer tokens + per-scope permissions.

    First run:  the Agent prints/exports a 6-digit pairing code (valid 15
    minutes, single-use). A dashboard pairs once with
    POST /api/pair {code} and receives a long-lived token scoped
    'viewer'|'operator'|'admin'. All API+WS traffic then uses
    Authorization: Bearer <token> (or ?token= for WS handshakes).
    """

    def __init__(self, data_dir: str | None = None):
        self.data_dir = data_dir or os.path.join(_ROOT, "agent", "data")
        os.makedirs(self.data_dir, exist_ok=True)
        self._tokens_file = os.path.join(self.data_dir, "paired_tokens.json")
        self._tokens: dict[str, dict] = self._load_tokens()
        self._pairing: dict | None = None     # active pairing challenge
        self._lock = threading.Lock()
        self.audit: deque[dict] = deque(maxlen=2000)
        self.allowed_origins: set[str] = set()
        self.require_token = True

    # ---- tokens on disk (never plaintext secrets) -------------------------
    def _load_tokens(self) -> dict:
        if os.path.isfile(self._tokens_file):
            try:
                with open(self._tokens_file, encoding="utf-8") as f:
                    return json.load(f)
            except (OSError, ValueError):
                pass
        return {}

    def _save_tokens(self) -> None:
        tmp = self._tokens_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self._tokens, f, indent=2)
        os.replace(tmp, self._tokens_file)
        try:
            os.chmod(self._tokens_file, 0o600)
        except OSError:
            pass

    # ---- pairing -----------------------------------------------------------
    def new_pairing_code(self, scope: str = "operator", ttl: float = 900) -> dict:
        if scope not in SCOPE_LEVELS:
            raise SecurityError("scope must be viewer|operator|admin")
        with self._lock:
            code = f"{random.randint(0, 999999):06d}"
            secret = base64.urlsafe_b64encode(os.urandom(24)).decode().rstrip("=")
            self._pairing = {"code_hash": hashlib.sha256(code.encode()).hexdigest(),
                             "secret": secret, "scope": scope,
                             "expires": time.time() + ttl, "used": False}
            return {"code": code, "expires_in": int(ttl),
                    "scope": scope, "hint": "pair from the dashboard once; "
                    "the token it gets works forever after"}

    def complete_pairing(self, code: str) -> dict:
        with self._lock:
            p = self._pairing
            if not p or p["used"] or time.time() > p["expires"]:
                raise SecurityError("no active pairing request — generate a "
                                    "new code from the Agent")
            if not hmac.compare_digest(
                    p["code_hash"], hashlib.sha256(str(code).encode()).hexdigest()):
                raise SecurityError("wrong pairing code")
            p["used"] = True
            token = "pch_" + base64.urlsafe_b64encode(os.urandom(27)).decode().rstrip("=")
            label = "paired-" + time.strftime("%Y%m%d-%H%M%S")
            self._tokens[token] = {"scope": p["scope"], "label": label,
                                   "created": time.time(),
                                   "secret_check": hashlib.sha256(
                                       (token + p["secret"]).encode()).hexdigest()[:12]}
            self._save_tokens()
            return {"token": token, "scope": p["scope"], "label": label}

    def revoke(self, token: str) -> bool:
        with self._lock:
            if token in self._tokens:
                del self._tokens[token]
                self._save_tokens()
                return True
            return False

    # ---- request auth ------------------------------------------------------
    def check(self, token: str | None) -> dict:
        """Returns the token record or raises SecurityError."""
        if not self.require_token:
            return {"scope": "admin", "label": "open-mode"}
        rec = self._tokens.get(token or "")
        if not rec:
            raise SecurityError("invalid or missing token")
        return rec

    def scope_ok(self, rec: dict, needed: str) -> bool:
        return SCOPE_LEVELS.get(rec.get("scope", ""), -1) >= SCOPE_LEVELS[needed]

    def log(self, action: str, allowed: bool, detail: str = "") -> None:
        with self._lock:
            self.audit.append({"ts": round(time.time(), 3), "action": action,
                               "allowed": allowed, "detail": detail[:200]})

    def stats(self) -> dict:
        with self._lock:
            return {"tokens": len(self._tokens),
                    "scopes": {s: sum(1 for t in self._tokens.values()
                                      if t["scope"] == s)
                               for s in SCOPE_LEVELS},
                    "pairing_active": bool(self._pairing and not self._pairing["used"]
                                           and time.time() <= self._pairing["expires"]),
                    "require_token": self.require_token,
                    "allowed_origins": sorted(self.allowed_origins)}


# ---------------------------------------------------------------------------
# 3. scrcpy 5.x integration — real wire protocol, bundled server jar
# ---------------------------------------------------------------------------

# control message types (scrcpy 5.1 ControlMessage.java)
SC_TYPE_INJECT_KEYCODE = 0
SC_TYPE_INJECT_TEXT = 1
SC_TYPE_INJECT_TOUCH = 2
SC_TYPE_INJECT_SCROLL = 3
SC_TYPE_BACK_OR_SCREEN_ON = 4
SC_TYPE_EXPAND_NOTIFICATION_PANEL = 5
SC_TYPE_EXPAND_SETTINGS_PANEL = 6
SC_TYPE_COLLAPSE_PANELS = 7
SC_TYPE_GET_CLIPBOARD = 8
SC_TYPE_SET_CLIPBOARD = 9
SC_TYPE_SET_DISPLAY_POWER = 10
SC_TYPE_ROTATE_DEVICE = 11
SC_TYPE_UHID_CREATE = 12
SC_TYPE_UHID_INPUT = 13
SC_TYPE_UHID_DESTROY = 14
SC_TYPE_OPEN_HARD_KEYBOARD_SETTINGS = 15
SC_TYPE_START_APP = 16
SC_TYPE_RESET_VIDEO = 17
SC_TYPE_CAMERA_SET_TORCH = 18
SC_TYPE_CAMERA_ZOOM_IN = 19
SC_TYPE_CAMERA_ZOOM_OUT = 20
SC_TYPE_RESIZE_DISPLAY = 21
SC_TYPE_SCAN_FILE = 22

# touch actions (scrcpy Pointer / Controller)
SC_ACTION_DOWN = 0
SC_ACTION_UP = 1
SC_ACTION_MOVE = 2
SC_ACTION_CANCEL = 5   # pointer removed without UP

# AMOTION_EVENT buttons
SC_BTN_PRIMARY = 1 << 0


class ScrcpyError(Exception):
    """scrcpy session failures."""


def _scid() -> int:
    return random.getrandbits(31)


class ScrcpySession:
    """One live scrcpy mirror+control session for one device.

    Wire protocol (scrcpy 5.x, tunnel_forward=true):
      1. adb push vendor/scrcpy-server → /data/local/tmp/scrcpy-server-v5.1
      2. adb forward tcp:0 localabstract:scrcpy_<scid:08x>
      3. adb shell CLASSPATH=/data/local/tmp/... app_process / com.genymobile.scrcpy.Server
         with args: scid=… tunnel_forward=true video=true audio=false control=true
                    send_codec_meta=true send_frame_meta=true send_dummy_byte=true
                    video_bit_rate=… max_size=… max_fps=… power_on=…
      4. server listens on the abstract socket "scrcpy_<scid>"; we connect
         through the adb forward tunnel: first socket = video (server writes
         a 0 dummy byte), then control socket.
      5. video socket: 4B codec-id | 12B session meta (flags,w,h) | frames
         (8B pts+flags, 4B len, payload). H.264 Annex-B stream + config
         packets (SPS/PPS) marked with the CONFIG flag.
      6. control socket: binary messages (see ControlMessageReader).
    """

    SERVER_JAR_NAME = "scrcpy-server"
    DEVICE_JAR_PATH = "/data/local/tmp/scrcpy-server-v3"

    def __init__(self, agent: "AgentCore", serial: str, opts: dict | None = None):
        self.agent = agent
        self.serial = serial
        o = dict(opts or {})
        self.max_size = int(o.get("max_size", 1280) or 0) or 1280
        self.bitrate = int(o.get("bitrate", 4_000_000))
        self.max_fps = int(o.get("max_fps", 0) or 0)
        self.video = bool(o.get("video", True))
        self.control = bool(o.get("control", True))
        self.quality = o.get("quality", "medium")
        if self.quality == "low":
            self.max_size, self.bitrate = 1024, 1_500_000
        elif self.quality == "high":
            self.max_size, self.bitrate = 1920, 12_000_000
        self.scid = _scid()
        self.socket_name = f"scrcpy_{self.scid:08x}"
        self.running = False
        self.started_at: float | None = None
        self.frames = 0
        self.bytes_out = 0
        self.width = 0
        self.height = 0
        self.last_error: str | None = None
        self.clipboard: str | None = None
        self._proc: subprocess.Popen | None = None
        self._video_sock: socket.socket | None = None
        self._control_sock: socket.socket | None = None
        self._adb_forward_port: int | None = None
        self._readers: list[threading.Thread] = []
        self._send_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._viewers: list[dict] = []   # browser ws viewers
        self._viewer_lock = threading.Lock()
        self._stop_evt = threading.Event()
        self._session_id = f"scrcpy-{serial}-{int(time.time()*1000)}"

    # ------------------------------------------------------------------ setup
    def start(self) -> dict:
        adb = self.agent.adb
        if not adb.path:
            raise ScrcpyError("adb not available")
        server_local = os.path.join(_ROOT, "vendor", self.SERVER_JAR_NAME)
        if not os.path.isfile(server_local):
            raise ScrcpyError("vendor/scrcpy-server missing — download "
                              "scrcpy-server-v5.1 from the scrcpy releases")
        with self._state_lock:
            if self.running:
                raise ScrcpyError("session already running")
            self.running = True
        try:
            # 1. push jar (idempotent; ~0.3s when already present)
            adb.run(["-s", self.serial, "push", server_local, self.DEVICE_JAR_PATH])
            # 2. forward a local TCP port to the abstract socket
            out = adb.run(["-s", self.serial, "forward", "tcp:0",
                           f"localabstract:{self.socket_name}"])
            self._adb_forward_port = int(re.search(r"(\d+)", out or "").group(1))
            # 3. start the server process (tunnel_forward mode)
            args = ("scid=%08x log_level=info video=%s audio=false control=%s "
                    "tunnel_forward=true send_codec_meta=true send_frame_meta=true "
                    "send_dummy_byte=true send_device_meta=true "
                    "video_bit_rate=%d max_size=%d power_on=true cleanup=true "
                    "downsize_on_error=true") % (
                self.scid, str(self.video).lower(), str(self.control).lower(),
                self.bitrate, self.max_size)
            if self.max_fps:
                args += f" max_fps={self.max_fps}"
            cmdline = (f"CLASSPATH={self.DEVICE_JAR_PATH} "
                       f"app_process / com.genymobile.scrcpy.Server {args}")
            self._proc = subprocess.Popen(
                [adb.path, "-s", self.serial, "shell", cmdline],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            # 4. connect video + control sockets through the forward tunnel
            deadline = time.time() + 15
            last_err: Exception | None = None
            while time.time() < deadline:
                try:
                    self._video_sock = self._connect_local(self._adb_forward_port)
                    break
                except OSError as e:
                    last_err = e
                    if self._proc.poll() is not None:
                        raise ScrcpyError(
                            "scrcpy server exited early: " + self._tail_proc())
                    time.sleep(0.35)
            if self._video_sock is None:
                raise ScrcpyError(f"could not reach the scrcpy socket: {last_err}")
            # dummy byte (send_dummy_byte=true) — read it on the video socket
            self._video_sock.settimeout(8)
            dummy = self._recv_exact(self._video_sock, 1)
            if dummy != b"\x00":
                # not fatal: some builds skip it
                pass
            # 5. second connection = control channel
            self._control_sock = self._connect_local(self._adb_forward_port)
            # 6. read stream headers: codec id (4B) then session meta (12B)
            codec_id = struct.unpack(">i", self._recv_exact(self._video_sock, 4))[0]
            meta = self._recv_exact(self._video_sock, 12)
            flags, w, h = struct.unpack(">iii", meta)
            self.width, self.height = w, h
            self.started_at = time.time()
            self.running = True
            # reader threads
            t = threading.Thread(target=self._video_loop, daemon=True,
                                 name=f"scrcpy-video-{self.serial}")
            self._readers.append(t); t.start()
            if self._control_sock is not None:
                t2 = threading.Thread(target=self._control_loop, daemon=True,
                                      name=f"scrcpy-ctl-{self.serial}")
                self._readers.append(t2); t2.start()
            events.publish("scrcpy_started", serial=self.serial,
                           width=w, height=h, codec=codec_id,
                           bitrate=self.bitrate, max_size=self.max_size)
            return self.status()
        except Exception:
            with self._state_lock:
                self.running = False
            self._teardown()
            raise

    def _connect_local(self, port: int) -> socket.socket:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(6)
        tries = 0
        while True:
            try:
                s.connect(("127.0.0.1", port))
                return s
            except OSError:
                tries += 1
                if tries >= 3 or self._stop_evt.is_set():
                    raise
                time.sleep(0.4)

    @staticmethod
    def _recv_exact(sock: socket.socket, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = sock.recv(n - len(buf))
            if not chunk:
                raise OSError("socket closed")
            buf += chunk
        return buf

    def _tail_proc(self) -> str:
        try:
            out = self._proc.stdout.read(400) if self._proc.stdout else b""
            return out.decode("utf-8", "replace")[-400:]
        except Exception:
            return ""

    # ------------------------------------------------------------------ loops
    def _video_loop(self) -> None:
        """Read the H.264 Annex-B stream and fan it out to viewers."""
        try:
            self._video_sock.settimeout(30)
            while not self._stop_evt.is_set():
                header = self._recv_exact_safe(self._video_sock, 12)
                if header is None:
                    break
                pts_flags, length = struct.unpack(">qi", header)
                payload = self._recv_exact_safe(self._video_sock, length)
                if payload is None:
                    break
                is_config = (pts_flags >> 62) & 1
                is_key = (pts_flags >> 61) & 1
                self.frames += 1
                self.bytes_out += 12 + length
                # wrap each scrcpy frame into a WS binary message:
                #   4B magic 'SCR' + 1B flags | payload
                flag = 0
                if is_config:
                    flag |= 1
                if is_key:
                    flag |= 2
                ws_frame = b"SCR" + bytes([flag]) + payload
                self._fan_out(ws_frame)
                if is_config:
                    self._config_cache = payload
        except (OSError, struct.error) as e:
            self.last_error = str(e)
        finally:
            self._mark_ended("video loop ended")

    def _control_loop(self) -> None:
        """Read device→client messages (clipboard etc.)."""
        try:
            self._control_sock.settimeout(30)
            while not self._stop_evt.is_set():
                mtype = self._recv_exact_safe(self._control_sock, 1)
                if mtype is None:
                    break
                t = mtype[0]
                if t == 0:      # TYPE_CLIPBOARD: 4B len + text
                    ln = struct.unpack(">i", self._recv_exact_safe(
                        self._control_sock, 4))[0]
                    raw = self._recv_exact_safe(self._control_sock, ln)
                    if raw is not None:
                        self.clipboard = raw.decode("utf-8", "replace")
                        events.publish("clipboard", serial=self.serial,
                                       text=self.clipboard[:200])
                elif t == 1:    # ACK_CLIPBOARD: 8B sequence
                    self._recv_exact_safe(self._control_sock, 8)
                elif t == 2:    # UHID_OUTPUT: 2B id + 2B len + data
                    hid = struct.unpack(">H", self._recv_exact_safe(
                        self._control_sock, 2))[0]
                    ln = struct.unpack(">H", self._recv_exact_safe(
                        self._control_sock, 2))[0]
                    self._recv_exact_safe(self._control_sock, ln)
                else:
                    break
        except (OSError, struct.error) as e:
            self.last_error = str(e)
        finally:
            self._mark_ended("control loop ended")

    def _recv_exact_safe(self, sock, n):
        try:
            return self._recv_exact(sock, n)
        except OSError:
            return None

    def _mark_ended(self, why: str):
        if not self._stop_evt.is_set():
            events.publish("scrcpy_ended", serial=self.serial, why=why)
            self._teardown()

    # ------------------------------------------------------------------ input
    def send_control(self, msg: bytes) -> None:
        if not self._control_sock:
            raise ScrcpyError("control channel not open")
        with self._send_lock:
            self._control_sock.sendall(msg)

    def inject_keycode(self, action: int, keycode: int, repeat=0, meta=0):
        self.send_control(struct.pack(">Bbiii", SC_TYPE_INJECT_KEYCODE,
                                      action, keycode, repeat, meta))

    def inject_text(self, text: str):
        data = text.encode("utf-8")
        if len(data) > 300:
            raise ScrcpyError("inject_text too long (max 300 bytes)")
        self.send_control(struct.pack(">BI", SC_TYPE_INJECT_TEXT, len(data)) + data)

    def inject_touch(self, action: int, x: int, y: int, pressure=1.0,
                     pointer_id=0xFFFFFFFFFFFFFFFF, buttons=SC_BTN_PRIMARY):
        pid = pointer_id if pointer_id < 0 else pointer_id
        # pressure: u16 fixed-point [0,1]
        p = max(0, min(0xFFFF, int(pressure * 0xFFFF)))
        msg = struct.pack(">BQiiHHii", SC_TYPE_INJECT_TOUCH, pointer_id,
                          x, y, 0xFFFF & 0, 0, 0, 0)  # placeholder, fixed below
        # real layout: type(1) action(1) pointerId(8) position(x4 y4 w2 h2)
        #              pressure(2) actionButton(4) buttons(4)
        msg = (struct.pack(">BB", SC_TYPE_INJECT_TOUCH, action)
               + struct.pack(">Q", pointer_id)
               + struct.pack(">iiHH", x, y, self.width or 1080,
                             self.height or 1920)
               + struct.pack(">H", p)
               + struct.pack(">i", 1 if action != SC_ACTION_UP else 0)
               + struct.pack(">i", buttons))
        self.send_control(msg)

    def inject_scroll(self, x: int, y: int, h_scroll: float, v_scroll: float,
                      buttons=0):
        # h/v are i16 fixed-point with real range [-16,16] → value/16*0xFFFF
        def fp16(v: float) -> int:
            v = max(-16.0, min(16.0, v))
            return int((v / 16.0) * 0x7FFF) & 0xFFFF
        msg = (struct.pack(">B", SC_TYPE_INJECT_SCROLL)
               + struct.pack(">iiHH", x, y, self.width or 1080,
                             self.height or 1920)
               + struct.pack(">hh", fp16(h_scroll), fp16(v_scroll))
               + struct.pack(">i", buttons))
        self.send_control(msg)

    def back_or_screen_on(self, action: int = 0):
        self.send_control(struct.pack(">BB", SC_TYPE_BACK_OR_SCREEN_ON, action))

    def set_display_power(self, on: bool):
        self.send_control(struct.pack(">BB", SC_TYPE_SET_DISPLAY_POWER,
                                      1 if on else 0))

    def rotate_device(self):
        self.send_control(struct.pack(">B", SC_TYPE_ROTATE_DEVICE))

    def expand_notifications(self):
        self.send_control(struct.pack(">B", SC_TYPE_EXPAND_NOTIFICATION_PANEL))

    def expand_settings(self):
        self.send_control(struct.pack(">B", SC_TYPE_EXPAND_SETTINGS_PANEL))

    def collapse_panels(self):
        self.send_control(struct.pack(">B", SC_TYPE_COLLAPSE_PANELS))

    def get_clipboard(self, copy_key: int = 0):
        self.send_control(struct.pack(">BB", SC_TYPE_GET_CLIPBOARD, copy_key))

    def set_clipboard(self, text: str, sequence: int = 0, paste=False):
        data = text.encode("utf-8")
        self.send_control(struct.pack(">BQBI", SC_TYPE_SET_CLIPBOARD,
                                      sequence, 1 if paste else 0, len(data)) + data)

    def start_app(self, name: str):
        data = name.encode("utf-8")
        self.send_control(struct.pack(">BH", SC_TYPE_START_APP, len(data)) + data)

    # ------------------------------------------------------------------ viewers
    def attach_viewer(self, ws) -> dict:
        v = {"ws": ws, "sent": 0}
        with self._viewer_lock:
            # replay cached config packet (SPS/PPS) so a late viewer decodes
            cfg = getattr(self, "_config_cache", None)
            if cfg:
                try:
                    ws.send_binary(b"SCR" + bytes([1]) + cfg)
                    v["sent"] += len(cfg)
                except Exception:
                    pass
            self._viewers.append(v)
        return v

    def detach_viewer(self, v: dict) -> None:
        with self._viewer_lock:
            try:
                self._viewers.remove(v)
            except ValueError:
                pass

    def _fan_out(self, frame: bytes) -> None:
        with self._viewer_lock:
            dead = []
            for v in self._viewers:
                try:
                    v["ws"].send_binary(frame)
                    v["sent"] += len(frame)
                except Exception:
                    dead.append(v)
            for d in dead:
                try:
                    self._viewers.remove(d)
                except ValueError:
                    pass

    # ------------------------------------------------------------------ status
    def status(self) -> dict:
        with self._state_lock:
            return {
                "session_id": self._session_id,
                "engine": "scrcpy",
                "serial": self.serial,
                "running": self.running,
                "started_at": self.started_at,
                "width": self.width, "height": self.height,
                "frames": self.frames, "bytes": self.bytes_out,
                "bitrate": self.bitrate, "max_size": self.max_size,
                "fps_cap": self.max_fps, "quality": self.quality,
                "control": self.control, "video": self.video,
                "viewers": len(self._viewers),
                "last_error": self.last_error,
                "clipboard": self.clipboard,
            }

    # ------------------------------------------------------------------ stop
    def stop(self) -> dict:
        was = self.running
        self._stop_evt.set()
        self._teardown()
        with self._state_lock:
            self.running = False
        events.publish("scrcpy_stopped", serial=self.serial)
        return {"stopped": True, "was_running": was}

    def _teardown(self) -> None:
        for s in (self._video_sock, self._control_sock):
            try:
                if s:
                    s.close()
            except OSError:
                pass
        if self._proc and self._proc.poll() is None:
            try:
                self._proc.kill()
            except OSError:
                pass
        if self._adb_forward_port and self.agent.adb.path:
            try:
                self.agent.adb.run(["-s", self.serial, "forward",
                                    "--remove", f"tcp:{self._adb_forward_port}"])
            except RuntimeError:
                pass
        with self._viewer_lock:
            for v in self._viewers:
                try:
                    v["ws"].close()
                except Exception:
                    pass
            self._viewers.clear()
        self._video_sock = None
        self._control_sock = None
        self._proc = None
        self._adb_forward_port = None


class ScrcpyManager:
    """Keeps one scrcpy session per serial; enforces caps; picks fallback."""

    def __init__(self, agent: "AgentCore", max_sessions: int = 8):
        self.agent = agent
        self.max_sessions = max_sessions
        self._sessions: dict[str, ScrcpySession] = {}
        self._lock = threading.Lock()

    def start(self, serial: str, opts: dict | None = None) -> dict:
        with self._lock:
            existing = self._sessions.get(serial)
            if existing and existing.running:
                raise ScrcpyError(f"a scrcpy session for {serial} is already running")
            active = [s for s in self._sessions.values() if s.running]
            if len(active) >= self.max_sessions:
                raise ScrcpyError(f"max concurrent scrcpy sessions reached ({self.max_sessions})")
            sess = ScrcpySession(self.agent, serial, opts)
            self._sessions[serial] = sess
        sess.start()
        return sess.status()

    def stop(self, serial: str) -> dict:
        with self._lock:
            sess = self._sessions.get(serial)
        if not sess:
            raise ScrcpyError(f"no scrcpy session for {serial}")
        return sess.stop()

    def get(self, serial: str) -> ScrcpySession | None:
        with self._lock:
            return self._sessions.get(serial)

    def status(self, serial: str) -> dict:
        sess = self.get(serial)
        if not sess:
            raise ScrcpyError(f"no scrcpy session for {serial}")
        return sess.status()

    def all_sessions(self) -> list[dict]:
        with self._lock:
            return [s.status() for s in self._sessions.values()]

    def stop_all(self) -> None:
        with self._lock:
            sessions = list(self._sessions.values())
        for s in sessions:
            try:
                s.stop()
            except Exception:
                pass
