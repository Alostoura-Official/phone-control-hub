import com.sun.net.httpserver.HttpExchange
import com.sun.net.httpserver.HttpServer
import java.net.InetSocketAddress
import java.net.URLDecoder
import java.net.URLEncoder
import java.util.Base64
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import kotlin.math.floor

/**
 * Phone Control Hub — Kotlin backend.
 *
 * Implements the unified REST API (docs/API.md) using only the JDK standard
 * library + the `adb` binary on PATH. No external dependencies.
 *
 * Build & run:
 *   kotlinc server.kt -include-runtime -d server.jar
 *   java -jar server.jar [--port 8080] [--host 127.0.0.1] [--token SECRET]
 *
 * One-shot run without a local compiler (needs kotlinc on PATH):
 *   kotlinc -script server.kts -- --port 8080   (see server.kts variant note in README)
 */
object Server {
    const val VERSION = "1.0.0"
    val START = System.nanoTime()
    var token: String? = null

    // =======================================================================
    // Errors
    // =======================================================================
    class BadRequest(msg: String) : Exception(msg)
    class AdbError(msg: String) : Exception(msg)

    // =======================================================================
    // ADB helpers
    // =======================================================================
    fun adb(vararg args: String): String = String(adbBytes(*args), Charsets.UTF_8)

    fun adbBytes(vararg args: String): ByteArray {
        val cmd = listOf("adb") + args.toList()
        try {
            val p = ProcessBuilder(cmd).start()
            val out = p.inputStream.readBytes()
            if (!p.waitFor(30, TimeUnit.SECONDS)) {
                p.destroyForcibly(); throw AdbError("adb command timed out")
            }
            if (p.exitValue() != 0 && out.isEmpty()) {
                val err = String(p.errorStream.readBytes(), Charsets.UTF_8).trim()
                throw AdbError(err.ifEmpty { "adb exited with code ${p.exitValue()}" })
            }
            return out
        } catch (e: java.io.IOException) {
            throw AdbError("adb binary not found on PATH")
        }
    }

    fun adbShell(serial: String, command: String): String = adb("-s", serial, "shell", command)
    fun adbShellBytes(serial: String, command: String): ByteArray = adbBytes("-s", serial, "shell", command)
    fun adbShellSafe(serial: String, command: String): String =
        try { adbShell(serial, command) } catch (_: AdbError) { "" }

    // =======================================================================
    // Validation
    // =======================================================================
    @Suppress("UNCHECKED_CAST")
    fun intArg(body: Map<String, Any?>, key: String, lo: Int = 0, hi: Int = 100_000): Int {
        val v = body[key]
        if (v !is Int || v < lo || v > hi) throw BadRequest("'$key' must be an integer in [$lo, $hi]")
        return v
    }

    fun pkgArg(body: Map<String, Any?>): String {
        val pkg = body["package"]?.toString() ?: ""
        if (!Regex("^[A-Za-z0-9._]+$").matches(pkg)) throw BadRequest("'package' must be a valid package name")
        return pkg
    }

    fun apkArg(body: Map<String, Any?>): String {
        val p = body["apk_path"]?.toString() ?: ""
        if (!p.startsWith("/") || Regex("[;&|`$><\\s]").containsMatchIn(p)) {
            throw BadRequest("'apk_path' must be an absolute path without shell metacharacters")
        }
        return p
    }

