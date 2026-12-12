"""Pools wie am Profi-Pult: nummerierte Plätze für Phaser, MAtricks, Macros, Worlds, Filter, Views und Timecodes.

Alles steht in einer Datei (pools.json) neben der Fader-Belegung:
    {"phaser": [{"nr": 1, "name": "Kreis groß", "art": "kreis", "groesse": 0.8}, ...],
     "matricks": [{"nr": 1, "name": "Wings 2", "wings": 2}], ...}

Jeder Pool-Eintrag hat eine Nummer (1 bis 999) und einen Namen. Was sonst drinsteht, prüft der Teil des Pults,
dem der Pool gehört (Phaser: phaser.pruefe_effekt, MAtricks: matricks.pruefe …).
"""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Callable, Optional

from . import daten

POOL_ARTEN = {"phaser": "Phaser", "matricks": "MAtricks", "macro": "Macro", "world": "World", "filter": "Filter",
              "view": "View", "timecode": "Timecode"}
MAX_NR = 999
NAME_MAX = 32


def _nr(nr) -> int:
    try:
        wert = int(str(nr).strip())
    except (TypeError, ValueError):
        raise ValueError("Die Pool-Nummer ist eine ganze Zahl (1 bis 999).") from None
    if not 1 <= wert <= MAX_NR:
        raise ValueError("Die Pool-Nummer ist eine ganze Zahl (1 bis 999).")
    return wert


class Pools:
    def __init__(self, pfad: Path, pruefer: Optional[dict] = None):
        self.pfad = Path(pfad)
        self.pruefer = pruefer or {}                 # Art -> Funktion(eintrag) -> Fehlerliste
        roh = daten.lese_json_sicher(self.pfad, {}) or {}
        self._eintraege = {art: {} for art in POOL_ARTEN}
        self._nach_nr = {art: {} for art in POOL_ARTEN}   # gleiche Objekte bleiben (Effekte schauen live hinein)
        for art in POOL_ARTEN:
            for eintrag in roh.get(art, []) if isinstance(roh.get(art), list) else []:
                if not isinstance(eintrag, dict):
                    continue
                try:
                    nr = _nr(eintrag.get("nr"))
                except ValueError:
                    continue
                if self._fehler(art, eintrag):
                    continue                          # kaputter Eintrag in der Datei: weglassen statt abstürzen
                self._eintraege[art][nr] = {**eintrag, "nr": nr, "name": str(eintrag.get("name") or "")[:NAME_MAX]}
            self._auffrischen(art)

    def _fehler(self, art: str, eintrag: dict) -> list:
        pruefen: Optional[Callable] = self.pruefer.get(art)
        inhalt = {k: v for k, v in eintrag.items() if k not in ("nr", "name")}
        return pruefen(inhalt) if pruefen else []

    def _auffrischen(self, art: str) -> None:
        ziel = self._nach_nr[art]
        ziel.clear()
        ziel.update({str(nr): e for nr, e in self._eintraege[art].items()})

    def _art(self, art: str) -> str:
        if art not in POOL_ARTEN:
            raise ValueError(f"Einen Pool {art!r} gibt es nicht.")
        return art

    def nach_nr(self, art: str) -> dict:
        """{"3": Eintrag} – immer dasselbe Wörterbuch, es wird bei jeder Änderung aufgefrischt."""
        return self._nach_nr[self._art(art)]

    def liste(self, art: str) -> list:
        return [copy.deepcopy(e) for _, e in sorted(self._eintraege[self._art(art)].items())]

    def lesen(self, art: str, nr) -> Optional[dict]:
        eintrag = self._eintraege[self._art(art)].get(_nr(nr))
        return copy.deepcopy(eintrag) if eintrag else None

    def naechste_nr(self, art: str) -> int:
        belegt = self._eintraege[self._art(art)]
        return next(n for n in range(1, MAX_NR + 2) if n not in belegt)

    def speichern(self, art: str, nr, inhalt: dict, name: Optional[str] = None) -> dict:
        """Store: legt den Inhalt auf Platz nr (überschreibt). Ohne Namen bleibt der alte, sonst „Phaser 3“."""
        self._art(art)
        nr = self.naechste_nr(art) if nr in (None, "") else _nr(nr)
        inhalt = {k: copy.deepcopy(v) for k, v in inhalt.items() if k not in ("nr", "name")}
        fehler = self._fehler(art, inhalt)
        if fehler:
            raise ValueError(" ".join(fehler))
        alt = self._eintraege[art].get(nr)
        name = " ".join(str(name).split())[:NAME_MAX] if name else (alt["name"] if alt else f"{POOL_ARTEN[art]} {nr}")
        eintrag = {"nr": nr, "name": name, **inhalt}
        self._eintraege[art][nr] = eintrag
        self._schreiben(art)
        return copy.deepcopy(eintrag)

    def benennen(self, art: str, nr, name: str) -> dict:
        eintrag = self._eintraege[self._art(art)].get(_nr(nr))
        if eintrag is None:
            raise ValueError(f"{POOL_ARTEN[art]} {nr} gibt es nicht.")
        eintrag["name"] = " ".join(str(name or "").split())[:NAME_MAX] or f"{POOL_ARTEN[art]} {eintrag['nr']}"
        self._schreiben(art)
        return copy.deepcopy(eintrag)

    def loeschen(self, art: str, nr) -> None:
        if self._eintraege[self._art(art)].pop(_nr(nr), None) is None:
            raise ValueError(f"{POOL_ARTEN[art]} {nr} gibt es nicht.")
        self._schreiben(art)

    def kopieren(self, art: str, von, nach, verschieben: bool = False) -> dict:
        """Copy/Move: auf einen freien Platz (ein belegter wird nicht überschrieben)."""
        quelle = self._eintraege[self._art(art)].get(_nr(von))
        if quelle is None:
            raise ValueError(f"{POOL_ARTEN[art]} {von} gibt es nicht.")
        ziel = _nr(nach)
        if ziel in self._eintraege[art]:
            raise ValueError(f"{POOL_ARTEN[art]} {ziel} ist schon belegt.")
        eintrag = {**copy.deepcopy(quelle), "nr": ziel}
        if verschieben:
            del self._eintraege[art][quelle["nr"]]
        self._eintraege[art][ziel] = eintrag
        self._schreiben(art)
        return copy.deepcopy(eintrag)

    def zustand(self) -> dict:
        return {art: self.liste(art) for art in POOL_ARTEN}

    def ersetzen(self, art: str, eintraege: list) -> None:
        """Für Oops: den ganzen Pool auf einen alten Stand zurück."""
        self._eintraege[self._art(art)] = {e["nr"]: copy.deepcopy(e) for e in eintraege}
        self._schreiben(art)

    def _schreiben(self, art: str) -> None:
        self._auffrischen(art)
        daten.schreibe_json(self.pfad, {a: [e for _, e in sorted(self._eintraege[a].items())] for a in POOL_ARTEN})
