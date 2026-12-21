
## 🚀 What's new in v3.0.0

- **Desktop Agent** (`agent/`) — background service + GUI + system service
  for Windows 10/11 and Linux (systemd), with installers and autostart.
- **scrcpy integration** — real scrcpy v5.1 wire protocol (video + control
  sockets); the official `scrcpy-server` jar is bundled in `vendor/`.
  Live screen with touch/keyboard control at full frame rate.
- **Multi-device** — unified device list (USB, Wi-Fi, agent APKs), per-device
  sessions, bulk actions.
- **Security** — one-time pairing codes, scoped tokens (viewer/operator/admin),
  CORS allowlist, rate limits, audit log.
- **Remote access** — outbound-only Relay Server (`tools/relay_server.py`);
  no inbound port is ever exposed.
- **Console v3** (`dashboard/v3.html`) — single-file dashboard: Arabic/English,
  RTL, WebCodecs H.264 live screen, works from GitHub Pages and LAN.
- Everything from v2.1.0 keeps working: the Agent embeds the full v2 engine
  (65 routes: 16 v1 + v2 + v3) with byte-compatible JSON contracts.

# 📱 Phone Control Hub

<div align="center">

**A Multi-Language Android Phone Control Platform**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Platforms](https://img.shields.io/badge/Backends-18%20languages-34d399.svg)](servers/)
[![PRO](https://img.shields.io/badge/PRO-Live%20Screen-8b5cf6.svg)](pro/)
[![Tests](https://img.shields.io/badge/tests-54%20passing-22d3ee.svg)](tests/run_tests.py)
[![Made with ❤️](https://img.shields.io/badge/Made%20with-%E2%9D%A4%EF%B8%8F-red.svg)](#-contributing)

**One Platform. Multiple Languages. Unified Control.**

[Features](#-features) · [Quick Start](#-getting-started) · [PRO Edition](#-phone-control-hub-pro) · [API](docs/API.md) · [العربية](README.ar.md)

</div>

---

## 🌍 Languages

**English** (this file) | **[العربية](README.ar.md)**

---

## ✨ Features

- 📱 **Full Android device management** through ADB — devices, shell, tap, swipe, keys, text input, screenshots, app management and device info.
- 🌐 **Web-based control dashboard** — dark "Glassmorphism" UI with English/Arabic toggle, live device list and one-click actions.
- 🔌 **18 backend implementations** — the same unified REST API written in Python, JavaScript, TypeScript, PHP, Ruby, Java, Kotlin, C#, Go, Dart and more.
- 🖥️ **v2 engine** ([`pro/`](pro/)) — a central server adding an interactive live screen (pure-ADB mirroring), automatic wired + wireless connection, multi-device orchestration, bulk automation, a file manager and live WebSocket events, with a 10-section Arabic-first dashboard.
- 🛠️ **Core API subset** for low-level languages (C, C++, Rust, Swift, R, MATLAB, Assembly) — documented, compilable command-line controllers.
- 🧪 **88 automated checks** — v1 regression protection + v2 engine tests incl. a real APK build (`tests/run_tests.py`), wired into CI.
- 🔄 **Modular and extensible architecture** — uniform JSON responses make every backend interchangeable.
- 📱 **Android app** — [html2apk.html](html2apk.html) turns the whole UI into a **signed APK** (`tools/build_apk.sh`, template in `apk-source/`, no Gradle needed).
- 🏠 **Admin page** — [index.html](index.html): live device fleet overview, quick actions and project navigation.
- 📚 **Full documentation** — REST API references (v1 + v2), setup guides, a roadmap with honest status, security policy and contribution guide.
- 🔐 **Security-first defaults** — token authentication, rate limiting, CORS allowlist, optional bind address, and a documented hardening checklist.

## 🧰 Supported Languages

| # | Language | Directory | Main File | API Level |
|---|---|---|---|---|
| 1 | Python | `servers/python/` | `server.py` | Full REST API |
| 2 | JavaScript (Node.js) | `servers/node/` | `server.js` | Full REST API |
| 3 | TypeScript | `servers/typescript/` | `server.ts` | Full REST API |
| 4 | PHP | `servers/php/` | `router.php` | Full REST API |
| 5 | Ruby | `servers/ruby/` | `server.rb` | Full REST API |
| 6 | Java | `servers/java/` | `Server.java` | Full REST API |
| 7 | Kotlin | `servers/kotlin/` | `server.kt` | Full REST API |
| 8 | C# | `servers/csharp/` | `Program.cs` | Full REST API |
| 9 | Go | `servers/go/` | `server.go` | Full REST API |
| 10 | Dart | `servers/dart/` | `server.dart` | Full REST API |
| 11 | Rust | `servers/rust/` | `server.rs` | Core API (CLI) |
| 12 | C | `servers/c/` | `server.c` | Core API (CLI) |
| 13 | C++ | `servers/cpp/` | `server.cpp` | Core API (CLI) |
| 14 | Swift | `servers/swift/` | `server.swift` | Core API (CLI) |
| 15 | R | `servers/r/` | `control.R` | Core API (CLI) |
| 16 | MATLAB | `servers/matlab/` | `adb_control.m` | Core API (CLI) |
| 17 | SQL | `servers/sql/` | `schema.sql` | Audit schema |
| 18 | Assembly | `servers/asm/` | `adbasm.asm` | Core API (reference) |

> **Full REST API** = all 16 HTTP endpoints listed in [docs/API.md](docs/API.md).
> **Core API (CLI)** = the same commands exposed as an executable / script: `devices`, `shell`, `tap`, `swipe`, `key`, `text`, `screenshot`, `apps`, `info`.

## 📂 Project Structure

```text
📱 phone-control-hub/
├── 📂 .github
│   ├── 📂 ISSUE_TEMPLATE
│   │   ├── 📖 bug_report.md
│   │   └── 📖 feature_request.md
│   ├── 📂 workflows
│   │   └── ⚙️ ci.yml
│   └── 📖 PULL_REQUEST_TEMPLATE.md
├── 📂 agent
│   └── 🌐 agent.html
├── 📂 agent-apk
│   └── 📂 app
│       └── 📂 src
│           └── 📂 main
│               ├── 📂 java
│               │   └── 📂 com
│               │       └── 📂 alostoura
│               │           └── 📂 phonecontrolhub
│               │               ├── ☕ AgentService.java
│               │               └── ☕ MainActivity.java
│               ├── 📂 res
│               │   ├── 📂 drawable
│               │   │   └── 📄 icon_fg.xml
│               │   ├── 📂 layout
│               │   │   └── 📄 main.xml
│               │   ├── 📂 mipmap-anydpi-v26
│               │   │   └── 📄 ic_launcher.xml
│               │   ├── 📂 mipmap-hdpi
│               │   │   ├── 🖼️ ic_launcher.png
│               │   │   └── 🖼️ ic_launcher_round.png
│               │   ├── 📂 mipmap-mdpi
│               │   │   ├── 🖼️ ic_launcher.png
│               │   │   └── 🖼️ ic_launcher_round.png
│               │   ├── 📂 mipmap-xhdpi
│               │   │   ├── 🖼️ ic_launcher.png
│               │   │   └── 🖼️ ic_launcher_round.png
│               │   ├── 📂 mipmap-xxhdpi
│               │   │   ├── 🖼️ ic_launcher.png
│               │   │   └── 🖼️ ic_launcher_round.png
│               │   ├── 📂 mipmap-xxxhdpi
│               │   │   ├── 🖼️ ic_launcher.png
│               │   │   └── 🖼️ ic_launcher_round.png
│               │   ├── 📂 values
│               │   │   ├── 📄 colors.xml
│               │   │   ├── 📄 strings.xml
│               │   │   └── 📄 styles.xml
│               │   ├── 📂 xml
│               │   │   ├── 📄 agent_service_config.xml
│               │   │   └── 📄 network_security_config.xml
│               │   └── 📄 main.xml
│               └── 📄 AndroidManifest.xml
├── 📂 apk-source
│   ├── 📂 app
│   │   ├── 📂 src
│   │   │   └── 📂 main
│   │   │       ├── 📂 java
│   │   │       │   └── 📂 com
│   │   │       │       └── 📂 alostoura
│   │   │       │           └── 📂 phonecontrolhub
│   │   │       │               └── ☕ MainActivity.java
│   │   │       ├── 📂 res
│   │   │       │   ├── 📂 drawable
│   │   │       │   │   └── 📄 icon_fg.xml
│   │   │       │   ├── 📂 layout
│   │   │       │   │   └── 📄 main.xml
│   │   │       │   ├── 📂 mipmap-anydpi-v26
│   │   │       │   │   └── 📄 ic_launcher.xml
│   │   │       │   ├── 📂 mipmap-hdpi
│   │   │       │   │   ├── 🖼️ ic_launcher.png
│   │   │       │   │   └── 🖼️ ic_launcher_round.png
│   │   │       │   ├── 📂 mipmap-mdpi
│   │   │       │   │   ├── 🖼️ ic_launcher.png
│   │   │       │   │   └── 🖼️ ic_launcher_round.png
│   │   │       │   ├── 📂 mipmap-xhdpi
│   │   │       │   │   ├── 🖼️ ic_launcher.png
│   │   │       │   │   └── 🖼️ ic_launcher_round.png
│   │   │       │   ├── 📂 mipmap-xxhdpi
│   │   │       │   │   ├── 🖼️ ic_launcher.png
│   │   │       │   │   └── 🖼️ ic_launcher_round.png
│   │   │       │   ├── 📂 mipmap-xxxhdpi
│   │   │       │   │   ├── 🖼️ ic_launcher.png
│   │   │       │   │   └── 🖼️ ic_launcher_round.png
│   │   │       │   ├── 📂 values
│   │   │       │   │   ├── 📄 colors.xml
│   │   │       │   │   ├── 📄 strings.xml
│   │   │       │   │   └── 📄 styles.xml
│   │   │       │   └── 📂 xml
│   │   │       │       └── 📄 network_security_config.xml
│   │   │       └── 📄 AndroidManifest.xml
│   │   └── 📄 build.gradle
│   ├── 📂 gradle
│   ├── 📄 build.gradle
│   ├── 📄 gradle.properties
│   └── 📄 settings.gradle
├── 📂 assets
│   └── ⚙️ qr.js
├── 📂 dashboard
│   └── 🌐 dashboard.html
├── 📂 dist
│   ├── 📄 PhoneControlHub.apk
│   ├── 📄 PhoneControlHubAgent.apk
│   └── 📄 release.keystore
├── 📂 docs
│   ├── 📂 screenshots
│   ├── 📖 ANDROID_APP.md
│   ├── 📖 API.md
│   ├── 📖 ARCHITECTURE.md
│   ├── 📖 PRO_API.md
│   ├── 📖 PRO_ROADMAP.md
│   ├── 📖 SETUP.ar.md
│   └── 📖 SETUP.md
├── 📂 pro
│   ├── 📂 __pycache__
│   │   └── 📄 server.cpython-312.pyc
│   ├── 📂 dashboard
│   │   └── 🌐 dashboard-pro.html
│   ├── 📂 engine
│   │   ├── 🐍 __init__.py
│   │   ├── 🐍 agent_hub.py
│   │   ├── 🐍 autoconnect.py
│   │   ├── 🐍 device_registry.py
│   │   ├── 🐍 events.py
│   │   ├── 🐍 mirror_engine.py
│   │   ├── 🐍 orchestrator.py
│   │   ├── 🐍 stream_gateway.py
│   │   └── 🐍 websocket.py
│   ├── 📖 README.md
│   └── 🐍 server.py
├── 📂 release
│   ├── 📄 PhoneControlHubAgent-v2.1.0.apk    ← 📱 APK 
│   └── 📄 PhoneControlHub-v2.1.0.apk         ← 📱 APK 
├── 📂 servers
│   ├── 📂 asm
│   │   ├── ⚡ adbasm.asm
│   │   └── 📖 README.md
│   ├── 📂 c
│   │   ├── 📖 README.md
│   │   └── 🔵 server.c
│   ├── 📂 cpp
│   │   ├── 📖 README.md
│   │   └── 🔷 server.cpp
│   ├── 📂 csharp
│   │   ├── 🟦 Program.cs
│   │   └── 📖 README.md
│   ├── 📂 dart
│   │   ├── 📖 README.md
│   │   └── 🎯 server.dart
│   ├── 📂 go
│   │   ├── 📖 README.md
│   │   └── 🐹 server.go
│   ├── 📂 java
│   │   ├── 📖 README.md
│   │   └── ☕ Server.java
│   ├── 📂 kotlin
│   │   ├── 📖 README.md
│   │   └── 🟣 server.kt
│   ├── 📂 matlab
│   │   ├── 🧮 adb_control.m
│   │   └── 📖 README.md
│   ├── 📂 node
│   │   ├── 📖 README.md
│   │   └── ⚙️ server.js
│   ├── 📂 php
│   │   ├── 📖 README.md
│   │   └── 🐘 router.php
│   ├── 📂 python
│   │   ├── 📖 README.md
│   │   └── 🐍 server.py
│   ├── 📂 r
│   │   ├── 📊 control.R
│   │   └── 📖 README.md
│   ├── 📂 ruby
│   │   ├── 📖 README.md
│   │   └── 💎 server.rb
│   ├── 📂 rust
│   │   ├── 📄 Cargo.toml
│   │   ├── 📖 README.md
│   │   └── 🦀 server.rs
│   ├── 📂 sql
│   │   ├── 📖 README.md
│   │   └── 🗄️ schema.sql
│   ├── 📂 swift
│   │   ├── 📖 README.md
│   │   └── 🍎 server.swift
│   └── 📂 typescript
│       ├── 📖 README.md
│       └── 🔷 server.ts
├── 📂 tests
│   └── 🐍 run_tests.py
├── 📂 tools
│   ├── 📄 build_agent_apk.sh
│   └── 📄 build_apk.sh
├── 📄 .gitignore
├── 📖 CODE_OF_CONDUCT.md
├── 📖 CONTRIBUTING.md
├── 🌐 html2apk.html              ← 📱 HTML→APK builder page
├── 🌐 index.html                 ← 🏠 admin page: fleet overview + quick actions
├── 📄 LICENSE
├── 📖 README.ar.md
├── 📖 README.md
└── 📖 SECURITY.md
```

## ⚙️ Requirements

- Windows, Linux, or macOS.
- **Android Debug Bridge (ADB)** — from [Android SDK Platform Tools](https://developer.android.com/tools/releases/platform-tools).
- USB debugging enabled on the Android device.
- The runtime/compiler for the backend you pick (e.g. Python 3.8+ for `servers/python`).
- USB connection or a supported network-based ADB connection (`adb connect <ip>:<port>`).

## 🚀 Getting Started

### 1. Clone the Repository

```bash
git clone https://github.com/Alostoura-Official/phone-control-hub.git
cd phone-control-hub
```

### 2. Install ADB

Install Android SDK Platform Tools and make sure `adb` is available in your system `PATH`.

Verify the installation:

```bash
adb version
```

### 3. Connect Your Android Device

Enable **USB debugging** (Settings → Developer options), connect the device, and authorize the debugging connection on the phone screen.

Check connected devices:

```bash
adb devices
```

### 4. Start a Backend

The quickest option — Python (no external dependencies):

```bash
python servers/python/server.py --port 8080 --token mysecret
```

Node.js:

```bash
node servers/node/server.js --port 8080 --token mysecret
```

Every backend that implements the Full REST API accepts the same flags: `--port` (or `-p`), `--host`/`--bind` and `--token`. See each server's `README.md` for language-specific details.

### 5. Open the Dashboard

Open `dashboard/dashboard.html` in any modern browser (double-click works — it is a single static file).

1. Enter the backend URL (e.g. `http://localhost:8080`).
2. Enter the token you started the backend with.
3. Click **Connect** — the device list loads automatically.

> **Note:** the dashboard requires a running backend with compatible API endpoints. The HTML interface alone does not provide device-control functionality.

## 🖥️ Phone Control Hub v2 Engine

The v2 engine is the **central server** with its own built-in live-screen
engine — everything above keeps working, plus:

- 📺 **Interactive Live Screen** — pure-ADB mirroring per device (`screenrecord` H.264 or `screencap` PNG loops): tap, swipe, long-press and type **directly on the mirrored screen**. H.264 decodes via WebCodecs (Chrome/Edge); PNG mode works in every browser.
- 📶 **Automatic wired + wireless connection** — USB devices are picked up instantly; paired Wi-Fi devices **reconnect automatically on the same network** (`adb connect` poller + LAN sweep). One-time pairing from the dashboard (`adb pair` with the 6-digit code) or switch a USB device to Wi-Fi with one button.
- 🗄️ **Multi-Device View** — a grid of miniature **live** screens, one per device; click a cell to control it.
- 🎥 **Session recording** — server-side MP4 capture of any device screen.
- 📁 **File Manager** — browse, mkdir, rename, delete, push and pull (validated paths).
- ⚡ **Command Center + Automation** — instant ADB shell and sequential scenarios (`start app → wait → screenshot`) executed across selected devices in parallel, with per-device results.
- 📡 **Live events** — WebSocket `/ws` keeps the dashboard updated in real time; `/ws/input` carries browser input back to devices.
- 🧪 **Tested** — 88 automated checks including full v1 regression protection and a real APK build.

```bash
# requirements: adb on PATH (that's all — mirroring uses only adb)
python pro/server.py --port 8080 --token mysecret --max-sessions 8
```

Then open **[index.html](index.html)** (admin page) or
`pro/dashboard/dashboard-pro.html` (full dashboard; Arabic RTL by default,
English available). Full API reference: [docs/PRO_API.md](docs/PRO_API.md) —
implementation status per phase: [docs/PRO_ROADMAP.md](docs/PRO_ROADMAP.md).

## 📱 Android App (HTML → APK)

Turn the entire web UI into a standalone **signed APK**:

```bash
# one command — bundles the UI, builds with aapt2+d8, signs with apksigner
bash tools/build_apk.sh dist/PhoneControlHub.apk
adb install -r dist/PhoneControlHub.apk
```

Or use the visual builder **[html2apk.html](html2apk.html)** (app name,
package id, version, default server) which drives the same pipeline through
`POST /api/apk/build`. The template lives in [`apk-source/`](apk-source/) —
a zero-dependency WebView shell (72 KB APK). Requires Android build-tools
34+ and a JDK on the build machine; `GET /api/apk/env` checks what's missing.

> **Honest scope:** H.264 decoding is Chromium/Edge-only (WebCodecs) — the
> PNG transport covers every other browser; audio forwarding is not enabled;
> real-device validation is still pending — all tracked openly in the roadmap.

## 🔌 Unified REST API (summary)

All full-API backends expose the same JSON contract (complete reference in [docs/API.md](docs/API.md)):

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/health` | Server health & uptime |
| GET | `/api/devices` | List connected devices |
| GET | `/api/device/:serial/info` | Device properties |
| POST | `/api/device/:serial/shell` | Run a shell command |
| POST | `/api/device/:serial/tap` | Tap screen coordinates |
| POST | `/api/device/:serial/swipe` | Swipe gesture |
| POST | `/api/device/:serial/key` | Press a key code |
| POST | `/api/device/:serial/text` | Type text (URL-encoded) |
| GET | `/api/device/:serial/screenshot` | PNG screenshot (base64 JSON) |
| GET | `/api/device/:serial/apps` | Installed packages |
| POST | `/api/device/:serial/app/start` | Launch an app |
| POST | `/api/device/:serial/app/stop` | Force-stop an app |
| POST | `/api/device/:serial/app/install` | Install an APK |
| POST | `/api/device/:serial/app/uninstall` | Uninstall an app |
| POST | `/api/device/:serial/battery` | Battery status |
| POST | `/api/device/:serial/wifi` | Wi-Fi state |

## 🔐 Security

- Never expose an unrestricted ADB endpoint to the public internet.
- Always start backends with a `--token` and keep the token out of source control.
- Bind to `127.0.0.1` (the default) unless you explicitly need LAN access.
- Validate and sanitize all incoming requests; the bundled backends reject obviously dangerous shell payloads but you should add your own limits for production use.
- Use HTTPS (reverse proxy) when accessing the platform remotely.
- See [SECURITY.md](SECURITY.md) for the full policy and reporting instructions.

## 📖 Documentation

| Document | Description |
|---|---|
| [docs/API.md](docs/API.md) | Unified v1 REST API reference (EN + AR) |
| [docs/PRO_API.md](docs/PRO_API.md) | PRO REST + WebSocket reference (EN + AR) |
| [docs/PRO_ROADMAP.md](docs/PRO_ROADMAP.md) | PRO 7-phase status — honestly tracked |
| [docs/SETUP.md](docs/SETUP.md) | Setup guide — English |
| [docs/SETUP.ar.md](docs/SETUP.ar.md) | دليل التثبيت — عربي |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Architecture overview |
| [CONTRIBUTING.md](CONTRIBUTING.md) | How to contribute |
| [SECURITY.md](SECURITY.md) | Security policy |
| [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) | Code of conduct |

## 🛣️ Roadmap

- [x] Backend implementations (18 languages).
- [x] Unified REST API.
- [x] Dashboard and backend integration.
- [x] Token authentication.
- [x] CI validation workflow + 54-check test suite.
- [x] v2: central engine, interactive mirroring, multi-device orchestration.
- [x] v2: automatic wireless connection, recording, file management, bulk automation, live events.
- [x] v2: admin page (index.html) + HTML→APK builder with a real signed APK.
- [ ] v2: real-device validation pass (USB + Wi-Fi).
- [ ] PRO: audio forwarding & screen recording.
- [ ] PRO: WebRTC transport evaluation.
- [ ] Comprehensive per-language tutorials.

## 🤝 Contributing

Contributions are welcome! Read [CONTRIBUTING.md](CONTRIBUTING.md) for the full guide.

1. Fork the repository.
2. Create a new branch (`git checkout -b feature/amazing-feature`).
3. Implement your changes and follow the unified API contract.
4. Test your implementation.
5. Submit a Pull Request.

## ⚠️ Disclaimer

This project is intended for **legitimate Android device management, development, testing, and educational purposes**.

Only control devices that **you own** or have **explicit authorization** to manage. The authors are not responsible for any misuse of this software.

## 📄 License

Distributed under the MIT License. See [LICENSE](LICENSE) for details.

---

<div align="center">

**Developed with ❤️ for Android developers and technology enthusiasts.**

### 📱 Phone Control Hub — One Platform. Multiple Languages. Unified Control.

</div>

## 🆕 v2.1.0 — LAN mode + control WITHOUT developer options

### LAN mode (no HTTPS restrictions)
The server now serves the web UI itself at `http://<server-ip>:8080` — open it from any phone or computer on the same network, zero mixed-content issues. On startup the server prints its LAN addresses, and the PRO dashboard shows a QR code phones can scan to connect instantly. Pages served: `/` (admin) · `/dashboard` (basic) · `/pro/dashboard` (PRO) · `/agent` (phone agent) · `/html2apk` (APK builder).

### Control without developer options (agent mode)
Install `PhoneControlHubAgent.apk` on the TARGET phone → open it → enter the server address → grant the Accessibility permission once. The phone appears instantly in the dashboard with a 🤖 badge and is fully controllable: tap, swipe, type, keys (home/back/recents), app launch, screenshots (Android 11+) — all via AccessibilityService, no USB debugging, no developer options.

### New endpoints (v2.1)
| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/lan` | server addresses (local/lan/phones) |
| POST | `/api/agent/register` | register a new agent |
| POST | `/api/agent/heartbeat` | heartbeat + fetch pending commands |
| POST | `/api/agent/command` | send a command, await the result |
| GET | `/api/agent/list` | connected agents |
| POST | `/api/agent/unregister` | remove an agent |
| WS | `/ws/agent` | agent channel (commands + results) |

### Building the agent APK
```bash
BT_DIR=<build-tools> PLATFORM=<android.jar> bash tools/build_agent_apk.sh
# output: dist/PhoneControlHubAgent.apk (signed and ready)
```

> The QR generator (assets/qr.js) is dependency-free and verified module-for-module against the reference Python library (54/54 cases + zbar decode).
