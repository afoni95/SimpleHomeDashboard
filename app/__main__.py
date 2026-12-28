"""Startet das Dashboard: Heimnetz-Port (HTTP) und Internet-Port (HTTPS + API-Key)."""
import asyncio
import os
import re
import socket
import sys

import uvicorn
from uvicorn.protocols.http.h11_impl import H11Protocol

os.umask(0o077)  # Datenbank, Schluessel und Token nur fuer den eigenen Benutzer lesbar

from . import api, auth, db, system  # noqa: E402

# proxy_headers aus: sonst koennten Clients ueber X-Forwarded-For eine Heimnetz-Adresse vortaeuschen.
COMMON = {"host": "0.0.0.0", "log_level": "warning", "proxy_headers": False, "timeout_graceful_shutdown": 3}




class LimitedSocket(socket.socket):
    """Hoechstens 100 offene Verbindungen aus dem Internet, sonst gehen auch dem Heimnetz-Port die Dateihandles aus."""

    open_connections = ()

    def accept(self):
        connection, address = super().accept()
        self.open_connections = [c for c in self.open_connections if c.fileno() != -1]
        if len(self.open_connections) >= 100:
            connection.close()
            raise BlockingIOError  # fuer asyncio: gerade keine neue Verbindung
        self.open_connections.append(connection)
        return connection, address


class ImpatientProtocol(H11Protocol):
    """Trennt, wer nach 10 Sekunden noch keine Anfrage geschickt hat. uvicorn wartet sonst ewig."""

    def connection_made(self, transport):
        super().connection_made(transport)
        self.loop.call_later(10, lambda: self.cycle is None and transport.abort())


async def main():
    running = [uvicorn.Server(uvicorn.Config(api.app, port=system.LAN_PORT, **COMMON)).serve()]
    if system.ensure_certificate():
        listener = LimitedSocket(socket.AF_INET, socket.SOCK_STREAM)
        if os.name == "posix":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("0.0.0.0", system.REMOTE_PORT))
        config = uvicorn.Config(
            api.remote_app, http=ImpatientProtocol, ssl_certfile=system.CERT, ssl_keyfile=system.KEY, **COMMON
        )
        running.append(uvicorn.Server(config).serve(sockets=[listener]))
    print(f"HomeDashboard {system.VERSION}: {system.lan_url()}", flush=True)
    await asyncio.gather(*running)


db.init()
if sys.argv[1:] == ["--check"]:  # von update.sh benutzt: Code laedt und Datenbank laesst sich migrieren
    print("ok")
elif len(sys.argv) == 4 and sys.argv[1] == "--pin" and re.fullmatch("[0-9]{4}", sys.argv[3]):  # PIN vergessen
    with db.db() as con:
        user = con.execute("SELECT id FROM users WHERE name = ?", (sys.argv[2],)).fetchone()
        if user:
            auth.set_pin(con, user["id"], sys.argv[3])
    print("PIN geaendert." if user else "Diese Person gibt es nicht.")
elif sys.argv[1:]:
    sys.exit("Aufruf: python -m app [--check | --pin NAME 1234]")
else:
    auth.kiosk_token()
    asyncio.run(main())
