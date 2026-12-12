"""Effekte wie am Profi-Pult: Formen, Phaser und Speed-Master.

Ein Effekt in einem Cue ist eins von dreien:

    Form     {"art": "kreis", ...}            eine eingebaute Vorlage (Kreis, Ballyhoo, Dimmer-Chase, Regenbogen …)
    Phaser   {"schritte": [...], ...}         eigene Schritte, wie ein Phaser am Pult
    Verweis  {"phaser": "3", ...}             Phaser 3 aus dem Phaser-Pool. Ändert man ihn dort,
                                               ändert er sich in allen Cues (Felder im Cue gehen vor).

Für alle drei gelten dieselben Regler (Encoder):

    ziel        {"gruppe": "Spots"} oder {"geraete": [...]} – die Reihenfolge der Geräte zählt (Auswahl-Reihenfolge)
    beats       so viele Beats dauert eine Runde
    tempo       "musik" (= Speed-Master 1) oder feste BPM
    speed       1 bis 5: läuft auf diesem Speed-Master (geht vor tempo)
    groesse     Size: wie groß (Weg, Abstand der Schritte, Zoom-Hub)
    verteilung  alte Art, die Geräte zu versetzen (0 alle gleich, 1 ganz verteilt)
    phase       [von, bis] in Grad über die Geräte, zum Beispiel [0, 360] (geht vor verteilung)
    matricks    {"interleave", "teil", "blocks", "groups", "wings", "shuffle"} – wie die Phase verteilt wird
    breite      Width: so viel von einer Runde läuft der Effekt (0,05 bis 1). Den Rest: Helligkeit aus,
                alles andere wartet am ersten Schritt. Dimmer-Chase ohne Angabe: eine Lampe nach der anderen.
    richtung    "vor", "zurueck" oder "pendel" (hin und her)

Ein Phaser-Schritt hat Werte wie ein Cue ({"helligkeit": 1, "farbe": "rot", "pan": 20, "punkt": {...}}) und
optional "uebergang": "weich", "linear" oder "sprung" (zum nächsten Schritt). "relativ": ["pan", "tilt"]
(Standard) legt Pan/Tilt auf die Grundstellung drauf; Helligkeit relativ heißt: Anteil vom Grundwert.
Punkte über dem Publikum werden wie bei den Formen auf die sichere Höhe gehoben.
"""
from __future__ import annotations

import colorsys
import math
import zlib
from typing import Optional

from . import matricks as mx
from .farben import farbe as lies_farbe, ist_farbe
from .pantilt import ZielAusserhalb
from .render import Eigenschaften
from .speed import ANZAHL as SPEED_ANZAHL, SpeedMasters
from .szenen import bereiche_von, pruefe_werte, zeige_auf

# --- Formen (eingebaute Vorlagen) ----------------------------------------------------------------------

EFFEKT_ARTEN = {
    "kreis": "Kreis", "acht": "Acht", "schwenk": "Schwenk links-rechts", "nicken": "Nicken vor-zurück",
    "publikum": "Über das Publikum", "ballyhoo": "Ballyhoo (wild durch den Raum)", "faecher": "Fächer auf und zu",
    "kreuzen": "Kreuzen (Schere)", "welle": "Welle (einer nach dem anderen)", "zufall": "Zufall (jeder anders)",
    "dimmer_welle": "Dimmer-Welle", "dimmer_puls": "Puls auf dem Beat", "dimmer_chase": "Dimmer-Chase",
    "strobo_chase": "Strobo-Chase", "farbwechsel": "Farbwechsel", "regenbogen": "Regenbogen",
    "gobo_wechsel": "Gobo-Wechsel", "zoom_pump": "Zoom-Pump",
}
BEWEGUNGS_ARTEN = {"kreis", "acht", "schwenk", "nicken", "publikum", "ballyhoo", "faecher", "kreuzen", "welle", "zufall"}
HELLIGKEITS_ARTEN = {"dimmer_welle", "dimmer_puls", "dimmer_chase", "strobo_chase"}
FARB_ARTEN = {"farbwechsel", "regenbogen"}
FORM_GRUPPEN = {
    "Bewegung": ["kreis", "acht", "schwenk", "nicken", "publikum", "ballyhoo", "faecher", "kreuzen", "welle", "zufall"],
    "Helligkeit": ["dimmer_chase", "dimmer_puls", "dimmer_welle", "strobo_chase"],
    "Farbe": ["farbwechsel", "regenbogen"],
    "Strahl": ["gobo_wechsel", "zoom_pump"],
}
# Ohne Angabe laufen diese Formen versetzt (eine Lampe nach der anderen)
STANDARD_VERTEILUNG = {"welle": 1.0, "zufall": 1.0, "dimmer_chase": 1.0, "strobo_chase": 1.0, "regenbogen": 0.5}
STANDARD_BEATS = {"strobo_chase": 1.0}

RADIUS_M = 2.0           # Größe 1 heißt: 2 m um die Mitte
BODEN_HOEHE_M = 0.8      # die Effekte zielen auf den Bühnenboden

# Wo eine Bewegung läuft. Wie am Profi-Pult hat dabei jeder Kopf seinen eigenen Weg („faecher“ verteilt die Köpfe
# über die Breite, „verteilung“/„phase“ versetzt sie in der Zeit). Über dem Publikum zielen die Köpfe auf die hintere
# Wand – so tief, wie es die Sperrzone gerade noch erlaubt (mit Lichtkegel und Abstand), also knapp über die Köpfe.
EBENEN = {"buehne": "Bühnenboden", "publikum": "Über das Publikum", "raum": "Hoch in den Raum"}
EBENE_STANDARD = {"publikum": "publikum", "ballyhoo": "publikum", "faecher": "publikum", "kreuzen": "publikum"}
RAUM_EXTRA_M = 3.5       # „raum“: so viel höher als die tiefste sichere Höhe
SICHER_EXTRA_M = 0.6     # Luft über der tiefsten sicheren Höhe (DMX-Stufen, Ungenauigkeit beim Einmessen)
HOEHE_M = 3.0            # Größe 1 heißt über dem Publikum: 3 m hoch und runter

