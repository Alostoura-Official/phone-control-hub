// Phone Control Hub — C# backend.
//
// Implements the unified REST API (docs/API.md) using only the .NET standard
// library + the `adb` binary on PATH. No NuGet packages required.
//
// Build & run (.NET 8 SDK):
//   dotnet run --project servers/csharp            (or from this directory: dotnet run)
//
// Manual build without a project file:
//   dotnet publish -c Release -o out  (after adding a minimal .csproj, see README.md)
//
// Usage:
//   dotnet run -- --port 8080 --host 127.0.0.1 --token mysecret

using System.Diagnostics;
using System.Net;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

var VERSION = "1.0.0";
var START = DateTime.UtcNow;

// ---------------------------------------------------------------------------
// CLI args
// ---------------------------------------------------------------------------
int port = 8080;
string host = "127.0.0.1";
string? token = null;
for (var i = 0; i < args.Length; i++)
{
    switch (args[i])
    {
        case "-p":
        case "--port": port = int.Parse(args[++i]); break;
        case "--host":
        case "--bind": host = args[++i]; break;
        case "--token": token = args[++i]; break;
        default:
            Console.Error.WriteLine($"Unknown flag: {args[i]}");
            Console.Error.WriteLine("Usage: dotnet run -- [--port 8080] [--host 127.0.0.1] [--token SECRET]");
            return 1;
    }
}

// ---------------------------------------------------------------------------
// ADB helpers
// ---------------------------------------------------------------------------
class AdbError(string msg) : Exception(msg);
class BadRequest(string msg) : Exception(msg);

static string Adb(params string[] args)
{
    var psi = new ProcessStartInfo("adb")
    {
        RedirectStandardOutput = true,
        RedirectStandardError = true,
        UseShellExecute = false,
    };
    foreach (var a in args) psi.ArgumentList.Add(a);

    using var p = Process.Start(psi) ?? throw new AdbError("adb binary not found on PATH");
    var stdout = p.StandardOutput.ReadToEnd();
    if (!p.WaitForExit(30_000)) { p.Kill(); throw new AdbError("adb command timed out"); }
    if (p.ExitCode != 0 && stdout.Length == 0)
    {
        var err = p.StandardError.ReadToEnd().Trim();
        throw new AdbError(err.Length > 0 ? err : $"adb exited with code {p.ExitCode}");
    }
    return stdout;
}

static string AdbShell(string serial, string command) => Adb("-s", serial, "shell", command);
static string AdbShellSafe(string serial, string command)
{
    try { return AdbShell(serial, command); }
    catch (AdbError) { return ""; }
}

// ---------------------------------------------------------------------------
// Validation
// ---------------------------------------------------------------------------
static int IntArg(Dictionary<string, object?> body, string key, int lo = 0, int hi = 100_000)
{
    if (!body.TryGetValue(key, out var v) || v is not int i || i < lo || i > hi)
        throw new BadRequest($"'{key}' must be an integer in [{lo}, {hi}]");
    return i;
}
static string PkgArg(Dictionary<string, object?> body)
{
    var pkg = body.GetValueOrDefault("package") as string ?? "";
    if (!Regex.IsMatch(pkg, "^[A-Za-z0-9._]+$")) throw new BadRequest("'package' must be a valid package name");
    return pkg;
}
static string ApkArg(Dictionary<string, object?> body)
{
    var p = body.GetValueOrDefault("apk_path") as string ?? "";
    if (!p.StartsWith('/') || Regex.IsMatch(p, "[;&|`$><\\s]"))
        throw new BadRequest("'apk_path' must be an absolute path without shell metacharacters");
    return p;
}

