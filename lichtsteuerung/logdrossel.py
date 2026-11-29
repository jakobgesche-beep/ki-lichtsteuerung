"""Logbuch: höchstens 3 × 5 MB, und keine Flut gleicher Meldungen.

Ein Fehler im Bild-Takt würde sonst 40-mal pro Sekunde einen ganzen Fehlerbericht schreiben – in einer langen Show
viele Hundert MB, und das Schreiben selbst bremst das Licht. Deshalb: Von jeder Stelle im Programm kommen höchstens
5 Meldungen pro Minute ins Logbuch. Was darüber hinausgeht, wird nur gezählt und bei der nächsten Meldung dieser
Stelle dazugeschrieben („davor 2400× unterdrückt“).
"""
from __future__ import annotations

import logging
import logging.handlers
import threading
import time
from pathlib import Path

FENSTER_S = 60.0
HOECHSTENS = 5
GROESSE = 5 * 1024 * 1024
ALTE = 2


class Drossel(logging.Filter):
    def __init__(self, fenster_s: float = FENSTER_S, hoechstens: int = HOECHSTENS, uhr=time.monotonic):
        super().__init__()
        self.fenster_s = fenster_s
        self.hoechstens = hoechstens
        self.uhr = uhr
        self._stellen: dict = {}            # Stelle -> [Fensterbeginn, Anzahl im Fenster, unterdrückt]
        self._sperre = threading.Lock()

    def filter(self, record: logging.LogRecord) -> bool:
        art = record.exc_info[0].__name__ if record.exc_info and record.exc_info[0] else ""
        stelle = (record.pathname, record.lineno, record.levelno, art)
        jetzt = self.uhr()
        with self._sperre:
            eintrag = self._stellen.get(stelle)
            if eintrag is None or jetzt - eintrag[0] >= self.fenster_s:
                unterdrueckt = eintrag[2] if eintrag else 0
                self._stellen[stelle] = [jetzt, 1, 0]
                if len(self._stellen) > 2000:          # nie unbegrenzt wachsen
                    self._stellen = {stelle: self._stellen[stelle]}
                if unterdrueckt:
                    record.msg = f"{record.getMessage()} (davor {unterdrueckt}× dieselbe Meldung unterdrückt)"
                    record.args = ()
                return True
            if eintrag[1] < self.hoechstens:
                eintrag[1] += 1
                return True
            eintrag[2] += 1
            return False


def einrichten(datei: Path, ebene: int = logging.INFO) -> logging.Handler:
    """Logbuch-Datei (rollierend) mit Drossel an den obersten Logger hängen."""
    griff = logging.handlers.RotatingFileHandler(datei, maxBytes=GROESSE, backupCount=ALTE, encoding="utf-8")
    griff.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(threadName)s] %(message)s"))
    griff.addFilter(Drossel())
    wurzel = logging.getLogger()
    wurzel.addHandler(griff)
    wurzel.setLevel(ebene)
    return griff
