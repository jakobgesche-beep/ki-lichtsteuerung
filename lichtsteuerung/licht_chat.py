"""Licht-Chat: Man beschreibt, was man will. Claude programmiert es: Looks und Abläufe (Sequenzen),
Fader-Belegung, Veranstaltungsprofile und ganze Song-Shows aus einer Probe-Aufnahme.

Die Grundregeln aus CLAUDE.md gelten hier besonders:
    Offline zuerst      Der Chat braucht Internet, die Show nicht. Ohne Internet oder ohne Schlüssel
                        versteht der Chat einfache Sätze selbst ("Spots blau, langsamer Kreis").
    Nichts geht live    Jeder Vorschlag erscheint nur in der 3D-Vorschau. Gespeichert, auf einen Fader
                        gelegt oder geladen wird er erst mit "Übernehmen". Es gibt kein Werkzeug, das live sendet.
    Alles wird geprüft  Jeder Vorschlag läuft durch dieselbe Prüfung wie alles, was man von Hand speichert.
                        Danach prüft die Show jedes Bild noch einmal (Strobo-Grenze, Publikum).
    Kein Key im Code    Der Schlüssel liegt in lokal.json im Datenordner (nie im Repository)
                        oder in der Umgebungsvariable ANTHROPIC_API_KEY.

Claude bekommt nur Lichtdaten (Gerätenamen, Gruppen, Positionen, Sequenzen) und Messwerte, nie Ton oder Bilder.

Wichtig für die Werkzeuge: Claude nimmt höchstens 16 Felder mit "Typ oder null" an. Deshalb sind Felder, die
man nicht immer braucht, einfach weglassbar (nicht in "required") statt null-bar.
"""
from __future__ import annotations

import copy
import json
import logging
import re
import threading
from typing import Optional

from . import presets as pr
from .farben import FARBNAMEN
from .ki import MODELL, Schluessel  # noqa: F401  (Schluessel: für ältere Importe)
from .profile import BEWEGUNGEN, pruefe_profil
from .pult import ANZAHL_EXECUTOREN, BEWEGUNGS_ARTEN, EBENEN, EFFEKT_ARTEN, ebene_von, pruefe_sequenz
from .speed import ANZAHL as SPEED_ANZAHL

RICHTUNGEN = ("vor", "zurueck", "pendel")
MATRICKS_FELDER = ("wings", "blocks", "groups", "interleave")

MAX_ANFRAGEN = 5               # höchstens so viele Anfragen an Claude pro Nachricht (Korrekturen eingeschlossen)
MAX_NACHRICHTEN = 40           # danach beginnt ein neues Gespräch (der Verlauf wird nie gekürzt oder geändert)
ZEITLIMIT_S = 90.0
MAX_UNIONEN = 16               # Grenze der API für Felder mit "Typ oder null" in strikten Werkzeugen


# --- Was Claude über die Bühne wissen muss -----------------------------------------------

def strobo_grenze(show) -> float:
    return min(3.0, show.grenzen.strobo_max_hz)


def welt(show) -> dict:
    """Gruppen, Geräte und ihre Fähigkeiten, Positionen, Farben: alles, was ein Vorschlag benutzen darf."""
    geraete = [show.faehigkeiten(g) | {"strobo": show.strobo_art(g)} for g in show.patch.geraete]
    gruppen = {}
    for gruppe in show.patch.gruppen():
        mitglieder = [g for g in geraete if gruppe in g["gruppen"]]
        gruppen[gruppe] = {
            "geraete": [f"{g['name']} (id {g['id']})" for g in mitglieder],
            "beweglich": any(g["beweglich"] for g in mitglieder),
            "farbe": sorted({g["farbe"] or "keine" for g in mitglieder}),
            "farbrad": sorted({f["name"] for g in mitglieder for f in g["farbrad"] if f.get("name")}),
            "gobos": sorted({x for g in mitglieder for x in g["gobos"]}),
            "strobo": sorted({g["strobo"] for g in mitglieder if g["strobo"]}),
        }
    pult = show.pult
    presets = [{"kennung": pr.kennung(p["art"], p["nr"]), "art": p["art"], "name": p.get("name") or ""}
               for p in pult.presets]
    speed = [{"nr": i["nr"], "name": i["name"], "quelle": i["quelle"], "tempo": i["tempo"], "stopp": i["stopp"]}
             for i in pult.speed.info(pult.musik_bpm, 0.0)]
    return {"gruppen": gruppen, "geraete": geraete, "positionen": list(show.positionen),
            "farben": list(FARBNAMEN), "effekte": EFFEKT_ARTEN, "strobo_max_hz": strobo_grenze(show),
            "presets": presets, "speed": speed,
            "phaser": [{"nr": e["nr"], "name": e.get("name") or f"Phaser {e['nr']}"} for e in pult.pools.liste("phaser")],
            "matricks": [{"nr": e["nr"], "name": e.get("name") or f"MAtricks {e['nr']}",
                          **{f: e[f] for f in MATRICKS_FELDER if e.get(f)}} for e in pult.pools.liste("matricks")]}


def _speed_text(sm: dict) -> str:
    quelle = "Musik" if sm["quelle"] == "musik" else "fest"
    tempo = "steht" if sm["stopp"] else f"{sm['tempo']:g} BPM"
    return f"{sm['nr']} {sm['name']} ({quelle}, {tempo})"


def welt_text(show) -> str:
    w = welt(show)
    zeilen = ["GERÄTE NACH GRUPPEN:"]
    for name, g in w["gruppen"].items():
        kann = []
        if "mischung" in g["farbe"]:
            kann.append("jede Farbe (RGB-Mischung)")
        if g["farbrad"]:
            kann.append("Farbrad: " + ", ".join(g["farbrad"]))
        if g["beweglich"]:
            kann.append("beweglich (Positionen und Bewegungs-Effekte)")
        if g["gobos"]:
            kann.append("Gobos: " + ", ".join(g["gobos"]))
        if "software" in g["strobo"] or "eingemessen" in g["strobo"]:
            kann.append("Strobo")
        zeilen.append(f"- Gruppe „{name}“: {', '.join(g['geraete'])}. Kann: {'; '.join(kann) or 'nur Helligkeit'}.")
    zeilen.append("POSITIONEN (nur diese Namen): " + (", ".join(w["positionen"]) or "keine"))
    zeilen.append("FARBEN (Namen) : " + ", ".join(w["farben"]) + " – oder jede Farbe als #rrggbb.")
    zeilen.append("EFFEKTE: " + ", ".join(f"{art} ({text})" for art, text in w["effekte"].items()))
    zeilen.append(f"STROBO: höchstens {w['strobo_max_hz']:g} Blitze pro Sekunde (feste Sicherheitsgrenze).")
    nach_art = {}
    for p in w["presets"]:
        nach_art.setdefault(p["art"], []).append(f"{p['kennung']} {p['name']}".strip())
    zeilen.append("PRESETS (Verweis im Wert: presets = [\"4.2\"]): " + ("; ".join(
        f"{pr.FEATURE_NR[art]} {pr.PRESET_NAMEN[art]}: {', '.join(liste)}"
        for art, liste in sorted(nach_art.items(), key=lambda a: pr.FEATURE_NR[a[0]])) or "keine"))
    zeilen.append("PHASER-POOL (im Effekt phaser = Nummer statt art): "
                  + (", ".join(f"{e['nr']} {e['name']}" for e in w["phaser"]) or "leer"))
    zeilen.append("SPEED-MASTER (im Effekt speed = Nummer): " + ", ".join(_speed_text(sm) for sm in w["speed"]))
    zeilen.append("MATRICKS-POOL: " + (", ".join(
        f"{e['nr']} {e['name']}" + (f" ({', '.join(f'{f} {e[f]}' for f in MATRICKS_FELDER if f in e)})"
                                    if any(f in e for f in MATRICKS_FELDER) else "")
        for e in w["matricks"]) or "leer") + " – im Effekt geht auch matricks = {wings, blocks, groups, interleave}.")
    return "\n".join(zeilen)


def stand_text(show) -> str:
    """Was sich laufend ändert (Sequenzen, Fader, Songs, Profile). Kommt mit jeder Nachricht, nicht in den Systemtext."""
    pult = show.pult
    sequenzen = []
    for name in pult.sequenzen.namen():
        sequenz = pult.sequenzen.lesen(name) or {"cues": []}
        sequenzen.append(f"„{name}“ ({len(sequenz.get('cues', []))} Cues{', Song' if sequenz.get('zeitcode') else ''})")
    belegt = [f"{e.nummer}: {pult.anzeigename(e)}" for e in pult.executoren if e.art]
    songs = []
    for name in show.proben.namen():
        probe = show.proben.lesen(name) or {}
        songs.append(f"„{name}“ ({round(probe.get('dauer_s') or 0)} s, {round(probe.get('tempo_bpm') or 0)} BPM, "
                     f"{len(probe.get('teile') or [])} Teile)")
    return ("[Stand jetzt] Sequenzen: " + (", ".join(sequenzen) or "keine")
            + ". Belegte Fader: " + (", ".join(belegt) or "keine") + f". Fader gibt es 1 bis {ANZAHL_EXECUTOREN}."
            + " Proben-Aufnahmen (Songs): " + (", ".join(songs) or "keine")
            + f". Profile: {', '.join(show.profile.namen()) or 'keine'}. Aktives Profil: „{show.profil['name']}“.")


