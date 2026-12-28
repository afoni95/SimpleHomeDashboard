// Texte aus translations/<Sprache>.json. Schluessel sind verschachtelt, z. B. t("weather.views.day").
let texts = {};
export let language = null;

export async function setLanguage(name) {
  if (name === language) return;
  const res = await fetch(`/translations/${name}.json`);
  if (!res.ok) throw new Error(`translations/${name}.json: ${res.status}`);
  texts = await res.json();
  language = name;
  const root = document.documentElement;
  root.lang = texts.locale;
  root.style.setProperty("--text-stale", JSON.stringify(texts.status.stale)); // fuer content: in style.css
  root.style.setProperty("--text-offline", JSON.stringify(texts.status.offline));
}

// Liefert auch ganze Gruppen, z. B. fuer select(). Mit `count` waehlt t zwischen "one" und "other".
export function t(key, values = {}) {
  let text = key.split(".").reduce((node, part) => node?.[part], texts) ?? key;
  if ("count" in values) text = text[values.count === 1 ? "one" : "other"] ?? text;
  return typeof text === "string" ? text.replace(/\{(\w+)\}/g, (match, name) => values[name] ?? match) : text;
}
