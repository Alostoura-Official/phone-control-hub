# 🧩 C++ Backend — Core API CLI

**Phone Control Hub** · Core API (CLI): devices, shell, tap, swipe, key, text, screenshot, apps, info

> Full contract: [`docs/API.md`](../../docs/API.md)

## 🚀 Run

**Build**
```bash
g++ -std=c++17 -Wall -Wextra -o adbctl server.cpp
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

C++17, standard library only. Same command surface as the C controller with `std::string`/`std::vector` ergonomics.

## 🔐 Security

Bind to `127.0.0.1` (default), always pass `--token` on shared networks, and read the root [SECURITY.md](../../SECURITY.md) before exposing any backend.

## 📄 License

MIT — see the root [LICENSE](../../LICENSE).
