"""Wunsch-Eingang: Der gewählte Ton-Eingang (zum Beispiel X-USB) kommt von selbst zurück.

Was am 3.12. passierte:
    X-USB war beim Start der App nicht da. Das Wiederherstellen schlug still fehl. PortAudio liest die Geräteliste
    nur einmal – darum fehlte X-USB in der Auswahl auch nach dem Anstecken. Jemand wählte das MacBook-Mikrofon, das
    wurde gespeichert, und X-USB war für den Abend weg.

Jetzt:
    - Das gewählte Gerät ist der **Wunsch**. Fehlt es, steht das im Logbuch und gut sichtbar in der Oberfläche.
    - Läuft gerade kein Ton-Eingang, wird alle 3 s die Geräteliste neu eingelesen. Sobald der Wunsch da ist, geht er auf.
    - Wählt jemand in der Not ein anderes Gerät (zum Beispiel das MacBook-Mikrofon), ist das nur die **Notlösung**:
      Der Wunsch bleibt gemerkt. Auf dem Mac sieht ein Blick in die Systemliste (stört den laufenden Ton nicht), wann
      der Wunsch wieder da ist – dann wird umgeschaltet.
    - Wer die Notlösung behalten will, drückt „Nicht mehr warten“.
"""
from __future__ import annotations

import logging
import threading
from typing import Callable, Optional

from .audio import quellen

TAKT_S = 3.0


class TonWunsch:
    def __init__(self, show, im_system: Callable[[], Optional[set]] = quellen.eingaenge_im_system):
        self.show = show
        self.im_system = im_system
        self.wartet_auf: Optional[str] = None      # Name des Wunsch-Geräts, solange es fehlt
        self._stopp = threading.Event()
        self._faden: Optional[threading.Thread] = None

    # --- Faden ---------------------------------------------------------------------------

    def starten(self) -> None:
        if self._faden is not None and self._faden.is_alive():
            return
        self._stopp = threading.Event()
        self._faden = threading.Thread(target=self._schleife, args=(self._stopp,), name="Ton-Wunsch", daemon=True)
        self._faden.start()

    def stoppen(self) -> None:
        self._stopp.set()

    def _schleife(self, stopp: threading.Event) -> None:
        while not stopp.wait(TAKT_S):
            try:
                self.schritt()
            except Exception:
                logging.exception("Ton-Wunsch")

    # --- Zustand ---------------------------------------------------------------------------

    def warten(self, name: Optional[str]) -> None:
        """Ab jetzt auf das Wunsch-Gerät warten (None: nicht mehr warten)."""
        self.wartet_auf = name

    def schritt(self) -> Optional[str]:
        """Einmal nachsehen. Gibt den Namen zurück, wenn der Wunsch gerade wieder geöffnet wurde."""
        show = self.show
        name = self.wartet_auf
        if not name:
            return None
        with show.audio_sperre:
            wunsch = show.audio_auftrag or {}
            if wunsch.get("art") != "eingang" or wunsch.get("name") != name:
                self.wartet_auf = None                 # inzwischen etwas anderes gewählt
                return None
            if show.audio.quelle is None:
                # Kein Tonstrom offen: Die Liste darf neu eingelesen werden, ohne etwas zu unterbrechen
                quellen.neu_einlesen()
                if quellen.geraet_suchen(name, wunsch.get("api")) is None:
                    return None
            else:
                # Notlösung läuft: nur in die Systemliste schauen (PortAudio neu einlesen würde sie unterbrechen)
                namen = self.im_system()
                if not namen or not any(n == name or n[:31] == name[:31] for n in namen):
                    return None
            try:
                show.audio_wunsch_oeffnen()
            except ValueError as fehler:
                logging.warning("Ton-Eingang „%s“ ist wieder da, ging aber nicht auf: %s", name, fehler)
                return None
        logging.info("Ton-Eingang „%s“ ist wieder da – automatisch geöffnet", name)
        return name
