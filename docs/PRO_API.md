# 🚀 Phone Control Hub v2 — REST & WebSocket API

> **العربية بالأسفل** — Arabic version below.

The v2 server (`pro/server.py`) is the **central engine service**. It keeps
every v1 endpoint from [API.md](API.md) **byte-compatible** and adds the v2
surface below. Old clients keep working unchanged.

**Base URL:** `http://127.0.0.1:8080` · **Auth:** `Authorization: Bearer <token>` on every request (when the server was started with `--token`).

```bash
python pro/server.py --port 8080 --token mysecret --max-sessions 8
```

---

## Devices & identity

| Method | Path | Body / Query | Description |
|---|---|---|---|
| GET | `/api/devices` | — | ADB poll + registry: model, brand, Android version, battery, transport (`usb`/`wireless`), `screen_active` |
| GET | `/api/devices/enriched` | — | Alias of `/api/devices` |
| GET | `/api/devices/:id/sessions` | — | Mirror session state of one device |
| GET | `/api/devices/:id/system/storage` | — | `df /data` output |
| GET | `/api/devices/:id/system/temperature` | — | Battery temperature in °C (parsed) |
| POST | `/api/devices/:id/system/reboot` | — | Reboot device + stop its session |
| POST | `/api/devices/:id/system/screen` | `{"state":"on"\|"off"}` | Wake / sleep the screen |
| POST | `/api/devices/:id/system/volume` | `{"direction":"up"\|"down"\|"mute"}` | Volume keys |
| POST | `/api/devices/:id/system/brightness` | `{"level":0..255}` | Set brightness |

## Automatic connection (wired + wireless)

| Method | Path | Body / Query | Description |
|---|---|---|---|
| POST | `/api/connect/pair` | `{"host":"192.168.1.50","port":43567,"code":"123456"}` | Android 10+ wireless-debugging pairing (`adb pair`) |
| POST | `/api/connect/wireless` | `{"host":"192.168.1.77","port":5555}` | Direct `adb connect`; remembered on success |
| POST | `/api/devices/:id/switch-to-wifi` | `{"host"?:"…"}` | USB → Wi-Fi: reads the device's wlan IP, enables tcpip, connects |
| GET | `/api/connect/known` | — | Remembered endpoints + poller stats |
| POST | `/api/connect/remember` | `{"host":"…","port":5555,"label":"lab"}` | Persist an endpoint for the auto-reconnect poller |
| POST | `/api/connect/forget` | `{"endpoint":"192.168.1.77:5555"}` | Remove a remembered endpoint |
| GET | `/api/connect/status` | — | Poller stats (polls, connect_ok, interval) |

The poller re-runs `adb connect` for every known endpoint every ~4s and
sweeps the local /24 for adbd on port 5555 every ~30s — devices on the same
network reconnect automatically after drops.

## Live screen (mirroring, pure ADB)

| Method | Path | Body | Description |
|---|---|---|---|
| POST | `/api/devices/:id/screen/start` | `{"mode":"h264"\|"mjpeg","quality":"low"\|"medium"\|"high","record":false}` | Start the capture loop (`--max-sessions` enforced) |
| POST | `/api/devices/:id/screen/stop` | — | Stop it |
| GET | `/api/devices/:id/screen/status` | — | running, mode, frames, bytes, fps, viewers, restarts |
| POST | `/api/devices/:id/screen/record/start` | — | Start server-side MP4 recording (h264 mode) |
| POST | `/api/devices/:id/screen/record/stop` | — | Stop recording; returns record_path + bytes |
| GET | `/api/devices/:id/screen/recordings` | — | Finished recordings with download URLs |
| GET | `/api/recordings/:name.mp4` | — | Download a recording |
| GET | `/api/sessions` | — | All sessions + gateway stats |
| POST | `/api/sessions/bulk-start` | `{"serials":["a","b"],"mode":"mjpeg","quality":"low"}` | Fleet start; per-device `started`/`errors` |
| POST | `/api/sessions/bulk-stop` | `{"serials":[...]}` | Fleet stop; per-device results |
| GET | `/api/stream/:serial` | — | Transport metadata for the browser player |

Transports:
- **h264** — `adb exec-out screenrecord --output-format=h264` looped every
  180s (auto-restart). Browser decodes with WebCodecs (Chrome/Edge).
