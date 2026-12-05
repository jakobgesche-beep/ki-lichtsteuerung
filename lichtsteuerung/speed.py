"""Speed-Master 1 bis 5: Uhren für Phaser und Effekte, wie die Speed-Master am Profi-Pult.

Jeder Master zählt Beats. Ein Phaser mit "speed": 3 läuft im Takt von Speed-Master 3.

    quelle "musik"  Der Master folgt dem Takt aus dem Ton (oder MIDI-Clock, Tap). Speed-Master 1 steht ab Werk
                    so: Er ist der frühere Tempo-Fader, alle Effekte mit "tempo": "musik" laufen auf ihm.
    quelle "fest"   Feste BPM, zum Beispiel per Tap/Learn oder „Speed 2 At 128“ eingestellt.
    grund           ½×, 2× … (Tasten, wird gespeichert). Dazu kommt ein Speed-Master-Fader, wenn einer belegt ist:
                    faktor = grund · Fader. Ändern springt nicht: Die Uhr läuft von der Stelle aus weiter.
    stopp           Der Master steht, alle Phaser auf ihm bleiben stehen.
"""
from __future__ import annotations

from typing import Optional

from .showtasten import tap_tempo

ANZAHL = 5
BPM_MIN, BPM_MAX = 10.0, 300.0
FAKTOR_MIN, FAKTOR_MAX = 1 / 16, 16.0
QUELLEN = {"musik": "Musik (Takt vom Ton)", "fest": "Feste BPM"}
TAP_PAUSE_S = 2.0               # nach so langer Pause beginnt das Tippen neu


def fader_faktor(fader: float) -> float:
    """Fader eines Speed-Masters: ganz unten ¼, in der Mitte normal, ganz oben 4-mal so schnell."""
    if abs(fader - 0.5) < 0.03:
        return 1.0
    return 2.0 ** ((max(0.0, min(1.0, fader)) - 0.5) * 4.0)


