"""MAtricks: wie sich Werte, Phaser-Phasen und Zeiten über die gewählten Geräte verteilen.

Die Geräte stehen in der Reihenfolge, in der sie gewählt wurden. MAtricks ordnet sie um, bevor ein Fächer
(„At 0 Thru 100“, „Phase 0 Thru 360“, „Fade 0 Thru 3“) über sie gelegt wird:

    interleave  Jedes n-te Gerät gehört zusammen (Spalten). Mit „teil“ ist nur eine Spalte dran
                (Interleave 2, Teil 1 = jedes ungerade Gerät). Next/Prev schaltet die Spalte weiter.
    blocks      So viele Geräte nebeneinander bekommen denselben Wert (wie ein großes Gerät).
    groups      Nach so vielen Geräten fängt der Fächer wieder von vorn an.
    wings       Die Reihe wird in so viele Flügel geteilt, jeder zweite läuft gespiegelt
                (Wings 2: von außen nach innen und wieder hinaus).
    shuffle     Zufällige Reihenfolge (eine Zahl: immer dieselbe Zufalls-Reihenfolge, 0 = aus).

Ergebnis ist für jedes Gerät eine Stelle von 0 bis 1 (oder None, wenn es gerade nicht dran ist).
Ein Fächer „von bis“ gibt dann jedem Gerät von + (bis − von) · Stelle.
"""
from __future__ import annotations

import random
from typing import Optional

FELDER = {"interleave": "Interleave", "teil": "Teil (welche Spalte)", "blocks": "Blocks", "groups": "Groups",
          "wings": "Wings", "shuffle": "Shuffle"}
GRENZEN = {"interleave": (0, 64), "teil": (0, 64), "blocks": (0, 64), "groups": (0, 64), "wings": (0, 16),
           "shuffle": (0, 9999)}


def leer(m) -> bool:
    return not m or not any(int(m.get(f) or 0) > (1 if f in ("interleave", "blocks", "groups", "wings") else 0)
                            for f in FELDER)


def pruefe(m) -> list:
    if m is None:
        return []
    if not isinstance(m, dict):
        return ["MAtricks ist {interleave, teil, blocks, groups, wings, shuffle}."]
    fehler = []
    for feld, wert in m.items():
        if feld == "name":
            continue
        if feld not in FELDER:
            fehler.append(f"MAtricks kennt {feld!r} nicht.")
            continue
        unten, oben = GRENZEN[feld]
        if wert is not None and not (isinstance(wert, int) and not isinstance(wert, bool) and unten <= wert <= oben):
            fehler.append(f"MAtricks {FELDER[feld]} ist eine ganze Zahl von {unten} bis {oben}.")
    if m.get("teil") and not m.get("interleave"):
        fehler.append("MAtricks Teil geht nur mit Interleave.")
    elif m.get("teil") and m["teil"] > m["interleave"]:
        fehler.append(f"Bei Interleave {m['interleave']} gibt es nur Teil 1 bis {m['interleave']}.")
    return fehler


def _zahl(m: dict, feld: str) -> int:
    try:
        return max(0, int(m.get(feld) or 0))
    except (TypeError, ValueError):
        return 0