- **mjpeg** — `adb exec-out screencap -p` at a fixed interval; each WS binary
  message is `4-byte BE length + PNG`. Works in every browser (~1–4 fps).

Quality presets: `low` = 1 Mbps / 0.5s interval · `medium` = 4 Mbps / 0.25s · `high` = 8 Mbps / 0.12s.

Errors: `409 {"error":"session_error"}` for double-start/stop or a missing
session; `500 {"error":"adb_error"}` when adb itself fails.

## File manager (device-side paths validated: absolute, no `..`, no shell metacharacters)

| Method | Path | Body / Query | Description |
|---|---|---|---|
| GET | `/api/devices/:id/files` | `?path=/sdcard` | List entries (name, size, is_dir) |
| POST | `/api/devices/:id/files/mkdir` | `{"path":"/sdcard/x"}` | Create folder |
| POST | `/api/devices/:id/files/rename` | `{"path":"…","new_name":"y"}` | Rename within parent |
| POST | `/api/devices/:id/files/delete` | `{"path":"…"}` | Delete (validated paths only) |
| POST | `/api/devices/:id/files/push` | `{"local_path":"/srv/f","remote_path":"/sdcard/f"}` | Upload |
| POST | `/api/devices/:id/files/pull` | `{"remote_path":"…","local_path":"…"}` | Download |

## Automation (tasks = sequential steps per device, devices in parallel)

| Method | Path | Body | Description |
|---|---|---|---|
| POST | `/api/tasks` | `{"name","serials":[…],"steps":[{"kind":…}],"concurrency":1..16}` | Create + run a task |
| GET | `/api/tasks` | — | List tasks |
| GET | `/api/tasks/:id` | — | Status + per-device step results |

Step kinds: `start_app` `stop_app` `install_apk` `uninstall_app` `text`
`key` (accepts `name` like `home`/`back` or raw `keycode`) `tap` `swipe`
`screenshot` `reboot` `shell` `wait`.

## Events & logs

| Method | Path | Query | Description |
|---|---|---|---|
| GET | `/api/events` | `?limit=100` | Recent engine events (device/session/task) |
| GET | `/api/logs` | `?limit=100` | REST access log |

## APK builder (backs html2apk.html)

| Method | Path | Body | Description |
|---|---|---|---|
| GET | `/api/apk/env` | — | Which build tools are present (`ok`, `missing[]`) |
| POST | `/api/apk/build` | `{"app_name","app_id","version","server_url"?}` | Runs `tools/build_apk.sh`; returns `download_url` + log |
| GET | `/api/apk/download` | — | The built signed APK |

## WebSocket channels

| Path | Direction | Protocol |
|---|---|---|
| `/ws` | server → browser | JSON events (same payload as `/api/events`, pushed live) |
| `/ws/stream?serial=…` | server → browser | Binary frames: raw H.264 stream (h264 mode) or `len+PNG` (mjpeg mode) |
| `/ws/input` | browser → server | JSON commands forwarded to the device: `{"serial","action":"tap"\|"swipe"\|"longpress"\|"text"\|"key"\|"home"\|"back", …coords}` — every message gets a JSON `{ok:…}` reply |

Auth: pass `Authorization: Bearer <token>` header on the upgrade request
(the html pages append `?token=` for browser WebSocket clients).

---

# 🚀 مرجع API الإصدار الثاني (عربي)

خادم v2‏ (`pro/server.py`) هو **خدمة المحرك المركزي**. يحافظ على كل نقاط
v1 من [API.md](API.md) **بتوافق تام** ويضيف ما يلي. العملاء القدامى
يعملون بلا أي تغيير.

**العنوان:** `http://127.0.0.1:8080` · **المصادقة:** `Authorization: Bearer <token>` مع كل طلب (إذا شُغّل الخادم بـ `--token`).

## الأجهزة والهوية

