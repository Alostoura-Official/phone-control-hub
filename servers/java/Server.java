import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Base64;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Phone Control Hub — Java backend.
 *
 * Implements the unified REST API (docs/API.md) using only the JDK standard
 * library (com.sun.net.httpserver) + the {@code adb} binary on PATH.
 * No external dependencies, no build system needed beyond javac.
 *
 * Build &amp; run:
 *   javac Server.java
 *   java Server [--port 8080] [--host 127.0.0.1] [--token SECRET]
 */
public class Server {

    static final String VERSION = "1.0.0";
    static final Instant START = Instant.now();
    static String token = null;

    public static void main(String[] args) throws Exception {
        int port = 8080;
        String host = "127.0.0.1";
        for (int i = 0; i < args.length; i++) {
            switch (args[i]) {
                case "-p": case "--port": port = Integer.parseInt(args[++i]); break;
                case "--host": case "--bind": host = args[++i]; break;
                case "--token": token = args[++i]; break;
                default:
                    System.err.println("Unknown flag: " + args[i]);
                    System.err.println("Usage: java Server [--port 8080] [--host 127.0.0.1] [--token SECRET]");
                    System.exit(1);
            }
        }

        HttpServer server = HttpServer.create(new InetSocketAddress(host, port), 0);
        server.setExecutor(Executors.newCachedThreadPool());
        server.createContext("/", new Router());
        server.start();

        System.out.println("Phone Control Hub (java) v" + VERSION);
        System.out.println("  listening : http://" + host + ":" + port);
        System.out.println("  auth      : " + (token != null ? "bearer token" : "DISABLED (no --token)"));
        System.out.println("  dashboard : open ../dashboard/dashboard.html and connect");
    }

    // =======================================================================
    // Router
    // =======================================================================
    static class Router implements com.sun.net.httpserver.HttpHandler {
        public void handle(HttpExchange ex) throws IOException {
            try {
                cors(ex);
                if ("OPTIONS".equals(ex.getRequestMethod())) { send(ex, 204, Map.of()); return; }

                if (token != null) {
                    List<String> auth = ex.getRequestHeaders().get("Authorization");
                    if (auth == null || auth.isEmpty() || !("Bearer " + token).equals(auth.get(0))) {
                        send(ex, 401, Map.of("error", "unauthorized"));
                        return;
                    }
                }

                String path = ex.getRequestURI().getPath();
                String method = ex.getRequestMethod();
                Map<String, Object> body = method.equals("POST") ? readBody(ex) : Map.of();

                // ---- routes without a serial ----
                if ("GET".equals(method) && "/api/health".equals(path)) {
                    send(ex, 200, Map.of(
                        "status", "ok",
                        "uptime", Duration.between(START, Instant.now()).toMillis() / 100.0,
                        "version", VERSION));
                    return;
                }
                if ("GET".equals(method) && "/api/devices".equals(path)) {
                    List<Map<String, String>> devices = new ArrayList<>();
                    String[] lines = adb("devices").split("\n");
                    for (int i = 1; i < lines.length; i++) {
                        String[] parts = lines[i].trim().split("\\s+");
                        if (parts.length >= 2) {
                            devices.add(Map.of("serial", parts[0], "state", parts[1]));
                        }
                    }
                    send(ex, 200, Map.of("devices", devices, "count", devices.size()));
                    return;
                }

                // ---- /api/device/{serial}/... ----
                Matcher m = Pattern.compile("^/api/device/([^/]+)(/.+)?$").matcher(path);
                if (m.matches()) {
                    String serial = urlDecode(m.group(1));
                    String sub = m.group(2) == null ? "" : m.group(2);
                    Object result = handleDevice(serial, sub, method, body);
                    if (result != null) { send(ex, 200, result); return; }
                }
                send(ex, 404, Map.of("error", "not_found"));
            } catch (BadRequest e) {
                send(ex, 400, Map.of("error", "invalid_request", "detail", e.getMessage()));
            } catch (AdbError e) {
                send(ex, 500, Map.of("error", "adb_error", "output", e.getMessage()));
            } catch (Exception e) {
                send(ex, 500, Map.of("error", "internal", "output", String.valueOf(e.getMessage())));
            }
        }

