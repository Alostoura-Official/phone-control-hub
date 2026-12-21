# Phone Control Hub v3.0.0 — دليل التثبيت والاتصال والأمان

> هذا الدليل يغطي طبقة v3 كاملة: الوكيل المكتبي، دمج scrcpy، تعدد الأجهزة،
> الاتصال المحلي/اللاسلكي/عن بُعد، والأمان. لمرجع REST كامل انظر
> [API.md](API.md) و [PRO_API.md](PRO_API.md).

## 1. المكونات

| المكوّن | الموقع | الوصف |
|---|---|---|
| Agent Core | `agent/agent.py` | مدير ADB، الأمان، بروتوكول scrcpy 5.1، الجلسات |
| Agent HTTP/WS | `agent/agent_http.py` | 65 مساراً (v1+v2+v3) + 6 قنوات WebSocket |
| Discovery | `agent/agent_server.py` | منارة UDP 47473 للوكلاء على الشبكة |
| Relay Client | `agent/agent_server.py` | نفق صادر فقط للوصول عن بُعد |
| Relay Server | `tools/relay_server.py` | مرحّل مستقل (Python خالص) |
| GUI | `agent/gui/gui.py` | نافذة تحكم (بدء/إيقاف/إقران) |
| الخدمة | `agent/service/` + `agent/scripts/` | systemd/NSSM + مثبتات |
| Console v3 | `dashboard/v3.html` | لوحة موحدة عربي/EN، scrcpy حي |
| vendor | `vendor/` | scrcpy-server v5.1 + platform-tools (Win/Linux) |

## 2. التثبيت

### Linux (Ubuntu/Debian وأخواتها)

```bash
# 1) متطلبات النظام فقط (Python 3.10+ موجود افتراضياً)
sudo apt install python3          # إذا لم يكن موجوداً

# 2) شغّل مباشرة (adb مرفق في vendor/ — لا حاجة لتثبيت شيء)
python3 agent/agent_server.py --port 8443
# أول تشغيل يطبع رمز إقران من 6 أرقام في الطرفية

# 3) أو ثبّت كخدمة نظام مع تشغيل تلقائي
sudo bash agent/scripts/install.sh
systemctl status phonecontrolhub
```

### Windows 10/11

```powershell
# adb مرفق في vendor\platform-tools-windows — لا تثبيت إضافي
python agent\agent_server.py --port 8443

# واجهة رسومية
python agent\gui\gui.py

# خدمة + تشغيل تلقائي (NSSM أو اختصار Startup)
.\agent\scripts\install.ps1
```

### Docker (أي نظام)

```bash
docker run -d --name pch-agent --network host \
  -v ./:/app -w /app python:3.12-slim \
  python3 agent/agent_server.py --port 8443
```

## 3. الاتصال باللوحة (3 مسارات)

### أ) محلي — نفس الجهاز
افتح `http://localhost:8443/v3`

### ب) الشبكة المحلية (هاتف/كمبيوتر على نفس Wi-Fi)
افتح `http://<ip-الوكيل>:8443/v3` — عنوان IP يظهر في طرفية الوكيل.
الهاتف والكمبيوتر يصلان لنفس الواجهة؛ **لا حاجة لخيارات المطورين على
الهاتف الذي عليه تطبيق الوكيل** (agent APK) — يكفي تثبيت APK الوكيل
من `release/PhoneControlHubAgent-v3.0.0.apk`.

### ج) من GitHub Pages (اتصال متصفح مختلط HTTPS → HTTP)
اللوحة على `https://alostoura-official.github.io/phone-control-hub/`
تتصل مباشرة بـ `http://<LAN-IP>:8443`:
- العنوان يجب أن يكون **IP حرفياً** (مثل 192.168.1.20) — إعفاء
  المحتوى المختلط في Chrome/Edge يشمل الـ IPs الخاصة تلقائياً.
- كروم 142+ قد يعرض موافقة "الشبكة المحلية" مرة واحدة — اضغط سماح.
- WebSockets غير مشمولة بعد ببوابة الإذن (وقت الكتابة)؛ لوحة v3 تستخدم
  REST polling احتياطياً إن تعذّر الـ WS.

## 4. الإقران والأمان

### آلية الإقران (مرة واحدة لكل متصفح)
1. الوكيل يطبع/يولد رمزاً: طرفية الوكيل، زر Pair في GUI، أو
   `POST /api/pair/new {"scope":"admin"}` (من نفس الجهاز).
2. في اللوحة: زر Connect → Pair → أدخل الرمز → OK.
3. يُصدر توكن `pch_…` طويل الأجل، يُخزن في `localStorage` للمتصفح،
   وفي `agent/data/paired_tokens.json` في الوكيل (0600).

### سلم الصلاحيات
| النطاق | يرى | يتحكم | إدارة |
|---|---|---|---|
| viewer | ✓ | ✗ | ✗ |
| operator | ✓ | ✓ (لمس/شاشة/ملفات/مهام) | ✗ |
| admin | ✓ | ✓ | ✓ (إقران/relay/إعدادات) |

