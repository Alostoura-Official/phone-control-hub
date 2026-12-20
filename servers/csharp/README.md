# 🎯 C# Backend (.NET)

**Phone Control Hub** · Full REST API (16 endpoints)

> Full contract: [`docs/API.md`](../../docs/API.md)

## 🚀 Run

**Run directly**
```bash
dotnet run -- --port 8080 --token mysecret
```
**Health check**
```bash
curl http://localhost:8080/api/health
```

## 📝 Notes

.NET 8 SDK, top-level statements + `HttpListener` — no ASP.NET, no NuGet packages. For `dotnet run` you need a project file: create `adbserver.csproj` targeting `net8.0` with `<OutputType>Exe</OutputType>`, or use `dotnet script`.

## 🔐 Security

Bind to `127.0.0.1` (default), always pass `--token` on shared networks, and read the root [SECURITY.md](../../SECURITY.md) before exposing any backend.

## 📄 License

MIT — see the root [LICENSE](../../LICENSE).
