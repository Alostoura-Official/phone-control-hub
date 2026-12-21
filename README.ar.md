
## 🚀 الجديد في v3.0.0

- **الوكيل المكتبي** (`agent/`) — خدمة خلفية + واجهة رسومية + خدمة نظام
  لويندوز 10/11 ولينكس (systemd) مع مثبّتات وتشغيل تلقائي.
- **دمج scrcpy** — بروتوكول scrcpy 5.1 الحقيقي (سوكيت فيديو + تحكم)؛
  `scrcpy-server` الرسمي مرفق في `vendor/`. شاشة حية بلمس/لوحة مفاتيح
  بكامل معدل الإطارات.
- **تعدد الأجهزة** — قائمة موحدة (USB، Wi-Fi، تطبيقات الوكيل)، جلسة
  معزولة لكل جهاز، إجراءات جماعية.
- **الأمان** — رموز إقران لمرة واحدة، توكنات بنطاقات
  (viewer/operator/admin)، CORS، حدّ معدل، سجل تدقيق.
- **عن بُعد** — Relay Server بنفق صادر فقط؛ لا يُفتح أي منفذ وارد.
- **Console v3** (`dashboard/v3.html`) — ملف واحد: عربي/إنجليزي RTL،
  شاشة WebCodecs H.264 حية، تعمل من GitHub Pages ومن الشبكة.
- كل وظائف v2.1.0 تعمل كما هي: الوكيل يتضمّن محرك v2 كاملاً
  (65 مساراً) بعقود JSON متطابقة بايت-بايت.

التفاصيل الكاملة: `docs/V3_GUIDE.md`.

# 📱 Phone Control Hub — عربي

<div align="center">

