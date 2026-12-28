#!/usr/bin/env bash
# Zeigt das Dashboard im Vollbild. Wird beim Anmelden am Desktop automatisch gestartet.
# Beenden: Menue > Einstellungen > System > "Kiosk beenden", oder Alt+F4.
cd "$(dirname "$0")" || exit 1
data="$PWD/data"

rm -f "$data/kiosk-stop"
until curl -fs http://localhost:8080/api/status >/dev/null; do sleep 1; done

while [ ! -e "$data/kiosk-stop" ]; do
  # Eigenes Profil, damit das Dashboard nichts mit dem normalen Browser zu tun hat.
  # Sauber beendet (Alt+F4): Schluss. Abgestuerzt: neu starten.
  chromium --kiosk --user-data-dir="$data/chromium" --password-store=basic --no-first-run --noerrdialogs \
    --hide-crash-restore-bubble --disable-features=Translate --disable-pinch --overscroll-history-navigation=0 \
    "http://localhost:8080/#kiosk=$(cat "$data/kiosk-token")" && break
  sleep 2
done
