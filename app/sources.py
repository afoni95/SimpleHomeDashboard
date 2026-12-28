"""Externe Daten: Wetter (Open-Meteo), Kalender (iCal), Abfahrten (TRIAS und VBN)."""
import json
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlencode
from xml.etree import ElementTree
from xml.sax.saxutils import escape

import icalendar
import recurring_ical_events

from .i18n import t

MAX_BYTES = 20 * 1024 * 1024


class SourceError(Exception):
    """Meldung ist fuer Menschen gedacht und landet in der Oberflaeche."""


# ponytail: Cache nur im Speicher, nach einem Neustart ohne Internet sind die Widgets kurz leer.
_cache: dict[tuple, tuple[float, float, object]] = {}  # Schluessel -> (geladen um, gueltig bis, Wert)


def cached(key: tuple, ttl: int, load, max_stale: float = float("inf")):
    """Liefert bei Ausfaellen den letzten guten Stand weiter, hoechstens `max_stale` Sekunden alt."""
    now = time.monotonic()
    hit = _cache.get(key)
    loaded_at, retry_at, value = hit or (0.0, 0.0, None)
    if hit and now < retry_at:
        return value
    try:
        value = load()
    except SourceError:
        if not hit or now - loaded_at > max_stale:
            raise
        _cache[key] = (loaded_at, now + 60, value)
        return value
    if len(_cache) > 200:
        _cache.pop(next(iter(_cache)), None)
    _cache[key] = (now, now + ttl, value)
    return value


def fetch(url: str, data: bytes | None = None, headers: dict = {}, *, timeout=15) -> bytes:
    if not url.startswith(("http://", "https://")):  # urllib koennte sonst auch file:// lesen
        raise SourceError(t("errors.sources.httpOnly"))
    request = urllib.request.Request(url, data, {"User-Agent": "HomeDashboard", **headers})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read(MAX_BYTES + 1)
    except Exception as error:  # urllib wirft je nach Fehler sehr verschiedene Typen
        # Nur die Art des Fehlers: der Text kann geheime Kalender-Adressen enthalten.
        print(f"Abruf fehlgeschlagen: {type(error).__name__} {getattr(error, 'code', '')}", flush=True)
        raise SourceError(t("errors.sources.unreachable")) from error
    if len(body) > MAX_BYTES:
        raise SourceError(t("errors.sources.tooLarge"))
    return body


# --- Wetter -----------------------------------------------------------------------------------------


def search_places(query: str) -> list[dict]:
    url = "https://geocoding-api.open-meteo.com/v1/search?" + urlencode({"name": query, "count": 8, "language": t("locale")[:2]})
    return [
        {
            "name": r["name"],
            "detail": ", ".join(filter(None, [r.get("admin1"), r.get("country")])),
            "lat": r["latitude"],
            "lon": r["longitude"],
        }
        for r in json.loads(fetch(url)).get("results", [])
    ]


POLLEN = ("alder_pollen", "birch_pollen", "grass_pollen", "mugwort_pollen", "olive_pollen", "ragweed_pollen")


def pollen(lat: float, lon: float, day: str) -> dict:
    params = {"latitude": lat, "longitude": lon, "timezone": "auto", "hourly": ",".join(POLLEN),
              "start_date": day, "end_date": day}

    def load():
        try:
            raw = json.loads(fetch("https://air-quality-api.open-meteo.com/v1/air-quality?" + urlencode(params), timeout=3))
            return {key: max((n for n in raw["hourly"].get(key, []) if n is not None), default=None) for key in POLLEN}
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise SourceError(t("errors.sources.noPollen")) from error

    try:
        return cached(("pollen", lat, lon, day), 3600, load)
    except SourceError:
        return {}


def weather(lat: float, lon: float) -> dict:
    params = {
        "latitude": lat,
        "longitude": lon,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code,is_day",
        "hourly": "temperature_2m,weather_code,precipitation_probability,is_day",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset,uv_index_max",
        "timezone": "auto",
        "forecast_days": 7,
    }

    def load():
        raw = json.loads(fetch("https://api.open-meteo.com/v1/forecast?" + urlencode(params)))
        rows = lambda block: [dict(zip(block, values)) for values in zip(*block.values())]
        return {"current": raw["current"], "hourly": rows(raw["hourly"]), "daily": rows(raw["daily"])}

    data = cached(("weather", lat, lon), 600, load)
    # Erst hier filtern, damit die Stundenansicht auch bei altem Stand mit der aktuellen Stunde beginnt.
    this_hour = datetime.now().strftime("%Y-%m-%dT%H:00")
    today = date.today().isoformat()
    return {
        "current": data["current"],
        "pollen": pollen(lat, lon, today),
        "hourly": [h for h in data["hourly"] if h["time"] >= this_hour][:24],
        "daily": [d for d in data["daily"] if d["time"] >= today],
    }