        Object handleDevice(String serial, String sub, String method, Map<String, Object> body) throws Exception {
            switch (sub) {
                case "/info":
                    if (!"GET".equals(method)) return null;
                    return Map.of("serial", serial, "info", props(adbShell(serial, "getprop")));

                case "/shell":
                    if (!"POST".equals(method)) return null;
                    String command = str(body.get("command")).trim();
                    if (command.isEmpty()) throw new BadRequest("'command' must be a non-empty string");
                    return Map.of("success", true, "output", adbShell(serial, command));

                case "/tap":
                    if (!"POST".equals(method)) return null;
                    adbShell(serial, "input tap " + intArg(body, "x") + " " + intArg(body, "y"));
                    return Map.of("success", true);

                case "/swipe":
                    if (!"POST".equals(method)) return null;
                    int dur = body.get("duration") instanceof Integer ? (Integer) body.get("duration") : 300;
                    if (dur < 0 || dur > 60000) throw new BadRequest("'duration' must be 0..60000");
                    adbShell(serial, String.format("input swipe %d %d %d %d %d",
                        intArg(body, "x1"), intArg(body, "y1"), intArg(body, "x2"), intArg(body, "y2"), dur));
                    return Map.of("success", true);

                case "/key":
                    if (!"POST".equals(method)) return null;
                    adbShell(serial, "input keyevent " + intArg(body, "keycode", 0, 999));
                    return Map.of("success", true);

                case "/text":
                    if (!"POST".equals(method)) return null;
                    String text = str(body.get("text"));
                    if (text.isEmpty()) throw new BadRequest("'text' must be a non-empty string");
                    adbShell(serial, "input text '" + urlencode(text) + "'");
                    return Map.of("success", true);

                case "/screenshot":
                    if (!"GET".equals(method)) return null;
                    byte[] png = adbShellBytes(serial, "screencap -p");
                    if (png.length == 0) throw new AdbError("empty screenshot (device protected or offline?)");
                    Map<String, Object> shot = new LinkedHashMap<>();
                    shot.put("success", true);
                    shot.put("image_base64", Base64.getEncoder().encodeToString(png));
                    shot.put("size", png.length);
                    return shot;

                case "/apps":
                    if (!"GET".equals(method)) return null;
                    List<Map<String, String>> apps = new ArrayList<>();
                    Pattern apkRe = Pattern.compile("^package:(.+)=(\\w[\\w.]*)$");
                    for (String line : adbShell(serial, "pm list packages -f").split("\n")) {
                        Matcher mm = apkRe.matcher(line.trim());
                        if (mm.matches()) {
                            apps.add(Map.of("package", mm.group(2), "apk_path", mm.group(1)));
                        }
                    }
                    apps.sort((a, b) -> a.get("package").compareTo(b.get("package")));
                    return Map.of("apps", apps, "count", apps.size());

                case "/app/start":
                    if (!"POST".equals(method)) return null;
                    String out = adbShell(serial, "monkey -p " + pkgArg(body)
                        + " -c android.intent.category.LAUNCHER 1");
                    return Map.of("success", true, "output", out.trim());

                case "/app/stop":
                    if (!"POST".equals(method)) return null;
                    adbShell(serial, "am force-stop " + pkgArg(body));
                    return Map.of("success", true);

                case "/app/install":
                    if (!"POST".equals(method)) return null;
                    String inst = adb("-s", serial, "install", "-r", apkArg(body));
                    if (!inst.toLowerCase().contains("success")) {
                        throw new AdbError(inst.trim().isEmpty() ? "install failed" : inst.trim());
                    }
                    return Map.of("success", true, "output", inst.trim());

                case "/app/uninstall":
                    if (!"POST".equals(method)) return null;
                    String un = adb("-s", serial, "uninstall", pkgArg(body));
                    if (!un.toLowerCase().contains("success")) {
                        throw new AdbError(un.trim().isEmpty() ? "uninstall failed" : un.trim());
                    }
                    return Map.of("success", true, "output", un.trim());

                case "/battery":
                    if (!"POST".equals(method)) return null;
                    Map<String, String> battery = new LinkedHashMap<>();
                    Pattern kvRe = Pattern.compile("^\\s*(\\w[\\w ]*?)\\s*:\\s*(.+?)\\s*$");
                    for (String line : adbShell(serial, "dumpsys battery").split("\n")) {
                        Matcher mm = kvRe.matcher(line);
                        if (mm.matches()) {
                            String key = mm.group(1).toLowerCase();
                            if (List.of("level", "status", "powered", "health", "temperature", "voltage").contains(key)) {
                                battery.put(key, mm.group(2));
                            }
                        }
                    }
                    return Map.of("success", true, "battery", battery);

                case "/wifi":
                    if (!"POST".equals(method)) return null;
                    Map<String, String> wifi = new LinkedHashMap<>();
                    wifi.put("enabled", adbShell(serial, "settings get global wifi_on").trim());
                    String info = adbShellSafe(serial, "dumpsys wifi | grep -m1 'mWifiInfo'");
                    Matcher ssid = Pattern.compile("SSID:\\s*([^,\\s]+)").matcher(info);
                    if (ssid.find()) wifi.put("ssid", ssid.group(1));
                    return Map.of("success", true, "wifi", wifi);

                default:
                    return null;
            }
        }
    }

