"""Ablage für Show-Daten, die aus vielen einzelnen JSON-Dateien bestehen (zum Beispiel Sequenzen).

Cue-Nummern wie am grandMA: Jeder Cue hat eine Nummer „nr“ (1, 1.5, 2 …, höchstens 3 Nachkommastellen),
aufsteigend in der Reihenfolge der Liste. So passt ein Cue zwischen zwei andere, ohne dass sich die Nummern
der anderen ändern. Ältere Dateien ohne Nummern bekommen beim Lesen 1, 2, 3 … (nur im Speicher; in die Datei
kommen sie beim nächsten Speichern).
"""
from __future__ import annotations

import logging
import math
from pathlib import Path
from typing import Optional

from . import daten

NR_STELLEN = 3


def ist_nr(wert) -> bool:
    return isinstance(wert, (int, float)) and not isinstance(wert, bool) and math.isfinite(wert) and wert > 0


def nr_wert(wert) -> float:
    """Eine Cue-Nummer, gerundet auf 3 Stellen. Ganze Zahlen bleiben ganz (schöner in der Datei)."""
    wert = round(float(wert), NR_STELLEN)
    return int(wert) if wert == int(wert) else wert


def nr_text(nr) -> str:
    """2 → „2“, 2.5 → „2.5“, 2.25 → „2.25“."""
    return f"{float(nr):.{NR_STELLEN}f}".rstrip("0").rstrip(".")


def nummern_ordnen(sequenz: dict) -> bool:
    """Gibt jedem Cue eine Nummer. Fehlt eine: vorige + 1 (ganzzahlig). Ist etwas kaputt (doppelt, absteigend,
    keine Zahl): alle neu 1..n. Gibt True zurück, wenn neu durchnummeriert werden musste."""
    cues = sequenz.get("cues", [])
    vorige = 0.0
    for cue in cues:
        nr = cue.get("nr")
        nr = nr_wert(nr) if ist_nr(nr) else math.floor(vorige) + 1
        if nr <= vorige:
            for neu, c in enumerate(cues, start=1):
                c["nr"] = neu
            return True
        cue["nr"] = nr
        vorige = nr
    return False


def naechste_nr(cues: list):
    """Nummer für einen Cue am Ende: die nächste ganze Zahl."""
    return math.floor(cues[-1]["nr"]) + 1 if cues else 1


def nr_dazwischen(vorher: Optional[float], nachher: Optional[float]):
    """Eine möglichst kurze Nummer zwischen zwei Cues (2 und 3 → 2.5; 2 und 2.5 → 2.2). None: kein Platz."""
    unten = vorher or 0.0
    if nachher is None:
        return math.floor(unten) + 1
    for stellen in range(0, NR_STELLEN + 1):
        kandidat = round((unten + nachher) / 2, stellen)
        if unten < kandidat < nachher:
            return nr_wert(kandidat)
    return None


def index_von_nr(sequenz: dict, nr) -> Optional[int]:
    """Stelle (0 …) des Cues mit dieser Nummer, sonst None."""
    if not ist_nr(nr):
        return None
    ziel = nr_wert(nr)
    return next((i for i, c in enumerate(sequenz.get("cues", [])) if c.get("nr") == ziel), None)


class Sammlung:
    """Ein Ordner voller JSON-Dateien mit je einem Namen."""

    def __init__(self, ordner: Path):
        self.ordner = Path(ordner)

    def namen(self) -> list:
        """Alle Namen. Eine kaputte Datei wird übersprungen (steht im Logbuch), statt alles anzuhalten."""
        namen = []
        for pfad in self.ordner.glob("*.json"):
            inhalt = daten.lese_json_sicher(pfad)
            if isinstance(inhalt, dict) and isinstance(inhalt.get("name"), str):
                namen.append(inhalt["name"])
        return sorted(namen)

    def lesen(self, name: str) -> Optional[dict]:
        inhalt = daten.lese_json_sicher(self.ordner / f"{daten.dateiname(name)}.json")
        return inhalt if isinstance(inhalt, dict) and isinstance(inhalt.get("cues", []), list) else None

    def schreiben(self, inhalt: dict) -> None:
        daten.schreibe_json(self.ordner / f"{daten.dateiname(inhalt['name'])}.json", inhalt)

    def loeschen(self, name: str) -> None:
        (self.ordner / f"{daten.dateiname(name)}.json").unlink(missing_ok=True)


class Sequenzen(Sammlung):
    """Die Sequenzen: Beim Lesen bekommen alle Cues Nummern (siehe oben)."""

    def __init__(self, ordner: Path):
        super().__init__(ordner)
        self._gemeldet = set()

    def lesen(self, name: str) -> Optional[dict]:
        inhalt = super().lesen(name)
        if inhalt is not None and nummern_ordnen(inhalt) and name not in self._gemeldet:
            self._gemeldet.add(name)
            logging.info("Cue-Nummern in „%s“ passten nicht zusammen – neu vergeben (1 bis %d)",
                         name, len(inhalt["cues"]))
        return inhalt
