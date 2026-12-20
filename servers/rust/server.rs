//! Phone Control Hub — Rust backend (Core API CLI controller).
//!
//! Implements the Core API command set from docs/API.md as an executable
//! (`adbctl`) instead of an HTTP server: `devices`, `shell`, `tap`, `swipe`,
//! `key`, `text`, `screenshot`, `apps`, `info`.
//!
//! Build & run (Rust 1.70+, no external crates):
//!   cargo build --release
//!   ./target/release/adbctl devices
//!   ./target/release/adbctl tap -s emulator-5554 540 1200
//!
//! Exit codes: 0 = success, 1 = ADB/device failure, 2 = usage error.

use std::env;
use std::process::{Command, Stdio};

const HELP: &str = "\
Phone Control Hub (rust) — Core API CLI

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

OPTIONS:
    -s SERIAL   Target device serial (required except for `devices`)
    -h, --help  Show this help

EXAMPLES:
    adbctl devices
    adbctl info -s emulator-5554
    adbctl shell -s emulator-5554 \"dumpsys battery\"
    adbctl tap -s emulator-5554 540 1200
";

fn main() {
    let args: Vec<String> = env::args().skip(1).collect();
    if args.is_empty() || args.iter().any(|a| a == "-h" || a == "--help") {
        print!("{HELP}");
        std::process::exit(if args.is_empty() { 2 } else { 0 });
    }

    let command = args[0].clone();
    // Split remaining args into flags (-s value) and positionals
    let mut serial: Option<String> = None;
    let mut positional: Vec<String> = Vec::new();
    let mut i = 1;
    while i < args.len() {
        if args[i] == "-s" {
            if i + 1 >= args.len() {
                die_usage("-s requires a serial value");
            }
            serial = Some(args[i + 1].clone());
            i += 2;
        } else {
            positional.push(args[i].clone());
            i += 1;
        }
    }

    let serial = match serial {
        Some(s) => s,
        None if command == "devices" => String::new(),
        None => die_usage(&format!("`{command}` requires -s SERIAL (see --help)")),
    };

    let code = match command.as_str() {
        "devices" => cmd_devices(),
        "shell" => need_args(&positional, 1, "shell -s SERIAL <command>")
            .then(|| cmd_shell(&serial, &positional.join(" ")))
            .unwrap_or(2),
        "tap" => need_args(&positional, 2, "tap -s SERIAL <x> <y>")
            .then(|| {
                let x = parse_i(&positional[0], "x")?;
                let y = parse_i(&positional[1], "y")?;
                cmd_shell(&serial, &format!("input tap {x} {y}"))
            })
            .unwrap_or(2),
        "swipe" => {
            if positional.len() < 4 || positional.len() > 5 {
                die_usage("swipe -s SERIAL <x1> <y1> <x2> <y2> [ms]");
            }
            let x1 = parse_i(&positional[0], "x1");
            let y1 = parse_i(&positional[1], "y1");
            let x2 = parse_i(&positional[2], "x2");
            let y2 = parse_i(&positional[3], "y2");
            let dur = if positional.len() == 5 {
                parse_i(&positional[4], "duration")
            } else {
                300
            };
            match (x1, y1, x2, y2, dur) {
                (Ok(x1), Ok(y1), Ok(x2), Ok(y2), Ok(d)) => {
                    cmd_shell(&serial, &format!("input swipe {x1} {y1} {x2} {y2} {d}"))
                }
                _ => 2,
            }
        }
        "key" => need_args(&positional, 1, "key -s SERIAL <keycode>")
            .then(|| {
                parse_i(&positional[0], "keycode")
                    .map(|k| cmd_shell(&serial, &format!("input keyevent {k}")))
                    .unwrap_or(2)
            })
            .unwrap_or(2),
        "text" => need_args(&positional, 1, "text -s SERIAL <text>")
            .then(|| {
                let encoded = urlencode(&positional.join(" "));
                cmd_shell(&serial, &format!("input text '{encoded}'"))
            })
            .unwrap_or(2),
        "screenshot" => need_args(&positional, 1, "screenshot -s SERIAL <out.png>")
            .then(|| cmd_screenshot(&serial, &positional[0]))
            .unwrap_or(2),
        "apps" => cmd_apps(&serial),
        "info" => cmd_info(&serial),
        other => {
            eprintln!("unknown command: {other}\n");
            print!("{HELP}");
            2
        }
    };

    std::process::exit(code);
}

