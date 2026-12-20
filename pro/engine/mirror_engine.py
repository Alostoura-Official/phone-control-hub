"""Phone Control Hub — Live Screen Engine (pure ADB, zero external tools).

Mirrors a device screen and relays it to browsers over WebSocket, using
ONLY the `adb` binary — no third-party mirroring software is required.

Two transports, chosen per session:

  h264  `adb -s SERIAL exec-out screenrecord --output-format=h264
         --bit-rate B --time-limit 180 -`
         → raw H.264 elementary stream on stdout (binary-safe via exec-out).
         `screenrecord` stops after ~3 minutes, so the reader auto-restarts
         the capture in a loop until the session is stopped. Decoded in the
         browser with WebCodecs (VideoDecoder).

  mjpeg `adb -s SERIAL exec-out screencap -p` in a timed loop
         → complete PNG frames, one per binary WS message. Universal
         fallback (~1-4 fps) for browsers without WebCodecs.

Server-side recording: the h264 transport can additionally tee its bytes
into `<data>/recordings/<serial>-<ts>.mp4` (raw Annex-B stream, playable
by most players and remuxable with any ffmpeg-style tool).

Stdlib only.
"""
from __future__ import annotations

import os
import subprocess
import threading
import time
from dataclasses import dataclass, field

from . import events

# quality presets exposed by /api/devices/:id/screen/start
QUALITY_PRESETS = {
    "low":    {"bitrate": 1_000_000, "interval": 0.50, "label": "low"},
    "medium": {"bitrate": 4_000_000, "interval": 0.25, "label": "medium"},
    "high":   {"bitrate": 8_000_000, "interval": 0.12, "label": "high"},
}

SCREENRECORD_SEGMENT = 180  # seconds; android wall-clock limit per run


class MirrorError(Exception):
    """Raised for start/stop conflicts and transport failures."""


@dataclass
class MirrorSession:
    serial: str
    mode: str = "h264"            # h264 | mjpeg
    quality: str = "medium"
    running: bool = False
    started_at: float | None = None
    stopped_at: float | None = None
    frames: int = 0
    bytes_out: int = 0
    restarts: int = 0
    last_error: str | None = None
    recording: bool = False
    record_path: str | None = None
    record_bytes: int = 0
    viewers: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)