    // =======================================================================
    // Device endpoints
    // =======================================================================
    fun handleDevice(serial: String, sub: String, method: String, body: Map<String, Any?>): Any? {
        val isGet = method == "GET"
        val isPost = method == "POST"
        return when (sub) {
            "/info" -> if (!isGet) null else mapOf(
                "serial" to serial,
                "info" to parseGetprop(adbShell(serial, "getprop")))

            "/shell" -> if (!isPost) null else {
                val command = (body["command"]?.toString() ?: "").trim()
                if (command.isEmpty()) throw BadRequest("'command' must be a non-empty string")
                mapOf("success" to true, "output" to adbShell(serial, command))
            }

            "/tap" -> if (!isPost) null else {
                adbShell(serial, "input tap ${intArg(body, "x")} ${intArg(body, "y")}")
                mapOf("success" to true)
            }

            "/swipe" -> if (!isPost) null else {
                val dur = (body["duration"] as? Int) ?: 300
                if (dur < 0 || dur > 60_000) throw BadRequest("'duration' must be 0..60000")
                adbShell(serial, "input swipe ${intArg(body, "x1")} ${intArg(body, "y1")} " +
                        "${intArg(body, "x2")} ${intArg(body, "y2")} $dur")
                mapOf("success" to true)
            }

            "/key" -> if (!isPost) null else {
                adbShell(serial, "input keyevent ${intArg(body, "keycode", 0, 999)}")
                mapOf("success" to true)
            }

            "/text" -> if (!isPost) null else {
                val text = body["text"]?.toString() ?: ""
                if (text.isEmpty()) throw BadRequest("'text' must be a non-empty string")
                val encoded = URLEncoder.encode(text, Charsets.UTF_8).replace("+", "%20")
                adbShell(serial, "input text '$encoded'")
                mapOf("success" to true)
            }

            "/screenshot" -> if (!isGet) null else {
                val png = adbShellBytes(serial, "screencap -p")
                if (png.isEmpty()) throw AdbError("empty screenshot (device protected or offline?)")
                mapOf(
                    "success" to true,
                    "image_base64" to Base64.getEncoder().encodeToString(png),
                    "size" to png.size)
            }

            "/apps" -> if (!isGet) null else {
                val apps = mutableListOf<Map<String, String>>()
                val re = Regex("^package:(.+)=(\\w[\\w.]*)$")
                adbShell(serial, "pm list packages -f").lines().forEach { line ->
                    re.find(line.trim())?.let { apps.add(mapOf("package" to it.groupValues[2], "apk_path" to it.groupValues[1])) }
                }
                apps.sortBy { it["package"] }
                mapOf("apps" to apps, "count" to apps.size)
            }

            "/app/start" -> if (!isPost) null else {
                val out = adbShell(serial, "monkey -p ${pkgArg(body)} -c android.intent.category.LAUNCHER 1")
                mapOf("success" to true, "output" to out.trim())
            }

            "/app/stop" -> if (!isPost) null else {
                adbShell(serial, "am force-stop ${pkgArg(body)}")
                mapOf("success" to true)
            }

            "/app/install" -> if (!isPost) null else {
                val out = adb("-s", serial, "install", "-r", apkArg(body))
                if (!out.contains("success", ignoreCase = true)) {
                    throw AdbError(out.trim().ifEmpty { "install failed" })
                }
                mapOf("success" to true, "output" to out.trim())
            }

            "/app/uninstall" -> if (!isPost) null else {
                val out = adb("-s", serial, "uninstall", pkgArg(body))
                if (!out.contains("success", ignoreCase = true)) {
                    throw AdbError(out.trim().ifEmpty { "uninstall failed" })
                }
                mapOf("success" to true, "output" to out.trim())
            }

            "/battery" -> if (!isPost) null else {
                val battery = linkedMapOf<String, String>()
                val re = Regex("^\\s*(\\w[\\w ]*?)\\s*:\\s*(.+?)\\s*$")
                adbShell(serial, "dumpsys battery").lines().forEach { line ->
                    re.find(line)?.let {
                        val key = it.groupValues[1].lowercase()
                        if (key in listOf("level", "status", "powered", "health", "temperature", "voltage")) {
                            battery[key] = it.groupValues[2]
                        }
                    }
                }
                mapOf("success" to true, "battery" to battery)
            }

            "/wifi" -> if (!isPost) null else {
                val wifi = linkedMapOf("enabled" to adbShell(serial, "settings get global wifi_on").trim())
                val info = adbShellSafe(serial, "dumpsys wifi | grep -m1 'mWifiInfo'")
                Regex("SSID:\\s*([^,\\s]+)").find(info)?.let { wifi["ssid"] = it.groupValues[1] }
                mapOf("success" to true, "wifi" to wifi)
            }

            else -> null
        }
    }

    fun parseGetprop(out: String): Map<String, String> {
        val info = linkedMapOf<String, String>()
        val re = Regex("^\\[(.+?)\\]:\\s*\\[(.*?)\\]\\s*$")
        out.lines().forEach { line -> re.find(line.trim())?.let { info[it.groupValues[1]] = it.groupValues[2] } }
        return info
    }

