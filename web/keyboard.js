// Bildschirmtastatur fuer den Kiosk: die des Systems liegt hinter dem Vollbild-Browser.
// Erscheint, wenn ein Textfeld angetippt wird, und verschwindet, sobald jemand eine echte Tastatur benutzt.
import { auth, button, h } from "./ui.js";
import { t } from "./i18n.js";

const LETTERS = ["1234567890\u00df", "qwertzuiop\u00fc", "asdfghjkl\u00f6\u00e4", "\u21e7yxcvbnm\u232b"];
const SYMBOLS = ["1234567890", "-_/:.,;@#&", "()?!'\"+=%~", "\u20ac$*<>|^\u00b0\u232b"];
const DIGITS = ["123", "456", "789", "\u232b0"];
let shift = false, symbols = false, board = null, target = null;

function press(key) {
  if (key === "\u21e7") shift = !shift;
  else if (key === "?123" || key === "ABC") symbols = !symbols;
  else if (key === "done") {
    const form = target.closest("form.add"); // Suche und neues To-do gleich abschicken
    target.blur(); // schliesst die Tastatur; das naechste Antippen oeffnet sie wieder
    return form?.requestSubmit();
  }
  else {
    // execCommand loest input-Ereignisse aus und beachtet maxLength, auch bei type=number und password
    if (key === "\u232b") document.execCommand("delete");
    else document.execCommand("insertText", false, shift ? key.toUpperCase() : key);
    shift = false;
  }
  draw();
}

function draw() {
  const digits = target.type === "number" || target.inputMode === "numeric";
  const rows = digits ? DIGITS : symbols ? SYMBOLS : LETTERS;
  board.className = digits ? "keyboard digits" : "keyboard";
  // Die Tastatur kann das Feld verdecken, daher steht der Text auch hier.
  const value = target.type === "password" ? "\u2022".repeat(target.value.length) : target.value;
  board.replaceChildren(
    h("output", {}, value || target.placeholder || " "),
    ...rows.map((row) => h("div", {}, [...row].map((k) => button(shift && !symbols ? k.toUpperCase() : k, () => press(k))))),
    h("div", {}, !digits && button(symbols ? "ABC" : "?123", () => press(symbols ? "ABC" : "?123")),
      !digits && button(t("keyboard.space"), () => press(" "), { className: "space" }), button(t("keyboard.done"), () => press("done"), { className: "primary" })));
}

function hide() {
  board?.remove();
  board = null;
  document.body.classList.remove("typing");
}

function show(input) {
  hide();
  target = input;
  shift = symbols = false;
  // Im selben Dialog wie das Feld, denn alles ausserhalb eines modalen Dialogs ist gesperrt.
  board = h("div", { popover: "manual", onmousedown: (e) => e.preventDefault() }); // Feld behaelt den Fokus
  (input.closest("dialog") || document.body).append(board);
  document.body.classList.add("typing");
  draw();
  board.showPopover();
  input.scrollIntoView({ block: "center" });
}

// Nicht auf pointerType "touch" pruefen: Raspberry Pi OS kann Touch als Maus weitergeben.
let tapped = false;
const typable = (el) => el.matches("input:not([type=checkbox], [type=radio], [type=date], [type=time])");
if (auth.kiosk) {
  addEventListener("pointerdown", () => { tapped = true; }, true);
  addEventListener("keydown", () => { tapped = false; hide(); }, true);
  addEventListener("focusin", (e) => { if (tapped && typable(e.target)) show(e.target); else hide(); });
  addEventListener("click", (e) => { if (!board && tapped && typable(e.target)) show(e.target); }); // Feld hatte den Fokus schon
  addEventListener("focusout", (e) => { if (!e.relatedTarget) hide(); });
  addEventListener("submit", hide);
}
