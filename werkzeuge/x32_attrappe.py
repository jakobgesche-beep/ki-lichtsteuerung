"""X32-Attrappe für Tests: antwortet wie ein X32 auf OSC (UDP) – /xinfo, /xremote, /meters/0, Kanal-Abfragen.

Merkt sich jede Nachricht, die etwas ÄNDERN würde (Adresse mit Wert): Die Lichtsteuerung darf nie welche schicken.

    from werkzeuge.x32_attrappe import X32Attrappe
    pult = X32Attrappe(); pult.starten()           # pult.port: freier Port auf 127.0.0.1
    pult.kanal(5, name="Funk 1", an=True, fader=0.75, pegel=0.3)

Auch zum Ausprobieren ohne Pult:  python -m werkzeuge.x32_attrappe --port 10023
"""
from __future__ import annotations

import argparse
import socket
import threading
import time

from lichtsteuerung.x32 import KANAELE, meter_blob, osc_lesen, osc_nachricht

METER_S = 0.05
METER_DAUER_S = 10.0


class X32Attrappe:
    def __init__(self, host: str = "127.0.0.1", port: int = 0, name: str = "X32-Attrappe"):
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.bind((host, port))
        self.socket.settimeout(0.05)
        self.host, self.port = self.socket.getsockname()
        self.name = name
        self.kanaele = {n: {"name": "", "an": 1, "fader": 0.0, "pegel": 0.0} for n in range(1, KANAELE + 1)}
        self.aenderungen: list = []            # Nachrichten mit Wert: darf es nie geben
        self.fragen = 0
        self.xremote: dict = {}                # Absender -> bis wann Änderungen geschickt werden
        self.meter: dict = {}                  # Absender -> bis wann Pegel geschickt werden
        self.stumm = False                     # True: antwortet nicht mehr (Kabel gezogen)
        self._stopp = threading.Event()
        self._faden = None

    def kanal(self, nummer: int, **werte) -> None:
        """Am „Pult“ etwas ändern (wie ein Mensch am X32): geht an alle, die /xremote geschickt haben."""
        self.kanaele[nummer].update(werte)
        for feld, adresse in (("name", "config/name"), ("an", "mix/on"), ("fader", "mix/fader")):
            if feld in werte:
                self._an_xremote(osc_nachricht(f"/ch/{nummer:02d}/{adresse}", self._wert(nummer, feld)))

    def _wert(self, nummer, feld):
        wert = self.kanaele[nummer][feld]
        return int(wert) if feld == "an" else float(wert) if feld == "fader" else str(wert)

    def _an_xremote(self, nachricht: bytes) -> None:
        jetzt = time.monotonic()
        for ziel, bis in list(self.xremote.items()):
            if bis > jetzt and not self.stumm:
                self.socket.sendto(nachricht, ziel)

    def starten(self) -> "X32Attrappe":
        self._faden = threading.Thread(target=self._schleife, name="X32-Attrappe", daemon=True)
        self._faden.start()
        return self

    def stoppen(self) -> None:
        self._stopp.set()
        if self._faden:
            self._faden.join(1.0)
        self.socket.close()

    def _schleife(self) -> None:
        naechste_meter = 0.0
        while not self._stopp.is_set():
            jetzt = time.monotonic()
            if jetzt >= naechste_meter:
                naechste_meter = jetzt + METER_S
                blob = meter_blob([self.kanaele[n]["pegel"] for n in range(1, KANAELE + 1)] + [0.0] * 38)   # 70 Werte
                for ziel, bis in list(self.meter.items()):
                    if bis > jetzt and not self.stumm:
                        self.socket.sendto(osc_nachricht("/meters/0", blob), ziel)
            try:
                roh, absender = self.socket.recvfrom(4096)
            except (socket.timeout, OSError):
                continue
            if self.stumm:
                continue
            self._antworten(roh, absender)

    def _antworten(self, roh: bytes, absender: tuple) -> None:
        adresse, werte = osc_lesen(roh)
        self.fragen += 1
        if adresse == "/xinfo":
            self.socket.sendto(osc_nachricht("/xinfo", self.host, self.name, "X32C", "4.06"), absender)
        elif adresse == "/xremote":
            self.xremote[absender] = time.monotonic() + 10.0
        elif adresse == "/meters" and werte and werte[0] == "/meters/0":
            self.meter[absender] = time.monotonic() + METER_DAUER_S
        elif adresse.startswith("/ch/") and werte:
            self.aenderungen.append((adresse, werte))           # jemand will am Pult etwas ändern
        elif adresse.startswith("/ch/"):
            teile = adresse.split("/")
            if len(teile) >= 4 and teile[2].isdigit() and 1 <= int(teile[2]) <= KANAELE:
                feld = {"config/name": "name", "mix/on": "an", "mix/fader": "fader"}.get("/".join(teile[3:]))
                if feld:
                    self.socket.sendto(osc_nachricht(adresse, self._wert(int(teile[2]), feld)), absender)
        elif werte:
            self.aenderungen.append((adresse, werte))


def main() -> None:
    teile = argparse.ArgumentParser(description="X32-Attrappe zum Ausprobieren ohne Pult")
    teile.add_argument("--port", type=int, default=10023)
    teile.add_argument("--host", default="127.0.0.1")
    a = teile.parse_args()
    pult = X32Attrappe(a.host, a.port).starten()
    pult.kanal(1, name="Funk 1", an=1, fader=0.75, pegel=0.2)
    pult.kanal(2, name="Funk 2", an=0, fader=0.6, pegel=0.0)
    pult.kanal(17, name="Rednerpult", an=1, fader=0.0)
    print(f"X32-Attrappe läuft auf {pult.host}:{pult.port} (Strg+C beendet)")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pult.stoppen()


if __name__ == "__main__":
    main()
