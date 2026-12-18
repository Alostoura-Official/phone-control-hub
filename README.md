# 📱 Phone Control Hub

**منصة متعددة اللغات للتحكم وإدارة أجهزة Android**

Phone Control Hub هو مشروع متعدد اللغات يهدف إلى توفير منصة مركزية للتحكم في أجهزة Android وإدارتها باستخدام Android Debug Bridge (ADB).

يتضمن المشروع تطبيقات خوادم متعددة، ولوحة تحكم تعمل عبر الويب، بالإضافة إلى ملفات التوثيق والإرشادات اللازمة.

---

<p align="center">
  <img src="https://img.shields.io/badge/Platform-Android-3DDC84?style=for-the-badge&logo=android&logoColor=white" />
  <img src="https://img.shields.io/badge/Backend-Multi--Language-blue?style=for-the-badge" />
  <img src="https://img.shields.io/badge/Dashboard-Web-4285F4?style=for-the-badge" />
  <img src="https://img.shields.io/badge/Protocol-ADB-green?style=for-the-badge" />
</p>

## 🇸🇦 اللغة العربية

## ✨ المميزات

- 📱 إدارة أجهزة Android والتحكم بها باستخدام ADB.
- 🌐 لوحة تحكم تفاعلية تعمل عبر المتصفح.
- 🔌 تطبيقات خوادم متعددة بلغات برمجية مختلفة.
- 💻 دعم 18 مجلدًا لتقنيات ولغات برمجية.
- 🔄 بنية برمجية مرنة وقابلة للتوسع.
- 🛠️ سهولة التكامل مع الأدوات والخدمات الإضافية.
- 📚 توثيق وإرشادات التثبيت والتشغيل.
- 🔐 إمكانية إضافة المصادقة والتحكم في الصلاحيات.

## 🧰 اللغات والتقنيات المدعومة

| اللغة | المجلد | الملف الرئيسي |
|---|---|---|
| Python | `servers/python/` | `server.py` |
| JavaScript (Node.js) | `servers/node/` | `server.js` |
| TypeScript | `servers/typescript/` | `server.ts` |
| PHP | `servers/php/` | `router.php` |
| Ruby | `servers/ruby/` | `server.rb` |
| Java | `servers/java/` | `Server.java` |
| Kotlin | `servers/kotlin/` | `server.kt` |
| C# | `servers/csharp/` | `Program.cs` |
| Go | `servers/go/` | `server.go` |
| Dart | `servers/dart/` | `server.dart` |
| Rust | `servers/rust/` | `server.rs` |
| C | `servers/c/` | `server.c` |
| C++ | `servers/cpp/` | `server.cpp` |
| Swift | `servers/swift/` | `server.swift` |
| R | `servers/r/` | `control.R` |
| MATLAB | `servers/matlab/` | `adb_control.m` |
| SQL | `servers/sql/` | `schema.sql` |
| Assembly | `servers/asm/` | `adbasm.asm` |

## 📂 هيكل المشروع

```text
📱 phone-control-hub/
│
├── 📖 README.md
├── ⚖️ LICENSE
├── 🚫 .gitignore
│
├── 📂 dashboard/
│   └── 🌐 dashboard.html
│
├── 📂 servers/
│   │
│   ├── 📂 python/
│   │   ├── 🐍 server.py
│   │   └── 📦 requirements.txt
│   │
│   ├── 📂 node/
│   │   ├── 🟢 server.js
│   │   └── 📦 package.json
│   │
│   ├── 📂 typescript/
│   │   ├── 🔷 server.ts
│   │   └── ⚙️ tsconfig.json
│   │
│   ├── 📂 php/
│   │   └── 🐘 router.php
│   │
│   ├── 📂 ruby/
│   │   └── 💎 server.rb
│   │
│   ├── 📂 java/
│   │   └── ☕ Server.java
│   │
│   ├── 📂 kotlin/
│   │   └── 🟣 server.kt
│   │
│   ├── 📂 csharp/
│   │   ├── 🟦 Program.cs
│   │   └── ⚙️ PhoneControl.csproj
│   │
│   ├── 📂 go/
│   │   ├── 🐹 server.go
│   │   └── 📦 go.mod
│   │
│   ├── 📂 dart/
│   │   ├── 🎯 server.dart
│   │   └── 📦 pubspec.yaml
│   │
│   ├── 📂 rust/
│   │   └── 🦀 server.rs
│   │
│   ├── 📂 c/
│   │   └── 🔵 server.c
│   │
│   ├── 📂 cpp/
│   │   └── 🔷 server.cpp
│   │
│   ├── 📂 swift/
│   │   └── 🍎 server.swift
│   │
│   ├── 📂 r/
│   │   └── 📊 control.R
│   │
│   ├── 📂 matlab/
│   │   └── 🧮 adb_control.m
│   │
│   ├── 📂 sql/
│   │   └── 🗄️ schema.sql
│   │
│   └── 📂 asm/
│       └── ⚡ adbasm.asm
│
└── 📂 docs/
    └── 🖼️ (صور توضيحية اختيارية)
```

