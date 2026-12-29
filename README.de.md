# SimpleHomeDashboard

[English](README.md) | **Deutsch**

Ein Familien-Dashboard für einen Raspberry Pi 4 mit Bildschirm. Es zeigt Wetter, Abfahrten, Kalender, Uhr, To-dos, Speiseplan, Einkaufsliste und Haushaltsaufgaben mit Punkten und startet beim Einschalten des Pi im Vollbild.

## Installieren

Du brauchst einen Raspberry Pi mit **Raspberry Pi OS (64 Bit) Desktop** und Internet.

1. Öffne am Pi das **Terminal** (schwarzes Symbol oben links).
2. Kopiere diese Zeile hinein und drücke Enter. Falls ein Passwort verlangt wird, ist das deines Pi-Benutzers gemeint.

   ```bash
   curl -fsSL https://raw.githubusercontent.com/afoni95/SimpleHomeDashboard/main/install.sh | bash
   ```
3. Neu starten: `sudo reboot`

Auf dem Willkommensbildschirm legst du dein Admin-Konto an (Name und 4-stellige PIN). Dort steht auch eine Adresse wie `http://<IP-deines-Pi>:8080`. Wenn du lieber am Handy oder Computer tippst, öffne sie dort im selben WLAN.

Der Installer schaltet die Bildschirmabschaltung aus und die automatische Anmeldung am Desktop ein. So läuft das Dashboard nach einem Stromausfall von selbst wieder an.

## Einrichten

Der Menüknopf (drei Striche) ist unten rechts. Am Pi brauchst du für beide Menüpunkte die Admin-PIN.

Unter **Anpassen** änderst du das Layout:

- Widgets verschieben, vergrößern, hinzufügen (**+ Widget**) und entfernen.
- Das Zahnrad am Widget öffnet dessen Optionen, etwa den Wetterort, die Haltestelle oder das Ausblenden künftiger Aufgaben.
- Zum Schluss auf **Speichern** tippen.

Alles andere steht unter **Einstellungen**:

| Bereich | Was du dort einstellst |
|---|---|
| Allgemein | Sprache (Deutsch, English), Farbschema, automatische Abmeldung |
| Anzeige | Dimmen nach Zeitplan oder bei Inaktivität |
| Personen | Familienmitglieder mit PIN und Farbe |
| Kalender | iCal-Adressen, z. B. Familie oder Abfall |
| Aufgaben | Haushaltsaufgaben, Rhythmus, Punkte an/aus |
| Gerichte | Gerichte mit Zutaten |
| Einkaufsliste | Artikel auf der Einkaufsliste |
| Fernzugriff | API-Key für den Zugriff von außen |
| System | Updates, Kiosk beenden |

### Abfahrten

Tippe auf das Zahnrad, wähle einen Verkehrsverbund, suche eine Haltestelle und tippe auf einen Treffer. Danach kannst du nach Linie und Richtung (Teil des Zielnamens) filtern.