**منصة متعددة اللغات للتحكم في هواتف Android**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Platforms](https://img.shields.io/badge/%D8%A8%D8%A7%D9%83-%D8%A7%D9%86%D8%AF-34d399.svg)](servers/)
[![PRO](https://img.shields.io/badge/PRO-%D8%A7%D9%84%D8%B4%D8%A7%D8%B4%D8%A9%20%D8%A7%D9%84%D8%AD%D9%8A%D8%A9-8b5cf6.svg)](pro/)
[![Tests](https://img.shields.io/badge/%D8%A7%D8%AE%D8%AA%D8%A8%D8%A7%D8%B1%D8%A7%D8%AA-54%20%D9%86%D8%A7%D8%AC%D8%AD%D8%A9-22d3ee.svg)](tests/run_tests.py)

**منصة واحدة. لغات متعددة. تحكم موحّد.**

[المميزات](#-المميزات) · [البداية السريعة](#-البداية-السريعة) · [نسخة PRO](#-phone-control-hub-pro) · [الـ-API](docs/API.md) · [English](README.md)

</div>

---

## 📌 نظرة عامة

**Phone Control Hub** مشروع مفتوح المصدر يوفّر منصة مركزية للتحكم في أجهزة Android وإدارتها عبر **ADB** (Android Debug Bridge)، مع تنفيذات خادم متعددة بنفس العقد الموحّد، ولوحة تحكم ويب عصرية.

> ⚠️ **تنويه:** المشروع مخصص لإدارة أجهزة Android المملوكة لك أو المصرّح لك بإدارتها فقط — لأغراض التطوير والاختبار والتعليم.

---

## ✨ المميزات

- 📱 **إدارة كاملة للجهاز** عبر ADB — الأجهزة، الأوامر النصية (Shell)، النقر، السحب، الأزرار، كتابة النصوص، لقطات الشاشة، إدارة التطبيقات، ومعلومات الجهاز.
- 🌐 **لوحة تحكم ويب** بواجهة داكنة أنيقة (Glassmorphism) تدعم **العربية والإنجليزية** مع قائمة أجهزة حيّة وأزرار تحكم فورية.
- 🔌 **18 تنفيذًا خلفيًا** بنفس الـ REST API الموحّد — Python و JavaScript و TypeScript و PHP و Ruby و Java و Kotlin و C# و Go و Dart وغيرها.
- 🖥️ **محرك v2** ([`pro/`](pro/)) — خادم مركزي يضيف شاشة حية تفاعلية (مرآة عبر ADB فقط)، اتصالاً تلقائياً سلكياً ولاسلكياً، تنسيق عدة أجهزة، أتمتة جماعية، مدير ملفات، وأحداث WebSocket لحظية، مع لوحة تحكم عربية من 10 أقسام.
- 🛠️ **Core API** للغات منخفضة المستوى (C, C++, Rust, Swift, R, MATLAB, Assembly) — أدوات تحكم قابلة للتنفيذ وموثّقة بالكامل.
- 🧪 **54 فحصًا آليًا** — حماية regression للنسخة الأولى + اختبارات محرك PRO (`tests/run_tests.py`) مربوطة بـ CI.
- 🔄 **معمارية معيارية قابلة للتوسّع** — استجابات JSON موحّدة تجعل كل خادم بديلًا مباشرًا للآخر.
- 📚 **توثيق شامل** — مراجع REST API (v1 + PRO)، أدلة تثبيت، خطة تطور بحالة صادقة، سياسة أمان، ودليل مساهمة.
- 🔐 **أمان أولًا** — مصادقة بالتوكن، تحديد معدل الطلبات، قائمة CORS، عنوان ربط اختياري، وقائمة تحقق موثّقة لتأمين النشر.

## 🧰 اللغات المدعومة

| # | اللغة | المجلد | الملف الرئيسي | مستوى الـ API |
|---|---|---|---|---|
| 1 | Python | `servers/python/` | `server.py` | REST API كامل |
| 2 | JavaScript | `servers/node/` | `server.js` | REST API كامل |
| 3 | TypeScript | `servers/typescript/` | `server.ts` | REST API كامل |
| 4 | PHP | `servers/php/` | `router.php` | REST API كامل |
| 5 | Ruby | `servers/ruby/` | `server.rb` | REST API كامل |
| 6 | Java | `servers/java/` | `Server.java` | REST API كامل |
| 7 | Kotlin | `servers/kotlin/` | `server.kt` | REST API كامل |
| 8 | C# | `servers/csharp/` | `Program.cs` | REST API كامل |
| 9 | Go | `servers/go/` | `server.go` | REST API كامل |
| 10 | Dart | `servers/dart/` | `server.dart` | REST API كامل |
| 11 | Rust | `servers/rust/` | `server.rs` | Core API (سطر أوامر) |
| 12 | C | `servers/c/` | `server.c` | Core API (سطر أوامر) |
| 13 | C++ | `servers/cpp/` | `server.cpp` | Core API (سطر أوامر) |
| 14 | Swift | `servers/swift/` | `server.swift` | Core API (سطر أوامر) |
| 15 | R | `servers/r/` | `control.R` | Core API (سطر أوامر) |
| 16 | MATLAB | `servers/matlab/` | `adb_control.m` | Core API (سطر أوامر) |
| 17 | SQL | `servers/sql/` | `schema.sql` | مخطط تدقيق |
| 18 | Assembly | `servers/asm/` | `adbasm.asm` | Core API (مرجعي) |

> **REST API كامل** = جميع نقاط النهاية الـ 16 الموثّقة في [docs/API.md](docs/API.md).
> **Core API** = نفس الأوامر كأداة قابلة للتنفيذ: `devices`, `shell`, `tap`, `swipe`, `key`, `text`, `screenshot`, `apps`, `info`.

## 📂 هيكل المشروع

```text
📱 phone-control-hub/
├── 📂 .github
│   ├── 📂 ISSUE_TEMPLATE
│   │   ├── 📖 bug_report.md
│   │   └── 📖 feature_request.md
│   ├── 📂 workflows
│   │   └── ⚙️ ci.yml
│   └── 📖 PULL_REQUEST_TEMPLATE.md
├── 📂 agent
│   └── 🌐 agent.html
├── 📂 agent-apk
│   └── 📂 app
│       └── 📂 src
│           └── 📂 main
│               ├── 📂 java
│               │   └── 📂 com
│               │       └── 📂 alostoura
│               │           └── 📂 phonecontrolhub
│               │               ├── ☕ AgentService.java
│               │               └── ☕ MainActivity.java
│               ├── 📂 res
│               │   ├── 📂 drawable
│               │   │   └── 📄 icon_fg.xml
│               │   ├── 📂 layout
│               │   │   └── 📄 main.xml
│               │   ├── 📂 mipmap-anydpi-v26
│               │   │   └── 📄 ic_launcher.xml
│               │   ├── 📂 mipmap-hdpi
│               │   │   ├── 🖼️ ic_launcher.png
│               │   │   └── 🖼️ ic_launcher_round.png
│               │   ├── 📂 mipmap-mdpi
│               │   │   ├── 🖼️ ic_launcher.png
│               │   │   └── 🖼️ ic_launcher_round.png
│               │   ├── 📂 mipmap-xhdpi
│               │   │   ├── 🖼️ ic_launcher.png
│               │   │   └── 🖼️ ic_launcher_round.png
│               │   ├── 📂 mipmap-xxhdpi
│               │   │   ├── 🖼️ ic_launcher.png
│               │   │   └── 🖼️ ic_launcher_round.png
│               │   ├── 📂 mipmap-xxxhdpi
│               │   │   ├── 🖼️ ic_launcher.png
│               │   │   └── 🖼️ ic_launcher_round.png
│               │   ├── 📂 values
│               │   │   ├── 📄 colors.xml
│               │   │   ├── 📄 strings.xml
│               │   │   └── 📄 styles.xml
│               │   ├── 📂 xml
│               │   │   ├── 📄 agent_service_config.xml
│               │   │   └── 📄 network_security_config.xml
│               │   └── 📄 main.xml
│               └── 📄 AndroidManifest.xml
├── 📂 apk-source
│   ├── 📂 app
│   │   ├── 📂 src
│   │   │   └── 📂 main
│   │   │       ├── 📂 java
│   │   │       │   └── 📂 com
│   │   │       │       └── 📂 alostoura
│   │   │       │           └── 📂 phonecontrolhub
│   │   │       │               └── ☕ MainActivity.java
│   │   │       ├── 📂 res
│   │   │       │   ├── 📂 drawable
│   │   │       │   │   └── 📄 icon_fg.xml
│   │   │       │   ├── 📂 layout
│   │   │       │   │   └── 📄 main.xml
│   │   │       │   ├── 📂 mipmap-anydpi-v26
│   │   │       │   │   └── 📄 ic_launcher.xml
│   │   │       │   ├── 📂 mipmap-hdpi
│   │   │       │   │   ├── 🖼️ ic_launcher.png
│   │   │       │   │   └── 🖼️ ic_launcher_round.png
│   │   │       │   ├── 📂 mipmap-mdpi
│   │   │       │   │   ├── 🖼️ ic_launcher.png
│   │   │       │   │   └── 🖼️ ic_launcher_round.png
│   │   │       │   ├── 📂 mipmap-xhdpi
│   │   │       │   │   ├── 🖼️ ic_launcher.png
│   │   │       │   │   └── 🖼️ ic_launcher_round.png
│   │   │       │   ├── 📂 mipmap-xxhdpi
│   │   │       │   │   ├── 🖼️ ic_launcher.png
│   │   │       │   │   └── 🖼️ ic_launcher_round.png
│   │   │       │   ├── 📂 mipmap-xxxhdpi
│   │   │       │   │   ├── 🖼️ ic_launcher.png
│   │   │       │   │   └── 🖼️ ic_launcher_round.png
│   │   │       │   ├── 📂 values
│   │   │       │   │   ├── 📄 colors.xml
│   │   │       │   │   ├── 📄 strings.xml
│   │   │       │   │   └── 📄 styles.xml
│   │   │       │   └── 📂 xml
│   │   │       │       └── 📄 network_security_config.xml
│   │   │       └── 📄 AndroidManifest.xml
│   │   └── 📄 build.gradle
│   ├── 📂 gradle
│   ├── 📄 build.gradle
│   ├── 📄 gradle.properties
│   └── 📄 settings.gradle
├── 📂 assets
│   └── ⚙️ qr.js
├── 📂 dashboard
│   └── 🌐 dashboard.html
├── 📂 dist
│   ├── 📄 PhoneControlHub.apk
│   ├── 📄 PhoneControlHubAgent.apk
│   └── 📄 release.keystore
├── 📂 docs
│   ├── 📂 screenshots
│   ├── 📖 ANDROID_APP.md
│   ├── 📖 API.md
│   ├── 📖 ARCHITECTURE.md
│   ├── 📖 PRO_API.md
│   ├── 📖 PRO_ROADMAP.md
│   ├── 📖 SETUP.ar.md
│   └── 📖 SETUP.md
├── 📂 pro
│   ├── 📂 __pycache__
│   │   └── 📄 server.cpython-312.pyc
│   ├── 📂 dashboard
│   │   └── 🌐 dashboard-pro.html
│   ├── 📂 engine
│   │   ├── 🐍 __init__.py
│   │   ├── 🐍 agent_hub.py
│   │   ├── 🐍 autoconnect.py
│   │   ├── 🐍 device_registry.py
│   │   ├── 🐍 events.py
│   │   ├── 🐍 mirror_engine.py
│   │   ├── 🐍 orchestrator.py
│   │   ├── 🐍 stream_gateway.py
│   │   └── 🐍 websocket.py
│   ├── 📖 README.md
│   └── 🐍 server.py
├── 📂 release
│   ├── 📄 PhoneControlHubAgent-v2.1.0.apk    ← 📱 APK يثبت على الهاتف
│   └── 📄 PhoneControlHub-v2.1.0.apk         ← 📱 APK يثبت على الهاتف
├── 📂 servers
│   ├── 📂 asm
│   │   ├── ⚡ adbasm.asm
│   │   └── 📖 README.md
│   ├── 📂 c
│   │   ├── 📖 README.md
│   │   └── 🔵 server.c
│   ├── 📂 cpp
│   │   ├── 📖 README.md
│   │   └── 🔷 server.cpp
│   ├── 📂 csharp
│   │   ├── 🟦 Program.cs
│   │   └── 📖 README.md
│   ├── 📂 dart
│   │   ├── 📖 README.md
│   │   └── 🎯 server.dart
│   ├── 📂 go
│   │   ├── 📖 README.md
│   │   └── 🐹 server.go
│   ├── 📂 java
│   │   ├── 📖 README.md
│   │   └── ☕ Server.java
│   ├── 📂 kotlin
│   │   ├── 📖 README.md
│   │   └── 🟣 server.kt
│   ├── 📂 matlab
│   │   ├── 🧮 adb_control.m
│   │   └── 📖 README.md
│   ├── 📂 node
│   │   ├── 📖 README.md
│   │   └── ⚙️ server.js
│   ├── 📂 php
│   │   ├── 📖 README.md
│   │   └── 🐘 router.php
│   ├── 📂 python
│   │   ├── 📖 README.md
│   │   └── 🐍 server.py
│   ├── 📂 r
│   │   ├── 📊 control.R
│   │   └── 📖 README.md
│   ├── 📂 ruby
│   │   ├── 📖 README.md
│   │   └── 💎 server.rb
│   ├── 📂 rust
│   │   ├── 📄 Cargo.toml
│   │   ├── 📖 README.md
│   │   └── 🦀 server.rs
│   ├── 📂 sql
│   │   ├── 📖 README.md
│   │   └── 🗄️ schema.sql
│   ├── 📂 swift
│   │   ├── 📖 README.md
│   │   └── 🍎 server.swift
│   └── 📂 typescript
│       ├── 📖 README.md
│       └── 🔷 server.ts
├── 📂 tests
│   └── 🐍 run_tests.py
├── 📂 tools
│   ├── 📄 build_agent_apk.sh
│   └── 📄 build_apk.sh
├── 📄 .gitignore
├── 📖 CODE_OF_CONDUCT.md
├── 📖 CONTRIBUTING.md
├── 🌐 html2apk.html              ← 📱 HTML→APK صفحة انشاء التطبيق
├── 🌐 index.html                 ← 🏠 admin page: لوحة التحكم
├── 📄 LICENSE
├── 📖 README.ar.md
├── 📖 README.md
└── 📖 SECURITY.md
```

## ⚙️ المتطلبات

- Windows أو Linux أو macOS.
- **ADB** — من [Android SDK Platform Tools](https://developer.android.com/tools/releases/platform-tools).
- تفعيل **تصحيح USB** على جهاز Android.
- بيئة تشغيل اللغة التي تختارها (مثل Python 3.8+).
- اتصال USB أو اتصال ADB شبكي (`adb connect <ip>:<port>`).

## 🚀 البداية السريعة

### 1. استنساخ المشروع

```bash
git clone https://github.com/Alostoura-Official/phone-control-hub.git
cd phone-control-hub
```

### 2. تثبيت ADB

حمّل Android SDK Platform Tools وأضف `adb` إلى متغير `PATH`.

للتحقق:

```bash
adb version
```

### 3. توصيل الجهاز

فعّل **تصحيح USB** (الإعدادات ← خيارات المطوّرين)، وصّل الجهاز، واقبل رسالة التفويض على الشاشة.

```bash
adb devices
```

### 4. تشغيل خادم

الأسهل — Python (بدون أي مكتبات خارجية):

```bash
python servers/python/server.py --port 8080 --token mysecret
```

Node.js:

```bash
node servers/node/server.js --port 8080 --token mysecret
```

كل الخوادم الكاملة تقبل نفس المعاملات: `--port` و `--host`/`--bind` و `--token`.

### 5. فتح لوحة التحكم

افتح `dashboard/dashboard.html` في أي متصفح حديث:

1. أدخل عنوان الخادم (مثل `http://localhost:8080`).
2. أدخل التوكن الذي شغّلت به الخادم.
3. اضغط **اتصال** — ستظهر قائمة الأجهزة تلقائيًا.

> **ملاحظة:** لوحة التحكم تحتاج خادمًا يعمل بنقاط النهاية المتوافقة. ملف HTML وحده لا يوفّر وظائف التحكم.

## 🖥️ محرك Phone Control Hub v2

محرك v2 هو **الخادم المركزي** بمحرك شاشة حية مدمج خاص به — كل ما سبق يبقى يعمل، وتُضاف:

- 📺 **شاشة حية تفاعلية** — مرآة عبر ADB فقط لكل جهاز (حلقات `screenrecord` بترميز H.264 أو `screencap` بصور PNG): انقر واسحب واضغط مطولاً واكتب **مباشرة على الشاشة المعكوسة**. وضع H.264 يُفك عبر WebCodecs (كروم/إيدج)، ووضع PNG يعمل في كل المتصفحات.
- 📶 **اتصال تلقائي سلكي ولاسلكي** — أجهزة USB تُلتقط فورًا، والأجهزة اللاسلكية المقترنة **تعود للاتصال تلقائيًا على نفس الشبكة** (مُراقب `adb connect` + مسح الشبكة المحلية). اقتران لمرة واحدة من اللوحة (`adb pair` برمز الأرقام الستة) أو تحويل جهاز USB إلى لاسلكي بزر واحد.
- 🗄️ **عرض متعدد الأجهزة** — شبكة شاشات **حية** مصغّرة، واحدة لكل جهاز؛ انقر خلية للتحكم بجهازها.
- 🎥 **تسجيل الجلسات** — تسجيل MP4 على الخادم لشاشة أي جهاز.
- 📁 **مدير الملفات** — تصفح وإنشاء مجلدات وإعادة تسمية وحذف ورفع وتنزيل (مسارات مُتحقَّقة).
- ⚡ **مركز الأوامر والأتمتة** — أوامر ADB فورية وسيناريوهات متسلسلة (`فتح تطبيق ← انتظار ← لقطة`) تُنفَّذ على الأجهزة المحددة بالتوازي، بنتائج مستقلة لكل جهاز.
- 📡 **أحداث لحظية** — WebSocket ‎`/ws` يُحدّث اللوحة في الوقت الحقيقي، و`/ws/input` يعيد إدخال المتصفح إلى الأجهزة.
- 🧪 **مختبرَة** — 88 فحصًا آليًا تشمل حماية كاملة للـ API القديمة وبناء APK فعليًا.

```bash
# المتطلبات: python 3.10+ و adb على PATH فقط — الشاشة الحية تعمل عبر ADB مباشرة بلا أدوات إضافية
python pro/server.py --port 8080 --token mysecret --max-sessions 8
```

ثم افتح **[index.html](index.html)** (صفحة الإدارة) أو
`pro/dashboard/dashboard-pro.html` (اللوحة الكاملة؛ عربي RTL افتراضيًا مع
دعم الإنجليزية). المرجع الكامل: [docs/PRO_API.md](docs/PRO_API.md) — وحالة
التنفيذ لكل مرحلة: [docs/PRO_ROADMAP.md](docs/PRO_ROADMAP.md).

## 📱 تطبيق الأندرويد (HTML إلى APK)

حوّل واجهة الويب كاملة إلى **APK موقّع مستقل**:

```bash
# أمر واحد — يضمّن الواجهة، يبني بـ aapt2+d8، ويوقّع بـ apksigner
bash tools/build_apk.sh dist/PhoneControlHub.apk
adb install -r dist/PhoneControlHub.apk
```

أو استخدم الباني المرئي **[html2apk.html](html2apk.html)** (اسم التطبيق،
معرّف الحزمة، الإصدار، الخادم الافتراضي) الذي يشغّل نفس المسار عبر
`POST /api/apk/build`. القالب في [`apk-source/`](apk-source/) — غلاف WebView
بلا أي تبعيات (APK بحجم 72 كيلوبايت). يتطلب Android build-tools 34+ و JDK
على جهاز البناء؛ ونقطة `GET /api/apk/env` تفحص الناقص.

> **بصدق:** فك ترميز H.264 في كروم/إيدج فقط (WebCodecs) — نقل PNG يغطي بقية
> المتصفحات؛ تمرير الصوت غير مفعّل؛ والتحقق على أجهزة حقيقية ما يزال
> معلقًا — كل ذلك متتبَّع بشفافية في الخطة.

## 🔐 الأمان

- لا تعرض نقطة ADB مفتوحة على الإنترنت عامة أبدًا.
- شغّل الخادم دائمًا بـ `--token` ولا تضع التوكن في المستودع.
- اربط الخادم على `127.0.0.1` (الافتراضي) إلا إذا كنت تحتاج وصول الشبكة المحلية.
- استخدم HTTPS (عبر Proxy عكسي) عند الوصول عن بُعد.
- التفاصيل الكاملة في [SECURITY.md](SECURITY.md).

## 🛣️ خطة التطوير

- [x] تنفيذات الخوادم (18 لغة).
- [x] REST API موحّد.
- [x] ربط لوحة التحكم بالخوادم.
- [x] مصادقة بالتوكن.
- [x] سير عمل CI + 54 فحصًا آليًا.
- [x] v2: المحرك المركزي والشاشة الحية التفاعلية وتنسيق عدة أجهزة.
- [x] v2: الاتصال اللاسلكي التلقائي والتسجيل وإدارة الملفات والأتمتة الجماعية والأحداث اللحظية.
- [x] v2: صفحة الإدارة (index.html) + باني HTML→APK مع APK موقّع فعلي.
- [ ] v2: جولة تحقق على أجهزة حقيقية (USB + Wi-Fi).
- [ ] v2: تمرير الصوت.
- [ ] v2: تقييم نقل WebRTC.

الحالة المفصلة لكل مرحلة: [docs/PRO_ROADMAP.md](docs/PRO_ROADMAP.md).

## 🤝 المساهمة

المساهمات مرحّب بها! اقرأ [CONTRIBUTING.md](CONTRIBUTING.md):

1. اعمل Fork للمستودع.
2. أنشئ فرعًا جديدًا.
3. نفّذ تعديلاتك مع الالتزام بعقد الـ API الموحّد.
4. اختبر تنفيذك.
5. أرسل Pull Request.

## ⚠️ إخلاء المسؤولية

هذا المشروع مخصص **لإدارة أجهزة Android بشكل مشروع** — للتطوير والاختبار والأغراض التعليمية.

تحكّم فقط في الأجهزة **المملوكة لك** أو التي لديك **تصريح صريح** بإدارتها. المؤلفون غير مسؤولين عن أي سوء استخدام.

## 📄 الترخيص

مشروع مرخّص بترخيص **MIT** — راجع ملف [LICENSE](LICENSE).

---

<div align="center">

**تم التطوير ❤️ لخدمة مطوري Android ومحبي التقنية.**

### 📱 Phone Control Hub — منصة واحدة. لغات متعددة. تحكم موحّد.

</div>

## 🆕 الإصدار 2.1.0 — وضع الشبكة المحلية + التحكم بدون خيارات المطورين

### وضع LAN (بدون قيود HTTPS)
الخادم يقدّم اللوحة بنفسه على `http://<عنوان-الخادم>:8080` — افتحه من أي هاتف أو كمبيوتر على نفس الشبكة، بدون أي خلط HTTPS. عند التشغيل يطبع الخادم عناوين LAN مباشرة في الطرفية، ولوحة PRO تعرض رمز QR يمكن مسحه من أي هاتف للاتصال الفوري. الصفحات المتاحة من الخادم: `/` (الإدارة) · `/dashboard` (اللوحة الأساسية) · `/pro/dashboard` (اللوحة الاحترافية) · `/agent` (وكيل الهاتف) · `/html2apk` (بناء APK).

### التحكم بدون خيارات المطورين (وضع الوكيل)
ثبّت `PhoneControlHubAgent.apk` على الهاتف المستهدف ← افتحه ← أدخل عنوان الخادم ← فعّل صلاحية الوصول (الإعدادات ← الوصول ← Phone Control Hub Agent). يظهر الهاتف فوراً في لوحة التحكم بشعار 🤖 مع تحكم كامل: نقر، سحب، كتابة، أزرار (الرئيسية/الرجاع/المتعدد)، تشغيل التطبيقات، لقطات الشاشة (أندرويد 11+) — كل ذلك عبر AccessibilityService بدون تصحيح USB وبدون خيارات المطورين.

### نقاط النهاية الجديدة (v2.1)
| Method | Endpoint | الوصف |
|---|---|---|
| GET | `/api/lan` | عناوين الخادم على الشبكة (local/lan/phones) |
| POST | `/api/agent/register` | تسجيل وكيل جديد |
| POST | `/api/agent/heartbeat` | نبضة قلب + استلام الأوامر المعلقة |
| POST | `/api/agent/command` | إرسال أمر لوكيل (انتظار النتيجة) |
| GET | `/api/agent/list` | قائمة الوكلاء المتصلين |
| POST | `/api/agent/unregister` | إلغاء تسجيل وكيل |
| WS | `/ws/agent` | قناة الوكيل (أوامر + نتائج) |

### بناء تطبيق الوكيل
```bash
BT_DIR=<build-tools> PLATFORM=<android.jar> bash tools/build_agent_apk.sh
# الناتج: dist/PhoneControlHubAgent.apk (موقّع وجاهز)
```

> مولّد QR (assets/qr.js) كُتب من الصفر بدون أي مكتبات خارجية، ومطابق 100% للمكتبة المرجعية (54/54 حالة اختبار + تحقق zbar).
