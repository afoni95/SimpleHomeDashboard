// Einstellungen: ein Dialog mit Bereichen, jeder Bereich zeichnet sich nach Aenderungen selbst neu.
import { api, ask, attempt, bold, button, colorPicker, dialog, field, freeColor, h, iso, loadState, parseDay, relativeDay, select, state, toast } from "./ui.js";
import { t } from "./i18n.js";
import { editMeal } from "./meals.js";

const SECTIONS = {
  general: ["\u{1f3e1}", general],
  display: ["☀", display],
  people: ["\u{1f46a}", people],
  calendars: ["\u{1f4c5}", calendars],
  chores: ["\u{1f9f9}", chores],
  meals: ["\u{1f37d}", meals],
  shopping: ["\u{1f6d2}", shopping],
  remote: ["\u{1f4f1}", remote],
  system: ["\u{1f527}", system],
};

// Anzeige wird als Ganzes gespeichert. Schnelle Änderungen der Reihe nach übernehmen.
let pendingSave = Promise.resolve();

export function openSettings(start, onclose) {
  const nav = h("nav"), pane = h("div", { className: "pane" });
  const drawLabels = (key) => {
    el.querySelector("h2").textContent = t("menu.settings");
    el.querySelector("header button").ariaLabel = t("common.close");
    nav.replaceChildren(...Object.entries(SECTIONS).map(([k, [icon]]) => button(`${icon} ${t(`settings.sections.${k}`)}`, () => show(k), { "aria-current": k === key ? "page" : null })));
  };
  const show = async (key) => {
    drawLabels(key);
    await attempt(async () => {
      await pendingSave;
      await loadState();
      drawLabels(key); // die Sprache kann sich geaendert haben
      pane.replaceChildren(...[await SECTIONS[key][1](() => show(key))].flat(Infinity).filter(Boolean));
    });
  };
  const el = dialog(t("menu.settings"), [nav, pane], "settings");
  el.addEventListener("close", async () => {
    await pendingSave;
    onclose?.();
  });
  show(start);
}

const toggle = (label, control) => h("label", { className: "switch" }, control, h("span", {}, label));

// Liste mit Bearbeiten-Knopf je Eintrag
const list = (items, text) => items.length ? h("ul", { className: "list" }, items) : h("p", { className: "empty" }, text);
const item = (color, title, detail, edit) => h("li", { style: { "--c": color || "transparent" } },
  h("div", {}, h("b", {}, title), h("small", {}, detail)), button(t("common.edit"), edit));

function formDialog(title, fields, { save, remove, removeQuestion }) {
  const el = dialog(title, h("form", { onsubmit: (e) => {
    e.preventDefault();
    const submit = e.target.querySelector(".primary");
    submit.disabled = true; // Kalender werden beim Speichern abgerufen, das kann dauern
    attempt(() => save(Object.fromEntries(new FormData(e.target)))).then((ok) => { submit.disabled = false; if (ok) el.close(); });
  } }, fields, h("div", { className: "row end" },
    remove && button(t("common.delete"), async () => {
      if (await ask(removeQuestion, t("common.delete")) && await attempt(remove)) el.close();
    }, { className: "danger" }),
    h("button", { className: "primary" }, t("common.save")))));
}

// --- Allgemein ---

function autoSave(control, name, display = null) {
  const checkbox = control.type === "checkbox";
  const immediate = checkbox || control.tagName === "SELECT";
  const read = () => checkbox ? control.checked : control.type === "number" ? control.valueAsNumber : control.value;
  const restore = (value) => { if (checkbox) control.checked = value; else control.value = value; };
  let saved = read(), latest = saved;
  if (!immediate) control.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); control.blur(); }
  });
  control.addEventListener(immediate ? "change" : "blur", () => {
    if (!control.validity.valid) {
      toast(control.validationMessage);
      restore(latest);
      return;
    }
    const value = read();
    if (value === latest) return;
    latest = value;
    pendingSave = pendingSave.then(async () => {
      const patch = display ? { display: { ...display, [name]: value } } : { [name]: value };
      if (await attempt(() => api("PATCH", "settings", patch))) {
        saved = value;
        if (display) display[name] = value;
        Object.assign(state.settings, patch);
        if (name === "theme") document.documentElement.dataset.theme = value;
      } else if (latest === value) {
        latest = saved;
        if (read() === value) restore(saved);
      }
    });
  });
  return control;
}

