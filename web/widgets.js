// Alle Widgets. create(config) liefert eine Funktion, die den aktuellen Inhalt als DOM zurueckgibt.
import { meals } from "./meals.js";
import { addDays, api, ask, attempt, auth, bold, button, dialog, field, fmt, h, iso, parseDay, pinPad, relativeDay, saveToken, select, state, tabs, time, toast } from "./ui.js";
import { t } from "./i18n.js";

const head = (title, ...extra) => h("header", {}, h("h2", {}, title), ...extra);
const empty = (text) => h("p", { className: "empty" }, text);

// --- Wetter ---

// WMO-Wettercodes, siehe open-meteo.com/en/docs
const WEATHER = [
  [0, "\u2600\ufe0f", "clear", "\u{1f319}"], [1, "\u{1f324}\ufe0f", "mostlyClear", "\u{1f319}"], [2, "\u26c5", "partlyCloudy", "\u2601\ufe0f"], [3, "\u2601\ufe0f", "overcast"],
  [48, "\u{1f32b}\ufe0f", "fog"], [57, "\u{1f326}\ufe0f", "drizzle", "\u{1f327}\ufe0f"], [67, "\u{1f327}\ufe0f", "rain"], [77, "\u{1f328}\ufe0f", "snow"],
  [82, "\u{1f327}\ufe0f", "rainShowers"], [86, "\u{1f328}\ufe0f", "snowShowers"], [99, "\u26c8\ufe0f", "thunderstorm"],
];
function sky(code, isDay = 1) {
  const [, day, label, night] = WEATHER.find(([max]) => code <= max) || WEATHER.at(-1);
  return { icon: isDay ? day : night || day, label: t(`weather.conditions.${label}`) };
}
const deg = (t) => `${Math.round(t)}\u00b0`;
const rain = (p) => h("span", { className: "rain" }, p ? `\u{1f4a7}${p}%` : "");

const level = (n) => n == null ? "–" : n > 0 && n < 0.1 ? `<${level(0.1)}` : n.toLocaleString(t("locale"), { maximumFractionDigits: 1 });

function exposure(today, pollen) {
  const entries = Object.entries(t("weather.plants")).map(([key, name]) => ({ name, value: pollen[key] }));
  const peak = entries.filter((p) => p.value != null).sort((a, b) => b.value - a.value)[0];
  const summary = !peak ? "–" : peak.value ? `${peak.name} ${level(peak.value)}/m³` : "0/m³";
  const uv = t("weather.uv", { value: level(today?.uv_index_max) });
  return button(t("weather.exposure", { uv, pollen: summary }), () => dialog(t("weather.peaks"), [
    h("b", {}, uv), h("p", {}, t("weather.pollenUnit")),
    h("ul", { className: "list" }, entries.map((p) => h("li", {}, p.name, h("b", {}, level(p.value))))),
    h("small", {}, t("weather.pollenNote"))
  ], "narrow"), { className: "exposure" });
}

function weatherDay({ current, daily: [today], pollen = {} }) {
  const s = sky(current.weather_code, current.is_day);
  const old = Date.now() - new Date(current.time) > 2 * 3600e3;
  return h("div", { className: "weather-day scroll" },
    h("div", { className: "now" }, h("span", { className: "icon" }, s.icon), h("strong", {}, deg(current.temperature_2m)),
      h("div", {}, h("b", {}, s.label), h("span", {}, t("weather.feelsLike", { temperature: deg(current.apparent_temperature) })))),
    today && h("div", { className: "facts" },
      h("span", {}, `\u2191 ${deg(today.temperature_2m_max)}  \u2193 ${deg(today.temperature_2m_min)}`),
      h("span", {}, `\u{1f4a7} ${today.precipitation_probability_max ?? 0}%`),
      h("span", {}, `\u{1f4a8} ${Math.round(current.wind_speed_10m)} km/h`),
      h("span", {}, `\u{1f305} ${today.sunrise.slice(11)}  \u{1f307} ${today.sunset.slice(11)}`),
      old && h("span", {}, t("weather.asOf", { time: time(current.time) }))),
    exposure(today, pollen));
}
const weatherHourly = ({ hourly }) => h("div", { className: "weather-hours scroll" }, hourly.map((x) => {
  const s = sky(x.weather_code, x.is_day);
  return h("div", {}, h("span", {}, x.time.slice(11)), h("span", { className: "icon", title: s.label }, s.icon),
    h("b", {}, deg(x.temperature_2m)), rain(x.precipitation_probability));
}));
const weatherWeek = ({ daily }) => h("div", { className: "weather-week scroll" }, daily.map((x) => {
  const s = sky(x.weather_code);
  return h("div", {}, h("b", {}, x.time === iso(new Date()) ? t("common.today") : fmt(parseDay(x.time), { weekday: "short" })),
    h("span", { className: "icon" }, s.icon), h("span", { className: "label" }, s.label), rain(x.precipitation_probability_max),
    h("span", { className: "temps" }, h("b", {}, deg(x.temperature_2m_max)), ` ${deg(x.temperature_2m_min)}`));
}));

