# 🛠️ Setup Guide — Phone Control Hub (English)

This guide takes you from zero to a working Phone Control Hub installation.

---

## 1. Install ADB

### Windows

1. Download **Platform Tools** from <https://developer.android.com/tools/releases/platform-tools>.
2. Extract to e.g. `C:\platform-tools`.
3. Add it to `PATH` (Environment Variables → Path → New).
4. Verify:

```bat
adb version
```

### Linux (Debian/Ubuntu)

```bash
sudo apt update && sudo apt install adb
adb version
```

### macOS

```bash
brew install android-platform-tools
adb version
```

> On Linux you may need udev rules for your vendor ID, or run adb as the user in the `plugdev` group.

---

## 2. Prepare the Android Device

1. Open **Settings → About phone** and tap **Build number** 7 times → Developer options unlocked.
2. Open **Settings → System → Developer options**.
3. Enable **USB debugging**.
4. Connect the device via USB and accept the **"Allow USB debugging?"** prompt.

Verify:

```bash
adb devices
# should show:  <serial>   device
```

If it shows `unauthorized`, re-accept the prompt on the phone. For network ADB: **Developer options → Wireless debugging → Pair/Connect**, then `adb connect <ip>:<port>`.

---

## 3. Start a Backend

Pick any implementation from `servers/`. Quick options:

| Language | Command |
|---|---|
| Python | `python servers/python/server.py --port 8080 --token mysecret` |
| Node.js | `node servers/node/server.js --port 8080 --token mysecret` |
| PHP | `php -S 127.0.0.1:8080 servers/php/router.php` |
| Ruby | `ruby servers/ruby/server.rb --port 8080 --token mysecret` |
| Go | `go run servers/go/server.go --port 8080 --token mysecret` |

Verify:

```bash
curl http://localhost:8080/api/health
# {"status":"ok","uptime":1.2,"version":"1.0.0"}
```

Language-specific build steps (Java, Kotlin, C#, Rust, …) are in each server's `README.md`.

---

## 4. Open the Dashboard

Open `dashboard/dashboard.html` in a modern browser (Chrome/Edge/Firefox — no server needed, it is one static file).

1. **Server URL** → `http://localhost:8080`
2. **Token** → the token you passed to the backend
3. Press **Connect ⚡**

You should see your device in the sidebar. Select it and use the tabs (Shell, Touch, Text & Keys, Apps, Screen, Info).

> **CORS note:** all bundled backends send `Access-Control-Allow-Origin: *`, so the static dashboard can talk to a backend on another origin. If you add a reverse proxy, keep that header (or serve both from the same origin).

---

## 5. Core API (CLI) backends

The low-level implementations are executables/scripts, not HTTP servers:

```bash
# Rust
cd servers/rust && cargo build --release
./target/release/adbctl devices

# C
gcc server.c -o adbctl && ./adbctl devices

# C++
g++ -std=c++17 server.cpp -o adbctl && ./adbctl tap emulator-5554 540 1200

# Swift
swiftc server.swift -o adbctl && ./adbctl info -s emulator-5554

# R
Rscript control.R devices

# MATLAB
run('servers/matlab/adb_control.m')   % then: adb_control('devices')
```

Full command list: [API.md](API.md#core-api-cli-backends).

---

## 6. Troubleshooting

| Problem | Fix |
|---|---|
| `adb: command not found` | ADB not in PATH — redo step 1 |
| Device shows `unauthorized` | Re-accept the USB debugging prompt; `adb kill-server && adb start-server` |
| Device shows `offline` | Re-plug the cable; try another USB port/cable |
| Dashboard shows "Offline" | Backend not running, wrong URL, or port mismatch |
| `401` responses | Token mismatch — check the `--token` you started the server with |
| Empty screenshot | Screen content protected (DRM/secure flag) or device not authorized |
| CORS errors in browser console | You are behind a proxy that strips the CORS header — add it back |
