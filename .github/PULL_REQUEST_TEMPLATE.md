## 📋 Description

<!-- What does this PR do and why? Link the related issue with "Closes #N". -->

Closes #

## 🔧 Type of change

- [ ] 🐛 Bug fix (non-breaking change)
- [ ] ✨ New feature / new backend language
- [ ] 💥 Breaking change to the unified API contract
- [ ] 📚 Documentation change
- [ ] 🎨 Dashboard / UI change
- [ ] ⚙️ CI / tooling change

## 🧪 Testing

<!-- How did you test? A device or emulator is required for device endpoints. -->

- [ ] Tested against a real device / emulator
- [ ] `curl http://localhost:8080/api/health` returns `{"status":"ok"}`
- [ ] Dashboard connects and the affected feature works
- [ ] CI passes locally (`syntax & structure checks`)

```text
Paste relevant request/response evidence (remove tokens!).
```

## 📡 API contract check (backends only)

- [ ] All 16 endpoints match `docs/API.md` exactly (names, JSON shapes, status codes)
- [ ] Flags `--port` / `--host` (or `--bind`) / `--token` work with documented defaults
- [ ] `Authorization: Bearer <token>` enforced when `--token` is set (401 otherwise)
- [ ] `Access-Control-Allow-Origin: *` header present
- [ ] README table in `README.md` **and** `README.ar.md` updated (new language)
- [ ] Added a CI step for the new toolchain (new language)

## ✅ Checklist

- [ ] Code follows the repo style (English code, EN/AR docs)
- [ ] No secrets, tokens or APK files committed
- [ ] Self-reviewed my diff before requesting review
