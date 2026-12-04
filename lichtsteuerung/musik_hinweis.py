"""Was die Musik gerade macht, als kurzer Hinweis für den Menschen am Pult.

Ab 3.1 fährt die Automatik nicht mehr allein (eigener Fader, startet bei 0). Die Musik-Erkennung hilft dafür dem
Licht-Menschen: Takt-Punkte (worauf „Go auf die Eins“ wartet), Tempo und Hinweise wie „Drop kommt“ oder „Ansage“.
Der Hinweis steuert nichts, er wird nur angezeigt (Mac: Live und Kopfzeile, iPad: Kopfzeile).
"""
from typing import Optional

DROP_HALTEN_S = 3.0          # „DROP!“ steht so lange, auch wenn der Drop nur einen kurzen Block lang erkannt wurde

# Reihenfolge = Vorrang: Was oben steht, ist wichtiger fürs Licht.
HINWEISE = {
    "drop": ("DROP!", "rot"),
    "stopp": ("Band hat aufgehört", "rot"),
    "drop_kommt": ("Drop kommt", "gelb"),
    "rede": ("Ansage", "gelb"),
    "applaus": ("Applaus", "gelb"),
    "solo": ("Schlagzeug-Solo", "gelb"),
    "leise": ("leise", ""),
}


class MusikHinweis:
    """Merkt sich kurze Ereignisse (Drop), damit die Anzeige sie nicht verpasst."""

    def __init__(self):
        self._drop_zaehler: Optional[int] = None
        self._drop_seit: Optional[float] = None

    def _drop_merken(self, drop_zaehler: int, jetzt: float) -> None:
        if self._drop_zaehler is not None and drop_zaehler != self._drop_zaehler:
            self._drop_seit = jetzt
        self._drop_zaehler = drop_zaehler

    def hinweis(self, werte, drop_zaehler: int, jetzt: float) -> Optional[dict]:
        """{"art", "text", "farbe"} oder None (keine Musik-Werte oder nichts Besonderes)."""
        self._drop_merken(drop_zaehler, jetzt)
        if werte is None:
            return None
        if self._drop_seit is not None and jetzt - self._drop_seit < DROP_HALTEN_S:
            art = "drop"
        elif werte.stopp:
            art = "stopp"
        elif werte.vor_drop or werte.spannung >= 0.3:
            art = "drop_kommt"
        elif werte.rede_sicher or werte.rede:
            art = "rede"
        elif werte.applaus:
            art = "applaus"
        elif werte.schlagzeug_solo:
            art = "solo"
        elif werte.leise:
            art = "leise"
        else:
            return None
        text, farbe = HINWEISE[art]
        return {"art": art, "text": text, "farbe": farbe}


def schlag_im_takt(musik_beats: float) -> int:
    """1 bis 4: der wievielte Schlag im Takt gerade ist (Vielfache von 4 Beats liegen auf der Eins)."""
    return int(musik_beats % 4) + 1