| Verbund | Zugang |
|---|---|
| VBN (Bremen, Niedersachsen) | Ohne Schlüssel, Abfahrten über [DBF](https://dbf.finalrewind.org/?hafas=VBN) |
| VVO (Sachsen), VRN (Rhein-Neckar), VRR (Rhein-Ruhr, Testsystem) | Ohne Schlüssel, über TRIAS |
| Andere, z. B. [MobiData BW](https://www.mobidata-bw.de/dataset/trias) für Baden-Württemberg | TRIAS-Zugang beim Verbund anfragen und unter **Eigener TRIAS-Zugang** eintragen |

Der eigene TRIAS-Zugang gilt für alle Widgets, die ihn nutzen.

### Dimmen

Beide Regeln sind anfangs aus. Voreingestellt sind 22:00 bis 06:00 Uhr für den Zeitplan und 5 Minuten für die Inaktivität, jeweils mit 10 % Helligkeit. Greifen beide, gilt der niedrigere Wert. Jede Eingabe setzt die Wartezeit zurück und pausiert den Zeitplan für eine Minute.

Der Browser dunkelt nur das Bild ab. Die Hintergrundbeleuchtung eines LCDs bleibt an.

### Personen und Abmeldung

Am Pi tippst du auf einen Namen, um festzulegen, wer die Punkte für eine Aufgabe bekommt. Die Auswahl endet nach fünf Minuten ohne Eingabe oder wenn du den Namen noch einmal antippst. Am Handy oder PC wechselst du das Konto mit der PIN.

**Automatische Abmeldung** legt fest, nach wie vielen Minuten ohne Eingabe die Anmeldung auf allen Geräten endet (0 = aus). Der Pi zeigt das Dashboard weiter an, sperrt es aber. Zum Entsperren tippst du auf deinen Namen und gibst deine PIN ein. Die PIN zum Entsperren lässt sich abschalten, Einstellungen und Layout brauchen trotzdem die Admin-PIN.

## Speiseplan und Einkaufsliste

Füge die Widgets **Speiseplan** und **Einkaufsliste** unter **Anpassen > + Widget** hinzu.

1. Tippe im Speiseplan auf **Planen** oder **+** und wähle ein Gericht oder lege eines an. Jede Zutat bekommt eine eigene Zeile, z. B. „250 g Mehl“.
2. Tippe auf das geplante Gericht, wähle ab, was du schon hast, und tippe auf **Auf die Einkaufsliste**. Was schon auf der Liste steht, wird übersprungen. Unterschiedliche Mengen werden nicht addiert.
3. Hake Einkäufe ab und räume danach mit **Gekaufte löschen** auf.

Wenn du ein Gericht bearbeitest, ändert es sich an allen Tagen. **Vom Plan nehmen** gilt nur für den gewählten Tag und lässt die Einkaufsliste unverändert.

## UV und Pollen

Die Wetteransicht **Heute** zeigt den höchsten UV-Index und die stärkste Pollenart des Tages. Tippe darauf, um alle sechs Arten in Körnern pro Kubikmeter zu sehen. Ein Strich bedeutet, dass Daten fehlen. Die Pollenprognose gibt es nur für Europa.

## Aktualisieren

Tippe unter **Einstellungen > System** auf **Nach Updates suchen** und dann auf **Jetzt aktualisieren**.

Die neue Version wird zuerst mit einer Kopie deiner Daten getestet. Klappt das nicht, läuft die alte weiter. Braucht ein Update zusätzliche Pakete, führe den Installationsbefehl noch einmal aus. Deine Daten bleiben erhalten.

## Fernzugriff

Der Zugriff aus dem Internet ist gesperrt, bis du ihn freischaltest:

1. Tippe unter **Einstellungen > Fernzugriff** auf **API-Key erzeugen** und notiere den Schlüssel. Er wird nur einmal angezeigt.
2. Leite im Router **nur TCP-Port 8443** auf den Pi weiter. Port 8080 ist unverschlüsselt und nur für das Heimnetz gedacht.

Anfragen über Port 8443 laufen über HTTPS und brauchen den API-Key sowie eine Anmeldung mit Name und PIN. Nach fünf falschen PINs wird das Konto zeitweise gesperrt.

Das Zertifikat ist selbst signiert. Clients müssen deshalb den Fingerabdruck prüfen, der unter **Fernzugriff** steht. Ein eigenes Zertifikat legst du als `data/cert.pem` und `data/key.pem` ab.

<details>
<summary>API für Entwickler</summary>

```bash
# Anmelden (liefert {"token": ..., "user": ...}, 90 Tage gültig)
curl -k https://DEINE-ADRESSE:8443/api/login -H "X-API-Key: $KEY" \
  -H "Content-Type: application/json" -d '{"name": "Anna", "pin": "1234"}'

# Daten abrufen
curl -k https://DEINE-ADRESSE:8443/api/chores -H "X-API-Key: $KEY" -H "Authorization: Bearer $TOKEN"
```

| Pfad | Inhalt |
|---|---|
| `GET /api/status` | `revision` ändert sich, sobald sich Daten ändern, und lässt sich günstig abfragen |
| `GET /api/weather` | Aktuell, stündlich, 7 Tage |
| `GET /api/departures?stop=ID` | Abfahrten mit Echtzeitdaten |
| `GET /api/events?start=2026-01-01&days=31` | Termine aller Kalender |
| `/api/todos`, `/api/chores` | Lesen, anlegen, abhaken |
| `GET /api/points?month=2026-01` | Punkte je Person |

Das vollständige Schema steht unter `/openapi.json`. `-k` überspringt die Zertifikatsprüfung, nutze es also nur zum Testen.
</details>

## Hilfe

| Problem | Lösung |
|---|---|
| Kiosk verlassen | **Einstellungen > System > Kiosk beenden und Desktop zeigen** oder Alt+F4. Neu starten über das Symbol auf dem Desktop. |
| PIN vergessen | `cd ~/HomeDashboard && .venv/bin/python -m app --pin NAME 1234 && sudo systemctl restart homedashboard` |
| Server startet nicht | `journalctl -u homedashboard -n 50` zeigt den Grund |
| Daten sichern | Ordner `~/HomeDashboard/data` kopieren |
| Deinstallieren | `sudo systemctl disable --now homedashboard`, dann `~/HomeDashboard` und `~/.config/autostart/homedashboard.desktop` löschen |

## Entwickeln

Das Backend in `app/` ist Python mit FastAPI und SQLite. Das Frontend in `web/` kommt ohne Build-Schritt aus.

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m app             # http://localhost:8080
.venv/bin/python tests/test_app.py  # Tests
```

Alle Texte der Oberfläche und Fehlermeldungen stehen in `web/translations/german.json` und `english.json`. Beide Dateien brauchen dieselben Schlüssel, das prüfen die Tests.

Neue Spalten oder Tabellen hängst du als Eintrag an `MIGRATIONS` in `app/db.py` an.

## Quellen

Wetterdaten von [Open-Meteo](https://open-meteo.com/) (CC BY 4.0), Pollendaten von [CAMS ENSEMBLE via Open-Meteo](https://open-meteo.com/en/docs/air-quality-api), Raster von [GridStack](https://gridstackjs.com/) (MIT).

## Lizenz

Copyright (C) 2026 afoni95. Lizenziert unter der [GNU General Public License v3.0](LICENSE), ohne jede Gewährleistung. GridStack in `web/vendor/` steht weiterhin unter seiner eigenen [MIT-Lizenz](web/vendor/gridstack-LICENSE.txt).
