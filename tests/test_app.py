"""Startet den echten Server mit leerer Datenbank und prueft ihn ueber HTTP. Aufruf: python tests/test_app.py"""
import http.server
import json
import os
import re
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
LAN, REMOTE, FAKE = "http://127.0.0.1:18080", "https://127.0.0.1:18443", "http://127.0.0.1:18081"
TODAY = date.today()

data = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ |= {"HOMEDASHBOARD_DATA": data.name, "HOMEDASHBOARD_PORT": "18080", "HOMEDASHBOARD_REMOTE_PORT": "18443"}
sys.path.insert(0, str(ROOT))
from app import api, i18n, sources  # noqa: E402

NO_VERIFY = ssl._create_unverified_context()  # selbst signiertes Testzertifikat


def call(method, path, body=None, token=None, key=None, base=LAN, raw=False):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if key:
        headers["X-API-Key"] = key
    request = urllib.request.Request(base + path, json.dumps(body).encode() if body is not None else None, headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30, context=NO_VERIFY if base == REMOTE else None) as response:
            content = response.read()
            return response.status, content if raw else json.loads(content)
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def ok(*args, **kwargs):
    code, body = call(*args, **kwargs)
    assert code == 200, (args, code, body)
    return body


def refused(expected, *args, **kwargs):
    code, body = call(*args, **kwargs)
    assert code == expected, (args, code, body)


# --- Falscher Kalender- und TRIAS-Server ---

