<?php
/**
 * Phone Control Hub — PHP backend.
 *
 * Implements the unified REST API (docs/API.md) with zero dependencies:
 * only PHP's built-in web server + the `adb` binary on PATH.
 *
 * Run with PHP's built-in server (single-file router):
 *   php -S 127.0.0.1:8080 router.php
 *
 * The built-in server does not take a --token flag, so the token is read
 * from the PCH_TOKEN environment variable (optional; empty = no auth):
 *   PCH_TOKEN=mysecret php -S 127.0.0.1:8080 router.php
 *
 * For Apache/nginx, point the document root at this file's directory and
 * rewrite all requests to router.php.
 */
declare(strict_types=1);

const VERSION     = '1.0.0';
const START       = null; // filled at first request (int) via pch_start()
const ADB_TIMEOUT = 30;   // seconds

// ---------------------------------------------------------------------------
// Small utilities
// ---------------------------------------------------------------------------
function pch_start(): float {
    static $t = null;
    if ($t === null) $t = microtime(true);
    return $t;
}

function pch_json(int $code, array $payload): void {
    http_response_code($code);
    header('Content-Type: application/json; charset=utf-8');
    header('Access-Control-Allow-Origin: *');
    header('Access-Control-Allow-Headers: Content-Type, Authorization');
    header('Access-Control-Allow-Methods: GET, POST, OPTIONS');
    echo json_encode($payload, JSON_UNESCAPED_SLASHES);
    exit;
}

function pch_bad(string $detail): void {
    pch_json(400, ['error' => 'invalid_request', 'detail' => $detail]);
}

function pch_adb_error(string $output): void {
    pch_json(500, ['error' => 'adb_error', 'output' => $output]);
}

function pch_body(): array {
    $raw = file_get_contents('php://input');
    if ($raw === false || $raw === '') return [];
    $data = json_decode($raw, true);
    if (!is_array($data)) pch_bad('request body is not valid JSON');
    return $data;
}

function pch_int(array $b, string $key, int $lo = 0, int $hi = 100000): int {
    if (!isset($b[$key]) || !is_int($b[$key]) || $b[$key] < $lo || $b[$key] > $hi) {
        pch_bad("'{$key}' must be an integer in [{$lo}, {$hi}]");
    }
    return $b[$key];
}

function pch_pkg(array $b): string {
    $pkg = (string)($b['package'] ?? '');
    if (!preg_match('/^[A-Za-z0-9._]+$/', $pkg)) {
        pch_bad("'package' must be a valid package name");
    }
    return $pkg;
}

function pch_apk(array $b): string {
    $p = (string)($b['apk_path'] ?? '');
    if ($p === '' || $p[0] !== '/' || preg_match('/[;&|`$><\s]/', $p)) {
        pch_bad("'apk_path' must be an absolute path without shell metacharacters");
    }
    return $p;
}

// ---------------------------------------------------------------------------
// ADB helpers
// ---------------------------------------------------------------------------
function pch_adb(array $args): string {
    $cmd = array_merge(['adb'], $args);
    $spec = [0 => ['pipe', 'r'], 1 => ['pipe', 'w'], 2 => ['pipe', 'w']];
    $proc = proc_open($cmd, $spec, $pipes);
    if (!is_resource($proc)) pch_adb_error('adb binary not found on PATH');
    fclose($pipes[0]);
    $out = stream_get_contents($pipes[1]) ?: '';
    $err = stream_get_contents($pipes[2]) ?: '';
    fclose($pipes[1]); fclose($pipes[2]);
    $code = proc_close($proc);
    if ($code !== 0 && $out === '') {
        pch_adb_error(trim($err) ?: "adb exited with code {$code}");
    }
    return $out;
}

function pch_shell(string $serial, string $command): string {
    return pch_adb(['-s', $serial, 'shell', $command]);
}

// ---------------------------------------------------------------------------
// Main router
// ---------------------------------------------------------------------------
pch_start(); // initialize uptime clock

// OPTIONS pre-flight
if (($_SERVER['REQUEST_METHOD'] ?? 'GET') === 'OPTIONS') {
    pch_json(204, []);
}

