# 🟢 Node.js Backend

**Phone Control Hub** · Full REST API (16 endpoints)

> Full contract: [`docs/API.md`](../../docs/API.md)

## 🚀 Run

**Start the server**
```bash
node server.js --port 8080 --token mysecret
```
**No dependencies**
```bash
Node.js 18+ standard library only
```
**Health check**
```bash
curl http://localhost:8080/api/health
```

## 📝 Notes

Zero npm dependencies: uses `http` + `child_process.spawnSync` to talk to `adb`.

## 🔐 Security

Bind to `127.0.0.1` (default), always pass `--token` on shared networks, and read the root [SECURITY.md](../../SECURITY.md) before exposing any backend.

## 📄 License

MIT — see the root [LICENSE](../../LICENSE).
