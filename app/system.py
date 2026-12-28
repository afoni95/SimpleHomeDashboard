"""Version, Update ueber git, Zertifikat fuer den Internet-Port."""
import hashlib
import os
import socket
import ssl
import subprocess
import threading

from fastapi import HTTPException

from .db import DATA, ROOT
from .i18n import t

LAN_PORT = int(os.environ.get("HOMEDASHBOARD_PORT", 8080))
REMOTE_PORT = int(os.environ.get("HOMEDASHBOARD_REMOTE_PORT", 8443))
CERT, KEY = DATA / "cert.pem", DATA / "key.pem"

_update = {"state": "idle", "log": ""}
_update_lock = threading.Lock()


def git(*args, timeout=60) -> str:
    # Ohne Terminal-Abfrage: ein fehlender Zugriff soll scheitern, nicht haengen.
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    return subprocess.run(
        ["git", "-C", str(ROOT), *args], capture_output=True, text=True, encoding="utf-8", timeout=timeout, check=True, env=env
    ).stdout.strip()


def _version() -> str:
    try:
        return git("log", "-1", "--format=%cd (%h)", "--date=format:%d.%m.%Y")
    except (OSError, subprocess.SubprocessError):
        return ""


VERSION = _version()


def lan_url() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))  # sendet nichts, liefert nur die eigene Heimnetz-Adresse
            ip = s.getsockname()[0]
        except OSError:
            ip = "127.0.0.1"
    return f"http://{ip}:{LAN_PORT}"


def ensure_certificate() -> bool:
    if CERT.exists() and KEY.exists():
        return True
    try:
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
             "-days", "3650", "-subj", "/CN=homedashboard", "-addext", "subjectAltName=DNS:homedashboard",
             "-keyout", str(KEY), "-out", str(CERT)],
            check=True, capture_output=True, timeout=60,
        )  # fmt: skip
        return True
    except (OSError, subprocess.SubprocessError) as error:
        print(f"Kein Zertifikat, Fernzugriff bleibt aus: {error}")
        return False


def fingerprint() -> str | None:
    """SHA-256 des Zertifikats. Die Companion-App prueft ihn, weil das Zertifikat selbst signiert ist."""
    try:
        der = ssl.PEM_cert_to_DER_cert(CERT.read_text())
    except (OSError, ValueError):
        return None
    return hashlib.sha256(der).digest().hex(":").upper()


def info() -> dict:
    return {
        "version": VERSION,
        "lan_url": lan_url(),
        "remote_port": REMOTE_PORT,
        "fingerprint": fingerprint(),
        "update": _update,
    }


def check_update() -> dict:
    try:
        git("fetch", "--quiet")
        changes = git("log", "--format=%s", "HEAD..@{u}")
    except (OSError, subprocess.SubprocessError):
        raise HTTPException(502, t("errors.system.github"))
    return {"changes": changes.splitlines()}


def start_update():
    if not _update_lock.acquire(blocking=False):
        raise HTTPException(409, t("errors.system.updateRunning"))
    _update.update(state="running", log="")
    threading.Thread(target=_run_update, daemon=True).start()


def _run_update():
    """Bei Erfolg beendet update.sh am Ende diesen Prozess, und systemd startet die neue Version."""
    try:
        done = subprocess.run(
            ["bash", str(ROOT / "update.sh")], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", timeout=1200, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )  # fmt: skip
        _update.update(state="idle" if done.returncode == 0 else "failed", log=done.stdout[-3000:])
    except (OSError, subprocess.SubprocessError) as error:
        _update.update(state="failed", log=str(error))
    finally:
        _update_lock.release()


def exit_kiosk():
    (DATA / "kiosk-stop").touch()
    try:
        subprocess.run(["pkill", "-f", f"user-data-dir={DATA}/chromium"], timeout=10)
    except OSError:
        raise HTTPException(501, t("errors.system.piOnly"))
