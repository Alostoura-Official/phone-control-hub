#!/usr/bin/env bash
# Phone Control Hub v3.0.0 — Linux installer / service manager.
# Usage:
#   sudo bash agent/scripts/install.sh            # install to /opt + systemd
#   sudo bash agent/scripts/install.sh --open     # LAN-trust mode (no token)
#   sudo bash agent/scripts/install.sh --uninstall
#   bash agent/scripts/install.sh --user          # ~ user service (no sudo)
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"      # agent/scripts
AGENT_DIR="$(dirname "$HERE")"                            # agent/
REPO="$(dirname "$AGENT_DIR")"                            # repo root
INSTALL_ROOT="${PCH_INSTALL_ROOT:-/opt/phone-control-hub}"
SERVICE_NAME="phonecontrolhub"
MODE="service"
EXTRA_ARGS=""

log() { printf "\033[36m[pch]\033[0m %s\n" "$*"; }
die() { printf "\033[31m[pch] error:\033[0m %s\n" "$*" >&2; exit 1; }

for arg in "$@"; do
  case "$arg" in
    --open)        EXTRA_ARGS="$EXTRA_ARGS --open" ;;
    --user)        MODE="user" ;;
    --uninstall)   MODE="uninstall" ;;
    --port=*)      PORT="${arg#--port=}" ;;
    *) EXTRA_ARGS="$EXTRA_ARGS $arg" ;;
  esac
done
PORT="${PORT:-8443}"

have_systemd() { [ -d /run/systemd/system ] && command -v systemctl >/dev/null; }

uninstall() {
  log "stopping service…"
  if have_systemd; then
    sudo systemctl disable --now "${SERVICE_NAME}.service" 2>/dev/null || true
    sudo rm -f "/etc/systemd/system/${SERVICE_NAME}.service"
    sudo systemctl daemon-reload || true
  fi
  log "removing $INSTALL_ROOT"
  sudo rm -rf "$INSTALL_ROOT"
  log "uninstalled."
}

install_user() {
  # systemd --user service (no root)
  mkdir -p ~/.config/systemd/user
  mkdir -p "$HOME/.local/share/phone-control-hub"
  DEST="$HOME/.local/share/phone-control-hub"
  rsync -a --delete "$REPO/" "$DEST/" --exclude .git --exclude __pycache__
  sed -e "s|/opt/phone-control-hub|$DEST|g" \
      -e "s|^User=.*||" \
      -e "s|--port 8443|--port $PORT$EXTRA_ARGS|" \
      "$REPO/agent/service/phonecontrolhub.service" \
      > ~/.config/systemd/user/${SERVICE_NAME}.service
  systemctl --user daemon-reload
  systemctl --user enable --now ${SERVICE_NAME}.service
  log "user service installed: systemctl --user status ${SERVICE_NAME}"
  log "dashboard: http://127.0.0.1:$PORT"
}

install_system() {
  log "installing to $INSTALL_ROOT …"
  mkdir -p "$INSTALL_ROOT"
  rsync -a --delete "$REPO/" "$INSTALL_ROOT/" --exclude .git --exclude __pycache__
  if have_systemd; then
    sed -e "s|--port 8443|--port $PORT $EXTRA_ARGS|" \
        "$INSTALL_ROOT/agent/service/phonecontrolhub.service" \
        > /etc/systemd/system/${SERVICE_NAME}.service
    systemctl daemon-reload
    systemctl enable --now ${SERVICE_NAME}.service
    sleep 1
    systemctl is-active --quiet ${SERVICE_NAME}.service \
      && log "service ACTIVE ✔" \
      || die "service failed: journalctl -u ${SERVICE_NAME} -n 30"
    log "dashboard: http://127.0.0.1:$PORT"
    log "LAN:       http://$(hostname -I 2>/dev/null | awk '{print $1}'):$PORT"
  else
    log "no systemd — start manually:"
    log "  python3 $INSTALL_ROOT/agent/agent_server.py --port $PORT $EXTRA_ARGS"
  fi
}

case "$MODE" in
  uninstall) uninstall ;;
  user)      install_user ;;
  *)         install_system ;;
esac
