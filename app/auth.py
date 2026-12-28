"""PINs, Sitzungen, Kiosk-Token und API-Key.

Wer darf was:
  Kiosk-Token  -> Anzeige am Pi: lesen, To-dos und Aufgaben abhaken (nur im Heimnetz-Port)
  Name + PIN   -> Sitzung; Admins duerfen zusaetzlich konfigurieren
  API-Key      -> zusaetzlich Pflicht fuer jede Anfrage ueber den Internet-Port
"""
import hashlib
import hmac
import os
import secrets
import threading
import time

from fastapi import Depends, HTTPException, Request

from .db import DATA, db, get_setting
from .i18n import t

SESSION_SECONDS = 90 * 24 * 3600
FREE_TRIES = 5
MAX_LOCK = 3600

# ponytail: Sperrzaehler nur im Speicher, ein Neustart setzt ihn zurueck. In die DB, falls das je ein Problem wird.
_fails: dict[int, tuple[int, float]] = {}
_login_lock = threading.Lock()


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def hash_pin(pin: str, salt: bytes) -> bytes:
    return hashlib.scrypt(pin.encode(), salt=salt, n=2**14, r=8, p=1)


def new_pin(pin: str) -> tuple[bytes, bytes]:
    salt = os.urandom(16)
    return salt, hash_pin(pin, salt)


def set_pin(con, user_id: int, pin: str, keep_token: str = ""):
    """Neue PIN: hebt eine Sperre auf und meldet alle Geraete der Person ab, ausser `keep_token`."""
    con.execute("UPDATE users SET pin_salt = ?, pin_hash = ? WHERE id = ?", (*new_pin(pin), user_id))
    con.execute("DELETE FROM sessions WHERE user_id = ? AND token_hash != ?", (user_id, sha256(keep_token)))
    _fails.pop(user_id, None)


def kiosk_token() -> str:
    """Liegt nur lokal auf dem Pi; kiosk.sh gibt ihn dem Browser mit."""
    path = DATA / "kiosk-token"
    if not path.exists():
        path.write_text(secrets.token_urlsafe(32))
    return path.read_text().strip()


def create_session(con, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    con.execute("DELETE FROM sessions WHERE expires < ?", (time.time(),))
    con.execute("INSERT INTO sessions VALUES (?, ?, ?)", (sha256(token), user_id, time.time() + SESSION_SECONDS))
    return token


def login(name: str, pin: str, *, issue_session: bool = True) -> tuple[str | None, dict]:
    # Das Lock verhindert, dass parallele Anfragen die Sperre umgehen.
    with _login_lock, db() as con:
        user = con.execute("SELECT * FROM users WHERE name = ?", (name.strip(),)).fetchone()
        key = user["id"] if user else 0
        count, locked_until = _fails.get(key, (0, 0.0))
        wait = locked_until - time.monotonic()
        if wait > 0:
            raise HTTPException(429, t("errors.access.tooManyTries", minutes=int(wait // 60) + 1))
        # Auch bei unbekanntem Namen rechnen, sonst verraet die Antwortzeit gueltige Namen.
        hashed = hash_pin(pin, user["pin_salt"] if user else b"0" * 16)
        if not user or not hmac.compare_digest(hashed, user["pin_hash"]):
            count += 1
            lock = min(60 * 2 ** (count - FREE_TRIES), MAX_LOCK) if count >= FREE_TRIES else 0
            _fails[key] = (count, time.monotonic() + lock)
            raise HTTPException(401, t("errors.access.wrongLogin"))
        _fails.pop(key, None)
        token = create_session(con, user["id"]) if issue_session else None
        return token, public_user(user)


def public_user(row) -> dict:
    return {"id": row["id"], "name": row["name"], "color": row["color"], "admin": bool(row["admin"])}


def api_key_ok(key: str) -> bool:
    stored = get_setting("api_key_hash")
    return bool(stored) and hmac.compare_digest(sha256(key), stored)


def bearer(request: Request) -> str:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    return token if scheme.lower() == "bearer" else ""


def viewer(request: Request) -> dict | None:
    """Angemeldete Person, oder None fuer die Kiosk-Anzeige. Sonst 401."""
    token = bearer(request)
    if token:
        if not request.scope.get("remote") and hmac.compare_digest(token.encode(), kiosk_token().encode()):
            return None
        with db() as con:
            row = con.execute(
                "SELECT users.* FROM sessions JOIN users ON users.id = user_id WHERE token_hash = ? AND expires > ?",
                (sha256(token), time.time()),
            ).fetchone()
        if row:
            return public_user(row)
    raise HTTPException(401, t("errors.access.loginRequired"))


def admin(user: dict | None = Depends(viewer)) -> dict:
    if not user or not user["admin"]:
        raise HTTPException(403, t("errors.access.adminRequired"))
    return user