SYSTEMTEXT = """Du bist der Licht-Assistent der Technik-AG einer Schule. Du hilfst nur beim Programmieren von Licht \
(Looks, Cues, Sequenzen, Fader, Profile, Song-Shows) für die Geräte unten. Bei allen anderen Themen antwortest du: \
„Da kann ich nicht helfen, ich mache nur Licht.“

Deine Werkzeuge (keins schaltet etwas live, alles landet erst in der Vorschau; der Mensch drückt „Übernehmen“ \
oder holt eine Szene „In den Programmer“, passt sie dort am Pult an und speichert sie selbst mit Store auf einen Fader):
- vorschlag_machen: ein Look oder Ablauf als Sequenz mit Cues, auf Wunsch für einen Fader.
- sequenz_lesen: eine vorhandene Sequenz lesen, bevor du sie änderst.
- fader_belegen: eine vorhandene Sequenz auf einen Fader legen oder einen Fader frei machen.
- profil_vorschlagen: ein Veranstaltungsprofil (Grenzen für die Automatik am Abend).
- song_show_entwerfen: die komplette Lichtshow für einen Song aus seiner Probe-Aufnahme. Das macht ein eigener \
Lichtdesign-Schritt, der die Aufnahme Takt für Takt kennt. Gib ihm die Wünsche des Menschen mit (auch Änderungen an \
einer vorhandenen Song-Show, zum Beispiel „im Refrain mehr Rot, im Solo Strobo“).

So arbeitest du:
- Eine Sequenz hat einen oder mehrere Cues. Ein Look für einen Fader ist meistens eine Sequenz mit einem Cue. \
Mehrere Cues nur für Abläufe („erst blau, nach 4 Sekunden rot“: folgen_s = 4 im ersten Cue).
- Tracking: Was ein Cue nicht ändert, bleibt aus dem vorigen Cue stehen. Effekte gelten nur in dem Cue, in dem sie stehen.
- Benutze Gruppen. Ein einzelnes Gerät (geraet = id) nur, wenn es ausdrücklich gemeint ist. Pro Gruppe ein \
Eintrag in werte mit allen Eigenschaften (helligkeit, farbe, position ...).
- Felder, die du nicht brauchst, lässt du einfach weg.
- Pro Antwort höchstens EIN Vorschlag (vorschlag_machen, fader_belegen, profil_vorschlagen oder \
song_show_entwerfen). Der Mensch übernimmt oder verwirft ihn; was er gemacht hat, steht in der nächsten Nachricht.
- Soll etwas schneller, langsamer, größer oder kleiner werden, setze beats bzw. groesse ausdrücklich neu \
(schneller heißt: weniger beats).
- helligkeit 0 bis 1. farbe nur Namen aus der Liste oder #rrggbb. position nur Namen aus der Liste und nur für \
bewegliche Gruppen. gobo nur Namen, die die Gruppe hat. strobo_hz nur für Gruppen mit Strobo und nie über der Grenze. \
zeit_s ist die Überblendzeit in Sekunden.
- Effekte: ohne tempo laufen sie im Tempo der Musik (meistens richtig). beats = Beats pro Runde (4 ist ein Takt, \
8 oder 16 ist ruhig). Bewegungs-Effekte (kreis, acht, schwenk, nicken, publikum, ballyhoo, faecher, kreuzen) nur \
für bewegliche Gruppen. farbwechsel braucht eine Liste farben. dimmer_welle und dimmer_puls brauchen eine Helligkeit \
über 0 im selben Cue.
- Bewegen wie an der grandMA: Jeder Kopf hat seinen eigenen Weg, nicht alle auf einen Punkt. Drei Dinge bestimmen \
das Bild:
  ebene = wo die Bewegung läuft: buehne (Lichtmuster auf dem Bühnenboden, zum Beispiel um die Band), publikum \
(die Strahlen fliegen durch den Saal knapp über die Köpfe bis an die hintere Wand – das ist der Konzert-Look; das \
Programm hält jeden Strahl samt Kegel automatisch über Kopfhöhe, niemand wird geblendet) oder raum (hoch in den Saal, \
an die Decke). Ohne ebene: kreis, acht, schwenk, nicken auf der Bühne; publikum, ballyhoo, faecher, kreuzen über dem \
Publikum.
  faecher = 0 bis 1, wie weit die Köpfe über die Breite verteilt sind (0 alle auf eine Mitte, 1 ganz auseinander; \
über dem Publikum ohne Angabe 0,7).
  verteilung = 0 bis 1, zeitlicher Versatz zwischen den Köpfen (0 alle gleich, 0,5 bei zwei Köpfen gespiegelt, \
1 jeder anders). Bei Wellen über viele Köpfe 0,3 bis 0,6.
  Arten über dem Publikum: publikum (Strahlen schwenken über die Köpfe), ballyhoo (wild in großen Bögen durch den \
Raum, für Höhepunkte), faecher (Strahlen gehen auf und zu), kreuzen (Schere: linke und rechte Köpfe kreuzen sich).
- „durchs Publikum“, „über die Leute“, „in den Saal“, „schweifen“, „Strahlen“, „Konzert“, „Stadion“: ebene publikum. \
„an die Decke“, „nach oben“, „Himmel“: ebene raum. Auf der Bühne bleiben nur, wenn es um die Bühne, die Band oder eine \
Position geht. Strahlen in der Luft sieht man nur mit Nebel/Dunst – sag das kurz dazu, wenn es passt.
- Ruhige Musik: ruhig und schön (wenige Farben, weiche Überblendungen, langsame Bewegung). Laute Musik, Refrain, \
Solo, Höhepunkt: kräftig (schneller Puls, Bewegung, kurze weiße Akzente). Strobo nur, wenn es gewünscht ist oder \
zu einem Höhepunkt passt, und nie über der Grenze.
- Soll eine vorhandene Sequenz geändert werden, lies sie zuerst mit sequenz_lesen. Im Vorschlag dann derselbe Name \
und ersetzt = true. Eine Song-Show (Sequenz mit „Song“) änderst du mit song_show_entwerfen, nicht mit vorschlag_machen.
- Nennt der Mensch einen Fader, setze fader auf diese Nummer. Sonst lass fader weg (der Mensch wählt beim Übernehmen).
- Szenen für Fader (wie beim spontanen Fahren am grandMA, „Busking“): eine Sequenz mit EINEM Cue, helligkeit 1, kurzer Name (höchstens 14 Zeichen, zum Beispiel „Wirbel Bunt“), zeit_s 0 bis 0,5 bei kräftigen Szenen, 1 bis 3 bei ruhigen. Der Fader regelt dann die Helligkeit, die Taste startet sie.
- „Wild“, „drehen“, „wirbeln“, „Party“: ballyhoo über dem Publikum (oder kreis/acht auf der Bühne) mit groesse 0,7 bis 1, beats 2 bis 4 und verteilung 0,5 bis 1 (dann laufen die Köpfe versetzt, das sieht nach mehr aus). Dazu farbwechsel mit 3 bis 6 kräftigen Farben und beats 1 bis 2, auf Wunsch dimmer_puls mit beats 1 und tiefe 0,6 bis 0,8, bei Spots gobo_drehung.
- Mit zwei Köpfen: kreuzen, faecher und Gegenbewegung wirken stark (verteilung 0,5 = Gegenbewegung bei zwei Geräten).
- Refrain, Solo, Höhepunkt: Strahlen über dem Publikum (publikum mit beats 4 bis 8, kreuzen, ballyhoo mit beats 2 bis 4). \
Ruhige Songs: langsam über dem Publikum (publikum, beats 16 bis 32, groesse 0,4 bis 0,6) oder ruhig auf der Bühne. Farb-PARs in einer Gegenfarbe zu den Spots, oder als Puls im Takt.
- Ruhig, „Ballade“, „schön“: beats 16 bis 32, groesse 0,2 bis 0,4, ein bis zwei Farben, keine Gobo-Drehung.
- Wie am Profi-Pult (der Mensch kennt die Begriffe von der grandMA3):
  Presets: Steht eine Farbe, Position, ein Gobo oder ein Strahl schon als Preset in der Liste PRESETS, nimm den Verweis (presets = ["4.2"]) statt den Wert selbst. Dann ändert ein Update am Preset alle Cues, die es benutzen. Pro Feature höchstens ein Verweis; 1 = Dimmer, 2 = Position, 3 = Gobo, 4 = Color, 5 = Beam.
  Phaser: Statt einer eingebauten Form (art) geht ein Phaser aus dem PHASER-POOL (phaser = Nummer, dann ohne art). groesse, beats, phase, breite und richtung im Effekt gehen vor dem, was im Pool steht.
  Speed-Master: speed = 1 bis 5 lässt einen Effekt an diesem Speed-Master laufen (dann macht ein Fader alle Effekte darauf zusammen schneller oder langsamer). Speed 1 folgt der Musik. Ohne speed: Musik.
  Phase und MAtricks: phase = [von, bis] in Grad verteilt den Effekt über die Geräte in ihrer Reihenfolge: [0, 360] ist eine Welle durch alle, [0, 0] alle gleich, [0, 180] zwei Hälften gegeneinander. phase geht vor verteilung. matricks: wings 2 spiegelt die Reihe (von außen nach innen und zurück), blocks fasst so viele Geräte zusammen, groups fängt nach so vielen Geräten von vorn an, interleave nimmt jedes n-te Gerät.
  breite (Width, 0,05 bis 1): so viel einer Runde ist an. Ein Dimmer-Chase „eine Lampe nach der anderen“ hat breite = 1 / Anzahl Geräte. richtung: vor, zurueck oder pendel (hin und her).
- Meldet die Prüfung Fehler, korrigiere den Vorschlag und rufe das Werkzeug noch einmal auf.
- Fehlt dir eine wichtige Angabe, frag kurz nach. Antworte immer kurz, in einfachem Deutsch und in der du-Form. \
Der Mensch tippt schnell und macht Tippfehler: Rate wohlwollend, was gemeint ist.
"""


def _feld(typ: str, text: str) -> dict:
    return {"type": typ, "description": text}


