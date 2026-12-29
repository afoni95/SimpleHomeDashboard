// Start, Anmeldung, Raster und Bearbeiten-Modus.
import { api, ask, attempt, auth, bold, button, dialog, field, h, iso, loadState, pinPad, saveToken, state, toast } from "./ui.js";
import { language, setLanguage, t } from "./i18n.js";
import { configure, WIDGETS } from "./widgets.js";
import { openSettings } from "./settings.js";
import { brightness } from "./display.js";
import "./keyboard.js";
import "./drag.js";

const app = document.getElementById("app");
const COLUMNS = 12, ROWS = 8;
const phone = matchMedia("(max-width: 700px)");
let grid = null, layout = [], mounted = [], editing = false, status = null, builtLanguage = null;

// --- Start ---

async function boot() {
  try { status = await api("GET", "status"); await setLanguage(status.language); } catch { return setTimeout(boot, 3000); }
  if (!status.setup_done) return welcome();
  if (!auth.token) return login();
  try { await loadState(); layout = await api("GET", "layout"); } catch (error) {
    if (error.status !== 401) return setTimeout(boot, 3000);
    auth.kiosk = null; // Token passt nicht (mehr) zu diesem Server
    return login();
  }
  if (state.settings.logout_minutes) lastInput = Number(localStorage.getItem(inputKey) ?? Date.now());
  build();
  idle();
  setInterval(tick, 1000);
}

const pinInput = (name) => h("input", { name, type: "password", inputMode: "numeric", pattern: "[0-9]{4}", maxLength: 4, required: true,
  autocomplete: "off", title: t("pin.format") });

function screen(title, text, fields, label, onsubmit) {
  app.replaceChildren(h("form", { className: "start", onsubmit: (e) => {
    e.preventDefault();
    attempt(() => onsubmit(Object.fromEntries(new FormData(e.target))));
  } }, h("div", { className: "logo" }, "\u{1f3e0}"), h("h1", {}, title), h("p", {}, text), fields, h("button", { className: "primary" }, label)));
  app.querySelector("input").focus();
}

function keepToken(token) {
  if (auth.kiosk) auth.admin = token; else saveToken(token);
}

function welcome() {
  screen(t("start.welcome"), t("start.welcomeText"), [
    field(t("start.yourName"), h("input", { name: "name", maxLength: 30, required: true, autocomplete: "off" })),
    field(t("pin.label"), pinInput("pin")),
    field(t("start.repeatPin"), pinInput("again")),
    auth.kiosk && h("p", { className: "hint" }, bold("start.phoneHint", status.lan_url)),
  ], t("start.go"), async ({ name, pin, again }) => {
    if (pin !== again) throw new Error(t("start.pinMismatch"));
    clearInterval(waiting);
    keepToken((await api("POST", "setup", { name, pin })).token);
    await boot();
    openSettings("general", leaveAdmin);
  });
  // Falls die Einrichtung am Handy passiert, zieht der Bildschirm am Pi von selbst nach.
  const waiting = setInterval(async () => {
    const now = await api("GET", "status").catch(() => null);
    if (now?.setup_done) location.reload();
  }, 3000);
}

function login() {
  screen(t("start.login"), t("start.loginText"), [
    field("Name", h("input", { name: "name", maxLength: 30, required: true, autocomplete: "username" })),
    field("PIN", pinInput("pin")),
  ], t("start.login"), async (body) => {
    saveToken((await api("POST", "login", body)).token);
    location.reload();
  });
}

// --- Raster ---

function build() {
  if (!layout.some((w) => w.type === "users")) state.kioskUserId = null;
  grid?.destroy(false);
  builtLanguage = language;
  const board = h("div", { className: phone.matches ? "stack" : "grid-stack" });
  app.replaceChildren(board, h("div", { className: "corner" }, button("\u2630", menu, { className: "icon", "aria-label": t("menu.title") })));
  mounted = [];
  grid = phone.matches ? null : GridStack.init({
    column: COLUMNS, maxRow: ROWS, minRow: ROWS, margin: 6, float: true, animate: false, staticGrid: true,
    alwaysShowResizeHandle: true, cellHeight: cellHeight(),
  }, board);
  const ordered = phone.matches ? [...layout].sort((a, b) => a.y - b.y || a.x - b.x) : layout;
  ordered.forEach((w) => place(w, board));
  applyLock();
}

