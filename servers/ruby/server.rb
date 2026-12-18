#!/usr/bin/env ruby
# frozen_string_literal: true

# Phone Control Hub — Ruby backend.
#
# Implements the unified REST API (docs/API.md) with zero external gems:
# only the Ruby standard library + the `adb` binary on PATH.
#
# Usage:
#   ruby server.rb [--port 8080] [--host 127.0.0.1] [--token SECRET]

require "json"
require "open3"
require "optparse"
require "time"

VERSION = "1.0.0"
START   = Time.now
ADB_TIMEOUT = 30

# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
opts = { port: 8080, host: "127.0.0.1", token: nil }
OptionParser.new do |o|
  o.on("-p PORT", "--port PORT", Integer, "listen port (default 8080)") { |v| opts[:port] = v }
  o.on("--host HOST", "--bind HOST", "bind address (default 127.0.0.1)") { |v| opts[:host] = v }
  o.on("--token TOKEN", "bearer auth token") { |v| opts[:token] = v }
end.parse!

# ---------------------------------------------------------------------------
# ADB helpers
# ---------------------------------------------------------------------------
class AdbError < StandardError; end
class BadRequest < StandardError; end

def adb(*args, binary: false)
  out, _err, _status = Open3.capture3("adb", *args.map(&:to_s))
  out
rescue Errno::ENOENT
  raise AdbError, "adb binary not found on PATH"
end

def adb_shell(serial, command, binary: false)
  adb("-s", serial, "shell", command, binary: binary)
end

# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------
def int_arg!(body, key, lo = 0, hi = 100_000)
  v = body[key]
  raise BadRequest, "'#{key}' must be an integer in [#{lo}, #{hi}]" unless v.is_a?(Integer) && v.between?(lo, hi)
  v
end

def pkg_arg!(body)
  pkg = body["package"].to_s
  raise BadRequest, "'package' must be a valid package name" unless pkg.match?(/\A[A-Za-z0-9._]+\z/)
  pkg
end

