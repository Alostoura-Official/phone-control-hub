# ⚙️ C Backend — Core API CLI

**Phone Control Hub** · Core API (CLI): devices, shell, tap, swipe, key, text, screenshot, apps, info

> Full contract: [`docs/API.md`](../../docs/API.md)

## 🚀 Run

**Build**
```bash
gcc -std=c99 -Wall -Wextra -o adbctl server.c
```
**List devices**
```bash
./adbctl devices
```
**Tap the screen**
```bash
./adbctl tap -s emulator-5554 540 1200
```
**Screenshot**
```bash
./adbctl screenshot -s emulator-5554 out.png
```

## 📝 Notes

C99 + POSIX (`fork`/`execvp`). Screenshots use `adb exec-out` to avoid CRLF mangling. Exit codes: 0 ok / 1 adb failure / 2 usage.

## 🔐 Security

Bind to `127.0.0.1` (default), always pass `--token` on shared networks, and read the root [SECURITY.md](../../SECURITY.md) before exposing any backend.

## 📄 License

MIT — see the root [LICENSE](../../LICENSE).
