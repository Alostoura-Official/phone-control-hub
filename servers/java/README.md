# ☕ Java Backend

**Phone Control Hub** · Full REST API (16 endpoints)

> Full contract: [`docs/API.md`](../../docs/API.md)

## 🚀 Run

**Compile**
```bash
javac Server.java
```
**Start the server**
```bash
java Server --port 8080 --token mysecret
```
**Health check**
```bash
curl http://localhost:8080/api/health
```

## 📝 Notes

JDK 17+ (uses `com.sun.net.httpserver`, records-free plain classes). Includes a hand-written minimal JSON parser/serializer — zero external jars.

## 🔐 Security

Bind to `127.0.0.1` (default), always pass `--token` on shared networks, and read the root [SECURITY.md](../../SECURITY.md) before exposing any backend.

## 📄 License

MIT — see the root [LICENSE](../../LICENSE).