def apk_arg!(body)
  path = body["apk_path"].to_s
  raise BadRequest, "'apk_path' must be an absolute path without shell metacharacters" \
    unless path.start_with?("/") && !path.match?(/[;&|`$><\s]/)
  path
end

# ---------------------------------------------------------------------------
# Handlers — each returns a Hash; handlers for POST take (serial, body)
# ---------------------------------------------------------------------------
DEVS_RE     = %r{\A/api/devices\z}.freeze
HEALTH_RE   = %r{\A/api/health\z}.freeze
DEV_RE      = %r{\A/api/device/(?<serial>[^/]+)(?<sub>/[^/]*)?\z}.freeze
APP_RE      = %r{\A/app/(?<action>[a-z]+)\z}.freeze

def handle_device(serial, sub, body)
  case sub
  when "/info"
    info = {}
    adb_shell(serial, "getprop").each_line do |line|
      m = line.strip.match(/^\[(.+?)\]:\s*\[(.*?)\]\s*$/)
      info[m[1]] = m[2] if m
    end
    { serial: serial, info: info }

  when "/shell"
    command = body["command"].to_s.strip
    raise BadRequest, "'command' must be a non-empty string" if command.empty?
    { success: true, output: adb_shell(serial, command) }

  when "/tap"
    x = int_arg!(body, "x")
    y = int_arg!(body, "y")
    adb_shell(serial, "input tap #{x} #{y}")
    { success: true }

  when "/swipe"
    dur = body["duration"] || 300
    raise BadRequest, "'duration' must be an integer in [0, 60000]" unless dur.is_a?(Integer) && dur.between?(0, 60_000)
    adb_shell(serial, "input swipe #{int_arg!(body, 'x1')} #{int_arg!(body, 'y1')} #{int_arg!(body, 'x2')} #{int_arg!(body, 'y2')} #{dur}")
    { success: true }

  when "/key"
    adb_shell(serial, "input keyevent #{int_arg!(body, 'keycode', 0, 999)}")
    { success: true }

  when "/text"
    text = body["text"]
    raise BadRequest, "'text' must be a non-empty string" unless text.is_a?(String) && !text.empty?
    require "uri"
    adb_shell(serial, "input text '#{URI.encode_www_form_component(text)}'")
    { success: true }

  when "/screenshot"
    png = adb_shell(serial, "screencap -p", binary: true)
    raise AdbError, "empty screenshot (device protected or offline?)" if png.nil? || png.empty?
    { success: true, image_base64: [png].pack("m0"), size: png.bytesize }

  when "/apps"
    apps = []
    adb_shell(serial, "pm list packages -f").each_line do |line|
      m = line.strip.match(%r{\Apackage:(.+)=(\w[\w.]*)\z})
      apps << { package: m[2], apk_path: m[1] } if m
    end
    apps.sort_by! { |a| a[:package] }
    { apps: apps, count: apps.size }

  when "/app/start"
    pkg = pkg_arg!(body)
    out = adb_shell(serial, "monkey -p #{pkg} -c android.intent.category.LAUNCHER 1")
    { success: true, output: out.strip }

  when "/app/stop"
    adb_shell(serial, "am force-stop #{pkg_arg!(body)}")
    { success: true }

  when "/app/install"
    out = adb("-s", serial, "install", "-r", apk_arg!(body))
    raise AdbError, (out.strip.empty? ? "install failed" : out.strip) unless out.downcase.include?("success")
    { success: true, output: out.strip }

  when "/app/uninstall"
    out = adb("-s", serial, "uninstall", pkg_arg!(body))
    raise AdbError, (out.strip.empty? ? "uninstall failed" : out.strip) unless out.downcase.include?("success")
    { success: true, output: out.strip }

  when "/battery"
    battery = {}
    adb_shell(serial, "dumpsys battery").each_line do |line|
      m = line.match(/^\s*(\w[\w ]*?)\s*:\s*(.+?)\s*$/)
      key = m && m[1].downcase
      battery[key] = m[2] if m && %w[level status powered health temperature voltage].include?(key)
    end
    { success: true, battery: battery }

  when "/wifi"
    wifi = { enabled: adb_shell(serial, "settings get global wifi_on").strip }
    info = adb_shell(serial, "dumpsys wifi | grep -m1 'mWifiInfo'") rescue ""
    ssid = info.to_s.match(/SSID:\s*([^,\s]+)/)
    wifi[:ssid] = ssid[1] if ssid
    { success: true, wifi: wifi }

  else
    nil # route not found
  end
end

# ---------------------------------------------------------------------------
# HTTP server (WEBrick — ships with the Ruby standard library)
# ---------------------------------------------------------------------------
require "webrick"
require "uri"

server = WEBrick::HTTPServer.new(
  Port: opts[:port],
  BindAddress: opts[:host],
  AccessLog: [],      # quiet
  Logger: WEBrick::Log.new($stderr, WEBrick::Log::ERROR),
)

server.mount_proc "/" do |req, res|
  begin
    res["Content-Type"] = "application/json; charset=utf-8"
    res["Access-Control-Allow-Origin"] = "*"
    res["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    res["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"

    if req.request_method == "OPTIONS"
      res.status = 204
      res.body = ""
      next
    end

    if opts[:token] && req["authorization"] != "Bearer #{opts[:token]}"
      res.status = 401
      res.body = JSON.generate({ error: "unauthorized" })
      next
    end

    path = URI(req.request_uri).path
    body = {}
    if req.request_method == "POST" && req.body && !req.body.empty?
      parsed = JSON.parse(req.body)
      raise BadRequest, "request body is not a JSON object" unless parsed.is_a?(Hash)
      body = parsed
    end

    result =
      if req.request_method == "GET" && path == "/api/health"
        { status: "ok", uptime: (Time.now - START).round(1), version: VERSION }
      elsif req.request_method == "GET" && path == "/api/devices"
        devices = []
        adb("devices").each_line.with_index do |line, i|
          next if i.zero?
          parts = line.strip.split(/\s+/)
          devices << { serial: parts[0], state: parts[1] } if parts.size >= 2
        end
        { devices: devices, count: devices.size }
      elsif (m = path.match(DEV_RE))
        handle_device(URI.decode_www_form_component(m[:serial]), m[:sub].to_s, body)
      end

    if result
      res.status = 200
      res.body = JSON.generate(result)
    else
      res.status = 404
      res.body = JSON.generate({ error: "not_found" })
    end
  rescue JSON::ParserError
    res.status = 400
    res.body = JSON.generate({ error: "invalid_request", detail: "request body is not valid JSON" })
  rescue BadRequest => e
    res.status = 400
    res.body = JSON.generate({ error: "invalid_request", detail: e.message })
  rescue AdbError => e
    res.status = 500
    res.body = JSON.generate({ error: "adb_error", output: e.message })
  end
end

puts "Phone Control Hub (ruby) v#{VERSION}"
puts "  listening : http://#{opts[:host]}:#{opts[:port]}"
puts "  auth      : #{opts[:token] ? 'bearer token' : 'DISABLED (no --token)'}"
puts "  dashboard : open ../dashboard/dashboard.html and connect"

trap("INT") { server.shutdown }
server.start
