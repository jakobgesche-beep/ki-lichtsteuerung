"""X32 übers Netzwerk – nur lesen: Namen, an/stumm, Fader und Pegel der 32 Kanäle.

Das Programm schickt dem X32 nur Fragen (OSC über UDP, Port 10023) und ändert dort nie etwas.

    Funk-Platz   Sieht live, welche Funkmikros offen sind (Kanal an, Fader oben) und ob Signal kommt,
                 daneben die Person aus dem Ablauf („Funk 1 = Max“).
    Licht        Ist ein Rednerpult-Kanal offen, steht oben „Rednerpult offen“ – nur als Hinweis, das Licht
                 macht der Mensch (früher war hier ein automatisches Rede-Licht geplant).
    Einrichten   Setup → X32: IP-Adresse (oder „X32 suchen“), dann pro Kanal: Funk, Rednerpult oder Band.

Wie das Mithören geht: Alle 8 s „/xremote“ (dann schickt das X32 jede Änderung am Pult von selbst) und „/meters/0“
(dann kommen 10 s lang 20-mal pro Sekunde die Pegel: 70 Werte, die ersten 32 sind die Eingangskanäle).
Zusätzlich fragt es alle 2 s die eingeteilten Kanäle ab (an/stumm, Fader) und alle 10 s die Namen aller 32 Kanäle.

macOS (ab 15): Die App braucht die Freigabe „Lokales Netzwerk“. Ohne sie gehen Pakete still verloren; erkennbar ist
die Sperre nur daran, dass ein Multicast (224.0.0.251) mit „No route to host“ scheitert. Dann sagt die Setup-Seite,
wo man es einschaltet. (Programme aus dem Terminal sind immer erlaubt.)
"""
from __future__ import annotations

import errno
import ipaddress
import logging
import math
import socket
import struct
import sys
import threading
import time
from typing import Optional

from . import daten

PORT = 10023
KANAELE = 32
XREMOTE_ALLE_S = 8.0           # /xremote und /meters gelten 10 s
ABFRAGEN_ALLE_S = 2.0
NAMEN_ALLE_S = 10.0
WEG_NACH_S = 6.0               # so lange nichts vom X32: nicht verbunden
OFFEN_FADER = 0.25             # Fader-Wert des X32 (0 bis 1): 0,25 sind -30 dB
SIGNAL_DB = -50.0              # Pegel darüber (dBFS, vor dem Fader): Da kommt etwas an
PEGEL_ALT_S = 1.0              # Pegel älter als das: zählt nicht mehr
ROLLEN = {"funk": "Funk", "rednerpult": "Rednerpult", "band": "Band"}
SPERRE_TEXT = ("macOS lässt die Lichtsteuerung nicht ins lokale Netzwerk: Systemeinstellungen → Datenschutz & "
               "Sicherheit → Lokales Netzwerk → „Lichtsteuerung“ einschalten, dann die Lichtsteuerung neu starten.")


# --- OSC (nur das, was das X32 braucht) ------------------------------------------------

def _text(wert: str) -> bytes:
    roh = wert.encode("ascii", "replace") + b"\x00"
    return roh + b"\x00" * (-len(roh) % 4)


def osc_nachricht(adresse: str, *argumente) -> bytes:
    typen, inhalt = ",", b""
    for wert in argumente:
        if isinstance(wert, bool) or isinstance(wert, int):
            typen, inhalt = typen + "i", inhalt + struct.pack(">i", int(wert))
        elif isinstance(wert, float):
            typen, inhalt = typen + "f", inhalt + struct.pack(">f", wert)
        elif isinstance(wert, bytes):
            typen, inhalt = typen + "b", inhalt + struct.pack(">i", len(wert)) + wert + b"\x00" * (-len(wert) % 4)
        else:
            typen, inhalt = typen + "s", inhalt + _text(str(wert))
    return _text(adresse) + _text(typen) + inhalt


def _text_lesen(roh: bytes, stelle: int) -> tuple:
    ende = roh.index(b"\x00", stelle)
    return roh[stelle:ende].decode("utf-8", "replace"), ende + 1 + (-(ende + 1) % 4)


def osc_lesen(roh: bytes) -> tuple:
    """(Adresse, [Werte]). Blobs kommen als bytes. Kaputte Pakete geben ("", [])."""
    try:
        adresse, stelle = _text_lesen(roh, 0)
        if stelle >= len(roh):
            return adresse, []
        typen, stelle = _text_lesen(roh, stelle)
        werte = []
        for typ in typen[1:]:
            if typ == "i":
                werte.append(struct.unpack(">i", roh[stelle:stelle + 4])[0])
                stelle += 4
            elif typ == "f":
                werte.append(struct.unpack(">f", roh[stelle:stelle + 4])[0])
                stelle += 4
            elif typ == "s":
                wert, stelle = _text_lesen(roh, stelle)
                werte.append(wert)
            elif typ == "b":
                laenge = struct.unpack(">i", roh[stelle:stelle + 4])[0]
                if laenge < 0 or stelle + 4 + laenge > len(roh):
                    return "", []
                werte.append(roh[stelle + 4:stelle + 4 + laenge])
                stelle += 4 + laenge + (-laenge % 4)
            else:
                break
        return adresse, werte
    except (ValueError, struct.error, IndexError):
        return "", []


