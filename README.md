# SimpleHomeDashboard

**English** | [Deutsch](README.de.md)

A family dashboard for a Raspberry Pi 4 with a screen. It shows weather, departures, calendar, clock, to-dos, meal plan, shopping list, and household chores with points, and starts in full screen when the Pi boots.

The interface starts in German. To switch to English, open the menu (three lines, bottom right), tap the entry with the gear icon ⚙️ and choose **English** in the first dropdown. This README uses the English labels.

## Install

You need a Raspberry Pi with **Raspberry Pi OS (64-bit) Desktop** and an internet connection.

1. Open the **terminal** on the Pi (black icon at the top left).
2. Paste this line and press Enter. If asked for a password, use the one for your Pi user.

   ```bash
   curl -fsSL https://raw.githubusercontent.com/afoni95/SimpleHomeDashboard/main/install.sh | bash
   ```
3. Restart: `sudo reboot`

On the welcome screen, create your admin account (name and 4-digit PIN). The screen also shows an address like `http://<IP-of-your-Pi>:8080`. Open it on a phone or computer in the same Wi-Fi if you'd rather type there.

The installer turns off screen blanking and enables automatic desktop login, so the dashboard comes back after a power cut.

## Setup

The menu button (three lines) is at the bottom right. On the Pi, both menu items need the admin PIN.

**Customise** is for the layout:

- Move, resize, add (**+ Widget**) and remove widgets.
- The gear icon on a widget opens its options, such as weather location, transit stop, or hiding future chores.
- Press **Save** when you're done.

**Settings** has everything else:

| Section | What you set there |
|---|---|
| General | Language (German, English), color scheme, automatic logout |
| Display | Dimming on a schedule or when idle |
| People | Family members with PIN and color |
| Calendars | iCal addresses, e.g. family or waste collection |
| Chores | Chores, how often they repeat, points on/off |
| Meals | Meals with ingredients |
| Shopping list | Shopping list items |
| Remote access | API key for access from outside |
| System | Updates, exit kiosk |

### Departures

Tap the gear icon, pick a transit network, search for a stop and tap a result. After that you can filter by line and by direction (part of the destination name).

| Network | Access |
|---|---|
| VBN (Bremen, Lower Saxony) | No key needed, departures via [DBF](https://dbf.finalrewind.org/?hafas=VBN) |
| VVO (Saxony), VRN (Rhine-Neckar), VRR (Rhine-Ruhr, test system) | No key needed, via TRIAS |
| Others, e.g. [MobiData BW](https://www.mobidata-bw.de/dataset/trias) for Baden-Württemberg | Request TRIAS access from the network and enter it under **Own TRIAS access** |

Your own TRIAS access is shared by all widgets that use it.

### Dimming

Both rules are off by default. The schedule is preset to 22:00–06:00 and the idle timer to 5 minutes, each at 10% brightness. If both apply, the lower value wins. Any input resets the idle timer and pauses the schedule for one minute.

The browser only darkens the picture. An LCD's backlight stays on.

### People and logout

On the Pi, tap a name to choose who gets the points for a chore. The selection resets after five minutes without input, or when you tap the name again. On a phone or PC, you switch accounts with a PIN.

**Automatic logout** sets how many minutes without input end the session on all devices (0 = off). The Pi keeps showing the dashboard but locks it. To unlock it, tap your name and enter your PIN. You can turn off the PIN for unlocking, but settings and layout still need the admin PIN.

## Meal plan and shopping list

Add the **Meal plan** and **Shopping list** widgets under **Customise > + Widget**.

1. In the meal plan, tap **Plan** or **+** and pick a meal or create one. Put each ingredient on its own line, e.g. "250 g flour".
2. Tap the planned meal, deselect what you already have, and tap **Add to shopping list**. Items already on the list are skipped, but different quantities are not added up.
3. Check items off as you shop, then clear them with **Delete purchased**.

Editing a meal changes it on every day. **Remove from plan** only affects the selected day and leaves the shopping list alone.

## UV and pollen

The **Today** weather view shows the highest UV index and the strongest pollen type of the day. Tap it for all six types in grains per cubic meter. A dash means there is no data. The pollen forecast covers Europe only.

## Updating

Go to **Settings > System**, tap **Check for updates**, then **Update now**.

The new version is first tested on a copy of your data. If that fails, the old one keeps running. If an update needs extra packages, run the install command again. Your data is kept.

## Remote access

Access from the internet is blocked until you enable it:

1. Under **Settings > Remote access**, tap **Generate API key** and write the key down. It is shown only once.
2. In your router, forward **only TCP port 8443** to the Pi. Port 8080 is unencrypted and meant for the home network.

Requests on port 8443 use HTTPS and need the API key plus a login with name and PIN. Five wrong PINs lock the account temporarily.

The certificate is self-signed, so clients must check the fingerprint shown under **Remote access**. To use your own certificate, save it as `data/cert.pem` and `data/key.pem`.

<details>
<summary>API for developers</summary>

```bash
# Log in (returns {"token": ..., "user": ...}, valid for 90 days)
curl -k https://YOUR-ADDRESS:8443/api/login -H "X-API-Key: $KEY" \
  -H "Content-Type: application/json" -d '{"name": "Anna", "pin": "1234"}'

# Fetch data
curl -k https://YOUR-ADDRESS:8443/api/chores -H "X-API-Key: $KEY" -H "Authorization: Bearer $TOKEN"
```

| Path | Content |
|---|---|
| `GET /api/status` | `revision` changes whenever data changes, so you can poll it cheaply |
| `GET /api/weather` | Current, hourly, 7 days |
| `GET /api/departures?stop=ID` | Departures with real-time data |
| `GET /api/events?start=2026-01-01&days=31` | Events from all calendars |
| `/api/todos`, `/api/chores` | Read, create, check off |
| `GET /api/points?month=2026-01` | Points per person |

The full schema is at `/openapi.json`. `-k` skips certificate verification, so use it only for testing.
</details>

## Help

| Problem | Solution |
|---|---|
| Exit the kiosk | **Settings > System > Exit kiosk and show desktop**, or Alt+F4. Start it again from the desktop icon. |
| Forgot PIN | `cd ~/HomeDashboard && .venv/bin/python -m app --pin NAME 1234 && sudo systemctl restart homedashboard` |
| Server won't start | `journalctl -u homedashboard -n 50` shows why |
| Back up data | Copy the folder `~/HomeDashboard/data` |
| Uninstall | `sudo systemctl disable --now homedashboard`, then delete `~/HomeDashboard` and `~/.config/autostart/homedashboard.desktop` |

## Development

The backend in `app/` is Python with FastAPI and SQLite. The frontend in `web/` has no build step.

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m app             # http://localhost:8080
.venv/bin/python tests/test_app.py  # tests
```

All UI texts and error messages are in `web/translations/german.json` and `english.json`. Both files need the same keys; the tests check this.

For new columns or tables, append an entry to `MIGRATIONS` in `app/db.py`.

## Credits

Weather data from [Open-Meteo](https://open-meteo.com/) (CC BY 4.0), pollen data from [CAMS ENSEMBLE via Open-Meteo](https://open-meteo.com/en/docs/air-quality-api), grid by [GridStack](https://gridstackjs.com/) (MIT).

## License

Copyright (C) 2026 afoni95. Licensed under the [GNU General Public License v3.0](LICENSE), without any warranty. GridStack in `web/vendor/` stays under its own [MIT license](web/vendor/gridstack-LICENSE.txt).