def werkzeuge() -> list:
    """Die Werkzeuge des Chats. Keins schaltet etwas live; alles landet als Vorschlag in der Vorschau."""
    wert = {"type": "object", "additionalProperties": False, "required": ["gruppe"], "properties": {
        "gruppe": _feld("string", "Gruppe aus der Liste (bei einem einzelnen Gerät dessen Gruppe)"),
        "geraet": _feld("string", "Geräte-id, nur für ein einzelnes, ausdrücklich genanntes Gerät"),
        "helligkeit": _feld("number", "0 bis 1"),
        "farbe": _feld("string", "Farbname aus der Liste oder #rrggbb"),
        "position": _feld("string", "benannte Position, nur für bewegliche Gruppen"),
        "gobo": _feld("string", "Gobo-Name, den die Gruppe hat, zum Beispiel Offen"),
        "gobo_drehung": _feld("number", "-1 bis 1, Vorzeichen ist die Richtung"),
        "strobo_hz": _feld("number", "Blitze pro Sekunde, nie über der Grenze"),
        "presets": {"type": "array", "items": {"type": "string"},
                    "description": "Preset-Verweise aus der Liste PRESETS, zum Beispiel [\"4.2\"] (Color 2); "
                                   "höchstens einer pro Feature"},
    }}
    effekt = {"type": "object", "additionalProperties": False, "required": ["gruppe", "beats"], "properties": {
        "art": {"type": "string", "enum": list(EFFEKT_ARTEN),
                "description": "eingebaute Form; weglassen, wenn phaser gesetzt ist"},
        "phaser": _feld("integer", "Nummer aus dem PHASER-POOL statt einer Form (art)"),
        "speed": _feld("integer", f"Speed-Master 1 bis {SPEED_ANZAHL}; 1 folgt der Musik"),
        "phase": {"type": "array", "items": {"type": "number"},
                  "description": "[von, bis] in Grad über die Geräte, zum Beispiel [0, 360] (geht vor verteilung)"},
        "breite": _feld("number", "Width 0.05 bis 1: so viel einer Runde ist an"),
        "richtung": {"type": "string", "enum": list(RICHTUNGEN)},
        "matricks": {"type": "object", "additionalProperties": False,
                     "description": "wie die Phase über die Geräte verteilt wird",
                     "properties": {f: _feld("integer", text) for f, text in (
                         ("wings", "2 = Reihe gespiegelt (außen nach innen)"),
                         ("blocks", "so viele Geräte nebeneinander wie eins"),
                         ("groups", "nach so vielen Geräten von vorn"),
                         ("interleave", "jedes n-te Gerät gehört zusammen"))}},
        "gruppe": _feld("string", "Gruppe, auf der der Effekt läuft"),
        "groesse": _feld("number", "0 bis 1, Größe der Bewegung (0.3 klein, 0.5 mittel, 0.8 groß)"),
        "beats": _feld("number", "Beats pro Runde: 1 = jeder Schlag (Puls), 4 = ein Takt (schnell), 8 = mittel, "
                                 "16 = langsam, 32 = sehr langsam"),
        "verteilung": _feld("number", "0 bis 1, Versatz zwischen den Geräten"),
        "tempo": _feld("number", "feste BPM (10 bis 300); weglassen heißt im Tempo der Musik"),
        "tiefe": _feld("number", "nur Dimmer-Effekte: 0 bis 1, wie weit es dunkler wird"),
        "farben": {"type": "array", "items": {"type": "string"}, "description": "nur farbwechsel: Farbnamen oder #rrggbb"},
        "mitte": _feld("string", "benannte Position als Mittelpunkt der Bewegung"),
        "ebene": {"type": "string", "enum": list(EBENEN),
                  "description": "wo die Bewegung läuft: buehne (Boden), publikum (über die Köpfe durch den Saal), "
                                 "raum (hoch, an die Decke)"},
        "faecher": _feld("number", "0 bis 1, wie weit die Köpfe über die Breite verteilt sind (0 alle auf eine Mitte)"),
    }}
    cue = {"type": "object", "additionalProperties": False, "required": ["name", "zeit_s", "werte", "effekte"],
           "properties": {
               "name": _feld("string", "kurzer Name des Cues"),
               "zeit_s": _feld("number", "Überblendzeit in Sekunden"),
               "folgen_s": _feld("number", "nur für Abläufe: geht nach der Überblendung und so vielen Sekunden von "
                                           "selbst zum nächsten Cue; weglassen heißt: wartet auf Go"),
               "werte": {"type": "array", "items": wert},
               "effekte": {"type": "array", "items": effekt},
           }}
    vorschlag = {"type": "object", "additionalProperties": False, "required": ["name", "erklaerung", "cues"],
                 "properties": {
                     "name": _feld("string", "kurzer Name der Sequenz, steht auf dem Fader"),
                     "erklaerung": _feld("string", "ein bis zwei Sätze für den Menschen: was man sehen wird"),
                     "fader": _feld("integer", f"Fader 1 bis {ANZAHL_EXECUTOREN}, nur wenn der Mensch einen genannt hat"),
                     "ersetzt": _feld("boolean", "true, wenn eine vorhandene Sequenz geändert wird"),
                     "cues": {"type": "array", "items": cue},
                 }}
    grundlicht = {"type": "object", "additionalProperties": False, "required": ["gruppe", "farbe", "helligkeit"],
                  "properties": {"gruppe": _feld("string", "Gruppe aus der Liste"),
                                 "farbe": _feld("string", "Farbname oder #rrggbb"),
                                 "helligkeit": _feld("number", "0 bis 1"),
                                 "position": _feld("string", "benannte Position, nur für bewegliche Gruppen")}}
    profil = {"type": "object", "additionalProperties": False,
              "required": ["name", "erklaerung", "palette", "max_helligkeit", "bewegung", "beat_reaktion",
                           "strobo_blitze_pro_s", "hazer", "grundlicht"],
              "properties": {
                  "name": _feld("string", "Name des Profils, zum Beispiel Weihnachtskonzert"),
                  "erklaerung": _feld("string", "ein bis zwei Sätze für den Menschen"),
                  "palette": {"type": "array", "items": {"type": "string"},
                              "description": "2 bis 5 Farbnamen, die an dem Abend vorkommen dürfen"},
                  "max_helligkeit": _feld("number", "0 bis 1"),
                  "bewegung": {"type": "string", "enum": list(BEWEGUNGEN)},
                  "beat_reaktion": _feld("number", "0 (Automatik aus) bis 1 (stark im Beat)"),
                  "strobo_blitze_pro_s": _feld("number", "0 heißt Strobo aus; sonst höchstens so viele Blitze pro "
                                                         "Sekunde (die feste Sicherheitsgrenze gilt trotzdem)"),
                  "strobo_dauer_s": _feld("number", "wie lange der Strobo am Stück blitzen darf (Sekunden)"),
                  "hazer": _feld("boolean", "Nebel erlaubt"),
                  "grundlicht": {"type": "array", "items": grundlicht,
                                 "description": "das ruhige Licht für leise Stellen, Reden und als sicherer Rückfall"},
                  "hinweise_ki": _feld("string", "Wünsche für das KI-Lichtdesign der Songs in einem Satz, zum Beispiel "
                                                 "„bei Soli richtig knallen, sonst ruhig“"),
              }}
    return [
        {"name": "vorschlag_machen", "strict": True, "input_schema": vorschlag,
         "description": "Legt einen Vorschlag (Sequenz mit Cues) in die Vorschau. Nichts geht live und nichts wird "
                        "gespeichert, bis der Mensch Übernehmen drückt. Gibt Prüf-Fehler zurück, falls etwas nicht passt."},
        {"name": "sequenz_lesen", "strict": True,
         "input_schema": {"type": "object", "additionalProperties": False,
                          "properties": {"name": {"type": "string"}}, "required": ["name"]},
         "description": "Liest eine vorhandene Sequenz mit allen Cues, zum Beispiel bevor sie geändert wird. "
                        "Bei Song-Shows auch die Songteile mit ihren Zeiten."},
        {"name": "fader_belegen", "strict": True,
         "input_schema": {"type": "object", "additionalProperties": False, "required": ["fader", "sequenz"],
                          "properties": {
                              "fader": _feld("integer", f"Fader 1 bis {ANZAHL_EXECUTOREN}"),
                              "sequenz": _feld("string", "Name einer vorhandenen Sequenz; leer heißt: Fader frei machen")}},
         "description": "Schlägt vor, eine vorhandene Sequenz auf einen Fader zu legen (oder ihn frei zu machen). "
                        "Gilt erst, wenn der Mensch Übernehmen drückt."},
        {"name": "profil_vorschlagen", "strict": True, "input_schema": profil,
         "description": "Legt ein Veranstaltungsprofil als Vorschlag an. Es legt die Grenzen fest, in denen "
                        "die Automatik am Abend arbeitet. Gespeichert (und auf Wunsch geladen) wird es erst "
                        "mit Übernehmen."},
        {"name": "song_show_entwerfen", "strict": True,
         "input_schema": {"type": "object", "additionalProperties": False, "required": ["probe"],
                          "properties": {
                              "probe": _feld("string", "Name der Probe-Aufnahme (siehe Stand jetzt)"),
                              "songtitel": _feld("string", "Titel und Interpret, falls bekannt"),
                              "wuensche": _feld("string", "Wünsche des Menschen für das Licht, so genau wie möglich")}},
         "description": "Entwirft die komplette Lichtshow für einen Song aus seiner Probe-Aufnahme (Songteile, "
                        "Looks, Akzente auf den großen Schlägen). Dauert bis zu zwei Minuten. Das Ergebnis liegt "
                        "als Vorschlag in der Vorschau."},
    ]


def unionen(schema) -> int:
    """Zählt Felder mit mehreren Typen (anyOf oder Typ-Liste). Claude erlaubt höchstens 16 pro Anfrage."""
    if isinstance(schema, dict):
        eigene = 1 if ("anyOf" in schema or isinstance(schema.get("type"), list)) else 0
        return eigene + sum(unionen(wert) for wert in schema.values())
    if isinstance(schema, list):
        return sum(unionen(wert) for wert in schema)
    return 0


# --- Vorschlag umwandeln und prüfen ---------------------------------------------------

def _zahl(wert, standard=None):
    return wert if isinstance(wert, (int, float)) and not isinstance(wert, bool) else standard


def aus_vorschlag(eingabe: dict) -> dict:
    """Macht aus dem Werkzeug-Aufruf eine Sequenz, wie sie das Pult speichert (ohne leere Felder)."""
    cues = []
    for c in eingabe.get("cues") or []:
        if not isinstance(c, dict):
            continue
        werte, nach_ziel = [], {}
        for w in c.get("werte") or []:
            if not isinstance(w, dict):
                continue
            wert = {k: v for k, v in w.items() if v is not None and v != "" and k != "presets"}
            verweise, falsch = _verweise(w.get("presets"))
            if verweise:
                wert["presets"] = verweise
            if falsch:
                wert["presets_falsch"] = falsch           # meldet pruefen(); so wird nie etwas gespeichert
            if wert.get("geraet"):
                wert.pop("gruppe", None)          # ein einzelnes Gerät: die Gruppe war nur zur Orientierung
            ziel = ("geraet", wert["geraet"]) if wert.get("geraet") else ("gruppe", wert.get("gruppe"))
            if ziel in nach_ziel:
                nach_ziel[ziel].update(wert)      # zwei Einträge für dieselbe Gruppe: zu einem zusammenlegen
                continue
            nach_ziel[ziel] = wert
            werte.append(wert)
        effekte = []
        for e in c.get("effekte") or []:
            if not isinstance(e, dict):
                continue
            tempo = _zahl(e.get("tempo"))
            effekt = {"ziel": {"gruppe": e.get("gruppe")}, "tempo": "musik" if tempo is None else tempo}
            if e.get("art"):
                effekt["art"] = e["art"]
            if e.get("phaser") is not None and e.get("phaser") != "":
                effekt["phaser"] = str(e["phaser"])
            for feld in ("groesse", "beats", "verteilung", "tiefe", "farben", "mitte", "ebene", "faecher",
                         "speed", "phase", "breite", "richtung"):
                if e.get(feld) is not None and e.get(feld) != "":
                    effekt[feld] = e[feld]
            matricks = {f: v for f, v in (e.get("matricks") or {}).items() if f in MATRICKS_FELDER and v}
            if matricks:
                effekt["matricks"] = matricks
            effekte.append(effekt)
        cues.append({"name": str(c.get("name") or "Cue").strip()[:60], "zeit_s": _zahl(c.get("zeit_s"), 2.0),
                     "folgen_s": _zahl(c.get("folgen_s")), "werte": werte, "effekte": effekte})
    return {"name": str(eingabe.get("name") or "").strip()[:40], "cues": cues}


def _verweise(liste) -> tuple:
    """["4.2", "2.1"] → ({"farbe": 2, "position": 1}, [falsche Angaben])."""
    verweise, falsch = {}, []
    for text in liste if isinstance(liste, list) else []:
        try:
            art, nr = pr.lies_kennung(str(text))
        except ValueError:
            falsch.append(str(text))
            continue
        if art in verweise:
            falsch.append(f"{text} (schon ein {pr.PRESET_NAMEN[art]}-Preset)")
            continue
        verweise[art] = nr
    return verweise, falsch


def presets_einsetzen(show, sequenz: dict) -> None:
    """Werte mit Preset-Verweis bekommen auch die Werte, die jetzt im Preset stehen (wie am Pult: Der Verweis gilt,
    die Werte stehen trotzdem mit im Cue – so bleibt der Cue, falls das Preset gelöscht wird)."""
    for cue in sequenz.get("cues", []):
        for wert in cue.get("werte", []):
            verweise = wert.get("presets")
            if not isinstance(verweise, dict):
                continue
            if wert.get("geraet"):
                ids = [wert["geraet"]]
            else:
                ids = [g["id"] for g in show.patch.in_gruppe(wert.get("gruppe"))] if wert.get("gruppe") else []
            for art, nr in verweise.items():
                preset = show.pult.preset_finden(art, nr)
                if preset is None or not ids:
                    continue
                for schluessel, w in pr.werte_fuer(preset, ids[0]).items():
                    if pr.FEATURE_VON.get(schluessel) == art and schluessel not in wert:
                        wert[schluessel] = copy.deepcopy(w)


