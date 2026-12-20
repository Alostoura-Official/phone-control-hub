"""Phone Control Hub — automatic device connection (USB + Wi-Fi).

The server continuously looks for devices and connects them WITHOUT any
manual steps:

  USB  (wired)      : `adb devices` already lists them; the poller enriches
                      them through the registry.
  Wi-Fi (wireless)  : devices previously paired (or running the companion
                      Android app, which announces itself) are re-attached
                      automatically:
                        adb connect ip:port
                      The pool of known endpoints persists in
                      <data>/known_devices.json and grows as the
                      administrator pairs devices (mDNS-style discovery is
                      performed on the local network when nmb/arp info is
                      available through /proc — best effort, stdlib only).

  Pairing (one-time, per device) is exposed as an API so the admin page can
  trigger it:
    * Android 10+ wireless debugging  → pair with `adb pair ip:port CODE`
    * classic `adb tcpip 5555` flow over USB, then `adb connect ip:5555`

Everything here is best-effort and non-fatal: a failing endpoint never
stops the poller.

Stdlib only.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import subprocess
import threading
import time

from . import events

DEFAULT_KNOWN_FILE = "known_devices.json"
WIRELESS_PORT = 5555          # classic adbd TCP port
CONNECT_TIMEOUT = 6           # seconds per adb connect attempt


def _ip_ok(addr: str) -> bool:
    try:
        ipaddress.ip_address(addr)
        return True
    except ValueError:
        return False


class AutoConnector:
    """Keeps the device pool full: USB polling + wireless reconnect."""

    def __init__(self, adb_run, data_dir: str | None = None,
                 interval: float = 4.0, pair_interval: float = 30.0):
        # adb_run(args:list, binary:bool=False, timeout:int=30) -> str|bytes
        self._adb = adb_run
        self._data_dir = data_dir or os.environ.get(
            "PCH_DATA_DIR", os.path.join(os.getcwd(), "data"))
        self._known_file = os.path.join(self._data_dir, DEFAULT_KNOWN_FILE)
        self.interval = interval
        self._pair_interval = pair_interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._known: dict[str, dict] = self._load_known()
        self._lock = threading.Lock()
        self.enabled_wireless = True
        self.stats = {"polls": 0, "connect_attempts": 0, "connect_ok": 0,
                      "last_poll": None}

    # ------------------------------------------------------------------ #
    # known-device persistence
    # ------------------------------------------------------------------ #
    def _load_known(self) -> dict[str, dict]:
        try:
            with open(self._known_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
        except (OSError, ValueError):
            pass
        return {}

    def _save_known(self) -> None:
        try:
            os.makedirs(self._data_dir, exist_ok=True)
            with open(self._known_file, "w", encoding="utf-8") as f:
                json.dump(self._known, f, indent=2, ensure_ascii=False)
        except OSError:
            pass

    def known_devices(self) -> list[dict]:
        with self._lock:
            return [dict(v, endpoint=k) for k, v in self._known.items()]

    def remember(self, host: str, port: int = WIRELESS_PORT,
                 label: str = "") -> dict:
        """Persist a wireless endpoint so the poller reconnects to it."""
        if not _ip_ok(host):
            raise ValueError(f"'{host}' is not a valid IP address")
        if not isinstance(port, int) or not (1 <= port <= 65535):
            raise ValueError("'port' must be an integer in [1, 65535]")
        with self._lock:
            self._known[f"{host}:{port}"] = {
                "host": host, "port": port, "label": label,
                "added_at": time.time(), "last_try": None, "ok": False}
            self._save_known()
        events.publish("endpoint_remembered", host=host, port=port)
        return {"endpoint": f"{host}:{port}", "label": label}

    def forget(self, endpoint: str) -> dict:
        if not re.fullmatch(r"[0-9.]+:[0-9]+", endpoint or ""):
            raise ValueError("'endpoint' must look like 192.168.1.20:5555")
        with self._lock:
            if endpoint not in self._known:
                raise KeyError(endpoint)
            del self._known[endpoint]
            self._save_known()
        events.publish("endpoint_forgotten", endpoint=endpoint)
        return {"endpoint": endpoint, "removed": True}

    # ------------------------------------------------------------------ #
    # one-shot actions
    # ------------------------------------------------------------------ #
    def connect_wireless(self, host: str, port: int = WIRELESS_PORT) -> dict:
        """`adb connect host:port` and remember the endpoint on success."""
        if not _ip_ok(host):
            raise ValueError(f"'{host}' is not a valid IP address")
        self.stats["connect_attempts"] += 1
        try:
            out = str(self._adb(["connect", f"{host}:{port}"],
                                timeout=CONNECT_TIMEOUT))
        except RuntimeError as e:
            return {"success": False, "error": str(e), "endpoint": f"{host}:{port}"}
        ok = "connected" in out and "cannot" not in out
        if ok:
            self.stats["connect_ok"] += 1
            self.remember(host, port)
        events.publish("wireless_connect", host=host, port=port, ok=ok)
        return {"success": ok, "output": out.strip(),
                "endpoint": f"{host}:{port}"}

    def pair_wireless(self, host: str, port: int, code: str) -> dict:
        """Android 10+ wireless-debugging pairing: `adb pair host:port code`."""
        if not _ip_ok(host):
            raise ValueError(f"'{host}' is not a valid IP address")
        if not re.fullmatch(r"[0-9]{6}|[0-9]{4}-[0-9]{4}", code or ""):
            raise ValueError("'code' must be the 6-digit pairing code "
                             "shown on the device")
        try:
            out = str(self._adb(["pair", f"{host}:{port}", code],
                                timeout=15))
        except RuntimeError as e:
            return {"success": False, "error": str(e)}
        ok = "paired" in out.lower() or "successfully" in out.lower()
        events.publish("wireless_pair", host=host, port=port, ok=ok)
        return {"success": ok, "output": out.strip()}

    def switch_to_wifi(self, serial: str, host: str | None = None) -> dict:
        """Classic flow over USB: `adb tcpip 5555` then connect to the
        device's wlan IP (or the given one)."""
        try:
            if host is None:
                out = str(self._adb(["-s", serial, "shell",
                                     "ip -f inet addr show wlan0"],
                                    timeout=10))
                mm = re.search(r"inet\s+(\d+\.\d+\.\d+\.\d+)", out)
                if not mm:
                    return {"success": False,
                            "error": "could not read the device Wi-Fi IP "
                                     "(is it on Wi-Fi?)"}
                host = mm.group(1)
            self._adb(["-s", serial, "tcpip", str(WIRELESS_PORT)], timeout=10)
        except RuntimeError as e:
            return {"success": False, "error": str(e)}
        time.sleep(1.2)                    # adbd needs a moment to listen
        return self.connect_wireless(host)

    # ------------------------------------------------------------------ #
    # background poller
    # ------------------------------------------------------------------ #
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True,
                                        name="autoconnect")
        self._thread.start()
        events.publish("autoconnect_started", interval=self.interval)

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)

    def _loop(self) -> None:
        last_pair_sweep = 0.0
        while not self._stop.is_set():
            try:
                self.stats["polls"] += 1
                self.stats["last_poll"] = time.time()
                if self.enabled_wireless:
                    self._sweep_wireless()
                    if time.time() - last_pair_sweep >= self._pair_interval:
                        self._sweep_neighbors()
                        last_pair_sweep = time.time()
            except Exception:
                pass  # the poller must survive anything
            self._stop.wait(self.interval)

    def _sweep_wireless(self) -> None:
        """Try `adb connect` for every known endpoint not currently listed."""
        try:
            out = str(self._adb(["devices"], timeout=8))
        except RuntimeError:
            return
        online = {line.split()[0] for line in out.splitlines()[1:]
                  if line.strip() and not line.startswith("*") and
                  len(line.split()) >= 2 and line.split()[1] == "device"}
        with self._lock:
            endpoints = list(self._known.items())
        for endpoint, meta in endpoints:
            if endpoint in online:
                continue
            host, port = meta["host"], meta.get("port", WIRELESS_PORT)
            try:
                res = str(self._adb(["connect", endpoint], timeout=CONNECT_TIMEOUT))
                ok = "connected" in res and "cannot" not in res
            except RuntimeError:
                ok = False
            with self._lock:
                if endpoint in self._known:
                    self._known[endpoint]["last_try"] = time.time()
                    self._known[endpoint]["ok"] = ok
            if ok:
                self.stats["connect_ok"] += 1
                events.publish("device_autoconnected", endpoint=endpoint)
        if endpoints:
            with self._lock:
                self._save_known()

    def _sweep_neighbors(self) -> None:
        """Best-effort: probe the local /24 for adbd on 5555.

        Only runs when the server host has a LAN IP. Each probe is a bare
        TCP connect (socket, 300 ms timeout) — no adb spawned per host.
        Endpoints that answer are remembered; the next _sweep_wireless
        pass performs the real `adb connect`.
        """
        import socket
        lan = self._local_subnet()
        if not lan:
            return
        base = lan.rsplit(".", 1)[0]
        found = 0
        for i in range(1, 255):
            if self._stop.is_set() or found >= 4:
                break
            ip = f"{base}.{i}"
            if ip == lan:
                continue
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    s.settimeout(0.3)
                    if s.connect_ex((ip, WIRELESS_PORT)) == 0:
                        with self._lock:
                            already = f"{ip}:{WIRELESS_PORT}" in self._known
                        if not already:
                            self.remember(ip, WIRELESS_PORT, label="auto")
                            found += 1
            except OSError:
                continue

    @staticmethod
    def _local_subnet() -> str | None:
        """The server's own LAN IPv4 (UDP connect trick, no traffic sent)."""
        import socket
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.settimeout(0.5)
                s.connect(("10.255.255.255", 1))     # never actually sent
                return s.getsockname()[0]
        except OSError:
            return None
