#!/usr/bin/env bash
# Richtet das HomeDashboard auf einem Raspberry Pi (Raspberry Pi OS 64 Bit, Desktop) ein:
#   curl -fsSL https://raw.githubusercontent.com/afoni95/SimpleHomeDashboard/main/install.sh | bash
# Kann gefahrlos noch einmal ausgefuehrt werden, Daten bleiben erhalten.
set -euo pipefail

REPO="${HOMEDASHBOARD_REPO:-https://github.com/afoni95/SimpleHomeDashboard.git}"
DIR="$HOME/HomeDashboard"

step() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
fail() { printf '\n\033[1;31mFehler: %s\033[0m\n' "$*" >&2; exit 1; }

desktop_entry() {
  cat <<EOF
[Desktop Entry]
Type=Application
Name=HomeDashboard
Comment=Dashboard im Vollbild starten
Exec=/bin/bash $DIR/kiosk.sh
Icon=user-home
Terminal=false
EOF
}

# In einer Funktion, damit ein abgebrochener Download nie halb ausgefuehrt wird.
main() {
  [ "$(id -u)" -ne 0 ] || fail "Bitte ohne sudo starten. Das Skript fragt selbst nach dem Passwort, wenn es noetig ist."
  command -v apt-get >/dev/null || fail "Dieses Skript ist fuer Raspberry Pi OS gedacht."

  step "Pakete installieren (dauert ein paar Minuten)"
  sudo apt-get update -qq
  sudo apt-get install -y -qq git curl openssl procps python3-venv chromium fonts-noto-color-emoji

  step "HomeDashboard laden"
  if [ -d "$DIR/.git" ]; then
    git -C "$DIR" pull --ff-only
  else
    git clone --quiet "$REPO" "$DIR"
  fi
  cd "$DIR"
  python3 -m venv .venv
  .venv/bin/pip install --quiet --disable-pip-version-check -r requirements.txt

  step "Autostart einrichten"
  sudo tee /etc/systemd/system/homedashboard.service >/dev/null <<EOF
[Unit]
Description=HomeDashboard
After=network.target

[Service]
User=$(id -un)
WorkingDirectory=$DIR
ExecStart=$DIR/.venv/bin/python -m app
Restart=always
RestartSec=2
NoNewPrivileges=true
ProtectSystem=full

[Install]
WantedBy=multi-user.target
EOF
  sudo systemctl daemon-reload
  sudo systemctl enable --quiet homedashboard
  sudo systemctl restart homedashboard

  # XDG-Autostart funktioniert unter labwc, wayfire und X11 gleichermassen.
  local desktop
  desktop="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
  mkdir -p "$HOME/.config/autostart" "$HOME/.local/share/applications"
  desktop_entry > "$HOME/.config/autostart/homedashboard.desktop"
  desktop_entry > "$HOME/.local/share/applications/homedashboard.desktop"
  if [ -d "$desktop" ]; then desktop_entry > "$desktop/homedashboard.desktop"; fi

  if command -v raspi-config >/dev/null; then
    step "Bildschirm immer an, Desktop ohne Anmeldung"
    sudo raspi-config nonint do_blanking 1
    sudo raspi-config nonint do_boot_behaviour B4
  fi

  step "Starten"
  for _ in $(seq 30); do
    if curl -fs http://localhost:8080/api/status >/dev/null; then
      printf '\n\033[1;32mFertig!\033[0m Jetzt einmal neu starten, dann erscheint der Willkommens-Bildschirm:\n\n    sudo reboot\n\n'
      printf 'Oder gleich am Handy/Computer im selben WLAN einrichten: http://%s:8080\n\n' "$(hostname -I | cut -d' ' -f1)"
      return
    fi
    sleep 1
  done
  fail "Der Server startet nicht. Details zeigt: journalctl -u homedashboard -n 50"
}

main "$@"