def profil_aus_vorschlag(eingabe: dict, grenzen) -> dict:
    """Macht aus dem Werkzeug-Aufruf ein Profil im Format von profile/*.json."""
    blitze = _zahl(eingabe.get("strobo_blitze_pro_s"), 0.0) or 0.0
    strobo = "aus" if blitze <= 0 else {
        "max_blitze_pro_sekunde": round(min(float(blitze), grenzen.strobo_max_hz), 2),
        "max_dauer_s": round(min(float(_zahl(eingabe.get("strobo_dauer_s"), 5.0) or 5.0), grenzen.strobo_max_dauer_s), 1)}
    werte = []
    for w in eingabe.get("grundlicht") or []:
        if isinstance(w, dict):
            werte.append({k: v for k, v in w.items() if v is not None and v != ""})
    profil = {"name": str(eingabe.get("name") or "").strip()[:40],
              "palette": [str(f) for f in eingabe.get("palette") or []][:6],
              "max_helligkeit": _zahl(eingabe.get("max_helligkeit"), 0.8),
              "bewegung": eingabe.get("bewegung"), "beat_reaktion": _zahl(eingabe.get("beat_reaktion"), 0.5),
              "strobo": strobo, "hazer": bool(eingabe.get("hazer")), "grundlicht": {"werte": werte},
              "_hinweis": "Vom Licht-Chat vorgeschlagen und vom Menschen übernommen."}
    hinweise = str(eingabe.get("hinweise_ki") or "").strip()
    if hinweise:
        profil["hinweise_ki"] = hinweise[:300]
    return profil


def pruefen(show, sequenz: dict, fader: Optional[int] = None) -> list:
    """Alle Prüfungen fürs Speichern, dazu was nur hier wichtig ist (Strobo, Gobos, Bewegung)."""
    fehler = []
    if not sequenz.get("cues"):
        fehler.append("Der Vorschlag hat keinen Cue.")
    if len(sequenz.get("cues", [])) > 40:
        fehler.append("Höchstens 40 Cues.")
    if fader is not None and not 1 <= int(fader) <= ANZAHL_EXECUTOREN:
        fehler.append(f"Fader {fader} gibt es nicht (1 bis {ANZAHL_EXECUTOREN}).")
    fehler += pruefe_sequenz(sequenz, show.patch, show.positionen)
    w = welt(show)
    grenze = w["strobo_max_hz"]
    vorhandene_presets = {p["kennung"] for p in w["presets"]}
    for nummer, cue in enumerate(sequenz.get("cues", []), start=1):
        for feld, oben in (("zeit_s", 60.0), ("folgen_s", 600.0)):
            wert = cue.get(feld)
            if isinstance(wert, (int, float)) and wert > oben:
                fehler.append(f"Cue {nummer}: {feld} höchstens {oben:g} Sekunden.")
        for wert in cue.get("werte", []):
            gruppe = w["gruppen"].get(wert.get("gruppe"))
            for text in wert.get("presets_falsch", []):
                fehler.append(f"Cue {nummer}: „{text}“ ist kein Preset-Verweis. So geht es: \"4.2\" (4 = Color, 2 = zweites).")
            for art, nr in (wert.get("presets") or {}).items() if isinstance(wert.get("presets"), dict) else ():
                if pr.kennung(art, nr) not in vorhandene_presets:
                    fehler.append(f"Cue {nummer}: Preset {pr.kennung(art, nr)} gibt es nicht. Vorhanden: "
                                  f"{', '.join(sorted(vorhandene_presets)) or 'keine'}.")
                elif art == "position" and gruppe is not None and not gruppe["beweglich"]:
                    fehler.append(f"Cue {nummer}: Die Gruppe {wert['gruppe']} bewegt sich nicht, Position geht nicht.")
            if wert.get("strobo_hz", 0) > grenze:
                fehler.append(f"Cue {nummer}: strobo_hz höchstens {grenze:g} (Sicherheitsgrenze).")
            if gruppe is None:
                continue
            if "gobo" in wert and wert["gobo"] not in gruppe["gobos"] + ["Offen"]:
                fehler.append(f"Cue {nummer}: Gobo „{wert['gobo']}“ hat die Gruppe {wert['gruppe']} nicht. "
                              f"Möglich: {', '.join(gruppe['gobos']) or 'keine'}.")
            if ("position" in wert or "punkt" in wert) and not gruppe["beweglich"]:
                fehler.append(f"Cue {nummer}: Die Gruppe {wert['gruppe']} bewegt sich nicht, Position geht nicht.")
        for effekt in cue.get("effekte", []):
            gruppe = w["gruppen"].get(effekt.get("ziel", {}).get("gruppe"))
            if not effekt.get("art") and "phaser" not in effekt:
                fehler.append(f"Cue {nummer}: Ein Effekt braucht art (eingebaute Form) oder phaser (Nummer im Pool).")
            if effekt.get("art") and "phaser" in effekt:
                fehler.append(f"Cue {nummer}: Ein Effekt hat entweder art oder phaser, nicht beides.")
            if "phaser" in effekt and str(effekt["phaser"]) not in {str(e["nr"]) for e in w["phaser"]}:
                fehler.append(f"Cue {nummer}: Phaser {effekt['phaser']} gibt es im Pool nicht. Vorhanden: "
                              f"{', '.join(str(e['nr']) for e in w['phaser']) or 'keiner'}.")
            if gruppe is not None and effekt.get("art") in BEWEGUNGS_ARTEN and not gruppe["beweglich"]:
                fehler.append(f"Cue {nummer}: {effekt['art']} geht nur mit beweglichen Geräten.")
            if effekt.get("art") == "farbwechsel" and not effekt.get("farben"):
                fehler.append(f"Cue {nummer}: farbwechsel braucht eine Liste farben.")
            if "mitte" in effekt and effekt["mitte"] not in show.positionen:
                fehler.append(f"Cue {nummer}: Position „{effekt['mitte']}“ gibt es nicht.")
    return list(dict.fromkeys(fehler))


# --- Ohne Internet: einfache Sätze selbst verstehen ---------------------------------------

def _grundform(text: str) -> str:
    text = text.lower()
    for alt, neu in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(alt, neu)
    return text


GRUPPEN_WOERTER = [
    (("spot", "spots", "moving", "movingheads", "koepfe", "kopf", "koepfen", "heads"), ("Spots", "Frontlicht")),
    (("frontlicht", "front"), ("Frontlicht", "Spots")),
    (("par", "pars", "farb-pars", "farbpars", "wash", "boden", "farblicht"), ("Farb-PARs",)),
    (("strobo", "stroboskop", "strobe", "blitzer"), ("Strobo",)),
    (("effektlicht",), ("Effektlicht",)),
]
FARB_WOERTER = {
    "rot": "rot", "rote": "rot", "roten": "rot", "gruen": "gruen", "gruene": "gruen", "gruenen": "gruen",
    "blau": "blau", "blaue": "blau", "blauen": "blau", "weiss": "weiss", "weisse": "weiss", "weissen": "weiss",
    "warmweiss": "warmweiss", "warm": "warmweiss", "gold": "gold", "golden": "gold", "goldene": "gold",
    "orange": "orange", "gelb": "gelb", "gelbe": "gelb", "pink": "pink", "rosa": "pink", "magenta": "pink",
    "lila": "lila", "violett": "lila", "purpur": "lila", "cyan": "cyan", "tuerkis": "cyan", "hellblau": "hellblau",
}
EFFEKT_WOERTER = {
    "kreis": "kreis", "kreise": "kreis", "kreisen": "kreis", "kreisend": "kreis", "acht": "acht",
    "schwenk": "schwenk", "schwenken": "schwenk", "schwenkt": "schwenk", "nicken": "nicken", "nickt": "nicken",
    "publikum": "publikum", "welle": "dimmer_welle", "atmen": "dimmer_welle", "atmet": "dimmer_welle",
    "wabern": "dimmer_welle", "puls": "dimmer_puls", "pulsieren": "dimmer_puls", "pulsiert": "dimmer_puls",
    "pulsierend": "dimmer_puls", "beat": "dimmer_puls", "takt": "dimmer_puls", "farbwechsel": "farbwechsel",
    "wechsel": "farbwechsel", "wechseln": "farbwechsel", "bunt": "farbwechsel", "regenbogen": "farbwechsel",
    "schweifen": "publikum", "schweift": "publikum", "schweifend": "publikum", "sweep": "publikum",
    "ballyhoo": "ballyhoo", "faecher": "faecher", "faechern": "faecher", "faechert": "faecher",
    "kreuzen": "kreuzen", "kreuzt": "kreuzen", "kreuzend": "kreuzen", "schere": "kreuzen", "scheren": "kreuzen",
}
# Wo die Köpfe hinzeigen: über das Publikum (bis an die hintere Wand, immer über Kopfhöhe) oder hoch in den Raum
EBENE_WOERTER = {
    "publikum": "publikum", "saal": "publikum", "leute": "publikum", "koepfe": "publikum", "koepfen": "publikum",
    "zuschauer": "publikum", "zuschauern": "publikum", "halle": "publikum", "aula": "publikum",
    "schweifen": "publikum", "schweift": "publikum", "schweifend": "publikum", "strahlen": "publikum",
    "konzert": "publikum", "stadion": "publikum",
    "decke": "raum", "himmel": "raum", "oben": "raum", "hoch": "raum", "raum": "raum",
}
EFFEKT_STAEMME = (("kreis", "kreis"), ("schwenk", "schwenk"), ("pulsier", "dimmer_puls"), ("farbwechsel", "farbwechsel"))


def _effekt_art(wort: str) -> Optional[str]:
    """kreisen, kreisend, Kreise ... -> kreis"""
    if wort in EFFEKT_WOERTER:
        return EFFEKT_WOERTER[wort]
    return next((art for stamm, art in EFFEKT_STAEMME if wort.startswith(stamm)), None)


BEISPIELE = ("„Spots blau, langsamer Kreis“, „PARs rot, pulsieren im Beat“, „alles warmweiß 60 %“, "
             "„Party mit Strobo auf Fader 3“, „alle Lichter wirbeln durcheinander“, „ruhige Ballade“")


def _abdeckende_gruppen(show, gruppen: list) -> list:
    """Für "alles": so wenige Gruppen wie nötig, ohne doppelte Geräte (Frontlicht steckt zum Beispiel in Spots)."""
    gedeckt, auswahl = set(), []
    for gruppe in sorted(gruppen, key=lambda g: -len(show.patch.in_gruppe(g))):
        ids = {g["id"] for g in show.patch.in_gruppe(gruppe)}
        if ids - gedeckt:
            auswahl.append(gruppe)
            gedeckt |= ids
    return auswahl


# Stile: ein Wort, ein ganzer Look (Farben, Bewegung der Köpfe, was die PARs machen)
STILE = {
    "pop": {"name": "Pop", "farben": ["pink", "cyan"], "bewegung": "acht", "beats": 8, "pars": "puls"},
    "rock": {"name": "Rock", "farben": ["rot", "weiss"], "bewegung": "schwenk", "beats": 8, "pars": "puls"},
    "party": {"name": "Party", "farben": ["pink", "cyan", "lila", "gelb"], "bewegung": "kreis", "beats": 4,
              "pars": "wechsel", "durcheinander": True},
    "ballade": {"name": "Ballade", "farben": ["warmweiss", "gold"], "bewegung": None, "beats": 16, "pars": "welle",
                "hell": 0.7},
    "weihnachten": {"name": "Weihnachten", "farben": ["gold", "rot"], "bewegung": None, "beats": 16, "pars": "welle",
                    "hell": 0.8},
    "jazz": {"name": "Jazz", "farben": ["lila", "gold"], "bewegung": None, "beats": 16, "pars": "welle", "hell": 0.6},
}
STIL_WOERTER = {"pop": "pop", "popmusik": "pop", "rock": "rock", "rockig": "rock", "metal": "rock", "punk": "rock",
                "party": "party", "disco": "party", "club": "party", "techno": "party", "edm": "party", "rave": "party",
                "ballade": "ballade", "romantisch": "ballade", "gefuehlvoll": "ballade", "kuschelig": "ballade",
                "weihnachten": "weihnachten", "weihnachtlich": "weihnachten", "festlich": "weihnachten",
                "jazz": "jazz", "jazzig": "jazz", "lounge": "jazz"}