const LANGUAGES = { german: "Deutsch", english: "English" }; // Dateinamen in translations/

function general(redraw) {
  const { language, theme, logout_minutes, unlock_pin } = state.settings;
  const languages = autoSave(select(LANGUAGES, language), "language");
  languages.addEventListener("change", redraw);
  return [
    field(t("settings.general.language"), languages, t("settings.general.languageHint")),
    h("h3", {}, t("settings.general.appearance")),
    field(t("settings.general.theme"), autoSave(select(t("settings.general.themes"), theme), "theme")),
    h("h3", {}, t("settings.general.autoLogout")),
    field(t("settings.general.logoutMinutes"), autoSave(h("input", {
      type: "number", name: "minutes", min: 0, max: 1440, required: true, value: logout_minutes,
    }), "logout_minutes"), t("settings.general.logoutHint")),
    autoToggle(t("settings.general.unlockPin"), "unlock_pin", unlock_pin),
    h("small", {}, t("settings.general.unlockHint")),
  ];
}

function autoToggle(label, name, checked, display) {
  return toggle(label, autoSave(h("input", { type: "checkbox", name, checked }), name, display));
}

function display() {
  const d = { ...state.settings.display };
  const input = (label, name, max = 100) => field(label, autoSave(h("input", {
    name, value: d[name], required: true,
    ...(typeof d[name] === "string" ? { type: "time" } : { type: "number", min: 1, max }),
  }), name, d));
  return [
    h("h3", {}, t("settings.display.brightness")),
    autoToggle(t("settings.display.scheduled"), "scheduled", d.scheduled, d),
    h("div", { className: "row" }, input(t("settings.display.from"), "start"), input(t("settings.display.to"), "end")),
    input(t("settings.display.scheduledBrightness"), "brightness"),
    h("small", {}, t("settings.display.scheduledHint")),
    autoToggle(t("settings.display.idle"), "idle", d.idle, d),
    input(t("settings.display.idleMinutes"), "minutes", 1440),
    input(t("settings.display.idleBrightness"), "idle_brightness"),
    h("small", {}, t("settings.display.idleHint")),
  ];
}

// --- Personen ---

function people(redraw) {
  const edit = (user) => formDialog(user ? user.name : t("settings.people.new"), [
    field("Name", h("input", { name: "name", value: user?.name || "", maxLength: 30, required: true, autocomplete: "off" })),
    field(t("pin.label"), h("input", { name: "pin", type: "password", inputMode: "numeric", pattern: "[0-9]{4}", maxLength: 4, required: !user,
      autocomplete: "new-password", placeholder: user ? t("common.unchanged") : "" })),
    field(t("common.color"), colorPicker(user?.color || freeColor(state.users))),
    toggle(t("settings.people.admin"), h("input", { type: "checkbox", name: "admin", checked: user?.admin })),
  ], {
    save: async ({ name, pin, color, admin }) => {
      await api(user ? "PUT" : "POST", user ? `users/${user.id}` : "users", { name, color, admin: admin === "on", pin: pin || null });
      redraw();
    },
    remove: user && (async () => { await api("DELETE", `users/${user.id}`); redraw(); }),
    removeQuestion: user && t("settings.people.confirmDelete", { name: user.name }),
  });
  return [
    h("p", {}, t("settings.people.intro")),
    list(state.users.map((u) => item(u.color, u.name, u.admin ? "Admin" : "", () => edit(u)))),
    button(t("settings.people.add"), () => edit(), { className: "primary" }),
  ];
}

// --- Kalender ---

async function calendars(redraw) {
  const all = await api("GET", "calendars");
  const edit = (cal) => formDialog(cal ? cal.name : t("settings.calendars.new"), [
    field("Name", h("input", { name: "name", value: cal?.name || "", maxLength: 50, required: true, placeholder: t("settings.calendars.nameExample") })),
    field(t("settings.calendars.url"), h("input", { name: "url", type: "url", required: !cal, autocomplete: "off", placeholder: cal ? t("common.unchanged") : t("settings.calendars.urlExample") }),
      t("settings.calendars.urlHint")),
    field(t("common.color"), colorPicker(cal?.color || freeColor(all))),
  ], {
    save: async ({ name, url, color }) => {
      await api(cal ? "PUT" : "POST", cal ? `calendars/${cal.id}` : "calendars", { name, color, url: url || null });
      redraw();
    },
    remove: cal && (async () => { await api("DELETE", `calendars/${cal.id}`); redraw(); }),
    removeQuestion: cal && t("settings.calendars.confirmDelete", { name: cal.name }),
  });
  return [
    h("p", {}, t("settings.calendars.intro")),
    list(all.map((c) => item(c.color, c.name, "", () => edit(c))), t("calendar.none")),
    button(t("settings.calendars.add"), () => edit(), { className: "primary" }),
  ];
}