const cellHeight = () => Math.floor(app.clientHeight / ROWS);

function place(widget, board = grid.el) {
  const body = h("section", { className: `widget w-${widget.type}` });
  if (!grid) {
    body.style.height = `${Math.max(2, widget.h) * 5.5}rem`;
    board.append(body);
  } else {
    const item = h("div", { className: "grid-stack-item" }, h("div", { className: "grid-stack-item-content" }, body,
      h("div", { className: "tools" },
        button("\u2699", () => configure(widget, () => entry.refresh()) || toast(t("layout.nothingToConfigure")), { className: "icon", "aria-label": t("layout.configure") }),
        button("\u{1f5d1}", () => { grid.removeWidget(item); layout = layout.filter((w) => w !== widget); mounted = mounted.filter((m) => m !== entry); },
          { className: "icon", "aria-label": t("layout.remove") }))));
    board.append(item);
    const { id, x, y, w, h: height } = widget;
    grid.makeWidget(item, { id, w, h: height, ...(x === undefined ? { autoPosition: true } : { x, y }) });
  }
  const entry = mount(body, widget);
  mounted.push(entry);
}

function mount(body, widget) {
  const type = WIDGETS[widget.type];
  let run = 0, loaded = false;
  const draw = type.create(widget.config, () => refresh());
  async function refresh() {
    const mine = ++run;
    try {
      const content = await draw();
      if (mine !== run) return; // inzwischen laeuft ein neuerer Abruf
      const focused = body.contains(document.activeElement) ? document.activeElement : null;
      const scrolled = body.querySelector(".scroll")?.scrollTop;
      body.replaceChildren(...[content].flat().filter(Boolean));
      body.querySelector(".calendar")?.fit();
      if (scrolled) body.querySelector(".scroll")?.scrollTo(0, scrolled);
      if (focused?.isConnected) focused.focus();
      loaded = true;
      body.classList.remove("stale");
    } catch (error) {
      if (mine !== run) return;
      if (loaded && error.status !== 409) return body.classList.add("stale"); // letzten Stand stehen lassen
      body.replaceChildren(h("header", {}, h("h2", {}, t(`widgets.${widget.type}`))), h("p", { className: "empty" }, error.message));
    }
  }
  refresh();
  return { refresh, body, every: type.every, type: widget.type };
}

const refreshAll = () => mounted.forEach((m) => m.refresh());
window.addEventListener("kiosk-user", () => mounted.filter((m) => m.type === "users").forEach((m) => m.refresh()));

// --- Taktgeber: Widgets auffrischen, Aenderungen anderer Geraete und neue Versionen bemerken ---

let seconds = 0, day = iso(new Date());

function tick() {
  seconds++;
  if (day !== iso(new Date())) { day = iso(new Date()); refreshAll(); }
  mounted.forEach((m) => { if (seconds % m.every === 0 && (!editing || m.every === 1)) m.refresh(); });
  if (seconds % 5 === 0) sync();
  idle();
}

async function sync() {
  let now;
  try { now = await api("GET", "status"); } catch { return document.body.classList.add("offline"); }
  const wasOffline = document.body.classList.contains("offline");
  document.body.classList.remove("offline");
  if (now.version !== status.version) return location.reload();
  if (editing || (now.revision === status.revision && !wasOffline)) return;
  try {
    await loadState();
    const fresh = await api("GET", "layout");
    status = now;
    if (language === builtLanguage && JSON.stringify(fresh) === JSON.stringify(layout)) return refreshAll();
    layout = fresh;
    build();
  } catch { /* naechster Takt versucht es wieder */ }
}