    // =======================================================================
    // Errors & validation
    // =======================================================================
    static class BadRequest extends Exception { BadRequest(String m) { super(m); } }
    static class AdbError extends Exception { AdbError(String m) { super(m); } }

    static String str(Object o) { return o == null ? "" : String.valueOf(o); }

    static int intArg(Map<String, Object> body, String key) throws BadRequest {
        return intArg(body, key, 0, 100_000);
    }
    static int intArg(Map<String, Object> body, String key, int lo, int hi) throws BadRequest {
        Object v = body.get(key);
        if (!(v instanceof Integer) || (Integer) v < lo || (Integer) v > hi) {
            throw new BadRequest("'" + key + "' must be an integer in [" + lo + ", " + hi + "]");
        }
        return (Integer) v;
    }
    static String pkgArg(Map<String, Object> body) throws BadRequest {
        String pkg = str(body.get("package"));
        if (!pkg.matches("[A-Za-z0-9._]+")) throw new BadRequest("'package' must be a valid package name");
        return pkg;
    }
    static String apkArg(Map<String, Object> body) throws BadRequest {
        String p = str(body.get("apk_path"));
        if (!p.startsWith("/") || p.matches(".*[;&|`$><\\s].*")) {
            throw new BadRequest("'apk_path' must be an absolute path without shell metacharacters");
        }
        return p;
    }

    // =======================================================================
    // ADB process helpers
    // =======================================================================
    static String adb(String... args) throws AdbError {
        return new String(adbBytes(args), StandardCharsets.UTF_8);
    }

    static byte[] adbBytes(String... args) throws AdbError {
        List<String> cmd = new ArrayList<>();
        cmd.add("adb");
        cmd.addAll(List.of(args));
        try {
            Process p = new ProcessBuilder(cmd).start();
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            try (InputStream stdout = p.getInputStream()) { stdout.transferTo(out); }
            boolean done = p.waitFor(30, TimeUnit.SECONDS);
            if (!done) { p.destroyForcibly(); throw new AdbError("adb command timed out"); }
            if (p.exitValue() != 0 && out.size() == 0) {
                String err = new String(p.getErrorStream().readAllBytes(), StandardCharsets.UTF_8).trim();
                throw new AdbError(err.isEmpty() ? "adb exited with code " + p.exitValue() : err);
            }
            return out.toByteArray();
        } catch (IOException e) {
            throw new AdbError("adb binary not found on PATH");
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new AdbError("interrupted");
        }
    }