    // =======================================================================
    // main
    // =======================================================================
    @JvmStatic
    fun main(args: Array<String>) {
        var port = 8080
        var host = "127.0.0.1"
        var i = 0
        while (i < args.size) {
            when (args[i]) {
                "-p", "--port" -> { port = args[++i].toInt() }
                "--host", "--bind" -> { host = args[++i] }
                "--token" -> { token = args[++i] }
                else -> {
                    System.err.println("Unknown flag: ${args[i]}")
                    System.err.println("Usage: java -jar server.jar [--port 8080] [--host 127.0.0.1] [--token SECRET]")
                    kotlin.system.exitProcess(1)
                }
            }
            i++
        }

        val server = HttpServer.create(InetSocketAddress(host, port), 0)
        server.executor = Executors.newCachedThreadPool()
        server.createContext("/") { ex -> route(ex) }
        server.start()

        println("Phone Control Hub (kotlin) v$VERSION")
        println("  listening : http://$host:$port")
        println("  auth      : ${if (token != null) "bearer token" else "DISABLED (no --token)"}")
        println("  dashboard : open ../dashboard/dashboard.html and connect")
    }

    fun route(ex: HttpExchange) {
        try {
            cors(ex)
            if (ex.requestMethod == "OPTIONS") { send(ex, 204, emptyMap<Any, Any>()); return }

            if (token != null && ex.requestHeaders.getFirst("Authorization") != "Bearer $token") {
                send(ex, 401, mapOf("error" to "unauthorized")); return
            }

            val path = ex.requestURI.path
            val method = ex.requestMethod
            val body: Map<String, Any?> = if (method == "POST") readBody(ex) else emptyMap()

            val result: Any? = when {
                method == "GET" && path == "/api/health" -> mapOf(
                    "status" to "ok",
                    "uptime" to floor((System.nanoTime() - START) / 1e8) / 10,
                    "version" to VERSION)

                method == "GET" && path == "/api/devices" -> {
                    val devices = mutableListOf<Map<String, String>>()
                    adb("devices").lines().drop(1).forEach { line ->
                        val parts = line.trim().split(Regex("\\s+"))
                        if (parts.size >= 2) devices.add(mapOf("serial" to parts[0], "state" to parts[1]))
                    }
                    mapOf("devices" to devices, "count" to devices.size)
                }

                else -> {
                    val m = Regex("^/api/device/([^/]+)(/.+)?$").find(path)
                    if (m == null) null
                    else handleDevice(
                        URLDecoder.decode(m.groupValues[1], Charsets.UTF_8),
                        m.groupValues[2].ifEmpty { "" },
                        method, body)
                }
            }

            if (result != null) send(ex, 200, result)
            else send(ex, 404, mapOf("error" to "not_found"))
        } catch (e: BadRequest) {
            send(ex, 400, mapOf("error" to "invalid_request", "detail" to (e.message ?: "")))
        } catch (e: AdbError) {
            send(ex, 500, mapOf("error" to "adb_error", "output" to (e.message ?: "")))
        } catch (e: Exception) {
            send(ex, 500, mapOf("error" to "internal", "output" to (e.message ?: e.toString())))
        }
    }

