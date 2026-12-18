// Phone Control Hub — Dart backend.
//
// Implements the unified REST API (docs/API.md) using only the Dart core
// libraries + the `adb` binary on PATH. No pub dependencies required.
//
// Run (Dart SDK 3.x):
//   dart server.dart --port 8080 --token mysecret
//
// Compile to a native executable:
//   dart compile exe server.dart -o adbserver

import 'dart:async';
import 'dart:convert';
import 'dart:io';

const version = '1.0.0';
final start = DateTime.now();
const adbTimeout = Duration(seconds: 30);

String? token;

// ---------------------------------------------------------------------------
// CLI args
// ---------------------------------------------------------------------------
({int port, String host, String? token}) parseArgs(List<String> argv) {
  var port = 8080;
  var host = '127.0.0.1';
  String? tok;
  for (var i = 0; i < argv.length; i++) {
    switch (argv[i]) {
      case '-p':
      case '--port':
        port = int.parse(argv[++i]);
      case '--host':
      case '--bind':
        host = argv[++i];
      case '--token':
        tok = argv[++i];
      default:
        stderr.writeln('Unknown flag: ${argv[i]}');
        stderr.writeln(
            'Usage: dart server.dart [--port 8080] [--host 127.0.0.1] [--token SECRET]');
        exit(1);
    }
  }
  return (port: port, host: host, token: tok);
}

// ---------------------------------------------------------------------------
// ADB helpers
// ---------------------------------------------------------------------------
class AdbError implements Exception {
  String message;
  AdbError(this.message);
  @override
  String toString() => message;
}

class BadRequest implements Exception {
  String message;
  BadRequest(this.message);
  @override
  String toString() => message;
}

Future<ProcessResult> _run(List<String> args) async {
  try {
    return await Process.run('adb', args).timeout(adbTimeout);
  } on TimeoutException {
    throw AdbError('adb command timed out');
  } on ProcessException {
    throw AdbError('adb binary not found on PATH');
  }
}

Future<String> adb(List<String> args) async {
  final r = await _run(args);
  final out = (r.stdout as String?) ?? '';
  if (r.exitCode != 0 && out.isEmpty) {
    final err = ((r.stderr as String?) ?? '').trim();
    throw AdbError(err.isEmpty ? 'adb exited with code ${r.exitCode}' : err);
  }
  return out;
}

Future<List<int>> adbBinary(List<String> args) async {
  try {
    final p = await Process.start('adb', args);
    final stdoutFuture = p.stdout.fold<List<int>>(
        <int>[], (acc, chunk) => acc..addAll(chunk));
    unawaited(p.stderr.drain<void>());
    final code = await p.exitCode.timeout(adbTimeout, onTimeout: () {
      p.kill();
      throw AdbError('adb command timed out');
    });
    final out = await stdoutFuture;
    if (code != 0 && out.isEmpty) throw AdbError('adb exited with code $code');
    return out;
  } on ProcessException {
    throw AdbError('adb binary not found on PATH');
  }
}

Future<String> adbShell(String serial, String command) =>
    adb(['-s', serial, 'shell', command]);

Future<List<int>> adbShellBinary(String serial, String command) =>
    adbBinary(['-s', serial, 'shell', command]);

// ---------------------------------------------------------------------------
// Validation
// ---------------------------------------------------------------------------
final _pkgRe = RegExp(r'^[A-Za-z0-9._]+$');
final _apkBadRe = RegExp(r'[;&|`$><\s]');

int intArg(Map<String, dynamic> body, String key, {int lo = 0, int hi = 100000}) {
  final v = body[key];
  if (v is! num || v != v.round() || v < lo || v > hi) {
    throw BadRequest("'$key' must be an integer in [$lo, $hi]");
  }
  return v.round();
}

String pkgArg(Map<String, dynamic> body) {
  final pkg = (body['package'] ?? '') as String;
  if (!_pkgRe.hasMatch(pkg)) {
    throw BadRequest("'package' must be a valid package name");
  }
  return pkg;
}

String apkArg(Map<String, dynamic> body) {
  final p = (body['apk_path'] ?? '') as String;
  if (!p.startsWith('/') || _apkBadRe.hasMatch(p)) {
    throw BadRequest(
        "'apk_path' must be an absolute path without shell metacharacters");
  }
  return p;
}