function weather(config, redraw) {
  let view = config.view || "day";
  return async () => {
    if (!config.place && !state.settings.place) return [head(t("widgets.weather")), empty(t("weather.noPlace"))];
    const query = config.place ? "?" + new URLSearchParams(config.place) : "";
    const data = await api("GET", "weather" + query);
    const body = { day: weatherDay, hourly: weatherHourly, week: weatherWeek }[view](data);
    return [head(data.place, tabs(t("weather.views"), view, (v) => { view = v; redraw(); })), body];
  };
}

// --- Abfahrten ---

const MODES = { tram: "\u{1f68a}", metro: "\u{1f687}", rail: "\u{1f686}", urbanRail: "\u{1f686}", intercityRail: "\u{1f684}", water: "\u26f4\ufe0f", cableway: "\u{1f6a1}", funicular: "\u{1f69e}" };

function departures(config) {
  return async () => {
    if (!config.stop) return [head(t("widgets.departures")), empty(t("departures.noStop"))];
    const params = new URLSearchParams({ stop: config.stop });
    if (config.provider) params.set("provider", config.provider);
    const rows = await api("GET", "departures?" + params);
    const list = rows.filter((d) =>
      (!config.line || d.line.toLowerCase() === config.line.toLowerCase()) &&
      (!config.direction || d.destination.toLowerCase().includes(config.direction.toLowerCase())));
    return [head(config.stop_name), list.length ? h("div", { className: "departures scroll" }, list.map((d) => {
      const at = new Date(d.estimated || d.planned);
      const minutes = Math.max(0, Math.floor((at - Date.now()) / 60000));
      const delay = d.estimated ? Math.round((at - new Date(d.planned)) / 60000) : null;
      return h("div", { className: d.cancelled ? "cancelled" : "" },
        h("span", { className: "line" }, `${MODES[d.mode] || "\u{1f68c}"} ${d.line}`),
        h("span", { className: "destination" }, d.destination, d.platform && h("small", {}, " " + (/^\d/.test(d.platform) ? t(d.mode === "rail" ? "departures.track" : "departures.bay", { platform: d.platform }) : d.platform))),
        h("span", { className: "when" },
          h("b", {}, d.cancelled ? t("departures.cancelled") : minutes === 0 ? t("departures.now") : minutes < 60 ? `${minutes} min` : time(at)),
          h("small", {}, time(d.planned), delay > 0 && h("em", {}, ` +${delay}`), delay === null && !d.cancelled && " " + t("departures.scheduled"))));
    })) : empty(t("departures.none"))];
  };
}

// --- Kalender ---

function monday(d) { return addDays(d, -((d.getDay() + 6) % 7)); }

function calendarRange(view, offset) {
  const today = parseDay(iso(new Date()));
  if (view === "week") return { start: addDays(monday(today), 7 * offset), days: 7 };
  if (view === "twoweeks") return { start: addDays(monday(today), 14 * offset), days: 14 };
  const first = new Date(today.getFullYear(), today.getMonth() + offset, 1);
  const last = new Date(first.getFullYear(), first.getMonth() + 1, 0);
  const start = monday(first);
  return { start, days: Math.ceil((Math.round((last - start) / 86400000) + 1) / 7) * 7, month: first.getMonth(), first };
}

