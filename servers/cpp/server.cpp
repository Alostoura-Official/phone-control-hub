// Phone Control Hub — C++ backend (Core API CLI controller).
//
// Implements the Core API command set from docs/API.md as an executable
// (`adbctl`) instead of an HTTP server: devices, shell, tap, swipe, key,
// text, screenshot, apps, info.
//
// Build & run (C++17):
//   g++ -std=c++17 -Wall -Wextra -o adbctl server.cpp
//   ./adbctl devices
//   ./adbctl tap -s emulator-5554 540 1200
//
// Exit codes: 0 = success, 1 = ADB/device failure, 2 = usage error.

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

namespace {

constexpr int kExitOk    = 0;
constexpr int kExitAdb   = 1;
constexpr int kExitUsage = 2;

const char* kHelp =
    "Phone Control Hub (c++) — Core API CLI\n"
    "\n"
    "USAGE:\n"
    "    adbctl <COMMAND> [-s SERIAL] [ARGS...]\n"
    "\n"
    "COMMANDS:\n"
    "    devices                        List connected devices\n"
    "    shell   -s SERIAL <command>    Run a shell command on the device\n"
    "    tap     -s SERIAL <x> <y>      Tap the screen\n"
    "    swipe   -s SERIAL <x1> <y1> <x2> <y2> [ms]\n"
    "                                   Swipe gesture (default 300ms)\n"
    "    key     -s SERIAL <keycode>    Press a key (3=HOME 4=BACK 66=ENTER...)\n"
    "    text    -s SERIAL <text>       Type text (URL-encoded automatically)\n"
    "    screenshot -s SERIAL <out.png> Save a screenshot to <out.png>\n"
    "    apps    -s SERIAL              List installed packages\n"
    "    info    -s SERIAL              Show device properties (getprop)\n"
    "\n"
    "EXAMPLES:\n"
    "    adbctl devices\n"
    "    adbctl info -s emulator-5554\n"
    "    adbctl shell -s emulator-5554 \"dumpsys battery\"\n";

// -------------------------------------------------------------------------
// ADB execution
// -------------------------------------------------------------------------
int run_adb(const std::vector<std::string>& args) {
    std::string cmdline = "adb";
    for (const auto& a : args) cmdline += " " + a;
    return std::system(cmdline.c_str());  // adb inherits our stdout/stderr
}

int shell_on_device(const std::string& serial, const std::string& command) {
    return run_adb({"-s", serial, "shell", command});
}

// -------------------------------------------------------------------------
// Helpers
// -------------------------------------------------------------------------
[[noreturn]] void usage_error(const std::string& msg) {
    std::cerr << "usage error: " << msg << "\n(see --help)\n";
    std::exit(kExitUsage);
}

long parse_long(const std::string& s, const std::string& name) {
    try {
        size_t pos = 0;
        long v = std::stol(s, &pos);
        if (pos != s.size()) throw std::invalid_argument("trailing");
        return v;
    } catch (...) {
        usage_error("'" + name + "' must be an integer, got '" + s + "'");
    }
}

std::string urlencode(const std::string& in) {
    static const char* hex = "0123456789ABCDEF";
    std::string out;
    out.reserve(in.size() * 3);
    for (unsigned char c : in) {
        if (std::isalnum(c) || c == '-' || c == '_' || c == '.' || c == '~') {
            out += static_cast<char>(c);
        } else {
            out += '%';
            out += hex[c >> 4];
            out += hex[c & 0xF];
        }
    }
    return out;
}

std::string join(const std::vector<std::string>& parts, char sep) {
    std::string out;
    for (size_t i = 0; i < parts.size(); i++) {
        if (i) out += sep;
        out += parts[i];
    }
    return out;
}

// -------------------------------------------------------------------------
// Commands
// -------------------------------------------------------------------------
int cmd_devices() {
    return run_adb({"devices"}) == 0 ? kExitOk : kExitAdb;
}

int cmd_shell(const std::string& serial, const std::vector<std::string>& args) {
    if (args.empty()) usage_error("shell needs a command");
    return shell_on_device(serial, join(args, ' ')) == 0 ? kExitOk : kExitAdb;
}

int cmd_tap(const std::string& serial, const std::vector<std::string>& args) {
    if (args.size() < 2) usage_error("tap -s SERIAL <x> <y>");
    long x = parse_long(args[0], "x");
    long y = parse_long(args[1], "y");
    return shell_on_device(serial, "input tap " + std::to_string(x) + " " +
                                          std::to_string(y)) == 0
               ? kExitOk
               : kExitAdb;
}

int cmd_swipe(const std::string& serial, const std::vector<std::string>& args) {
    if (args.size() < 4 || args.size() > 5) {
        usage_error("swipe -s SERIAL <x1> <y1> <x2> <y2> [ms]");
    }
    long x1 = parse_long(args[0], "x1");
    long y1 = parse_long(args[1], "y1");
    long x2 = parse_long(args[2], "x2");
    long y2 = parse_long(args[3], "y2");
    long dur = args.size() == 5 ? parse_long(args[4], "duration") : 300;
    std::ostringstream cmd;
    cmd << "input swipe " << x1 << " " << y1 << " " << x2 << " " << y2 << " " << dur;
    return shell_on_device(serial, cmd.str()) == 0 ? kExitOk : kExitAdb;
}

int cmd_key(const std::string& serial, const std::vector<std::string>& args) {
    if (args.empty()) usage_error("key -s SERIAL <keycode>");
    long code = parse_long(args[0], "keycode");
    return shell_on_device(serial, "input keyevent " + std::to_string(code)) == 0
               ? kExitOk
               : kExitAdb;
}

int cmd_text(const std::string& serial, const std::vector<std::string>& args) {
    if (args.empty()) usage_error("text -s SERIAL <text>");
    return shell_on_device(serial, "input text '" + urlencode(join(args, ' ')) + "'") == 0
               ? kExitOk
               : kExitAdb;
}

int cmd_screenshot(const std::string& serial, const std::string& out_path) {
    // exec-out avoids the CRLF mangling that plagues `adb shell` on old devices
    std::string cmd =
        "adb -s '" + serial + "' exec-out screencap -p > '" + out_path + "'";
    if (std::system(cmd.c_str()) != 0) {
        std::cerr << "adb error: screenshot failed (device offline or protected?)\n";
        return kExitAdb;
    }
    std::ifstream f(out_path, std::ios::binary | std::ios::ate);
    if (!f) {
        std::cerr << "write error: cannot open " << out_path << "\n";
        return kExitAdb;
    }
    auto size = f.tellg();
    if (size <= 0) {
        std::cerr << "adb error: empty screenshot (device protected or offline?)\n";
        return kExitAdb;
    }
    std::cout << "saved " << out_path << " (" << size << " bytes)\n";
    return kExitOk;
}

int cmd_apps(const std::string& serial) {
    return shell_on_device(serial, "pm list packages -f") == 0 ? kExitOk : kExitAdb;
}

int cmd_info(const std::string& serial) {
    return shell_on_device(serial, "getprop") == 0 ? kExitOk : kExitAdb;
}

}  // namespace