| الطريقة | المسار | الوصف |
|---|---|---|
| GET | `/api/devices` | استطلاع ADB + السجل: الطراز، الشركة، إصدار أندرويد، البطارية، النقل (`usb`/`wireless`)، `screen_active` |
| GET | `/api/devices/:id/sessions` | حالة جلسة مرآة جهاز واحد |
| GET | `/api/devices/:id/system/storage` | خرج `df /data` |
| GET | `/api/devices/:id/system/temperature` | حرارة البطارية بالدرجة المئوية |
| POST | `/api/devices/:id/system/reboot` | إعادة تشغيل + إيقاف الجلسة |
| POST | `/api/devices/:id/system/screen` | `{"state":"on"\|"off"}` إيقاظ/إطفاء الشاشة |
| POST | `/api/devices/:id/system/volume` | `{"direction":"up"\|"down"\|"mute"}` |
| POST | `/api/devices/:id/system/brightness` | `{"level":0..255}` |

## الاتصال التلقائي (سلكي + لاسلكي)

| الطريقة | المسار | الوصف |
|---|---|---|
| POST | `/api/connect/pair` | `{"host","port","code"}` اقتران أندرويد 10+ (`adb pair` برمز 6 أرقام) |
| POST | `/api/connect/wireless` | `{"host","port"}` اتصال مباشر؛ يُحفظ تلقائيًا عند النجاح |
| POST | `/api/devices/:id/switch-to-wifi` | تحويل USB إلى لاسلكي (يقرأ IP الجهاز ويفعّل tcpip ويتصل) |
| GET | `/api/connect/known` | النقاط المحفوظة + إحصاءات المراقب |
| POST | `/api/connect/remember` | `{"host","port","label"}` حفظ نقطة لإعادة الاتصال التلقائي |
| POST | `/api/connect/forget` | `{"endpoint":"ip:port"}` إزالة نقطة محفوظة |
| GET | `/api/connect/status` | إحصاءات المراقب |

المُراقب يعيد `adb connect` لكل نقطة معروفة كل ~4 ثوانٍ ويمسح الشبكة
المحلية بحثًا عن adbd على المنفذ 5555 كل ~30 ثانية — فتعود الأجهزة على
نفس الشبكة للاتصال تلقائيًا بعد الانقطاع.

## الشاشة الحية (مرآة عبر ADB فقط)

| الطريقة | المسار | الوصف |
|---|---|---|
| POST | `/api/devices/:id/screen/start` | `{"mode":"h264"\|"mjpeg","quality","record"?}` بدء حلقة الالتقاط |
| POST | `/api/devices/:id/screen/stop` | إيقافها |
| GET | `/api/devices/:id/screen/status` | running, mode, frames, bytes, fps, viewers |
| POST | `/api/devices/:id/screen/record/start` | بدء تسجيل MP4 على الخادم (وضع h264) |
| POST | `/api/devices/:id/screen/record/stop` | إيقاف التسجيل |
| GET | `/api/devices/:id/screen/recordings` | التسجيلات مع روابط تنزيل |
| GET | `/api/recordings/:name.mp4` | تنزيل تسجيل |
| GET | `/api/sessions` | كل الجلسات + إحصاءات البوابة |
| POST | `/api/sessions/bulk-start` | `{"serials":[…],"mode","quality"}` بدء جماعي |
| POST | `/api/sessions/bulk-stop` | إيقاف جماعي |
| GET | `/api/stream/:serial` | بيانات النقل لمشغّل المتصفح |

النقل:
- **h264** — حلقة `adb exec-out screenrecord --output-format=h264` كل 180
  ثانية (إعادة تشغيل تلقائية). المتصفح يفك الترميز عبر WebCodecs.
- **mjpeg** — `adb exec-out screencap -p` بفاصل زمني ثابت؛ كل رسالة WS
  ثنائية هي `طول 4 بايت + PNG`. يعمل في كل المتصفحات (~1–4 إطار/ث).

## مدير الملفات والتنفيذ والأحداث وسجل APK

انظر الجداول الإنجليزية أعلاه (نفس المسارات): `/api/devices/:id/files…`،
`/api/tasks…`، `/api/events`، `/api/logs`، و`/api/apk/env|build|download`.

## قنوات WebSocket

| المسار | الاتجاه | البروتوكول |
|---|---|---|
| `/ws` | خادم ← متصفح | أحداث JSON (نفس `/api/events` بشكل لحظي) |
| `/ws/stream?serial=…` | خادم ← متصفح | إطارات ثنائية: H.264 خام أو `طول+PNG` |
| `/ws/input` | متصفح ← خادم | أوامر JSON تُمرَّر للجهاز: `tap/swipe/longpress/text/key/home/back` — كل رسالة يقابلها رد `{ok:…}` |
