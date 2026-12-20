/**
 * Phone Control Hub — TypeScript backend.
 *
 * Implements the unified REST API (docs/API.md) with zero external
 * runtime dependencies: only the Node.js standard library + `adb` on PATH.
 *
 * Run (no build step needed):
 *   npx tsx server.ts --port 8080 --token mysecret
 *
 * Or compile once and run the JS output:
 *   npm i -g typescript   (or: npm i -D typescript)
 *   tsc server.ts         # emits server.js
 *   node server.js --port 8080 --token mysecret
 */
import * as http from "http";
import { spawnSync } from "child_process";

const VERSION = "1.0.0";
const START = Date.now();
const ADB_TIMEOUT = 30_000;

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------
interface Body { [k: string]: unknown }
interface HandlerCtx { serial: string }
type Handler = (ctx: HandlerCtx, body: Body) => Record<string, unknown>;

class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

// ---------------------------------------------------------------------------
// CLI args
// ---------------------------------------------------------------------------
function parseArgs(): { port: number; host: string; token: string | null } {
  const out = { port: 8080, host: "127.0.0.1", token: null as string | null };
  const argv = process.argv.slice(2);
  for (let i = 0; i < argv.length; i++) {
    switch (argv[i]) {
      case "-p": case "--port": out.port = parseInt(argv[++i], 10); break;
      case "--host": case "--bind": out.host = argv[++i]; break;
      case "--token": out.token = argv[++i]; break;
      default:
        console.error(`Unknown flag: ${argv[i]}`);
        process.exit(1);
    }
  }
  return out;
}

// ---------------------------------------------------------------------------
// ADB helpers
// ---------------------------------------------------------------------------
function adb(args: string[], opts: { binary?: boolean } = {}): string | Buffer {
  const res = spawnSync("adb", args, {
    timeout: ADB_TIMEOUT,
    maxBuffer: 64 * 1024 * 1024,
    encoding: opts.binary ? undefined : "utf8",
  });
  if (res.error) {
    throw new ApiError(500,
      res.error.code === "ENOENT" ? "adb binary not found on PATH" : res.error.message);
  }
  const out = opts.binary ? res.stdout : String(res.stdout ?? "");
  if (res.status !== 0 && !out) {
    throw new ApiError(500, String(res.stderr ?? "").trim() || `adb exited with code ${res.status}`);
  }
  return out;
}

function adbShell(serial: string, command: string, opts: { binary?: boolean } = {}): string | Buffer {
  return adb(["-s", serial, "shell", command], opts);
}

