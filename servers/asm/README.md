# 🔩 Assembly Backend — Core API Reference (x86-64 Linux)

**Phone Control Hub** · Core API subset (CLI): devices, info, apps, tap, key

> Full contract: [`docs/API.md`](../../docs/API.md)

## 🚀 Run

**Assemble**
```bash
nasm -f elf64 adbasm.asm -o adbasm.o
```
**Link**
```bash
ld adbasm.o -o adbctl
```
**List devices**
```bash
./adbctl devices
```
**Tap the screen**
```bash
./adbctl tap -s emulator-5554 540 1200
```

## 📝 Notes

A **teaching artifact**: shows the Core API mapping onto raw syscalls (`execve` on the `adb` binary, hand-rolled strcmp/strcpy). For real work prefer the C/C++/Rust controllers.

## 🔐 Security

Bind to `127.0.0.1` (default), always pass `--token` on shared networks, and read the root [SECURITY.md](../../SECURITY.md) before exposing any backend.

## 📄 License

MIT — see the root [LICENSE](../../LICENSE).