// ---------------------------------------------------------------------------
// Command implementations — each prints human-readable output and returns an
// exit code (0 ok / 1 adb failure / 2 usage).
// ---------------------------------------------------------------------------

fn run_adb(args: &[&str]) -> Result<String, String> {
    let out = Command::new("adb")
        .args(args)
        .stderr(Stdio::piped())
        .output()
        .map_err(|_| "adb binary not found on PATH".to_string())?;
    let stdout = String::from_utf8_lossy(&out.stdout).to_string();
    if !out.status.success() && stdout.is_empty() {
        let err = String::from_utf8_lossy(&out.stderr).trim().to_string();
        return Err(if err.is_empty() {
            format!("adb exited with code {}", out.status.code().unwrap_or(-1))
        } else {
            err
        });
    }
    Ok(stdout)
}

fn cmd_devices() -> i32 {
    match run_adb(&["devices"]) {
        Ok(out) => {
            println!("serial\tstate");
            for line in out.lines().skip(1) {
                let mut parts = line.split_whitespace();
                if let (Some(serial), Some(state)) = (parts.next(), parts.next()) {
                    println!("{serial}\t{state}");
                }
            }
            0
        }
        Err(e) => { eprintln!("adb error: {e}"); 1 }
    }
}

fn cmd_shell(serial: &str, command: &str) -> i32 {
    match run_adb(&["-s", serial, "shell", command]) {
        Ok(out) => { print!("{out}"); 0 }
        Err(e) => { eprintln!("adb error: {e}"); 1 }
    }
}

fn cmd_screenshot(serial: &str, out_path: &str) -> i32 {
    let png = match Command::new("adb")
        .args(["-s", serial, "shell", "screencap -p"])
        .stderr(Stdio::null())
        .output()
    {
        Ok(o) if !o.stdout.is_empty() => o.stdout,
        Ok(_) => { eprintln!("adb error: empty screenshot (device protected or offline?)"); return 1; }
        Err(_) => { eprintln!("adb error: adb binary not found on PATH"); return 1; }
    };
    match std::fs::write(out_path, &png) {
        Ok(_) => { println!("saved {out_path} ({} bytes)", png.len()); 0 }
        Err(e) => { eprintln!("write error: {e}"); 1 }
    }
}

fn cmd_apps(serial: &str) -> i32 {
    match run_adb(&["-s", serial, "shell", "pm list packages -f"]) {
        Ok(out) => {
            println!("package\tapk_path");
            for line in out.lines() {
                let line = line.trim();
                if let Some(rest) = line.strip_prefix("package:") {
                    if let Some(idx) = rest.rfind('=') {
                        println!("{}\t{}", &rest[idx + 1..], &rest[..idx]);
                    }
                }
            }
            0
        }
        Err(e) => { eprintln!("adb error: {e}"); 1 }
    }
}

fn cmd_info(serial: &str) -> i32 {
    match run_adb(&["-s", serial, "shell", "getprop"]) {
        Ok(out) => {
            for line in out.lines() {
                let line = line.trim();
                // [ro.product.model]: [Pixel 6]
                if line.starts_with('[') {
                    if let Some(close) = line.find("]: ") {
                        let key = &line[1..close];
                        let value = line[close + 3..].trim_matches(|c| c == '[' || c == ']');
                        println!("{key}: {value}");
                    }
                }
            }
            0
        }
        Err(e) => { eprintln!("adb error: {e}"); 1 }
    }
}

// ---------------------------------------------------------------------------
// Small helpers
// ---------------------------------------------------------------------------

fn urlencode(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for byte in s.bytes() {
        match byte {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'_' | b'.' | b'~' => {
                out.push(byte as char)
            }
            _ => out.push_str(&format!("%{byte:02X}")),
        }
    }
    out
}

fn need_args(args: &[String], min: usize, usage: &str) -> bool {
    if args.len() < min {
        eprintln!("missing arguments\nusage: adbctl {usage}");
        return false;
    }
    true
}

fn parse_i(s: &str, name: &str) -> Result<i64, ()> {
    s.parse::<i64>().map_err(|_| {
        eprintln!("'{name}' must be an integer, got '{s}'");
    })
}

fn die_usage(msg: &str) -> ! {
    eprintln!("usage error: {msg}\nsee --help for details");
    std::process::exit(2);
}