# --- Phaser ----------------------------------------------------------------------------------------------

UEBERGAENGE = {"weich": "Weich", "linear": "Linear", "sprung": "Sprung"}
RICHTUNGEN = {"vor": "Vor", "zurueck": "Zurück", "pendel": "Pendel (hin und her)"}
MAX_SCHRITTE = 32
ZAHL_ATTRIBUTE = ("helligkeit", "pan", "tilt", "zoom", "fokus", "iris", "frost", "gobo_drehung", "strobo_hz")
SCHALT_ATTRIBUTE = ("gobo", "prisma", "farbrad")
RELATIV_ERLAUBT = {"pan", "tilt", "helligkeit", "zoom", "fokus", "iris", "frost"}
STANDARD_RELATIV = ("pan", "tilt")
SCHRITT_FELDER = set(ZAHL_ATTRIBUTE) | set(SCHALT_ATTRIBUTE) | {"farbe", "punkt", "position", "uebergang"}
JE_GERAET = "je_geraet"     # Schritt-Werte nur für ein Gerät (Store Step mit verschiedenen Werten, z. B. Fächer-Position)


def schritt_felder(schritt: dict) -> set:
    """Alle Attribute eines Schritts, auch die nur für einzelne Geräte."""
    felder = set(schritt) - {JE_GERAET}
    for werte in (schritt.get(JE_GERAET) or {}).values():
        if isinstance(werte, dict):
            felder |= set(werte)
    return felder


def schritt_fuer(schritt: dict, geraet_id: str) -> dict:
    """Der Schritt so, wie ihn ein Gerät fährt: gemeinsame Werte plus seine eigenen."""
    eigen = (schritt.get(JE_GERAET) or {}).get(geraet_id)
    ergebnis = {k: v for k, v in schritt.items() if k != JE_GERAET}
    if isinstance(eigen, dict):
        if set(eigen) & {"position", "punkt"}:
            for alt in ("pan", "tilt", "position", "punkt"):
                ergebnis.pop(alt, None)
        ergebnis.update(eigen)
    return ergebnis
# Features (wie am Pult): welche Attribute zusammengehören. Ein neuer Effekt ersetzt alte mit gleichem Feature.
FEATURES = {
    "bewegung": {"pan", "tilt", "punkt", "position"}, "helligkeit": {"helligkeit"}, "farbe": {"farbe", "farbrad"},
    "gobo": {"gobo", "gobo_drehung", "prisma"}, "strahl": {"zoom", "fokus", "iris", "frost", "strobo_hz"},
}
FORM_FEATURE = {**{a: "bewegung" for a in BEWEGUNGS_ARTEN}, **{a: "helligkeit" for a in HELLIGKEITS_ARTEN},
                **{a: "farbe" for a in FARB_ARTEN}, "gobo_wechsel": "gobo", "zoom_pump": "strahl"}


def ebene_von(effekt: dict) -> str:
    return effekt.get("ebene") or EBENE_STANDARD.get(effekt.get("art"), "buehne")


def faecher_von(effekt: dict) -> float:
    """Wie weit die Köpfe über die Breite verteilt sind (0 = alle auf eine Mitte). Über dem Publikum ist das
    Standard, auf der Bühne bleibt es wie früher bei 0."""
    if isinstance(effekt.get("faecher"), (int, float)):
        return float(effekt["faecher"])
    if effekt.get("art") == "kreuzen":
        return 0.0                                      # Kreuzen: beide fahren über die ganze Breite, gespiegelt
    return 0.0 if ebene_von(effekt) == "buehne" else 0.7


def effekt_sorte(art: str) -> str:
    """Feature einer Form (bewegung, helligkeit, farbe, gobo, strahl)."""
    return FORM_FEATURE.get(art, "helligkeit")


def ist_phaser(effekt: dict) -> bool:
    return "schritte" in effekt or "phaser" in effekt


def aufloesen(effekt: dict, pool: Optional[dict] = None) -> dict:
    """Ein Verweis {"phaser": "3"} wird zum ganzen Phaser (Felder im Cue gehen vor). Unbekannt: bleibt, wie er ist."""
    ref = effekt.get("phaser")
    if ref is None or not pool:
        return effekt
    vorlage = pool.get(str(ref))
    if vorlage is None:
        return effekt
    return {**{k: v for k, v in vorlage.items() if k not in ("nr", "name")}, **effekt}


def effekt_sorten(effekt: dict, pool: Optional[dict] = None) -> set:
    """Welche Features ein Effekt bewegt. Unbekannter Verweis: nur er selbst."""
    effekt = aufloesen(effekt, pool)
    if "art" in effekt:
        return {effekt_sorte(effekt["art"])}
    if "schritte" in effekt:
        felder = {f for schritt in effekt["schritte"] if isinstance(schritt, dict) for f in schritt_felder(schritt)}
        return {name for name, attribute in FEATURES.items() if felder & attribute} or {"leer"}
    return {f"phaser:{effekt.get('phaser')}"}


def effekte_zusammenfuehren(alt: list, neu: list, pool: Optional[dict] = None) -> list:
    """Neue Effekte ersetzen alte mit demselben Feature auf denselben Geräten, alle anderen laufen weiter."""
    ergebnis = [dict(e) for e in alt]
    for effekt in neu:
        sorten = effekt_sorten(effekt, pool)
        ergebnis = [e for e in ergebnis
                    if not (effekt_sorten(e, pool) & sorten and e.get("ziel") == effekt.get("ziel"))]
        ergebnis.append(dict(effekt))
    return ergebnis


