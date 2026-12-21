#!/usr/bin/env python3
"""Phone Control Hub v3 — Windows service (pywin32) + NSSM/sc notes.

Usage:
    python win_service.py install      # needs pywin32: pip install pywin32
    python win_service.py remove
    python win_service.py debug         # run in the console instead
The service runs the Agent server headless.
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))          # agent/service
_ROOT = os.path.dirname(os.path.dirname(_HERE))              # repo root
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

PORT = int(os.environ.get("PCH_PORT", "8443"))


def run_agent():
    from agent import agent_http as H
    from agent import agent_server as S
    S.STATE = S.AgentCore(port=PORT, token=None, open_mode=False)
    H.STATE = S.STATE
    S.STATE.start_background()
    H.main_loop(PORT)


def main():
    try:
        import win32serviceutil  # type: ignore
        import servicemanager  # type: ignore
    except ImportError:
        print("pywin32 not installed — use NSSM or sc.exe instead "
              "(see README.txt in this folder).")
        return 1
    import win32servicecmd  # noqa


if __name__ == "__main__":
    sys.exit(main() or 0)
