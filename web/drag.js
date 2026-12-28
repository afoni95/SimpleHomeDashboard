// Wischen am Kiosk: Raspberry Pi OS kann Touch als Maus weitergeben, dann markiert der Browser Text statt zu scrollen.
// Echtes Touch scrollt der Browser selbst.
import { auth } from "./ui.js";

const THRESHOLD = 8; // Pixel, bis aus einem Tipp ein Wischen wird
let drag = null, moved = false;

function scroller(el) {
  for (; el; el = el.parentElement) {
    if (el.scrollHeight > el.clientHeight && /auto|scroll/.test(getComputedStyle(el).overflowY)) return el;
  }
}

if (auth.kiosk) {
  document.body.style.userSelect = "none"; // Eingabefelder bleiben markierbar
  addEventListener("pointerdown", (e) => {
    drag = null;
    moved = false;
    if (e.pointerType !== "mouse" || e.button !== 0) return;
    // Beim Anpassen verschiebt Ziehen das Widget, in Feldern setzt es den Cursor.
    if (e.target.closest(".editing .grid-stack, select, input:not([type=checkbox], [type=radio])")) return;
    const el = scroller(e.target);
    if (e.target === el && e.offsetX >= el.clientWidth) return; // Scrollleiste
    if (el) drag = { el, y: e.clientY, top: el.scrollTop };
  }, true);
  addEventListener("pointermove", (e) => {
    if (!drag) return;
    if (!(e.buttons & 1)) { drag = null; return; }
    const dy = e.clientY - drag.y;
    if (!moved && Math.abs(dy) < THRESHOLD) return;
    moved = true;
    drag.el.scrollTop = drag.top - dy;
  }, true);
  addEventListener("pointerup", () => {
    drag = null;
    setTimeout(() => { moved = false; }); // der Klick kommt noch davor
  }, true);
  // Nach dem Wischen nichts abhaken oder oeffnen.
  addEventListener("click", (e) => {
    if (moved) { e.preventDefault(); e.stopPropagation(); }
  }, true);
}
