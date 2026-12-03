"""Strom und Deckel während der Show: Wechsel sofort sichtbar, nicht erst im Konzert-Check.

3.12., 19:02: Das Enttec meldete einen Fehler, eine Sekunde später lief der Mac auf Akku (Hub mit Netzteil und Enttec
hatte keinen Strom mehr), dann wurde der Deckel zugeklappt – der Mac schlief bis 20:39. Die App prüfte Akku und Deckel
nur im Konzert-Check. Jetzt wird es alle 2 s nachgesehen (die Werte selbst holt wachhalten.mac_stand höchstens alle
10 s im Hintergrund). Solange DMX an ist:
    - Wechsel auf Akku / Deckel zu kommen ins Logbuch und in den Rückblick,
    - oben auf dem Mac und auf dem iPad steht ein roter Balken.
"""
from __future__ import annotations

import logging
import threading
from typing import Callable, Optional

from . import wachhalten

TAKT_S = 2.0


class Stromwache:
    def __init__(self, show, stand: Callable[[], dict] = wachhalten.mac_stand,
                 dmx_an: Optional[Callable[[], bool]] = None):
        self.show = show
        self.stand = stand
        self.dmx_an = dmx_an or (lambda: bool(getattr(show.ausgabe, "eingeschaltet", False)))
        self.akku = False
        self.deckel_zu = False
        self._stopp = threading.Event()
        self._faden: Optional[threading.Thread] = None

    def starten(self) -> None:
        if self._faden is not None and self._faden.is_alive():
            return
        self._stopp = threading.Event()
        self._faden = threading.Thread(target=self._schleife, args=(self._stopp,), name="Stromwache", daemon=True)
        self._faden.start()

    def stoppen(self) -> None:
        self._stopp.set()

    def _schleife(self, stopp: threading.Event) -> None:
        while not stopp.wait(TAKT_S):
            try:
                self.pruefen()
            except Exception:
                logging.exception("Stromwache")

    def pruefen(self) -> None:
        stand = self.stand()
        akku, deckel_zu = stand.get("netzteil") is False, bool(stand.get("deckel_zu"))
        show_laeuft = self.dmx_an()
        if akku != self.akku and show_laeuft:
            if akku:
                logging.warning("Strom: Der Mac läuft jetzt auf AKKU – Netzteil/Hub prüfen")
            else:
                logging.info("Strom: Der Mac hängt wieder am Netzteil")
            self._ereignis("akku" if akku else "netzteil")
        if deckel_zu != self.deckel_zu and show_laeuft:
            if deckel_zu:
                logging.warning("Strom: Der MacBook-Deckel ist ZU – der Mac schläft gleich ein, eingebautes Mikro aus")
            else:
                logging.info("Strom: Der MacBook-Deckel ist wieder offen")
            self._ereignis("deckel_zu" if deckel_zu else "deckel_offen")
        self.akku, self.deckel_zu = akku, deckel_zu

    def _ereignis(self, art: str) -> None:
        try:
            self.show.rueckblick.ereignis("rechner", zustand=art)
        except Exception:
            logging.exception("Rückblick")

    def warnung(self) -> Optional[str]:
        """Text für den roten Balken (nur während DMX an ist – zuhause am Akku stört das nicht)."""
        if not self.dmx_an():
            return None
        if self.deckel_zu:
            return "MacBook-Deckel ist ZU – der Mac schläft gleich ein! Deckel öffnen."
        if self.akku:
            return "Der Mac läuft auf AKKU! Netzteil prüfen (direkt in den Mac, nicht über den Hub mit dem Enttec)."
        return None