// ---------------------------------------------------------------------------
// Handlers
// ---------------------------------------------------------------------------
Future<Map<String, dynamic>?> handleDevice(
    String serial, String sub, String method, Map<String, dynamic> body) async {
  final isGet = method == 'GET';
  final isPost = method == 'POST';

  if (sub == '/info' && isGet) {
    final out = await adbShell(serial, 'getprop');
    final info = <String, String>{};
    final re = RegExp(r'^\[(.+?)\]:\s*\[(.*?)\]\s*$');
    for (final line in out.split('\n')) {
      final m = re.firstMatch(line.trim());
      if (m != null) info[m.group(1)!] = m.group(2)!;
    }
    return {'serial': serial, 'info': info};
  }

  if (sub == '/shell' && isPost) {
    final command = ((body['command'] ?? '') as String).trim();
    if (command.isEmpty) throw BadRequest("'command' must be a non-empty string");
    return {'success': true, 'output': await adbShell(serial, command)};
  }

  if (sub == '/tap' && isPost) {
    final x = intArg(body, 'x'), y = intArg(body, 'y');
    await adbShell(serial, 'input tap $x $y');
    return {'success': true};
  }

  if (sub == '/swipe' && isPost) {
    final dur = body['duration'] is num ? (body['duration'] as num).round() : 300;
    if (dur < 0 || dur > 60000) throw BadRequest("'duration' must be 0..60000");
    final x1 = intArg(body, 'x1'), y1 = intArg(body, 'y1');
    final x2 = intArg(body, 'x2'), y2 = intArg(body, 'y2');
    await adbShell(serial, 'input swipe $x1 $y1 $x2 $y2 $dur');
    return {'success': true};
  }

  if (sub == '/key' && isPost) {
    final code = intArg(body, 'keycode', lo: 0, hi: 999);
    await adbShell(serial, 'input keyevent $code');
    return {'success': true};
  }

  if (sub == '/text' && isPost) {
    final text = body['text'] as String? ?? '';
    if (text.isEmpty) throw BadRequest("'text' must be a non-empty string");
    final encoded = Uri.encodeComponent(text).replaceAll('+', '%20');
    await adbShell(serial, "input text '$encoded'");
    return {'success': true};
  }

  if (sub == '/screenshot' && isGet) {
    final png = await adbShellBinary(serial, 'screencap -p');
    if (png.isEmpty) {
      throw AdbError('empty screenshot (device protected or offline?)');
    }
    return {
      'success': true,
      'image_base64': base64Encode(png),
      'size': png.length,
    };
  }

  if (sub == '/apps' && isGet) {
    final out = await adbShell(serial, 'pm list packages -f');
    final apps = <Map<String, String>>[];
    final re = RegExp(r'^package:(.+)=(\w[\w.]*)$');
    for (final line in out.split('\n')) {
      final m = re.firstMatch(line.trim());
      if (m != null) {
        apps.add({'package': m.group(2)!, 'apk_path': m.group(1)!});
      }
    }
    apps.sort((a, b) => a['package']!.compareTo(b['package']!));
    return {'apps': apps, 'count': apps.length};
  }

  if (sub == '/app/start' && isPost) {
    final pkg = pkgArg(body);
    final out =
        await adbShell(serial, 'monkey -p $pkg -c android.intent.category.LAUNCHER 1');
    return {'success': true, 'output': out.trim()};
  }

  if (sub == '/app/stop' && isPost) {
    await adbShell(serial, 'am force-stop ${pkgArg(body)}');
    return {'success': true};
  }

  if (sub == '/app/install' && isPost) {
    final out = await adb(['-s', serial, 'install', '-r', apkArg(body)]);
    if (!out.toLowerCase().contains('success')) {
      throw AdbError(out.trim().isEmpty ? 'install failed' : out.trim());
    }
    return {'success': true, 'output': out.trim()};
  }

  if (sub == '/app/uninstall' && isPost) {
    final out = await adb(['-s', serial, 'uninstall', pkgArg(body)]);
    if (!out.toLowerCase().contains('success')) {
      throw AdbError(out.trim().isEmpty ? 'uninstall failed' : out.trim());
    }
    return {'success': true, 'output': out.trim()};
  }

  if (sub == '/battery' && isPost) {
    final out = await adbShell(serial, 'dumpsys battery');
    final battery = <String, String>{};
    final re = RegExp(r'^\s*(\w[\w ]*?)\s*:\s*(.+?)\s*$');
    const wanted = ['level', 'status', 'powered', 'health', 'temperature', 'voltage'];
    for (final line in out.split('\n')) {
      final m = re.firstMatch(line);
      if (m != null) {
        final key = m.group(1)!.toLowerCase();
        if (wanted.contains(key)) battery[key] = m.group(2)!;
      }
    }
    return {'success': true, 'battery': battery};
  }

  if (sub == '/wifi' && isPost) {
    final enabled = (await adbShell(serial, 'settings get global wifi_on')).trim();
    final wifi = <String, String>{'enabled': enabled};
    try {
      final info = await adbShell(serial, "dumpsys wifi | grep -m1 'mWifiInfo'");
      final m = RegExp(r'SSID:\s*([^,\s]+)').firstMatch(info);
      if (m != null) wifi['ssid'] = m.group(1)!;
    } on AdbError {
      // best effort on older Androids
    }
    return {'success': true, 'wifi': wifi};
  }

  return null; // route not matched
}