# --- Kalender ---------------------------------------------------------------------------------------


def load_calendar(url: str) -> icalendar.Calendar:
    def load():
        body = fetch(url.replace("webcals://", "https://", 1).replace("webcal://", "https://", 1))
        try:
            return icalendar.Calendar.from_ical(body)
        except Exception as error:
            raise SourceError(t("errors.sources.notIcal")) from error

    return cached(("ical", url), 900, load)


def events(url: str, start: date, days: int) -> list[dict]:
    calendar = load_calendar(url)

    def load():
        try:
            found = recurring_ical_events.of(calendar, skip_bad_series=True).between(start, start + timedelta(days=days))
        except Exception as error:
            raise SourceError(t("errors.sources.badEvents")) from error
        return [event_dict(e) for e in found]

    return cached(("events", url, start, days), 300, load)


def event_dict(event) -> dict:
    begin, end = event.start, event.end
    all_day = not isinstance(begin, datetime)
    if all_day:
        last_day = max(begin, end - timedelta(days=1))  # iCal nennt den Tag nach dem Ende
        first_day = begin
    else:
        begin, end = begin.astimezone(), end.astimezone()  # Zeitzone des Pi
        first_day = begin.date()
        last_day = max(first_day, (end - timedelta(seconds=1)).date())
    return {
        "title": str(event.get("SUMMARY", "")),
        "location": str(event.get("LOCATION", "")),
        "all_day": all_day,
        "start": begin.isoformat(),
        "end": (last_day if all_day else end).isoformat(),
        "first_day": first_day.isoformat(),
        "last_day": last_day.isoformat(),
    }


# --- Abfahrten: TRIAS 1.2 (VDV 431-2), Antworten nach 1.1 werden auch verstanden ---------------------

TRIAS_REQUEST = """<?xml version="1.0" encoding="UTF-8"?>
<Trias version="1.2" xmlns="http://www.vdv.de/trias" xmlns:siri="http://www.siri.org.uk/siri">
<ServiceRequest><siri:RequestTimestamp>{now}</siri:RequestTimestamp><siri:RequestorRef>{key}</siri:RequestorRef>
<RequestPayload>{payload}</RequestPayload></ServiceRequest></Trias>"""

# Bedeuten nur "nichts gefunden" und sind keine Stoerung.
TRIAS_EMPTY = ("LOCATION_NORESULTS", "STOPEVENT_NOEVENTFOUND", "STOPEVENT_LOCATIONUNSERVED")


def text(node, path: str) -> str:
    """Inhalt eines Pfads wie 'Service/DestinationText/Text', egal mit welchem Namespace."""
    return (node.findtext("/".join("{*}" + part for part in path.split("/"))) or "").strip()


def trias(url: str, key: str, payload: str) -> ElementTree.Element:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    request = TRIAS_REQUEST.format(now=now, key=escape(key or "HomeDashboard"), payload=payload)
    try:
        root = ElementTree.fromstring(fetch(url, request.encode(), {"Content-Type": "text/xml; charset=utf-8"}))
    except ElementTree.ParseError as error:
        raise SourceError(t("errors.departures.notTrias")) from error
    message = root.find(".//{*}DeliveryPayload/*/{*}ErrorMessage")
    if message is not None:
        reason = text(message, "Text/Text") or text(message, "Code")
        if not any(code in reason for code in TRIAS_EMPTY):
            raise SourceError(t("errors.departures.reported", reason=reason[:200]))
    elif root.find(".//{*}DeliveryPayload/*") is None:
        raise SourceError(t("errors.departures.refused"))
    return root


def search_stops(url: str, key: str, query: str) -> list[dict]:
    root = trias(
        url, key,
        f"<LocationInformationRequest><InitialInput><LocationName>{escape(query)}</LocationName></InitialInput>"
        "<Restrictions><Type>stop</Type><NumberOfResults>10</NumberOfResults></Restrictions></LocationInformationRequest>",
    )  # fmt: skip
    stops = {}
    for location in root.iterfind(".//{*}LocationInformationResponse//{*}StopPoint/.."):
        name, town = text(location, "StopPoint/StopPointName/Text"), text(location, "LocationName/Text")
        stops.setdefault(text(location, "StopPoint/StopPointRef"), name if not town or town in name else f"{town}, {name}")
    return [{"id": stop_id, "name": name} for stop_id, name in stops.items()]


