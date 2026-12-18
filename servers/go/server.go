// Phone Control Hub — Go backend.
//
// Implements the unified REST API (docs/API.md) using only the Go standard
// library + the `adb` binary on PATH. No external modules required.
//
// Build & run:
//   go run server.go --port 8080 --token mysecret
//   go build -o adbserver server.go && ./adbserver
package main

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"flag"
	"fmt"
	"net/http"
	"net/url"
	"os"
	"os/exec"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"time"
)

const (
	version     = "1.0.0"
	adbTimeout  = 30 * time.Second
)

var start = time.Now()

// ---------------------------------------------------------------------------
// ADB helpers
// ---------------------------------------------------------------------------

func adb(args ...string) (string, error) {
	out, err := adbBytes(args...)
	return string(out), err
}

func adbBytes(args ...string) ([]byte, error) {
	ctx, cancel := context.WithTimeout(context.Background(), adbTimeout)
	defer cancel()

	cmd := exec.CommandContext(ctx, "adb", args...)
	var stdout, stderr bytes.Buffer
	cmd.Stdout = &stdout
	cmd.Stderr = &stderr

	if err := cmd.Run(); err != nil {
		if _, ok := err.(*exec.Error); ok {
			return nil, fmt.Errorf("adb binary not found on PATH")
		}
		if ctx.Err() == context.DeadlineExceeded {
			return nil, fmt.Errorf("adb command timed out")
		}
		if stdout.Len() == 0 {
			msg := strings.TrimSpace(stderr.String())
			if msg == "" {
				msg = fmt.Sprintf("adb failed: %v", err)
			}
			return nil, fmt.Errorf("%s", msg)
		}
	}
	return stdout.Bytes(), nil
}

func adbShell(serial, command string) (string, error) {
	return adb("-s", serial, "shell", command)
}

func adbShellBytes(serial, command string) ([]byte, error) {
	return adbBytes("-s", serial, "shell", command)
}

// ---------------------------------------------------------------------------
// Validation helpers
// ---------------------------------------------------------------------------

var (
	pkgRe     = regexp.MustCompile(`^[A-Za-z0-9._]+$`)
	apkBadRe  = regexp.MustCompile("[;&|`$><\\s]")
	getpropRe = regexp.MustCompile(`^\[(.+?)\]:\s*\[(.*?)\]\s*$`)
	pmListRe  = regexp.MustCompile(`^package:(.+)=(\w[\w.]*)$`)
	kvRe      = regexp.MustCompile(`^\s*(\w[\w ]*?)\s*:\s*(.+?)\s*$`)
	ssidRe    = regexp.MustCompile(`SSID:\s*([^,\s]+)`)
	badWords  = map[string]bool{"level": true, "status": true, "powered": true,
		"health": true, "temperature": true, "voltage": true}
)

func intArg(body map[string]any, key string, lo, hi int) (int, *apiError) {
	v, ok := body[key].(float64)
	if !ok || v != float64(int(v)) || int(v) < lo || int(v) > hi {
		return 0, bad(fmt.Sprintf("'%s' must be an integer in [%d, %d]", key, lo, hi))
	}
	return int(v), nil
}

func pkgArg(body map[string]any) (string, *apiError) {
	pkg, _ := body["package"].(string)
	if !pkgRe.MatchString(pkg) {
		return "", bad("'package' must be a valid package name")
	}
	return pkg, nil
}

func apkArg(body map[string]any) (string, *apiError) {
	p, _ := body["apk_path"].(string)
	if !strings.HasPrefix(p, "/") || apkBadRe.MatchString(p) {
		return "", bad("'apk_path' must be an absolute path without shell metacharacters")
	}
	return p, nil
}

// ---------------------------------------------------------------------------
// Error types & responses
// ---------------------------------------------------------------------------

type apiError struct {
	status int
	msg    string
}

func bad(msg string) *apiError       { return &apiError{400, msg} }
func adbErr(msg string) *apiError    { return &apiError{500, msg} }