    // =======================================================================
    // HTTP plumbing + minimal JSON
    // =======================================================================
    fun cors(ex: HttpExchange) {
        ex.responseHeaders.set("Access-Control-Allow-Origin", "*")
        ex.responseHeaders.set("Access-Control-Allow-Headers", "Content-Type, Authorization")
        ex.responseHeaders.set("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
    }

    fun send(ex: HttpExchange, code: Int, payload: Any) {
        val data = Json.serialize(payload).toByteArray(Charsets.UTF_8)
        ex.responseHeaders.set("Content-Type", "application/json; charset=utf-8")
        ex.sendResponseHeaders(code, if (code == 204) -1 else data.size.toLong())
        ex.responseBody.use { if (code != 204) it.write(data) }
    }

    fun readBody(ex: HttpExchange): Map<String, Any?> {
        val raw = ex.requestBody.readBytes().toString(Charsets.UTF_8)
        if (raw.isBlank()) return emptyMap()
        return try {
            Json.parseObject(raw)
        } catch (e: Exception) {
            throw BadRequest("request body is not valid JSON")
        }
    }

    /** Minimal dependency-free JSON writer/parser (mirrors the Java backend's). */
    object Json {
        fun serialize(o: Any?): String = StringBuilder().also { write(it, o) }.toString()

        fun write(sb: StringBuilder, o: Any?) {
            when (o) {
                null -> sb.append("null")
                is String -> string(sb, o)
                is Double -> if (o == floor(o)) sb.append(o.toLong()) else sb.append(o)
                is Float -> write(sb, o.toDouble())
                is Number, is Boolean -> sb.append(o)
                is Map<*, *> -> {
                    sb.append('{')
                    o.entries.forEachIndexed { i, e ->
                        if (i > 0) sb.append(',')
                        string(sb, e.key.toString()); sb.append(':'); write(sb, e.value)
                    }
                    sb.append('}')
                }
                is Iterable<*> -> {
                    sb.append('[')
                    var first = true
                    for (item in o) { if (!first) sb.append(','); first = false; write(sb, item) }
                    sb.append(']')
                }
                else -> string(sb, o.toString())
            }
        }

        fun string(sb: StringBuilder, s: String) {
            sb.append('"')
            for (c in s) when (c) {
                '"' -> sb.append("\\\"")
                '\\' -> sb.append("\\\\")
                '\n' -> sb.append("\\n")
                '\r' -> sb.append("\\r")
                '\t' -> sb.append("\\t")
                else -> if (c.code < 0x20) sb.append("\\u%04x".format(c.code)) else sb.append(c)
            }
            sb.append('"')
        }

        fun parseObject(src: String): Map<String, Any?> = Parser(src).run {
            ws()
            val out = object0()
            ws()
            require(pos == src.length) { "trailing data" }
            out
        }

        private class Parser(val src: String) {
            var pos = 0
            fun ws() { while (pos < src.length && src[pos].isWhitespace()) pos++ }
            fun peek(): Char { require(pos < src.length) { "eof" }; return src[pos] }
            fun object0(): Map<String, Any?> {
                check(peek() == '{'); pos++; ws()
                val out = linkedMapOf<String, Any?>()
                if (peek() == '}') { pos++; return out }
                while (true) {
                    val key = str(); ws(); check(peek() == ':'); pos++; ws()
                    out[key] = value(); ws()
                    when (peek()) {
                        ',' -> { pos++; ws() }
                        '}' -> { pos++; return out }
                        else -> error("bad json")
                    }
                }
            }
            fun array0(): List<Any?> {
                check(peek() == '['); pos++; ws()
                val out = mutableListOf<Any?>()
                if (peek() == ']') { pos++; return out }
                while (true) {
                    out.add(value()); ws()
                    when (peek()) {
                        ',' -> { pos++; ws() }
                        ']' -> { pos++; return out }
                        else -> error("bad json")
                    }
                }
            }
            fun value(): Any? {
                ws()
                return when (peek()) {
                    '{' -> object0()
                    '[' -> array0()
                    '"' -> str()
                    't' -> { expect("true"); true }
                    'f' -> { expect("false"); false }
                    'n' -> { expect("null"); null }
                    else -> number()
                }
            }
            fun str(): String {
                check(peek() == '"'); pos++
                val sb = StringBuilder()
                while (true) {
                    val c = src[pos++]
                    if (c == '"') return sb.toString()
                    if (c == '\\') {
                        when (val e = src[pos++]) {
                            'n' -> sb.append('\n'); 't' -> sb.append('\t'); 'r' -> sb.append('\r')
                            'u' -> { sb.append(src.substring(pos, pos + 4).toInt(16).toChar()); pos += 4 }
                            else -> sb.append(e)
                        }
                    } else sb.append(c)
                }
            }
            fun number(): Any {
                val start = pos
                while (pos < src.length && "+-0123456789.eE".indexOf(src[pos]) >= 0) pos++
                val tok = src.substring(start, pos)
                return if (tok.any { it == '.' || it == 'e' || it == 'E' }) tok.toDouble() else tok.toLong().let {
                    if (it in Int.MIN_VALUE..Int.MAX_VALUE) it.toInt() else it
                }
            }
            fun expect(lit: String) { check(src.startsWith(lit, pos)); pos += lit.length }
        }
    }
}