def departures(url: str, key: str, stop: str) -> list[dict]:
    def load():
        root = trias(
            url, key,
            f"<StopEventRequest><Location><LocationRef><StopPointRef>{escape(stop)}</StopPointRef></LocationRef></Location>"
            "<Params><NumberOfResults>30</NumberOfResults><StopEventType>departure</StopEventType>"
            "<IncludeRealtimeData>true</IncludeRealtimeData></Params></StopEventRequest>",
        )  # fmt: skip
        return [d for d in map(departure_dict, root.iterfind(".//{*}StopEvent")) if d]

    # Veraltete Abfahrten waeren schlimmer als eine Fehlermeldung, daher hoechstens 5 Minuten alter Ersatz.
    result = cached(("departures", url, key, stop), 60, load, max_stale=300)
    return upcoming(result)


def vbn_stops(query: str) -> list[dict]:
    params = urlencode({"start": 1, "REQ0JourneyStopsS0A": 1, "getstop": 1,
                        "REQ0JourneyStopsS0G": query.strip() + "?", "js": "true"})
    raw = fetch("https://fahrplaner.vbn.de/bin/ajax-getstop.exe/dn?" + params)
    try:
        # Nur die JSON-Daten aus der JavaScript-Antwort lesen.
        data, _ = json.JSONDecoder().raw_decode(raw.decode("utf-8").removeprefix("SLs.sls="))
        stops = {}
        for item in data["suggestions"]:
            station = str(item.get("extId", "")).lstrip("0")
            if str(item.get("type")) == "1" and station.isascii() and station.isdigit():
                stops.setdefault("vbn:" + station, item["value"])
        return [{"id": key, "name": name} for key, name in stops.items()][:10]
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise SourceError(t("errors.departures.vbnStops")) from error


def vbn_departures(station: str) -> list[dict]:
    url = f"https://dbf.finalrewind.org/{station}.json?hafas=VBN&version=3"

    def load():
        try:
            board = json.loads(fetch(url))
            if board.get("error") or not isinstance(board.get("departures"), list):
                raise SourceError(t("errors.departures.vbnNoData"))
            rows = []
            for ride in board["departures"]:
                line = ride["train"]
                prefix, _, number = line.partition(" ")
                mode = {"Bus": "bus", "Tram": "tram", "ALT": "bus", "AST": "bus"}.get(prefix, "rail")
                planned = datetime.fromtimestamp(ride["scheduledTime"], timezone.utc)
                estimated = None
                if ride.get("delay") is not None and ride.get("time") is not None:
                    estimated = datetime.fromtimestamp(ride["time"], timezone.utc).isoformat()
                rows.append({
                    "line": number if prefix in ("Bus", "Tram") and number else line,
                    "mode": mode,
                    "destination": ride["destination"],
                    "platform": ride.get("platform") or ride.get("scheduledPlatform") or "",
                    "planned": planned.isoformat(),
                    "estimated": estimated,
                    "cancelled": bool(ride.get("isCancelled")),
                })
            return rows
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError, OSError) as error:
            raise SourceError(t("errors.departures.vbnInvalid")) from error

    return upcoming(cached(("departures", url), 60, load, max_stale=300))


def upcoming(result: list[dict]) -> list[dict]:
    leaves = lambda d: datetime.fromisoformat(d["estimated"] or d["planned"])
    just_now = datetime.now(timezone.utc) - timedelta(seconds=30)
    return sorted((d for d in result if leaves(d) >= just_now), key=leaves)


def departure_dict(event) -> dict | None:
    call, service = event.find("{*}ThisCall/{*}CallAtStop"), event.find("{*}Service")
    if call is None or service is None or not text(call, "ServiceDeparture/TimetabledTime"):
        return None
    planned, estimated = (
        trias_time(text(call, f"ServiceDeparture/{name}")) for name in ("TimetabledTime", "EstimatedTime")
    )
    return {
        # 1.2 packt Linie und Verkehrsmittel in ServiceSection, 1.1 direkt in Service
        "line": text(service, "ServiceSection/PublishedLineName/Text") or text(service, "PublishedLineName/Text"),
        "mode": text(service, "ServiceSection/Mode/PtMode") or text(service, "Mode/PtMode"),
        "destination": text(service, "DestinationText/Text"),
        "platform": text(call, "EstimatedBay/Text") or text(call, "PlannedBay/Text"),
        "planned": planned,
        "estimated": estimated,  # None = keine Echtzeitdaten
        "cancelled": "true" in (text(service, "Cancelled"), text(call, "NotServicedStop")),
    }


def trias_time(value: str) -> str | None:
    return datetime.fromisoformat(value).astimezone().isoformat() if value else None
