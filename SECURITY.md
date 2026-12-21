# 🔐 Security Policy — Phone Control Hub

**Languages:** English (this file) · [العربية بالأسفل](#-سياسة-الأمان-بالعربية)

---

## Supported versions

| Version | Supported |
|---|---|
| 1.0.x (main) | ✅ |
| < 1.0 | ❌ |

## ⚠️ Threat model — read this first

Phone Control Hub wraps **ADB**, which has **full, unrestricted access to the device**. Anyone who can reach a running backend can:

- read and modify anything on the device,
- install/uninstall apps,
- capture the screen,
- execute arbitrary shell commands.

Treat every backend like a **root shell on your phone**. Only run it on networks you fully control.

## 🛡️ Hardening checklist

- [ ] Always start the backend with a **strong `--token`** (`openssl rand -hex 24`).
- [ ] Keep the default bind address `127.0.0.1` — do not use `0.0.0.0` unless the whole network is trusted.
- [ ] Put the backend behind a **reverse proxy with HTTPS** (nginx/Caddy) if you need remote access.
- [ ] Add rate limiting at the proxy for `/api/device/*/shell` and `/app/install`.
- [ ] Keep tokens and APK paths **out of source control** (see `.gitignore`).
- [ ] Disable the backend when not in use; prefer USB over network ADB.
- [ ] Never expose the port to the public internet via port forwarding or a tunnel.

## 🔒 What the bundled backends do

- Bearer-token authentication on every route when `--token` is set.
- Bind to localhost by default.
- Basic input validation on all request bodies (types, ranges, required fields).
- The `shell` endpoint rejects empty commands; `app/install` requires an absolute path without shell metacharacters.
- Tokens are never logged.

**The PRO server (`pro/server.py`) adds**, because a mirror session is full device control:

- In-memory rate limiting (120 req/min per IP → `429`).
- Request bodies capped at 5 MB.
- CORS allowlist via `PCH_CORS_ORIGINS` (default `*` for local dev only).
- Device-side file paths validated on every file endpoint (absolute, no `..`, no shell metacharacters).
- mirror capture processes are terminated on SIGINT/SIGTERM — no orphans after shutdown.
- WebSocket endpoints require the same bearer token; browser clients pass `?token=` on the stream path (keep dashboard + server same-origin or behind a reverse proxy).

What the bundled backends deliberately **do not** do (by design, to stay dependency-free):

- per-user accounts / RBAC,
- command sandboxing — the `shell` endpoint is as powerful as `adb shell` by definition.

If you need those, front the backend with a real API gateway.

## 🐞 Reporting a vulnerability

**Please do not open a public GitHub issue for security problems.**

Use [GitHub private vulnerability reporting](https://github.com/Alostoura-Official/phone-control-hub/security/advisories/new)
or email the maintainer via the email on the GitHub profile.

Include:

1. the backend(s) affected and how you run them,
2. a minimal reproduction (request + response),
3. the impact you see,
4. any suggested fix.

You should get a response within 72 hours. Please give us 90 days to address the issue before public disclosure; we will credit reporters who ask for it (or keep you anonymous — your choice).

## Scope

**In scope:** any bundled backend, the dashboard, the docs' recommended setups.

**Out of scope:** ADB itself, your OS, your reverse proxy, exposing ports on purpose against our docs, or devices you do not own.

---

# 🇪🇬 سياسة الأمان (بالعربية)

## ⚠️ نموذج التهديد — اقرأ هذا أولًا

المشروع يغلّف **ADB** الذي يملك **وصولًا كاملًا وغير مقيّد** للجهاز. أي شخص يصل إلى الخادم يستطيع قراءة وتعديل أي شيء على الهاتف، تثبيت/إزالة التطبيقات، التقاط الشاشة، وتنفيذ أوامر shell.

**تعامل مع كل خادم وكأنه root shell على هاتفك.** شغّله فقط على شبكات تتحكم فيها بالكامل.

## 🛡️ قائمة التأمين

- [ ] شغّل الخادم دائمًا بـ **توكن قوي** (`--token`).
- [ ] اترك عنوان الربط الافتراضي `127.0.0.1` — لا تستخدم `0.0.0.0` إلا على شبكة موثوقة بالكامل.
- [ ] ضع الخادم خلف **Proxy عكسي مع HTTPS** إن كنت تحتاج وصولًا عن بُعد.
- [ ] لا تعرض المنفذ على الإنترنت العام أبدًا (لا port-forwarding ولا أنفاق).
- [ ] أبقِ التوكنات ومسارات APK **خارج المستودع** (راجع `.gitignore`).
- [ ] أوقف الخادم عندما لا تستخدمه، وفضّل USB على ADB الشبكي.

## 🐞 الإبلاغ عن ثغرة

**لا تفتح Issue عامًا للمشاكل الأمنية.**

استخدم [الإبلاغ الخاص في GitHub](https://github.com/Alostoura-Official/phone-control-hub/security/advisories/new) أو راسل المشرف على بريده في ملفه الشخصي، مع: الخوادم المتأثرة، خطوات إعادة الإنتاج، التأثير، والحل المقترح إن وُجد.

ستصلك إجابة خلال 72 ساعة. امنحنا 90 يومًا قبل أي إفصاح عام، وسنُشكر المبلّغين الذين يرغبون بذلك (أو نبقيهم مجهولين — حسب طلبك).

**خارج النطاق:** ADB نفسه، نظام التشغيل، الـ Proxy الخاص بك، أو تعريض المنافذ عمدًا خلافًا للتوثيق.
