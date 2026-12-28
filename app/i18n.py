"""Fehlermeldungen in der eingestellten Sprache, aus denselben Dateien wie die Oberflaeche."""
import json

from .db import ROOT, get_setting

DEFAULT = "german"
TEXTS = {path.stem: json.loads(path.read_text("utf-8")) for path in (ROOT / "web" / "translations").glob("*.json")}


def language() -> str:
    return get_setting("language", DEFAULT)


def t(key: str, **values) -> str:
    text = TEXTS[language()]
    for part in key.split("."):
        text = text[part]
    return text.format(**values)