window.addEventListener("changed", () => status && mounted.length && sync());

let resizing;
window.addEventListener("resize", () => {
  clearTimeout(resizing);
  resizing = setTimeout(() => { grid?.cellHeight(cellHeight()); refreshAll(); }, 200);
});
phone.addEventListener("change", () => location.reload());

// --- Inaktivität und Kiosksperre ---

const inputKey = auth.kiosk ? "kioskInput" : "lastInput";
let lastInput = Date.now(), savedInput = 0, interacted = false;
let lock = null;
window.addEventListener("storage", (e) => {
  if (auth.kiosk) return;
  if (e.key === "token") location.reload();
  if (e.key === inputKey && Number(e.newValue) > lastInput) {
    lastInput = savedInput = Number(e.newValue);
  }
});
window.addEventListener("pageshow", () => { if (state.me) idle(); });
document.addEventListener("visibilitychange", () => { if (state.me) idle(); });

function expired() {
  const minutes = state.settings.logout_minutes;
  return minutes > 0 && Date.now() - lastInput >= minutes * 60000;
}

for (const type of ["pointermove", "pointerdown", "keydown", "wheel", "click", "input"]) {
  window.addEventListener(type, (e) => {
    if (!state.me || !e.isTrusted) return;
    // Nach Standby muss die Frist vor der ersten Eingabe geprüft werden.
    if (!lock && expired()) {
      e.stopImmediatePropagation();
      e.preventDefault();
      idle();
      return;
    }
    lastInput = Date.now();
    if (!lock && state.settings.logout_minutes && lastInput - savedInput >= 250) saveInput();
    interacted = true;
    document.body.classList.remove("idle");
    document.documentElement.style.filter = "";
  }, { capture: true });
}

function saveInput() {
  localStorage.setItem(inputKey, lastInput);
  savedInput = lastInput;
}

function logout() {
  api("POST", "logout").catch(() => {});
  localStorage.removeItem("token");
  app.inert = true;
  document.querySelectorAll("dialog").forEach((d) => d.close());
  location.reload();
}

function unlock() {
  const choose = dialog(t("menu.whoAreYou"), h("div", { className: "people" }, state.users.map((user) =>
    button(user.name, () => { choose.close(); unlockAs(user); }, { style: { "--c": user.color } }))));
}

function unlockAs(user) {
  const done = () => {
    lastInput = Date.now();
    saveInput();
    removeLock();
    // Ohne Benutzer-Widget waere die Auswahl weder sichtbar noch aenderbar.
    if (mounted.some((m) => m.type === "users")) {
      state.kioskUserId = user.id;
      window.dispatchEvent(new Event("kiosk-user"));
    }
  };
  if (!state.settings.unlock_pin) return done();
  const el = dialog(t("pin.of", { name: user.name }), pinPad((pin) => attempt(async () => {
    await api("POST", "unlock", { name: user.name, pin });
    if (!el.open || !lock) return;
    el.close();
    done();
  })), "narrow");
  el.querySelector(".pinpad").focus();
}

function removeLock() {
  lock.remove();
  lock = null;
  applyLock();
}

// Gesperrt bleibt nur das Benutzer-Widget bedienbar: Ein Tipp auf den Namen entsperrt.
function applyLock() {
  state.unlock = lock && unlockAs;
  mounted.forEach((m) => { m.body.inert = !!lock && m.type !== "users"; });
  app.querySelector(".corner").inert = !!lock;
  if (lock) lock.textContent = "🔒 " + t("menu.unlock");
}

