# 📡 Phone Control Hub — Unified REST API

> **العربية بالأسفل** — Arabic version below.

All backends implementing the **Full REST API** expose the exact same JSON contract on `--port` (default `8080`), bound to `127.0.0.1` by default.

**Common rules:**

- Every response is JSON (except errors may still be JSON) with the appropriate HTTP status.
- Authentication: if the server was started with `--token`, every request must send `Authorization: Bearer <token>`. Missing/invalid token → `401`.
- Unknown route → `404 {"error": "not_found"}`.
- Invalid body → `400 {"error": "invalid_request", "detail": "..."}`.
- ADB failure on the device → `500 {"error": "adb_error", "output": "..."}`.
- The serial in the path is URL-encoded automatically by clients.

---

## Endpoints

### 1. `GET /api/health`

Server liveness.

```json
{ "status": "ok", "uptime": 42.5, "version": "1.0.0" }
```

`uptime` = seconds since server start.

---

### 2. `GET /api/devices`

List ADB-visible devices (equivalent to `adb devices -l`).

```json
{
  "devices": [
    { "serial": "emulator-5554", "state": "device" },
    { "serial": "ABC123XYZ",     "state": "unauthorized" }
  ],
  "count": 2
}
```

`state` is one of: `device`, `offline`, `unauthorized`, `recovery`, `sideload`, `connecting`, `authorizing`, `unknown`.

---

### 3. `GET /api/device/:serial/info`

Device properties via `adb -s <serial> shell getprop`.

```json
{
  "serial": "emulator-5554",
  "info": {
    "ro.product.brand": "google",
    "ro.product.model": "Pixel 6",
    "ro.build.version.release": "14",
    "ro.build.version.sdk": "34"
  }
}
```

---

### 4. `POST /api/device/:serial/shell`

Run a shell command on the device.

Request body:

```json
{ "command": "dumpsys battery" }
```

Response:

```json
{ "success": true, "output": "Current Battery Service state: ..." }
```

> ⚠️ Servers must reject empty commands and may blacklist obviously dangerous payloads. This endpoint executes with ADB privileges — expose it only on trusted networks.

---

### 5. `POST /api/device/:serial/tap`

Tap the screen.

```json
{ "x": 540, "y": 1200 }
```

Response: `{ "success": true }`. Runs `input tap <x> <y>`.

---

### 6. `POST /api/device/:serial/swipe`

Swipe gesture.

```json
{ "x1": 540, "y1": 1500, "x2": 540, "y2": 500, "duration": 300 }
```

`duration` is optional (default `300` ms). Runs `input swipe x1 y1 x2 y2 [duration]`.

---

### 7. `POST /api/device/:serial/key`

Press a key code (Android `KeyEvent` codes).

```json
{ "keycode": 4 }
```

Response: `{ "success": true }`. Runs `input keyevent <keycode>`.
Common codes: `3` HOME, `4` BACK, `24/25` VOL±, `26` POWER, `66` ENTER, `82` MENU.

---

### 8. `POST /api/device/:serial/text`

Type text into the focused field. The text is URL-encoded before reaching `input text`:

```json
{ "text": "Hello World" }
```

Server runs: `input text 'Hello%20World'`. Response: `{ "success": true }`.

---

### 9. `GET /api/device/:serial/screenshot`

Capture the screen as PNG (`screencap -p`).

```json
{
  "success": true,
  "image_base64": "iVBORw0KGgoAAAANSUhEUgAA...",
  "size": 1024
}
```

`image_base64` = raw base64 of the PNG (no data-URI prefix; clients prepend `data:image/png;base64,`).

---

### 10. `GET /api/device/:serial/apps`

List installed packages (`pm list packages -f`).

```json
{
  "apps": [
    { "package": "com.android.settings", "apk_path": "/system/priv-app/Settings/Settings.apk" }
  ],
  "count": 137
}
```

---

### 11. `POST /api/device/:serial/app/start`

Launch an app by package (resolves the launcher activity with `monkey -p <pkg> -c android.intent.category.LAUNCHER 1`).

```json
{ "package": "com.android.settings" }
```

Response: `{ "success": true, "output": "Events injected: 1" }`.

---

### 12. `POST /api/device/:serial/app/stop`

Force-stop an app.

```json
{ "package": "com.android.settings" }
```

Runs `am force-stop <pkg>`. Response: `{ "success": true }`.

---

### 13. `POST /api/device/:serial/app/install`

Install an APK from a **server-side** path.

```json
{ "apk_path": "/tmp/app.apk" }
```

Runs `adb -s <serial> install -r <path>`. Response:

```json
{ "success": true, "output": "Success" }
```

> ⚠️ The path is validated by the server (must be absolute, no shell metacharacters). Never expose this on an untrusted network.

---

### 14. `POST /api/device/:serial/app/uninstall`

Uninstall a package.

```json
{ "package": "com.example.app" }
```

Runs `adb uninstall <pkg>`. Response: `{ "success": true, "output": "Success" }`.

---

### 15. `POST /api/device/:serial/battery`

Battery status (`dumpsys battery`, parsed).

```json
{
  "success": true,
  "battery": { "level": "87", "status": "2", "powered": "true" }
}
```