function showDay(day, events, names) {
  dialog(fmt(day, { weekday: "long", day: "numeric", month: "long" }), events.length ? h("ul", { className: "agenda" }, events.map((e) =>
    h("li", { style: { "--c": e.color } }, h("b", {}, e.title || t("calendar.untitled")),
      h("span", {}, e.all_day ? t("calendar.allDay") : `${time(e.start)} - ${time(e.end)}`, e.location && ` \u00b7 ${e.location}`),
      h("small", {}, names[e.calendar_id])))) : empty(t("calendar.noEvents")));
}

function calendar(config, redraw) {
  let view = config.view || "month", offset = 0;
  const move = (n) => () => { offset = n === 0 ? 0 : offset + n; redraw(); };
  return async () => {
    const range = calendarRange(view, offset);
    const [{ events, errors }, calendars] = await Promise.all([
      api("GET", `events?start=${iso(range.start)}&days=${range.days}`), api("GET", "calendars")]);
    const names = Object.fromEntries(calendars.map((c) => [c.id, c.name]));
    const today = iso(new Date());
    const title = range.first ? fmt(range.first, { month: "long", year: "numeric" })
      : `${fmt(range.start, { day: "numeric", month: "short" })} - ${fmt(addDays(range.start, range.days - 1), { day: "numeric", month: "short" })}`;
    const cells = Array.from({ length: range.days }, (_, i) => {
      const day = addDays(range.start, i), key = iso(day);
      const mine = events.filter((e) => e.first_day <= key && key <= e.last_day);
      const classes = ["day", key === today && "today", key < today && "past", !mine.length && "free",
        range.first && day.getMonth() !== range.month && "other"].filter(Boolean).join(" ");
      return h("button", { type: "button", className: classes, onclick: () => showDay(day, mine, names) },
        h("span", { className: "date" }, h("i", {}, fmt(day, { weekday: "short" })), String(day.getDate())),
        h("div", { className: "events" }, mine.map((e) => h("span", { className: e.all_day ? "event all-day" : "event", style: { "--c": e.color } },
          !e.all_day && e.first_day === key && h("time", {}, time(e.start)), e.title || t("calendar.untitled")))));
    });
    const grid = h("div", { className: `calendar ${view} scroll` }, cells);
    grid.fit = () => grid.querySelectorAll(".events").forEach(foldOverflow);
    return [head(title,
      h("div", { className: "nav" }, button("\u2039", move(-1), { "aria-label": t("calendar.previous") }), button(t("common.today"), move(0)), button("\u203a", move(1), { "aria-label": t("calendar.next") })),
      tabs(t("calendar.views"), view, (v) => { view = v; offset = 0; redraw(); })),
      h("div", { className: "weekdays" }, cells.slice(0, 7).map((_, i) => h("span", {}, fmt(addDays(range.start, i), { weekday: "short" })))),
      grid,
      h("footer", { className: "legend" }, calendars.map((c) => h("span", { style: { "--c": c.color } }, c.name)),
        errors.length > 0 && h("em", {}, t("calendar.unreachable", { names: errors.join(", ") })),
        !calendars.length && t("calendar.none"))];
  };
}

// Blendet Termine aus, die nicht in die Tageszelle passen, und zeigt stattdessen "+3".
function foldOverflow(list) {
  let hidden = 0;
  const more = h("span", { className: "more" });
  const visible = [...list.children];
  while (list.scrollHeight > list.clientHeight + 1 && visible.length) {
    visible.pop().remove();
    more.textContent = `+${++hidden}`;
    list.append(more);
  }
}

// --- Uhr ---

function clock(config) {
  return () => {
    const now = new Date();
    return h("div", { className: "clock" },
      h("strong", {}, fmt(now, { hour: "2-digit", minute: "2-digit", ...(config.seconds && { second: "2-digit" }) })),
      h("span", {}, fmt(now, { weekday: "long", day: "numeric", month: "long" })));
  };
}

// --- To-dos und Einkaufsliste ---

