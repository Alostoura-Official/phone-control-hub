"""Phone Control Hub PRO — device registry.

Tracks every device ADB can see, caches its identity info, and keeps
connection state (connected / seen_at / last known battery). The registry is
refreshed by explicit poll() calls — the orchestrator decides when to poll.

Stdlib only.
"""
from __future__ import annotations

import re
import time

from . import events

_GETPROP_LINE = re.compile(r"^\[(.+?)\]:\s*\[(.*?)\]\s*$")


class DeviceInfo:
    """Cached view of one device."""

    def __init__(self, serial: str, state: str):
        self.serial = serial
        self.state = state
        self.brand: str | None = None
        self.model: str | None = None
        self.android_version: str | None = None
        self.sdk_level: str | None = None
        self.first_seen = time.time()
        self.last_seen = time.time()
        self.battery_level: str | None = None
        self.info_loaded = False

    def update_state(self, state: str) -> None:
        changed = state != self.state
        self.state = state
        self.last_seen = time.time()
        if changed:
            events.publish("device_state", serial=self.serial, state=state)

    def to_dict(self) -> dict:
        return {
            "serial": self.serial,
            "state": self.state,
            "brand": self.brand,
            "model": self.model,
            "android_version": self.android_version,
            "sdk_level": self.sdk_level,
            "battery_level": self.battery_level,
            "first_seen": self.first_seen,
            "last_seen": self.last_seen,
            "info_loaded": self.info_loaded,
        }


class DeviceRegistry:
    """ADB is the source of truth; this is the cached, enriched view."""

    def __init__(self, adb_shell_fn):
        """``adb_shell_fn(serial, command) -> str`` is injected so the
        registry has no dependency on how ADB is executed (real or mocked)."""
        self._adb_shell = adb_shell_fn
        self._devices: dict[str, DeviceInfo] = {}

    # ------------------------------------------------------------------ #
    def poll(self, devices_list: list[dict]) -> list[dict]:
        """Merge a fresh `adb devices -l` result (list of {serial, state})."""
        now = time.time()
        seen_serials = set()
        for dev in devices_list:
            serial, state = dev["serial"], dev.get("state", "unknown")
            seen_serials.add(serial)
            info = self._devices.get(serial)
            if info is None:
                info = DeviceInfo(serial, state)
                self._devices[serial] = info
                events.publish("device_added", serial=serial, state=state)
            else:
                info.update_state(state)

        # devices that disappeared
        for serial in list(self._devices):
            if serial not in seen_serials and self._devices[serial].state != "offline":
                self._devices[serial].update_state("offline")
                self._devices[serial].last_seen = now

        return self.list()

    def load_device_info(self, serial: str) -> dict:
        """Fetch getprop identity fields for a device (best effort)."""
        info = self._devices.setdefault(serial, DeviceInfo(serial, "unknown"))
        try:
            out = self._adb_shell(serial, "getprop")
        except Exception:
            return info.to_dict()
        props = {}
        for line in out.splitlines():
            m = _GETPROP_LINE.match(line.strip())
            if m:
                props[m.group(1)] = m.group(2)
        info.brand = props.get("ro.product.brand")
        info.model = props.get("ro.product.model")
        info.android_version = props.get("ro.build.version.release")
        info.sdk_level = props.get("ro.build.version.sdk")
        info.info_loaded = True
        info.last_seen = time.time()
        events.publish("device_info_loaded", serial=serial, model=info.model)
        return info.to_dict()

    def update_battery(self, serial: str, level: str | None) -> None:
        info = self._devices.get(serial)
        if info:
            info.battery_level = level
            info.last_seen = time.time()

    # ------------------------------------------------------------------ #
    def get(self, serial: str) -> DeviceInfo | None:
        return self._devices.get(serial)

    def list(self) -> list[dict]:
        return [d.to_dict() for d in self._devices.values()]