class MirrorEngine:
    """Owns one mirror session per device serial."""

    def __init__(self, adb_run, max_sessions: int = 8, data_dir: str | None = None):
        # adb_run(args:list, binary:bool) -> bytes|str  (injected: keeps tests mockable)
        self._adb = adb_run
        self.max_sessions = max_sessions
        self.sink = None          # optional callable(serial:str, chunk:bytes)
        self._sessions: dict[str, MirrorSession] = {}
        self._procs: dict[str, subprocess.Popen] = {}
        self._threads: dict[str, threading.Thread] = {}
        self._stop_flags: dict[str, threading.Event] = {}
        self._record_files: dict[str, "object"] = {}
        self._big_lock = threading.Lock()

    # ------------------------------------------------------------------ #
    # session management
    # ------------------------------------------------------------------ #
    def start(self, serial: str, mode: str = "h264", quality: str = "medium",
              record: bool = False) -> dict:
        if mode not in ("h264", "mjpeg"):
            raise MirrorError("mode must be 'h264' or 'mjpeg'")
        if quality not in QUALITY_PRESETS:
            raise MirrorError("quality must be one of " + "|".join(QUALITY_PRESETS))

        with self._big_lock:
            existing = self._sessions.get(serial)
            if existing and existing.running:
                raise MirrorError(f"a live-screen session for {serial} is already running")
            if len([s for s in self._sessions.values() if s.running]) >= self.max_sessions:
                raise MirrorError(f"max concurrent sessions reached ({self.max_sessions})")
            sess = MirrorSession(serial=serial, mode=mode, quality=quality)
            sess.running = True
            sess.started_at = time.time()
            self._sessions[serial] = sess
            if record and mode == "h264":
                self._open_recording(sess)

        stop = threading.Event()
        self._stop_flags[serial] = stop
        t = threading.Thread(target=self._reader, args=(sess, stop), daemon=True,
                             name=f"mirror-{serial}")
        self._threads[serial] = t
        t.start()
        events.publish("session_started", serial=serial, mode=mode, quality=quality,
                       record=record)
        return self.status(serial)

    def stop(self, serial: str) -> dict:
        with self._big_lock:
            sess = self._sessions.get(serial)
        if not sess or not sess.running:
            raise MirrorError(f"no running session for {serial}")
        self._stop_flags[serial].set()
        proc = self._procs.get(serial)
        if proc and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass
        th = self._threads.get(serial)
        if th and th.is_alive() and th is not threading.current_thread():
            th.join(timeout=3)
        sess.running = False
        sess.stopped_at = time.time()
        self._close_recording(sess)
        events.publish("session_stopped", serial=serial,
                       frames=sess.frames, bytes_out=sess.bytes_out)
        return self.status(serial)

    def stop_all(self) -> int:
        n = 0
        for serial, sess in list(self._sessions.items()):
            if sess.running:
                try:
                    self.stop(serial)
                    n += 1
                except MirrorError:
                    pass
        return n

    def status(self, serial: str) -> dict:
        sess = self._sessions.get(serial)
        if not sess:
            return {"serial": serial, "running": False, "mode": None}
        return {
            "serial": sess.serial,
            "running": sess.running,
            "mode": sess.mode,
            "quality": sess.quality,
            "frames": sess.frames,
            "bytes_out": sess.bytes_out,
            "restarts": sess.restarts,
            "fps_approx": round(sess.frames / max(time.time() - (sess.started_at or time.time()), 0.001), 1),
            "viewers": sess.viewers,
            "recording": sess.recording,
            "record_path": sess.record_path,
            "record_bytes": sess.record_bytes,
            "started_at": sess.started_at,
            "stopped_at": sess.stopped_at,
            "last_error": sess.last_error,
        }

    def all_sessions(self) -> list[dict]:
        return [self.status(s) for s in sorted(self._sessions)]

    # ------------------------------------------------------------------ #
    # recording control
    # ------------------------------------------------------------------ #
    def _open_recording(self, sess: MirrorSession) -> None:
        try:
            rdir = self._data_dir()
            os.makedirs(rdir, exist_ok=True)
            path = os.path.join(
                rdir, f"{sess.serial.replace(':', '_')}-{int(time.time())}.mp4")
            self._record_files[sess.serial] = open(path, "wb")
            sess.recording = True
            sess.record_path = path
            sess.record_bytes = 0
            events.publish("record_started", serial=sess.serial, path=path)
        except OSError as e:
            sess.last_error = f"recording disabled: {e}"

    def _close_recording(self, sess: MirrorSession) -> None:
        fh = self._record_files.pop(sess.serial, None)
        if fh:
            try:
                fh.close()
            except OSError:
                pass
        if sess.recording:
            sess.recording = False
            events.publish("record_stopped", serial=sess.serial,
                           path=sess.record_path, bytes=sess.record_bytes)

    def start_recording(self, serial: str) -> dict:
        with self._big_lock:
            sess = self._sessions.get(serial)
        if not sess or not sess.running:
            raise MirrorError("start a live-screen session first")
        if sess.recording:
            raise MirrorError("already recording")
        if sess.mode != "h264":
            raise MirrorError("recording requires the h264 transport "
                              "(restart the session with mode=h264)")
        with self._big_lock:
            self._open_recording(sess)
        return self.status(serial)

    def stop_recording(self, serial: str) -> dict:
        with self._big_lock:
            sess = self._sessions.get(serial)
        if not sess or not sess.recording:
            raise MirrorError("not recording")
        self._close_recording(sess)
        return self.status(serial)

    def recordings(self, data_dir: str | None = None) -> list[dict]:
        rdir = data_dir or self._data_dir()
        out = []
        if os.path.isdir(rdir):
            for name in sorted(os.listdir(rdir), reverse=True):
                if name.endswith(".mp4"):
                    p = os.path.join(rdir, name)
                    out.append({"name": name, "size": os.path.getsize(p),
                                "created": os.path.getmtime(p)})
        return out

    def _data_dir(self) -> str:
        return os.environ.get("PCH_DATA_DIR",
                              os.path.join(os.getcwd(), "data", "recordings"))

    # ------------------------------------------------------------------ #
    # reader loops (one background thread per session)
    # ------------------------------------------------------------------ #
    def _reader(self, sess: MirrorSession, stop: threading.Event) -> None:
        try:
            if sess.mode == "h264":
                self._reader_h264(sess, stop)
            else:
                self._reader_mjpeg(sess, stop)
        finally:
            sess.running = False
            sess.stopped_at = time.time()
            self._close_recording(sess)

    def _reader_h264(self, sess: MirrorSession, stop: threading.Event) -> None:
        preset = QUALITY_PRESETS[sess.quality]
        cmd_prefix = ["-s", sess.serial, "exec-out", "screenrecord",
                      "--output-format=h264",
                      "--bit-rate", str(preset["bitrate"]),
                      "--time-limit", str(SCREENRECORD_SEGMENT), "-"]
        while not stop.is_set():
            try:
                proc = subprocess.Popen(["adb"] + cmd_prefix,
                                        stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL)
            except FileNotFoundError:
                sess.last_error = "adb binary not found on PATH"
                events.publish("session_error", serial=sess.serial,
                               error=sess.last_error)
                return
            self._procs[sess.serial] = proc
            first_byte_at = None
            while not stop.is_set():
                chunk = proc.stdout.read(65536) if proc.stdout else b""
                if not chunk:
                    break
                if first_byte_at is None:
                    first_byte_at = time.time()
                self._emit(sess, chunk)
            if stop.is_set():
                proc.kill()
                return
            rc = proc.poll()
            if rc not in (0, None) and first_byte_at is None:
                # failed immediately and produced nothing → surface the error
                sess.last_error = f"screenrecord exited with code {rc}"
                events.publish("session_error", serial=sess.serial,
                               error=sess.last_error)
                return
            # normal end-of-segment → auto restart (seamless continuation)
            sess.restarts += 1
            events.publish("session_restart", serial=sess.serial,
                           restarts=sess.restarts)
            time.sleep(0.4)  # let the device settle before the next segment

    def _reader_mjpeg(self, sess: MirrorSession, stop: threading.Event) -> None:
        preset = QUALITY_PRESETS[sess.quality]
        interval = preset["interval"]
        idle_rounds = 0
        while not stop.is_set():
            t0 = time.time()
            try:
                proc = subprocess.run(
                    ["adb", "-s", sess.serial, "exec-out", "screencap", "-p"],
                    capture_output=True, timeout=15)
                png = proc.stdout
            except (subprocess.TimeoutExpired, FileNotFoundError) as e:
                sess.last_error = str(e)
                events.publish("session_error", serial=sess.serial, error=str(e))
                return
            if png and png[:4] == b"\x89PNG":
                idle_rounds = 0
                # frames are whole PNGs; delimit with a 4-byte big-endian
                # length header so the WS relay stays chunk-safe
                self._emit(sess, len(png).to_bytes(4, "big") + png)
            else:
                idle_rounds += 1
                if idle_rounds > 12:   # ~12 consecutive failures → give up
                    sess.last_error = "screencap returned no image (device offline?)"
                    events.publish("session_error", serial=sess.serial,
                                   error=sess.last_error)
                    return
            delay = interval - (time.time() - t0)
            if delay > 0:
                stop.wait(delay)

    def _emit(self, sess: MirrorSession, data: bytes) -> None:
        sess.bytes_out += len(data)
        sess.frames += 1
        fh = self._record_files.get(sess.serial)
        if fh is not None:
            try:
                fh.write(data)
                sess.record_bytes += len(data)
            except OSError:
                pass
        if self.sink is not None:
            try:
                self.sink(sess.serial, data)
            except Exception:
                pass
