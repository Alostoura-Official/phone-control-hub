#!/usr/bin/env node
/**
 * Phone Control Hub — Node.js backend.
 *
 * Implements the unified REST API (docs/API.md) with zero external
 * dependencies: only the Node.js standard library + the `adb` binary on PATH.
 *
 * Usage:
 *   node server.js [--port 8080] [--host 127.0.0.1] [--token SECRET]
 */
"use strict";

const http = require("http");
const { spawnSync } = require("child_process");

const VERSION = "1.0.0";
const START = Date.now();
const ADB_TIMEOUT = 30_000; // ms per adb invocation

// ---------------------------------------------------------------------------
// CLI args
// ---------------------------------------------------------------------------
function parseArgs() {
  const args = { port: 8080, host: "127.0.0.1", token: null };
  const argv = process.argv.slice(2);
  for (let i = 0; i < argv.length; i++) {
    switch (argv[i]) {
      case "-p": case "--port":  args.port = parseInt(argv[++i], 10); break;
      case "--host": case "--bind": args.host = argv[++i]; break;
      case "--token": args.token = argv[++i]; break;
      case "--help": case "-h":
        console.log("Usage: node server.js [--port 8080] [--host 127.0.0.1] [--token SECRET]");
        process.exit(0);
      default:
        console.error(`Unknown flag: ${argv[i]}`);
        process.exit(1);
    }
  }
  return args;
}

// ---------------------------------------------------------------------------
// ADB helpers
// ---------------------------------------------------------------------------
function adb(args, opts = {}) {
  const res = spawnSync("adb", args, {
    timeout: ADB_TIMEOUT,
    maxBuffer: 64 * 1024 * 1024,
    encoding: opts.binary ? undefined : "utf8",
  });
  if (res.error) {
    if (res.error.code === "ENOENT") throw new Error("adb binary not found on PATH");
    throw new Error(res.error.message);
  }
  const out = opts.binary ? res.stdout : String(res.stdout || "");
  if (res.status !== 0 && !out) {
    throw new Error(String(res.stderr || "").trim() || `adb exited with code ${res.status}`);
  }
  return out;
}

function adbShell(serial, command, opts = {}) {
  return adb(["-s", serial, "shell", command], opts);
}