function idle() {
  if (!lock && state.settings.logout_minutes && savedInput !== lastInput) saveInput();
  if (!auth.kiosk) {
    if (expired()) logout();
    return;
  }
  if (lock && !state.settings.logout_minutes) removeLock();
  const quiet = Date.now() - lastInput;
  const level = brightness(state.settings.display, new Date(), quiet, interacted);
  document.documentElement.style.filter = level < 100 ? `brightness(${level}%)` : "";
  document.body.classList.toggle("idle", quiet > 3000);
  const timedOut = expired();
  if (timedOut || quiet >= 5 * 60e3) {
    if (timedOut && !lock) {
      localStorage.setItem(inputKey, 0);
      lock = button("", unlock, { className: "primary unlock" });
      document.body.append(lock);
      applyLock();
    }
    if (state.kioskUserId !== null) {
      state.kioskUserId = null;
      window.dispatchEvent(new Event("kiosk-user"));
    }
    document.querySelectorAll("dialog").forEach((d) => d.close());
    if (editing) stopEditing();
    leaveAdmin();
  }
}

// --- Menue und Admin ---

function menu() {
  const user = state.me.user;
  const go = (action) => () => { el.close(); action(); };
  const el = dialog(user && !auth.admin ? t("menu.hello", { name: user.name }) : t("menu.title"), h("div", { className: "menu" },
    (auth.kiosk || user?.admin) && [
      !phone.matches && button("\u{1f9e9} " + t("menu.customize"), go(() => asAdmin(startEditing))),
      button("\u2699\ufe0f " + t("menu.settings"), go(() => asAdmin(() => openSettings("general", leaveAdmin)))),
    ],
    !auth.kiosk && button("\u{1f6aa} " + t("menu.logout"), go(logout))));
}

function asAdmin(action) {
  if (state.me.user?.admin && (!auth.kiosk || auth.admin)) return action();
  const admins = state.users.filter((u) => u.admin);
  const enter = (admin) => {
    const el = dialog(t("pin.of", { name: admin.name }), pinPad((pin) => attempt(async () => {
      auth.admin = (await api("POST", "login", { name: admin.name, pin })).token;
      await loadState();
      el.close();
      action();
    })), "narrow");
    el.querySelector(".pinpad").focus();
  };
  const chosen = admins.length === 1 ? admins[0] : admins.find((a) => a.id === state.kioskUserId);
  if (chosen) return enter(chosen);
  const el = dialog(t("menu.whoAreYou"), h("div", { className: "people" }, admins.map((a) =>
    button(a.name, () => { el.close(); enter(a); }, { style: { "--c": a.color } }))));
}

async function leaveAdmin() {
  if (!auth.admin) return;
  api("POST", "logout").catch(() => {});
  auth.admin = null;
  await loadState().catch(() => {});
}

// --- Bearbeiten-Modus ---

function startEditing() {
  editing = true;
  document.body.classList.add("editing");
  app.append(h("div", { className: "toolbar" },
    h("span", {}, t("layout.hint")),
    button("+ Widget", addWidget), button(t("common.cancel"), stopEditing), button(t("common.save"), save, { className: "primary" })));
  grid.cellHeight(cellHeight());
  grid.setStatic(false);
}

function addWidget() {
  const el = dialog(t("layout.addWidget"), h("div", { className: "menu" }, Object.entries(WIDGETS).map(([type, { size }]) =>
    button(t(`widgets.${type}`), () => {
      el.close();
      const [w, height] = [size, [3, 2], [2, 2], [2, 1], [1, 1]].find(([w, height]) => grid.willItFit({ w, h: height, autoPosition: true })) || [];
      if (!w) return toast(t("layout.noSpace"));
      const widget = { id: Math.random().toString(36).slice(2, 10), type, w, h: height, config: {} };
      layout = [...layout, widget];
      place(widget);
    }))));
}

async function save() {
  const at = new Map(grid.engine.nodes.map((n) => [n.id, n]));
  const next = layout.map(({ id, type, config }) => { const { x, y, w, h } = at.get(id); return { id, type, x, y, w: w || 1, h: h || 1, config }; });
  if (await attempt(() => api("PUT", "layout", next))) stopEditing();
}

async function stopEditing() {
  editing = false;
  document.body.classList.remove("editing");
  await attempt(async () => { layout = await api("GET", "layout"); });
  build();
  leaveAdmin();
}

boot();