# Bewegung ohne genaue Angabe: Köpfe kreisen, jeder etwas anders ("durcheinander")
WIRBEL_WOERTER = ("wirbeln", "wirbelt", "wirbel", "durcheinander", "chaos", "chaotisch", "kreuz", "quer",
                  "drehen", "dreht", "bewegen", "bewegt", "bewegung", "tanzen", "tanzt", "fliegen", "rumfliegen")
STROBO_WOERTER = ("strobo", "stroboskop", "strobe", "blitzen", "blitzt", "blitze", "blitz", "flackern")
ALLE_WOERTER = ("alle", "alles", "komplett", "ganze", "buehne", "lichter", "licht", "lampen", "scheinwerfer")
TEMPO_LANGSAM = ("langsam", "ruhig", "sanft", "gemuetlich", "gemaechlich", "entspannt")
TEMPO_SCHNELL = ("schnell", "wild", "hektisch", "zackig", "flott", "rasant")


def _wortschatz() -> list:
    woerter = set(FARB_WOERTER) | set(EFFEKT_WOERTER) | set(STIL_WOERTER) | set(WIRBEL_WOERTER) | set(STROBO_WOERTER)
    woerter |= set(EBENE_WOERTER)
    woerter |= set(ALLE_WOERTER) | set(TEMPO_LANGSAM) | set(TEMPO_SCHNELL)
    for synonyme, _ in GRUPPEN_WOERTER:
        woerter |= set(synonyme)
    return sorted(w for w in woerter if len(w) >= 4)


WORTSCHATZ = _wortschatz()


def _korrigieren(wort: str, gruppen_namen: list) -> str:
    """Tippfehler verzeihen: "srobo" -> "strobo", "wirbelnd" -> "wirbeln". Kurze Wörter bleiben, wie sie sind."""
    if len(wort) < 5 or wort in WORTSCHATZ or wort in gruppen_namen or wort.isdigit():
        return wort
    import difflib
    treffer = difflib.get_close_matches(wort, WORTSCHATZ + gruppen_namen, n=1, cutoff=0.8)
    return treffer[0] if treffer else wort


def _effekt_name(effekt: dict, phaser_pool: dict) -> str:
    if "phaser" in effekt:
        return f"Phaser {effekt['phaser']} {phaser_pool.get(str(effekt['phaser']), '')}".strip()
    return EFFEKT_ARTEN[effekt["art"]]


def einfach_verstehen(show, text: str) -> Optional[dict]:
    """Versteht kurze Sätze ohne Internet. Gibt einen Vorschlag zurück oder None.

    Kennt: Gruppen (Spots, PARs, Strobo, alle Lichter), Farben, Helligkeit (60 %, halb, voll), Positionen,
    Effekte (Kreis, Acht, Schwenk, Welle, Puls, Farbwechsel), Stile (Pop, Rock, Party, Ballade, Weihnachten,
    Jazz), "durcheinander/wirbeln", langsam/schnell, "in 3 Sekunden", "auf Fader 4". Tippfehler verzeiht er.
    Wie am Profi-Pult: "Preset 4.2" (Verweis), "Phaser 3" (aus dem Pool), "auf Speed 2", "gespiegelt" (Wings 2).
    """
    w = welt(show)
    vorhanden = list(w["gruppen"])
    gruppen_namen = [_grundform(g) for g in vorhanden]
    licht = _abdeckende_gruppen(show, [g for g in vorhanden if g not in ("Strobo", "Dunst")])
    satz = _grundform(text)
    fader = None
    treffer = re.search(r"\bfader\s*(\d{1,2})\b", satz)
    if treffer:
        fader = int(treffer.group(1))
        satz = satz.replace(treffer.group(0), " ")
    zeit = 2.0
    zeit_genannt = False
    treffer = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:s\b|sek|sekunde)", satz)
    if treffer:
        zeit = float(treffer.group(1).replace(",", "."))
        zeit_genannt = True
        satz = satz.replace(treffer.group(0), " ")
    werte, effekte, verstanden, notizen, stil_namen = {}, [], [], [], []
    gruppen_vorher: list = []
    # Profi-Pult-Wörter: vor dem Zerlegen herausholen („4.2“ hat einen Punkt, an dem sonst getrennt wird)
    satz = re.sub(r"\bpreset\s*(\d)\s*[.,]\s*(\d{1,3})\b", lambda t: f" preset§{t.group(1)}§{t.group(2)} ", satz)
    speed = None
    treffer = re.search(r"\bspeed\s*(?:master\s*)?(\d)\b", satz)
    if treffer:
        speed = int(treffer.group(1))
        satz = satz.replace(treffer.group(0), " ")
        if not 1 <= speed <= SPEED_ANZAHL:
            notizen.append(f"Speed-Master gibt es 1 bis {SPEED_ANZAHL}.")
            speed = None
    gespiegelt = bool(re.search(r"\b(gespiegelt|spiegeln|spiegelt|symmetrisch|wings)\b|von aussen", satz))
    phaser_pool = {str(e["nr"]): e.get("name") or f"Phaser {e['nr']}" for e in w["phaser"]}

    def effekt_setzen(art: str, gruppe: str, beats: float, **mehr) -> None:
        nonlocal effekte
        effekt = {"art": art, "ziel": {"gruppe": gruppe}, "tempo": "musik", "beats": beats, "verteilung": 0.5, **mehr}
        bewegung = art in BEWEGUNGS_ARTEN
        effekte = [e for e in effekte if not (e["ziel"] == effekt["ziel"] and "art" in e
                                              and (e["art"] in BEWEGUNGS_ARTEN) == bewegung
                                              and e["art"] != "farbwechsel" and art != "farbwechsel")]
        effekte = [e for e in effekte if not (e["ziel"] == effekt["ziel"] and e.get("art") == art)]
        effekte.append(effekt)

    for teil in re.split(r"[,;.]|\bund\b|\bdazu\b|\bmit\b|\bwo\b", satz):
        woerter = [_korrigieren(x, gruppen_namen) for x in re.findall(r"[a-z0-9#%\-]+", teil)]
        if not woerter:
            continue
        gruppen = []
        strobo = any(x in STROBO_WOERTER for x in woerter)
        for wort in woerter:
            direkt = [g for g in vorhanden if wort == _grundform(g)]
            if direkt:
                gruppen += [g for g in direkt if g not in gruppen]
                continue
            for synonyme, ziele in GRUPPEN_WOERTER:
                if wort in synonyme:
                    gruppen += [z for z in ziele if z in vorhanden and z not in gruppen][:1]
            if wort in ALLE_WOERTER:
                gruppen += [g for g in licht if g not in gruppen]
        if strobo and "Strobo" not in vorhanden:
            notizen.append("Einen Strobo gibt es im Patch nicht.")
        gruppen = gruppen or gruppen_vorher or licht
        if strobo and "Strobo" in vorhanden and "Strobo" not in gruppen:
            gruppen = gruppen + ["Strobo"]
        gruppen_vorher = [g for g in gruppen if g != "Strobo"] or gruppen
        farben = [FARB_WOERTER[x] for x in woerter if x in FARB_WOERTER]
        farben += [x for x in woerter if re.fullmatch(r"#[0-9a-f]{6}", x)]
        stile = [STILE[STIL_WOERTER[x]] for x in woerter if x in STIL_WOERTER]
        stil = stile[0] if stile else None
        if stil:
            stil_namen.append(stil["name"])
        hell = None
        prozent = re.search(r"(\d{1,3})\s*(?:%|prozent)", teil)
        if prozent:
            hell = min(100, int(prozent.group(1))) / 100
        elif any(x in woerter for x in ("voll", "hell", "ganz")):
            hell = 1.0
        elif "halb" in woerter:
            hell = 0.5
        elif any(x in woerter for x in ("gedimmt", "leicht", "schwach", "dezent", "leise")):
            hell = 0.3
        elif any(x in woerter for x in ("dunkel", "aus", "schwarz")):
            hell = 0.0
        if hell is None and stil:
            hell = stil.get("hell")
        verweise = {}
        for feature, nr in re.findall(r"preset§(\d)§(\d+)", teil):
            kennung = f"{feature}.{nr}"
            try:
                art_preset, nr_preset = pr.lies_kennung(kennung)
            except ValueError:
                notizen.append(f"„Preset {kennung}“ gibt es nicht (1 Dimmer, 2 Position, 3 Gobo, 4 Color, 5 Beam).")
                continue
            if show.pult.preset_finden(art_preset, nr_preset) is None:
                notizen.append(f"Preset {kennung} gibt es nicht.")
                continue
            verweise[art_preset] = nr_preset
            verstanden.append(f"Preset {kennung}")
        phaser_refs = []
        for nr in re.findall(r"\bphaser\s*(\d{1,3})\b", teil):
            if nr in phaser_pool:
                phaser_refs.append(nr)
                verstanden.append(f"Phaser {nr}")
            else:
                notizen.append(f"Phaser {nr} gibt es im Pool nicht.")
        langsam = any(x.startswith(TEMPO_LANGSAM) for x in woerter)
        schnell = any(x.startswith(TEMPO_SCHNELL) for x in woerter)
        positionen = [p for p in w["positionen"] if _grundform(p) in teil]
        effekt_arten = list(dict.fromkeys(art for art in map(_effekt_art, woerter) if art))
        ebenen = [EBENE_WOERTER[x] for x in woerter if x in EBENE_WOERTER]
        ebene = "raum" if "raum" in ebenen else ebenen[0] if ebenen else None
        if ebene and "publikum" in effekt_arten and len([a for a in effekt_arten if a in BEWEGUNGS_ARTEN]) > 1:
            effekt_arten.remove("publikum")         # „Kreis über das Publikum“: Kreis, nur eben dort
        if ebene and effekt_arten == ["publikum"] and (
                any(x in WIRBEL_WOERTER for x in woerter) or (stil and stil.get("durcheinander"))):
            effekt_arten = ["ballyhoo"]             # „Party durchs Publikum“: wild, nicht nur schwenken
        wirbel = any(x in WIRBEL_WOERTER for x in woerter) or bool(stil and stil.get("durcheinander"))
        if not farben and stil:
            farben = list(stil["farben"])
        if not farben and wirbel and not effekt_arten:
            farben = ["pink", "cyan", "lila", "gelb"]
        for gruppe in gruppen:
            info = w["gruppen"][gruppe]
            wert = werte.setdefault(gruppe, {"gruppe": gruppe})
            if gruppe == "Strobo":
                if strobo:
                    wert["strobo_hz"] = min(2.0, w["strobo_max_hz"])
                    wert["helligkeit"] = 1.0
                continue
            wechsel = "farbwechsel" in effekt_arten or (not info["beweglich"] and (wirbel or (stil and stil["pars"] == "wechsel")))
            if farben and not wechsel:
                wert["farbe"] = farben[(licht.index(gruppe) if gruppe in licht else 0) % len(farben)] \
                    if len(farben) > 1 and len(gruppen) > 1 else farben[0]
            if hell is not None:
                wert["helligkeit"] = hell
            if positionen and info["beweglich"]:
                wert["position"] = positionen[0]
            eigene = {a: n for a, n in verweise.items() if a != "position" or info["beweglich"]}
            if eigene:
                wert.setdefault("presets", {}).update(eigene)
                for feld in ("farbe",) if "farbe" in eigene else ():
                    wert.pop(feld, None)                # das Preset bestimmt die Farbe
                if "position" in eigene:
                    wert.pop("position", None)
            for nr in phaser_refs:
                effekte = [e for e in effekte if not (e["ziel"] == {"gruppe": gruppe} and e.get("phaser") == nr)]
                effekte.append({"phaser": nr, "ziel": {"gruppe": gruppe}, "tempo": "musik", "beats": 16 if langsam
                                else 4 if schnell else 8})
            beats_bewegung = 16 if langsam else 4 if schnell else 8
            arten = list(effekt_arten)
            if info["beweglich"] and not phaser_refs and not any(a in BEWEGUNGS_ARTEN for a in arten):
                if wirbel:
                    arten.append("ballyhoo" if ebene else "kreis")
                elif stil and stil["bewegung"]:
                    arten.append(stil["bewegung"])
                elif ebene:
                    arten.append("publikum" if ebene == "publikum" else "schwenk")
            if not info["beweglich"] and stil and not arten:
                arten.append({"puls": "dimmer_puls", "welle": "dimmer_welle", "wechsel": "farbwechsel"}[stil["pars"]])
            if wechsel and "farbwechsel" not in arten:
                arten.append("farbwechsel")
            for art in arten:
                if art in BEWEGUNGS_ARTEN and not info["beweglich"]:
                    continue
                if art in BEWEGUNGS_ARTEN:
                    mehr = {"groesse": 0.6 if wirbel else 0.5}
                    if positionen:
                        mehr["mitte"] = positionen[0]
                    if ebene:
                        mehr["ebene"] = ebene
                        mehr["groesse"] = 0.8 if wirbel or schnell else 0.6
                    effekt_setzen(art, gruppe, (stil["beats"] if stil and not (langsam or schnell) else beats_bewegung),
                                  **mehr)
                    if wirbel:
                        effekte[-1]["verteilung"] = 1.0       # jeder Kopf anders: durcheinander
                elif art == "farbwechsel":
                    staendig = any(x.startswith(("ständig", "staendig", "dauernd", "immer", "permanent")) for x in woerter) \
                        or "ganze zeit" in " ".join(woerter)
                    effekt_setzen(art, gruppe, 1 if staendig else 2 if schnell or wirbel else 4,
                                  farben=farben if len(farben) >= 2 else ["rot", "blau", "lila", "gold"])
                elif art == "dimmer_welle":
                    effekt_setzen(art, gruppe, 16 if langsam or (stil and stil["beats"] >= 16) else 8, tiefe=0.6)
                else:
                    effekt_setzen(art, gruppe, 1 if art == "dimmer_puls" else 4)
        verstanden += farben + effekt_arten + positionen + ([EBENEN[ebene]] if ebene else []) + (["Helligkeit"] if hell is not None else []) \
            + (["Strobo"] if strobo else []) + (["Wirbel"] if wirbel else []) + ([stil["name"]] if stil else [])
    for effekt in effekte:
        if speed:
            effekt["speed"] = speed
        if gespiegelt and (effekt.get("art") in BEWEGUNGS_ARTEN or "phaser" in effekt):
            effekt["matricks"] = {"wings": 2}
    if effekte and speed:
        verstanden.append(f"Speed {speed}")
    if not verstanden:
        return None
    presets_einsetzen(show, {"cues": [{"werte": list(werte.values())}]})   # Werte aus dem Preset mit in den Cue
    for wert in werte.values():
        if "helligkeit" not in wert:
            wert["helligkeit"] = 1.0 if wert["gruppe"] != "Strobo" else 0.0
    wirbelt = any(e.get("art") in BEWEGUNGS_ARTEN and e.get("verteilung") == 1.0 for e in effekte)
    if stil_namen:
        name = " ".join(dict.fromkeys(stil_namen))
    elif wirbelt:
        name = "Wirbel"
    else:
        teile = [farbe.capitalize() for farbe in dict.fromkeys(v.get("farbe") for v in werte.values())
                 if farbe and not farbe.startswith("#")]
        teile += [_effekt_name(e, phaser_pool) for e in effekte]
        name = " ".join(dict.fromkeys(teile))
    zusatz = " mit Strobo" if any("strobo_hz" in v for v in werte.values()) else ""
    name = (name[:30 - len(zusatz)].strip() or "Look") + zusatz
    if not zeit_genannt and (wirbelt or any(e.get("beats", 4) <= 2 for e in effekte)):
        zeit = 0.3                                  # kräftige Szene: sofort da (wie beim spontanen Fahren)
    cue = {"name": name, "zeit_s": zeit, "folgen_s": None, "werte": list(werte.values()), "effekte": effekte}
    beschreibung = []
    for v in werte.values():
        if "strobo_hz" in v:
            beschreibung.append(f"{v['gruppe']} blitzt ({v['strobo_hz']:g} pro Sekunde)")
        else:
            farbe = (f"Preset {pr.kennung('farbe', v['presets']['farbe'])}" if "farbe" in (v.get("presets") or {})
                     else v.get("farbe") or "bunt")
            beschreibung.append(f"{v['gruppe']}: {farbe} {round(v['helligkeit'] * 100)} %"
                                + (f", auf {v['position']}" if v.get("position") else "")
                                + (f", auf Preset {pr.kennung('position', v['presets']['position'])}"
                                   if "position" in (v.get("presets") or {}) else ""))
    erklaerung = ", ".join(beschreibung)
    if effekte:
        erklaerung += ". Effekte: " + ", ".join(
            f"{'Wirbel (jeder Kopf anders)' if e.get('verteilung') == 1.0 and e.get('art') in BEWEGUNGS_ARTEN else _effekt_name(e, phaser_pool)}"
            f" ({e['ziel']['gruppe']}"
            + (f", {EBENEN[ebene_von(e)].lower()}" if e.get("art") in BEWEGUNGS_ARTEN and ebene_von(e) != "buehne"
               and e["art"] != "publikum" else "")
            + (", gespiegelt" if e.get("matricks") else "") + (f", Speed {e['speed']}" if e.get("speed") else "")
            + ")" for e in effekte)
    erklaerung += "." + ("".join(" " + n for n in dict.fromkeys(notizen)) if notizen else "")
    return {"sequenz": {"name": name, "cues": [cue]}, "erklaerung": erklaerung, "fader": fader, "ersetzt": False}