function checklist(path, title, prompt, clear, emptyText) {
  const input = h("input", { placeholder: prompt + " …", maxLength: 200, "aria-label": prompt, enterKeyHint: "done" });
  const form = h("form", { className: "add", onsubmit: (e) => {
    e.preventDefault();
    const value = input.value;
    if (value.trim()) attempt(async () => {
      const result = await api("POST", path, path === "shopping" ? [value] : { title: value });
      if (result?.added === 0) toast(t("shopping.duplicate"));
      if (input.value === value) input.value = "";
    });
  } }, input, h("button", { "aria-label": t("common.add") }, "+"));
  return async () => {
    const list = await api("GET", path);
    return [
      head(title, list.some((t) => t.done) && button(clear, () => attempt(() => api("DELETE", path + "/done")))),
      h("div", { className: "checks scroll" }, list.length ? list.map((t) => h("label", { className: t.done ? "done" : "" },
        h("input", { type: "checkbox", checked: t.done, onchange: async (e) => {
          const box = e.target;
          if (!await attempt(() => api("PATCH", `${path}/${t.id}`, { done: box.checked }))) box.checked = t.done;
        } }),
        h("span", {}, t.title))) : empty(emptyText)),
      form];
  };
}

// --- Benutzerwechsel ---

function users() {
  const choose = (user) => {
    if (state.unlock) return state.unlock(user);
    if (auth.kiosk) {
      // Nur die Zuordnung beim Abhaken wechselt. Admin-Rechte brauchen weiterhin die PIN.
      state.kioskUserId = state.kioskUserId === user.id ? null : user.id;
      window.dispatchEvent(new Event("kiosk-user"));
      return;
    }
    if (state.me.user?.id === user.id) return;
    const el = dialog(t("pin.of", { name: user.name }), pinPad((pin) => attempt(async () => {
      const { token } = await api("POST", "login", { name: user.name, pin });
      el.close();
      const logout = api("POST", "logout").catch(() => {});
      saveToken(token);
      await logout;
      location.reload();
    })), "narrow");
    el.querySelector(".pinpad").focus();
  };
  return () => {
    const current = auth.kiosk ? state.kioskUserId : state.me.user?.id;
    return [head(t("widgets.users")), h("div", { className: "people scroll" }, state.users.map((u) =>
      button(u.id === current ? `✓ ${u.name}` : u.name, () => choose(u),
        { style: { "--c": u.color }, "aria-pressed": String(u.id === current) })))];
  };
}

// --- Haushaltsaufgaben ---

const userName = (id) => state.users.find((u) => u.id === id)?.name || "?";
const pointsLabel = (n) => state.settings.points_enabled && n > 0 && h("span", { className: "badge" }, t("points.badge", { count: n }));

function pickUser(title) {
  const me = state.me.user;
  if (me && !me.admin) return Promise.resolve(me.id);
  if (auth.kiosk && state.users.some((u) => u.id === state.kioskUserId)) return Promise.resolve(state.kioskUserId);
  if (state.users.length === 1) return Promise.resolve(state.users[0].id);
  return new Promise((resolve) => {
    const el = dialog(title, h("div", { className: "people" }, state.users.map((u) =>
      button(u.name, () => { resolve(u.id); el.close(); }, { style: { "--c": u.color } }))));
    el.addEventListener("close", () => resolve(null));
  });
}

function chores(config) {
  const finish = async (chore) => {
    const user_id = await pickUser(t("chores.whoDidIt", { title: chore.title }));
    if (user_id) await attempt(() => api("POST", `chores/${chore.id}/done`, { due: chore.due, user_id }));
  };
  const undo = async (c) => {
    if (await ask(t("chores.confirmUndo", { title: c.title }), t("chores.undo"))) await attempt(() => api("DELETE", `completions/${c.id}`));
  };
  return async () => {
    const { chores: list, done_today } = await api("GET", "chores");
    const today = iso(new Date());
    const row = (c) => h("label", { className: c.due < today ? "overdue" : c.due > today ? "later" : "" },
      h("input", { type: "checkbox", disabled: !c.can_complete, onclick: (e) => { e.preventDefault(); finish(c); } }),
      h("span", {}, c.title), pointsLabel(c.points), h("small", {}, relativeDay(c.due)));
    const due = list.filter((c) => c.due <= today);
    return [head(t("chores.title")), h("div", { className: "checks scroll" },
      !list.length && empty(t("chores.empty")),
      config.today_only && list.length > 0 && !due.length && !done_today.length && empty(t("chores.nothingToday")),
      due.map(row),
      done_today.map((c) => h("label", { className: "done" },
        h("input", { type: "checkbox", checked: true, onclick: (e) => { e.preventDefault(); undo(c); } }),
        h("span", {}, c.title), pointsLabel(c.points), h("small", {}, userName(c.user_id)))),
      !config.today_only && list.filter((c) => c.due > today).map(row))];
  };
}