// ---------------------------------------------------------------------------
// HTTP server
// ---------------------------------------------------------------------------
void sendJson(HttpResponse res, int code, Object? payload) {
  res.statusCode = code;
  res.headers.set('Content-Type', 'application/json; charset=utf-8');
  res.headers.set('Access-Control-Allow-Origin', '*');
  res.headers.set('Access-Control-Allow-Headers', 'Content-Type, Authorization');
  res.headers.set('Access-Control-Allow-Methods', 'GET, POST, OPTIONS');
  res.write(jsonEncode(payload));
  res.close();
}

Future<void> handleRequest(HttpRequest req) async {
  final res = req.response;
  try {
    if (req.method == 'OPTIONS') {
      sendJson(res, 204, {});
      return;
    }

    if (token != null && req.headers.value('Authorization') != 'Bearer $token') {
      sendJson(res, 401, {'error': 'unauthorized'});
      return;
    }

    final path = req.uri.path;
    final method = req.method;

    var body = <String, dynamic>{};
    if (method == 'POST') {
      final raw = await utf8.decoder.bind(req).join();
      if (raw.isNotEmpty) {
        final decoded = jsonDecode(raw);
        if (decoded is! Map<String, dynamic>) {
          throw BadRequest('request body is not a JSON object');
        }
        body = decoded;
      }
    }

    // routes without serial
    if (method == 'GET' && path == '/api/health') {
      final up = DateTime.now().difference(start).inMilliseconds / 1000.0;
      sendJson(res, 200, {
        'status': 'ok',
        'uptime': (up * 10).round() / 10,
        'version': version,
      });
      return;
    }
    if (method == 'GET' && path == '/api/devices') {
      final out = await adb(['devices']);
      final devices = <Map<String, String>>[];
      final lines = out.split('\n');
      for (var i = 1; i < lines.length; i++) {
        final parts =
            lines[i].trim().split(RegExp(r'\s+')).where((s) => s.isNotEmpty).toList();
        if (parts.length >= 2) {
          devices.add({'serial': parts[0], 'state': parts[1]});
        }
      }
      sendJson(res, 200, {'devices': devices, 'count': devices.length});
      return;
    }

    // /api/device/{serial}/...
    final m = RegExp(r'^/api/device/([^/]+)(/.+)?$').firstMatch(path);
    if (m != null) {
      final serial = Uri.decodeComponent(m.group(1)!);
      final sub = m.group(2) ?? '';
      final result = await handleDevice(serial, sub, method, body);
      if (result != null) {
        sendJson(res, 200, result);
        return;
      }
    }

    sendJson(res, 404, {'error': 'not_found'});
  } on BadRequest catch (e) {
    sendJson(res, 400, {'error': 'invalid_request', 'detail': e.message});
  } on AdbError catch (e) {
    sendJson(res, 500, {'error': 'adb_error', 'output': e.message});
  } on FormatException {
    sendJson(res, 400, {'error': 'invalid_request', 'detail': 'request body is not valid JSON'});
  } catch (e) {
    sendJson(res, 500, {'error': 'internal', 'output': e.toString()});
  }
}

// ---------------------------------------------------------------------------
// main
// ---------------------------------------------------------------------------
Future<void> main(List<String> args) async {
  final opts = parseArgs(args);
  token = opts.token;

  final server = await HttpServer.bind(opts.host, opts.port);
  print('Phone Control Hub (dart) v$version');
  print('  listening : http://${opts.host}:${opts.port}');
  print('  auth      : ${token != null ? 'bearer token' : 'DISABLED (no --token)'}');
  print('  dashboard : open ../dashboard/dashboard.html and connect');

  await for (final req in server) {
    unawaited(handleRequest(req));
  }
}
