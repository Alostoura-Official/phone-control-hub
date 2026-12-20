# 🎯 Dart Backend

**Phone Control Hub** · Full REST API (16 endpoints)

> Full contract: [`docs/API.md`](../../docs/API.md)

## 🚀 Run

**Run directly**
```bash
dart server.dart --port 8080 --token mysecret
```
**Or compile a native binary**
```bash
dart compile exe server.dart -o adbserver
```
**Health check**
```bash
curl http://localhost:8080/api/health
```

## 📝 Notes

Dart SDK 3.x, core libraries only (`dart:io`) — no pub dependencies.

## 🔐 Security

Bind to `127.0.0.1` (default), always pass `--token` on shared networks, and read the root [SECURITY.md](../../SECURITY.md) before exposing any backend.

## 📄 License

MIT — see the root [LICENSE](../../LICENSE).