## ⚙️ المتطلبات

- نظام تشغيل Windows أو Linux أو macOS.
- تثبيت Android Debug Bridge (ADB).
- تفعيل USB Debugging على جهاز Android.
- تثبيت بيئة التشغيل والمترجم المناسب للخادم المختار.
- اتصال USB أو اتصال ADB عبر الشبكة عند دعمه.

## 🚀 البدء والتشغيل

### 1. استنساخ المشروع

```bash
git clone https://github.com/YOUR_USERNAME/phone-control-hub.git
cd phone-control-hub
```

### 2. تثبيت ADB

قم بتثبيت Android SDK Platform Tools، وتأكد من إضافة `adb` إلى متغير PATH.

التحقق من التثبيت:

```bash
adb version
```

### 3. توصيل جهاز Android

- افتح إعدادات الهاتف.
- فعّل خيارات المطور.
- فعّل USB Debugging.
- صِل الهاتف بالكمبيوتر.
- وافق على رسالة السماح بتصحيح USB.

عرض الأجهزة المتصلة:

```bash
adb devices
```

### 4. اختيار الخادم

اختر التطبيق المناسب للغة البرمجية التي تفضلها من مجلد `servers/`.

لكل خادم متطلباته وطريقة تشغيله الخاصة.

### 5. فتح لوحة التحكم

افتح الملف:

```text
dashboard/dashboard.html
```

اضبط لوحة التحكم للاتصال بعنوان API الخاص بالخادم الذي تم تشغيله.

**ملاحظة:** لوحة التحكم تحتاج إلى خادم يعمل ويوفر واجهات API متوافقة معها. ملف HTML وحده لا يوفر وظائف التحكم في الهاتف.

## 🔐 الأمان والحماية

الأمان عنصر أساسي في Phone Control Hub.

- عدم إتاحة ADB للعامة دون حماية.
- استخدام المصادقة عند الاتصال عن بُعد.
- تقييد الوصول للأجهزة والشبكات الموثوقة.
- التحقق من جميع الطلبات والمدخلات.
- تجنب تنفيذ أوامر Shell عشوائية.
- استخدام HTTPS عند الاتصال عن بُعد.
- حفظ مفاتيح API والبيانات السرية خارج ملفات المشروع.
- السماح بالتحكم في الأجهزة المملوكة لك أو المصرح لك بإدارتها فقط.

## 📖 التوثيق

يمكن وضع ملفات التوثيق والصور التوضيحية الإضافية داخل:

```text
docs/
```

## 🛣️ خطة التطوير المستقبلية

- [ ] استكمال تطبيقات الخوادم.
- [ ] إنشاء واجهة REST API موحدة.
- [ ] ربط لوحة التحكم بالخوادم.
- [ ] إضافة نظام تسجيل الدخول والمصادقة.
- [ ] مراقبة حالة الأجهزة.
- [ ] إدارة الملفات.
- [ ] إدارة التطبيقات.
- [ ] التقاط صور الشاشة.
- [ ] مراقبة الشاشة.
- [ ] إدارة الأجهزة عن بُعد.
- [ ] استكمال التوثيق الشامل.

## 🤝 المساهمة في المشروع

نرحب بجميع المساهمات التي تساعد على تطوير المشروع وتحسينه.

1. قم بعمل Fork للمستودع.
2. أنشئ فرعًا جديدًا للتطوير.
3. أضف التعديلات المطلوبة.
4. اختبر التغييرات.
5. أرسل Pull Request.

## ⚠️ إخلاء المسؤولية

تم تصميم هذا المشروع لأغراض إدارة أجهزة Android المشروعة والتطوير والاختبار والتعليم.

يجب استخدام المشروع فقط مع الأجهزة التي تمتلكها أو لديك تصريح صريح بإدارتها.

## 📄 الترخيص

يتم توزيع المشروع وفقًا لشروط الترخيص المحددة في ملف `LICENSE`.

---

## 🇬🇧 English

**A Multi-Language Android Phone Control Platform**

Phone Control Hub is a multi-language project designed to provide a centralized platform for Android device control and management using Android Debug Bridge (ADB).

The project includes multiple server implementations, a web-based dashboard, and supporting documentation.

## ✨ Features

- 📱 Android device management through ADB.
- 🌐 Web-based control dashboard.
- 🔌 Multiple backend implementations.
- 💻 Support for 18 programming-language directories.
- 🔄 Modular and extensible architecture.
- 🛠️ Easy integration with additional tools.
- 📚 Documentation and setup instructions.
- 🔐 Extensible authentication and authorization.

