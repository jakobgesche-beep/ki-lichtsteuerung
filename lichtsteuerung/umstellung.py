"""Umstellung auf 4.0 (Bedienung wie an einem Profi-Pult): einmal beim ersten Start.

Reihenfolge in start.py:
  1. sicherung.vor_umstellung_sichern(wurzel, "4.0") – BEVOR die Show geladen wird. So liegt der alte Stand
     unverändert in sicherungen/vor-version-4.0-….zip (wird nie automatisch gelöscht).
  2. Show() lädt. Dabei richtet sich schon von selbst:
       - alte Presets bekommen ihre Nummer im Pool (presets.nummerieren),
       - der Tempo-Fader ist Speed-Master 1 (speed.SpeedMasters),
       - Views und Filter ab Werk (pult: pools.json fehlt noch),
       - gekoppelte Gesang-Geräte sehen nur noch zu (kopplung),
       - alte Effekte {"art": "kreis"} laufen als eingebaute Formen weiter (phaser.py).
  3. umstellen(show): Was es nur einmal braucht (siehe unten). Danach steht in daten/umstellung.json, dass es
     erledigt ist – auch wenn es nichts zu tun gab.

Cues und Sequenzen bleiben, wie sie sind: Sie behalten ihre Werte und laufen genau wie vorher.
"""
from __future__ import annotations

import datetime
import logging
from pathlib import Path
from typing import Optional

from . import daten

VERSION = "4.0"
MERKER = "daten/umstellung.json"

# Color-Presets ab Werk (wie die Farbtasten am Pult), nur wenn der Color-Pool noch leer ist
FARB_PRESETS = (("Rot", "rot"), ("Orange", "orange"), ("Gelb", "gelb"), ("Grün", "gruen"), ("Cyan", "cyan"),
                ("Blau", "blau"), ("Lila", "lila"), ("Pink", "pink"), ("Weiß", "weiss"), ("Warmweiß", "warmweiss"),
                ("Gold", "gold"), ("Hellblau", "hellblau"))


def _als_zahlen(version) -> tuple:
    try:
        return tuple(int(t) for t in str(version).split("."))
    except ValueError:
        return ()


def erledigt(wurzel: Path) -> bool:
    merker = daten.lese_json_sicher(Path(wurzel) / MERKER, {}) or {}
    return _als_zahlen(merker.get("version", "")) >= _als_zahlen(VERSION)


def umstellen(show) -> Optional[str]:
    """Einmal pro Datenordner. Gibt eine kurze Meldung für die Oberfläche zurück (oder None, wenn schon erledigt
    oder nichts zu tun war)."""
    wurzel = Path(show.pfade.wurzel)
    if erledigt(wurzel):
        return None
    neu = []
    positionen = positionen_als_presets(show)
    if positionen:
        neu.append(f"{positionen} Position{'en' if positionen != 1 else ''} (Preset 2.x)")
    farben = farben_als_presets(show)
    if farben:
        neu.append(f"{farben} Farben (Preset 4.x)")
    daten.schreibe_json(wurzel / MERKER, {"version": VERSION, "zeit": datetime.datetime.now().isoformat(timespec="seconds"),
                                          "positionen": positionen, "farben": farben})
    if not neu:
        return None
    logging.info("Umstellung auf %s: %s", VERSION, ", ".join(neu))
    return (f"Willkommen in {VERSION}: {' und '.join(neu)} liegen jetzt im Preset-Pool. Deine Cues sind unverändert; "
            "der alte Stand ist unter Setup → Sicherung als „vor-version-4.0“ gesichert.")


def _geraete(show, bedingung) -> list:
    return [g["id"] for g in show.patch.geraete if bedingung(show.faehigkeiten(g))]


def positionen_als_presets(show) -> int:
    """Jede benannte Position (Setup → Positionen) wird ein Position-Preset mit gleichem Namen, für alle beweglichen
    Geräte. Gibt es schon ein Position-Preset mit dem Namen, bleibt es."""
    bewegliche = _geraete(show, lambda f: f.get("beweglich"))
    if not bewegliche:
        return 0
    vorhanden = {p["name"].strip().lower() for p in show.pult.presets if p["art"] == "position"}
    anzahl = 0
    for name in show.positionen:
        if name.strip().lower() in vorhanden:
            continue
        show.pult.preset_eintragen(name, "position", {gid: {"position": name} for gid in bewegliche})
        anzahl += 1
    return anzahl


def farben_als_presets(show) -> int:
    """Die Farbnamen werden Color-Presets für alle Geräte mit Farbe – nur wenn es noch kein Color-Preset gibt
    (sonst hat sich jemand seinen Pool schon selbst gebaut)."""
    farbige = _geraete(show, lambda f: f.get("farbe"))
    if not farbige or any(p["art"] == "farbe" for p in show.pult.presets):
        return 0
    for name, farbe in FARB_PRESETS:
        show.pult.preset_eintragen(name, "farbe", {gid: {"farbe": farbe} for gid in farbige})
    return len(FARB_PRESETS)