    static String adbShell(String serial, String command) throws AdbError {
        return adb("-s", serial, "shell", command);
    }
    static byte[] adbShellBytes(String serial, String command) throws AdbError {
        return adbBytes("-s", serial, "shell", command);
    }
    static String adbShellSafe(String serial, String command) {
        try { return adbShell(serial, command); } catch (AdbError e) { return ""; }
    }

    // =======================================================================
    // Parsing / JSON / HTTP plumbing
    // =======================================================================
    static Map<String, String> props(String getpropOut) {
        Map<String, String> info = new LinkedHashMap<>();
        Pattern re = Pattern.compile("^\\[(.+?)\\]:\\s*\\[(.*?)\\]\\s*$");
        for (String line : getpropOut.split("\n")) {
            Matcher m = re.matcher(line.trim());
            if (m.matches()) info.put(m.group(1), m.group(2));
        }
        return info;
    }

    static Map<String, Object> readBody(HttpExchange ex) throws IOException {
        byte[] raw = ex.getRequestBody().readAllBytes();
        if (raw.length == 0) return new HashMap<>();
        try {
            return Json.parseObject(new String(raw, StandardCharsets.UTF_8));
        } catch (Exception e) {
            throw new IOException("bad json");
        }
    }

    static void cors(HttpExchange ex) {
        ex.getResponseHeaders().set("Access-Control-Allow-Origin", "*");
        ex.getResponseHeaders().set("Access-Control-Allow-Headers", "Content-Type, Authorization");
        ex.getResponseHeaders().set("Access-Control-Allow-Methods", "GET, POST, OPTIONS");
    }

    static void send(HttpExchange ex, int code, Object payload) throws IOException {
        byte[] data = Json.serialize(payload).getBytes(StandardCharsets.UTF_8);
        ex.getResponseHeaders().set("Content-Type", "application/json; charset=utf-8");
        ex.sendResponseHeaders(code, code == 204 ? -1 : data.length);
        try (OutputStream os = ex.getResponseBody()) {
            if (code != 204) os.write(data);
        }
    }

    static String urlDecode(String s) {
        return java.net.URLDecoder.decode(s, StandardCharsets.UTF_8);
    }
    static String urlencode(String s) {
        return java.net.URLEncoder.encode(s, StandardCharsets.UTF_8).replace("+", "%20");
    }

    // =======================================================================
    // Minimal JSON serializer + parser (JDK-only, no dependencies)
    // =======================================================================
    static final class Json {
        static String serialize(Object o) {
            StringBuilder sb = new StringBuilder();
            write(sb, o);
            return sb.toString();
        }

        @SuppressWarnings("unchecked")
        static void write(StringBuilder sb, Object o) {
            if (o == null) { sb.append("null"); return; }
            if (o instanceof String || o instanceof Character) { string(sb, o.toString()); return; }
            if (o instanceof Double || o instanceof Float) {
                double d = ((Number) o).doubleValue();
                if (d == Math.floor(d)) sb.append((long) d); else sb.append(d);
                return;
            }
            if (o instanceof Number || o instanceof Boolean) { sb.append(o); return; }
            if (o instanceof Map) {
                sb.append('{');
                boolean first = true;
                for (Map.Entry<String, Object> e : ((Map<String, Object>) o).entrySet()) {
                    if (!first) sb.append(',');
                    first = false;
                    string(sb, e.getKey());
                    sb.append(':');
                    write(sb, e.getValue());
                }
                sb.append('}');
                return;
            }
            if (o instanceof Iterable) {
                sb.append('[');
                boolean first = true;
                for (Object item : (Iterable<?>) o) {
                    if (!first) sb.append(',');
                    first = false;
                    write(sb, item);
                }
                sb.append(']');
                return;
            }
            string(sb, String.valueOf(o));
        }