// Bearer token auth (PCH_TOKEN env, see header comment)
$token = getenv('PCH_TOKEN') ?: '';
if ($token !== '') {
    $auth = $_SERVER['HTTP_AUTHORIZATION'] ?? '';
    if ($auth !== "Bearer {$token}") {
        pch_json(401, ['error' => 'unauthorized']);
    }
}

$method = $_SERVER['REQUEST_METHOD'] ?? 'GET';
$path   = parse_url($_SERVER['REQUEST_URI'] ?? '/', PHP_URL_PATH) ?: '/';

// health --------------------------------------------------------------------
if ($method === 'GET' && $path === '/api/health') {
    pch_json(200, [
        'status'  => 'ok',
        'uptime'  => round(microtime(true) - pch_start(), 1),
        'version' => VERSION,
    ]);
}

// devices ---------------------------------------------------------------------
if ($method === 'GET' && $path === '/api/devices') {
    $out = pch_adb(['devices']);
    $devices = [];
    foreach (explode("\n", $out) as $i => $line) {
        if ($i === 0) continue; // "List of devices attached"
        $parts = preg_split('/\s+/', trim($line));
        if (is_array($parts) && count($parts) >= 2) {
            $devices[] = ['serial' => $parts[0], 'state' => $parts[1]];
        }
    }
    pch_json(200, ['devices' => $devices, 'count' => count($devices)]);
}