# --- Prüfen ----------------------------------------------------------------------------------------------

def _zahl(wert) -> bool:
    return isinstance(wert, (int, float)) and not isinstance(wert, bool)


def pruefe_schritte(schritte, relativ=STANDARD_RELATIV) -> list:
    if not isinstance(schritte, list) or not 1 <= len(schritte) <= MAX_SCHRITTE:
        return [f"Ein Phaser hat 1 bis {MAX_SCHRITTE} Schritte."]
    fehler = []
    for nummer, schritt in enumerate(schritte, start=1):
        if not isinstance(schritt, dict) or not schritt:
            fehler.append(f"Schritt {nummer} ist leer.")
            continue
        if "uebergang" in schritt and schritt["uebergang"] not in UEBERGAENGE:
            fehler.append(f"Schritt {nummer}: Übergang ist weich, linear oder sprung.")
        je = schritt.get(JE_GERAET, {})
        if not (isinstance(je, dict) and all(isinstance(g, str) and isinstance(w, dict) and w for g, w in je.items())):
            fehler.append(f"Schritt {nummer}: je_geraet ist {{Gerät: Werte}}.")
            je = {}
        for werte in [{k: v for k, v in schritt.items() if k not in ("uebergang", JE_GERAET)}, *je.values()]:
            fehler += [f"Schritt {nummer}: {f}" for f in _pruefe_schritt_werte(werte, relativ)]
    return fehler


def _pruefe_schritt_werte(werte: dict, relativ) -> list:
    fehler = []
    fremd = set(werte) - (SCHRITT_FELDER - {"uebergang"})
    if fremd:
        fehler.append(f"{', '.join(sorted(fremd))} gibt es im Phaser nicht.")
    fehler += pruefe_werte([{"gruppe": "-", **{k: v for k, v in werte.items() if k not in relativ}}])
    for feld in relativ:
        if feld in werte and not (_zahl(werte[feld]) and -360 <= werte[feld] <= 360):
            fehler.append(f"{feld} relativ muss eine Zahl sein.")
    return fehler


def pruefe_effekt(effekt: dict, gruppen: list, geraete: list) -> list:
    fehler = []
    arten = [f for f in ("art", "schritte", "phaser") if f in effekt]
    if len(arten) != 1:
        fehler.append("Ein Effekt ist eine Form (art), ein Phaser (schritte) oder ein Verweis (phaser).")
    if "art" in effekt and effekt.get("art") not in EFFEKT_ARTEN:
        fehler.append(f"Unbekannte Effekt-Art {effekt.get('art')!r}.")
    if "phaser" in effekt and not (isinstance(effekt["phaser"], (str, int)) and not isinstance(effekt["phaser"], bool)
                                   and str(effekt["phaser"]).strip()):
        fehler.append("phaser ist die Nummer im Phaser-Pool.")
    relativ = effekt.get("relativ", list(STANDARD_RELATIV))
    if not (isinstance(relativ, list) and set(relativ) <= RELATIV_ERLAUBT):
        fehler.append(f"relativ geht für {', '.join(sorted(RELATIV_ERLAUBT))}.")
        relativ = []
    if "schritte" in effekt:
        fehler += pruefe_schritte(effekt["schritte"], relativ)
    ziel = effekt.get("ziel", {})
    if "gruppe" in ziel and ziel["gruppe"] not in gruppen:
        fehler.append(f"Gruppe {ziel['gruppe']!r} gibt es nicht.")
    if "geraete" in ziel and not set(ziel["geraete"]) <= set(geraete):
        fehler.append("Ein Gerät im Effekt ist nicht gepatcht.")
    if "gruppe" not in ziel and not ziel.get("geraete"):
        fehler.append("Der Effekt braucht Geräte oder eine Gruppe.")
    if "ebene" in effekt and effekt["ebene"] not in EBENEN:
        fehler.append("ebene ist buehne, publikum oder raum.")
    for feld, unten, oben in (("groesse", 0, 1), ("verteilung", 0, 1), ("beats", 0.25, 64), ("tiefe", 0, 1),
                              ("faecher", 0, 1), ("breite", 0.02, 1)):
        if feld in effekt and not (_zahl(effekt[feld]) and unten <= effekt[feld] <= oben):
            fehler.append(f"{feld} muss zwischen {unten:g} und {oben:g} liegen.")
    tempo = effekt.get("tempo", "musik")
    if tempo != "musik" and not (_zahl(tempo) and 10 <= tempo <= 300):
        fehler.append('tempo ist "musik" oder 10 bis 300 BPM.')
    if "speed" in effekt and not (isinstance(effekt["speed"], int) and 1 <= effekt["speed"] <= SPEED_ANZAHL):
        fehler.append(f"speed ist ein Speed-Master von 1 bis {SPEED_ANZAHL}.")
    if "phase" in effekt:
        phase = effekt["phase"]
        if not (isinstance(phase, list) and len(phase) == 2 and all(_zahl(p) and -3600 <= p <= 3600 for p in phase)):
            fehler.append("phase ist [von, bis] in Grad, zum Beispiel [0, 360].")
    if "richtung" in effekt and effekt["richtung"] not in RICHTUNGEN:
        fehler.append("richtung ist vor, zurueck oder pendel.")
    if "uebergang" in effekt and effekt["uebergang"] not in UEBERGAENGE:
        fehler.append("uebergang ist weich, linear oder sprung.")
    fehler += mx.pruefe(effekt.get("matricks"))
    fehler += [f"Unbekannte Farbe: {f}." for f in effekt.get("farben", []) if not ist_farbe(str(f))]
    if "gobos" in effekt and not (isinstance(effekt["gobos"], list) and all(isinstance(g, str) for g in effekt["gobos"])):
        fehler.append("gobos ist eine Liste von Gobo-Namen.")
    return fehler