// ---------------------------------------------------------------------------
// Device endpoints
// ---------------------------------------------------------------------------
static object? HandleDevice(string serial, string sub, string method, Dictionary<string, object?> body)
{
    switch (sub)
    {
        case "/info" when method == "GET":
        {
            var info = new Dictionary<string, string>();
            foreach (var line in AdbShell(serial, "getprop").Split('\n'))
            {
                var m = Regex.Match(line.Trim(), "^\\[(.+?)\\]:\\s*\\[(.*?)\\]\\s*$");
                if (m.Success) info[m.Groups[1].Value] = m.Groups[2].Value;
            }
            return new Dictionary<string, object?> { ["serial"] = serial, ["info"] = info };
        }
        case "/shell" when method == "POST":
        {
            var command = (body.GetValueOrDefault("command") as string ?? "").Trim();
            if (command.Length == 0) throw new BadRequest("'command' must be a non-empty string");
            return new Dictionary<string, object?> { ["success"] = true, ["output"] = AdbShell(serial, command) };
        }
        case "/tap" when method == "POST":
            AdbShell(serial, $"input tap {IntArg(body, "x")} {IntArg(body, "y")}");
            return new Dictionary<string, object?> { ["success"] = true };
        case "/swipe" when method == "POST":
        {
            var dur = body.GetValueOrDefault("duration") as int? ?? 300;
            if (dur < 0 || dur > 60_000) throw new BadRequest("'duration' must be 0..60000");
            AdbShell(serial, $"input swipe {IntArg(body, "x1")} {IntArg(body, "y1")} {IntArg(body, "x2")} {IntArg(body, "y2")} {dur}");
            return new Dictionary<string, object?> { ["success"] = true };
        }
        case "/key" when method == "POST":
            AdbShell(serial, $"input keyevent {IntArg(body, "keycode", 0, 999)}");
            return new Dictionary<string, object?> { ["success"] = true };
        case "/text" when method == "POST":
        {
            var text = body.GetValueOrDefault("text") as string ?? "";
            if (text.Length == 0) throw new BadRequest("'text' must be a non-empty string");
            var encoded = Uri.EscapeDataString(text);
            AdbShell(serial, $"input text '{encoded}'");
            return new Dictionary<string, object?> { ["success"] = true };
        }
        case "/screenshot" when method == "GET":
        {
            var pngBase64 = AdbShell(serial, "screencap -p | base64");
            var b64 = Regex.Replace(pngBase64, @"\s", "");
            if (b64.Length == 0) throw new AdbError("empty screenshot (device protected or offline?)");
            return new Dictionary<string, object?>
            {
                ["success"] = true,
                ["image_base64"] = b64,
                ["size"] = b64.Length * 3 / 4,
            };
        }
        case "/apps" when method == "GET":
        {
            var apps = new List<Dictionary<string, string>>();
            foreach (var line in AdbShell(serial, "pm list packages -f").Split('\n'))
            {
                var m = Regex.Match(line.Trim(), "^package:(.+)=(\\w[\\w.]*)$");
                if (m.Success)
                    apps.Add(new Dictionary<string, string>
                        { ["package"] = m.Groups[2].Value, ["apk_path"] = m.Groups[1].Value });
            }
            apps.Sort((a, b) => string.Compare(a["package"], b["package"], StringComparison.Ordinal));
            return new Dictionary<string, object?> { ["apps"] = apps, ["count"] = apps.Count };
        }
        case "/app/start" when method == "POST":
        {
            var output = AdbShell(serial, $"monkey -p {PkgArg(body)} -c android.intent.category.LAUNCHER 1").Trim();
            return new Dictionary<string, object?> { ["success"] = true, ["output"] = output };
        }
        case "/app/stop" when method == "POST":
            AdbShell(serial, $"am force-stop {PkgArg(body)}");
            return new Dictionary<string, object?> { ["success"] = true };
        case "/app/install" when method == "POST":
        {
            var output = Adb("-s", serial, "install", "-r", ApkArg(body));
            if (!output.Contains("success", StringComparison.OrdinalIgnoreCase))
                throw new AdbError(output.Trim().Length > 0 ? output.Trim() : "install failed");
            return new Dictionary<string, object?> { ["success"] = true, ["output"] = output.Trim() };
        }
        case "/app/uninstall" when method == "POST":
        {
            var output = Adb("-s", serial, "uninstall", PkgArg(body));
            if (!output.Contains("success", StringComparison.OrdinalIgnoreCase))
                throw new AdbError(output.Trim().Length > 0 ? output.Trim() : "uninstall failed");
            return new Dictionary<string, object?> { ["success"] = true, ["output"] = output.Trim() };
        }
        case "/battery" when method == "POST":
        {
            var battery = new Dictionary<string, string>();
            foreach (var line in AdbShell(serial, "dumpsys battery").Split('\n'))
            {
                var m = Regex.Match(line, "^\\s*(\\w[\\w ]*?)\\s*:\\s*(.+?)\\s*$");
                if (m.Success && new[] { "level", "status", "powered", "health", "temperature", "voltage" }
                        .Contains(m.Groups[1].Value.ToLower()))
                {
                    battery[m.Groups[1].Value.ToLower()] = m.Groups[2].Value;
                }
            }
            return new Dictionary<string, object?> { ["success"] = true, ["battery"] = battery };
        }
        case "/wifi" when method == "POST":
        {
            var wifi = new Dictionary<string, string>
                { ["enabled"] = AdbShell(serial, "settings get global wifi_on").Trim() };
            var info = AdbShellSafe(serial, "dumpsys wifi | grep -m1 'mWifiInfo'");
            var ssid = Regex.Match(info, @"SSID:\s*([^,\s]+)");
            if (ssid.Success) wifi["ssid"] = ssid.Groups[1].Value;
            return new Dictionary<string, object?> { ["success"] = true, ["wifi"] = wifi };
        }
        default: return null;
    }
}

