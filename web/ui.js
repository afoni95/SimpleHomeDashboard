// Gemeinsame Bausteine: API-Zugriff, DOM-Helfer, Dialoge, PIN-Feld.
import { setLanguage, t } from "./i18n.js";

// kiosk.sh oeffnet die Seite mit #kiosk=<Token>. Alle anderen Geraete im Heimnetz melden sich an.
export const auth = {
  kiosk: new URLSearchParams(location.hash.slice(1)).get("kiosk"),
  admin: null, // Admin-Sitzung am Kiosk, nur im Speicher
  get token() { return this.admin || this.kiosk || localStorage.getItem("token"); },
};

export const state = { settings: {}, users: [], me: null, kioskUserId: null,
  unlock: null }; // unlock(user): nur gesetzt, solange der Kiosk gesperrt ist

export function saveToken(token) {
  localStorage.setItem("lastInput", Date.now());
  localStorage.setItem("token", token);
}

export async function api(method, path, body) {
  const token = auth.token;
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch("/api/" + path, { method, headers, body: JSON.stringify(body), keepalive: path === "logout" });
  const data = await res.json().catch(() => null);
  if (res.ok) {
    if (method !== "GET") window.dispatchEvent(new Event("changed")); // app.js laedt dann sofort neu
    return data;
  }
  if (res.status === 401 && token && token === auth.token && path !== "login" && path !== "unlock") {
    if (auth.admin) auth.admin = null;
    else if (!auth.kiosk) { localStorage.removeItem("token"); location.reload(); }
  }
  const error = new Error(typeof data?.detail === "string" ? data.detail : res.status < 500 ? t("errors.invalidInput") : t("errors.internal"));
  error.status = res.status;
  throw error;
}

export async function loadState() {
  [state.settings, state.users, state.me] = await Promise.all([api("GET", "settings"), api("GET", "users"), api("GET", "me")]);
  document.documentElement.dataset.theme = state.settings.theme;
  await setLanguage(state.settings.language);
}

// Baut Elemente ausschliesslich ueber textContent, damit z. B. Kalendertexte nie als HTML landen.
export function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "style") Object.entries(value).forEach(([k, v]) => el.style.setProperty(k, v));
    else if (key in el && key !== "list") el[key] = value;
    else el.setAttribute(key, value);
  }
  el.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

export const button = (label, onclick, props = {}) => h("button", { type: "button", onclick, ...props }, label);
export const field = (label, input, hint) => h("label", { className: "field" }, h("span", {}, label), input, hint && h("small", {}, hint));
export const select = (options, value, props = {}) =>
  h("select", props, Object.entries(options).map(([k, label]) => h("option", { value: k, selected: k === String(value) }, label)));

// Text mit hervorgehobenem Wert an der Stelle von {value}
export function bold(key, value) {
  const [before, after] = t(key).split("{value}");
  return [before, h("b", {}, value), after];
}

export function tabs(options, current, onselect) {
  return h("div", { className: "tabs", role: "group" }, Object.entries(options).map(([key, label]) =>
    button(label, () => onselect(key), { "aria-pressed": String(key === current) })));
}

export function toast(text) {
  document.querySelector(".toast")?.remove();
  const el = h("div", { className: "toast", role: "alert", popover: "manual" }, text);
  document.body.append(el);
  el.showPopover(); // oberste Ebene, sonst laege die Meldung hinter offenen Dialogen
  setTimeout(() => el.remove(), 5000);
}

// Fuehrt eine Aktion aus und zeigt Fehler an. Liefert true bei Erfolg.
export async function attempt(action) {
  try { await action(); return true; } catch (error) { toast(error.message); return false; }
}

export function dialog(title, content, className = "") {
  const el = h("dialog", { className },
    h("header", {}, h("h2", {}, title), button("\u2715", () => el.close(), { className: "icon", "aria-label": t("common.close") })),
    h("div", { className: "dialog-body" }, content));
  el.addEventListener("close", () => el.remove());
  // Beim Einblenden der Tastatur kann das Feld vor dem Klick unter dem Zeiger wegrutschen.
  const outside = (e) => {
    const r = el.getBoundingClientRect();
    return e.target === el && (e.clientX < r.left || e.clientX >= r.right || e.clientY < r.top || e.clientY >= r.bottom);
  };
  let startedOutside = false;
  el.addEventListener("pointerdown", (e) => { startedOutside = outside(e); }, true);
  el.addEventListener("click", (e) => { if (startedOutside && outside(e)) el.close(); });
  document.body.append(el);
  el.showModal();
  return el;
}

export function ask(question, yes = t("common.yes")) {
  return new Promise((resolve) => {
    const el = dialog(question, h("div", { className: "row end" },
      button(t("common.cancel"), () => el.close()),
      button(yes, () => { resolve(true); el.close(); }, { className: "primary" })));
    el.addEventListener("close", () => resolve(false));
  });
}

export function pinPad(onpin) {
  let pin = "";
  const dots = h("div", { className: "dots", "aria-live": "polite" });
  const draw = () => {
    dots.replaceChildren(...[0, 1, 2, 3].map((i) => h("i", { className: i < pin.length ? "on" : "" })));
    dots.setAttribute("aria-label", t("pin.entered", { digits: pin.length }));
  };
  const press = (key) => {
    if (key === "\u232b") pin = pin.slice(0, -1);
    else if (pin.length < 4) pin += key;
    draw();
    if (pin.length === 4) { const done = pin; pin = ""; setTimeout(draw, 200); onpin(done); }
  };
  const el = h("div", { className: "pinpad", tabIndex: 0, onkeydown: (e) => {
    if (/^[0-9]$/.test(e.key)) press(e.key);
    if (e.key === "Backspace") press("\u232b");
  } }, dots, h("div", { className: "keys" }, ["1", "2", "3", "4", "5", "6", "7", "8", "9", "", "0", "\u232b"].map((k) =>
    k ? button(k, () => press(k), { "aria-label": k === "\u232b" ? t("common.delete") : k }) : h("span"))));
  draw();
  return el;
}

export const COLORS = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"];
export const colorPicker = (value) => h("div", { className: "colors", role: "radiogroup" }, COLORS.map((c, i) =>
  h("input", { type: "radio", name: "color", value: c, checked: c === value, "aria-label": t("colors")[i], style: { "--c": c } })));
export const freeColor = (used) => COLORS.find((c) => !used.some((u) => u.color === c)) || COLORS[used.length % COLORS.length];

// Datum: immer Ortszeit, nie toISOString (das waere UTC).
export const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
export const parseDay = (s) => new Date(s + "T00:00");
export const addDays = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
export const fmt = (d, options) => new Intl.DateTimeFormat(t("locale"), options).format(typeof d === "string" ? new Date(d) : d);
export const time = (d) => fmt(d, { hour: "2-digit", minute: "2-digit" });
export function relativeDay(s) {
  const diff = Math.round((parseDay(s) - parseDay(iso(new Date()))) / 86400000);
  if (diff === -1) return t("dates.yesterday");
  if (diff < 0) return t("dates.daysAgo", { days: -diff });
  return [t("dates.today"), t("dates.tomorrow")][diff] || fmt(parseDay(s), { weekday: "short", day: "numeric", month: "numeric" });
}