# --- Rechnen --------------------------------------------------------------------------------------------

def _weich(t: float) -> float:
    return 0.5 - 0.5 * math.cos(math.pi * t)


def _uebergang(art: str, t: float) -> float:
    if art == "sprung":
        return 0.0
    return t if art == "linear" else _weich(t)


def _mix(a, b, t):
    if a is None or b is None:
        return b if a is None else a
    if isinstance(a, tuple):
        return tuple(x + (y - x) * t for x, y in zip(a, b))
    return a + (b - a) * t


class Effekte:
    """Rechnet Effekte aus. Jeder Effekt läuft auf einem Speed-Master (Musik oder feste BPM)."""

    def __init__(self, patch, buehne, positionen: dict, speed: Optional[SpeedMasters] = None,
                 pool: Optional[dict] = None):
        self.patch, self.buehne, self.positionen = patch, buehne, positionen
        self.speed = speed if speed is not None else SpeedMasters()
        self.pool = pool if pool is not None else {}       # Phaser-Pool: Nummer -> Phaser
        self.musik_beats = 0.0          # gezählte Beats seit Start, läuft mit dem Musiktempo
        self.zeit = 0.0
        self.winkel = {}                # letzte Stellung pro Gerät, für kurze Wege
        self._sicher = {}               # (Gerät, x) -> tiefste sichere Höhe an der hinteren Wand
        self.zeit_skaliert = 0.0        # für Effekte mit festen BPM ("tempo": 120): läuft mit Speed-Master 1

    # --- Uhr ------------------------------------------------------------------------------------

    @property
    def faktor(self) -> float:
        """Faktor von Speed-Master 1 (früher: der Tempo-Fader)."""
        return self.speed[1].faktor

    def faktor_setzen(self, faktor: float, nr: int = 1) -> None:
        self.speed[nr].faktor_setzen(faktor, self.musik_beats)

    def effekt_beats(self, tempo, speed: Optional[int] = None) -> float:
        """Wie viele Beats ein Effekt schon gelaufen ist."""
        if speed:
            return self.speed[speed].stand(self.musik_beats)
        if tempo == "musik":
            return self.speed[1].stand(self.musik_beats)
        return self.zeit_skaliert * tempo / 60.0

    def takt(self, dauer: float, musik_bpm: float, beat: bool = False, eins: bool = False,
             takt_stelle: Optional[float] = None) -> None:
        """Die Effekt-Uhr zählt Beats. Ganze Beats liegen auf den Schlägen, Vielfache von 4 auf der Takt-Eins,
        damit Farbwechsel und Bewegungen mit dem Takt beginnen.

        takt_stelle: Beat-Nummer laut Probe (Song-Start), dann zählt die Uhr genau wie die Probe.
        eins: dieser Schlag ist laut Takt-Folger die Eins (Automatik und Cues ohne Song)."""
        vorher = self.musik_beats
        self.zeit += dauer
        self.zeit_skaliert += dauer * self.speed[1].faktor * (0.0 if self.speed[1].stopp else 1.0)
        self.musik_beats += dauer * musik_bpm / 60.0
        if beat:
            gezaehlt = round(self.musik_beats)
            if takt_stelle is not None:
                self.musik_beats += round(takt_stelle) - gezaehlt          # die Nummer des Schlags laut Probe
            elif eins:
                rest = gezaehlt % 4                                       # auf das nächste Vielfache von 4
                self.musik_beats -= rest if rest <= 2 else rest - 4
            # Einrasten: Die Effekt-Uhr wird sanft auf den gehörten Schlag gezogen,
            # so landet der Puls auf dem Beat statt irgendwo dazwischen.
            rest = self.musik_beats % 1.0
            fehler = rest if rest < 0.5 else rest - 1.0
            self.musik_beats -= 0.25 * fehler
        self.speed.takt(dauer, vorher, self.musik_beats)

    def auf_schlag(self) -> None:
        """Tap: Genau jetzt ist ein Schlag."""
        self.musik_beats = float(round(self.musik_beats))

    # --- Geräte und Phase -------------------------------------------------------------------------

    def geraete(self, effekt: dict) -> list:
        """Die Geräte in der Reihenfolge des Effekts (Auswahl-Reihenfolge), bei Gruppen wie in der Gruppe."""
        ziel = effekt.get("ziel", {})
        if "geraete" in ziel:
            nach_id = {g["id"]: g for g in self.patch.geraete}
            return [nach_id[i] for i in dict.fromkeys(ziel["geraete"]) if i in nach_id]
        return self.patch.in_gruppe(ziel.get("gruppe", ""))

    def phasen(self, effekt: dict, anzahl: int) -> list:
        """Versatz (0 bis 1) für jedes Gerät, None = macht gerade nicht mit (MAtricks Interleave).

        Phase wie am Pult: Ein Gerät mit Phase 90 läuft eine Viertelrunde hinter dem mit Phase 0 (der Chase geht
        vom ersten zum letzten Gerät). Die alte „verteilung“ (bis 3.4) rechnet weiter wie früher."""
        art = effekt.get("art")
        neu = "phase" in effekt or not mx.leer(effekt.get("matricks")) or (
            "verteilung" not in effekt and art in STANDARD_VERTEILUNG)
        if neu:
            von, bis = effekt.get("phase", [0, 360 * STANDARD_VERTEILUNG.get(art, 1.0)])
            stellen = mx.stellen(anzahl, effekt.get("matricks"))
            einheiten = len({s for s in stellen if s is not None})
            if bis != von and (bis - von) % 360 == 0 and einheiten > 1:
                # Ein ganzer Kreis (0 bis 360): gleichmäßig verteilt – das letzte Gerät nicht wieder wie das erste
                bis = von + (bis - von) * (einheiten - 1) / einheiten
            return [None if s is None else -(von + (bis - von) * s) / 360.0 for s in stellen]
        verteilung = effekt.get("verteilung", 0.0)
        return [verteilung * nummer / max(anzahl, 1) for nummer in range(anzahl)]

    def anwenden(self, effekt: dict, zustand: dict) -> dict:
        """Legt einen Effekt über den Zustand. Gibt den neuen Zustand zurück."""
        effekt = aufloesen(effekt, self.pool)
        if "art" not in effekt and "schritte" not in effekt:
            return zustand                                       # Verweis auf einen gelöschten Phaser
        beats = effekt.get("beats", STANDARD_BEATS.get(effekt.get("art"), 4))
        runden = self.effekt_beats(effekt.get("tempo", "musik"), effekt.get("speed")) / beats
        return self._anwenden_bei(effekt, zustand, runden)

    def vorschau(self, effekt: dict, zustand: dict, punkte: int = 48) -> dict:
        """Eine Runde des Effekts für den Phaser-Editor: für jedes Gerät `punkte` Werte (Pan, Tilt, Helligkeit,
        Farbe) und seine Phase. Ändert nichts am laufenden Licht."""
        effekt = aufloesen(effekt, self.pool)
        if "art" not in effekt and "schritte" not in effekt:
            return {"geraete": [], "punkte": 0}
        winkel = dict(self.winkel)
        try:
            geraete = self.geraete(effekt)
            versaetze = self.phasen(effekt, len(geraete))
            bis = 2.0 if effekt.get("richtung") == "pendel" else 1.0
            kurven = {g["id"]: [] for g in geraete}
            for k in range(punkte):
                bild = self._anwenden_bei(effekt, zustand, bis * k / punkte)
                for g in geraete:
                    e = bild.get(g["id"])
                    if e is None:
                        kurven[g["id"]].append(None)
                        continue
                    farbe = [round(float(f), 3) for f in e.farbe[:3]] if e.farbe is not None else None
                    kurven[g["id"]].append([None if e.pan is None else round(e.pan, 1),
                                            None if e.tilt is None else round(e.tilt, 1),
                                            round(e.helligkeit, 3), farbe])
            return {"punkte": punkte, "geraete": [
                {"id": g["id"], "name": g.get("name", g["id"]), "kurve": kurven[g["id"]],
                 "phase": None if v is None else round((-v * 360.0) % 360.0, 1)}
                for g, v in zip(geraete, versaetze)]}
        finally:
            self.winkel.clear()
            self.winkel.update(winkel)

    def _anwenden_bei(self, effekt: dict, zustand: dict, runden: float) -> dict:
        """Der Effekt (schon aufgelöst) an dieser Stelle der Zeit (in Runden)."""
        ergebnis = dict(zustand)
        geraete = self.geraete(effekt)
        bewegung = effekt.get("art") in BEWEGUNGS_ARTEN or "bewegung" in effekt_sorten(effekt)
        stellen = self._stellen(geraete) if bewegung else {}
        versaetze = self.phasen(effekt, len(geraete))
        dran = sum(1 for v in versaetze if v is not None)
        breite = effekt.get("breite")
        if breite is None and effekt.get("art") in ("dimmer_chase", "strobo_chase"):
            breite = 1.0 / max(dran, 1) if dran > 1 else 0.5
        richtung = effekt.get("richtung", "vor")
        for geraet, versatz in zip(geraete, versaetze):
            if versatz is None:
                continue
            phase = self._richtung(runden, versatz, richtung)
            aktiv = True
            if breite is not None and breite < 1.0:
                aktiv = phase < breite
                phase = phase / breite if aktiv else 0.0
            e = ergebnis.get(geraet["id"], Eigenschaften(helligkeit=1.0))
            stelle = stellen.get(geraet["id"], 0.0)
            if "schritte" in effekt:
                neu = self._phaser(effekt, geraet, phase, richtung == "pendel", e, aktiv)
            else:
                neu = self._wirkung(effekt, geraet, phase, e, stelle)
                if not aktiv:
                    if effekt["art"] in HELLIGKEITS_ARTEN:
                        neu = e.kopie(helligkeit=0.0)
            ergebnis[geraet["id"]] = neu
        return ergebnis

    @staticmethod
    def _richtung(runden: float, versatz: float, richtung: str) -> float:
        """Stelle in der Runde (0 bis 1). zurueck: Die Zeit läuft rückwärts (Kreis andersherum, Chase vom letzten
        zum ersten). pendel: jedes Gerät eine Runde hin und eine Runde zurück, ohne Sprung."""
        if richtung == "zurueck":
            return (versatz - runden) % 1.0
        if richtung == "pendel":
            u = (runden + versatz) % 2.0
            return u if u <= 1.0 else 2.0 - u
        return (runden + versatz) % 1.0

    def _stellen(self, geraete: list) -> dict:
        """Wo jedes Gerät in der Reihe steht, von links (-1) nach rechts (+1) – nach dem Ort auf der Bühne.
        Damit fächern die Strahlen auf, ohne sich zu überkreuzen."""
        orte = []
        for nummer, geraet in enumerate(geraete):
            ort = self.buehne.geraet(geraet["id"]) or {}
            orte.append((ort.get("x", nummer), nummer, geraet["id"]))
        orte.sort()
        if len(orte) < 2:
            return {g[2]: 0.0 for g in orte}
        return {gid: -1.0 + 2.0 * stelle / (len(orte) - 1) for stelle, (_x, _n, gid) in enumerate(orte)}

    # --- Formen --------------------------------------------------------------------------------------

    def _wirkung(self, effekt: dict, geraet: dict, phase: float, e: Eigenschaften, stelle: float = 0.0) -> Eigenschaften:
        art = effekt["art"]
        # "tiefe": wie weit das Licht zwischendurch heruntergeht. 1 = ganz aus, 0.5 = halb.
        if art == "dimmer_welle":
            tiefe = effekt.get("tiefe", 0.6)
            return e.kopie(helligkeit=e.helligkeit * (1.0 - tiefe * (0.5 - 0.5 * math.sin(2 * math.pi * phase))))
        if art == "dimmer_puls":
            tiefe = effekt.get("tiefe", 0.5)
            return e.kopie(helligkeit=e.helligkeit * (1.0 - tiefe * (1.0 - math.exp(-phase * 5.0))))
        if art in ("dimmer_chase", "strobo_chase"):
            return e                                     # an, solange die Breite läuft (sonst aus, siehe anwenden)
        if art == "farbwechsel":
            farben = effekt.get("farben") or ["rot", "blau"]
            return e.kopie(farbe=lies_farbe(farben[int(phase * len(farben)) % len(farben)]))
        if art == "regenbogen":
            return e.kopie(farbe=colorsys.hsv_to_rgb(phase % 1.0, 1.0, 1.0), farbrad=None)
        if art == "gobo_wechsel":
            gobos = effekt.get("gobos") or self._gobos(geraet)
            return e.kopie(gobo=gobos[int(phase * len(gobos)) % len(gobos)]) if gobos else e
        if art == "zoom_pump":
            hub = effekt.get("groesse", 1.0)
            return e.kopie(zoom=0.5 - hub / 2 + hub * (0.5 - 0.5 * math.cos(2 * math.pi * phase)))
        if bereiche_von(self.patch, geraet) is None:
            return e
        punkt = self._punkt(effekt, phase, geraet, stelle)
        if punkt is None:
            return e
        return self._zielen(geraet, punkt, e)

    def _zielen(self, geraet: dict, punkt: tuple, e: Eigenschaften) -> Eigenschaften:
        try:
            pan, tilt = zeige_auf(geraet, punkt, self.patch, self.buehne, self.winkel.get(geraet["id"]))
        except ZielAusserhalb:
            return e
        self.winkel[geraet["id"]] = (pan, tilt)
        return e.kopie(pan=pan, tilt=tilt)

    def _gobos(self, geraet: dict) -> list:
        """Die Gobos eines Geräts laut Katalog (ohne „Offen“)."""
        try:
            typ = self.patch.typ(geraet)
        except Exception:
            return []
        for _, kanal in typ.kanaele_im_modus(geraet["modus"]):
            if kanal["typ"] == "gobo":
                return [b["name"] for b in kanal.get("bereiche", [])
                        if b["typ"] == "platz" and b.get("name") and b["name"].lower() != "offen"]
        return []

    def _mitte_x_y(self, effekt: dict) -> tuple:
        mitte = effekt.get("mitte")
        if isinstance(mitte, dict):
            return mitte["x"], mitte["y"]
        if mitte in self.positionen:
            return self.positionen[mitte]["x"], self.positionen[mitte]["y"]
        return 0.0, self.buehne.daten["buehne"]["tiefe_m"] / 2

    @staticmethod
    def _zufall(geraet: Optional[dict], w: float) -> tuple:
        """Ein Weg, der nach Zufall aussieht, aber in jeder Runde gleich ist – für jedes Gerät ein anderer."""
        saat = zlib.crc32(str(geraet["id"] if geraet else "").encode())
        a, b, c, d = ((saat >> s) % 628 / 100 for s in (0, 8, 16, 24))
        x = 0.65 * math.sin(w + a) + 0.35 * math.sin(3 * w + b)
        y = 0.6 * math.sin(2 * w + c) + 0.4 * math.sin(5 * w + d)
        return x, y

    def _punkt(self, effekt: dict, phase: float, geraet: Optional[dict] = None, stelle: float = 0.0):
        """Wohin ein Kopf in diesem Moment zeigt. None: Dieses Gerät kann hier nicht sicher mitmachen."""
        art = effekt["art"]
        ebene = ebene_von(effekt)
        r = effekt.get("groesse", 0.5)
        w = 2 * math.pi * phase
        spiegel = -1.0 if stelle > 0 else 1.0                   # Kreuzen: linke und rechte Köpfe gegeneinander
        mx_, my = self._mitte_x_y(effekt)
        if ebene == "buehne":
            ort = self.buehne.geraet(geraet["id"]) if geraet is not None else None
            if ort is not None and ort.get("z", 9.9) < BODEN_HOEHE_M + 1.0:
                return None                 # steht selbst am Boden: kann nicht auf den Boden zeigen (Strahl ginge waagerecht)
            breite = self.buehne.daten["buehne"]["breite_m"] * 0.8
            cx = mx_ + stelle * breite / 2 * faecher_von(effekt)
            radius = RADIUS_M * r
            if art == "kreis":
                return (cx + radius * math.cos(w), my + radius * math.sin(w) * 0.7, BODEN_HOEHE_M)
            if art == "acht":
                return (cx + radius * math.sin(w), my + radius * 0.5 * math.sin(2 * w), BODEN_HOEHE_M)
            if art in ("schwenk", "publikum"):
                return (cx + 1.5 * radius * math.sin(w), my, BODEN_HOEHE_M)
            if art in ("nicken", "welle"):
                return (cx, my + radius * math.sin(w), BODEN_HOEHE_M)
            if art == "ballyhoo":
                return (cx + radius * (0.75 * math.sin(w) + 0.25 * math.sin(3 * w)),
                        my + radius * 0.8 * math.sin(2 * w + 0.6), BODEN_HOEHE_M)
            if art == "zufall":
                zx, zy = self._zufall(geraet, w)
                return (cx + radius * zx, my + radius * 0.7 * zy, BODEN_HOEHE_M)
            if art == "faecher":
                return (mx_ + stelle * breite / 2 * max(r, 0.2) * (0.5 - 0.5 * math.cos(w)), my, BODEN_HOEHE_M)
            return (cx + spiegel * 1.5 * radius * math.sin(w), my, BODEN_HOEHE_M)        # kreuzen
        # Über das Publikum oder hoch in den Raum: Ziele an der hinteren Wand des Saals
        publikum = self.buehne.publikum
        breite = (publikum["x_bis_m"] - publikum["x_von_m"]) * 0.9
        f = faecher_von(effekt)
        # Aufgefächert hat jeder Kopf seinen Teil der Breite; zusammen bleiben sie über dem Publikum (Größe 1 = ganz)
        cx = mx_ + stelle * breite / 2 * f * 0.5
        weite = breite / 2 * r * (1 - f * 0.5)
        hoch = HOEHE_M * r
        if art == "kreis":
            x, auf = cx + 0.5 * weite * math.cos(w), 0.5 * (1 + math.sin(w))
        elif art == "acht":
            x, auf = cx + 0.6 * weite * math.sin(w), 0.5 * (1 + math.sin(2 * w))
        elif art in ("schwenk", "publikum"):
            x, auf = cx + weite * math.sin(w), 0.0
        elif art in ("nicken", "welle"):
            x, auf = cx, 0.5 - 0.5 * math.cos(w)
        elif art == "ballyhoo":
            x, auf = cx + weite * (0.75 * math.sin(w) + 0.25 * math.sin(3 * w)), 0.5 + 0.5 * math.sin(2 * w + 0.6)
        elif art == "zufall":
            zx, zy = self._zufall(geraet, w)
            x, auf = cx + weite * zx, 0.5 + 0.5 * zy
        elif art == "faecher":
            x, auf = mx_ + stelle * breite / 2 * max(r, 0.2) * (0.5 - 0.5 * math.cos(w)), 0.0
        else:                                                   # kreuzen
            x, auf = cx + spiegel * weite * math.sin(w), 0.0
        y = publikum["y_von_m"] - publikum.get("sicherheitsabstand_m", 0.0)
        unten = self._sicher_hoehe(geraet, x, y) if geraet is not None else self.buehne.traverse["hoehe_m"] + 1.0
        if unten is None:
            return None
        return (x, y, unten + (RAUM_EXTRA_M if ebene == "raum" else 0.0) + hoch * auf)

    # --- Phaser mit Schritten -------------------------------------------------------------------------

    def _phaser(self, effekt: dict, geraet: dict, phase: float, pendel: bool, e: Eigenschaften,
                aktiv: bool) -> Eigenschaften:
        """phase ist schon in Richtung gedreht. Pendel: hin und zurück über die Schritte (ohne den Weg vom letzten
        zum ersten), sonst im Kreis (nach dem letzten Schritt geht es zum ersten)."""
        schritte = [schritt_fuer(s, geraet["id"]) for s in effekt["schritte"] if isinstance(s, dict)]
        if not schritte:
            return e
        n = len(schritte)
        if not aktiv:
            k, k2, t = 0, 0, 0.0
        elif pendel and n > 1:
            s = phase * (n - 1)
            k = min(int(s), n - 2)
            k2, t = k + 1, s - k
        else:
            s = phase * n
            k = int(s) % n
            k2, t = (k + 1) % n, s - int(s)
        uebergang = schritte[k].get("uebergang", effekt.get("uebergang", "weich"))
        u = _uebergang(uebergang, t)
        relativ = set(effekt.get("relativ", STANDARD_RELATIV))
        groesse = effekt.get("groesse", 1.0)
        aenderung = {}
        felder = {f for schritt in schritte for f in schritt}
        for feld in ZAHL_ATTRIBUTE:
            if feld not in felder or feld in ("pan", "tilt") and ("punkt" in felder or "position" in felder):
                continue
            grund = getattr(e, feld)
            if feld in relativ:
                a, b = (schritte[i].get(feld, 0.0 if feld != "helligkeit" else 1.0) for i in (k, k2))
                wert = _mix(a, b, u)
                if feld == "helligkeit":
                    aenderung[feld] = (grund or 0.0) * (1.0 - groesse + groesse * wert)
                else:
                    aenderung[feld] = (grund or 0.0) + groesse * wert
            else:
                a, b = (schritte[i].get(feld, grund) for i in (k, k2))
                aenderung[feld] = _mix(a, b, u)
        if "farbe" in felder:
            a, b = (lies_farbe(schritte[i]["farbe"]) if "farbe" in schritte[i] else e.farbe for i in (k, k2))
            aenderung["farbe"] = _mix(a, b, u)
            aenderung.setdefault("farbrad", None)
        for feld in SCHALT_ATTRIBUTE:
            if feld in felder:
                quelle = schritte[k2] if u >= 0.5 and uebergang != "sprung" else schritte[k]
                aenderung[feld] = quelle.get(feld, getattr(e, feld))
        if not aktiv and "helligkeit" in felder:
            aenderung["helligkeit"] = 0.0
        e = e.kopie(**aenderung)
        if ("punkt" in felder or "position" in felder) and bereiche_von(self.patch, geraet) is not None:
            punkte = [self._schritt_punkt(s) for s in schritte]
            if punkte[k] is None or punkte[k2] is None:
                # Gemischt (Position-Preset, dann Pan/Tilt): beide Schritte als Pan/Tilt dieses Geräts
                a, b = (self._pan_tilt(geraet, schritte[i], punkte[i], e, relativ) for i in (k, k2))
                if a is not None and b is not None:
                    e = e.kopie(pan=_mix(a[0], b[0], u), tilt=_mix(a[1], b[1], u))
            elif punkte[k] is not None and punkte[k2] is not None:
                bekannt = [p for p in punkte if p is not None]
                mitte = tuple(sum(p[i] for p in bekannt) / len(bekannt) for i in range(3))
                p = _mix(punkte[k], punkte[k2], u)
                p = tuple(m + (q - m) * groesse for m, q in zip(mitte, p))
                p = self._sicherer_punkt(geraet, p)
                if p is not None:
                    e = self._zielen(geraet, p, e)
        return e

    def _pan_tilt(self, geraet: dict, schritt: dict, punkt: Optional[tuple], e: Eigenschaften,
                  relativ: set) -> Optional[tuple]:
        if punkt is not None:
            sicher = self._sicherer_punkt(geraet, punkt)
            if sicher is None:
                return None
            ziel = self._zielen(geraet, sicher, e)
            return (ziel.pan, ziel.tilt) if ziel.pan is not None and ziel.tilt is not None else None
        pan, tilt = e.pan or 0.0, e.tilt or 0.0
        if "pan" in schritt:
            pan = pan + schritt["pan"] if "pan" in relativ else schritt["pan"]
        if "tilt" in schritt:
            tilt = tilt + schritt["tilt"] if "tilt" in relativ else schritt["tilt"]
        return pan, tilt

    def _schritt_punkt(self, schritt: dict) -> Optional[tuple]:
        punkt = schritt.get("punkt")
        if punkt is None and schritt.get("position") in self.positionen:
            punkt = self.positionen[schritt["position"]]
        if not isinstance(punkt, dict):
            return None
        return (float(punkt["x"]), float(punkt["y"]), float(punkt["z"]))

    def _sicherer_punkt(self, geraet: dict, punkt: tuple) -> Optional[tuple]:
        """Ein Bühnenpunkt (XYZ) aus einem Phaser: Ginge der Strahl dorthin durchs Publikum, wandert das Ziel an die
        hintere Wand auf die sichere Höhe (wie bei den Formen über dem Publikum)."""
        from .sperrzone import zielt_ins_publikum
        ort = self.buehne.geraet(geraet["id"])
        if ort is None:
            return None
        publikum = self.buehne.publikum
        start = (ort["x"], ort["y"], ort["z"])
        d = tuple(p - s for p, s in zip(punkt, start))
        laenge = math.sqrt(sum(v * v for v in d)) or 1.0
        if not zielt_ins_publikum(start, tuple(v / laenge for v in d), publikum, self._kegel(geraet)):
            return punkt
        y = publikum["y_von_m"] - publikum.get("sicherheitsabstand_m", 0.0)
        unten = self._sicher_hoehe(geraet, punkt[0], y)
        return None if unten is None else (punkt[0], y, max(unten, punkt[2]))

    def _kegel(self, geraet: dict) -> float:
        try:
            return self.patch.typ(geraet).daten.get("physik", {}).get("abstrahlwinkel_grad") or 15.0
        except Exception:
            return 15.0

    # --- Sicherheit -------------------------------------------------------------------------------------

    def _sicher_hoehe(self, geraet: dict, x: float, y: float) -> Optional[float]:
        """Die tiefste Höhe an der hinteren Wand, ab der Strahl und Kegelrand dieses Geräts nicht mehr ins Publikum
        (bis Kopfhöhe plus Abstand) gehen – plus etwas Luft, und nie tiefer als 1 m über Kopfhöhe. Gleiche Rechnung
        wie die Sperrzone der Prüfung. Gerechnet auf 25 cm genau; es zählt die ungünstigste Nachbarstelle."""
        stelle = round(x * 4) / 4
        hoehen = [self._sicher_an(geraet, stelle + d, y) for d in (-0.25, 0.0, 0.25)]
        return None if None in hoehen else max(hoehen)

    def _sicher_an(self, geraet: dict, x: float, y: float) -> Optional[float]:
        from .sperrzone import zielt_ins_publikum
        ort = self.buehne.geraet(geraet["id"])
        schluessel = (geraet["id"], x, y, None if ort is None else (ort.get("x"), ort.get("y"), ort.get("z")))
        if schluessel in self._sicher:                          # (Kopf umgehängt: neuer Schlüssel, neu rechnen)
            return self._sicher[schluessel]
        ergebnis = None
        if ort is not None:
            kegel = self._kegel(geraet)
            start = (ort["x"], ort["y"], ort["z"])
            publikum = self.buehne.publikum

            def frei(z):
                # Richtung mit Länge 1 – wie bei der Prüfung; sonst rechnet kegel_rand den Kegel viel zu schmal
                d = (x - start[0], y - start[1], z - start[2])
                laenge = math.sqrt(d[0] ** 2 + d[1] ** 2 + d[2] ** 2) or 1.0
                return not zielt_ins_publikum(start, (d[0] / laenge, d[1] / laenge, d[2] / laenge), publikum, kegel)

            oben = 30.0
            if frei(oben):
                # Von oben nach unten die erste Höhe suchen, die ins Publikum ginge. (Von unten suchen geht nicht:
                # Neben dem Publikum ist „ganz tief“ wieder frei, der Strahl geht dort neben den Leuten zu Boden.)
                z = oben
                while z > 0 and frei(z - 0.25):
                    z -= 0.25
                if z > 0:
                    tief, hoch = z - 0.25, z
                    for _ in range(8):                          # genauer bis auf 1 mm
                        mitte = (tief + hoch) / 2
                        tief, hoch = (tief, mitte) if frei(mitte) else (mitte, hoch)
                    z = hoch
                ergebnis = max(z + SICHER_EXTRA_M, publikum["kopfhoehe_m"] + 1.0)
        self._sicher[schluessel] = ergebnis
        return ergebnis