// ---------------------------------------------------------------------------
// HTTP server (HttpListener — no ASP.NET, no packages)
// ---------------------------------------------------------------------------
var listener = new HttpListener();
listener.Prefixes.Add($"http://{host}:{port}/");
listener.Start();

Console.WriteLine($"Phone Control Hub (csharp) v{VERSION}");
Console.WriteLine($"  listening : http://{host}:{port}");
Console.WriteLine($"  auth      : {(token != null ? "bearer token" : "DISABLED (no --token)")}");
Console.WriteLine("  dashboard : open ../dashboard/dashboard.html and connect");

var jsonOpts = new JsonSerializerOptions { PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower };

while (listener.IsListening)
{
    HttpListenerContext ctx;
    try { ctx = listener.GetContext(); }
    catch (HttpListenerException) { break; } // listener stopped

    var ex = ctx.Response;
    var req = ctx.Request;
    try
    {
        ex.ContentType = "application/json; charset=utf-8";
        ex.Headers.Set("Access-Control-Allow-Origin", "*");
        ex.Headers.Set("Access-Control-Allow-Headers", "Content-Type, Authorization");
        ex.Headers.Set("Access-Control-Allow-Methods", "GET, POST, OPTIONS");

        if (req.HttpMethod == "OPTIONS") { ex.StatusCode = 204; ex.Close(); continue; }

        if (token != null && req.Headers["Authorization"] != $"Bearer {token}")
        {
            Send(ex, 401, new Dictionary<string, object?> { ["error"] = "unauthorized" });
            continue;
        }

        var path = req.Url?.AbsolutePath ?? "/";
        var method = req.HttpMethod;

        var body = new Dictionary<string, object?>();
        if (method == "POST" && req.HasEntityBody)
        {
            using var reader = new StreamReader(req.InputStream, Encoding.UTF8);
            var raw = reader.ReadToEnd();
            if (raw.Length > 0)
            {
                var parsed = JsonSerializer.Deserialize<Dictionary<string, object?>>(raw, jsonOpts)
                    ?? new Dictionary<string, object?>();
                // normalize numbers (JsonElement -> int/double)
                body = parsed.ToDictionary(
                    kv => kv.Key,
                    kv => kv.Value is JsonElement je ? NormJson(je) : kv.Value);
            }
        }

        object? result;
        if (method == "GET" && path == "/api/health")
        {
            result = new Dictionary<string, object?>
            {
                ["status"] = "ok",
                ["uptime"] = Math.Round((DateTime.UtcNow - START).TotalSeconds, 1),
                ["version"] = VERSION,
            };
        }
        else if (method == "GET" && path == "/api/devices")
        {
            var devices = new List<Dictionary<string, string>>();
            var lines = Adb("devices").Split('\n');
            for (var i = 1; i < lines.Length; i++)
            {
                var parts = lines[i].Trim().Split([' '], StringSplitOptions.RemoveEmptyEntries);
                if (parts.Length >= 2)
                    devices.Add(new Dictionary<string, string> { ["serial"] = parts[0], ["state"] = parts[1] });
            }
            result = new Dictionary<string, object?> { ["devices"] = devices, ["count"] = devices.Count };
        }
        else
        {
            var m = Regex.Match(path, "^/api/device/([^/]+)(/.+)?$");
            result = m.Success
                ? HandleDevice(Uri.UnescapeDataString(m.Groups[1].Value), m.Groups[2].Value, method, body)
                : null;
        }

        if (result != null) Send(ex, 200, result);
        else Send(ex, 404, new Dictionary<string, object?> { ["error"] = "not_found" });
    }
    catch (BadRequest e)
    {
        Send(ex, 400, new Dictionary<string, object?> { ["error"] = "invalid_request", ["detail"] = e.Message });
    }
    catch (AdbError e)
    {
        Send(ex, 500, new Dictionary<string, object?> { ["error"] = "adb_error", ["output"] = e.Message });
    }
    catch (Exception e)
    {
        Send(ex, 500, new Dictionary<string, object?> { ["error"] = "internal", ["output"] = e.Message });
    }
}

static object? NormJson(JsonElement je) => je.ValueKind switch
{
    JsonValueKind.Number => je.TryGetInt32(out var i) ? i : je.GetDouble(),
    JsonValueKind.String => je.GetString(),
    JsonValueKind.True => true,
    JsonValueKind.False => false,
    JsonValueKind.Null => null,
    _ => je.ToString(),
};

static void Send(HttpListenerResponse res, int code, object payload)
{
    res.StatusCode = code;
    var data = Encoding.UTF8.GetBytes(JsonSerializer.Serialize(payload, jsonOpts));
    res.ContentLength64 = data.Length;
    res.OutputStream.Write(data, 0, data.Length);
    res.OutputStream.Close();
}
return 0;
