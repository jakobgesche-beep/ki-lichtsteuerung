"""Timecode wie am Profi-Pult: Cues liegen auf einer Zeitleiste und kommen von selbst zur richtigen Zeit.

    {"nr": 1, "name": "Intro", "song": "Hh", "dauer_s": 214.0, "ende_aus": true,
     "ereignisse": [
        {"t": 12.5, "executor": 3, "aktion": "cue", "cue": 2},     # Fader 3: Cue 2 (Cue-Nummer, auch 2.5)
        {"t": 30.0, "executor": 3, "aktion": "aus"},               # Fader 3 aus
        {"t": 31.0, "aktion": "befehl", "befehl": "Macro 2"},      # eine Befehlszeile
     ]}

Die Uhr:
    Intern      Play drücken, die Uhr läuft los (im Timecode-Fenster mit dem Ton der Probe, wenn ein Song dran hängt).
    Song        Gehört ein Song dazu, läuft der Timecode beim Song-Start von selbst mit – an der Stelle, an der die
                Band gerade ist (auch bei „nächster Teil“). Bei „Probe ansehen“ genauso.

Springt die Uhr (Song: nächster Teil, oder in der Zeitleiste geklickt), stellt das Pult jeden Fader des Timecodes so,
wie er an dieser Stelle steht: letzter Cue davor, oder aus (Befehle werden dabei nicht nachgeholt).

Aufnehmen: Record Timecode 1 – die Uhr läuft, jedes Go, Go−, Goto und Off auf einem Fader kommt mit der Zeit hinein
(Folgen-Cues nicht: Die kommen beim Abspielen von selbst). Record Off speichert. Was schon drin ist, läuft dabei mit.
"""
from __future__ import annotations

import re
from typing import Optional

MAX_EREIGNISSE = 5000
MAX_DAUER_S = 3 * 3600.0
STANDARD_DAUER_S = 300.0
MAX_LAENGE = 200
SPRUNG_S = 1.0               # springt die Uhr weiter als das (oder zurück): Fader neu stellen statt Ereignisse feuern
GLEICH_S = 0.05              # so nah beieinander gilt beim Aufnehmen als dasselbe Ereignis
AKTIONEN = ("cue", "aus", "befehl")
NICHT_IM_TIMECODE = re.compile(r"^\s*(timecode|record|aufnehmen)\b", re.IGNORECASE)


def _zahl(wert) -> bool:
    return isinstance(wert, (int, float)) and not isinstance(wert, bool)


def pruefe(eintrag: dict) -> list:
    fehler = []
    dauer = eintrag.get("dauer_s", STANDARD_DAUER_S)
    if not _zahl(dauer) or not 1.0 <= dauer <= MAX_DAUER_S:
        fehler.append(f"Die Länge geht von 1 s bis {int(MAX_DAUER_S // 3600)} Stunden.")
    song = eintrag.get("song")
    if song is not None and (not isinstance(song, str) or not song.strip()):
        fehler.append("Der Song ist ein Name (oder keiner).")
    if not isinstance(eintrag.get("ende_aus", True), bool):
        fehler.append("„Am Ende aus“ ist an oder aus.")
    ereignisse = eintrag.get("ereignisse", [])
    if not isinstance(ereignisse, list):
        return fehler + ["Die Ereignisse sind eine Liste."]
    if len(ereignisse) > MAX_EREIGNISSE:
        return fehler + [f"Höchstens {MAX_EREIGNISSE} Ereignisse pro Timecode."]
    for nr, e in enumerate(ereignisse, start=1):
        if not isinstance(e, dict):
            fehler.append(f"Ereignis {nr}: kaputt.")
            continue
        aktion = e.get("aktion")
        if aktion not in AKTIONEN:
            fehler.append(f"Ereignis {nr}: Aktion ist cue, aus oder befehl.")
            continue
        if not _zahl(e.get("t")) or not 0.0 <= e["t"] <= MAX_DAUER_S:
            fehler.append(f"Ereignis {nr}: Die Zeit fehlt oder passt nicht.")
        erlaubt = {"t", "aktion"}
        if aktion == "befehl":
            erlaubt |= {"befehl"}
            befehl = e.get("befehl")
            if not isinstance(befehl, str) or not befehl.strip():
                fehler.append(f"Ereignis {nr}: Da fehlt der Befehl.")
            elif len(befehl) > MAX_LAENGE:
                fehler.append(f"Ereignis {nr}: Der Befehl ist zu lang (höchstens {MAX_LAENGE} Zeichen).")
            elif NICHT_IM_TIMECODE.match(befehl):
                fehler.append(f"Ereignis {nr}: Ein Timecode startet keinen Timecode und nimmt nichts auf.")
        else:
            erlaubt |= {"executor", "cue"} if aktion == "cue" else {"executor"}
            ex = e.get("executor")
            if not isinstance(ex, int) or isinstance(ex, bool) or not 1 <= ex <= 999:
                fehler.append(f"Ereignis {nr}: Welcher Fader? (eine Nummer)")
            if aktion == "cue" and (not _zahl(e.get("cue")) or e["cue"] <= 0):
                fehler.append(f"Ereignis {nr}: Welcher Cue? (eine Nummer wie 3 oder 2.5)")
        if set(e) - erlaubt:
            fehler.append(f"Ereignis {nr}: Unbekannte Felder {sorted(set(e) - erlaubt)}.")
    return fehler


