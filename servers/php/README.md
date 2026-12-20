# 🐘 PHP Backend

**Phone Control Hub** · Full REST API (16 endpoints)

> Full contract: [`docs/API.md`](../../docs/API.md)

## 🚀 Run

**Start the server (built-in)**
```bash
php -S 127.0.0.1:8080 router.php
```
**With a token**
```bash
PCH_TOKEN=mysecret php -S 127.0.0.1:8080 router.php
```
**Health check**
```bash
curl http://localhost:8080/api/health
```

## 📝 Notes

PHP's built-in server has no CLI flags for custom options, so the token comes from the `PCH_TOKEN` environment variable. For Apache/nginx, point the doc root here and rewrite all requests to `router.php`.

## 🔐 Security

Bind to `127.0.0.1` (default), always pass `--token` on shared networks, and read the root [SECURITY.md](../../SECURITY.md) before exposing any backend.

## 📄 License

MIT — see the root [LICENSE](../../LICENSE).
