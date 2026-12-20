// Phone Control Hub — Swift backend (Core API CLI controller).
//
// Implements the Core API command set from docs/API.md as an executable
// (`adbctl`) instead of an HTTP server: devices, shell, tap, swipe, key,
// text, screenshot, apps, info.
//
// Build & run (Swift 5.x, macOS/Linux):
//   swiftc -O server.swift -o adbctl
//   ./adbctl devices
//   ./adbctl tap -s emulator-5554 540 1200
//
// Exit codes: 0 = success, 1 = ADB/device failure, 2 = usage error.

import Foundation

let help = """
Phone Control Hub (swift) — Core API CLI

USAGE:
    adbctl <COMMAND> [-s SERIAL] [ARGS...]

COMMANDS:
    devices                        List connected devices
    shell   -s SERIAL <command>    Run a shell command on the device
    tap     -s SERIAL <x> <y>      Tap the screen
    swipe   -s SERIAL <x1> <y1> <x2> <y2> [ms]
                                   Swipe gesture (default 300ms)
    key     -s SERIAL <keycode>    Press a key (3=HOME 4=BACK 66=ENTER...)
    text    -s SERIAL <text>       Type text (URL-encoded automatically)
    screenshot -s SERIAL <out.png> Save a screenshot to <out.png>
    apps    -s SERIAL              List installed packages
    info    -s SERIAL              Show device properties (getprop)

EXAMPLES:
    adbctl devices
    adbctl info -s emulator-5554
    adbctl shell -s emulator-5554 "dumpsys battery"
"""

// MARK: - Errors

enum UsageError: Error, CustomStringConvertible {
    case message(String)
    var description: String {
        switch self {
        case .message(let m): return "usage error: \(m)"
        }
    }
}

// MARK: - ADB execution

/// Run `adb` with the given arguments; stdout/stderr pass through to ours.
@discardableResult
func runADB(_ args: [String]) -> Int32 {
    let process = Process()
    process.executableURL = URL(fileURLWithPath: "/usr/bin/env")
    process.arguments = ["adb"] + args
    process.standardOutput = FileHandle.standardOutput
    process.standardError = FileHandle.standardError
    do {
        try process.run()
    } catch {
        FileHandle.standardError.write("adb error: adb binary not found on PATH\n".data(using: .utf8)!)
        return 127
    }
    process.waitUntilExit()
    return process.terminationStatus
}

func shellOnDevice(_ serial: String, _ command: String) -> Int32 {
    runADB(["-s", serial, "shell", command])
}

// MARK: - Helpers

func parseInt(_ s: String, _ name: String) throws -> Int {
    guard let v = Int(s) else {
        throw UsageError.message("'\(name)' must be an integer, got '\(s)'")
    }
    return v
}

func urlEncode(_ s: String) -> String {
    var allowed = CharacterSet.alphanumerics
    allowed.insert(charactersIn: "-_.~")
    return s.addingPercentEncoding(withAllowedCharacters: allowed) ?? s
}

// MARK: - Commands

func cmdDevices() -> Int32 {
    runADB(["devices"]) == 0 ? 0 : 1
}

func cmdShell(serial: String, args: [String]) throws -> Int32 {
    guard !args.isEmpty else { throw UsageError.message("shell needs a command") }
    return shellOnDevice(serial, args.joined(separator: " ")) == 0 ? 0 : 1
}

func cmdTap(serial: String, args: [String]) throws -> Int32 {
    guard args.count >= 2 else { throw UsageError.message("tap -s SERIAL <x> <y>") }
    let x = try parseInt(args[0], "x")
    let y = try parseInt(args[1], "y")
    return shellOnDevice(serial, "input tap \(x) \(y)") == 0 ? 0 : 1
}

func cmdSwipe(serial: String, args: [String]) throws -> Int32 {
    guard args.count >= 4 && args.count <= 5 else {
        throw UsageError.message("swipe -s SERIAL <x1> <y1> <x2> <y2> [ms]")
    }
    let x1 = try parseInt(args[0], "x1")
    let y1 = try parseInt(args[1], "y1")
    let x2 = try parseInt(args[2], "x2")
    let y2 = try parseInt(args[3], "y2")
    let dur = args.count == 5 ? try parseInt(args[4], "duration") : 300
    return shellOnDevice(serial, "input swipe \(x1) \(y1) \(x2) \(y2) \(dur)") == 0 ? 0 : 1
}