// --- Punkte ---

function points(_config, redraw) {
  let offset = 0;
  const move = (n) => () => { offset += n; redraw(); };
  return async () => {
    if (!state.settings.points_enabled) return [head(t("points.title")), empty(t("points.disabled"))];
    const now = new Date(), month = new Date(now.getFullYear(), now.getMonth() + offset, 1);
    const { totals, log } = await api("GET", "points?month=" + iso(month).slice(0, 7));
    const max = Math.max(1, ...totals.map((t) => t.points));
    const showLog = () => dialog(t("points.inMonth", { month: fmt(month, { month: "long", year: "numeric" }) }), log.length ? h("table", {},
      h("tr", {}, t("points.columns").map((name) => h("th", {}, name))),
      log.map((l) => h("tr", {}, h("td", {}, fmt(l.done_at, { day: "2-digit", month: "2-digit" })), h("td", {}, userName(l.user_id)),
        h("td", {}, l.title), h("td", {}, String(l.points))))) : empty(t("points.empty")));
    return [head(t("points.title"), h("div", { className: "nav" }, button("\u2039", move(-1), { "aria-label": t("points.previousMonth") }),
      h("span", {}, fmt(month, { month: "short", year: "numeric" })), button("\u203a", move(1), { disabled: offset >= 0, "aria-label": t("points.nextMonth") }))),
      h("button", { type: "button", className: "bars scroll", onclick: showLog, title: t("points.showLog") }, totals.map((u) =>
        h("div", { title: `${u.name}: ${t("points.points", { count: u.points })}, ${t("points.chores", { count: u.count })}` }, h("span", {}, u.name),
          h("div", { className: "track" }, h("div", { className: "bar", style: { width: `${(100 * u.points) / max}%`, "--c": u.color } })),
          h("b", {}, String(u.points)))))];
  };
}

// --- Verzeichnis ---

export const WIDGETS = {
  clock: { create: clock, every: 1, size: [3, 2] },
  weather: { create: weather, every: 600, size: [3, 3] },
  departures: { create: departures, every: 30, size: [3, 3] },
  calendar: { create: calendar, every: 300, size: [6, 5] },
  todos: { create: () => checklist("todos", t("widgets.todos"), t("todos.new"), t("todos.clear"), t("todos.empty")), every: 300, size: [3, 3] },
  meals: { create: meals, every: 300, size: [4, 4] },
  shopping: { create: () => checklist("shopping", t("widgets.shopping"), t("shopping.new"), t("shopping.clear"), t("shopping.empty")), every: 300, size: [3, 3] },
  chores: { create: chores, every: 300, size: [3, 3] },
  users: { create: users, every: 300, size: [3, 2] },
  points: { create: points, every: 300, size: [3, 2] },
};