// -------------------------------------------------------------------------
// main
// -------------------------------------------------------------------------
int main(int argc, char** argv) {
    std::vector<std::string> args(argv + 1, argv + argc);
    if (args.empty()) {
        std::cerr << kHelp;
        return kExitUsage;
    }

    const std::string& command = args[0];
    if (command == "-h" || command == "--help") {
        std::cout << kHelp;
        return kExitOk;
    }

    // split remaining args into -s SERIAL and positionals
    std::string serial;
    std::vector<std::string> pos;
    for (size_t i = 1; i < args.size(); i++) {
        if (args[i] == "-s") {
            if (i + 1 >= args.size()) usage_error("-s requires a serial value");
            serial = args[++i];
        } else {
            pos.push_back(args[i]);
        }
    }

    if (command != "devices" && serial.empty()) {
        usage_error("`" + command + "` requires -s SERIAL");
    }

    if (command == "devices")     return cmd_devices();
    if (command == "shell")       return cmd_shell(serial, pos);
    if (command == "tap")         return cmd_tap(serial, pos);
    if (command == "swipe")       return cmd_swipe(serial, pos);
    if (command == "key")         return cmd_key(serial, pos);
    if (command == "text")        return cmd_text(serial, pos);
    if (command == "screenshot") {
        if (pos.empty()) usage_error("screenshot -s SERIAL <out.png>");
        return cmd_screenshot(serial, pos[0]);
    }
    if (command == "apps")        return cmd_apps(serial);
    if (command == "info")        return cmd_info(serial);

    std::cerr << "unknown command: " << command << "\n\n" << kHelp;
    return kExitUsage;
}