func writeJSON(w http.ResponseWriter, status int, payload any) {
	data, _ := json.Marshal(payload)
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.Header().Set("Access-Control-Allow-Origin", "*")
	w.Header().Set("Access-Control-Allow-Headers", "Content-Type, Authorization")
	w.Header().Set("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
	w.WriteHeader(status)
	w.Write(data)
}

// ---------------------------------------------------------------------------
// Handlers
// ---------------------------------------------------------------------------

func handleHealth(w http.ResponseWriter) {
	writeJSON(w, 200, map[string]any{
		"status":  "ok",
		"uptime":  float64(int(time.Since(start).Seconds()*10)) / 10,
		"version": version,
	})
}

func handleDevices(w http.ResponseWriter) {
	out, err := adb("devices")
	if err != nil {
		writeJSON(w, 500, map[string]any{"error": "adb_error", "output": err.Error()})
		return
	}
	devices := []map[string]string{}
	lines := strings.Split(out, "\n")
	for i, line := range lines {
		if i == 0 {
			continue // "List of devices attached"
		}
		parts := strings.Fields(line)
		if len(parts) >= 2 {
			devices = append(devices, map[string]string{"serial": parts[0], "state": parts[1]})
		}
	}
	writeJSON(w, 200, map[string]any{"devices": devices, "count": len(devices)})
}

// handleDevice dispatches /api/device/{serial}/{sub}. Returns false if route not matched.
func handleDevice(w http.ResponseWriter, r *http.Request, serial, sub string, body map[string]any) bool {
	switch {
	case sub == "/info" && r.Method == http.MethodGet:
		out, err := adbShell(serial, "getprop")
		if err != nil {
			writeJSON(w, 500, map[string]any{"error": "adb_error", "output": err.Error()})
			return true
		}
		info := map[string]string{}
		for _, line := range strings.Split(out, "\n") {
			if m := getpropRe.FindStringSubmatch(strings.TrimSpace(line)); m != nil {
				info[m[1]] = m[2]
			}
		}
		writeJSON(w, 200, map[string]any{"serial": serial, "info": info})

	case sub == "/shell" && r.Method == http.MethodPost:
		command := strings.TrimSpace(str(body["command"]))
		if command == "" {
			writeJSON(w, 400, map[string]any{"error": "invalid_request",
				"detail": "'command' must be a non-empty string"})
			return true
		}
		out, err := adbShell(serial, command)
		if err != nil {
			writeJSON(w, 500, map[string]any{"error": "adb_error", "output": err.Error()})
			return true
		}
		writeJSON(w, 200, map[string]any{"success": true, "output": out})

	case sub == "/tap" && r.Method == http.MethodPost:
		x, e1 := intArg(body, "x", 0, 100000)
		y, e2 := intArg(body, "y", 0, 100000)
		if e := firstErr(e1, e2); e != nil {
			writeJSON(w, 400, map[string]any{"error": "invalid_request", "detail": e.msg})
			return true
		}
		if _, err := adbShell(serial, fmt.Sprintf("input tap %d %d", x, y)); err != nil {
			writeJSON(w, 500, map[string]any{"error": "adb_error", "output": err.Error()})
			return true
		}
		writeJSON(w, 200, map[string]any{"success": true})

	case sub == "/swipe" && r.Method == http.MethodPost:
		x1, e1 := intArg(body, "x1", 0, 100000)
		y1, e2 := intArg(body, "y1", 0, 100000)
		x2, e3 := intArg(body, "x2", 0, 100000)
		y2, e4 := intArg(body, "y2", 0, 100000)
		dur := 300
		if v, ok := body["duration"].(float64); ok {
			if v != float64(int(v)) || v < 0 || v > 60000 {
				writeJSON(w, 400, map[string]any{"error": "invalid_request",
					"detail": "'duration' must be an integer in [0, 60000]"})
				return true
			}
			dur = int(v)
		}
		if e := firstErr(e1, e2, e3, e4); e != nil {
			writeJSON(w, 400, map[string]any{"error": "invalid_request", "detail": e.msg})
			return true
		}
		cmdStr := fmt.Sprintf("input swipe %d %d %d %d %d", x1, y1, x2, y2, dur)
		if _, err := adbShell(serial, cmdStr); err != nil {
			writeJSON(w, 500, map[string]any{"error": "adb_error", "output": err.Error()})
			return true
		}
		writeJSON(w, 200, map[string]any{"success": true})

	case sub == "/key" && r.Method == http.MethodPost:
		code, e := intArg(body, "keycode", 0, 999)
		if e != nil {
			writeJSON(w, 400, map[string]any{"error": "invalid_request", "detail": e.msg})
			return true
		}
		if _, err := adbShell(serial, fmt.Sprintf("input keyevent %d", code)); err != nil {
			writeJSON(w, 500, map[string]any{"error": "adb_error", "output": err.Error()})
			return true
		}
		writeJSON(w, 200, map[string]any{"success": true})

	case sub == "/text" && r.Method == http.MethodPost:
		text, _ := body["text"].(string)
		if text == "" {
			writeJSON(w, 400, map[string]any{"error": "invalid_request",
				"detail": "'text' must be a non-empty string"})
			return true
		}
		encoded := url.QueryEscape(text)
		if _, err := adbShell(serial, "input text '"+encoded+"'"); err != nil {
			writeJSON(w, 500, map[string]any{"error": "adb_error", "output": err.Error()})
			return true
		}
		writeJSON(w, 200, map[string]any{"success": true})

	case sub == "/screenshot" && r.Method == http.MethodGet:
		png, err := adbShellBytes(serial, "screencap -p")
		if err != nil {
			writeJSON(w, 500, map[string]any{"error": "adb_error", "output": err.Error()})
			return true
		}
		if len(png) == 0 {
			writeJSON(w, 500, map[string]any{"error": "adb_error",
				"output": "empty screenshot (device protected or offline?)"})
			return true
		}
		writeJSON(w, 200, map[string]any{
			"success":      true,
			"image_base64": base64.StdEncoding.EncodeToString(png),
			"size":         len(png),
		})

	case sub == "/apps" && r.Method == http.MethodGet:
		out, err := adbShell(serial, "pm list packages -f")
		if err != nil {
			writeJSON(w, 500, map[string]any{"error": "adb_error", "output": err.Error()})
			return true
		}
		apps := []map[string]string{}
		for _, line := range strings.Split(out, "\n") {
			if m := pmListRe.FindStringSubmatch(strings.TrimSpace(line)); m != nil {
				apps = append(apps, map[string]string{"package": m[2], "apk_path": m[1]})
			}
		}
		sort.Slice(apps, func(i, j int) bool { return apps[i]["package"] < apps[j]["package"] })
		writeJSON(w, 200, map[string]any{"apps": apps, "count": len(apps)})

	case sub == "/app/start" && r.Method == http.MethodPost:
		pkg, e := pkgArg(body)
		if e != nil {
			writeJSON(w, 400, map[string]any{"error": "invalid_request", "detail": e.msg})
			return true
		}
		out, err := adbShell(serial,
			fmt.Sprintf("monkey -p %s -c android.intent.category.LAUNCHER 1", pkg))
		if err != nil {
			writeJSON(w, 500, map[string]any{"error": "adb_error", "output": err.Error()})
			return true
		}
		writeJSON(w, 200, map[string]any{"success": true, "output": strings.TrimSpace(out)})

	case sub == "/app/stop" && r.Method == http.MethodPost:
		pkg, e := pkgArg(body)
		if e != nil {
			writeJSON(w, 400, map[string]any{"error": "invalid_request", "detail": e.msg})
			return true
		}
		if _, err := adbShell(serial, "am force-stop "+pkg); err != nil {
			writeJSON(w, 500, map[string]any{"error": "adb_error", "output": err.Error()})
			return true
		}
		writeJSON(w, 200, map[string]any{"success": true})

	case sub == "/app/install" && r.Method == http.MethodPost:
		path, e := apkArg(body)
		if e != nil {
			writeJSON(w, 400, map[string]any{"error": "invalid_request", "detail": e.msg})
			return true
		}
		out, err := adb("-s", serial, "install", "-r", path)
		if err != nil || !strings.Contains(strings.ToLower(out), "success") {
			msg := strings.TrimSpace(out)
			if err != nil {
				msg = err.Error()
			}
			writeJSON(w, 500, map[string]any{"error": "adb_error", "output": orDefault(msg, "install failed")})
			return true
		}
		writeJSON(w, 200, map[string]any{"success": true, "output": strings.TrimSpace(out)})

	case sub == "/app/uninstall" && r.Method == http.MethodPost:
		pkg, e := pkgArg(body)
		if e != nil {
			writeJSON(w, 400, map[string]any{"error": "invalid_request", "detail": e.msg})
			return true
		}
		out, err := adb("-s", serial, "uninstall", pkg)
		if err != nil || !strings.Contains(strings.ToLower(out), "success") {
			msg := strings.TrimSpace(out)
			if err != nil {
				msg = err.Error()
			}
			writeJSON(w, 500, map[string]any{"error": "adb_error", "output": orDefault(msg, "uninstall failed")})
			return true
		}
		writeJSON(w, 200, map[string]any{"success": true, "output": strings.TrimSpace(out)})

	case sub == "/battery" && r.Method == http.MethodPost:
		out, err := adbShell(serial, "dumpsys battery")
		if err != nil {
			writeJSON(w, 500, map[string]any{"error": "adb_error", "output": err.Error()})
			return true
		}
		battery := map[string]string{}
		for _, line := range strings.Split(out, "\n") {
			if m := kvRe.FindStringSubmatch(line); m != nil {
				key := strings.ToLower(m[1])
				if badWords[key] {
					battery[key] = m[2]
				}
			}
		}
		writeJSON(w, 200, map[string]any{"success": true, "battery": battery})

	case sub == "/wifi" && r.Method == http.MethodPost:
		enabled, err := adbShell(serial, "settings get global wifi_on")
		if err != nil {
			writeJSON(w, 500, map[string]any{"error": "adb_error", "output": err.Error()})
			return true
		}
		wifi := map[string]string{"enabled": strings.TrimSpace(enabled)}
		info, _ := adbShell(serial, "dumpsys wifi | grep -m1 'mWifiInfo'") // best effort
		if m := ssidRe.FindStringSubmatch(info); m != nil {
			wifi["ssid"] = m[1]
		}
		writeJSON(w, 200, map[string]any{"success": true, "wifi": wifi})

	default:
		return false
	}
	return true
}

// ---------------------------------------------------------------------------
// Server
// ---------------------------------------------------------------------------

var token string

func main() {
	var port int
	var host string
	flag.IntVar(&port, "port", 8080, "listen port (default 8080)")
	flag.IntVar(&port, "p", 8080, "listen port (shorthand)")
	flag.StringVar(&host, "host", "127.0.0.1", "bind address (default 127.0.0.1)")
	flag.StringVar(&host, "bind", "127.0.0.1", "bind address (alias)")
	flag.StringVar(&token, "token", "", "bearer auth token (empty = disabled)")
	flag.Parse()

	mux := http.NewServeMux()
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		if r.Method == http.MethodOptions {
			writeJSON(w, 204, struct{}{})
			return
		}
		if token != "" && r.Header.Get("Authorization") != "Bearer "+token {
			writeJSON(w, 401, map[string]any{"error": "unauthorized"})
			return
		}

		var body map[string]any
		if r.Method == http.MethodPost {
			body = map[string]any{}
			if err := json.NewDecoder(r.Body).Decode(&body); err != nil && err.Error() != "EOF" {
				writeJSON(w, 400, map[string]any{"error": "invalid_request",
					"detail": "request body is not valid JSON"})
				return
			}
		} else {
			body = map[string]any{}
		}

		path := r.URL.Path
		switch {
		case path == "/api/health" && r.Method == http.MethodGet:
			handleHealth(w)
		case path == "/api/devices" && r.Method == http.MethodGet:
			handleDevices(w)
		default:
			if m := regexp.MustCompile(`^/api/device/([^/]+)(/.+)?$`).FindStringSubmatch(path); m != nil {
				serial, _ := url.PathUnescape(m[1])
				sub := m[2]
				if !handleDevice(w, r, serial, sub, body) {
					writeJSON(w, 404, map[string]any{"error": "not_found"})
				}
			} else {
				writeJSON(w, 404, map[string]any{"error": "not_found"})
			}
		}
	})

	fmt.Printf("Phone Control Hub (go) v%s\n", version)
	fmt.Printf("  listening : http://%s:%d\n", host, port)
	authState := "DISABLED (no --token)"
	if token != "" {
		authState = "bearer token"
	}
	fmt.Printf("  auth      : %s\n", authState)
	fmt.Println("  dashboard : open ../dashboard/dashboard.html and connect")

	if err := http.ListenAndServe(host+":"+strconv.Itoa(port), mux); err != nil {
		fmt.Fprintln(os.Stderr, "server error:", err)
		os.Exit(1)
	}
}

// ---------------------------------------------------------------------------
// Small utils
// ---------------------------------------------------------------------------

func str(v any) string {
	s, _ := v.(string)
	return s
}

func firstErr(errs ...*apiError) *apiError {
	for _, e := range errs {
		if e != nil {
			return e
		}
	}
	return nil
}

func orDefault(s, def string) string {
	if strings.TrimSpace(s) == "" {
		return def
	}
	return s
}
