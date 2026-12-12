"""Station: ein zweiter Laptop (oder das iPad im Reiter „Feld“) bekommt die volle Oberfläche vom MacBook.

Wie eine Session an einem großen Pult: dieselbe Show, derselbe Programmer, dieselben Executoren. Erreichbar über
den Netz-Server (derselbe Port wie das iPad) unter /station/. Dahinter läuft dieselbe Oberfläche wie am MacBook,
Anfrage für Anfrage an das Hauptprogramm weitergereicht.

Sicherheit:
    Hinein kommen nur gekoppelte Lichtpult-Geräte (Rolle „Lichtpult“ oder „Zweiter Laptop“). Sie melden sich mit
    ihrem Kopplungs-Schlüssel an und bekommen ein Cookie (HttpOnly, SameSite=Strict, nur für /station). Wird das
    Gerät am MacBook entfernt, ist es sofort draußen. Handys der anderen Plätze (Ton, Monitor, Funk) kommen nie hinein.
    Was das MacBook selbst betrifft, geht nur am MacBook: Programm beenden, Update, Sicherung, Geräte koppeln und
    der Claude-Schlüssel.
"""
from __future__ import annotations

import json
from http.cookies import CookieError, SimpleCookie
from typing import Optional

from . import daten
from .kopplung import platz_von

PRAEFIX = "/station"
COOKIE = "station"
COOKIE_MAX_S = 400 * 24 * 3600
ANMELDE_SEITE = daten.PROJEKT / "web" / "station.html"
ANMELDEN_MAX_BYTES = 4096
# Nur direkt am MacBook (Pfad gleich oder darunter)
NUR_AM_MAC = ("/api/beenden", "/api/update", "/api/sicherung", "/api/netz", "/api/fernbedienung",
              "/api/ki/schluessel", "/api/checkliste/oeffnen", "/api/patchplan/oeffnen")
SEITEN = ("", "/", "/index.html")


def darf_station(geraet: Optional[dict]) -> bool:
    return bool(geraet) and platz_von(geraet.get("rolle")) == "licht"


def nur_am_mac(pfad: str) -> bool:
    return any(pfad == p or pfad.startswith(p + "/") for p in NUR_AM_MAC)


def _rest(scope) -> str:
    """Der Pfad hinter /station (je nach Starlette-Version steht /station noch im Pfad oder schon nicht mehr)."""
    pfad, wurzel = scope.get("path", ""), scope.get("root_path", "")
    if wurzel and pfad.startswith(wurzel):
        pfad = pfad[len(wurzel):]
    return pfad or "/"


def _cookie(scope) -> str:
    for name, wert in scope.get("headers", []):
        if name == b"cookie":
            try:
                kekse = SimpleCookie(wert.decode("latin-1"))
            except CookieError:
                return ""
            if COOKIE in kekse:
                return kekse[COOKIE].value
    return ""


async def _senden(send, status: int, inhalt: bytes, art: str, kopf: Optional[list] = None) -> None:
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", art.encode()), (b"content-length", str(len(inhalt)).encode()),
                            *(kopf or [])]})
    await send({"type": "http.response.body", "body": inhalt})


async def _json(send, status: int, wert: dict, kopf: Optional[list] = None) -> None:
    await _senden(send, status, json.dumps(wert, ensure_ascii=False).encode("utf-8"),
                  "application/json; charset=utf-8", kopf)


async def _koerper(receive, grenze: int) -> Optional[bytes]:
    teile, laenge = [], 0
    while True:
        nachricht = await receive()
        if nachricht["type"] == "http.disconnect":
            return None
        teil = nachricht.get("body", b"")
        laenge += len(teil)
        if laenge > grenze:
            return None
        teile.append(teil)
        if not nachricht.get("more_body"):
            return b"".join(teile)


class StationTor:
    """ASGI-App unter /station: prüft das Cookie und reicht alles an die Oberfläche des Hauptprogramms weiter."""

    def __init__(self, fern):
        self.fern = fern

    def _adresse(self, scope) -> Optional[str]:
        client = scope.get("client")
        return client[0] if client else None

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return
        pfad = _rest(scope)
        if scope["type"] == "http" and scope["method"] == "POST" and pfad in ("/anmelden", "/abmelden"):
            return await (self._anmelden(scope, receive, send) if pfad == "/anmelden" else self._abmelden(send))
        token = _cookie(scope)
        geraet = self.fern.kopplung.pruefen(token, self._adresse(scope)) if token else None
        if not darf_station(geraet):
            if scope["type"] == "websocket":
                return await send({"type": "websocket.close", "code": 4401})
            if scope["method"] == "GET" and pfad in SEITEN:
                return await _senden(send, 200, ANMELDE_SEITE.read_bytes(), "text/html; charset=utf-8")
            return await _json(send, 401, {"fehler": "Nicht angemeldet: Seite neu laden und koppeln."})
        if nur_am_mac(pfad):
            if scope["type"] == "websocket":
                return await send({"type": "websocket.close", "code": 4403})
            return await _json(send, 403, {"fehler": "Das geht nur direkt am MacBook."})
        app = self.fern.station_app
        if app is None:
            if scope["type"] == "websocket":
                return await send({"type": "websocket.close", "code": 1013})
            return await _json(send, 503, {"fehler": "Die Oberfläche startet noch. Gleich noch einmal versuchen."})
        await app(dict(scope, path=pfad, raw_path=pfad.encode("utf-8"), root_path=""), receive, send)

    async def _anmelden(self, scope, receive, send):
        roh = await _koerper(receive, ANMELDEN_MAX_BYTES)
        try:
            token = str(json.loads(roh or b"{}").get("token") or "")
        except (ValueError, AttributeError):
            token = ""
        geraet = self.fern.kopplung.pruefen(token, self._adresse(scope)) if token else None
        if not geraet:
            return await _json(send, 401, {"fehler": "Dieses Gerät ist am MacBook nicht gekoppelt."})
        if not darf_station(geraet):
            return await _json(send, 403, {"fehler": "Dieses Gerät ist für einen anderen Platz gekoppelt (nicht Licht)."})
        keks = f"{COOKIE}={token}; Path={PRAEFIX}; HttpOnly; SameSite=Strict; Max-Age={COOKIE_MAX_S}"
        self.fern.show.rueckblick.ereignis("fernbedienung", handy=f"{geraet.get('name', 'Station')} als Station")
        await _json(send, 200, {"ok": True, "name": geraet.get("name", "")}, [(b"set-cookie", keks.encode("latin-1"))])

    @staticmethod
    async def _abmelden(send):
        keks = f"{COOKIE}=; Path={PRAEFIX}; HttpOnly; SameSite=Strict; Max-Age=0"
        await _json(send, 200, {"ok": True}, [(b"set-cookie", keks.encode("latin-1"))])