func cmdKey(serial: String, args: [String]) throws -> Int32 {
    guard let first = args.first else { throw UsageError.message("key -s SERIAL <keycode>") }
    let code = try parseInt(first, "keycode")
    return shellOnDevice(serial, "input keyevent \(code)") == 0 ? 0 : 1
}

func cmdText(serial: String, args: [String]) throws -> Int32 {
    guard !args.isEmpty else { throw UsageError.message("text -s SERIAL <text>") }
    let encoded = urlEncode(args.joined(separator: " "))
    return shellOnDevice(serial, "input text '\(encoded)'") == 0 ? 0 : 1
}

func cmdScreenshot(serial: String, outPath: String) -> Int32 {
    // exec-out avoids the CRLF mangling that plagues `adb shell` on old devices
    let task = Process()
    task.executableURL = URL(fileURLWithPath: "/bin/sh")
    task.arguments = ["-c", "adb -s '\(serial)' exec-out screencap -p > '\(outPath)'"]
    do {
        try task.run()
        task.waitUntilExit()
    } catch {
        FileHandle.standardError.write("adb error: failed to spawn\n".data(using: .utf8)!)
        return 1
    }
    guard task.terminationStatus == 0 else {
        FileHandle.standardError.write("adb error: screenshot failed (device offline or protected?)\n".data(using: .utf8)!)
        return 1
    }
    let attrs = try? FileManager.default.attributesOfItem(atPath: outPath)
    let size = (attrs?[.size] as? NSNumber)?.int64Value ?? 0
    guard size > 0 else {
        FileHandle.standardError.write("adb error: empty screenshot (device protected or offline?)\n".data(using: .utf8)!)
        return 1
    }
    print("saved \(outPath) (\(size) bytes)")
    return 0
}

func cmdApps(serial: String) -> Int32 {
    shellOnDevice(serial, "pm list packages -f") == 0 ? 0 : 1
}

func cmdInfo(serial: String) -> Int32 {
    shellOnDevice(serial, "getprop") == 0 ? 0 : 1
}

// MARK: - main

let rawArgs = Array(CommandLine.arguments.dropFirst())
if rawArgs.isEmpty {
    FileHandle.standardError.write(help.data(using: .utf8)!)
    exit(2)
}

let command = rawArgs[0]
if command == "-h" || command == "--help" {
    print(help)
    exit(0)
}

// split remaining args into -s SERIAL and positionals
var serial: String?
var positional: [String] = []
var i = 1
while i < rawArgs.count {
    if rawArgs[i] == "-s" {
        guard i + 1 < rawArgs.count else {
            FileHandle.standardError.write("usage error: -s requires a serial value\n".data(using: .utf8)!)
            exit(2)
        }
        serial = rawArgs[i + 1]
        i += 2
    } else {
        positional.append(rawArgs[i])
        i += 1
    }
}

do {
    if command == "devices" {
        exit(cmdDevices())
    }
    guard let serial else {
        throw UsageError.message("`\(command)` requires -s SERIAL")
    }

    switch command {
    case "shell":     exit(try cmdShell(serial: serial, args: positional))
    case "tap":       exit(try cmdTap(serial: serial, args: positional))
    case "swipe":     exit(try cmdSwipe(serial: serial, args: positional))
    case "key":       exit(try cmdKey(serial: serial, args: positional))
    case "text":      exit(try cmdText(serial: serial, args: positional))
    case "screenshot":
        guard let out = positional.first else {
            throw UsageError.message("screenshot -s SERIAL <out.png>")
        }
        exit(cmdScreenshot(serial: serial, outPath: out))
    case "apps":      exit(cmdApps(serial: serial))
    case "info":      exit(cmdInfo(serial: serial))
    default:
        FileHandle.standardError.write("unknown command: \(command)\n\n".data(using: .utf8)!)
        print(help)
        exit(2)
    }
} catch let e as UsageError {
    FileHandle.standardError.write("\(e)\n(see --help)\n".data(using: .utf8)!)
    exit(2)
}