// ---------------------------------------------------------------------------
// Validation
// ---------------------------------------------------------------------------
function intArg(b: Body, key: string, lo = 0, hi = 100000): number {
  const v = b[key];
  if (typeof v !== "number" || !Number.isInteger(v) || v < lo || v > hi) {
    throw new ApiError(400, `'${key}' must be an integer in [${lo}, ${hi}]`);
  }
  return v;
}
function pkgArg(b: Body): string {
  const pkg = String(b.package ?? "");
  if (!/^[A-Za-z0-9._]+$/.test(pkg)) throw new ApiError(400, "'package' must be a valid package name");
  return pkg;
}
function apkArg(b: Body): string {
  const p = String(b.apk_path ?? "");
  if (!p.startsWith("/") || /[;&|`$><\s]/.test(p)) {
    throw new ApiError(400, "'apk_path' must be an absolute path without shell metacharacters");
  }
  return p;
}
function textArg(b: Body): string {
  const t = b.text;
  if (typeof t !== "string" || !t) throw new ApiError(400, "'text' must be a non-empty string");
  return t;
}

// ---------------------------------------------------------------------------
// Route table: [method, regex, needsBody, handler]
// ---------------------------------------------------------------------------
type Route = [string, RegExp, boolean, Handler];
const ROUTES: Route[] = [
  ["GET", /^\/api\/health$/, false, () => ({
    status: "ok",
    uptime: Math.round((Date.now() - START) / 10) / 100,
    version: VERSION,
  })],

  ["GET", /^\/api\/devices$/, false, () => {
    const out = String(adb(["devices"]));
    const devices: { serial: string; state: string }[] = [];
    for (const line of out.split("\n").slice(1)) {
      const parts = line.trim().split(/\s+/);
      if (parts.length >= 2) devices.push({ serial: parts[0], state: parts[1] });
    }
    return { devices, count: devices.length };
  }],

  ["GET", /^\/api\/device\/([^/]+)\/info$/, false, ({ serial }) => {
    const info: Record<string, string> = {};
    const out = String(adbShell(serial, "getprop"));
    for (const line of out.split("\n")) {
      const m = line.match(/^\[(.+?)\]:\s*\[(.*?)\]\s*$/);
      if (m) info[m[1]] = m[2];
    }
    return { serial, info };
  }],

  ["POST", /^\/api\/device\/([^/]+)\/shell$/, true, ({ serial }, b) => {
    const command = String(b.command ?? "").trim();
    if (!command) throw new ApiError(400, "'command' must be a non-empty string");
    return { success: true, output: String(adbShell(serial, command)) };
  }],

  ["POST", /^\/api\/device\/([^/]+)\/tap$/, true, ({ serial }, b) => {
    adbShell(serial, `input tap ${intArg(b, "x")} ${intArg(b, "y")}`);
    return { success: true };
  }],

  ["POST", /^\/api\/device\/([^/]+)\/swipe$/, true, ({ serial }, b) => {
    const dur = b.duration ?? 300;
    if (typeof dur !== "number" || !Number.isInteger(dur) || dur < 0 || dur > 60000) {
      throw new ApiError(400, "'duration' must be an integer in [0, 60000]");
    }
    adbShell(serial, `input swipe ${intArg(b, "x1")} ${intArg(b, "y1")} ${intArg(b, "x2")} ${intArg(b, "y2")} ${dur}`);
    return { success: true };
  }],

  ["POST", /^\/api\/device\/([^/]+)\/key$/, true, ({ serial }, b) => {
    adbShell(serial, `input keyevent ${intArg(b, "keycode", 0, 999)}`);
    return { success: true };
  }],

  ["POST", /^\/api\/device\/([^/]+)\/text$/, true, ({ serial }, b) => {
    adbShell(serial, `input text '${encodeURIComponent(textArg(b))}'`);
    return { success: true };
  }],

  ["GET", /^\/api\/device\/([^/]+)\/screenshot$/, false, ({ serial }) => {
    const png = adbShell(serial, "screencap -p", { binary: true }) as Buffer;
    if (!png || !png.length) throw new ApiError(500, "empty screenshot (device protected or offline?)");
    return { success: true, image_base64: png.toString("base64"), size: png.length };
  }],

  ["GET", /^\/api\/device\/([^/]+)\/apps$/, false, ({ serial }) => {
    const out = String(adbShell(serial, "pm list packages -f"));
    const apps: { package: string; apk_path: string }[] = [];
    for (const line of out.split("\n")) {
      const m = line.trim().match(/^package:(.+)=([A-Za-z0-9._]+)$/);
      if (m) apps.push({ package: m[2], apk_path: m[1] });
    }
    apps.sort((a, b) => a.package.localeCompare(b.package));
    return { apps, count: apps.length };
  }],

  ["POST", /^\/api\/device\/([^/]+)\/app\/start$/, true, ({ serial }, b) => ({
    success: true,
    output: String(adbShell(serial,
      `monkey -p ${pkgArg(b)} -c android.intent.category.LAUNCHER 1`)).trim(),
  })],

  ["POST", /^\/api\/device\/([^/]+)\/app\/stop$/, true, ({ serial }, b) => {
    adbShell(serial, `am force-stop ${pkgArg(b)}`);
    return { success: true };
  }],

  ["POST", /^\/api\/device\/([^/]+)\/app\/install$/, true, ({ serial }, b) => {
    const out = String(adb(["-s", serial, "install", "-r", apkArg(b)]));
    if (!/success/i.test(out)) throw new ApiError(500, out.trim() || "install failed");
    return { success: true, output: out.trim() };
  }],

  ["POST", /^\/api\/device\/([^/]+)\/app\/uninstall$/, true, ({ serial }, b) => {
    const out = String(adb(["-s", serial, "uninstall", pkgArg(b)]));
    if (!/success/i.test(out)) throw new ApiError(500, out.trim() || "uninstall failed");
    return { success: true, output: out.trim() };
  }],

  ["POST", /^\/api\/device\/([^/]+)\/battery$/, false, ({ serial }) => {
    const out = String(adbShell(serial, "dumpsys battery"));
    const battery: Record<string, string> = {};
    for (const line of out.split("\n")) {
      const m = line.match(/^\s*(\w[\w ]*?)\s*:\s*(.+?)\s*$/);
      if (m && ["level", "status", "powered", "health", "temperature", "voltage"].includes(m[1].toLowerCase())) {
        battery[m[1].toLowerCase()] = m[2];
      }
    }
    return { success: true, battery };
  }],

  ["POST", /^\/api\/device\/([^/]+)\/wifi$/, false, ({ serial }) => {
    const wifi: Record<string, string> = {
      enabled: String(adbShell(serial, "settings get global wifi_on")).trim(),
    };
    try {
      const info = String(adbShell(serial, "dumpsys wifi | grep -m1 'mWifiInfo'")).trim();
      const ssid = info.match(/SSID:\s*([^,\s]+)/);
      if (ssid) wifi.ssid = ssid[1];
    } catch { /* best effort on older Androids */ }
    return { success: true, wifi };
  }],
];

// ---------------------------------------------------------------------------
// Server
// ---------------------------------------------------------------------------
const args = parseArgs();

http.createServer((req, res) => {
  const send = (code: number, payload: unknown): void => {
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

  if (req.method === "OPTIONS") return void send(204, {});
  if (args.token && req.headers.authorization !== `Bearer ${args.token}`) {
    return void send(401, { error: "unauthorized" });
  }

  const path = new URL(req.url ?? "/", "http://x").pathname;
  const chunks: Buffer[] = [];
  req.on("data", (c: Buffer) => { chunks.push(c); if (chunks.length > 1000) req.destroy(); });
  req.on("end", () => {
    let body: Body = {};
    const raw = Buffer.concat(chunks).toString("utf8");
    if (raw) {
      try { body = JSON.parse(raw); } catch {
        return void send(400, { error: "invalid_request", detail: "request body is not valid JSON" });
      }
    }
    for (const [method, pattern, needsBody, handler] of ROUTES) {
      if (method !== req.method) continue;
      const m = path.match(pattern);
      if (!m) continue;
      try {
        return void send(200, handler({ serial: decodeURIComponent(m[1]) }, body));
      } catch (e) {
        if (e instanceof ApiError) {
          const detail = { error: e.status === 400 ? "invalid_request" : "adb_error", detail: undefined as string | undefined, output: undefined as string | undefined };
          if (e.status === 400) detail.detail = e.message; else detail.output = e.message;
          return void send(e.status, detail);
        }
        return void send(500, { error: "adb_error", output: String(e) });
      }
    }
    send(404, { error: "not_found" });
  });
}).listen(args.port, args.host, () => {
  console.log(`Phone Control Hub (typescript) v${VERSION}`);
  console.log(`  listening : http://${args.host}:${args.port}`);
  console.log(`  auth      : ${args.token ? "bearer token" : "DISABLED (no --token)"}`);
});