def stellen(anzahl: int, m: Optional[dict] = None) -> list:
    """Für jedes Gerät (in Auswahl-Reihenfolge) seine Stelle 0 bis 1 im Fächer, None = gerade nicht dran.

    Ohne MAtricks läuft der Fächer gleichmäßig vom ersten (0) bis zum letzten Gerät (1)."""
    if anzahl <= 0:
        return []
    m = m or {}
    folge = list(range(anzahl))
    mischen = _zahl(m, "shuffle")
    if mischen:
        random.Random(mischen).shuffle(folge)
    rang = {geraet: stelle for stelle, geraet in enumerate(folge)}
    interleave, teil = _zahl(m, "interleave"), _zahl(m, "teil")
    # Interleave: Spalten. Mit Teil zählt nur diese Spalte, sonst läuft der Fächer innerhalb jeder Spalte.
    if interleave > 1:
        spalte = {g: rang[g] % interleave for g in folge}
        reihe = {g: rang[g] // interleave for g in folge}
        dran = [g for g in folge if not teil or spalte[g] == teil - 1]
        index = {g: reihe[g] for g in dran}
        laenge = (anzahl + interleave - 1) // interleave
    else:
        dran = folge
        index = {g: rang[g] for g in dran}
        laenge = anzahl
    blocks = max(1, _zahl(m, "blocks"))
    einheiten = (laenge + blocks - 1) // blocks
    groups = _zahl(m, "groups")
    breite = min(einheiten, groups) if groups > 1 else einheiten
    wings = _zahl(m, "wings")
    ergebnis: list = [None] * anzahl
    for g in dran:
        einheit = index[g] // blocks
        if groups > 1:
            einheit %= groups
        ergebnis[g] = _in_fluegel(einheit, breite, wings)
    return ergebnis


def _in_fluegel(einheit: int, breite: int, wings: int) -> float:
    """Stelle 0 bis 1 einer Einheit in ihrer Reihe. Wings: Jeder zweite Flügel läuft zurück."""
    if wings > 1 and breite > 1:
        fluegel_breite = max(1, -(-breite // wings))                 # aufrunden
        fluegel, innen = divmod(einheit, fluegel_breite)
        letzter = min(fluegel_breite, breite - fluegel * fluegel_breite)
        x = innen / (letzter - 1) if letzter > 1 else 0.0
        return 1.0 - x if fluegel % 2 else x
    return einheit / (breite - 1) if breite > 1 else 0.0


def verteilen(von, bis, stelle: Optional[float]):
    """Fächer: der Wert für ein Gerät an dieser Stelle. Zahlen werden gemischt, alles andere bleibt `von`."""
    if stelle is None:
        return None
    if isinstance(von, (int, float)) and isinstance(bis, (int, float)) and not isinstance(von, bool):
        return von + (bis - von) * stelle
    return von


def faecher(punkte: list, stelle: Optional[float]):
    """Fächer über mehrere Punkte: „At 0 Thru 100 Thru 0“ gibt [0, 100, 0]; die Stelle 0 bis 1 läuft
    gleichmäßig durch alle Punkte (zwischen zwei Punkten gemischt)."""
    if stelle is None or not punkte:
        return None
    if len(punkte) == 1:
        return punkte[0]
    x = max(0.0, min(1.0, stelle)) * (len(punkte) - 1)
    links = min(int(x), len(punkte) - 2)
    return verteilen(punkte[links], punkte[links + 1], x - links)


ALIGN = {"<": "von links (erstes Gerät bleibt, letztes ganz)", ">": "von rechts (letztes bleibt, erstes ganz)",
         "><": "zur Mitte (außen bleibt, Mitte ganz)", "<>": "nach außen (Mitte bleibt, außen ganz)"}


def align_faktor(art: Optional[str], stelle: Optional[float]) -> float:
    """Align am Encoder: welcher Anteil der Drehung bei einem Gerät an dieser Stelle ankommt."""
    if stelle is None:
        return 0.0
    if art == "<":
        return stelle
    if art == ">":
        return 1.0 - stelle
    if art == "<>":
        return abs(2.0 * stelle - 1.0)
    if art == "><":
        return 1.0 - abs(2.0 * stelle - 1.0)
    return 1.0


def weiter(m: Optional[dict], schritt: int = 1) -> dict:
    """MAtricks Next/Prev: die nächste Interleave-Spalte. Ohne Interleave: Interleave = Anzahl wird nicht geraten,
    dann bleibt alles, wie es ist."""
    m = dict(m or {})
    spalten = _zahl(m, "interleave")
    if spalten <= 1:
        return m
    teil = _zahl(m, "teil")
    teil = (teil - 1 + schritt) % spalten + 1 if teil else (1 if schritt > 0 else spalten)
    m["teil"] = teil
    return m


def kurz(m: Optional[dict]) -> str:
    """Wie die Kopfzeile MAtricks anzeigt: „I2.1 B2 W2“."""
    if leer(m):
        return ""
    teile = []
    if _zahl(m, "interleave") > 1:
        teile.append(f"I{m['interleave']}" + (f".{m['teil']}" if _zahl(m, "teil") else ""))
    for feld, buchstabe in (("blocks", "B"), ("groups", "G"), ("wings", "W")):
        if _zahl(m, feld) > 1:
            teile.append(f"{buchstabe}{m[feld]}")
    if _zahl(m, "shuffle"):
        teile.append("S")
    return " ".join(teile)