---

### 16. `POST /api/device/:serial/wifi`

Wi-Fi state.

```json
{ "success": true, "wifi": { "enabled": "true", "ssid": "MyNetwork" } }
```

Parsed from `settings get global wifi_on` and `dumpsys wifi | grep -m1 "mWifiInfo"` (best effort; fields may be empty on older Androids).

---

## Command-line flags (all full-API servers)

| Flag | Alias | Default | Description |
|---|---|---|---|
| `--port` | `-p` | `8080` | TCP port to listen on |
| `--host` / `--bind` | | `127.0.0.1` | Address to bind (use `0.0.0.0` only on trusted LANs) |
| `--token` | | *(none)* | Bearer token; if omitted the server runs **unauthenticated** |

## Core API (CLI backends)

Low-level backends (C, C++, Rust, Swift, R, MATLAB, ASM) implement the same operations as an executable/script instead of HTTP:

```text
adbctl devices
adbctl shell -s <serial> "<command>"
adbctl tap -s <serial> <x> <y>
adbctl swipe -s <serial> <x1> <y1> <x2> <y2> [ms]
adbctl key -s <serial> <keycode>
adbctl text -s <serial> "<text>"
adbctl screenshot -s <serial> <out.png>
adbctl apps -s <serial>
adbctl info -s <serial>
```

Exit code `0` = success, non-zero = ADB/device failure. JSON output on stdout mirrors the HTTP responses above where practical.

---
---

# 📡 مرجع الـ REST API الموحّد (عربي)

كل الخوادم التي تنفّذ **الـ REST API الكامل** توفّر نفس العقد بالضبط — نفس المسارات، نفس أسماء الحقول، نفس رموز الحالة.

**قواعد عامة:**

- كل الاستجابات JSON.
- **المصادقة:** إذا شُغّل الخادم بـ `--token`، كل طلب يجب أن يرسل ترويسة `Authorization: Bearer <token>`. بدونها أو بخطأ فيها → `401`.
- مسار غير معروف → `404`، وطلب غير صالح → `400`، وفشل ADB → `500`.
- الرقم التسلسلي (serial) في المسار يُرمَّز تلقائيًا من العميل.

## ملخص نقاط النهاية

| # | الطريقة | المسار | الوظيفة |
|---|---|---|---|
| 1 | GET | `/api/health` | حالة الخادم ومدة تشغيله |
| 2 | GET | `/api/devices` | قائمة الأجهزة المتصلة |
| 3 | GET | `/api/device/:serial/info` | خصائص الجهاز (getprop) |
| 4 | POST | `/api/device/:serial/shell` | تنفيذ أمر shell |
| 5 | POST | `/api/device/:serial/tap` | نقر على إحداثيات |
| 6 | POST | `/api/device/:serial/swipe` | إيماءة سحب |
| 7 | POST | `/api/device/:serial/key` | ضغط زر برمزه |
| 8 | POST | `/api/device/:serial/text` | كتابة نص |
| 9 | GET | `/api/device/:serial/screenshot` | لقطة شاشة PNG بـ base64 |
| 10 | GET | `/api/device/:serial/apps` | التطبيقات المثبتة |
| 11 | POST | `/api/device/:serial/app/start` | تشغيل تطبيق |
| 12 | POST | `/api/device/:serial/app/stop` | إيقاف تطبيق قسرًا |
| 13 | POST | `/api/device/:serial/app/install` | تثبيت APK |
| 14 | POST | `/api/device/:serial/app/uninstall` | إزالة تطبيق |
| 15 | POST | `/api/device/:serial/battery` | حالة البطارية |
| 16 | POST | `/api/device/:serial/wifi` | حالة الواي فاي |

## أمثلة سريعة

```bash
# فحص الصحة
curl http://localhost:8080/api/health

# قائمة الأجهزة (مع توكن)
curl -H "Authorization: Bearer mysecret" http://localhost:8080/api/devices

# نقر
curl -X POST -H "Authorization: Bearer mysecret" \
     -d '{"x":540,"y":1200}' \
     http://localhost:8080/api/device/emulator-5554/tap

# أمر shell
curl -X POST -H "Authorization: Bearer mysecret" \
     -d '{"command":"dumpsys battery"}' \
     http://localhost:8080/api/device/emulator-5554/shell
```

## معاملات سطر الأوامر (كل الخوادم الكاملة)

| المعامل | الافتراضي | الوصف |
|---|---|---|
| `--port` / `-p` | `8080` | منفذ الاستماع |
| `--host` / `--bind` | `127.0.0.1` | عنوان الربط (استخدم `0.0.0.0` على شبكة موثوقة فقط) |
| `--token` | *(لا يوجد)* | توكن الحماية — بدونه يعمل الخادم **بدون مصادقة** |

## Core API (الأدوات السطرية)

اللغات منخفضة المستوى (C, C++, Rust, Swift, R, MATLAB, ASM) تنفّذ نفس العمليات كأداة سطر أوامر: `devices`, `shell`, `tap`, `swipe`, `key`, `text`, `screenshot`, `apps`, `info` — رمز الخروج `0` يعني نجاحًا، وغير الصفر فشلًا.
