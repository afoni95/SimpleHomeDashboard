#!/usr/bin/env bash
# Holt die neueste Version von GitHub und startet neu. Laeuft die neue Version nicht, bleibt die alte.
# Wird vom Knopf "Jetzt aktualisieren" aufgerufen und funktioniert auch von Hand.
set -euo pipefail
cd "$(dirname "$0")"

dependencies() { .venv/bin/pip install --quiet --disable-pip-version-check -r requirements.txt; }

# Probelauf mit einer Kopie der Datenbank: laedt der Code, klappt die Migration?
trial() {
  local copy status=0
  copy="$(mktemp -d)"
  .venv/bin/python -c 'import sqlite3, sys; sqlite3.connect("data/dashboard.db").execute("VACUUM INTO ?", (sys.argv[1],))' "$copy/dashboard.db" &&
    HOMEDASHBOARD_DATA="$copy" .venv/bin/python -m app --check || status=1
  rm -rf "$copy"
  return $status
}

# In einer Funktion, weil git diese Datei waehrend des Laufs austauschen kann.
main() {
  local old pid
  old="$(git rev-parse HEAD)"
  git fetch --quiet
  git merge --ff-only '@{u}'
  if ! { dependencies && trial; }; then
    echo "Die neue Version laeuft hier nicht, zurueck zur bisherigen."
    git reset --keep "$old"
    dependencies
    exit 1
  fi
  # systemd startet den Dienst sofort wieder (Restart=always), dafuer ist kein sudo noetig.
  pid="$(systemctl show --property MainPID --value homedashboard)"
  if [ "${pid:-0}" -gt 1 ]; then kill "$pid"; fi
  exit 0
}

main "$@"
