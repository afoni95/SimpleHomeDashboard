"""REST-API fuer Dashboard und Companion-App. Schema: /openapi.json"""
import ipaddress
import json
import secrets
from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from dateutil.relativedelta import relativedelta
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints

from . import auth, i18n, sources, system
from .auth import admin, viewer
from .db import ROOT, db, get_setting, set_setting
from .i18n import t

app = FastAPI(title="HomeDashboard", version="1", docs_url=None, redoc_url=None)

Text = lambda n: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=n)]
Pin = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}$")]
Color = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]
Url = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^(https?|webcals?)://\S+$", max_length=2000)]

VIEW = [Depends(viewer)]
ADMIN = [Depends(admin)]

# Aendert sich bei jedem Schreibzugriff; Clients fragen /api/status ab und laden nur dann neu.
revision = secrets.token_hex(4)


@app.middleware("http")
async def gatekeeper(request: Request, call_next):
    global revision
    if request.scope.get("remote"):
        # Internet-Port: ohne gueltigen API-Key gibt es gar nichts, auch keine Anmeldung.
        if not auth.api_key_ok(request.headers.get("x-api-key", "")):
            return JSONResponse({"detail": t("errors.access.apiKey")}, 401, {"Connection": "close"})
    else:
        # Heimnetz-Port: unverschluesselt, daher auch bei falscher Portfreigabe nie aus dem Internet bedienen.
        ip = ipaddress.ip_address(request.client.host)
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not (ip.is_private or ip.is_loopback or ip.is_link_local):
            return JSONResponse({"detail": t("errors.access.homeNetworkOnly")}, 403)
    response = await call_next(request)
    if request.method != "GET" and response.status_code < 400:
        revision = secrets.token_hex(4)
    response.headers["Cache-Control"] = "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:"
    )
    return response


@app.exception_handler(sources.SourceError)
def source_error(_request, error):
    return JSONResponse({"detail": str(error)}, 502)


# --- Einrichtung, Anmeldung, Personen ---------------------------------------------------------------


class Credentials(BaseModel):
    name: Text(30)
    pin: Pin


class UserIn(BaseModel):
    name: Text(30)
    color: Color
    admin: bool = False
    pin: Pin | None = None


@app.get("/api/status")
def status():
    with db() as con:
        ready = con.execute("SELECT 1 FROM users").fetchone() is not None
    return {"setup_done": ready, "version": system.VERSION, "revision": revision,
            "lan_url": system.lan_url(), "language": i18n.language()}


@app.post("/api/setup")
def setup(body: Credentials):
    salt, hashed = auth.new_pin(body.pin)
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        if con.execute("SELECT 1 FROM users").fetchone():
            raise HTTPException(409, t("errors.people.setupDone"))
        cur = con.execute(
            "INSERT INTO users (name, color, admin, pin_salt, pin_hash) VALUES (?, '#338ced', 1, ?, ?)",
            (body.name, salt, hashed),
        )
        user = con.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
        return {"token": auth.create_session(con, user["id"]), "user": auth.public_user(user)}


@app.post("/api/login")
def login(body: Credentials):
    token, user = auth.login(body.name, body.pin)
    return {"token": token, "user": user}


@app.post("/api/unlock", dependencies=VIEW)
def unlock(body: Credentials):
    auth.login(body.name, body.pin, issue_session=False)


@app.post("/api/logout", dependencies=VIEW)
def logout(request: Request):
    with db() as con:
        con.execute("DELETE FROM sessions WHERE token_hash = ?", (auth.sha256(auth.bearer(request)),))


@app.get("/api/me")
def me(user=Depends(viewer)):
    return {"kiosk": user is None, "user": user}


@app.get("/api/users", dependencies=VIEW)
def list_users():
    with db() as con:
        return [auth.public_user(r) for r in con.execute("SELECT * FROM users ORDER BY name")]


