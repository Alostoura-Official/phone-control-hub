# 🛠️ دليل التثبيت — Phone Control Hub (عربي)

هذا الدليل يأخذك من الصفر إلى تشغيل المنصة كاملة على جهازك.

---

## ١. تثبيت ADB

### ويندوز

1. حمّل **Platform Tools** من <https://developer.android.com/tools/releases/platform-tools>.
2. فك الضغط في مسار مثل `C:\platform-tools`.
3. أضفه إلى متغير `PATH` (متغيرات البيئة ← Path ← New).
4. تحقق:

```bat
adb version
```

### لينكس (Debian/Ubuntu)

```bash
sudo apt update && sudo apt install adb
adb version
```

### ماك

```bash
brew install android-platform-tools
adb version
```

> في لينكس قد تحتاج قواعد udev لمعرّف الشركة المصنّعة، أو تشغيل adb كمستخدم ضمن مجموعة `plugdev`.

---

## ٢. تجهيز جهاز Android

1. افتح **الإعدادات ← حول الهاتف** واضغط **رقم الإصدار** 7 مرات ← ستُفتح خيارات المطوّرين.
2. افتح **الإعدادات ← النظام ← خيارات المطوّرين**.
3. فعّل **تصحيح USB**.
4. صّل الجهاز عبر USB واقبل رسالة **"السماح بتصحيح USB؟"**.

تحقق:

```bash
adb devices
# المفروض يظهر:  <serial>   device
```

إذا ظهر `unauthorized` أعد قبول الرسالة على الهاتف. للاتصال اللاسلكي: **خيارات المطوّرين ← تصحيح لاسلكي ← إقران/اتصال** ثم `adb connect <ip>:<port>`.

---

## ٣. تشغيل الخادم

اختر أي تنفيذ من مجلد `servers/`. الخيارات السريعة:

| اللغة | الأمر |
|---|---|
| Python | `python servers/python/server.py --port 8080 --token mysecret` |
| Node.js | `node servers/node/server.js --port 8080 --token mysecret` |
| PHP | `php -S 127.0.0.1:8080 servers/php/router.php` |
| Ruby | `ruby servers/ruby/server.rb --port 8080 --token mysecret` |
| Go | `go run servers/go/server.go --port 8080 --token mysecret` |

تحقق:

```bash
curl http://localhost:8080/api/health
# {"status":"ok","uptime":1.2,"version":"1.0.0"}
```

خطوات البناء الخاصة بكل لغة (Java, Kotlin, C#, Rust, …) موجودة في ملف `README.md` داخل كل مجلد خادم.

---

## ٤. فتح لوحة التحكم

افتح `dashboard/dashboard.html` في متصفح حديث (بدون أي خادم — ملف ثابت واحد).

1. **عنوان الخادم** ← `http://localhost:8080`
2. **التوكن** ← التوكن الذي شغّلت به الخادم
3. اضغط **اتصال ⚡**

ستجد جهازك في القائمة الجانبية. اختره واستخدم التبويبات (Shell، اللمس، النص والأزرار، التطبيقات، الشاشة، المعلومات).

> **ملاحظة CORS:** كل الخوادم المرفقة ترسل `Access-Control-Allow-Origin: *`، لذا تستطيع اللوحة الثابتة التحدث مع خادم على منشأ آخر. إذا أضفت Proxy عكسيًا حافظ على هذه الترويسة.

---

## ٥. خوادم Core API (سطر الأوامر)

التنفيذات منخفضة المستوى أدوات/سكربتات قابلة للتنفيذ، وليست خوادم HTTP:

```bash
# Rust
cd servers/rust && cargo build --release
./target/release/adbctl devices

# C
gcc server.c -o adbctl && ./adbctl devices

# C++
g++ -std=c++17 server.cpp -o adbctl && ./adbctl tap emulator-5554 540 1200

# Swift
swiftc server.swift -o adbctl && ./adbctl info -s emulator-5554

# R
Rscript control.R devices

# MATLAB
run('servers/matlab/adb_control.m')   % ثم: adb_control('devices')
```

قائمة الأوامر الكاملة: [API.md](API.md#core-api-cli-backends).

---

## ٦. حل المشكلات الشائعة

| المشكلة | الحل |
|---|---|
| `adb: command not found` | ADB ليس في PATH — أعد الخطوة ١ |
| الجهاز يظهر `unauthorized` | أعد قبول رسالة التصحيح؛ ثم `adb kill-server && adb start-server` |
| الجهاز يظهر `offline` | أعد توصيل الكابل؛ جرّب منفذ/كابل USB آخر |
| اللوحة تعرض "غير متصل" | الخادم لا يعمل، أو العنوان/المنفذ خطأ |
| استجابات `401` | عدم تطابق التوكن — راجع `--token` |
| لقطة شاشة فارغة | المحتوى محمي (DRM) أو الجهاز غير مصرّح |
| أخطاء CORS في المتصفح | أنت خلف Proxy يحذف الترويسة — أعِد إضافتها |
