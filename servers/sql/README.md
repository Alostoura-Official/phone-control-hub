# 🗄️ SQL Schema — Audit & Telemetry Store

**Phone Control Hub** · Relational schema mirroring the unified API (not a server)

> Full contract: [`docs/API.md`](../../docs/API.md)

## 🚀 Run

**PostgreSQL**
```bash
psql -d phone_control_hub -f schema.sql
```
**What it stores**
```bash
devices, backends, users, actions, screenshots, sessions
```

## 📝 Notes

Optional companion for any backend: log every control action for audit. Includes views for last-action-per-device, endpoint summaries and suspicious shell calls. MySQL/SQLite dialect notes are inline.

## 🔐 Security

Bind to `127.0.0.1` (default), always pass `--token` on shared networks, and read the root [SECURITY.md](../../SECURITY.md) before exposing any backend.

## 📄 License

MIT — see the root [LICENSE](../../LICENSE).