def check_user_change(con, user_id, body):
    if con.execute("SELECT 1 FROM users WHERE name = ? AND id != ?", (body.name, user_id)).fetchone():
        raise HTTPException(409, t("errors.people.nameTaken"))


def require_other_admin(con, user_id):
    if not con.execute("SELECT 1 FROM users WHERE admin = 1 AND id != ?", (user_id,)).fetchone():
        raise HTTPException(409, t("errors.people.lastAdmin"))


@app.post("/api/users", dependencies=ADMIN)
def add_user(body: UserIn):
    if not body.pin:
        raise HTTPException(422, t("errors.people.pinRequired"))
    with db() as con:
        check_user_change(con, 0, body)
        con.execute(
            "INSERT INTO users (name, color, admin, pin_salt, pin_hash) VALUES (?, ?, ?, ?, ?)",
            (body.name, body.color, body.admin, *auth.new_pin(body.pin)),
        )


@app.put("/api/users/{user_id}", dependencies=ADMIN)
def edit_user(user_id: int, body: UserIn, request: Request):
    with db() as con:
        check_user_change(con, user_id, body)
        if not body.admin:
            require_other_admin(con, user_id)
        con.execute(
            "UPDATE users SET name = ?, color = ?, admin = ? WHERE id = ?",
            (body.name, body.color, body.admin, user_id),
        )
        if body.pin:
            auth.set_pin(con, user_id, body.pin, keep_token=auth.bearer(request))


@app.delete("/api/users/{user_id}", dependencies=ADMIN)
def delete_user(user_id: int):
    with db() as con:
        require_other_admin(con, user_id)
        con.execute("DELETE FROM users WHERE id = ?", (user_id,))


# --- Einstellungen und Layout -----------------------------------------------------------------------


class Place(BaseModel):
    name: Text(100)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


Provider = Literal["trias", "vbn", "vvo", "vrn", "vrr"]
TRIAS_PRESETS = {
    "vvo": ("http://efa.vvo-online.de:8080/std3/trias", "OpenService"),
    "vrn": ("https://trias.vrn.de/vrn/trias", ""),
    "vrr": ("https://openservice-test.vrr.de/opendataT/trias", ""),
}