def geordnet(ereignisse: list) -> list:
    """Nach der Zeit (bei gleicher Zeit bleibt die Reihenfolge)."""
    return sorted(ereignisse, key=lambda e: e["t"])


def executoren(ereignisse: list) -> list:
    """Die Fader, die der Timecode steuert (Spuren), aufsteigend."""
    return sorted({e["executor"] for e in ereignisse if "executor" in e})


def stand_bei(ereignisse: list, stelle: float) -> dict:
    """Wie jeder Fader an dieser Stelle steht: {Fader: letztes cue/aus-Ereignis davor oder None (= noch aus)}."""
    stand = {ex: None for ex in executoren(ereignisse)}
    for e in geordnet(ereignisse):
        if e["t"] > stelle + 0.01:
            break
        if e["aktion"] in ("cue", "aus"):
            stand[e["executor"]] = e
    return stand


def zusammenfuehren(alt: list, neu: list) -> list:
    """Aufnahme einarbeiten: Neues kommt dazu, ein schon vorhandenes gleiches Ereignis (gleicher Fader, gleiche Aktion,
    fast gleiche Zeit) nicht doppelt."""
    ergebnis = [dict(e) for e in alt]
    for e in neu:
        doppelt = any(abs(a["t"] - e["t"]) <= GLEICH_S and a.get("executor") == e.get("executor")
                      and a["aktion"] == e["aktion"] and a.get("cue") == e.get("cue") for a in ergebnis)
        if not doppelt:
            ergebnis.append(dict(e))
    return geordnet(ergebnis)


def zeit_text(sekunden: float) -> str:
    """75.3 → „1:15.3“."""
    sekunden = max(0.0, float(sekunden))
    minuten = int(sekunden // 60)
    return f"{minuten}:{sekunden - 60 * minuten:04.1f}"


class Lauf:
    """Ein laufender Timecode: wo die Uhr steht und welche Ereignisse schon dran waren.

    takt: "intern" (eigene Uhr), "song" (Song-Start) oder "probe" (Probe ansehen). Bei Song und Probe gibt das Pult
    die Stelle jedes Bild herein.
    """

    def __init__(self, eintrag: dict, jetzt: float, ab_s: float = 0.0, takt: str = "intern",
                 aufnahme: bool = False):
        self.nr, self.name = eintrag["nr"], eintrag["name"]
        self.song: Optional[str] = eintrag.get("song")
        self.dauer = float(eintrag.get("dauer_s", STANDARD_DAUER_S))
        self.ende_aus = bool(eintrag.get("ende_aus", True))
        self.takt = takt
        self.start, self.ab = jetzt, max(0.0, float(ab_s))
        self.pause_bei: Optional[float] = None      # intern angehalten: an dieser Stelle
        self.letzte: Optional[float] = None         # Stelle beim letzten Bild (None: als Nächstes alles neu stellen)
        self.stelle_jetzt = self.ab
        self.aufnahme = aufnahme
        self.neu: list = []                         # beim Aufnehmen dazugekommen (noch nicht gespeichert)

    # --- Uhr ---------------------------------------------------------------------------------------------

    def intern(self, jetzt: float) -> float:
        if self.pause_bei is not None:
            return self.pause_bei
        return self.ab + (jetzt - self.start)

    def pause(self, jetzt: float) -> bool:
        """Nur bei der eigenen Uhr: anhalten, nochmal: weiter. Gibt zurück, ob sie jetzt steht."""
        if self.pause_bei is None:
            self.pause_bei = self.intern(jetzt)
            return True
        self.start, self.ab, self.pause_bei = jetzt, self.pause_bei, None
        return False

    def setzen(self, stelle: float, jetzt: float) -> None:
        """Springen (Zeitleiste angeklickt). Die Fader werden beim nächsten Bild neu gestellt."""
        stelle = max(0.0, min(float(stelle), MAX_DAUER_S))
        if self.pause_bei is not None:
            self.pause_bei = stelle
        self.start, self.ab, self.letzte = jetzt, stelle, None
        self.stelle_jetzt = stelle

    # --- Ereignisse ---------------------------------------------------------------------------------------

    def weiter(self, stelle: float, ereignisse: list) -> tuple:
        """Die Uhr steht jetzt auf `stelle`. Gibt (sprung, fällige Ereignisse) zurück. Bei einem Sprung (Start,
        Klick in die Zeitleiste, Song-Teil weiter/zurück) soll das Pult die Fader neu stellen (stand_bei)."""
        vorher, self.letzte, self.stelle_jetzt = self.letzte, stelle, stelle
        if vorher is None or stelle < vorher - GLEICH_S or stelle - vorher > SPRUNG_S:
            return True, []
        if stelle <= vorher:
            return False, []
        return False, [e for e in geordnet(ereignisse) if vorher < e["t"] <= stelle]

    def merken(self, ereignis: dict) -> None:
        if len(self.neu) < MAX_EREIGNISSE:
            self.neu.append({"t": round(self.stelle_jetzt, 2), **ereignis})

    @property
    def am_ende(self) -> bool:
        """Eigene Uhr: hinter dem Ende (beim Aufnehmen läuft sie weiter, der Timecode wird länger)."""
        return self.takt == "intern" and not self.aufnahme and self.stelle_jetzt >= self.dauer

    def info(self) -> dict:
        return {"nr": self.nr, "name": self.name, "stelle": round(self.stelle_jetzt, 2), "dauer": self.dauer,
                "takt": self.takt, "pause": self.pause_bei is not None, "aufnahme": self.aufnahme,
                "neu": len(self.neu), "song": self.song}
