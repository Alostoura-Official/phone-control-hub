# 📱 Phone Control Hub — عربي

<div align="center">

**منصة متعددة اللغات للتحكم في هواتف Android**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Platforms](https://img.shields.io/badge/%D8%A8%D8%A7%D9%83-%D8%A7%D9%86%D8%AF-34d399.svg)](servers/)
[![Dashboard](https://img.shields.io/badge/%D8%AF%D8%A7%D8%B4%D8%A8%D9%88%D8%B1%D8%AF-8b5cf6.svg)](dashboard/dashboard.html)

**منصة واحدة. لغات متعددة. تحكم موحّد.**

[المميزات](#-المميزات) · [البداية السريعة](#-البداية-السريعة) · [الـ-API](docs/API.md) · [اللغة العربيه](README.ar.md)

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
- 🛠️ **Core API** للغات منخفضة المستوى (C, C++, Rust, Swift, R, MATLAB, Assembly) — أدوات تحكم قابلة للتنفيذ وموثّقة بالكامل.
- 🔄 **معمارية معيارية قابلة للتوسّع** — استجابات JSON موحّدة تجعل كل خادم بديلًا مباشرًا للآخر.
- 📚 **توثيق شامل** — مرجع REST API كامل، أدلة تثبيت بالعربية والإنجليزية، سياسة أمان، ودليل مساهمة.
- 🔐 **أمان أولًا** — مصادقة بالتوكن، عنوان ربط اختياري، وقائمة تحقق موثّقة لتأمين النشر.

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
phone-control-hub/
│
├── README.md / README.ar.md  ← التوثيق (إنجليزي / عربي)
├── LICENSE                    ← ترخيص MIT
│
├── dashboard/
│   └── dashboard.html         ← لوحة التحكم (عربي/إنجليزي)
│
├── servers/                   ← 18 تنفيذًا خلفيًا
│
├── docs/
│   ├── API.md                 ← مرجع REST API الموحّد
│   ├── SETUP.md / SETUP.ar.md ← أدلة التثبيت
│   └── ARCHITECTURE.md        ← نظرة معمارية
│
└── .github/                   ← CI + قوالب Issues و PR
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
- [x] سير عمل CI للتحقق.
- [ ] مراقبة حالة الأجهزة لحظيًا.
- [ ] إدارة الملفات (سحب/رفع).
- [ ] بث مباشر للشاشة.
- [ ] إجراءات جماعية لعدة أجهزة.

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