class SpeedMaster:
    def __init__(self, nr: int, quelle: str = "fest", bpm: float = 120.0):
        self.nr = nr
        self.name = ""
        self.quelle = quelle
        self.bpm = bpm                 # eigene BPM (bei quelle "fest")
        self.grund = 1.0               # ½×, 2× (Tasten)
        self.faktor = 1.0              # wie es gerade läuft: grund mal Fader
        self.stopp = False
        self.beats = 0.0               # bei quelle "fest": gezählte Beats
        self.versatz = 0.0             # bei quelle "musik": damit Faktor-Wechsel nicht springen
        self.tipps: list = []

    # --- Zählen -----------------------------------------------------------------

    def stand(self, musik_beats: float) -> float:
        """Wie viele Beats dieser Master schon gelaufen ist."""
        if self.quelle == "musik":
            return musik_beats * self.faktor + self.versatz
        return self.beats

    def takt(self, dauer: float, musik_beats_vorher: float, musik_beats: float) -> None:
        if self.stopp:
            if self.quelle == "musik":            # steht: Versatz frisst den Fortschritt der Musik-Uhr
                self.versatz -= (musik_beats - musik_beats_vorher) * self.faktor
            return
        if self.quelle == "fest":
            self.beats += dauer * self.bpm / 60.0 * self.faktor

    def tempo(self, musik_bpm: float) -> float:
        """BPM, mit denen der Master gerade läuft (für die Anzeige)."""
        if self.stopp:
            return 0.0
        return (musik_bpm if self.quelle == "musik" else self.bpm) * self.faktor

    # --- Einstellen ---------------------------------------------------------------

    def faktor_setzen(self, faktor: float, musik_beats: float) -> None:
        faktor = max(FAKTOR_MIN, min(FAKTOR_MAX, float(faktor)))
        if faktor != self.faktor:
            self.versatz += musik_beats * (self.faktor - faktor)
            self.faktor = faktor

    def quelle_setzen(self, quelle: str, musik_beats: float) -> None:
        if quelle not in QUELLEN:
            raise ValueError("Ein Speed-Master folgt der Musik oder hat feste BPM.")
        if quelle == self.quelle:
            return
        jetzt = self.stand(musik_beats)
        self.quelle = quelle
        if quelle == "musik":
            self.versatz = jetzt - musik_beats * self.faktor
        else:
            self.beats = jetzt

    def bpm_setzen(self, bpm: float, musik_beats: float) -> None:
        if not isinstance(bpm, (int, float)) or isinstance(bpm, bool) or not BPM_MIN <= bpm <= BPM_MAX:
            raise ValueError(f"Speed geht von {BPM_MIN:g} bis {BPM_MAX:g} BPM.")
        self.quelle_setzen("fest", musik_beats)
        self.bpm = float(bpm)
        self.stopp = False

    def tap(self, jetzt: float, musik_beats: float) -> Optional[float]:
        """Tap/Learn: im Takt tippen. Ab dem dritten Tipp stehen die BPM fest, jeder Tipp ist ein Schlag."""
        if self.tipps and jetzt - self.tipps[-1] > TAP_PAUSE_S:
            self.tipps = []
        self.tipps = (self.tipps + [jetzt])[-8:]
        bpm = tap_tempo(self.tipps)
        if bpm and self.quelle == "fest":
            self.bpm = bpm
        if self.quelle == "fest":
            self.beats = float(round(self.beats))          # genau jetzt ist ein Schlag
        self.stopp = False
        return bpm

    # --- Datei ----------------------------------------------------------------------

    def eintrag(self) -> dict:
        eintrag = {"nr": self.nr, "quelle": self.quelle, "bpm": round(self.bpm, 2), "faktor": round(self.grund, 4)}
        if self.name:
            eintrag["name"] = self.name
        if self.stopp:
            eintrag["stopp"] = True
        return eintrag

    def info(self, musik_bpm: float, musik_beats: float) -> dict:
        return {**self.eintrag(), "stopp": self.stopp, "tempo": round(self.tempo(musik_bpm), 1),
                "wirkt": round(self.faktor, 3), "name": self.name or f"Speed {self.nr}",
                "schlag": int(self.stand(musik_beats) % 4) + 1}


class SpeedMasters:
    """Die fünf Speed-Master. Speed-Master 1 folgt ab Werk der Musik (der frühere Tempo-Fader)."""

    def __init__(self, eintraege=None):
        self.master = {nr: SpeedMaster(nr, "musik" if nr == 1 else "fest") for nr in range(1, ANZAHL + 1)}
        for eintrag in eintraege if isinstance(eintraege, list) else []:
            if not isinstance(eintrag, dict) or eintrag.get("nr") not in self.master:
                continue
            sm = self.master[eintrag["nr"]]
            if eintrag.get("quelle") in QUELLEN:
                sm.quelle = eintrag["quelle"]
            if isinstance(eintrag.get("bpm"), (int, float)) and BPM_MIN <= eintrag["bpm"] <= BPM_MAX:
                sm.bpm = float(eintrag["bpm"])
            if isinstance(eintrag.get("faktor"), (int, float)) and FAKTOR_MIN <= eintrag["faktor"] <= FAKTOR_MAX:
                sm.grund = sm.faktor = float(eintrag["faktor"])
            sm.name = str(eintrag.get("name") or "")[:16]
            sm.stopp = eintrag.get("stopp") is True

    def __getitem__(self, nr) -> SpeedMaster:
        try:
            return self.master[int(nr)]
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"Speed-Master {nr} gibt es nicht (1 bis {ANZAHL}).") from None

    def takt(self, dauer: float, musik_beats_vorher: float, musik_beats: float) -> None:
        for sm in self.master.values():
            sm.takt(dauer, musik_beats_vorher, musik_beats)

    def eintraege(self) -> list:
        return [sm.eintrag() for sm in self.master.values()]

    def info(self, musik_bpm: float, musik_beats: float) -> list:
        return [sm.info(musik_bpm, musik_beats) for sm in self.master.values()]