### إعدادات التشغيل
```bash
python agent/agent_server.py
  --token SECRET       # توكن مشترك قديم (توافق v2 الكامل)
  --open               # LAN-trust: بلا توكن (شبكة منزلية موثوقة)
  --relay wss://…      # تفعيل النفق عن بُعد
  --relay-id my-pc
  --adb /path/to/adb   # مسار adb صريح
  --no-discovery       # إيقاف منارة UDP
  --no-wireless        # إيقاف poller اللاسلكي
```

### ملفات التوكن
- `agent/data/paired_tokens.json` — توكنات الإقران (تصريح 0600).
- إبطال توكن: `POST /api/auth/revoke {"token":"pch_…"}` (admin).
- سجل التدقيق: `GET /api/security/audit` (admin).

## 5. scrcpy — الشاشة الحية والتحكم

### كيف يعمل
1. الوكيل يدفع `vendor/scrcpy-server` (v5.1 رسمي) إلى `/data/local/tmp`.
2. `adb forward` نفق محلي إلى abstract socket باسم `scrcpy_<scid>`.
3. يطلق `app_process / com.genymobile.scrcpy.Server` بوضع
   `tunnel_forward=true, send_frame_meta=true`.
4. سوكيت فيديو (يقرأ الوكيل إطارات H.264 بعناوين 12-بايت) وسوكيت
   تحكم (رسائل ثنائية: 0=كود المفاتيح، 2=لمس، 3=تمرير…).
5. يبثّها للوحة عبر `ws/scrcpy` بإطار `SCR` + علم (config/key/delta)،
   وتفكّه اللوحة بـ WebCodecs (Chrome/Edge 94+).

### متطلبات الجهاز الهدف (لوضع scrcpy)
- خيارات مطورين + USB debugging مفعّلة (مثل أي استخدام لـ adb).
- **البديل بدون خيارات مطورين**: ثبّت APK الوكيل على الهاتف
  (`release/PhoneControlHubAgent-v3.0.0.apk`) — يعمل عبر
  AccessibilityService، ويظهر الجهاز في نفس القائمة بنقل "agent".

### أوضاع الجودة
`quality: low | medium | high` → (1024/1.5Mbps، 1280/4Mbps، 1920/12Mbps)
`max_size`, `bitrate` (bps), `max_fps` تقبل صراحة في `/api/scrcpy/<id>/start`.

## 6. الاتصال عن بُعد (Relay)

```bash
# على أي خادم عام (VPS):
python3 tools/relay_server.py --port 9000 --auth /path/tokens.txt

# في الوكيل (المنزل):
python agent/agent_server.py --relay wss://your.vps:9000/relay --relay-id home-pc

# من أي متصفح: تصل عبر نفس مسار HTTP للوكيل من خلال النفق —
# لا يفتح الوكيل أي منفذ وارد؛ الاتصال صادر دائماً.
```
المرحّل أعمى: لا يرى توكنات الإقران ولا يفكّ البيانات — كل مصادقة تمر
عبر نظام الإقران نفسه داخل النفق. ADB لا يُعرض على الإنترنت أبداً.

## 7. حالة التنفيذ (تاريخ 2026-12-21)

| العنصر | الحالة |
|---|---|
| Agent Core (REST+WS, 65 مساراً) | ✅ مُنفّذ ومُختبر |
| scrcpy v5.1 (بروتوكول+دمج) | ✅ مُنفّذ (ترميز بايتات مُختبر)؛ يحتاج جهازاً حقيقياً لاختبار E2E |
| تعدد الأجهزة + جلسات معزولة | ✅ |
| Agent GUI | ✅ (يعمل على أنظمة بعرض X؛ headless يطيبق لطيفاً) |
| خدمة Linux (systemd) + Windows (NSSM/Startup) | ✅ مرفق |
| مثبّت Linux/Windows | ✅ مرفق ومفحوص نحوياً |
| Relay Server + Client | ✅ مُختبر E2E (attach + إطارات بالاتجاهين) |
| Console v3 (عربي/EN, RTL, WebCodecs) | ✅ مُختبر بمتصفح حقيقي |
| Discovery (UDP beacon) | ✅ |
| الأمان (إقران/scopes/audit) | ✅ مُختبر (401/403/سلمة صلاحيات) |
| التوافق الخلفي v1+v2 | ✅ (نفس عقود JSON؛ اختبارات regression تمرّ) |
| اختبار على أجهزة Android فعلية | ⏳ يتطلب بيئة المستخدم |

## 8. استكشاف الأخطاء

| المشكلة | الحل |
|---|---|
| `adb not found` | استخدم `--adb`، أو ضع platform-tools في `vendor/` (مرفق) |
| 401 من GitHub Pages | اضغط Pair وأدخل الرمز من طرفية الوكيل |
| المتصفح يحجب mixed-content | استخدم IP حرفياً (192.168.x.x) لا اسماً |
| WS لا يتصل من HTTPS | مؤقت: REST polling يعمل؛ راقب تحديثات Chrome LNA |
| scrcpy لا يبدأ | تأكد: USB debugging ON + تصريح الحاسوب على الهاتف |
| شاشة سوداء | متصفح Chrome/Edge 94+ (WebCodecs)؛ جرّب quality=medium |
