# 💎 Ruby Backend

**Phone Control Hub** · Full REST API (16 endpoints)

> Full contract: [`docs/API.md`](../../docs/API.md)

## 🚀 Run

**Start the server**
```bash
ruby server.rb --port 8080 --token mysecret
```
**No dependencies**
```bash
Ruby 3.x standard library only (WEBrick)
```
**Health check**
```bash
curl http://localhost:8080/api/health
```

## 📝 Notes

Uses WEBrick from the standard library. On Ruby 3.0+ WEBrick was moved to a bundled gem — if it is missing run `gem install webrick`.

## 🔐 Security

Bind to `127.0.0.1` (default), always pass `--token` on shared networks, and read the root [SECURITY.md](../../SECURITY.md) before exposing any backend.

## 📄 License

MIT — see the root [LICENSE](../../LICENSE).
