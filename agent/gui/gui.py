#!/usr/bin/env python3
"""Phone Control Hub v3.0.0 — Agent GUI (Tkinter).

Tray-style window: status, pairing, relay, open dashboard.
Falls back gracefully on headless boxes (prints a note, exits 1 — use the
service or CLI instead).
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import urllib.request

_HERE = os.path.dirname(os.path.abspath(__file__))          # agent/gui
_ROOT = os.path.dirname(os.path.dirname(_HERE))              # repo root
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from agent.agent import VERSION  # noqa: E402


def open_url(url: str):
    for cmd in (["xdg-open", url], ["open", url]):
        try:
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            return
        except OSError:
            continue
    if os.name == "nt":
        os.startfile(url)  # type: ignore[attr-defined]


def main() -> int:
    try:
        import tkinter as tk
        from tkinter import messagebox, scrolledtext
    except ImportError:
        print("GUI unavailable (no tkinter / no display). "
              "Use `python agent/agent_server.py` or the service instead.")
        return 1

    try:
        root = tk.Tk()
    except Exception as e:                     # headless: no $DISPLAY
        print(f"GUI unavailable ({e}). "
              "Use `python agent/agent_server.py` or the service instead.")
        return 1

    from agent import agent_http as H
    from agent import agent_server as S

    root.title(f"Phone Control Hub Agent v{VERSION}")
    root.geometry("760x560")
    root.minsize(640, 480)

    dark = {"bg": "#0b0f1a", "fg": "#e6edf7"}
    root.configure(**dark)
    style = {"bg": "#111827", "fg": "#e6edf7", "relief": "flat",
             "bd": 0, "highlightthickness": 0}
    accent = "#22d3ee"

    status = {"text": "Starting…", "port": 8443, "proc": None}

    header = tk.Label(root, text=f"📱 Phone Control Hub Agent v{VERSION}",
                      font=("Segoe UI", 16, "bold"), bg=dark["bg"],
                      fg=accent)
    header.pack(pady=(14, 2))
    sub = tk.Label(root, text="Desktop control plane for Android devices",
                   bg=dark["bg"], fg="#8b94a7", font=("Segoe UI", 10))
    sub.pack(pady=(0, 10))

    box = tk.Frame(root, bg="#111827", padx=14, pady=10)
    box.pack(fill="x", padx=16)
    dot = tk.Label(box, text="●", fg="#f87171", bg="#111827", font=(None, 14))
    dot.grid(row=0, column=0, padx=(0, 8))
    lbl = tk.Label(box, text="stopped", bg="#111827", fg=dark["fg"],
                   font=("Segoe UI", 11))
    lbl.grid(row=0, column=1)
    url_lbl = tk.Label(box, text="", bg="#111827", fg=accent, cursor="hand2",
                       font=("Consolas", 10))
    url_lbl.grid(row=1, column=1, sticky="w", pady=(4, 0))

    def set_status(ok: bool, text: str, url: str = ""):
        dot.configure(fg="#34d399" if ok else "#f87171")
        lbl.configure(text=text)
        url_lbl.configure(text=url)
        if url:
            url_lbl.unbind("<Button-1>")
            url_lbl.bind("<Button-1>", lambda e: open_url(url))

    # ---- controls ------------------------------------------------------
    row = tk.Frame(root, bg=dark["bg"])
    row.pack(fill="x", padx=16, pady=10)

    def btn(parent, text, cmd):
        b = tk.Button(parent, text=text, command=cmd, bg="#1f2937",
                      fg=dark["fg"], activebackground="#111827",
                      activeforeground="#22d3ee", relief="flat", padx=14,
                      pady=8, font=("Segoe UI", 10, "bold"))
        return b

    log_box = scrolledtext.ScrolledText(root, bg="#0b1220", fg="#8b94a7",
                                        font=("Consolas", 9), height=14,
                                        relief="flat", bd=0)
    log_box.pack(fill="both", expand=True, padx=16, pady=(4, 16))
    log_box.tag_config("ok", foreground="#34d399")
    log_box.tag_config("err", foreground="#f87171")
    log_box.tag_config("info", foreground="#22d3ee")

    def log(line: str, tag: str = ""):
        log_box.configure(state="normal")
        log_box.insert("end", line + "\n", tag if tag else ())
        log_box.see("end")
        log_box.configure(state="disabled")

    # ---- agent lifecycle ------------------------------------------------
    def start_agent():
        if status["proc"] and status["proc"].poll() is None:
            return
        port = status["port"]
        proc = subprocess.Popen(
            [sys.executable, os.path.join(_HERE, "agent_server.py"),
             "--port", str(port), *status.get("extra_args", [])],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=_ROOT)
        status["proc"] = proc
        threading.Thread(target=_tail, args=(proc,), daemon=True).start()

        def wait_up():
            for _ in range(50):
                try:
                    with urllib.request.urlopen(
                            f"http://127.0.0.1:{port}/api/health", timeout=2) as r:
                        if r.status == 200:
                            lan_ip = "127.0.0.1"
                            try:
                                from agent.agent_server import AgentCore
                                ips = AgentCore.local_ips()
                                lan_ip = ips[0] if ips else lan_ip
                            except Exception:
                                pass
                            url = f"http://{lan_ip}:{port}"
                            set_status(True, f"running on port {port}", url)
                            log(f"agent up: {url}", "ok")
                            return
                except OSError:
                    time.sleep(0.25)
            set_status(False, "failed to start — see log")
            log("agent did not answer /api/health", "err")
        threading.Thread(target=wait_up, daemon=True).start()

    def _tail(proc):
        assert proc.stdout
        for raw in iter(proc.stdout.readline, b""):
            line = raw.decode("utf-8", "replace").rstrip()
            tag = "err" if (" Error" in line or "Traceback" in line) else ""
            log(line, tag)

    def stop_agent():
        proc = status.get("proc")
        if not proc or proc.poll() is not None:
            return
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        set_status(False, "stopped")
        log("agent stopped", "info")

    def pair_now():
        port = status["port"]
        try:
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/pair/new",
                data=b'{"scope":"admin"}', method="POST",
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=5) as r:
                import json as J
                out = J.loads(r.read())
                code = out.get("code", "??????")
                log(f"pairing code: {code} (valid {out.get('expires_in')}s)",
                   "info")
                messagebox.showinfo(
                    "Pairing",
                    f"Enter this code in the dashboard once:\n\n    {code}\n\n"
                    f"Valid for {out.get('expires_in')} seconds.")
        except Exception as e:
            log(f"pairing failed: {e}", "err")

    def open_dashboard():
        open_url(f"http://127.0.0.1:{status['port']}/dashboard")

    btn(row, "▶ Start", start_agent).pack(side="left", padx=(0, 8))
    btn(row, "⏹ Stop", stop_agent).pack(side="left", padx=(0, 8))
    btn(row, "🔗 Pair", pair_now).pack(side="left", padx=(0, 8))
    btn(row, "🖥 Dashboard", open_dashboard).pack(side="left", padx=(0, 8))
    port_entry = tk.Entry(row, width=7, bg="#1f2937", fg=accent, relief="flat",
                          insertbackground=accent, justify="center")
    port_entry.insert(0, "8443")
    port_entry.pack(side="right")
    tk.Label(row, text="port", bg=dark["bg"], fg="#8b94a7").pack(side="right")

    def on_port_change(*_):
        try:
            status["port"] = int(port_entry.get())
        except ValueError:
            pass
    port_entry.bind("<KeyRelease>", on_port_change)

    log("Phone Control Hub Agent GUI ready.", "info")
    log("Start the agent, then open the dashboard or pair a browser.")
    set_status(False, "stopped")
    root.protocol("WM_DELETE_WINDOW", lambda: (stop_agent(), root.destroy()))
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
