"""Das frei belegbare Fenster-Feld der Oberfläche: welche Fenster wo liegen.

Eine Ansicht ist {"fenster": [{"id", "typ", "x", "y", "w", "h", "einst"}, ...]} in einem Raster aus 24 Spalten
und 12 Zeilen. Die Oberfläche merkt sich die jetzige Ansicht im Programm (nicht im Browser: die Mac-App vergisst
den Browser-Speicher bei jedem Neustart). Gespeicherte Ansichten liegen im View-Pool (pools.json).

Hier wird nur geprüft, dass nichts Kaputtes in die Dateien kommt. Welche Fenster-Arten es gibt, weiß die
Oberfläche (web/js/fenster/arten.js); unbekannte Arten lässt sie beim Laden weg.
"""
from __future__ import annotations

import json
import math
import re

SPALTEN = 24
ZEILEN = 12
MAX_FENSTER = 60
TEXT_MAX = 40
EINST_MAX_ZEICHEN = 2000          # alle Einstellungen eines Fensters zusammen (als JSON)
_NAME = re.compile(r"^[a-z0-9_\-]{1,40}$")
_BILDSCHIRM = re.compile(r"^[a-z_]{1,20}$")
MAX_BILDSCHIRME = 8              # außer dem MacBook (zweiter Laptop, iPad-Feld, iPad-Phaser …)


def bildschirm_ok(name) -> bool:
    return isinstance(name, str) and bool(_BILDSCHIRM.match(name))


def _ganz(wert) -> bool:
    return isinstance(wert, int) and not isinstance(wert, bool)


def _einfach(wert, tiefe: int = 0) -> bool:
    """Ein Einstellungs-Wert: kurzer Text, Zahl, Ja/Nein – oder eine kleine Liste oder ein kleines Objekt daraus
    (zum Beispiel die Kamera-Plätze der 3D-Vorschau)."""
    if isinstance(wert, bool) or _ganz(wert):
        return True
    if isinstance(wert, float):
        return math.isfinite(wert)
    if isinstance(wert, str):
        return len(wert) <= TEXT_MAX
    if tiefe >= 3:
        return False
    if isinstance(wert, list):
        return len(wert) <= 12 and all(_einfach(w, tiefe + 1) for w in wert)
    if isinstance(wert, dict):
        return len(wert) <= 12 and all(isinstance(k, str) and len(k) <= TEXT_MAX and _einfach(w, tiefe + 1)
                                       for k, w in wert.items())
    return False


def pruefe(ansicht) -> list:
    """Fehler einer Ansicht (leer: in Ordnung)."""
    if not isinstance(ansicht, dict):
        return ["Eine Ansicht ist ein Objekt mit Fenstern."]
    fenster = ansicht.get("fenster")
    if not isinstance(fenster, list) or len(fenster) > MAX_FENSTER:
        return [f"Eine Ansicht hat eine Liste mit höchstens {MAX_FENSTER} Fenstern."]
    fehler = []
    for nummer, f in enumerate(fenster, start=1):
        if not isinstance(f, dict):
            fehler.append(f"Fenster {nummer} ist kein Objekt.")
            continue
        if not isinstance(f.get("typ"), str) or not _NAME.match(f["typ"]):
            fehler.append(f"Fenster {nummer}: unbekannte Art.")
        if "id" in f and not (isinstance(f["id"], str) and _NAME.match(f["id"])):
            fehler.append(f"Fenster {nummer}: kaputte Kennung.")
        if not all(_ganz(f.get(k)) for k in ("x", "y", "w", "h")):
            fehler.append(f"Fenster {nummer}: Platz und Größe sind ganze Zahlen.")
        elif not (0 <= f["x"] and 0 <= f["y"] and 1 <= f["w"] and 1 <= f["h"]
                  and f["x"] + f["w"] <= SPALTEN and f["y"] + f["h"] <= ZEILEN):
            fehler.append(f"Fenster {nummer} liegt außerhalb des Felds ({SPALTEN} × {ZEILEN}).")
        einst = f.get("einst", {})
        if not isinstance(einst, dict) or len(einst) > 20 or not all(
                isinstance(k, str) and len(k) <= TEXT_MAX and _einfach(v) for k, v in einst.items()) \
                or len(json.dumps(einst)) > EINST_MAX_ZEICHEN:
            fehler.append(f"Fenster {nummer}: Einstellungen sind kurze Texte, Zahlen oder kleine Listen.")
    if "nr" in ansicht and ansicht["nr"] is not None and not _ganz(ansicht["nr"]):
        fehler.append("nr ist die Nummer im View-Pool.")
    return fehler


def bereinigt(ansicht: dict) -> dict:
    """Nur die bekannten Felder (geprüfte Ansicht)."""
    ergebnis = {"fenster": [{k: f[k] for k in ("id", "typ", "x", "y", "w", "h", "einst") if k in f}
                            for f in ansicht["fenster"]]}
    if ansicht.get("nr") is not None:
        ergebnis["nr"] = ansicht["nr"]
    return ergebnis


def _f(typ, x, y, w, h, **einst):
    return {"id": f"{typ}-{x}-{y}".replace("_", "-"), "typ": typ, "x": x, "y": y, "w": w, "h": h, "einst": einst}


# Ab Werk im View-Pool (beim ersten Start von 4.0). Danach gehören sie dem Nutzer: ändern, löschen, neu speichern.
STANDARD_VIEWS = [
    (1, "Programmieren", [
        _f("gruppen", 0, 0, 8, 3), _f("preset", 8, 0, 4, 3, feature="dimmer"), _f("preset", 12, 0, 6, 3, feature="farbe"),
        _f("drei_d", 18, 0, 6, 6),
        _f("preset", 0, 3, 6, 3, feature="position"), _f("preset", 6, 3, 6, 3, feature="gobo"), _f("phaser", 12, 3, 6, 3),
        _f("sequence_sheet", 0, 6, 10, 3), _f("fixture_sheet", 10, 6, 8, 3), _f("sequenzen", 18, 6, 6, 3),
        _f("executor", 0, 9, 24, 3),
    ]),
    (2, "Phaser", [
        _f("gruppen", 0, 0, 6, 2, kachel="klein"), _f("phaser", 0, 2, 6, 4, kachel="klein"), _f("matricks", 0, 6, 6, 3),
        _f("phaser_editor", 6, 0, 12, 9), _f("drei_d", 18, 0, 6, 4), _f("speed", 18, 4, 6, 5),
        _f("executor", 0, 9, 24, 3),
    ]),
    (3, "Fahren", [
        _f("sequence_sheet", 0, 0, 12, 5), _f("drei_d", 12, 0, 12, 5),
        _f("takt", 0, 5, 5, 3), _f("speed", 5, 5, 12, 3), _f("verlauf", 17, 5, 7, 3),
        _f("executor", 0, 8, 24, 4),
    ]),
    (4, "3D", [
        _f("drei_d", 0, 0, 18, 9), _f("gruppen", 18, 0, 6, 3), _f("preset", 18, 3, 6, 3, feature="farbe"),
        _f("phaser", 18, 6, 6, 3, zeigen="formen"),
        _f("executor", 0, 9, 24, 3),
    ]),
    (5, "Show", [
        _f("ablauf", 0, 0, 8, 9), _f("drei_d", 8, 0, 10, 5), _f("chat", 18, 0, 6, 9),
        _f("sequence_sheet", 8, 5, 10, 4),
        _f("executor", 0, 9, 24, 3),
    ]),
]