// --- Haushaltsaufgaben ---

async function chores(redraw) {
  const rhythms = t("settings.chores.rhythms"), units = t("settings.chores.units");
  const all = (await api("GET", "chores")).chores;
  const rhythm = (c) => rhythms[`${c.every} ${c.unit}`] || t("settings.chores.everyUnit", { every: c.every, unit: units[c.unit] });
  const edit = (chore) => {
    const key = chore ? `${chore.every} ${chore.unit}` : "1 weeks";
    const custom = h("div", { className: "row", hidden: key in rhythms }, t("settings.chores.every"),
      h("input", { name: "every", type: "number", min: 1, max: 365, value: chore?.every || 1, required: true, "aria-label": t("settings.chores.number") }),
      select(units, chore?.unit || "weeks", { name: "unit", "aria-label": t("settings.chores.unit") }));
    formDialog(chore ? chore.title : t("settings.chores.new"), [
      field(t("settings.chores.chore"), h("input", { name: "title", value: chore?.title || "", maxLength: 100, required: true, placeholder: t("settings.chores.example") })),
      field(t("settings.chores.howOften"), select(rhythms, key in rhythms ? key : "custom", { name: "rhythm", onchange: (e) => { custom.hidden = e.target.value !== "custom"; } })),
      custom,
      field(chore ? t("settings.chores.nextDue") : t("settings.chores.firstDue"), h("input", { name: "due", type: "date", value: chore?.due || iso(new Date()), required: true }),
        t("settings.chores.dueHint")),
      state.settings.points_enabled && field(t("points.title"), h("input", { name: "points", type: "number", min: 0, max: 1000, value: chore?.points ?? 10, required: true }), t("settings.chores.pointsHint")),
    ], {
      save: async (f) => {
        const [every, unit] = f.rhythm === "custom" ? [f.every, f.unit] : f.rhythm.split(" ");
        await api(chore ? "PUT" : "POST", chore ? `chores/${chore.id}` : "chores",
          { title: f.title, due: f.due, every: Number(every), unit, points: Number(f.points ?? chore?.points ?? 0) });
        redraw();
      },
      remove: chore && (async () => { await api("DELETE", `chores/${chore.id}`); redraw(); }),
      removeQuestion: chore && t("settings.chores.confirmDelete", { title: chore.title }),
    });
  };
  const points = autoToggle(t("settings.chores.enablePoints"), "points_enabled", state.settings.points_enabled);
  points.addEventListener("change", redraw); // wartet auf das Speichern, danach stimmen die Punkte in der Liste
  return [
    points,
    list(all.map((c) => item(null, c.title, [rhythm(c), t("settings.chores.due", { day: relativeDay(c.due) }), state.settings.points_enabled && c.points > 0 && t("points.points", { count: c.points })].filter(Boolean).join(" \u00b7 "), () => edit(c))), t("settings.chores.empty")),
    button(t("settings.chores.add"), () => edit(), { className: "primary" }),
  ];
}

// --- Gerichte und Einkaufsliste ---

async function meals(redraw) {
  const all = await api("GET", "meals?start=" + iso(new Date()));
  const edit = (meal) => editMeal(null, meal).addEventListener("close", redraw);
  return [
    h("p", {}, t("settings.meals.intro")),
    list(all.map((m) => item(null, m.title, m.ingredients.join(", ") || t("settings.meals.noIngredients"), () => edit(m))), t("settings.meals.empty")),
    button(t("settings.meals.add"), () => edit(), { className: "primary" }),
  ];
}

