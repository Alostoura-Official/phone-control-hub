# 🐹 Go Backend

**Phone Control Hub** · Full REST API (16 endpoints)

> Full contract: [`docs/API.md`](../../docs/API.md)

## 🚀 Run

**Run directly**
```bash
go run server.go --port 8080 --token mysecret
```
**Or build a binary**
```bash
go build -o adbserver server.go && ./adbserver --port 8080
```
**Health check**
```bash
curl http://localhost:8080/api/health
```

## 📝 Notes

Go 1.21+ standard library only (`net/http`, `os/exec`, `encoding/json`) — no external modules, no go.mod needed.

## 🔐 Security

Bind to `127.0.0.1` (default), always pass `--token` on shared networks, and read the root [SECURITY.md](../../SECURITY.md) before exposing any backend.

## 📄 License

MIT — see the root [LICENSE](../../LICENSE).