// ---------------------------------------------------------------------------
// Validation helpers
// ---------------------------------------------------------------------------
function intArg(body, key, lo = 0, hi = 100000) {
  const v = body[key];
  if (!Number.isInteger(v) || v < lo || v > hi) {
    throw Object.assign(new Error(`'${key}' must be an integer in [${lo}, ${hi}]`), { code: 400 });
  }
  return v;
}
function pkgArg(body) {
  const pkg = body.package || "";
  if (!/^[A-Za-z0-9._]+$/.test(pkg)) {
    throw Object.assign(new Error("'package' must be a valid package name"), { code: 400 });
  }
  return pkg;
}
function apkArg(body) {
  const p = body.apk_path || "";
  if (!p.startsWith("/") || /[;&|`$><\s]/.test(p)) {
    throw Object.assign(new Error("'apk_path' must be an absolute path without shell metacharacters"), { code: 400 });
  }
  return p;
}
function bad(msg) { return Object.assign(new Error(msg), { code: 400 }); }

// ---------------------------------------------------------------------------
// Handlers
// ---------------------------------------------------------------------------
const handlers = [
  ["GET",  /^\/api\/health$/, (m, q, b) => ({
    status: "ok",
    uptime: Math.round((Date.now() - START) / 10) / 100,
    version: VERSION,
  })],

  ["GET",  /^\/api\/devices$/, () => {
    const out = adb(["devices"]);
    const devices = [];
    for (const line of out.split("\n").slice(1)) {
      const parts = line.trim().split(/\s+/);
      if (parts.length >= 2) devices.push({ serial: parts[0], state: parts[1] });
    }
    return { devices, count: devices.length };
  }],

  ["GET",  /^\/api\/device\/([^/]+)\/info$/, (m) => {
    const info = {};
    const out = adbShell(m[1], "getprop");
    for (const line of out.split("\n")) {
      const mm = line.match(/^\[(.+?)\]:\s*\[(.*?)\]\s*$/);
      if (mm) info[mm[1]] = mm[2];
    }
    return { serial: m[1], info };
  }],

  ["POST", /^\/api\/device\/([^/]+)\/shell$/, (m, q, b) => {
    const command = String(b.command || "").trim();
    if (!command) throw bad("'command' must be a non-empty string");
    return { success: true, output: adbShell(m[1], command) };
  }],

  ["POST", /^\/api\/device\/([^/]+)\/tap$/, (m, q, b) => {
    adbShell(m[1], `input tap ${intArg(b, "x")} ${intArg(b, "y")}`);
    return { success: true };
  }],

  ["POST", /^\/api\/device\/([^/]+)\/swipe$/, (m, q, b) => {
    const dur = b.duration ?? 300;
    if (!Number.isInteger(dur) || dur < 0 || dur > 60000) throw bad("'duration' must be 0..60000");
    adbShell(m[1], `input swipe ${intArg(b, "x1")} ${intArg(b, "y1")} ${intArg(b, "x2")} ${intArg(b, "y2")} ${dur}`);
    return { success: true };
  }],

  ["POST", /^\/api\/device\/([^/]+)\/key$/, (m, q, b) => {
    adbShell(m[1], `input keyevent ${intArg(b, "keycode", 0, 999)}`);
    return { success: true };
  }],

  ["POST", /^\/api\/device\/([^/]+)\/text$/, (m, q, b) => {
    const text = b.text;
    if (typeof text !== "string" || !text) throw bad("'text' must be a non-empty string");
    adbShell(m[1], `input text '${encodeURIComponent(text)}'`);
    return { success: true };
  }],

  ["GET",  /^\/api\/device\/([^/]+)\/screenshot$/, (m) => {
    const png = adbShell(m[1], "screencap -p", { binary: true });
    if (!png || !png.length) throw new Error("empty screenshot (device protected or offline?)");
    return {
      success: true,
      image_base64: Buffer.from(png).toString("base64"),
      size: png.length,
    };
  }],

  ["GET",  /^\/api\/device\/([^/]+)\/apps$/, (m) => {
    const out = adbShell(m[1], "pm list packages -f");
    const apps = [];
    for (const line of out.split("\n")) {
      const mm = line.trim().match(/^package:(.+)=([A-Za-z0-9._]+)$/);
      if (mm) apps.push({ package: mm[2], apk_path: mm[1] });
    }
    apps.sort((a, b2) => a.package.localeCompare(b2.package));
    return { apps, count: apps.length };
  }],

  ["POST", /^\/api\/device\/([^/]+)\/app\/start$/, (m, q, b) => {
    const pkg = pkgArg(b);
    const out = adbShell(m[1], `monkey -p ${pkg} -c android.intent.category.LAUNCHER 1`);
    return { success: true, output: out.trim() };
  }],

  ["POST", /^\/api\/device\/([^/]+)\/app\/stop$/, (m, q, b) => {
    adbShell(m[1], `am force-stop ${pkgArg(b)}`);
    return { success: true };
  }],

  ["POST", /^\/api\/device\/([^/]+)\/app\/install$/, (m, q, b) => {
    const out = adb(["-s", m[1], "install", "-r", apkArg(b)]);
    if (!/success/i.test(out)) throw new Error(out.trim() || "install failed");
    return { success: true, output: out.trim() };
  }],

  ["POST", /^\/api\/device\/([^/]+)\/app\/uninstall$/, (m, q, b) => {
    const out = adb(["-s", m[1], "uninstall", pkgArg(b)]);
    if (!/success/i.test(out)) throw new Error(out.trim() || "uninstall failed");
    return { success: true, output: out.trim() };
  }],

  ["POST", /^\/api\/device\/([^/]+)\/battery$/, (m) => {
    const out = adbShell(m[1], "dumpsys battery");
    const battery = {};
    for (const line of out.split("\n")) {
      const mm = line.match(/^\s*(\w[\w ]*?)\s*:\s*(.+?)\s*$/);
      if (mm && ["level", "status", "powered", "health", "temperature", "voltage"].includes(mm[1].toLowerCase())) {
        battery[mm[1].toLowerCase()] = mm[2];
      }
    }
    return { success: true, battery };
  }],

  ["POST", /^\/api\/device\/([^/]+)\/wifi$/, (m) => {
    const enabled = adbShell(m[1], "settings get global wifi_on").trim();
    const wifi = { enabled };
    try {
      const info = adbShell(m[1], "dumpsys wifi | grep -m1 'mWifiInfo'").trim();
      const ssid = info.match(/SSID:\s*([^,\s]+)/);
      if (ssid) wifi.ssid = ssid[1];
    } catch (_) { /* best effort on older Androids */ }
    return { success: true, wifi };
  }],
];

// ---------------------------------------------------------------------------
// Server
// ---------------------------------------------------------------------------
const args = parseArgs();

const server = http.createServer((req, res) => {
  const send = (code, payload) => {
    const data = JSON.stringify(payload);
    res.writeHead(code, {
      "Content-Type": "application/json; charset=utf-8",
      "Content-Length": Buffer.byteLength(data),
      "Access-Control-Allow-Origin": "*",
      "Access-Control-Allow-Headers": "Content-Type, Authorization",
      "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    });
    res.end(data);
  };

  if (req.method === "OPTIONS") return send(204, {});

  if (args.token && req.headers.authorization !== `Bearer ${args.token}`) {
    return send(401, { error: "unauthorized" });
  }

  const path = new URL(req.url, "http://x").pathname;
  let body = null;
  let bodyRead = req.method === "POST" ? new Promise((resolve) => {
    let raw = "";
    req.on("data", (c) => { raw += c; if (raw.length > 10e6) req.destroy(); });
    req.on("end", () => {
      if (!raw) return resolve({});
      try { resolve(JSON.parse(raw)); } catch { resolve(bad("request body is not valid JSON")); }
    });
  }) : Promise.resolve(null);

  bodyRead.then((b) => {
    if (b instanceof Error) return send(400, { error: "invalid_request", detail: b.message });
    body = b;
    for (const [method, pattern, handler] of handlers) {
      if (method !== req.method) continue;
      const m = path.match(pattern);
      if (!m) continue;
      try {
        return send(200, handler(m, null, body ?? {}));
      } catch (e) {
        if (e.code === 400) return send(400, { error: "invalid_request", detail: e.message });
        return send(500, { error: "adb_error", output: String(e.message || e) });
      }
    }
    send(404, { error: "not_found" });
  });
});

server.listen(args.port, args.host, () => {
  console.log(`Phone Control Hub (node) v${VERSION}`);
  console.log(`  listening : http://${args.host}:${args.port}`);
  console.log(`  auth      : ${args.token ? "bearer token" : "DISABLED (no --token)"}`);
  console.log("  dashboard : open ../dashboard/dashboard.html and connect");
});
