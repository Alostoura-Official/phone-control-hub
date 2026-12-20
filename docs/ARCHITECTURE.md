# 🏗️ Architecture — Phone Control Hub

## Overview

```text
┌─────────────────────┐         HTTP/JSON (unified REST API)
│  dashboard.html     │  ────────────────────────────────────┐
│  (static, EN/AR)    │                                        ▼
└─────────────────────┘                   ┌──────────────────────────┐
   any modern browser                     │  Backend (pick one of    │
                                          │  10 full-API servers)    │
                                          │  python / node / ts /    │
                                          │  php / ruby / java /     │
                                          │  kotlin / csharp /       │
                                          │  go / dart               │
                                          └────────────┬─────────────┘
                                                       │ spawns
                                                       ▼
                                          ┌──────────────────────────┐
                                          │  adb -s <serial> …       │
                                          │  (Android Debug Bridge)  │
                                          └────────────┬─────────────┘
                                                       │ USB / TCP
                                                       ▼
                                          ┌──────────────────────────┐
                                          │  Android device(s)       │
                                          └──────────────────────────┘

  Core-API CLI tools (rust/c/cpp/swift/r/matlab/asm) talk to adb directly,
  skipping HTTP — useful for scripting, CI labs and constrained hosts.
```

## Layers

| Layer | Component | Responsibility |
|---|---|---|
| UI | `dashboard/dashboard.html` | Single-file static app; connection panel, device list, action tabs; EN/AR with RTL support |
| API | `servers/<full-api>/` | HTTP↔ADB bridge: auth, routing, JSON contract, validation, CORS |
| Transport | ADB | The only component that touches the device |
| Device | Android | Executes `input`, `screencap`, `pm`, `am`, `dumpsys`, `getprop` |
| Audit (optional) | `servers/sql/schema.sql` | Logging schema for actions, devices, sessions |

## Design decisions

1. **One contract, many implementations** — every full-API backend answers the same 16 endpoints with identical JSON shapes (see [API.md](API.md)). The dashboard never knows which language serves it. This keeps backends swappable and makes the repo a reference for "the same service in N languages".

2. **ADB is spawned, not linked** — backends shell out to the `adb` binary instead of embedding a client library. One dependency (`adb` on PATH), identical behavior across all 18 implementations.

3. **Static dashboard** — no build step, no framework, one HTML file with inline CSS/JS. Opens from `file://`, easy to host anywhere, and language/RTL switching is pure client-side.

4. **Auth is a single bearer token** — proportional to the threat model of a LAN tool. The docs push HTTPS + reverse proxy for anything beyond localhost.

5. **Low-level languages get a CLI contract, not HTTP** — writing a full HTTP server in C or ASM adds enormous surface for no benefit; the Core API gives them the same device operations as a compiled tool with exit codes.

## Request lifecycle (full-API backend)

```text
Browser → POST /api/device/emu-5554/tap {"x":540,"y":1200}
  1. CORS check ( OPTIONS handled with Allow-Origin: * )
  2. Bearer token check  → 401 if wrong
  3. Route match → tap handler
  4. Body validation (integers, in range) → 400 if invalid
  5. exec: adb -s emu-5554 shell input tap 540 1200  (10s timeout)
  6. → 200 {"success": true}
```

## Error model

| Condition | HTTP | Body |
|---|---|---|
| Bad/missing token | 401 | `{"error":"unauthorized"}` |
| Unknown route | 404 | `{"error":"not_found"}` |
| Invalid body | 400 | `{"error":"invalid_request","detail":"…"}` |
| adb not installed / device absent | 500 | `{"error":"adb_error","output":"…"}` |

## Adding a new backend

1. Create `servers/<lang>/` with your server file.
2. Implement the 16 endpoints of [API.md](API.md) — or the Core CLI if the language has no practical HTTP story.
3. Accept `--port`, `--host`/`--bind`, `--token` flags with the documented defaults.
4. Add a small `README.md` with run/build instructions.
5. Wire it into `.github/workflows/ci.yml` (install deps → syntax check).
6. Open a PR following [CONTRIBUTING.md](../CONTRIBUTING.md).