        static void string(StringBuilder sb, String s) {
            sb.append('"');
            for (char c : s.toCharArray()) {
                switch (c) {
                    case '"':  sb.append("\\\""); break;
                    case '\\': sb.append("\\\\"); break;
                    case '\n': sb.append("\\n");  break;
                    case '\r': sb.append("\\r");  break;
                    case '\t': sb.append("\\t");  break;
                    default:
                        if (c < 0x20) sb.append(String.format("\\u%04x", (int) c));
                        else sb.append(c);
                }
            }
            sb.append('"');
        }

        // ---- tiny recursive-descent parser ----
        static Map<String, Object> parseObject(String src) {
            Parser p = new Parser(src);
            p.ws();
            Map<String, Object> out = p.object();
            p.ws();
            if (p.pos != p.src.length()) throw new IllegalArgumentException("trailing data");
            return out;
        }

        static final class Parser {
            final String src;
            int pos = 0;
            Parser(String s) { this.src = s; }
            void ws() { while (pos < src.length() && Character.isWhitespace(src.charAt(pos))) pos++; }
            char peek() { if (pos >= src.length()) throw err(); return src.charAt(pos); }
            RuntimeException err() { return new IllegalArgumentException("bad json at " + pos); }

            Map<String, Object> object() {
                Map<String, Object> out = new LinkedHashMap<>();
                if (peek() != '{') throw err();
                pos++; ws();
                if (peek() == '}') { pos++; return out; }
                while (true) {
                    String key = str();
                    ws(); if (peek() != ':') throw err(); pos++; ws();
                    out.put(key, value());
                    ws();
                    char c = peek();
                    if (c == ',') { pos++; ws(); continue; }
                    if (c == '}') { pos++; return out; }
                    throw err();
                }
            }

            List<Object> array() {
                List<Object> out = new ArrayList<>();
                if (peek() != '[') throw err();
                pos++; ws();
                if (peek() == ']') { pos++; return out; }
                while (true) {
                    out.add(value());
                    ws();
                    char c = peek();
                    if (c == ',') { pos++; ws(); continue; }
                    if (c == ']') { pos++; return out; }
                    throw err();
                }
            }

            Object value() {
                ws();
                char c = peek();
                switch (c) {
                    case '{': return object();
                    case '[': return array();
                    case '"': return str();
                    case 't': expect("true");  return Boolean.TRUE;
                    case 'f': expect("false"); return Boolean.FALSE;
                    case 'n': expect("null");  return null;
                    default:  return number();
                }
            }

            String str() {
                if (peek() != '"') throw err();
                pos++;
                StringBuilder sb = new StringBuilder();
                while (true) {
                    char c = src.charAt(pos++);
                    if (c == '"') return sb.toString();
                    if (c == '\\') {
                        char e = src.charAt(pos++);
                        switch (e) {
                            case 'n': sb.append('\n'); break;
                            case 't': sb.append('\t'); break;
                            case 'r': sb.append('\r'); break;
                            case 'b': sb.append('\b'); break;
                            case 'f': sb.append('\f'); break;
                            case 'u': sb.append((char) Integer.parseInt(src.substring(pos, pos + 4), 16)); pos += 4; break;
                            default:  sb.append(e);
                        }
                    } else sb.append(c);
                }
            }

            Object number() {
                int start = pos;
                while (pos < src.length() && "+-0123456789.eE".indexOf(src.charAt(pos)) >= 0) pos++;
                String tok = src.substring(start, pos);
                if (tok.isEmpty()) throw err();
                if (tok.contains(".") || tok.contains("e") || tok.contains("E")) return Double.parseDouble(tok);
                long l = Long.parseLong(tok);
                if (l >= Integer.MIN_VALUE && l <= Integer.MAX_VALUE) return (int) l;
                return l;
            }

            void expect(String lit) {
                if (!src.startsWith(lit, pos)) throw err();
                pos += lit.length();
            }
        }
    }
}
