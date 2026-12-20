# 📐 MATLAB Backend — Core API Controller

**Phone Control Hub** · Core API: devices, shell, tap, swipe, key, text, screenshot, apps, info, battery

> Full contract: [`docs/API.md`](../../docs/API.md)

## 🚀 Run

**List devices**
```bash
adb_control('devices')
```
**Device info**
```bash
adb_control('info', 'serial', 'emulator-5554')
```
**Tap the screen**
```bash
adb_control('tap', 'serial', 'emulator-5554', 'x', 540, 'y', 1200)
```

## 📝 Notes

MATLAB R2019b+ (or Octave 7+). Results come back as tables; screenshots decode base64 in pure MATLAB so no toolboxes are needed.

## 🔐 Security

Bind to `127.0.0.1` (default), always pass `--token` on shared networks, and read the root [SECURITY.md](../../SECURITY.md) before exposing any backend.

## 📄 License

MIT — see the root [LICENSE](../../LICENSE).