## 🧰 Supported Languages

| Language | Directory | Main File |
|---|---|---|
| Python | `servers/python/` | `server.py` |
| JavaScript (Node.js) | `servers/node/` | `server.js` |
| TypeScript | `servers/typescript/` | `server.ts` |
| PHP | `servers/php/` | `router.php` |
| Ruby | `servers/ruby/` | `server.rb` |
| Java | `servers/java/` | `Server.java` |
| Kotlin | `servers/kotlin/` | `server.kt` |
| C# | `servers/csharp/` | `Program.cs` |
| Go | `servers/go/` | `server.go` |
| Dart | `servers/dart/` | `server.dart` |
| Rust | `servers/rust/` | `server.rs` |
| C | `servers/c/` | `server.c` |
| C++ | `servers/cpp/` | `server.cpp` |
| Swift | `servers/swift/` | `server.swift` |
| R | `servers/r/` | `control.R` |
| MATLAB | `servers/matlab/` | `adb_control.m` |
| SQL | `servers/sql/` | `schema.sql` |
| Assembly | `servers/asm/` | `adbasm.asm` |

## 📂 Project Structure

```text
📱 phone-control-hub/
│
├── 📖 README.md
├── ⚖️ LICENSE
├── 🚫 .gitignore
│
├── 📂 dashboard/
│   └── 🌐 dashboard.html
│
├── 📂 servers/
│   ├── 📂 python/
│   ├── 📂 node/
│   ├── 📂 typescript/
│   ├── 📂 php/
│   ├── 📂 ruby/
│   ├── 📂 java/
│   ├── 📂 kotlin/
│   ├── 📂 csharp/
│   ├── 📂 go/
│   ├── 📂 dart/
│   ├── 📂 rust/
│   ├── 📂 c/
│   ├── 📂 cpp/
│   ├── 📂 swift/
│   ├── 📂 r/
│   ├── 📂 matlab/
│   ├── 📂 sql/
│   └── 📂 asm/
│
└── 📂 docs/
```

## ⚙️ Requirements

- Windows, Linux, or macOS.
- Android Debug Bridge (ADB).
- USB debugging enabled on the Android device.
- Appropriate runtime and compiler for the selected backend.
- USB connection or supported network-based ADB connection.

## 🚀 Getting Started

### 1. Clone the Repository

```bash
git clone https://github.com/YOUR_USERNAME/phone-control-hub.git
cd phone-control-hub
```

### 2. Install ADB

Install Android SDK Platform Tools and make sure `adb` is available in your system PATH.

Verify installation:

```bash
adb version
```

### 3. Connect Your Android Device

Enable USB debugging, connect your device, and authorize the debugging connection.

Check connected devices:

```bash
adb devices
```

### 4. Choose a Backend

Select the implementation corresponding to your preferred programming language.

Each backend has its own dependencies and execution instructions.

### 5. Open the Dashboard

Open:

```text
dashboard/dashboard.html
```

Configure the dashboard to connect to the corresponding backend endpoint.

**Note:** The dashboard requires a running backend with compatible API endpoints. The HTML interface alone does not provide device-control functionality.

## 🔐 Security

- Never expose an unrestricted ADB endpoint to the public internet.
- Use authentication for remote access.
- Restrict access to trusted devices and networks.
- Validate and sanitize all incoming requests.
- Avoid executing arbitrary shell commands.
- Use HTTPS when accessing the platform remotely.
- Keep credentials and API tokens outside source control.

## 📖 Documentation

Additional documentation and optional screenshots can be stored in:

```text
docs/
```

## 🛣️ Roadmap

- [ ] Complete backend implementations.
- [ ] Unified REST API.
- [ ] Dashboard and backend integration.
- [ ] Authentication and authorization.
- [ ] Device status monitoring.
- [ ] File management.
- [ ] Application management.
- [ ] Screenshot and screen monitoring.
- [ ] Remote device management.
- [ ] Comprehensive documentation.

## 🤝 Contributing

Contributions are welcome!

1. Fork the repository.
2. Create a new branch.
3. Implement your changes.
4. Test your implementation.
5. Submit a Pull Request.

## ⚠️ Disclaimer

This project is intended for legitimate Android device management, development, testing, and educational purposes.

Only control devices that you own or have explicit authorization to manage.

## 📄 License

This project is distributed under the license specified in the `LICENSE` file.

---

<p align="center">

**تم التطوير ❤️ لخدمة مطوري Android ومحبي التقنية.**

**Developed with ❤️ for Android developers and technology enthusiasts.**

### 📱 Phone Control Hub

**One Platform. Multiple Languages. Unified Control.**

</p>