// Dialog fuer die Einstellungen eines einzelnen Widgets. Liefert false, wenn es keine gibt.
export function configure(widget, changed) {
  const set = (values) => { Object.assign(widget.config, values); changed(); };
  const viewSelect = (views, fallback) => h("label", { className: "field" }, h("span", {}, t("layout.view")),
    select(views, widget.config.view || fallback, { onchange: (e) => set({ view: e.target.value }) }));
  const forms = {
    chores: () => h("label", { className: "switch" }, h("input", { type: "checkbox", checked: !!widget.config.today_only,
      onchange: (e) => set({ today_only: e.target.checked }) }), h("span", {}, t("chores.todayOnly"))),
    weather: () => [
      viewSelect(t("weather.views"), "day"),
      h("p", {}, bold("weather.place", widget.config.place?.name || state.settings.place?.name || t("weather.notChosen"))),
      search(t("weather.placeSearch"), (q) => api("GET", "places?q=" + encodeURIComponent(q)),
        ({ name, lat, lon }) => { set({ place: { name, lat, lon } }); el.close(); }),
    ],
    calendar: () => viewSelect(t("calendar.views"), "month"),
    clock: () => h("label", { className: "switch" }, h("input", { type: "checkbox", checked: !!widget.config.seconds,
      onchange: (e) => set({ seconds: e.target.checked }) }), h("span", {}, t("clock.seconds"))),
    departures: () => {
      const { config } = widget;
      const options = t("departures.providers");
      const current = config.provider || (config.stop && state.settings.departure_provider) || "vbn";
      const area = h("div");
      const choose = (provider) => {
        area.replaceChildren();
        if (provider === "trias") {
          area.append(triasForm(() => choose(provider)));
          if (!state.settings.trias_url) return;
        }
        area.append(search(t("departures.stopSearch"),
          (q) => api("GET", "stops?" + new URLSearchParams({ q, provider })),
          (stop) => {
            set({ provider, stop: stop.id, stop_name: stop.name, line: "", direction: "" });
            el.close();
          }));
      };
      const initial = options[current] ? current : "vbn";
      choose(initial);
      const filter = (key, label) => field(label, h("input", { value: config[key] || "", maxLength: 80,
        placeholder: t("departures.all"), onchange: (e) => set({ [key]: e.target.value.trim() }) }));
      return [
        config.stop && [
          h("p", {}, bold("departures.current", config.stop_name), " · ", options[current] || t("departures.default")),
          filter("line", t("departures.line")),
          filter("direction", t("departures.direction")),
          h("h3", {}, t("departures.changeStop")),
          h("small", {}, t("departures.changeStopHint")),
        ],
        field(t("departures.network"), select(options, initial, { onchange: (e) => choose(e.target.value) })),
        area,
      ];
    },
  };
  if (!forms[widget.type]) return false;
  const el = dialog(t(`widgets.${widget.type}`), forms[widget.type]());
  return true;
}

// Zugangsdaten bleiben auf dem Server, auch wenn mehrere Kacheln sie nutzen.
function triasForm(saved) {
  const { trias_url, trias_key_set } = state.settings;
  return h("details", { open: !trias_url },
    h("summary", {}, trias_url ? t("departures.trias.change") : t("departures.trias.setup")),
    h("form", { onsubmit: (e) => {
      e.preventDefault();
      const { url, key } = Object.fromEntries(new FormData(e.target));
      attempt(async () => {
        await api("PATCH", "settings", { trias_url: url, ...((key || url !== trias_url) && { trias_key: key }) });
        state.settings = await api("GET", "settings");
        toast(t("departures.trias.saved"));
        saved();
      });
    } },
    h("small", {}, t("departures.trias.shared")),
    field(t("departures.trias.url"), h("input", { name: "url", type: "url", required: true, value: trias_url })),
    field(t("departures.trias.key"), h("input", { name: "key", type: "password", autocomplete: "off",
      placeholder: trias_key_set ? t("common.unchanged") : "" })),
    h("button", { className: "primary" }, t("departures.trias.save"))));
}

// Suchfeld mit Trefferliste (Orte, Haltestellen)
function search(placeholder, find, onpick) {
  const input = h("input", { type: "search", placeholder, "aria-label": placeholder, minLength: 2, required: true });
  const results = h("div", { className: "results" });
  return h("div", {}, h("form", { className: "add", onsubmit: (e) => {
    e.preventDefault();
    results.replaceChildren(empty(t("common.searching")));
    attempt(async () => {
      const list = await find(input.value.trim());
      results.replaceChildren(...(list.length ? list.map((x) => button([x.name, x.detail && h("small", {}, ` ${x.detail}`)], () => onpick(x))) : [empty(t("common.nothingFound"))]));
    }).then((ok) => ok || results.replaceChildren());
  } }, input, h("button", {}, t("common.search"))), results);
}
