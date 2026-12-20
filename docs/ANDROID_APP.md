# 📱 Phone Control Hub — Android App Guide

> **العربية بالأسفل** — Arabic version below.

The whole platform UI ships as a **standalone signed Android app**: a
zero-dependency WebView shell that bundles the management pages and talks to
your control server over the local network.

## Build (one command)

```bash
bash tools/build_apk.sh dist/PhoneControlHub.apk
```

What it does, in order:

1. Bundles the web UI (`index.html`, `html2apk.html`, `dashboard/`,
   `pro/dashboard/`) into `assets/ui/`.
2. Compiles the template in [`apk-source/`](../apk-source/) — aapt2
   (resources) → javac (Java) → d8 (dex).
3. Aligns and signs with `apksigner` using a keystore auto-created at
   `dist/release.keystore` (password `phone-control-hub` — change it for
   production releases via `KS_PASS=`).

**Requirements on the build machine:** Android build-tools 34+ (35+
recommended), a platform `android.jar`, and a JDK (17+). No Gradle, no
network access, no external dependencies.

Environment variables the script understands:

| Variable | Meaning |
|---|---|
| `BT_DIR` | build-tools directory (contains aapt2/d8/apksigner/zipalign) |
| `PLATFORM` | path to `android.jar` (default: auto-detect) |
| `KEYSTORE` | keystore path (default `dist/release.keystore`, created if missing) |
| `KS_PASS` | keystore password (default `phone-control-hub`) |

## Install

```bash
adb install -r dist/PhoneControlHub.apk
```

Or copy the APK to the device and install it manually (allow installs from
unknown sources). Android 7.0+ (API 24) is the minimum.

## Build from the browser (html2apk)

Open **[html2apk.html](../html2apk.html)**, fill in the app name, package
id, version and default server URL, then press **ابنِ التطبيق الآن**. The
page calls:

- `GET /api/apk/env` — checks the build tools,
- `POST /api/apk/build` — runs the same script with your parameters,
- `GET /api/apk/download` — downloads the finished APK.

## Inside the app

- The bundled UI opens instantly (no internet needed to render).
- Point it at your server: `http://<server-ip>:8080` + token.
- LAN HTTP addresses load inside the app; other links open in the browser.
- The Back button navigates the UI instead of exiting.
- Screen stays on while you control devices.

## Customize the template

Edit [`apk-source/`](../apk-source/):

- `app/src/main/AndroidManifest.xml` — permissions, label, version.
- `app/src/main/java/.../MainActivity.java` — the WebView shell.
- `app/src/main/res/` — icons, strings, theme.

The Gradle files (`build.gradle`) are included for users who prefer the
standard Android workflow — the offline script mirrors their settings.

---

# 📱 دليل تطبيق الأندرويد (عربي)

تُشحن واجهة المنصة كاملة كـ **تطبيق أندرويد مستقل موقّع**: غلاف WebView
بلا أي تبعيات يضمّن صفحات الإدارة ويتصل بخادم التحكم عبر الشبكة المحلية.

## البناء (أمر واحد)

```bash
bash tools/build_apk.sh dist/PhoneControlHub.apk
```

الخطوات بالترتيب: ضمّن واجهة الويب في `assets/ui/`، ترجمة القالب في
[`apk-source/`](../apk-source/) عبر aapt2 ثم javac ثم d8، ثم محاذاة وتوقيع
بـ apksigner بمخزن مفاتيح يُنشأ تلقائيًا في `dist/release.keystore`
(كلمة المرور `phone-control-hub` — غيّرها للإصدارات الرسمية عبر `KS_PASS=`).

**متطلبات جهاز البناء:** Android build-tools 34+ (يُفضّل 35+)، وملف
`android.jar`، و JDK (17+). بلا Gradle وبلا اتصال بالإنترنت وبلا تبعيات
خارجية.

المتغيرات المدعومة: `BT_DIR` (مجلد أدوات البناء)، `PLATFORM` (مسار
android.jar)، `KEYSTORE` (مسار مخزن المفاتيح)، `KS_PASS` (كلمة المرور).

## التثبيت

```bash
adb install -r dist/PhoneControlHub.apk
```

أو انسخ الـ APK إلى الجهاز وثبّته يدويًا (مع السماح بالمصادر غير
المعروفة). الحد الأدنى أندرويد 7.0 (API 24).

## البناء من المتصفح

افتح **[html2apk.html](../html2apk.html)** واملأ اسم التطبيق ومعرّف الحزمة
والإصدار وعنوان الخادم ثم اضغط **ابنِ التطبيق الآن** — تستدعي الصفحة
`GET /api/apk/env` ثم `POST /api/apk/build` ثم `GET /api/apk/download`.

## داخل التطبيق

- الواجهة المضمّنة تفتح فورًا (بلا إنترنت للعرض).
- وجّهه إلى خادمك: `http://<ip-الخادم>:8080` مع التوكن.
- عناوين HTTP الشبكة المحلية تُحمَّل داخل التطبيق؛ الروابط الأخرى تفتح في المتصفح.
- زر الرجوع يتنقل داخل الواجهة بدل الخروج.
- تبقى الشاشة مضاءة أثناء التحكم.

## تخصيص القالب

عدّل [`apk-source/`](../apk-source/): `AndroidManifest.xml` للأذونات
والاسم والإصدار، و`MainActivity.java` لغلاف WebView، و`res/` للأيقونات
والنصوص والسمة. ملفات Gradle موجودة لمن يفضّل سير العمل القياسي،
والسكربت يعكس نفس إعداداتها.
