# Phone Control Hub — Agent v3.0.0

Desktop control plane for Android devices.

## Quick start
```bash
python agent/agent_server.py --port 8443 --open      # LAN-trust mode
python agent/agent_server.py --port 8443             # pairing mode (prints code)
python agent/gui/gui.py                              # GUI
sudo bash agent/scripts/install.sh                   # systemd service
```

Windows:
```powershell
python agent\agent_server.py --port 8443 --open
.\agent\scripts\install.ps1                          # service + autostart
```

Components:
- `agent.py`         — AgentCore building blocks (ADB manager, security,
                       scrcpy 5.1 wire protocol, sessions)
- `agent_server.py`  — AgentCore composition + discovery beacon + relay client
- `agent_http.py`    — full REST+WS surface (65 routes; v1+v2+v3)
- `gui/gui.py`       — Tkinter GUI
- `service/`         — systemd unit + Windows service notes
- `scripts/`         — installers (Linux bash, Windows PowerShell)

See docs/V3_GUIDE.md for the full manual.
