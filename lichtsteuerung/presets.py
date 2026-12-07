"""Presets wie am Profi-Pult: ein Pool je Feature mit Nummern – 1 Dimmer, 2 Position, 3 Gobo, 4 Color, 5 Beam.

„Preset 4.2“ ist also das zweite Farb-Preset. Wer ein Preset benutzt (Programmer, Cue), merkt sich den Verweis:

    {"geraet": "kopf-1", "farbe": "#3050ff", "presets": {"farbe": 2}}

Beim Abspielen gilt immer, was jetzt im Preset steht: Update am Preset ändert alle Cues, die es benutzen.
Die Werte selbst stehen trotzdem mit im Cue – wird das Preset gelöscht, bleibt der Cue, wie er war.
Dreht man im Programmer selbst an einem Wert des Features, ist der Verweis weg (der Wert ist dann „hart“).

Ein Preset hat Werte je Gerät. Geräte, die nicht drin sind, bekommen die Werte des ersten Geräts
(so wirkt ein Preset auch auf neu gepatchte Geräte).
"""
from __future__ import annotations

import re
from typing import Callable, Optional

PRESET_ARTEN = {"dimmer": ("helligkeit",), "position": ("position", "punkt", "pan", "tilt"), "farbe": ("farbe", "farbrad"),
                "gobo": ("gobo", "gobo_drehung"), "strahl": ("strobo_hz", "zoom", "fokus", "iris", "frost", "prisma")}
PRESET_NAMEN = {"dimmer": "Helligkeit", "position": "Position", "farbe": "Farbe", "gobo": "Gobo",
                "strahl": "Strahl (Strobo, Zoom, Prisma …)"}
FEATURE_NR = {"dimmer": 1, "position": 2, "gobo": 3, "farbe": 4, "strahl": 5}
NR_FEATURE = {nr: art for art, nr in FEATURE_NR.items()}
FEATURE_VON = {schluessel: art for art, liste in PRESET_ARTEN.items() for schluessel in liste}
MAX_NR = 999

# (Feature, Nummer, Geräte-id) → Werte des Presets für dieses Gerät, oder None (gibt es nicht mehr)
Quelle = Callable[[str, int, str], Optional[dict]]


def kennung(art: str, nr: int) -> str:
    """„4.2“ für das zweite Farb-Preset."""
    return f"{FEATURE_NR[art]}.{nr}"


def lies_kennung(text: str) -> tuple:
    """„4.2“ oder „4,2“ → ("farbe", 2). ValueError, wenn es so ein Preset nicht geben kann."""
    treffer = re.fullmatch(r"\s*(\d+)\s*[.,]\s*(\d+)\s*", str(text))
    if not treffer or int(treffer.group(1)) not in NR_FEATURE or not 1 <= int(treffer.group(2)) <= MAX_NR:
        raise ValueError(f"„{text}“ ist keine Preset-Nummer. Zum Beispiel: Preset 4.2 (4 = Color, 2 = zweites).")
    return NR_FEATURE[int(treffer.group(1))], int(treffer.group(2))


def pruefe_verweise(verweise) -> list:
    if not isinstance(verweise, dict) or not verweise:
        return ["presets ist eine Zuordnung Feature → Nummer, zum Beispiel {\"farbe\": 2}."]
    fehler = []
    for art, nr in verweise.items():
        if art not in PRESET_ARTEN:
            fehler.append(f"Preset-Feature {art!r} gibt es nicht.")
        elif not isinstance(nr, int) or isinstance(nr, bool) or not 1 <= nr <= MAX_NR:
            fehler.append(f"Preset-Nummer für {art} muss 1 bis {MAX_NR} sein.")
    return fehler


def nummerieren(presets: list) -> list:
    """Alte Presets (ohne Nummer) bekommen ihre Nummer im Pool ihres Features, in der alten Reihenfolge."""
    belegt: dict = {}
    for p in presets:
        if isinstance(p.get("nr"), int):
            belegt.setdefault(p["art"], set()).add(p["nr"])
    for p in presets:
        if not isinstance(p.get("nr"), int):
            p["nr"] = naechste_nr(presets, p["art"], belegt.get(p["art"], set()))
            belegt.setdefault(p["art"], set()).add(p["nr"])
    return presets


def naechste_nr(presets: list, art: str, belegt: Optional[set] = None) -> int:
    belegt = belegt if belegt is not None else {p["nr"] for p in presets if p.get("art") == art and isinstance(p.get("nr"), int)}
    nr = 1
    while nr in belegt:
        nr += 1
    return nr


def werte_fuer(preset: dict, geraet_id: str) -> dict:
    """Die Werte des Presets für ein Gerät: seine eigenen, sonst die des ersten Geräts im Preset."""
    werte = preset.get("werte") or {}
    if geraet_id in werte:
        return dict(werte[geraet_id])
    return dict(next(iter(werte.values()), {}))


def einsetzen(wert: dict, quelle: Optional[Quelle], geraet_id: str) -> dict:
    """Ein Wert aus Cue oder Programmer mit seinen Preset-Verweisen: Was jetzt im Preset steht, gilt."""
    verweise = wert.get("presets")
    if not quelle or not isinstance(verweise, dict):
        return wert
    neu = dict(wert)
    for art, nr in verweise.items():
        aus_preset = quelle(art, nr, geraet_id)
        if aus_preset is None:                     # Preset gelöscht: die Werte im Cue gelten
            continue
        for schluessel in PRESET_ARTEN.get(art, ()):
            neu.pop(schluessel, None)
        neu.update({k: v for k, v in aus_preset.items() if FEATURE_VON.get(k) == art})
    return neu


# Phaser kennen ihre Features unter anderen Namen (phaser.FEATURES): so heißen sie bei Presets und Filtern
PHASER_FEATURE = {"bewegung": "position", "helligkeit": "dimmer", "farbe": "farbe", "gobo": "gobo", "strahl": "strahl"}
OHNE_FEATURE = ("geraet", "gruppe", "zeit_s", "verzoegerung_s", "presets")


def pruefe_features(features) -> list:
    """Ein Filter: Liste von Features (dimmer, position, gobo, farbe, strahl), mindestens eins."""
    if not isinstance(features, list) or not features:
        return ["Ein Filter braucht mindestens ein Feature (Dimmer, Position, Gobo, Color, Beam)."]
    falsch = [f for f in features if f not in PRESET_ARTEN]
    return [f"Feature {f!r} gibt es nicht." for f in falsch]


def nur_features(wert: dict, features) -> dict:
    """Filter: nur die Werte dieser Features (Gerät, Gruppe und eigene Zeiten bleiben dabei).
    Leeres dict, wenn nichts übrig bleibt."""
    neu = {k: v for k, v in wert.items() if FEATURE_VON.get(k, "") in features or k in OHNE_FEATURE}
    if isinstance(neu.get("presets"), dict):
        verweise = {art: nr for art, nr in neu["presets"].items() if art in features}
        if verweise:
            neu["presets"] = verweise
        else:
            neu.pop("presets")
    return neu if any(k not in OHNE_FEATURE for k in neu) else {}