ICS = f"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:test
BEGIN:VEVENT
UID:1
SUMMARY:<b>Restm\u00fcll</b>
DTSTART;VALUE=DATE:20240101
DTEND;VALUE=DATE:20240102
RRULE:FREQ=DAILY
END:VEVENT
BEGIN:VEVENT
UID:2
SUMMARY:Urlaub
DTSTART;VALUE=DATE:20250610
DTEND;VALUE=DATE:20250613
END:VEVENT
BEGIN:VEVENT
UID:3
SUMMARY:Party
DTSTART:20250611T200000Z
DTEND:20250611T210000Z
END:VEVENT
END:VCALENDAR
"""


def trias_reply(request: str) -> str:
    wrap = '<t:Trias xmlns:t="http://www.vdv.de/trias"><t:ServiceDelivery><t:DeliveryPayload>{}</t:DeliveryPayload></t:ServiceDelivery></t:Trias>'
    at = lambda minutes: (datetime.now(timezone.utc) + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")
    if "LocationInformationRequest" in request:
        assert "A &amp; B" in request, "Suchtext muss escaped sein"
        return wrap.format("<t:LocationInformationResponse><t:LocationResult><t:Location><t:StopPoint><t:StopPointRef>de:1</t:StopPointRef>"
            "<t:StopPointName><t:Text>Markt</t:Text></t:StopPointName></t:StopPoint><t:LocationName><t:Text>Musterstadt</t:Text></t:LocationName>"
            "</t:Location></t:LocationResult></t:LocationInformationResponse>")  # fmt: skip
    if "leer" in request:
        return wrap.format("<t:StopEventResponse><t:ErrorMessage><t:Code>-4030</t:Code><t:Text><t:Text>STOPEVENT_NOEVENTFOUND</t:Text></t:Text></t:ErrorMessage></t:StopEventResponse>")
    event = lambda planned, extra, service: (
        f"<t:StopEventResult><t:StopEvent><t:ThisCall><t:CallAtStop><t:ServiceDeparture><t:TimetabledTime>{at(planned)}</t:TimetabledTime>{extra}"
        f"</t:ServiceDeparture></t:CallAtStop></t:ThisCall><t:Service>{service}<t:DestinationText><t:Text>Bahnhof</t:Text></t:DestinationText>"
        "</t:Service></t:StopEvent></t:StopEventResult>")  # fmt: skip
    line = "<t:PublishedLineName><t:Text>{}</t:Text></t:PublishedLineName>"
    return wrap.format("<t:StopEventResponse>"
        + event(9, "", line.format("v11") + "<t:Cancelled>true</t:Cancelled>")
        + event(-3, f"<t:EstimatedTime>{at(4)}</t:EstimatedTime>", f"<t:ServiceSection>{line.format('v12')}</t:ServiceSection>")
        + event(-5, "", line.format("weg")) + "</t:StopEventResponse>")  # fmt: skip


class Fake(http.server.BaseHTTPRequestHandler):
    def reply(self, text):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(text.encode())

    def do_GET(self):
        self.reply(ICS if self.path == "/cal.ics" else "kein Kalender")

    def do_POST(self):
        self.reply(trias_reply(self.rfile.read(int(self.headers["Content-Length"])).decode()))

    def log_message(self, *_):
        pass


# --- Tests ---


def test_rhythm():
    d = date.fromisoformat
    assert api.next_due(d("2026-01-31"), 1, "months", d("2026-01-31")) == d("2026-02-28")
    assert api.next_due(d("2026-01-31"), 1, "months", d("2026-02-28")) == d("2026-03-31"), "31. muss der 31. bleiben"
    assert api.next_due(d("2026-06-01"), 2, "weeks", d("2026-06-03")) == d("2026-06-15"), "zu spaet erledigt verschiebt den Wochentag nicht"
    assert api.can_complete(d("2026-06-08"), 1, "weeks", d("2026-06-06"), False), "vorziehen geht"
    assert not api.can_complete(d("2026-06-15"), 1, "weeks", d("2026-06-06"), False), "aber nur einen Termin weit"
    assert not api.can_complete(d("2026-06-08"), 1, "weeks", d("2026-06-03"), True), "verspaetet erledigt: heute nicht noch einmal"


def test_translations():
    """Alle Sprachen haben dieselben Schluessel und Platzhalter, und jeder im Code benutzte Schluessel existiert."""
    def leaves(node, path=""):
        if isinstance(node, (dict, list)):
            for key, value in node.items() if isinstance(node, dict) else enumerate(node):
                yield from leaves(value, f"{path}.{key}" if path else str(key))
        else:
            assert node, path
            yield path, sorted(re.findall(r"{(\w+)}", node))

    german = dict(leaves(i18n.TEXTS["german"]))
    groups = {key[:end] for key in german for end in range(len(key) + 1) if key[end:end + 1] in ("", ".")}
    for language, texts in i18n.TEXTS.items():
        assert dict(leaves(texts)) == german, language
    for file in [*(ROOT / "web").glob("*.js"), *(ROOT / "app").glob("*.py")]:
        for key in re.findall(r'\b(?:t|bold)\("([^"]+)"', file.read_text("utf-8")):
            assert key in groups, (file.name, key)


def test_exposure():
    day = TODAY.isoformat()
    forecast = {"current": {}, "hourly": {"time": []}, "daily": {"time": [day], "uv_index_max": [4.5]}}
    air = {"hourly": {"grass_pollen": [0, None, 3, 1], "birch_pollen": [None], "olive_pollen": [0]}}
    with patch.object(sources, "fetch", side_effect=[json.dumps(forecast), json.dumps(air)]) as fetch:
        report = sources.weather(48, 9)
        assert report["daily"][0]["uv_index_max"] == 4.5
        assert report["pollen"]["grass_pollen"] == 3
        assert report["pollen"]["birch_pollen"] is None and report["pollen"]["olive_pollen"] == 0
        assert "uv_index_max" in fetch.call_args_list[0].args[0]
        assert "grass_pollen" in fetch.call_args_list[1].args[0]
    with patch.object(sources, "fetch", side_effect=[json.dumps(forecast), sources.SourceError("offline")]):
        assert sources.weather(49, 9)["pollen"] == {}


def test_cache_outage():
    answers = iter([1, sources.SourceError("weg")])

    def load():
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    assert sources.cached(("t",), -1, load) == 1
    assert sources.cached(("t",), -1, load) == 1, "Ausfall liefert den letzten Stand"


def test_vbn():

    soon = int(time.time()) + 120
    board = {"departures": [
        {"train": "Bus 12", "destination": "Nordstadt", "scheduledTime": soon, "time": soon + 180, "delay": 3},
        {"train": "RS1", "destination": "Hauptbahnhof", "scheduledTime": soon + 60, "platform": "1", "isCancelled": 1},
        {"train": "Bus 12", "destination": "Südstadt", "scheduledTime": soon - 300},
    ]}
    suggestions = {"suggestions": [
        {"type": "1", "extId": "000123", "value": "Bahnhof"},
        {"type": "1", "extId": "000456", "value": "Markt"},
        {"type": "2", "extId": "999", "value": "Straße"},
    ]}
    reply = b"SLs.sls=" + json.dumps(suggestions).encode() + b";SLs.showSuggestion();"
    with patch.object(api, "get_setting", return_value="vbn"), patch.object(sources, "fetch") as fetch:
        fetch.return_value = reply
        assert api.search_stops("Ort") == [{"id": "vbn:123", "name": "Bahnhof"}, {"id": "vbn:456", "name": "Markt"}]
        fetch.reset_mock()
        fetch.return_value = json.dumps(board).encode()
        train, bus = api.departures("vbn:123")
        assert (train["mode"], train["line"], train["platform"]) == ("rail", "RS1", "1")
        assert train["cancelled"] and train["estimated"] is None
        assert (bus["mode"], bus["line"], bus["destination"]) == ("bus", "12", "Nordstadt")
        assert datetime.fromisoformat(bus["estimated"]).timestamp() == soon + 180
        assert api.departures("vbn:123") == [train, bus]
        fetch.assert_called_once_with("https://dbf.finalrewind.org/123.json?hafas=VBN&version=3")
        board["departures"][0]["train"] = "Tram 10"
        fetch.return_value = json.dumps(board).encode()
        assert api.departures("vbn:456")[1]["mode"] == "tram"


def test_server():
    kiosk = (Path(data.name) / "kiosk-token").read_text()
    silent = NO_VERIFY.wrap_socket(socket.create_connection(("127.0.0.1", 18443)))  # schickt nie eine Anfrage
    started = time.monotonic()

    # Vor der Einrichtung
    assert ok("GET", "/api/status")["setup_done"] is False
    refused(401, "GET", "/api/todos")
    refused(422, "POST", "/api/setup", {"name": "Anna", "pin": "12a4"})
    refused(401, "POST", "/api/setup", {"name": "B\u00f6se", "pin": "1234"}, base=REMOTE)
    root = ok("POST", "/api/setup", {"name": "Anna", "pin": "1234"})["token"]
    refused(409, "POST", "/api/setup", {"name": "Zwei", "pin": "1234"})
    assert b"HomeDashboard" in ok("GET", "/", raw=True)

    # Personen und Rechte
    ok("POST", "/api/users", {"name": "Ben", "color": "#e76624", "pin": "5678"}, root)
    refused(409, "POST", "/api/users", {"name": "ben", "color": "#e76624", "pin": "5678"}, root)
    anna, ben = [u["id"] for u in ok("GET", "/api/users", token=kiosk)]
    ben_token = ok("POST", "/api/login", {"name": "ben", "pin": "5678"})["token"]
    for token in (kiosk, ben_token):
        refused(403, "GET", "/api/system", token=token)
        refused(403, "PUT", "/api/layout", [], token)
        refused(403, "POST", "/api/system/api-key", token=token)
        refused(403, "POST", "/api/system/update", token=token)
    refused(409, "DELETE", f"/api/users/{anna}", token=root)
    refused(409, "PUT", f"/api/users/{anna}", {"name": "Anna", "color": "#338ced", "admin": False}, root)

    assert len(ok("GET", "/api/system", token=root)["fingerprint"].split(":")) == 32

    # Aufgaben und Punkte
    chore = {"title": "M\u00fcll", "points": 10, "every": 1, "unit": "weeks", "due": TODAY.isoformat()}
    ok("POST", "/api/chores", chore, root)
    refused(403, "POST", "/api/chores", chore, ben_token)
    done = {"due": TODAY.isoformat(), "user_id": ben}
    refused(422, "POST", "/api/chores/1/done", {"due": TODAY.isoformat()}, kiosk)
    refused(403, "POST", "/api/chores/1/done", {**done, "user_id": anna}, ben_token)
    ok("POST", "/api/chores/1/done", done, kiosk)
    refused(409, "POST", "/api/chores/1/done", done, kiosk)
    listing = ok("GET", "/api/chores", token=kiosk)
    assert listing["chores"][0]["due"] == (TODAY + timedelta(days=7)).isoformat() and not listing["chores"][0]["can_complete"]
    month = "/api/points?month=" + TODAY.isoformat()[:7]
    assert [(t["name"], t["points"]) for t in ok("GET", month, token=kiosk)["totals"]] == [("Ben", 10), ("Anna", 0)]
    ok("DELETE", f"/api/completions/{listing['done_today'][0]['id']}", token=ben_token)
    assert ok("GET", "/api/chores", token=kiosk)["chores"][0]["due"] == TODAY.isoformat()
    assert ok("GET", month, token=kiosk)["totals"][0]["points"] == 0

    # To-dos, Revision
    before = ok("GET", "/api/status")["revision"]
    ok("POST", "/api/todos", {"title": "Milch"}, kiosk)
    assert ok("GET", "/api/status")["revision"] != before
    ok("PATCH", "/api/todos/1", {"done": True}, kiosk)
    assert ok("GET", "/api/todos", token=kiosk) == [{"id": 1, "title": "Milch", "done": True}]
    ok("DELETE", "/api/todos/done", token=kiosk)
    assert ok("GET", "/api/todos", token=kiosk) == []

    day = TODAY.isoformat()
    later = (TODAY + timedelta(days=7)).isoformat()
    week = "/api/meals?start=" + day
    meal = {"title": "Pizza", "ingredients": ["300 g Mehl", "Salz", "Tomaten"]}
    refused(401, "GET", week)
    refused(401, "POST", "/api/shopping", ["Salz"])
    refused(422, "POST", "/api/meals?day=" + day, {**meal, "ingredients": [" "]}, kiosk)
    mid = ok("POST", "/api/meals?day=" + day, meal, kiosk)["id"]
    path = f"/api/meals/{mid}"
    ok("PUT", path + "/days/" + later, token=ben_token)
    assert ok("GET", week, token=kiosk) == [{**meal, "id": mid, "days": [day]}]
    ok("POST", "/api/shopping", ["Tomaten"], ben_token)
    assert ok("POST", "/api/shopping", ["300 g Mehl", " tomaten "], kiosk) == {"added": 1}
    items = ok("GET", "/api/shopping", token=ben_token)
    assert [i["title"] for i in items] == ["Tomaten", "300 g Mehl"]
    ok("PATCH", f"/api/shopping/{items[0]['id']}", {"done": True}, kiosk)
    ok("DELETE", "/api/shopping/done", token=kiosk)
    assert ok("GET", "/api/shopping", token=kiosk) == items[1:]
    ok("PUT", path, {**meal, "title": "Pizza Roma"}, kiosk)
    ok("DELETE", path + "/days/" + day, token=kiosk)
    assert ok("GET", week, token=kiosk)[0]["days"] == []
    assert ok("GET", "/api/meals?start=" + later, token=kiosk)[0]["title"] == "Pizza Roma"
    ok("DELETE", path, token=kiosk)
    assert ok("GET", week, token=kiosk) == []
    assert ok("GET", "/api/shopping", token=kiosk) == items[1:]

    # Verwaltung in den Einstellungen: Gericht ohne Tag, Artikel umbenennen und einzeln loeschen
    mid = ok("POST", "/api/meals", meal, root)["id"]
    assert ok("GET", week, token=root) == [{**meal, "id": mid, "days": []}]
    ok("DELETE", f"/api/meals/{mid}", token=root)
    item = f"/api/shopping/{items[1]['id']}"
    ok("PATCH", item, {"done": True}, root)
    ok("PATCH", item, {"title": "500 g Mehl"}, root)
    assert ok("GET", "/api/shopping", token=root) == [{**items[1], "title": "500 g Mehl", "done": True}]
    refused(422, "PATCH", item, {"title": " "}, root)
    refused(401, "DELETE", item)
    ok("DELETE", item, token=root)
    assert ok("GET", "/api/shopping", token=root) == []

    # Kalender
    refused(422, "POST", "/api/calendars", {"name": "X", "color": "#338ced", "url": "file:///etc/passwd"}, root)
    refused(502, "POST", "/api/calendars", {"name": "X", "color": "#338ced", "url": FAKE + "/quatsch"}, root)
    ok("POST", "/api/calendars", {"name": "Familie", "color": "#338ced", "url": FAKE + "/cal.ics"}, root)
    assert ok("GET", "/api/calendars", token=kiosk) == [{"id": 1, "name": "Familie", "color": "#338ced"}], "URL bleibt geheim"
    events = ok("GET", "/api/events?start=2025-06-09&days=7", token=kiosk)["events"]
    assert sum(e["title"] == "<b>Restm\u00fcll</b>" for e in events) == 7
    trip = next(e for e in events if e["title"] == "Urlaub")
    assert (trip["first_day"], trip["last_day"], trip["all_day"]) == ("2025-06-10", "2025-06-12", True)
    party = next(e for e in events if e["title"] == "Party")
    assert datetime.fromisoformat(party["start"]) == datetime(2025, 6, 11, 20, tzinfo=timezone.utc)

    assert ok("GET", "/api/settings", token=kiosk)["theme"] == "dark"
    for theme in ("light", "christmas", "newyear", "autumn", "summer", "easter", "neon", "modern", "dark"):
        ok("PATCH", "/api/settings", {"theme": theme}, root)
        assert ok("GET", "/api/settings", token=kiosk)["theme"] == theme
    refused(422, "PATCH", "/api/settings", {"theme": "unknown"}, root)

    # Sprache: gilt auch vor der Anmeldung und fuer Fehlermeldungen
    refused(422, "PATCH", "/api/settings", {"language": "klingon"}, root)
    assert ok("GET", "/api/status")["language"] == "german"
    for language, message in (("english", "Please log in."), ("german", "Bitte anmelden.")):
        ok("PATCH", "/api/settings", {"language": language}, root)
        assert ok("GET", "/api/status")["language"] == ok("GET", "/api/settings", token=kiosk)["language"] == language
        assert json.loads(call("GET", "/api/todos")[1])["detail"] == message
        assert ok("GET", f"/translations/{language}.json") == i18n.TEXTS[language]

    assert ok("GET", "/api/settings", token=kiosk)["logout_minutes"] == 0
    refused(403, "PATCH", "/api/settings", {"logout_minutes": 1}, kiosk)
    for minutes in (1, 1440, 0):
        ok("PATCH", "/api/settings", {"logout_minutes": minutes}, root)
        assert ok("GET", "/api/settings", token=kiosk)["logout_minutes"] == minutes
    for minutes in (-1, 1.5, 1441, True):
        refused(422, "PATCH", "/api/settings", {"logout_minutes": minutes}, root)
    assert ok("GET", "/api/settings", token=kiosk)["unlock_pin"] is True
    refused(403, "PATCH", "/api/settings", {"unlock_pin": False}, kiosk)
    for required in (False, True):
        ok("PATCH", "/api/settings", {"unlock_pin": required}, root)
        assert ok("GET", "/api/settings", token=kiosk)["unlock_pin"] is required
    refused(401, "POST", "/api/unlock", {"name": "Anna", "pin": "0000"}, kiosk)
    assert ok("POST", "/api/unlock", {"name": "Anna", "pin": "1234"}, kiosk) is None

    # Anzeige und Ort pro Widget
    display = ok("GET", "/api/settings", token=kiosk)["display"]
    assert not display["scheduled"] and not display["idle"]
    display.update(scheduled=True, idle=True, minutes=7, idle_brightness=23)
    ok("PATCH", "/api/settings", {"display": display}, root)
    assert ok("GET", "/api/settings", token=kiosk)["display"] == display
    for invalid in [{"start": "24:00"}, {"minutes": 0}, {"brightness": 101}, {"idle_brightness": -1}]:
        refused(422, "PATCH", "/api/settings", {"display": invalid}, root)
    refused(409, "GET", "/api/weather", token=kiosk)
    refused(422, "GET", "/api/weather?name=Test&lat=91&lon=2", token=kiosk)
    with patch.object(sources, "weather", return_value={}) as fetch:
        assert api.weather("Musterstadt", 50.0, 10.0) == {"place": "Musterstadt"}
        fetch.assert_called_once_with(50.0, 10.0)

    # Abfahrten
    refused(409, "GET", "/api/departures?stop=de:1", token=kiosk)
    ok("PATCH", "/api/settings", {"trias_url": FAKE + "/trias", "trias_key": "geheim"}, root)
    assert "geheim" not in json.dumps(ok("GET", "/api/settings", token=root))
    query = urllib.parse.quote("A & B")
    assert ok("GET", f"/api/stops?q={query}", token=root) == [{"id": "de:1", "name": "Musterstadt, Markt"}]
    rows = ok("GET", "/api/departures?stop=de:1", token=kiosk)
    assert [(r["line"], r["cancelled"]) for r in rows] == [("v12", False), ("v11", True)], "1.1 + 1.2, nach Echtzeit sortiert, Abgefahrenes weg"
    assert ok("GET", "/api/departures?stop=leer", token=kiosk) == []
    ok("PATCH", "/api/settings", {"departure_provider": "vbn"}, root)
    assert ok("GET", "/api/settings", token=root)["departure_provider"] == "vbn"
    assert ok("GET", "/api/departures?stop=de:1&provider=trias", token=kiosk) == rows
    assert ok("GET", f"/api/stops?q={query}&provider=trias", token=root)[0]["id"] == "de:1"
    refused(422, "GET", "/api/stops?q=Ort&provider=invalid", token=root)
    refused(409, "GET", "/api/departures?stop=de:1", token=kiosk)
    refused(409, "GET", "/api/departures?stop=vbn:invalid", token=kiosk)
    ok("PATCH", "/api/settings", {"departure_provider": "trias"}, root)
    refused(409, "GET", "/api/departures?stop=vbn:123", token=kiosk)
    assert ok("GET", "/api/departures?stop=de:1", token=kiosk) == rows

    # Layout
    refused(422, "PUT", "/api/layout", [{"id": "a", "type": "evil", "x": 0, "y": 0, "w": 1, "h": 1}], root)
    layout = [
        {"id": "m", "type": "meals", "x": 6, "y": 3, "w": 3, "h": 4, "config": {}},
        {"id": "s", "type": "shopping", "x": 9, "y": 3, "w": 3, "h": 3, "config": {}},
        {"id": "a", "type": "clock", "x": 0, "y": 0, "w": 4, "h": 2, "config": {"seconds": True}},
        {"id": "b", "type": "chores", "x": 4, "y": 0, "w": 3, "h": 3, "config": {"today_only": True}},
        {"id": "c", "type": "users", "x": 7, "y": 0, "w": 3, "h": 2, "config": {}},
        {"id": "d", "type": "weather", "x": 0, "y": 3, "w": 3, "h": 3,
         "config": {"place": {"name": "Musterstadt", "lat": 50.0, "lon": 10.0}}},
        {"id": "e", "type": "departures", "x": 3, "y": 3, "w": 3, "h": 3,
         "config": {"provider": "vbn", "stop": "vbn:123", "line": "1", "direction": "Bahnhof"}},
    ]
    ok("PUT", "/api/layout", layout, root)
    assert ok("GET", "/api/layout", token=kiosk) == layout

    # Internet-Port: API-Key UND Anmeldung noetig, Kiosk-Token gilt dort nicht
    refused(401, "GET", "/api/status", base=REMOTE)
    refused(401, "GET", "/api/todos", token=root, base=REMOTE)
    key = ok("POST", "/api/system/api-key", token=root)["api_key"]
    refused(401, "GET", "/api/todos", token=root, key="falsch", base=REMOTE)
    refused(401, "GET", "/api/todos", key=key, base=REMOTE)
    refused(401, "GET", "/api/todos", token=kiosk, key=key, base=REMOTE)
    session = ok("POST", "/api/login", {"name": "Ben", "pin": "5678"}, key=key, base=REMOTE)["token"]
    assert ok("GET", "/api/todos", token=session, key=key, base=REMOTE) == []

    # Neue PIN meldet alte Sitzungen ab
    ok("PUT", f"/api/users/{ben}", {"name": "Ben", "color": "#e76624", "pin": "9999"}, root)
    refused(401, "GET", "/api/todos", token=session)

    # Key loeschen sperrt den Internet-Port
    ok("DELETE", "/api/system/api-key", token=root)
    refused(401, "GET", "/api/status", key=key, base=REMOTE)

    # PIN-Raten wird gesperrt, auch parallel und danach auch fuer die richtige PIN
    codes = []
    guess = lambda n: codes.append(call("POST", "/api/login", {"name": "Anna", "pin": f"{n:04}"})[0])
    threads = [threading.Thread(target=guess, args=(n,)) for n in range(20)]
    [t.start() for t in threads], [t.join() for t in threads]
    assert sorted(codes) == [401] * 5 + [429] * 15, codes
    refused(429, "POST", "/api/login", {"name": "Anna", "pin": "1234"})
    ok("POST", "/api/login", {"name": "Ben", "pin": "9999"})
    ok("PUT", f"/api/users/{anna}", {"name": "Anna", "color": "#338ced", "admin": True, "pin": "2222"}, root)
    ok("POST", "/api/login", {"name": "Anna", "pin": "2222"})  # neue PIN hebt die Sperre auf

    # Verspaetet erledigt zaehlt nur einmal, obwohl der naechste Termin schon ansteht
    late = (TODAY - timedelta(days=2)).isoformat()
    ok("POST", "/api/chores", {**chore, "title": "Sp\u00e4t", "due": late}, root)
    ok("POST", "/api/chores/2/done", {"due": late, "user_id": ben}, kiosk)
    refused(409, "POST", "/api/chores/2/done", {"due": (TODAY + timedelta(days=5)).isoformat(), "user_id": ben}, kiosk)

    # Stumme Verbindungen am Internet-Port werden getrennt
    silent.settimeout(max(1, started + 13 - time.monotonic()))
    try:
        assert silent.recv(1) == b""
    except ConnectionError:
        pass


if __name__ == "__main__":
    test_translations()
    test_exposure()
    test_rhythm()
    test_cache_outage()
    test_vbn()
    fake = http.server.ThreadingHTTPServer(("127.0.0.1", 18081), Fake)
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    server = subprocess.Popen([sys.executable, "-m", "app"], cwd=ROOT)
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(LAN + "/api/status", timeout=2)
                break
            except OSError:
                time.sleep(0.25)
        test_server()
    finally:
        server.terminate()
        server.wait()
    print("Alle Tests bestanden.")