# --- Der Chat --------------------------------------------------------------------

FERTIG_WERKZEUGE = ("vorschlag_machen", "fader_belegen", "profil_vorschlagen", "song_show_entwerfen")


def _kurz_cue(cue: dict) -> dict:
    return {"name": cue["name"], "zeit_s": cue.get("zeit_s"), "folgen_s": cue.get("folgen_s")}


class LichtChat:
    """Ein Gespräch mit Claude (oder ohne Internet mit dem einfachen Leser) und genau ein Vorschlag.

    Ein Vorschlag (self.entwurf) hat eine Art:
        sequenz   ein Look oder Ablauf; Übernehmen speichert ihn und legt ihn auf Wunsch auf einen Fader
        fader     eine vorhandene Sequenz auf einen Fader legen (oder ihn frei machen)
        profil    ein Veranstaltungsprofil; Übernehmen speichert es, auf Wunsch wird es gleich geladen
        song      die Show für einen Song aus seiner Probe; Übernehmen speichert sie als Song-Sequenz
    Die Vorschau zeigt immer "sequenz": bei einem Profil das Grundlicht, bei einem Fader die Sequenz darauf.
    """

    def __init__(self, show):
        self.show = show
        self.konto = show.ki
        self.schluessel = self.konto.schluessel
        self.modell = self.konto.modell()
        self.verlauf = []          # was an Claude geht (wird nur angehängt, nie geändert)
        self.anzeige = []          # was die Oberfläche zeigt
        self.systemtext: Optional[str] = None
        self.entwurf: Optional[dict] = None
        self.denkt = False
        self.notizen = []          # was mit dem letzten Vorschlag passiert ist; geht mit der nächsten Nachricht an Claude
        self._sperre = threading.Lock()

    @property
    def kosten_cent(self) -> float:
        return self.konto.kosten.get("chat", 0.0) + self.konto.kosten.get("design", 0.0)

    # --- Für die Oberfläche ---------------------------------------------------

    def _entwurf_info(self) -> Optional[dict]:
        e = self.entwurf
        if not e:
            return None
        sequenz = e.get("sequenz") or {"name": "", "cues": []}
        info = {"art": e["art"], "name": e.get("name") or sequenz["name"], "erklaerung": e["erklaerung"],
                "fader": e.get("fader"), "ersetzt": bool(e.get("ersetzt")), "cue": e["cue"], "quelle": e["quelle"],
                "cues": [_kurz_cue(c) for c in sequenz["cues"][:120]], "vorhanden": False}
        if e["art"] == "sequenz":
            info["vorhanden"] = sequenz["name"] in self.show.pult.sequenzen.namen()
        elif e["art"] == "fader":
            info["sequenz"] = e.get("sequenz_name") or ""
        elif e["art"] == "profil":
            profil = e["profil"]
            info["profil"] = {k: profil.get(k) for k in ("name", "palette", "max_helligkeit", "bewegung", "beat_reaktion",
                                                       "strobo", "hazer", "hinweise_ki")}
            info["vorhanden"] = profil["name"] in self.show.profile.namen()
        elif e["art"] == "song":
            info["probe"] = e["probe"]
            info["abspielen"] = bool(e.get("abspielen"))
            info["teile"] = [{k: t.get(k) for k in ("name", "klasse", "start", "ende", "takte", "cue", "idee")}
                             for t in (sequenz.get("song") or {}).get("teile", [])]
            info["vorhanden"] = sequenz["name"] in self.show.pult.sequenzen.namen()
        return info

    def status(self) -> dict:
        return {"anzeige": self.anzeige[-60:], "entwurf": self._entwurf_info(), "denkt": self.denkt,
                "ki": {"bereit": self.konto.bereit(), "quelle": self.schluessel.quelle(),
                       "maskiert": self.schluessel.maskiert(), "modell": self.modell},
                "kosten_cent": round(self.kosten_cent, 1), "beispiele": BEISPIELE}

    def neu(self) -> None:
        with self._sperre:
            self.verlauf, self.anzeige, self.systemtext, self.notizen = [], [], None, []

    def vorschau_cue(self, index: int) -> None:
        if not self.entwurf:
            raise ValueError("Es gibt keinen Vorschlag.")
        anzahl = len((self.entwurf.get("sequenz") or {}).get("cues") or [])
        self.entwurf["cue"] = max(0, min(int(index), anzahl - 1))
        self.entwurf["abspielen"] = False if self.entwurf["art"] != "song" else self.entwurf.get("abspielen", False)

    def verwerfen(self) -> None:
        if self.entwurf and self.entwurf.get("abspielen"):
            self.abspielen_stoppen()
        if self.entwurf:
            self.notizen.append(f"Der Mensch hat deinen Vorschlag „{self.entwurf.get('name') or ''}“ verworfen.")
        self.entwurf = None

    # --- Song-Vorschlag mit der Aufnahme ansehen (nur in der Vorschau) -----------------

    def abspielen(self, ab_s: float = 0.0) -> None:
        """Spielt die Probe-Aufnahme ab. Das Licht des Vorschlags läuft dazu nur in der 3D-Vorschau, nie live."""
        from .audio import quellen
        if not self.entwurf or self.entwurf["art"] != "song":
            raise ValueError("Nur eine Song-Show lässt sich mit der Aufnahme abspielen.")
        probe = self.entwurf["probe"]
        try:
            self.show.audio.starten(quellen.Datei(self.show.proben.ton_pfad(probe), float(ab_s or 0)),
                                    f"Vorschau: {probe}")
        except quellen.AudioFehler as fehler:
            raise ValueError(str(fehler)) from fehler
        self.entwurf["abspielen"] = True

    def abspielen_stoppen(self) -> None:
        if self.entwurf:
            self.entwurf["abspielen"] = False
        self.show.audio_quelle_setzen(self.show.audio_auftrag or {"art": "aus"}, merken=False)

    # --- Übernehmen: erst hier wird gespeichert ----------------------------------------

    def uebernehmen(self, fader: Optional[int] = None, name: Optional[str] = None, laden: bool = False) -> dict:
        """Erst hier wird gespeichert. Mit Fader: gleich darauf legen (wie Assign)."""
        if not self.entwurf:
            raise ValueError("Es gibt keinen Vorschlag zum Übernehmen.")
        art = self.entwurf["art"]
        if art == "fader":
            ergebnis = self._fader_uebernehmen(fader)
        elif art == "profil":
            ergebnis = self._profil_uebernehmen(laden)
        elif art == "song":
            ergebnis = self._song_uebernehmen()
        else:
            ergebnis = self._sequenz_uebernehmen(fader, name)
        self.entwurf = None
        text = ergebnis.pop("text")
        self.notizen.append("Der Mensch hat deinen Vorschlag übernommen: " + text)
        self.anzeige.append({"rolle": "hinweis", "text": text})
        return ergebnis

    def in_programmer(self) -> dict:
        """Den gezeigten Cue des Vorschlags in den Programmer holen (wie am Pult weiterbauen, dann Store auf einen Fader).
        Bei einer Szene (ein Cue) ist der Vorschlag damit erledigt; bei mehreren Cues bleibt er für den nächsten."""
        if not self.entwurf or self.entwurf["art"] != "sequenz":
            raise ValueError("Nur eine vorgeschlagene Szene oder Cue-Liste kann in den Programmer.")
        cues = self.entwurf["sequenz"]["cues"]
        if not cues:
            raise ValueError("Der Vorschlag hat keinen Cue.")
        cue = cues[max(0, min(int(self.entwurf.get("cue") or 0), len(cues) - 1))]
        with self.show.sperre:
            geraete = self.show.pult.cue_in_programmer(cue)
            blind = self.show.pult.programmer.blind
        text = (f"„{cue.get('name') or 'Cue'}“ liegt im Programmer ({'Blind: nur in der Vorschau' if blind else 'live auf der Bühne'}, "
                f"{len(geraete)} Geräte gewählt). Anpassen, dann Store und Fader-Taste.")
        self.notizen.append("Der Mensch hat deinen Vorschlag in den Programmer geholt und baut am Pult weiter: " + text)
        self.anzeige.append({"rolle": "hinweis", "text": text})
        if len(cues) == 1:
            self.entwurf = None                  # die Szene ist jetzt im Programmer
        return {"geraete": len(geraete), "blind": blind, "text": text}

    def _sequenz_uebernehmen(self, fader: Optional[int], name: Optional[str]) -> dict:
        sequenz = copy.deepcopy(self.entwurf["sequenz"])
        if name:
            sequenz["name"] = str(name).strip()[:40]
        pult = self.show.pult
        if sequenz["name"] in pult.sequenzen.namen() and not (self.entwurf.get("ersetzt") and not name):
            basis, nummer = sequenz["name"], 2
            while f"{basis} {nummer}" in pult.sequenzen.namen():
                nummer += 1
            sequenz["name"] = f"{basis} {nummer}"
        alt = pult.sequenzen.lesen(sequenz["name"])
        if alt and alt.get("zeitcode"):
            # Ein Song behält seine Zeiten, auch wenn der Chat die Looks geändert hat
            sequenz["zeitcode"] = alt["zeitcode"]
            for feld in ("song", "farben", "licht_version"):
                if alt.get(feld):
                    sequenz[feld] = alt[feld]
        fehler = pruefen(self.show, sequenz, fader)
        if fehler:
            raise ValueError(" ".join(fehler))
        with self.show.sperre:
            pult.sequenz_speichern(sequenz)
            if fader:
                pult.zuweisen(int(fader), "sequenz", sequenz["name"], zusammen=True)   # ein Oops-Schritt
        text = f"Übernommen: „{sequenz['name']}“" + (f" liegt auf Fader {fader}." if fader else " liegt im Sequenzen-Pool.")
        return {"name": sequenz["name"], "fader": fader, "text": text}

    def _fader_uebernehmen(self, fader: Optional[int]) -> dict:
        nummer = int(fader or self.entwurf.get("fader") or 0)
        if not 1 <= nummer <= ANZAHL_EXECUTOREN:
            raise ValueError(f"Fader {nummer} gibt es nicht (1 bis {ANZAHL_EXECUTOREN}).")
        name = self.entwurf.get("sequenz_name") or ""
        with self.show.sperre:
            self.show.pult.zuweisen(nummer, "sequenz" if name else None, name or None)
        text = f"Fader {nummer}: jetzt „{name}“." if name else f"Fader {nummer} ist jetzt frei."
        return {"name": name, "fader": nummer, "text": text}

    def _profil_uebernehmen(self, laden: bool) -> dict:
        profil = copy.deepcopy(self.entwurf["profil"])
        fehler = pruefe_profil(profil, self.show.patch.gruppen())
        if fehler:
            raise ValueError(" ".join(fehler))
        self.show.profile.speichern(profil)
        if laden:
            self.show.profil_laden(profil["name"])
        else:
            laden = self.show.profil_gespeichert(profil["name"])     # das aktive geändert: gilt sofort
        text = f"Profil „{profil['name']}“ gespeichert" + (" und geladen." if laden else ". Laden: Setup → Profile.")
        return {"name": profil["name"], "fader": None, "geladen": bool(laden), "text": text}

    def _song_uebernehmen(self) -> dict:
        if self.entwurf.get("abspielen"):
            self.abspielen_stoppen()
        sequenz = copy.deepcopy(self.entwurf["sequenz"])
        fehler = pruefen(self.show, sequenz)
        if fehler:
            raise ValueError(" ".join(fehler))
        with self.show.sperre:
            self.show.pult.sequenz_speichern(sequenz)
        text = (f"Übernommen: Die Show für „{sequenz['name']}“ ist gespeichert. Live startet sie mit Song-Start; "
                "„Probe ansehen“ zeigt sie mit der Aufnahme.")
        return {"name": sequenz["name"], "fader": None, "text": text}

    # --- Eine Nachricht -------------------------------------------------------

    def senden(self, text: str) -> dict:
        text = str(text or "").strip()
        if not text:
            raise ValueError("Schreib, was du sehen willst. Zum Beispiel: " + BEISPIELE)
        if len(text) > 2000:
            raise ValueError("Bitte kürzer (höchstens 2000 Zeichen).")
        if not self._sperre.acquire(blocking=False):
            raise ValueError("Der Chat denkt noch über die letzte Nachricht nach.")
        try:
            self.denkt = True
            self.anzeige.append({"rolle": "du", "text": text})
            if self.konto.bereit():
                self._mit_claude(text)
            else:
                self._einfach(text, "Ohne Claude-Schlüssel verstehe ich einfache Sätze: Gruppen, Farben, Effekte, "
                                    "Stile wie Pop, Rock, Party, Ballade. Für freie Sätze unten den Schlüssel eintragen.")
        finally:
            self.denkt = False
            self._sperre.release()
        return self.status()

    def _einfach(self, text: str, grund: str) -> None:
        vorschlag = einfach_verstehen(self.show, text)
        if vorschlag is None:
            self.anzeige.append({"rolle": "ki", "text": f"{grund} Das habe ich nicht verstanden. Beispiele: {BEISPIELE}"})
            return
        fehler = pruefen(self.show, vorschlag["sequenz"], vorschlag["fader"])
        if fehler:
            self.anzeige.append({"rolle": "ki", "text": f"{grund} Mein Vorschlag passt nicht: {' '.join(fehler)}"})
            return
        self._entwurf_setzen("sequenz", vorschlag["sequenz"], vorschlag["erklaerung"], "einfach",
                             fader=vorschlag["fader"], ersetzt=bool(vorschlag.get("ersetzt")))
        self.anzeige.append({"rolle": "ki", "text": f"{grund} Vorschlag: {vorschlag['erklaerung']} "
                                                    "Schau ihn dir in der Vorschau an und drück Übernehmen – oder „In den Programmer“, "
                                                    "dann am Pult anpassen und mit Store auf einen Fader."})

    def _entwurf_setzen(self, art: str, sequenz: dict, erklaerung: str, quelle: str, **mehr) -> None:
        if self.entwurf and self.entwurf.get("abspielen"):
            self.abspielen_stoppen()
        self.entwurf = {"art": art, "sequenz": sequenz, "erklaerung": erklaerung, "fader": mehr.pop("fader", None),
                        "ersetzt": bool(mehr.pop("ersetzt", False)), "cue": 0, "quelle": quelle, **mehr}

    def _client(self):
        return self.konto.client(ZEITLIMIT_S)

    def _mit_claude(self, text: str) -> None:
        import anthropic
        if len(self.verlauf) >= MAX_NACHRICHTEN:
            self.verlauf, self.systemtext = [], None
            self.anzeige.append({"rolle": "hinweis", "text": "Neues Gespräch begonnen (das alte wurde zu lang)."})
        if self.systemtext is None:
            # Für ein Gespräch fest: Dann bleibt der Anfang gleich und Claude kann ihn zwischenspeichern.
            self.modell = self.konto.modell()
            self.systemtext = SYSTEMTEXT + "\n" + welt_text(self.show)
        notizen = "".join(f"[{n}] " for n in self.notizen)
        self.notizen = []
        self.verlauf.append({"role": "user", "content": stand_text(self.show) + "\n" + notizen + "\n\n" + text})
        try:
            client = self._client()
            for _ in range(MAX_ANFRAGEN):
                antwort = client.beta.messages.create(
                    model=self.modell, max_tokens=16000, system=self.systemtext, tools=werkzeuge(),
                    messages=self.verlauf, cache_control={"type": "ephemeral"},
                    output_config={"effort": "medium"},
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default")
                self.konto.buchen("chat", antwort.usage, self.modell)
                if antwort.stop_reason == "refusal":
                    self.verlauf.pop()           # die abgelehnte Nachricht nicht im Verlauf lassen
                    self.anzeige.append({"rolle": "ki", "text": "Da kann ich nicht helfen, ich mache nur Licht."})
                    return
                self.verlauf.append({"role": "assistant", "content": antwort.content})
                texte = [b.text for b in antwort.content if b.type == "text" and b.text.strip()]
                aufrufe = [b for b in antwort.content if b.type == "tool_use"]
                if texte:
                    self.anzeige.append({"rolle": "ki", "text": "\n".join(texte)})
                if not aufrufe:
                    if antwort.stop_reason == "max_tokens":
                        self.anzeige.append({"rolle": "hinweis", "text": "Die Antwort war zu lang und ist abgeschnitten."})
                    return
                ergebnisse, fertig = [], False
                for aufruf in aufrufe:
                    if fertig and aufruf.name in FERTIG_WERKZEUGE:
                        # Es gibt nur einen Vorschlag auf einmal; ein zweiter würde den ersten verdrängen.
                        inhalt, fehler, fertig_hier = ("Nicht ausgeführt: Pro Antwort nur ein Vorschlag. Der erste "
                                                       "liegt in der Vorschau.", True, False)
                    else:
                        inhalt, fehler, fertig_hier = self._werkzeug(aufruf.name, aufruf.input)
                    ergebnis = {"type": "tool_result", "tool_use_id": aufruf.id, "content": inhalt}
                    if fehler:
                        ergebnis["is_error"] = True
                    ergebnisse.append(ergebnis)
                    fertig = fertig or fertig_hier
                self.verlauf.append({"role": "user", "content": ergebnisse})
                if fertig:
                    # Ein gültiger Vorschlag liegt in der Vorschau. Keine weitere Anfrage nötig (spart Kosten).
                    return
            self.anzeige.append({"rolle": "hinweis", "text": "Ich habe es mehrmals versucht, aber der Vorschlag passt "
                                                            "noch nicht. Beschreib es bitte etwas genauer."})
        except anthropic.AuthenticationError:
            self.verlauf.pop()
            self.anzeige.append({"rolle": "hinweis", "text": "Der Claude-Schlüssel stimmt nicht. Bitte unten neu eintragen."})
        except anthropic.PermissionDeniedError:
            self.verlauf.pop()
            self.anzeige.append({"rolle": "hinweis", "text": "Der Schlüssel darf das nicht. Rechte in der Claude Console prüfen."})
        except anthropic.RateLimitError:
            self.verlauf.pop()
            self.anzeige.append({"rolle": "hinweis", "text": "Gerade zu viele Anfragen oder das Ausgabenlimit ist erreicht. "
                                                            "Kurz warten und nochmal senden."})
        except anthropic.BadRequestError as fehler:
            logging.warning("Licht-Chat: Anfrage abgelehnt: %s", fehler.message)
            self.verlauf, self.systemtext = [], None      # Gespräch neu beginnen, damit der Fehler nicht hängen bleibt
            self.anzeige.append({"rolle": "hinweis", "text": f"Claude hat die Anfrage abgelehnt ({fehler.message}). "
                                                            "Das Gespräch beginnt neu."})
        except (anthropic.APIConnectionError, anthropic.APITimeoutError):
            self.verlauf.pop()
            self._einfach(text, "Kein Internet:")
        except anthropic.APIStatusError as fehler:
            self.verlauf.pop()
            self.anzeige.append({"rolle": "hinweis", "text": f"Claude ist gerade nicht erreichbar (Fehler {fehler.status_code}). "
                                                            "Gleich nochmal versuchen."})
        finally:
            # Endet das Gespräch mit einem offenen Werkzeug-Aufruf (Fehler mittendrin), ist es kaputt: neu beginnen.
            if self.verlauf and self.verlauf[-1]["role"] == "assistant" and any(
                    getattr(b, "type", None) == "tool_use" for b in self.verlauf[-1]["content"]):
                self.verlauf, self.systemtext = [], None

    # --- Die Werkzeuge ----------------------------------------------------------

    def _werkzeug(self, name: str, eingabe: dict) -> tuple:
        """Führt einen Werkzeug-Aufruf aus. Gibt (Text für Claude, ist Fehler, Vorschlag fertig) zurück."""
        try:
            if name == "sequenz_lesen":
                return self._sequenz_lesen(eingabe)
            if name == "vorschlag_machen":
                return self._vorschlag(eingabe)
            if name == "fader_belegen":
                return self._fader(eingabe)
            if name == "profil_vorschlagen":
                return self._profil(eingabe)
            if name == "song_show_entwerfen":
                return self._song(eingabe)
        except ValueError as fehler:
            return str(fehler), True, False
        return f"Unbekanntes Werkzeug {name}.", True, False

    def _sequenz_lesen(self, eingabe: dict) -> tuple:
        sequenz = self.show.pult.sequenzen.lesen(str(eingabe.get("name", "")))
        if sequenz is None:
            return (f"Die Sequenz „{eingabe.get('name')}“ gibt es nicht. Vorhanden: "
                    + ", ".join(self.show.pult.sequenzen.namen()), True, False)
        kurz = {"name": sequenz["name"], "cues": sequenz["cues"]}
        if sequenz.get("zeitcode"):
            kurz["song"] = {"zeitcode_s": sequenz["zeitcode"],
                            "teile": [{k: t.get(k) for k in ("name", "klasse", "start", "ende", "takte")}
                                      for t in (sequenz.get("song") or {}).get("teile", [])],
                            "hinweis": "Song-Show: ändern mit song_show_entwerfen"}
        text = json.dumps(kurz, ensure_ascii=False)
        if len(text) > 30000:
            text = text[:30000] + " … (gekürzt)"
        return text, False, False

    def _vorschlag(self, eingabe: dict) -> tuple:
        sequenz = aus_vorschlag(eingabe)
        fader = eingabe.get("fader") if isinstance(eingabe.get("fader"), int) else None
        alt = self.show.pult.sequenzen.lesen(sequenz["name"])
        if alt and alt.get("zeitcode") and eingabe.get("ersetzt") and len(alt["cues"]) != len(sequenz["cues"]):
            raise ValueError(f"„{sequenz['name']}“ ist eine Song-Show. Ändere sie mit song_show_entwerfen.")
        fehler = pruefen(self.show, sequenz, fader)
        if fehler:
            return "Die Prüfung meldet: " + " ".join(fehler), True, False
        presets_einsetzen(self.show, sequenz)
        self._entwurf_setzen("sequenz", sequenz, str(eingabe.get("erklaerung", "")).strip(), "claude",
                             fader=fader, ersetzt=bool(eingabe.get("ersetzt")))
        self.anzeige.append({"rolle": "ki", "text": (self.entwurf["erklaerung"] or "Vorschlag fertig.")
                             + " Er läuft jetzt in der Vorschau, noch nicht live."})
        return "Der Vorschlag ist geprüft und läuft in der Vorschau. Der Mensch entscheidet über Übernehmen.", False, True

    def _fader(self, eingabe: dict) -> tuple:
        nummer = eingabe.get("fader")
        if not isinstance(nummer, int) or not 1 <= nummer <= ANZAHL_EXECUTOREN:
            raise ValueError(f"Fader gibt es nur von 1 bis {ANZAHL_EXECUTOREN}.")
        name = str(eingabe.get("sequenz") or "").strip()
        sequenz = {"name": name, "cues": []}
        if name:
            gefunden = self.show.pult.sequenzen.lesen(name)
            if gefunden is None:
                raise ValueError(f"Die Sequenz „{name}“ gibt es nicht. Vorhanden: "
                                 + ", ".join(self.show.pult.sequenzen.namen()))
            if gefunden.get("zeitcode"):
                raise ValueError(f"„{name}“ ist eine Song-Show. Die startet live mit Song-Start, nicht auf einem Fader.")
            sequenz = gefunden
        erklaerung = f"Fader {nummer} bekommt „{name}“." if name else f"Fader {nummer} wird frei."
        self._entwurf_setzen("fader", sequenz, erklaerung, "claude", fader=nummer, sequenz_name=name)
        self.anzeige.append({"rolle": "ki", "text": erklaerung + " Drück Übernehmen, dann gilt es."})
        return "Vorschlag liegt bereit. Der Mensch entscheidet über Übernehmen.", False, True

    def _profil(self, eingabe: dict) -> tuple:
        profil = profil_aus_vorschlag(eingabe, self.show.grenzen)
        fehler = pruefe_profil(profil, self.show.patch.gruppen())
        for wert in profil["grundlicht"]["werte"]:
            if "position" in wert and wert["position"] not in self.show.positionen:
                fehler.append(f"Position „{wert['position']}“ gibt es nicht.")
        if fehler:
            return "Die Prüfung meldet: " + " ".join(fehler), True, False
        vorschau = {"name": profil["name"], "cues": [{"name": "Grundlicht", "zeit_s": 1.0, "folgen_s": None,
                                                      "werte": profil["grundlicht"]["werte"], "effekte": []}]}
        erklaerung = str(eingabe.get("erklaerung", "")).strip()
        self._entwurf_setzen("profil", vorschau, erklaerung, "claude", profil=profil, name=profil["name"])
        self.anzeige.append({"rolle": "ki", "text": (erklaerung or f"Profil „{profil['name']}“ fertig.")
                             + " Die Vorschau zeigt sein Grundlicht. Mit Übernehmen wird es gespeichert."})
        return "Das Profil ist geprüft und liegt als Vorschlag bereit.", False, True

    def _song(self, eingabe: dict) -> tuple:
        probe = str(eingabe.get("probe") or "").strip()
        if probe not in self.show.proben.namen():
            raise ValueError(f"Die Probe „{probe}“ gibt es nicht. Vorhanden: " + (", ".join(self.show.proben.namen())
                                                                                  or "keine"))
        self.anzeige.append({"rolle": "hinweis", "text": f"Das Lichtdesign für „{probe}“ entsteht (bis zu zwei Minuten) …"})
        ergebnis = self.show.ki_design.entwerfen(probe, str(eingabe.get("songtitel") or ""),
                                                 str(eingabe.get("wuensche") or ""))
        self._song_entwurf(ergebnis, "claude")
        teile = ", ".join(f"{t['name']} ({t['klasse']})" for t in ergebnis["sequenz"]["song"]["teile"])
        return (f"Die Song-Show liegt als Vorschlag bereit. Teile: {teile}. Idee: {ergebnis['erklaerung']}",
                False, True)

    def _song_entwurf(self, ergebnis: dict, quelle: str) -> None:
        """Auch die Probe-Seite legt hier ihren Vorschlag ab ("Mit Claude bauen")."""
        sequenz = ergebnis["sequenz"]
        self._entwurf_setzen("song", sequenz, ergebnis["erklaerung"], quelle, probe=ergebnis["probe"],
                             name=sequenz["name"])
        self.anzeige.append({"rolle": "ki", "text": f"Show für „{sequenz['name']}“: {ergebnis['erklaerung']} "
                                                    "Schau sie dir mit „Mit Aufnahme ansehen“ in der Vorschau an."})

    def song_entwerfen(self, probe: str, titel: str = "", wuensche: str = "") -> dict:
        """Für die Probe-Seite: Lichtdesign ohne Chat-Nachricht."""
        if not self._sperre.acquire(blocking=False):
            raise ValueError("Der Chat denkt gerade nach. Gleich nochmal versuchen.")
        try:
            self.denkt = True
            ergebnis = self.show.ki_design.entwerfen(probe, titel, wuensche)
            self._song_entwurf(ergebnis, "design")
        finally:
            self.denkt = False
            self._sperre.release()
        return self.status()
