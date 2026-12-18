# 🔷 TypeScript Backend

**Phone Control Hub** · Full REST API (16 endpoints)

> Full contract: [`docs/API.md`](../../docs/API.md)

## 🚀 Run

**Run directly (no build)**
```bash
npx tsx server.ts --port 8080 --token mysecret
```
**Or compile then run**
```bash
tsc server.ts && node server.js --port 8080 --token mysecret
```
**Health check**
```bash
curl http://localhost:8080/api/health
```

## 📝 Notes

Type-safe mirror of the Node.js backend — same routes, same JSON contract, with `ApiError` for typed failures.

## 🔐 Security

Bind to `127.0.0.1` (default), always pass `--token` on shared networks, and read the root [SECURITY.md](../../SECURITY.md) before exposing any backend.

## 📄 License

MIT — see the root [LICENSE](../../LICENSE).