def meter_lesen(blob: bytes) -> list:
    """Inhalt eines /meters-Blobs: <Anzahl int32 little-endian><float32 little-endian> … (linear, 1,0 = 0 dBFS)."""
    if len(blob) < 4:
        return []
    anzahl = max(0, min(struct.unpack("<i", blob[:4])[0], (len(blob) - 4) // 4))
    return list(struct.unpack(f"<{anzahl}f", blob[4:4 + anzahl * 4]))


def meter_blob(werte: list) -> bytes:
    """Für Tests und die Attrappe: so schickt das X32 die Pegel."""
    return struct.pack("<i", len(werte)) + struct.pack(f"<{len(werte)}f", *werte)


def fader_db(f: float) -> float:
    """X32-Fader (0 bis 1) in dB: 0,75 = 0 dB, 0,5 = -10 dB, 0,25 = -30 dB, 0 = aus (-inf → -90)."""
    f = min(1.0, max(0.0, float(f)))
    if f >= 0.5:
        return f * 40 - 30
    if f >= 0.25:
        return f * 80 - 50
    if f >= 0.0625:
        return f * 160 - 70
    return f * 480 - 90 if f > 0 else -90.0


def linear_db(wert: float) -> float:
    return 20 * math.log10(wert) if wert > 1e-6 else -120.0


def _kanaele(liste) -> list:
    ergebnis = []
    for wert in liste or []:
        try:
            nummer = int(wert)
        except (TypeError, ValueError):
            continue
        if 1 <= nummer <= KANAELE and nummer not in ergebnis:
            ergebnis.append(nummer)
    return sorted(ergebnis)


def lokales_netz_gesperrt() -> bool:
    """macOS-Sperre „Lokales Netzwerk“? Einzelne UDP-Pakete verschwinden dann still; nur ein Multicast scheitert."""
    if sys.platform != "darwin":
        return False
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.sendto(b"\x00", ("224.0.0.251", 5353))
        return False
    except OSError as fehler:
        return fehler.errno in (errno.EHOSTUNREACH, errno.ENETUNREACH)
    finally:
        s.close()


class X32Netz:
    def __init__(self, pfad, port: int = PORT, uhr=time.monotonic):
        self.pfad = pfad
        self.port = port
        self.uhr = uhr
        roh = daten.lese_json_sicher(pfad, {}) or {}
        self.ip = str(roh.get("ip") or "").strip()
        self.rollen = {r: _kanaele(roh.get(f"{r}_kanaele")) for r in ROLLEN}
        self._rest = {k: v for k, v in roh.items() if k.endswith("_kanaele") and k[:-8] not in ROLLEN}   # zum Beispiel zuspieler
        self.kanaele: dict = {}            # Nummer -> {"an", "fader", "name"}
        self.pegel: list = []              # lineare Pegel der 32 Eingänge (vor dem Fader)
        self.pegel_zeit = -99.0
        self.zuletzt = -99.0               # wann zuletzt etwas vom X32 kam
        self.info: dict = {}               # Name, Modell, Firmware aus /xinfo
        self.fehler: Optional[str] = None
        self.gesperrt = False
        self.gefunden: list = []
        self._socket: Optional[socket.socket] = None
        self._sperre = threading.Lock()
        self._stopp = threading.Event()
        self._faden: Optional[threading.Thread] = None
        self._naechste = {"xremote": 0.0, "abfrage": 0.0, "namen": 0.0}
        self._war_verbunden = False
        self._gestartet = -99.0
        self._sperre_geprueft = False

    # --- Einstellungen ----------------------------------------------------------

    def einstellen(self, ip: Optional[str] = None, rollen: Optional[dict] = None) -> None:
        if ip is not None:
            ip = str(ip).strip()
            if ip:
                try:
                    ipaddress.IPv4Address(ip)                # genau vier Zahlen (inet_aton nähme auch „192.168.1“)
                except ValueError:
                    raise ValueError("Die IP-Adresse sieht nicht richtig aus (zum Beispiel 192.168.1.20).") from None
            if ip != self.ip:
                with self._sperre:
                    self.ip, self.kanaele, self.pegel, self.zuletzt, self.info = ip, {}, [], -99.0, {}
                    self._gestartet, self._sperre_geprueft, self._war_verbunden = self.uhr(), False, False
        if rollen is not None:
            if not isinstance(rollen, dict):
                raise ValueError("Kanäle: erwartet {\"funk\": [1, 2], …}.")
            neu = {r: _kanaele(rollen.get(r, self.rollen[r])) for r in ROLLEN}
            doppelt = set(neu["funk"]) & set(neu["rednerpult"]) | set(neu["funk"]) & set(neu["band"]) | set(neu["rednerpult"]) & set(neu["band"])
            if doppelt:
                raise ValueError(f"Kanal {min(doppelt)} kann nur eine Aufgabe haben.")
            self.rollen = neu
        daten.schreibe_json(self.pfad, {
            "_hinweis": "X32 übers Netzwerk: Das Programm liest nur mit (OSC) und ändert am Mischpult nie etwas. Kanäle 1 bis 32.",
            "platzhalter": False, "ip": self.ip, **{f"{r}_kanaele": k for r, k in self.rollen.items()}, **self._rest})
        self._naechste = {k: 0.0 for k in self._naechste}
        logging.info("X32: Einstellungen gespeichert (IP %s, Funk %s, Rednerpult %s, Band %s)", self.ip or "keine",
                     self.rollen["funk"], self.rollen["rednerpult"], self.rollen["band"])

    # --- Netzwerk (eigener Faden) ---------------------------------------------------

    def starten(self) -> None:
        if self._faden is not None and self._faden.is_alive():
            return
        self._stopp.clear()
        self._gestartet, self._sperre_geprueft = self.uhr(), False
        self._faden = threading.Thread(target=self._schleife, name="X32", daemon=True)
        self._faden.start()

    def stoppen(self) -> None:
        self._stopp.set()
        if self._socket is not None:
            try:
                self._socket.close()
            except OSError:
                pass

    def _senden(self, nachricht: bytes, ziel: Optional[tuple] = None) -> None:
        if self._socket is None:
            return
        try:
            self._socket.sendto(nachricht, ziel or (self.ip, self.port))
        except OSError as fehler:
            self.fehler = f"Senden ans X32 ging nicht: {fehler.strerror or fehler}"

    def _fragen(self, jetzt: float) -> None:
        if jetzt >= self._naechste["xremote"]:
            self._naechste["xremote"] = jetzt + XREMOTE_ALLE_S
            self._senden(osc_nachricht("/xremote"))
            self._senden(osc_nachricht("/meters", "/meters/0"))
            self._senden(osc_nachricht("/xinfo"))
        if jetzt >= self._naechste["abfrage"]:
            self._naechste["abfrage"] = jetzt + ABFRAGEN_ALLE_S
            for nummer in sorted(set(sum(self.rollen.values(), []))):
                for teil in ("mix/on", "mix/fader"):
                    self._senden(osc_nachricht(f"/ch/{nummer:02d}/{teil}"))
        if jetzt >= self._naechste["namen"]:
            self._naechste["namen"] = jetzt + NAMEN_ALLE_S
            for nummer in range(1, KANAELE + 1):
                self._senden(osc_nachricht(f"/ch/{nummer:02d}/config/name"))

    def _schleife(self) -> None:
        try:
            self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._socket.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            self._socket.bind(("0.0.0.0", 0))
            self._socket.settimeout(0.2)
        except OSError as fehler:
            self.fehler = f"Netzwerk lässt sich nicht öffnen: {fehler}"
            return
        while not self._stopp.is_set():
            jetzt = self.uhr()
            if self.ip:
                self._fragen(jetzt)
                self._verbindung_pruefen(jetzt)
            try:
                roh, absender = self._socket.recvfrom(8192)
            except socket.timeout:
                continue
            except OSError:
                if self._stopp.is_set():
                    return
                time.sleep(0.2)
                continue
            self.empfangen(roh, absender)

    def _verbindung_pruefen(self, jetzt: float) -> None:
        """Ins Logbuch, wenn das X32 kommt oder geht; bei „weg“ einmal nachsehen, ob macOS das Netz sperrt."""
        da = self.verbunden
        if not da and not self._war_verbunden and not self._sperre_geprueft and jetzt - self._gestartet > WEG_NACH_S:
            self._sperre_geprueft = True                     # hat seit dem Start nie geantwortet: einmal nachsehen
            self.gesperrt = lokales_netz_gesperrt()
            logging.warning("X32: %s antwortet nicht%s", self.ip, " (macOS sperrt das lokale Netzwerk)" if self.gesperrt else "")
        if da != self._war_verbunden:
            self._war_verbunden = da
            if da:
                self.gesperrt = False
                logging.info("X32: verbunden mit %s (%s)", self.ip, self.info.get("name") or "Name unbekannt")
            else:
                self.gesperrt = lokales_netz_gesperrt()
                logging.warning("X32: %s antwortet nicht mehr%s", self.ip, " (macOS sperrt das lokale Netzwerk)" if self.gesperrt else "")

    def empfangen(self, roh: bytes, absender: tuple) -> None:
        adresse, werte = osc_lesen(roh)
        if adresse == "/xinfo" and len(werte) >= 3:
            eintrag = {"ip": str(werte[0]), "name": str(werte[1]), "modell": str(werte[2]),
                       "firmware": str(werte[3]) if len(werte) > 3 else ""}
            if eintrag["ip"] not in [g["ip"] for g in self.gefunden]:
                self.gefunden.append(eintrag)
            if absender[0] == self.ip:
                self.info = eintrag
                self.zuletzt, self.fehler = self.uhr(), None
            return
        if not self.ip or absender[0] != self.ip:
            return                                           # nur das eingestellte X32 zählt
        jetzt = self.uhr()
        self.zuletzt, self.fehler = jetzt, None
        if adresse == "/meters/0" and werte and isinstance(werte[0], bytes):
            pegel = meter_lesen(werte[0])
            if len(pegel) >= KANAELE:
                self.pegel, self.pegel_zeit = pegel[:KANAELE], jetzt
            return
        teile = adresse.split("/")
        if len(teile) >= 4 and teile[1] == "ch" and teile[2].isdigit() and werte and 1 <= int(teile[2]) <= KANAELE:
            with self._sperre:
                kanal = self.kanaele.setdefault(int(teile[2]), {"an": None, "fader": None, "name": ""})
                feld = "/".join(teile[3:])
                if feld == "mix/on":
                    kanal["an"] = bool(werte[0])
                elif feld == "mix/fader" and isinstance(werte[0], (int, float)):
                    kanal["fader"] = float(werte[0])
                elif feld == "config/name":
                    kanal["name"] = str(werte[0]).strip()

    def suchen(self, warten_s: float = 1.0) -> list:
        """X32 im Netz suchen: „/xinfo“ an alle, die Antworten sammeln. Danach weiß man auch, ob macOS sperrt."""
        self.gefunden = []
        self.starten()
        ende = time.monotonic() + 1.0
        while self._socket is None and time.monotonic() < ende:
            time.sleep(0.02)
        self._senden(osc_nachricht("/xinfo"), ("255.255.255.255", self.port))
        if self.ip:
            self._senden(osc_nachricht("/xinfo"))
        time.sleep(warten_s)
        if not self.gefunden:
            self.gesperrt = lokales_netz_gesperrt()
        return list(self.gefunden)

    # --- Abfragen (für Mac, Funk-Platz, Hinweis) -----------------------------------------------

    @property
    def verbunden(self) -> bool:
        return bool(self.ip) and self.uhr() - self.zuletzt < WEG_NACH_S

    def kanal(self, nummer: int) -> dict:
        k = self.kanaele.get(nummer, {})
        frisch = self.uhr() - self.pegel_zeit < PEGEL_ALT_S
        pegel = linear_db(self.pegel[nummer - 1]) if frisch and len(self.pegel) >= nummer else None
        fader = k.get("fader")
        an = k.get("an")
        return {"nummer": nummer, "name": k.get("name") or f"Kanal {nummer}", "an": an,
                "fader": None if fader is None else round(fader, 3),
                "db": None if fader is None else round(fader_db(fader), 1),
                "offen": bool(an and fader is not None and fader >= OFFEN_FADER),
                "pegel_db": None if pegel is None else round(pegel, 1),
                "signal": pegel is not None and pegel > SIGNAL_DB,
                "rolle": next((r for r, liste in self.rollen.items() if nummer in liste), None)}

    def rolle(self, rolle: str) -> list:
        return [self.kanal(n) for n in self.rollen.get(rolle, [])] if self.verbunden else []

    def rednerpult_offen(self) -> bool:
        return self.verbunden and any(k["offen"] for k in self.rolle("rednerpult"))

    def zustand(self) -> dict:
        """Für Setup → X32: alles, mit allen 32 Kanälen."""
        return {"ip": self.ip, "verbunden": self.verbunden, "fehler": self.fehler,
                "gesperrt": self.gesperrt, "sperre_text": SPERRE_TEXT if self.gesperrt else "",
                "info": self.info, "rollen": self.rollen, "rollen_namen": ROLLEN,
                "pegel": self.uhr() - self.pegel_zeit < PEGEL_ALT_S,
                "kanaele": [self.kanal(n) for n in range(1, KANAELE + 1)]}

    def kurz(self) -> dict:
        """Für Mac-Kopfzeile und Live: verbunden? Rednerpult offen?"""
        return {"eingerichtet": bool(self.ip), "verbunden": self.verbunden, "rednerpult": self.rednerpult_offen()}
