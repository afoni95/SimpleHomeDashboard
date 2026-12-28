// Lokale Uhrzeit am Kiosk. Auch Zeiträume über Mitternacht berücksichtigen.
export function brightness(display, now, quiet, interacted) {
  const { scheduled, start, end, idle, minutes, idle_brightness } = display;
  const clock = [now.getHours(), now.getMinutes()].map((n) => String(n).padStart(2, "0")).join(":");
  const inside = start < end ? start <= clock && clock < end : clock >= start || clock < end;
  const night = scheduled && inside && (!interacted || quiet >= 60000);
  const inactive = idle && quiet >= minutes * 60000;
  return Math.min(night ? display.brightness : 100, inactive ? idle_brightness : 100);
}
