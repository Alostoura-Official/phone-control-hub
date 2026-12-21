# 🤝 Contributing to Phone Control Hub

First off, thank you for considering a contribution! ❤️

This document explains how to set up a development environment, what we expect from pull requests, and how to add a new backend language.

**Languages:** English (this file) · [العربية](#-المساهمة-بالعربية)

---

## 📋 Table of Contents

- [Ways to contribute](#-ways-to-contribute)
- [Development setup](#-development-setup)
- [Adding a new backend](#-adding-a-new-backend)
- [Code style](#-code-style)
- [Commit messages](#-commit-messages)
- [Pull requests](#-pull-requests)
- [Reporting bugs](#-reporting-bugs)

---

## 🧩 Ways to contribute

- 🐛 Fix a bug in an existing backend (check [issues](https://github.com/Alostoura-Official/phone-control-hub/issues)).
- 🌍 Add a **new backend language** (the most valuable contribution — see the recipe below).
- 🎨 Improve the dashboard UI/UX or translations.
- 📚 Improve documentation (typo fixes welcome).
- 🧪 Add tests or CI checks.

## 🛠️ Development setup

```bash
# 1. Fork the repo on GitHub, then:
git clone https://github.com/<your-username>/phone-control-hub.git
cd phone-control-hub

# 2. Install ADB and connect a device or start an emulator
adb devices

# 3. Run one backend to develop against
python servers/python/server.py --port 8080 --token dev

# 4. Open dashboard/dashboard.html and connect to http://localhost:8080
```

No global dependencies, no build step for the dashboard — a text editor and `adb` are enough for most work.

## ➕ Adding a new backend

1. Create `servers/<language>/` containing the server file and a small `README.md`.
2. Implement the **unified REST API** exactly as specified in [docs/API.md](docs/API.md):
   - all 16 endpoints, identical JSON request/response shapes;
   - `--port` (default `8080`), `--host`/`--bind` (default `127.0.0.1`), `--token` flags;
   - `Access-Control-Allow-Origin: *` header;
   - Bearer-token auth when `--token` is set, `401 {"error":"unauthorized"}` otherwise.
   - If the language has no practical HTTP story, implement the **Core API CLI** instead (`devices`, `shell`, `tap`, `swipe`, `key`, `text`, `screenshot`, `apps`, `info`).
3. Spawn the `adb` binary — do not embed ADB client libraries (keeps behavior identical across backends).
4. Add the language's ignores to the root `.gitignore`.
5. Add a CI step in `.github/workflows/ci.yml` that installs the toolchain and at least syntax-checks your server.
6. Update the tables in `README.md`, `README.ar.md`, and `docs/ARCHITECTURE.md`.
7. Test with a real device or emulator: `curl http://localhost:8080/api/health` + the dashboard.

## 🎨 Code style

- Keep the code **English** (identifiers, comments, logs) so all backends stay comparable; docs are English + Arabic.
- Match the existing structure of the closest backend — handlers grouped per endpoint, one place that builds `adb` commands.
- Validate every request body; reject unknown fields where practical.
- No external dependencies unless the language's standard library truly cannot do it (Python/Node/Go servers are dependency-free on purpose).
- Never log or echo tokens.

## 📝 Commit messages

Use [Conventional Commits](https://www.conventionalcommits.org/):

```text
feat(java): add Java backend for unified API
fix(dashboard): handle empty device list in RTL mode
docs(readme): add Arabic table of supported languages
ci(rust): add cargo check step
```

## 🚀 Pull requests

1. Branch from `main`: `git checkout -b feat/<lang>-backend`.
2. Keep the PR focused — one language/feature per PR.
3. Fill in the [PR template](.github/PULL_REQUEST_TEMPLATE.md).
4. CI must pass (backend syntax checks + dashboard validation).
5. A maintainer will review and merge.

## 🐛 Reporting bugs

Open an issue using the **Bug report** template and include:

- which backend + language version,
- your OS and `adb version`,
- the exact request and the response you got,
- whether the device was USB or network-connected.

---

## 🇪🇬 المساهمة بالعربية

شكرًا لاهتمامك بالمساهمة! ❤️

**أسهل طريقة للمساهمة:**

1. اعمل **Fork** للمستودع ثم استنسخه محليًا.
2. أنشئ فرعًا جديدًا: `git checkout -b feat/<الميزة>`.
3. نفّذ تعديلاتك مع الالتزام بعقد الـ API الموحّد في `docs/API.md`.
4. اختبر تعديلاتك على جهاز حقيقي أو محاكي.
5. أرسل **Pull Request** مع تعبئة القالب.

**إضافة لغة خادم جديدة (أهم مساهمة):** أنشئ مجلد `servers/<اللغة>/` ونفّذ نقاط النهاية الـ 16 بنفس أشكال JSON تمامًا، مع معاملات `--port` و `--host` و `--token` وترويسة CORS، ثم أضف خطوة CI وحدّث الجداول في الملفين `README.md` و `README.ar.md`.

**قواعد عامة:** الكود نفسه بالإنجليزية (لتسهيل المقارنة بين اللغات)، التوثيق إنجليزي + عربي، ولا تضع أي توكنات أو أسرار في الكود.
