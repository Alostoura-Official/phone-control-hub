# 📊 R Backend — Core API Controller

**Phone Control Hub** · Core API: devices, shell, tap, swipe, key, text, screenshot, apps, info, battery

> Full contract: [`docs/API.md`](../../docs/API.md)

## 🚀 Run

**From the command line**
```bash
Rscript control.R devices
```
**Device info**
```bash
Rscript control.R info -s emulator-5554
```
**Inside R/RStudio**
```bash
source("control.R"); pch_tap("emulator-5554", 540, 1200)
```

## 📝 Notes

Base R only. Commands return data.frames (devices, apps) or named vectors (info) — perfect for R Markdown device-test reports.

## 🔐 Security

Bind to `127.0.0.1` (default), always pass `--token` on shared networks, and read the root [SECURITY.md](../../SECURITY.md) before exposing any backend.

## 📄 License

MIT — see the root [LICENSE](../../LICENSE).
