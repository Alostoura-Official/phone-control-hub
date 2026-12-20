# 🖥️ Phone Control Hub — v2 Engine

**The central engine service** — one server that keeps the unified v1 API and
adds interactive screen mirroring, automatic wired + wireless connection,
multi-device orchestration, recording, file management, and automation.

> Full REST + WebSocket reference: [`docs/PRO_API.md`](../docs/PRO_API.md) ·
> Phase status: [`docs/PRO_ROADMAP.md`](../docs/PRO_ROADMAP.md)

## 🚀 Quick start

```bash
# requirements: python 3.10+, adb on PATH (that's all)
python pro/server.py --port 8080 --token mysecret --max-sessions 8
```

Then open **[index.html](../index.html)** (admin page) or
`pro/dashboard/dashboard-pro.html` in Chrome/Edge, enter
`http://localhost:8080` + the token, and press **اتصال**.

The server needs **only adb** — every feature including Live Screen works
(device/app/file management, tasks, events).

## 🧩 What's inside

```
pro/
├── server.py              ← central orchestrating server (stdlib only)
├── engine/
│   ├── websocket.py       ← minimal RFC 6455 (no deps)
│   ├── events.py          ← in-process pub/sub event bus
│   ├── mirror_engine.py   ← one pure-ADB capture loop per device (screenrecord/screencap)
│   ├── autoconnect.py     ← wireless pairing + auto-reconnect poller + LAN sweep
│   ├── device_registry.py ← cached device inventory + identity
│   ├── stream_gateway.py  ← fan-out: N viewers ← 1 capture loop
│   └── orchestrator.py    ← task queue with bounded concurrency
└── dashboard/
    └── dashboard-pro.html ← 10-section web UI (Arabic RTL default + English)
```

## ✨ Capabilities over v1

| Area | v1 backends | v2 server |
|---|---|---|
| Unified 16-endpoint API | ✅ | ✅ (byte-compatible, regression-tested) |
| Device identity / battery / last-seen | — | ✅ registry |
| Interactive mirroring (tap/swipe/type on screen) | — | ✅ `/ws/input` + dual transport |
| Live screen in browser | — | 🟡 H.264 → WebCodecs (Chromium) · PNG mode works everywhere |
| Automatic wireless (pair / reconnect / LAN sweep) | — | ✅ autoconnect |
| Session recording (server-side MP4) | — | ✅ |
| Multi-device live view / bulk ops | — | ✅ |
| File manager (browse/mkdir/rename/delete/push/pull) | — | ✅ |
| Automation scenarios (sequential steps, parallel devices) | — | ✅ |
| Live events | — | ✅ WS `/ws` + REST `/api/events` |
| APK builder endpoints | — | ✅ `/api/apk/*` |
| Rate limiting / CORS allowlist / body caps | — | ✅ |

## 🧪 Tests

```bash
python3 tests/run_tests.py   # 88 checks: v1 regression + v2 + WS + APK + cleanup
```

Uses a fake `adb` binary — no hardware needed for CI.

## 🔐 Security notes

- Always run with `--token` on shared networks; default bind is `127.0.0.1`.
- `PCH_CORS_ORIGINS=...` replaces the permissive `*` for production.
- Rate limit 120 req/min/IP; request bodies capped at 5 MB.
- SIGTERM/SIGINT kill every capture child — no orphan processes.
- See the root [SECURITY.md](../SECURITY.md) — the §"threat model" applies
  **doubly** here: a mirror session is full device control.

## ⚠️ Honest scope

Live Screen video decodes with **WebCodecs (Chrome/Edge)**; audio forwarding,
WebRTC transport, and camera mirroring are on the roadmap, not in this
release. Real-device validation is still pending — details in
[PRO_ROADMAP.md](../docs/PRO_ROADMAP.md).
