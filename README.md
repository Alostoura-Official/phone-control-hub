# 📱 Phone Control Hub 

<div align="center">

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Platforms](https://img.shields.io/badge/%D8%A8%D8%A7%D9%83-%D8%A7%D9%86%D8%AF-34d399.svg)](servers/)
[![Dashboard](https://img.shields.io/badge/%D8%AF%D8%A7%D8%B4%D8%A8%D9%88%D8%B1%D8%AF-8b5cf6.svg)](dashboard/dashboard.html)

[المميزات](#-المميزات) · [البداية السريعة](#-البداية-السريعة) · [الـ-API](docs/API.md) · [اللغة العربيه](README.ar.md)

</div>
# Phone Control Hub

**A multilingual Android phone control platform powered by Android Debug Bridge (ADB).**

Phone Control Hub provides a centralized web dashboard and multiple backend implementations for managing Android devices connected to the same computer or network. The dashboard is a static web interface; device operations are performed by a backend service running on a computer that has ADB access.

## Features

- Manage Android devices through ADB.
- Web-based control dashboard.
- Multiple backend implementations.
- Token-based API authentication.
- Device, shell, tap, swipe, key, text, screenshot, apps, and device-info operations.
- API and setup documentation.

## Supported Implementations

| Language | Implementation | Coverage |
|---|---|---|
| Python | `servers/python/server.py` | Full REST API |
| JavaScript | `servers/node/server.js` | Full REST API |
| TypeScript | `servers/typescript/server.ts` | Full REST API |
| PHP | `servers/php/router.php` | Full REST API |
| Ruby | `servers/ruby/server.rb` | Full REST API |
| Java | `servers/java/Server.java` | Full REST API |
| Kotlin | `servers/kotlin/server.kt` | Full REST API |
| C# | `servers/csharp/Program.cs` | Full REST API |
| Go | `servers/go/server.go` | Full REST API |
| Dart | `servers/dart/server.dart` | Full REST API |
| Rust | `servers/rust/server.rs` | Core API / CLI |
| C | `servers/c/server.c` | Core API / CLI |
| C++ | `servers/cpp/server.cpp` | Core API / CLI |
| Swift | `servers/swift/server.swift` | Core API / CLI |
| R | `servers/r/control.R` | Core API / CLI |
| MATLAB | `servers/matlab/adb_control.m` | Core API / CLI |
| SQL | `servers/sql/schema.sql` | Audit schema |
| Assembly | `servers/asm/adbasm.asm` | Reference core API |

The full REST API exposes 16 endpoints documented in [`docs/API.md`](docs/API.md). Core operations include `devices`, `shell`, `tap`, `swipe`, `key`, `text`, `screenshot`, `apps`, and `info`.

## Project Structure

```text
phone-control-hub/
│
├── README.md / README.ar.md
├── LICENSE
│
├── dashboard/
│   └── dashboard.html
│
├── servers/
│
├── docs/
│   ├── API.md
│   ├── SETUP.md / SETUP.ar.md
│   └── ARCHITECTURE.md
│
└── .github/
```

## Requirements

- A computer running a supported backend.
- Android Platform Tools (`adb`) installed on that computer.
- USB debugging or Android Wireless Debugging enabled on the device.
- A modern browser to open the dashboard.
- The backend runtime required by the implementation you choose.

## Quick Start

Clone the repository:

```bash
git clone https://github.com/Alostoura-Official/phone-control-hub.git
cd phone-control-hub
```

Install Android Platform Tools and verify ADB:

```bash
adb version
adb devices
```

Start one backend implementation by following its specific instructions. For example, the Python and Node entry points are:

```text
servers/python/server.py
servers/node/server.js
```

Consult [`docs/SETUP.md`](docs/SETUP.md) for the exact installation and launch commands supported by the current implementation.

Open the dashboard locally, or use the published GitHub Pages interface:

**https://alostoura-official.github.io/phone-control-hub/dashboard/dashboard.html**

Configure the dashboard to connect to the address and port of your running backend, along with the required API token.

## Important: GitHub Pages and Backend

GitHub Pages hosts static files only. It does **not** run Python, Node.js, ADB, or other backend processes.

For actual phone control:
1. Run the backend on a computer that has ADB access to the Android device.
2. Keep the backend reachable from the browser/device running the dashboard.
3. Configure the dashboard with the backend URL and authentication token.

The dashboard URL alone cannot control a phone if no backend is running.

## Security

- Keep API authentication enabled.
- Use a strong, unique token.
- Bind the backend to `127.0.0.1` by default unless remote access is intentionally configured.
- Do not expose ADB or an unauthenticated control API directly to the public internet.
- Use HTTPS when accessing the backend remotely, preferably through a properly configured reverse proxy.
- Restrict network access with firewall rules.
- Never commit real tokens, passwords, or private keys to the repository.

## Development Roadmap

- [x] Multiple language implementations.
- [x] Unified API design.
- [x] Web dashboard.
- [x] Token authentication.
- [x] CI configuration.
- [ ] Real-time device monitoring.
- [ ] File management.
- [ ] Live screen streaming.
- [ ] Bulk device actions.

## Contributing

Contributions, bug reports, and feature suggestions are welcome. Please review the project documentation and submit changes through a pull request.

## Disclaimer

Use this project only on devices you own or are explicitly authorized to manage. You are responsible for complying with applicable laws and obtaining the required permissions.

## License

This project is distributed under the MIT License. See [`LICENSE`](LICENSE).

---



<div align="center">

**تم التطوير ❤️ لخدمة مطوري Android ومحبي التقنية.**

### 📱 Phone Control Hub — منصة واحدة. لغات متعددة. تحكم موحّد.

</div>

