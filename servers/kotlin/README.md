# 🟣 Kotlin Backend

**Phone Control Hub** · Full REST API (16 endpoints)

> Full contract: [`docs/API.md`](../../docs/API.md)

## 🚀 Run

**Compile to a jar**
```bash
kotlinc server.kt -include-runtime -d server.jar
```
**Start the server**
```bash
java -jar server.jar --port 8080 --token mysecret
```
**Health check**
```bash
curl http://localhost:8080/api/health
```

## 📝 Notes

Kotlin 1.9+ on the JVM. Same `com.sun.net.httpserver` approach as the Java backend, with idiomatic Kotlin (`when` routing, `Regex`, null-safety).

## 🔐 Security

Bind to `127.0.0.1` (default), always pass `--token` on shared networks, and read the root [SECURITY.md](../../SECURITY.md) before exposing any backend.

## 📄 License

MIT — see the root [LICENSE](../../LICENSE).