ClockTime = Annotated[str, StringConstraints(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")]


class Display(BaseModel):
    scheduled: bool = False
    start: ClockTime = "22:00"
    end: ClockTime = "06:00"
    brightness: int = Field(10, ge=1, le=100)
    idle: bool = False
    minutes: int = Field(5, ge=1, le=1440)
    idle_brightness: int = Field(10, ge=1, le=100)


class Settings(BaseModel):
    """Nur mitgeschickte Felder werden geaendert."""

    display: Display | None = None
    logout_minutes: int | None = Field(None, strict=True, ge=0, le=1440)
    departure_provider: Provider | None = None
    place: Place | None = None
    points_enabled: bool | None = None
    language: Literal["german", "english"] | None = None
    theme: Literal["dark", "light", "christmas", "newyear", "autumn", "summer", "easter", "neon", "modern"] | None = None
    trias_url: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^(https?://\S+)?$", max_length=500)] | None = None
    trias_key: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    unlock_pin: bool | None = None


class Widget(BaseModel):
    id: Annotated[str, StringConstraints(pattern=r"^[a-z0-9]{1,16}$")]
    type: Literal["clock", "weather", "departures", "calendar", "todos", "chores", "points", "users", "meals", "shopping"]
    x: int = Field(ge=0, le=11)
    y: int = Field(ge=0, le=7)
    w: int = Field(ge=1, le=12)
    h: int = Field(ge=1, le=8)
    config: dict[Text(30), Annotated[str, StringConstraints(max_length=300)] | bool | int | Place] = Field({}, max_length=10)


DEFAULT_LAYOUT = [
    {"id": "clock", "type": "clock", "x": 0, "y": 0, "w": 3, "h": 2, "config": {}},
    {"id": "weather", "type": "weather", "x": 0, "y": 2, "w": 3, "h": 3, "config": {"view": "day"}},
    {"id": "bus", "type": "departures", "x": 0, "y": 5, "w": 3, "h": 3, "config": {}},
    {"id": "calendar", "type": "calendar", "x": 3, "y": 0, "w": 6, "h": 8, "config": {"view": "month"}},
    {"id": "chores", "type": "chores", "x": 9, "y": 0, "w": 3, "h": 3, "config": {}},
    {"id": "todos", "type": "todos", "x": 9, "y": 3, "w": 3, "h": 3, "config": {}},
    {"id": "points", "type": "points", "x": 9, "y": 6, "w": 3, "h": 2, "config": {}},
]


@app.get("/api/settings", dependencies=VIEW)
def read_settings():
    return {
        "display": get_setting("display", Display().model_dump()),
        "logout_minutes": get_setting("logout_minutes", 0),
        "place": get_setting("place"),
        "points_enabled": get_setting("points_enabled", True),
        "language": i18n.language(),
        "theme": get_setting("theme", "dark"),
        "trias_url": get_setting("trias_url", ""),
        "departure_provider": get_setting("departure_provider", "trias"),
        "trias_key_set": bool(get_setting("trias_key")),
        "unlock_pin": get_setting("unlock_pin", True),
    }


@app.patch("/api/settings", dependencies=ADMIN)
def write_settings(body: Settings):
    for key, value in body.model_dump(exclude_none=True).items():
        set_setting(key, value)


@app.get("/api/layout", dependencies=VIEW)
def read_layout():
    return get_setting("layout", DEFAULT_LAYOUT)


@app.put("/api/layout", dependencies=ADMIN)
def write_layout(body: Annotated[list[Widget], Field(max_length=40)]):
    set_setting("layout", [w.model_dump() for w in body])


# --- Wetter, Abfahrten, Kalender --------------------------------------------------------------------


@app.get("/api/places", dependencies=ADMIN)
def search_places(q: Annotated[str, Query(min_length=2, max_length=100)]):
    return sources.search_places(q)


@app.get("/api/weather", dependencies=VIEW)
def weather(name: Text(100) | None = None, lat: float | None = Query(None, ge=-90, le=90),
            lon: float | None = Query(None, ge=-180, le=180)):
    if name is not None or lat is not None or lon is not None:
        if name is None or lat is None or lon is None:
            raise HTTPException(422, t("errors.sources.placeIncomplete"))
        return {"place": name, **sources.weather(lat, lon)}
    place = get_setting("place")
    if not place:
        raise HTTPException(409, t("errors.sources.noPlace"))
    return {"place": place["name"], **sources.weather(place["lat"], place["lon"])}


def trias_access(provider):
    if provider in TRIAS_PRESETS:
        return TRIAS_PRESETS[provider]
    url = get_setting("trias_url")
    if not url:
        raise HTTPException(409, t("errors.departures.noTrias"))
    return url, get_setting("trias_key", "")


@app.get("/api/stops", dependencies=ADMIN)
def search_stops(q: Annotated[str, Query(min_length=2, max_length=100)], provider: Provider | None = None):
    provider = provider or get_setting("departure_provider", "trias")
    if provider == "vbn":
        return sources.vbn_stops(q)
    return sources.search_stops(*trias_access(provider), q)


@app.get("/api/departures", dependencies=VIEW)
def departures(stop: Annotated[str, Query(min_length=1, max_length=200)], provider: Provider | None = None):
    provider = provider or get_setting("departure_provider", "trias")
    if provider == "vbn":
        station = stop.removeprefix("vbn:")
        if stop.startswith("vbn:") and station.isascii() and station.isdigit() and len(station) <= 12:
            return sources.vbn_departures(station)
        raise HTTPException(409, t("errors.departures.reselectVbn"))
    if stop.startswith("vbn:"):
        raise HTTPException(409, t("errors.departures.reselectStop"))
    return sources.departures(*trias_access(provider), stop)


class CalendarIn(BaseModel):
    name: Text(50)
    color: Color
    url: Url | None = None


@app.get("/api/calendars", dependencies=VIEW)
def list_calendars():
    # Die URL ist bei Google & Co. selbst das Geheimnis und verlaesst den Server nicht mehr.
    with db() as con:
        return [dict(r) for r in con.execute("SELECT id, name, color FROM calendars ORDER BY name")]


@app.post("/api/calendars", dependencies=ADMIN)
def add_calendar(body: CalendarIn):
    if not body.url:
        raise HTTPException(422, t("errors.sources.icalRequired"))
    sources.load_calendar(body.url)  # Tippfehler sofort melden statt spaeter ein leeres Widget
    with db() as con:
        con.execute("INSERT INTO calendars (name, url, color) VALUES (?, ?, ?)", (body.name, body.url, body.color))


@app.put("/api/calendars/{calendar_id}", dependencies=ADMIN)
def edit_calendar(calendar_id: int, body: CalendarIn):
    if body.url:
        sources.load_calendar(body.url)
    with db() as con:
        con.execute(
            "UPDATE calendars SET name = ?, color = ?, url = COALESCE(?, url) WHERE id = ?",
            (body.name, body.color, body.url, calendar_id),
        )


@app.delete("/api/calendars/{calendar_id}", dependencies=ADMIN)
def delete_calendar(calendar_id: int):
    with db() as con:
        con.execute("DELETE FROM calendars WHERE id = ?", (calendar_id,))


@app.get("/api/events", dependencies=VIEW)
def events(start: date, days: Annotated[int, Query(ge=1, le=62)] = 7):
    with db() as con:
        calendars = con.execute("SELECT * FROM calendars").fetchall()
    result, errors = [], []
    for cal in calendars:
        try:
            for event in sources.events(cal["url"], start, days):
                result.append({**event, "calendar_id": cal["id"], "color": cal["color"]})
        except sources.SourceError:
            errors.append(cal["name"])
    result.sort(key=lambda e: (e["start"][:10], not e["all_day"], e["start"]))
    return {"events": result, "errors": errors}


# --- Speiseplan und Einkaufsliste ---


class Meal(BaseModel):
    title: Text(100)
    ingredients: list[Text(200)] = Field(default_factory=list, max_length=100)


@app.get("/api/meals", dependencies=VIEW)
def meals(start: date):
    end = start + timedelta(days=min(6, (date.max - start).days))
    with db() as con:
        rows = con.execute(
            """SELECT m.*, p.day FROM meals m LEFT JOIN meal_plan p
               ON p.meal_id = m.id AND p.day BETWEEN ? AND ?
               ORDER BY m.title COLLATE NOCASE, m.id, p.day""",
            (start.isoformat(), end.isoformat()),
        )
        result = {}
        for row in rows:
            mid = row["id"]
            if mid not in result:
                result[mid] = {"id": mid, "title": row["title"], "ingredients": json.loads(row["ingredients"]), "days": []}
            if row["day"]:
                result[mid]["days"].append(row["day"])
        return list(result.values())


@app.post("/api/meals", dependencies=VIEW)
def create_meal(body: Meal, day: date | None = None):
    with db() as con:
        mid = con.execute("INSERT INTO meals (title, ingredients) VALUES (?, ?)",
                          (body.title, json.dumps(body.ingredients))).lastrowid
        if day:
            con.execute("INSERT INTO meal_plan VALUES (?, ?)", (day.isoformat(), mid))
        return {"id": mid}


@app.put("/api/meals/{meal_id}", dependencies=VIEW)
def update_meal(meal_id: int, body: Meal):
    with db() as con:
        if not con.execute("UPDATE meals SET title = ?, ingredients = ? WHERE id = ?",
                           (body.title, json.dumps(body.ingredients), meal_id)).rowcount:
            raise HTTPException(404, t("errors.household.mealNotFound"))


@app.delete("/api/meals/{meal_id}", dependencies=VIEW)
def delete_meal(meal_id: int):
    with db() as con:
        con.execute("DELETE FROM meals WHERE id = ?", (meal_id,))


@app.put("/api/meals/{meal_id}/days/{day}", dependencies=VIEW)
def plan_meal(meal_id: int, day: date):
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        if not con.execute("SELECT 1 FROM meals WHERE id = ?", (meal_id,)).fetchone():
            raise HTTPException(404, t("errors.household.mealNotFound"))
        con.execute("INSERT OR IGNORE INTO meal_plan VALUES (?, ?)", (day.isoformat(), meal_id))


@app.delete("/api/meals/{meal_id}/days/{day}", dependencies=VIEW)
def unplan_meal(meal_id: int, day: date):
    with db() as con:
        con.execute("DELETE FROM meal_plan WHERE day = ? AND meal_id = ?", (day.isoformat(), meal_id))


@app.get("/api/shopping", dependencies=VIEW)
def shopping():
    with db() as con:
        return [{**dict(r), "done": bool(r["done"])} for r in con.execute("SELECT * FROM shopping ORDER BY done, id")]


@app.post("/api/shopping", dependencies=VIEW)
def buy(items: Annotated[list[Text(200)], Field(min_length=1, max_length=100)]):
    with db() as con:
        # Auch bei gleichzeitigem Hinzufuegen von zwei Geraeten nur einmal vormerken.
        con.execute("BEGIN IMMEDIATE")
        pending = {r["title"].casefold() for r in con.execute("SELECT title FROM shopping WHERE done = 0")}
        added = 0
        for item in items:
            if item.casefold() not in pending:
                con.execute("INSERT INTO shopping (title) VALUES (?)", (item,))
                pending.add(item.casefold())
                added += 1
        return {"added": added}


class Purchase(BaseModel):
    title: Text(200) | None = None
    done: bool | None = None


@app.patch("/api/shopping/{item_id}", dependencies=VIEW)
def purchase(item_id: int, body: Purchase):
    with db() as con:
        con.execute("UPDATE shopping SET title = COALESCE(?, title), done = COALESCE(?, done) WHERE id = ?",
                    (body.title, body.done, item_id))


@app.delete("/api/shopping/done", dependencies=VIEW)
def clear_purchases():
    with db() as con:
        con.execute("DELETE FROM shopping WHERE done = 1")


@app.delete("/api/shopping/{item_id}", dependencies=VIEW)
def delete_purchase(item_id: int):
    with db() as con:
        con.execute("DELETE FROM shopping WHERE id = ?", (item_id,))


# --- To-dos -----------------------------------------------------------------------------------------


class TodoIn(BaseModel):
    title: Text(200)


class TodoPatch(BaseModel):
    title: Text(200) | None = None
    done: bool | None = None


@app.get("/api/todos", dependencies=VIEW)
def list_todos():
    with db() as con:
        rows = con.execute("SELECT * FROM todos ORDER BY done, id").fetchall()
    return [{**dict(r), "done": bool(r["done"])} for r in rows]


@app.post("/api/todos", dependencies=VIEW)
def add_todo(body: TodoIn):
    with db() as con:
        con.execute("INSERT INTO todos (title) VALUES (?)", (body.title,))


@app.patch("/api/todos/{todo_id}", dependencies=VIEW)
def edit_todo(todo_id: int, body: TodoPatch):
    with db() as con:
        con.execute(
            "UPDATE todos SET title = COALESCE(?, title), done = COALESCE(?, done) WHERE id = ?",
            (body.title, body.done, todo_id),
        )


@app.delete("/api/todos/done", dependencies=VIEW)
def clear_done_todos():
    with db() as con:
        con.execute("DELETE FROM todos WHERE done = 1")


@app.delete("/api/todos/{todo_id}", dependencies=VIEW)
def delete_todo(todo_id: int):
    with db() as con:
        con.execute("DELETE FROM todos WHERE id = ?", (todo_id,))


# --- Haushaltsaufgaben und Punkte -------------------------------------------------------------------


class ChoreIn(BaseModel):
    title: Text(100)
    points: int = Field(0, ge=0, le=1000)
    every: int = Field(1, ge=1, le=365)
    unit: Literal["days", "weeks", "months"]
    due: date


class Done(BaseModel):
    due: date  # die Faelligkeit, die abgehakt wird: schuetzt vor Doppel-Tipp
    user_id: int | None = None


def occurrence(anchor: date, every: int, unit: str, number: int) -> date:
    return anchor + relativedelta(**{unit: every * number})


def next_due(anchor: date, every: int, unit: str, after: date) -> date:
    """Erster Termin der Reihe nach `after`. Rechnet immer vom Anker, damit der 31. nicht zum 28. wird."""
    number = 0
    while (due := occurrence(anchor, every, unit, number)) <= after:
        number += 1
    return due


def can_complete(due: date, every: int, unit: str, today: date, done_today: bool) -> bool:
    """Vorziehen geht nur fuer den naechsten Termin und nicht am selben Tag noch einmal, sonst gaebe Dauertippen Punkte."""
    return due <= today or (not done_today and occurrence(due, every, unit, -1) < today)


@app.get("/api/chores", dependencies=VIEW)
def list_chores():
    today = date.today()
    with db() as con:
        chores = con.execute("SELECT * FROM chores ORDER BY due, title").fetchall()
        done = con.execute(
            "SELECT id, chore_id, user_id, title, points FROM completions WHERE substr(done_at, 1, 10) = ? ORDER BY id",
            (today.isoformat(),),
        ).fetchall()
    finished = {d["chore_id"] for d in done}
    allowed = lambda c: can_complete(date.fromisoformat(c["due"]), c["every"], c["unit"], today, c["id"] in finished)
    return {
        "chores": [{**dict(c), "can_complete": allowed(c)} for c in chores],
        "done_today": [dict(d) for d in done],
    }


@app.post("/api/chores", dependencies=ADMIN)
def add_chore(body: ChoreIn):
    due = body.due.isoformat()
    with db() as con:
        con.execute(
            "INSERT INTO chores (title, points, every, unit, anchor, due) VALUES (?, ?, ?, ?, ?, ?)",
            (body.title, body.points, body.every, body.unit, due, due),
        )


@app.put("/api/chores/{chore_id}", dependencies=ADMIN)
def edit_chore(chore_id: int, body: ChoreIn):
    due = body.due.isoformat()
    with db() as con:
        old = con.execute("SELECT * FROM chores WHERE id = ?", (chore_id,)).fetchone()
        if not old:
            raise HTTPException(404, t("errors.household.choreNotFound"))
        same_rhythm = (old["due"], old["every"], old["unit"]) == (due, body.every, body.unit)
        con.execute(
            "UPDATE chores SET title = ?, points = ?, every = ?, unit = ?, anchor = ?, due = ? WHERE id = ?",
            (body.title, body.points, body.every, body.unit, old["anchor"] if same_rhythm else due, due, chore_id),
        )


@app.delete("/api/chores/{chore_id}", dependencies=ADMIN)
def delete_chore(chore_id: int):
    with db() as con:
        con.execute("DELETE FROM chores WHERE id = ?", (chore_id,))


@app.post("/api/chores/{chore_id}/done")
def complete_chore(chore_id: int, body: Done, user=Depends(viewer)):
    user_id = body.user_id or (user and user["id"])
    if user and not user["admin"] and user_id != user["id"]:
        raise HTTPException(403, t("errors.household.onlySelf"))
    today = date.today()
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        chore = con.execute("SELECT * FROM chores WHERE id = ?", (chore_id,)).fetchone()
        if not chore:
            raise HTTPException(404, t("errors.household.choreNotFound"))
        if not user_id or not con.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone():
            raise HTTPException(422, t("errors.household.whoDidIt"))
        due = date.fromisoformat(chore["due"])
        done_today = con.execute(
            "SELECT 1 FROM completions WHERE chore_id = ? AND substr(done_at, 1, 10) = ?", (chore_id, today.isoformat())
        ).fetchone()
        if due != body.due or not can_complete(due, chore["every"], chore["unit"], today, bool(done_today)):
            raise HTTPException(409, t("errors.household.alreadyDone"))
        con.execute(
            "INSERT INTO completions (chore_id, user_id, title, points, due, done_at) VALUES (?, ?, ?, ?, ?, ?)",
            (chore_id, user_id, chore["title"], chore["points"], chore["due"], datetime.now().isoformat(timespec="seconds")),
        )
        following = next_due(date.fromisoformat(chore["anchor"]), chore["every"], chore["unit"], max(due, today))
        con.execute("UPDATE chores SET due = ? WHERE id = ?", (following.isoformat(), chore_id))


@app.delete("/api/completions/{completion_id}")
def undo_completion(completion_id: int, user=Depends(viewer)):
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT * FROM completions WHERE id = ?", (completion_id,)).fetchone()
        if not row:
            raise HTTPException(404, t("errors.household.entryNotFound"))
        if not (user and user["admin"]):
            if user and row["user_id"] != user["id"]:
                raise HTTPException(403, t("errors.household.notYours"))
            if row["done_at"][:10] != date.today().isoformat():
                raise HTTPException(403, t("errors.household.adminUndo"))
        newer = con.execute(
            "SELECT 1 FROM completions WHERE chore_id = ? AND id > ?", (row["chore_id"], completion_id)
        ).fetchone()
        if not newer:
            con.execute("UPDATE chores SET due = ? WHERE id = ?", (row["due"], row["chore_id"]))
        con.execute("DELETE FROM completions WHERE id = ?", (completion_id,))


@app.get("/api/points", dependencies=VIEW)
def points(month: Annotated[str, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]):
    with db() as con:
        totals = con.execute(
            """SELECT users.id, name, color, COALESCE(SUM(points), 0) AS points, COUNT(completions.id) AS count
               FROM users LEFT JOIN completions ON user_id = users.id AND substr(done_at, 1, 7) = ?
               GROUP BY users.id ORDER BY points DESC, name""",
            (month,),
        ).fetchall()
        log = con.execute(
            "SELECT id, user_id, title, points, done_at FROM completions WHERE substr(done_at, 1, 7) = ? ORDER BY id DESC",
            (month,),
        ).fetchall()
    return {"month": month, "totals": [dict(r) for r in totals], "log": [dict(r) for r in log]}


# --- System -----------------------------------------------------------------------------------------


@app.get("/api/system", dependencies=ADMIN)
def system_info():
    return {**system.info(), "api_key_set": bool(get_setting("api_key_hash"))}


@app.post("/api/system/api-key", dependencies=ADMIN)
def create_api_key():
    """Erzeugt einen neuen Key. Der alte gilt sofort nicht mehr, der neue wird nur dieses eine Mal gezeigt."""
    key = secrets.token_urlsafe(32)
    set_setting("api_key_hash", auth.sha256(key))
    return {"api_key": key}


@app.delete("/api/system/api-key", dependencies=ADMIN)
def delete_api_key():
    set_setting("api_key_hash", None)


@app.post("/api/system/check-update", dependencies=ADMIN)
def check_update():
    return system.check_update()


@app.post("/api/system/update", dependencies=ADMIN)
def start_update():
    system.start_update()


@app.post("/api/system/exit-kiosk", dependencies=ADMIN)
def exit_kiosk():
    system.exit_kiosk()


app.mount("/", StaticFiles(directory=ROOT / "web", html=True))


async def remote_app(scope, receive, send):
    """Dieselbe App fuer den Internet-Port, aber mit API-Key-Pflicht (siehe gatekeeper)."""
    await app({**scope, "remote": True}, receive, send)