async function shopping(redraw) {
  const all = await api("GET", "shopping");
  const edit = (entry) => formDialog(entry ? entry.title : t("shopping.new"), [
    field(t("settings.shopping.item"), h("input", { name: "title", value: entry?.title || "", maxLength: 200, required: true, autocomplete: "off", placeholder: t("meals.ingredientExample") })),
    entry && toggle(t("settings.shopping.alreadyBought"), h("input", { type: "checkbox", name: "done", checked: entry.done })),
  ], {
    save: async ({ title, done }) => {
      if (entry) await api("PATCH", `shopping/${entry.id}`, { title, done: done === "on" });
      else if (!(await api("POST", "shopping", [title])).added) throw new Error(t("shopping.duplicate"));
      redraw();
    },
    remove: entry && (async () => { await api("DELETE", `shopping/${entry.id}`); redraw(); }),
    removeQuestion: entry && t("settings.shopping.confirmDelete", { title: entry.title }),
  });
  return [
    list(all.map((entry) => item(null, entry.title, entry.done ? t("settings.shopping.bought") : "", () => edit(entry))), t("shopping.empty")),
    h("div", { className: "row" }, button(t("settings.shopping.add"), () => edit(), { className: "primary" }),
      all.some((t) => t.done) && button(t("shopping.clear"), () => attempt(async () => { await api("DELETE", "shopping/done"); redraw(); }))),
  ];
}

// --- Fernzugriff ---

async function remote(redraw) {
  const info = await api("GET", "system");
  const create = async () => {
    if (info.api_key_set && !(await ask(t("settings.remote.confirmNewKey"), t("settings.remote.create")))) return;
    await attempt(async () => {
      const { api_key } = await api("POST", "system/api-key");
      dialog(t("settings.remote.yourKey"), [h("p", {}, t("settings.remote.keyHint")),
        h("code", { className: "key" }, api_key)]).addEventListener("close", redraw);
    });
  };
  return [
    h("p", {}, t("settings.remote.intro")),
    h("p", {}, bold("settings.remote.status", t(info.api_key_set ? "settings.remote.active" : "settings.remote.locked"))),
    h("div", { className: "row" }, button(info.api_key_set ? t("settings.remote.newKey") : t("settings.remote.createKey"), create, { className: "primary" }),
      info.api_key_set && button(t("settings.remote.lock"), async () => {
        if (await ask(t("settings.remote.confirmLock"), t("settings.remote.lockShort"))) await attempt(async () => { await api("DELETE", "system/api-key"); redraw(); });
      }, { className: "danger" })),
    h("h3", {}, t("settings.remote.router")),
    h("p", {}, bold("settings.remote.routerHint", `TCP ${info.remote_port}`)),
    info.fingerprint ? [h("h3", {}, t("settings.remote.fingerprint")), h("code", { className: "key" }, info.fingerprint)]
      : h("p", { className: "hint" }, t("settings.remote.noCertificate")),
  ];
}

// --- System ---

async function system(redraw) {
  const info = await api("GET", "system");
  const result = h("div", {});
  const wait = async () => {
    result.replaceChildren(h("p", {}, t("settings.system.updating")));
    for (;;) {
      await new Promise((r) => setTimeout(r, 2000));
      const now = await api("GET", "system").catch(() => null); // waehrend des Neustarts nicht erreichbar
      if (now?.update.state === "failed") return result.replaceChildren(h("p", {}, t("settings.system.updateFailed")), h("pre", {}, now.update.log));
      if (now?.update.state === "idle") return redraw();
    }
  };
  const check = () => attempt(async () => {
    result.replaceChildren(h("p", {}, t("settings.system.checking")));
    const { changes } = await api("POST", "system/check-update");
    result.replaceChildren(...(changes.length ? [h("p", {}, t("settings.system.changes")), h("ul", {}, changes.map((c) => h("li", {}, c))),
      button(t("settings.system.updateNow"), () => attempt(async () => { await api("POST", "system/update"); wait(); }), { className: "primary" })]
      : [h("p", {}, t("settings.system.upToDate"))]));
  }).then((ok) => ok || result.replaceChildren());
  if (info.update.state === "running") wait();
  return [
    h("p", {}, bold("settings.system.version", info.version || t("settings.system.unknownVersion"))),
    button(t("settings.system.check"), check), result,
    h("h3", {}, t("settings.system.remoteSetup")),
    h("p", {}, bold("settings.system.openInWifi", info.lan_url)),
    h("h3", {}, "Kiosk"),
    button(t("settings.system.exitKiosk"), () => attempt(() => api("POST", "system/exit-kiosk"))),
  ];
}