// /api/device/{serial}/... -----------------------------------------------------
if (preg_match('#^/api/device/([^/]+)(/.*)?$#', $path, $pm)) {
    $serial = urldecode($pm[1]);
    $sub    = $pm[2] ?? '';
    $body   = $method === 'POST' ? pch_body() : [];

    switch (true) {
        // GET /info -----------------------------------------------------------
        case $method === 'GET' && $sub === '/info':
            $info = [];
            foreach (explode("\n", pch_shell($serial, 'getprop')) as $line) {
                if (preg_match('/^\[(.+?)\]:\s*\[(.*?)\]\s*$/', trim($line), $m)) {
                    $info[$m[1]] = $m[2];
                }
            }
            pch_json(200, ['serial' => $serial, 'info' => $info]);

        // POST /shell -----------------------------------------------------------
        case $method === 'POST' && $sub === '/shell':
            $command = trim((string)($body['command'] ?? ''));
            if ($command === '') pch_bad("'command' must be a non-empty string");
            pch_json(200, ['success' => true, 'output' => pch_shell($serial, $command)]);

        // POST /tap -------------------------------------------------------------
        case $method === 'POST' && $sub === '/tap':
            $x = pch_int($body, 'x');
            $y = pch_int($body, 'y');
            pch_shell($serial, "input tap {$x} {$y}");
            pch_json(200, ['success' => true]);

        // POST /swipe -----------------------------------------------------------
        case $method === 'POST' && $sub === '/swipe':
            $x1 = pch_int($body, 'x1'); $y1 = pch_int($body, 'y1');
            $x2 = pch_int($body, 'x2'); $y2 = pch_int($body, 'y2');
            $dur = $body['duration'] ?? 300;
            if (!is_int($dur) || $dur < 0 || $dur > 60000) {
                pch_bad("'duration' must be an integer in [0, 60000]");
            }
            pch_shell($serial, "input swipe {$x1} {$y1} {$x2} {$y2} {$dur}");
            pch_json(200, ['success' => true]);

        // POST /key -------------------------------------------------------------
        case $method === 'POST' && $sub === '/key':
            $key = pch_int($body, 'keycode', 0, 999);
            pch_shell($serial, "input keyevent {$key}");
            pch_json(200, ['success' => true]);

        // POST /text ------------------------------------------------------------
        case $method === 'POST' && $sub === '/text':
            $text = $body['text'] ?? '';
            if (!is_string($text) || $text === '') pch_bad("'text' must be a non-empty string");
            $enc = rawurlencode($text);
            pch_shell($serial, "input text '{$enc}'");
            pch_json(200, ['success' => true]);

        // GET /screenshot ---------------------------------------------------------
        case $method === 'GET' && $sub === '/screenshot':
            $png = pch_shell($serial, 'screencap -p');
            if ($png === '') pch_adb_error('empty screenshot (device protected or offline?)');
            // Some adb builds mangle \n into \r\n; repair if the magic bytes say so.
            if (substr($png, 0, 4) === "\x89PNG" && substr($png, 0, 8) !== "\x89PNG\r\n\x1a\n") {
                $png = str_replace("\r\n", "\n", $png);
            }
            pch_json(200, [
                'success'      => true,
                'image_base64' => base64_encode($png),
                'size'         => strlen($png),
            ]);

        // GET /apps ----------------------------------------------------------------
        case $method === 'GET' && $sub === '/apps':
            $apps = [];
            foreach (explode("\n", pch_shell($serial, 'pm list packages -f')) as $line) {
                if (preg_match('/^package:(.+)=([A-Za-z0-9._]+)$/', trim($line), $m)) {
                    $apps[] = ['package' => $m[2], 'apk_path' => $m[1]];
                }
            }
            usort($apps, fn($a, $b) => strcmp($a['package'], $b['package']));
            pch_json(200, ['apps' => $apps, 'count' => count($apps)]);

        // POST /app/start ------------------------------------------------------------
        case $method === 'POST' && $sub === '/app/start':
            $pkg = pch_pkg($body);
            $out = pch_shell($serial, "monkey -p {$pkg} -c android.intent.category.LAUNCHER 1");
            pch_json(200, ['success' => true, 'output' => trim($out)]);

        // POST /app/stop -------------------------------------------------------------
        case $method === 'POST' && $sub === '/app/stop':
            pch_shell($serial, 'am force-stop ' . pch_pkg($body));
            pch_json(200, ['success' => true]);

        // POST /app/install ------------------------------------------------------------
        case $method === 'POST' && $sub === '/app/install':
            $out = pch_adb(['-s', $serial, 'install', '-r', pch_apk($body)]);
            if (stripos($out, 'success') === false) {
                pch_adb_error(trim($out) ?: 'install failed');
            }
            pch_json(200, ['success' => true, 'output' => trim($out)]);

        // POST /app/uninstall ------------------------------------------------------------
        case $method === 'POST' && $sub === '/app/uninstall':
            $out = pch_adb(['-s', $serial, 'uninstall', pch_pkg($body)]);
            if (stripos($out, 'success') === false) {
                pch_adb_error(trim($out) ?: 'uninstall failed');
            }
            pch_json(200, ['success' => true, 'output' => trim($out)]);

        // POST /battery -----------------------------------------------------------------
        case $method === 'POST' && $sub === '/battery':
            $battery = [];
            foreach (explode("\n", pch_shell($serial, 'dumpsys battery')) as $line) {
                if (preg_match('/^\s*(\w[\w ]*?)\s*:\s*(.+?)\s*$/', $line, $m)
                    && in_array(strtolower($m[1]), ['level', 'status', 'powered', 'health', 'temperature', 'voltage'], true)) {
                    $battery[strtolower($m[1])] = $m[2];
                }
            }
            pch_json(200, ['success' => true, 'battery' => $battery]);

        // POST /wifi ---------------------------------------------------------------------
        case $method === 'POST' && $sub === '/wifi':
            $wifi = ['enabled' => trim(pch_shell($serial, 'settings get global wifi_on'))];
            $info = @pch_shell($serial, "dumpsys wifi | grep -m1 'mWifiInfo'");
            if (is_string($info) && preg_match('/SSID:\s*([^,\s]+)/', trim($info), $m)) {
                $wifi['ssid'] = $m[1];
            }
            pch_json(200, ['success' => true, 'wifi' => $wifi]);
    }
}

// built-in server: serve sibling static files (none needed for the API)
if (PHP_SAPI === 'cli-server' && is_file(__DIR__ . $path) && $path !== '/router.php') {
    return false;
}

pch_json(404, ['error' => 'not_found']);
