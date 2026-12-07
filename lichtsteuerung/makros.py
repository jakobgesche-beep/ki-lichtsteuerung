"""Macros wie am Profi-Pult: ein Pool-Platz mit Befehlszeilen, die nacheinander laufen.

    {"nr": 3, "name": "Pause-Licht", "zeilen": [
        {"befehl": "Group Frontlicht At 40"},
        {"befehl": "Go Exec 2", "warten": 2.5},      # danach 2,5 s warten
        {"befehl": "Fader 2 At 0", "warten": "go"},  # danach warten, bis das Macro nochmal gedrückt wird (Go)
    ]}

Aufnehmen: Record Macro 3 – jede Befehlszeile danach kommt ins Macro – Record Off speichert es.
Macros rufen keine Macros auf (sonst könnte eines sich selbst endlos starten).
"""
from __future__ import annotations

import re
from typing import Optional

MAX_ZEILEN = 64
MAX_LAENGE = 200
MAX_WARTEN_S = 600.0
GO = "go"
MAKRO_IM_MAKRO = re.compile(r"^\s*(macro|makro|record|aufnehmen)\b", re.IGNORECASE)


def pruefe(eintrag: dict) -> list:
    zeilen = eintrag.get("zeilen")
    if not isinstance(zeilen, list) or not zeilen:
        return ["Ein Macro braucht mindestens eine Zeile."]
    if len(zeilen) > MAX_ZEILEN:
        return [f"Höchstens {MAX_ZEILEN} Zeilen pro Macro."]
    fehler = []
    for nr, zeile in enumerate(zeilen, start=1):
        if not isinstance(zeile, dict) or not isinstance(zeile.get("befehl"), str) or not zeile["befehl"].strip():
            fehler.append(f"Zeile {nr}: Da fehlt der Befehl.")
            continue
        if len(zeile["befehl"]) > MAX_LAENGE:
            fehler.append(f"Zeile {nr}: Der Befehl ist zu lang (höchstens {MAX_LAENGE} Zeichen).")
        if MAKRO_IM_MAKRO.match(zeile["befehl"]):
            fehler.append(f"Zeile {nr}: Ein Macro kann kein Macro starten oder aufnehmen.")
        warten = zeile.get("warten")
        if warten is not None and warten != GO and (
                not isinstance(warten, (int, float)) or isinstance(warten, bool) or not 0 <= warten <= MAX_WARTEN_S):
            fehler.append(f"Zeile {nr}: Warten ist eine Zeit von 0 bis {MAX_WARTEN_S:g} s oder „go“.")
        if set(zeile) - {"befehl", "warten"}:
            fehler.append(f"Zeile {nr}: Unbekannte Felder {sorted(set(zeile) - {'befehl', 'warten'})}.")
    return fehler


def zeile(befehl: str, warten=None) -> dict:
    eintrag = {"befehl": " ".join(str(befehl).split())}
    if warten:
        eintrag["warten"] = warten
    return eintrag


class Lauf:
    """Ein laufendes Macro: welche Zeile als nächste dran ist und ab wann."""

    def __init__(self, nr: int, name: str, zeilen: list, jetzt: float):
        self.nr, self.name, self.zeilen = nr, name, [dict(z) for z in zeilen]
        self.index = 0
        self.faellig: Optional[float] = jetzt          # None: wartet auf Go
        self.letzte_antwort = ""

    @property
    def wartet_go(self) -> bool:
        return self.faellig is None

    def info(self) -> dict:
        return {"nr": self.nr, "name": self.name, "zeile": self.index + 1, "von": len(self.zeilen),
                "wartet_go": self.wartet_go}

    def faellige(self, jetzt: float) -> list:
        """Die Zeilen, die jetzt dran sind (bis zur nächsten Wartezeit): [(Zeilennummer, Befehl)].
        Danach steht `faellig` neu."""
        befehle = []
        while self.index < len(self.zeilen) and self.faellig is not None and jetzt >= self.faellig:
            z = self.zeilen[self.index]
            befehle.append((self.index + 1, z["befehl"]))
            self.index += 1
            warten = z.get("warten")
            if warten == GO:
                self.faellig = None
            elif warten:
                self.faellig = jetzt + float(warten)
        return befehle

    def go(self, jetzt: float) -> None:
        """Weiter nach einem „warten: go“."""
        if self.faellig is None:
            self.faellig = jetzt

    @property
    def fertig(self) -> bool:
        return self.index >= len(self.zeilen)
