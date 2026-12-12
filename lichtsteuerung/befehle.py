"""Die Befehlszeile, angelehnt an grandMA. Auch die Tasten im Pult-Tab schreiben hier hinein.

Beispiele (Groß- und Kleinschreibung egal, deutsch oder englisch):
    Gerät 1 bis 3            Fixture 1 Thru 3        Geräte nach Nummer im Patch wählen
    Gerät 1 + 5                                      mehrere einzeln
    Gruppe Spots / Gruppe 2  Group 2                 eine Gruppe wählen (Name oder Nummer im Pool)
    auf 80                   At 80                   Helligkeit 80 % für die Auswahl
    auf voll / auf aus       At Full / At 0
    Farbe Rot / Farbe 3      Color 3                 Position Mitte, Gobo 3, Effekt Kreis
    Leeren                   Clear                   wie am Pult: 1× Auswahl weg, 2× Programmer leer
    Alles leeren             ClearAll                Auswahl und Programmer auf einmal (auch: Clear All)
                             ClearSelection          nur die Auswahl weg, die Werte bleiben
    Rausnehmen               Knockout                gewählte Geräte aus dem Programmer nehmen
    Solo                                             nur die gewählten Geräte leuchten (nochmal: aus)
    Release Fader 3          Release Exec 3          wie Off
    Speed 1 auf 120          Speed 1 At 120          Speed-Master 1 auf 120 BPM (Off: anhalten, Musik: folgt dem Takt)
    Löschen Phaser 3         Delete Phaser 3         auch Macro, Timecode, World, Filter, MAtricks, View
    Label Macro 2 Name       Kopieren Phaser 3 auf 5 Copy/Move für alle Pools
    auf +10 / auf -10        At +10 / At -10         Helligkeit jedes Geräts 10 % heller / dunkler
    Speichern                Store                   Programmer als neuen Cue in die gewählte Sequenz
    Speichern Cue 3          Store Cue 3             Cue 3 überschreiben
    Speichern Cue 2,5        Store Cue 2.5           neuer Cue zwischen 2 und 3
    Speichern Fader 5        Store Exec 5            auf Fader 5 (leer: neue Sequenz)
    Speichern Fader 5 Cue 3 Zeit 2 Verzögerung 1     Store Exec 5 Cue 3 Fade 2 Delay 1
    … Zusammenführen / Überschreiben / Einfügen     … Merge / Overwrite / Insert (wenn es den Cue schon gibt)
    Kopieren Cue 3 auf 5     Copy Cue 3 At 5         Kopie im gewählten Fader (… Überschreiben)
    Bewegen Cue 3 auf 5      Move Cue 3 At 5         Cue bekommt die Nummer 5 (auch: Copy Fader 2 Cue 3 At 5)
    Update                   Update Exec 5           Programmer in den laufenden Cue einarbeiten
    Zuweisen Sequenz Show auf Fader 3                Assign Sequence Show At Exec 3
    Zuweisen Gruppe Spots auf Fader 4                Gruppen-Master
    Zuweisen Tempo auf Fader 10                      Tempo-Fader für alle Effekte
    Fader 3 auf 50           Exec 3 At 50            Fader schieben
    Go Fader 3 / Go- / Aus   Go Exec 3 / Off Exec 3  ohne Nummer: zuletzt benutzter Fader
    Gehe zu Cue 3            Goto Cue 3              direkt zu Cue 3 (zuletzt benutzter Fader)
    Pause / Pause Fader 3    Pause Exec 3            Überblendung anhalten, nochmal: weiter
    Gehe zu Fader 2 Cue 4    Goto Exec 2 Cue 4       direkt zu Cue 4 auf Fader 2
    Löschen Fader 3          Delete Exec 3           Fader frei machen (die Sequenz bleibt)
    Löschen Cue 2            Delete Sequence Show    Cue im laufenden Fader / ganze Sequenz
    Label Fader 3 Intro                              Fader beschriften
    Seite 2                  Page 2                  Fader-Seite wechseln
    Grandmaster auf 80       Highlight   Blind       Oops (Rückgängig)
    auf 0 bis 100            At 0 Thru 100           Fächer über die Auswahl (in Wahl-Reihenfolge, mit MAtricks)
    auf 0 bis 100 bis 0      At 0 Thru 100 Thru 0    Fächer über mehrere Punkte
    Pan auf -90 bis 90       Pan At -90 Thru 90      auch Tilt, Zoom, Fokus, Iris, Frost, Dimmer
    Nächstes / Vorheriges    Next / Prev             ein Gerät nach dem anderen (nur dieses bekommt Werte)
    Alle                     All                     wieder die ganze Auswahl
    Preset 4.2                                       Preset auf die Auswahl (1 Dimmer, 2 Position, 3 Gobo, 4 Color, 5 Beam)
    Speichern Preset 4.3 Name  Store Preset 4.3 Name aus dem Programmer (Cues merken sich den Verweis)
    Update Preset 4.2                                Preset ändern: alle Cues mit dem Preset ändern sich mit
    Löschen Preset 4.2       Delete Preset 4.2       Label Preset 4.2 Name
    Speichern Zeit 0 bis 3   Store Fade 0 Thru 3     jedes Gerät seine eigene Zeit (Fächer über die Auswahl)
    Speichern Verzögerung 0 bis 2   Store Delay 0 Thru 2
    SelFix Fader 3           SelFix Exec 3           Geräte der Sequenz (oder Gruppe) auf Fader 3 wählen
    Rate Fader 3 auf 2       Rate Exec 3 At 2        alle Cue-Zeiten auf Fader 3 doppelt so schnell (At 1: normal)
    World 2 / World Off                              nur die Geräte der World sind wählbar
    Filter 3 / Filter Off                            Store und Update nehmen nur die Features des Filters
    Phaser 4 / MAtricks 2                            aus dem Pool abrufen (Phaser auf die Auswahl)
    Speichern World 2 Name   Store World 2 Name      Auswahl als World (Filter, Phaser, MAtricks genauso)
    Schritt speichern        Store Step              Werte im Programmer = nächster Schritt eines eigenen Phasers
    Schritt löschen          Delete Step             letzten Schritt wieder weg; fertig: Store Phaser 7
    Macro 3 / Macro Off                              Macro abspielen (wartet es auf Go: weiter) / anhalten
    Aufnehmen Macro 3 Name   Record Macro 3 Name     jeder Befehl danach kommt ins Macro – Record Off speichert
    Timecode 1 / Go Timecode 1                       Timecode abspielen (folgt seinem Song, wenn der läuft)
    Pause Timecode / Off Timecode                    eigene Uhr anhalten / Timecode stoppen
    Aufnehmen Timecode 1     Record Timecode 1       jedes Go/Off auf den Fadern kommt mit der Zeit hinein
    Speichern Timecode 2 Name  Store Timecode 2 Name leerer Timecode (Ereignisse im Fenster „Timecode“)
"""
from __future__ import annotations

import re
import time
from typing import Optional

from . import makros, presets as pr
from .cues import index_von_nr, ist_nr, nr_text, nr_wert
from .farben import FARBNAMEN
from .pools import POOL_ARTEN

WOERTER = {
    "fixture": "geraet", "geraet": "geraet", "geräte": "geraet", "geraete": "geraet", "gerät": "geraet",
    "group": "gruppe", "gruppe": "gruppe", "at": "auf", "auf": "auf", "thru": "bis", "bis": "bis",
    "color": "farbe", "colour": "farbe", "farbe": "farbe", "position": "position", "gobo": "gobo",
    "effect": "effekt", "effekt": "effekt", "clear": "leeren", "leeren": "leeren", "store": "speichern",
    "speichern": "speichern", "cue": "cue", "go": "go", "go+": "go", "go-": "zurueck", "blind": "blind",
    "goto": "goto", "gehe": "goto",
    "off": "aus", "aus": "aus", "full": "voll", "voll": "voll", "+": "plus", "und": "plus",
    "exec": "fader", "executor": "fader", "exekutor": "fader", "fader": "fader",
    "sequence": "sequenz", "sequenz": "sequenz", "seq": "sequenz",
    "assign": "zuweisen", "zuweisen": "zuweisen", "update": "update", "aktualisieren": "update",
    "delete": "loeschen", "löschen": "loeschen", "loeschen": "loeschen",
    "label": "label", "beschriften": "label", "oops": "oops", "undo": "oops", "rückgängig": "oops",
    "rueckgaengig": "oops", "page": "seite", "seite": "seite", "highlight": "highlight",
    "hervorheben": "highlight", "grandmaster": "grand", "grand": "grand", "gm": "grand", "tempo": "tempo",
    "pause": "pause",
    "copy": "kopieren", "kopieren": "kopieren", "kopiere": "kopieren", "move": "bewegen", "bewegen": "bewegen",
    "fade": "zeit", "zeit": "zeit", "delay": "verzoegerung", "verzögerung": "verzoegerung",
    "verzoegerung": "verzoegerung", "merge": "zusammenfuehren", "zusammenführen": "zusammenfuehren",
    "zusammenfuehren": "zusammenfuehren", "overwrite": "ueberschreiben", "überschreiben": "ueberschreiben",
    "ueberschreiben": "ueberschreiben", "insert": "einfuegen", "einfügen": "einfuegen", "einfuegen": "einfuegen",
    "next": "naechstes", "nächstes": "naechstes", "naechstes": "naechstes", "nächster": "naechstes",
    "prev": "vorheriges", "previous": "vorheriges", "vorheriges": "vorheriges", "voriges": "vorheriges",
    "all": "alle", "alle": "alle", "preset": "preset", "voreinstellung": "preset",
    "dimmer": "attr_helligkeit", "helligkeit": "attr_helligkeit", "pan": "attr_pan", "tilt": "attr_tilt",
    "zoom": "attr_zoom", "focus": "attr_fokus", "fokus": "attr_fokus", "iris": "attr_iris", "frost": "attr_frost",
    "selfix": "selfix", "rate": "rate", "world": "world", "welt": "world", "filter": "filter",
    "phaser": "phaser", "matricks": "matricks", "macro": "makro", "makro": "makro", "record": "aufnehmen",
    "aufnehmen": "aufnehmen", "timecode": "timecode", "zeitcode": "timecode",
    "clearall": "leeren_alles", "clearselection": "auswahl_weg", "knockout": "knockout", "rausnehmen": "knockout",
    "solo": "solo", "release": "aus", "freigeben": "aus", "speed": "speed", "view": "view",
    "step": "schritt", "schritt": "schritt",
}
# Pool-Wörter für Delete, Label, Copy, Move (Wort -> Pool)
POOL_VON_WORT = {"world": "world", "filter": "filter", "phaser": "phaser", "matricks": "matricks", "makro": "macro",
                 "timecode": "timecode", "view": "view"}
POOL_WOERTER = ("world", "filter", "phaser", "matricks")
FEATURE_TEXT = {"dimmer": "Dimmer", "position": "Position", "gobo": "Gobo", "farbe": "Color", "strahl": "Beam"}
# Werte der Attribute in der Befehlszeile: (kleinster, größter, Einheit). Prozent werden zu 0–1.
ATTRIBUTE = {"helligkeit": (0, 100, "%"), "pan": (-270, 270, "°"), "tilt": (-135, 135, "°"),
             "zoom": (0, 100, "%"), "fokus": (0, 100, "%"), "iris": (0, 100, "%"), "frost": (0, 100, "%")}
ATTRIBUT_NAMEN = {"helligkeit": "Dimmer", "pan": "Pan", "tilt": "Tilt", "zoom": "Zoom", "fokus": "Fokus",
                  "iris": "Iris", "frost": "Frost"}
STORE_ARTEN = ("zusammenfuehren", "ueberschreiben", "einfuegen")
DEUTSCHE_FARBEN = {"red": "rot", "green": "gruen", "grün": "gruen", "blue": "blau", "white": "weiss",
                   "weiß": "weiss", "yellow": "gelb", "warm": "warmweiss", "warmweiß": "warmweiss"}
# Wörter, die einen Namen beenden ("Zuweisen Sequenz Rote Show auf Fader 3")
# („Pause“ nicht: eine Sequenz darf „Pause“ heißen)
ENDE_DES_NAMENS = set(WOERTER.values()) - {"plus", "bis", "voll", "cue", "tempo", "pause", "alle", "rate"}



def _geraete_gewaehlt(anzahl: int) -> str:
    return "1 Gerät gewählt" if anzahl == 1 else f"{anzahl} Geräte gewählt"


class BefehlsFehler(ValueError):
    pass


def woerter(text: str) -> list:
    return [w for w in re.split(r"\s+", text.strip().replace("+", " + ")) if w]


class Befehlszeile:
    def __init__(self, show):
        self.show = show
        self.sequenz: Optional[str] = None      # setzt die Oberfläche: dahin speichert "Speichern"
        self._weiter_bei = 0                    # wo es nach einem Wert mit „bis“ weitergeht
        self.im_makro = False                   # Befehlszeile eines laufenden Macros: nimmt nichts auf
        self.im_timecode = False                # Befehlszeile eines laufenden Timecodes: nimmt nichts auf

    def ausfuehren(self, text: str) -> str:
        """Führt einen Befehl aus und gibt eine kurze Antwort zurück."""
        teile = woerter(text)
        if not teile:
            raise BefehlsFehler("Kein Befehl.")
        with self.show.sperre:
            pult = self.show.pult
            vorher = {id(schritt) for schritt in pult.oops}
            antwort = self._ausfuehren(teile)
            pult.oops_benennen(vorher, text)              # die Oops-Liste zeigt, welcher Befehl es war
            if (pult.aufnahme is not None and not self.im_makro and not self.im_timecode
                    and not makros.MAKRO_IM_MAKRO.match(text)):
                pult.aufnahme_merken(text)             # Record Macro läuft: was geklappt hat, kommt hinein
            return antwort

    def _wort(self, wort: str) -> str:
        return WOERTER.get(wort.lower(), wort)

    def _ausfuehren(self, teile: list) -> str:
        pult = self.show.pult
        antworten = []
        i = 0
        while i < len(teile):
            wort = self._wort(teile[i])
            if wort == "geraet":
                nummern, i = self._nummern(teile, i + 1)
                pult.waehlen(self._ids(nummern), "setzen")
                antworten.append(_geraete_gewaehlt(len(pult.auswahl)))
                continue
            if wort == "gruppe":
                name, i = self._name_bis_befehl(teile, i + 1)
                gruppe = self._finde(name, self.show.patch.gruppen(), "Gruppe")
                pult.waehlen([g["id"] for g in self.show.patch.in_gruppe(gruppe)], "setzen")
                antworten.append(f"Gruppe {gruppe} gewählt")
                continue
            if wort == "auf" and i + 1 < len(teile) and (teile[i + 1] == "+" or teile[i + 1].startswith("-")):
                delta, i = self._relativ(teile, i + 1)
                antworten.append(self._heller(delta))
                continue
            if wort == "auf":
                antworten.append(self._attribut_setzen("helligkeit", teile, i + 1))
                i = self._weiter_bei
                continue
            if wort.startswith("attr_"):
                attribut = wort[5:]
                if i + 1 >= len(teile) or self._wort(teile[i + 1]) != "auf":
                    raise BefehlsFehler(f"So geht es: {ATTRIBUT_NAMEN[attribut]} auf 50 (oder auf 0 bis 100)")
                if attribut == "helligkeit" and i + 2 < len(teile) and (teile[i + 2] == "+" or teile[i + 2].startswith("-")):
                    delta, i = self._relativ(teile, i + 2)
                    antworten.append(self._heller(delta))
                    continue
                antworten.append(self._attribut_setzen(attribut, teile, i + 2))
                i = self._weiter_bei
                continue
            if wort == "preset":
                art, nr, i = self._kennung(teile, i + 1)
                try:
                    anzahl = pult.preset_abrufen(art, nr)
                except ValueError as fehler:
                    raise BefehlsFehler(str(fehler)) from None
                antworten.append(f"Preset {pr.kennung(art, nr)} „{pult.preset_finden(art, nr)['name']}“ ({anzahl} Geräte)")
                continue
            if wort in ("naechstes", "vorheriges"):
                pult.matricks_weiter(1 if wort == "naechstes" else -1)
                antworten.append(self._dran_text())
                i += 1
                continue
            if wort == "alle":
                pult.auswahl_alle()
                antworten.append(f"Alle {len(pult.auswahl)} Geräte")
                i += 1
                continue
            if wort in ("farbe", "position", "gobo", "effekt"):
                name, i = self._name_bis_befehl(teile, i + 1)
                antworten.append(getattr(self, "_" + wort)(name))
                continue
            if wort == "leeren" and i + 1 < len(teile) and self._wort(teile[i + 1]) == "alle":
                wort, i = "leeren_alles", i + 1               # Clear All = ClearAll
            if wort == "leeren":
                stufe = pult.clear_stufe()
                antworten.append({"auswahl": "Auswahl weg (Programmer bleibt) – nochmal Clear: Programmer leer",
                                  "alles": "Auswahl und Programmer geleert"}.get(stufe, "Nichts zu leeren"))
                i += 1
                continue
            if wort == "leeren_alles":
                antworten.append("Auswahl und Programmer geleert" if pult.clear() else "Nichts zu leeren")
                i += 1
                continue
            if wort == "auswahl_weg":
                antworten.append("Auswahl weg (Programmer bleibt)" if pult.auswahl_leeren() else "Nichts gewählt")
                i += 1
                continue
            if wort == "knockout":
                try:
                    anzahl = pult.knockout()
                except ValueError as fehler:
                    raise BefehlsFehler(str(fehler)) from None
                antworten.append(f"{anzahl} Geräte aus dem Programmer genommen")
                i += 1
                continue
            if wort == "solo":
                pult.solo = not pult.solo
                antworten.append("Solo an: nur die gewählten Geräte leuchten" if pult.solo else "Solo aus")
                i += 1
                continue
            if wort == "speed":
                i, antwort = self._speed(teile, i + 1)
                antworten.append(antwort)
                continue
            if wort == "view":
                raise BefehlsFehler("Views wechselt und speichert man am Bildschirm: View 3 / Store View 3 in der "
                                    "Befehlszeile unten im Pult.")
            if wort == "speichern":
                i, antwort = self._speichern(teile, i + 1)
                antworten.append(antwort)
                continue
            if wort == "fader":
                nummer, i = self._fader_nummer(teile, i + 1)
                if i < len(teile) and self._wort(teile[i]) == "auf":
                    wert, i = self._wert(teile, i + 1)
                    pult.fader_setzen(nummer, wert, time.monotonic())
                    antworten.append(f"Fader {nummer} auf {round(wert * 100)} %")
                else:
                    pult.haupt = nummer - 1
                    antworten.append(f"Fader {nummer} gewählt")
                continue
            if wort == "goto":
                i += 1
                if i < len(teile) and teile[i].lower() == "zu":          # „Gehe zu Cue 3“
                    i += 1
                nummer, i = self._optionaler_fader(teile, i)
                if i >= len(teile) or self._wort(teile[i]) != "cue" or i + 1 >= len(teile):
                    raise BefehlsFehler("So geht Goto: Goto Cue 3 oder Goto Fader 2 Cue 4")
                cue = self._cue_nr(teile[i + 1])
                i += 2
                executor = pult.executor(nummer)
                stelle = index_von_nr(executor.sequenz, cue) if executor.sequenz else None
                if stelle is None:
                    nrs = [nr_text(c["nr"]) for c in executor.sequenz["cues"]] if executor.sequenz else []
                    raise BefehlsFehler(f"Fader {nummer}: Cue {nr_text(cue)} gibt es nicht."
                                        + (f" Es gibt: {', '.join(nrs[:12])}{' …' if len(nrs) > 12 else ''}." if nrs else ""))
                pult.goto(nummer, stelle, time.monotonic())
                antworten.append(f"Fader {nummer}: Cue {nr_text(cue)} ({executor.sequenz['cues'][stelle].get('name', '')})")
                continue
            if wort in ("makro", "aufnehmen"):
                i, antwort = (self._makro if wort == "makro" else self._aufnehmen)(teile, i + 1)
                antworten.append(antwort)
                continue
            if wort in POOL_WOERTER:
                i, antwort = self._pool_abrufen(wort, teile, i + 1)
                antworten.append(antwort)
                continue
            if wort == "selfix":
                nummer, i = self._optionaler_fader(teile, i + 1)
                try:
                    geraete = pult.executor_waehlen(nummer)
                except ValueError as fehler:
                    raise BefehlsFehler(str(fehler)) from None
                antworten.append(f"Fader {nummer}: {_geraete_gewaehlt(len(geraete))}")
                continue
            if wort == "rate":
                nummer, i = self._optionaler_fader(teile, i + 1)
                if i + 1 >= len(teile) or self._wort(teile[i]) != "auf":
                    raise BefehlsFehler("So geht es: Rate Exec 3 At 2 (doppelt so schnell), At 0.5 (halb), At 1 (normal)")
                try:
                    rate = float(teile[i + 1].replace(",", "."))
                    pult.rate_setzen(nummer, rate, time.monotonic())
                except ValueError as fehler:
                    raise BefehlsFehler(str(fehler) if "Rate" in str(fehler) or "Fader" in str(fehler)
                                        else "Die Rate ist eine Zahl, zum Beispiel 2 oder 0,5.") from None
                i += 2
                antworten.append(f"Fader {nummer}: Rate {rate:g}×")
                continue
            if wort == "pause" and not (i + 1 < len(teile) and self._wort(teile[i + 1]) == "timecode"):
                nummer, i = self._optionaler_fader(teile, i + 1)
                pausiert = pult.pause(nummer, time.monotonic())
                antworten.append(f"Fader {nummer}: " + ("Pause" if pausiert else "läuft weiter"))
                continue
            if wort in ("go", "aus", "pause") and i + 1 < len(teile) and self._wort(teile[i + 1]) == "timecode":
                i, antwort = self._timecode(teile, i + 2, wort)      # Go Timecode 1, Off Timecode, Pause Timecode
                antworten.append(antwort)
                continue
            if wort == "timecode":
                i, antwort = self._timecode(teile, i + 1, None)
                antworten.append(antwort)
                continue
            if wort in ("go", "zurueck", "aus"):
                nummer, i = self._optionaler_fader(teile, i + 1)
                jetzt = time.monotonic()
                if wort == "aus":
                    if self.show.song.laeuft_auf(nummer):
                        self.show.song.stoppen(jetzt)
                    pult.aus(nummer, jetzt)
                    antworten.append(f"Fader {nummer} aus")
                else:
                    pult.go(nummer, jetzt, 1 if wort == "go" else -1)
                    executor = pult.executor(nummer)
                    cue = executor.cue()
                    antworten.append(f"Fader {nummer}: Cue {nr_text(cue.get('nr', executor.index + 1))}" if cue
                                     else f"Fader {nummer}")
                continue
            if wort == "update" and i + 1 < len(teile) and self._wort(teile[i + 1]) == "preset":
                art, nr, i = self._kennung(teile, i + 2)
                try:
                    anzahl = len(pult.preset_werte_aus_programmer(art))
                    pult.preset_update(art, nr)
                except ValueError as fehler:
                    raise BefehlsFehler(str(fehler)) from None
                antworten.append(f"Preset {pr.kennung(art, nr)} geändert ({anzahl} Geräte)")
                continue
            if wort == "update":
                nummer, i = self._optionaler_fader(teile, i + 1)
                sequenz = pult.aktualisieren(nummer)
                cue = sequenz["cues"][pult.executor(nummer).index]
                antworten.append(f"Update: {sequenz['name']}, Cue {nr_text(cue['nr'])}")
                continue
            if wort in ("kopieren", "bewegen"):
                i, antwort = self._kopieren(teile, i + 1, bewegen=wort == "bewegen")
                antworten.append(antwort)
                continue
            if wort == "zuweisen":
                i, antwort = self._zuweisen(teile, i + 1)
                antworten.append(antwort)
                continue
            if wort == "loeschen":
                i, antwort = self._loeschen(teile, i + 1)
                antworten.append(antwort)
                continue
            if wort == "label" and i + 1 < len(teile) and self._wort(teile[i + 1]) == "seite":
                if i + 2 >= len(teile):
                    raise BefehlsFehler("Welche Seite? Zum Beispiel: Label Seite 2 Band")
                seite = self._zahl(teile[i + 2])
                text = " ".join(teile[i + 3:])
                pult.seite_benennen(seite, text)
                antworten.append(f"Seite {seite} heißt jetzt {text}" if text else f"Seite {seite} hat keinen Namen mehr")
                i = len(teile)
                continue
            if wort == "label" and i + 1 < len(teile) and self._wort(teile[i + 1]) in POOL_VON_WORT:
                art = POOL_VON_WORT[self._wort(teile[i + 1])]
                nr, text = self._pool_nr(art, teile, i + 2), " ".join(teile[i + 3:]).strip().strip('"„“')
                if not text:
                    raise BefehlsFehler(f"Welcher Name? Zum Beispiel: Label {POOL_ARTEN[art]} {nr} Refrain")
                try:
                    eintrag = pult.pool_benennen(art, nr, text)
                except ValueError as fehler:
                    raise BefehlsFehler(str(fehler)) from None
                antworten.append(f"{POOL_ARTEN[art]} {nr} heißt jetzt {eintrag['name']}")
                i = len(teile)
                continue
            if wort == "label" and i + 1 < len(teile) and self._wort(teile[i + 1]) == "preset":
                art, nr, j = self._kennung(teile, i + 2)
                text = " ".join(teile[j:])
                try:
                    pult.preset_benennen(art, nr, text)
                except ValueError as fehler:
                    raise BefehlsFehler(str(fehler)) from None
                antworten.append(f"Preset {pr.kennung(art, nr)} heißt jetzt {text}")
                i = len(teile)
                continue
            if wort == "label":
                if i + 1 >= len(teile) or self._wort(teile[i + 1]) != "fader":
                    raise BefehlsFehler("So geht Label: Label Fader 3 Intro (oder Label Seite 2 Band)")
                nummer, i = self._fader_nummer(teile, i + 2)
                text = " ".join(teile[i:])
                if not text:
                    raise BefehlsFehler("Welcher Name? Zum Beispiel: Label Fader 3 Intro")
                pult.label_setzen(nummer, text)
                antworten.append(f"Fader {nummer} heißt jetzt {text}")
                i = len(teile)
                continue
            if wort == "oops":
                antworten.append(pult.rueckgaengig())
                i += 1
                continue
            if wort == "seite":
                if i + 1 >= len(teile):
                    raise BefehlsFehler("Welche Seite? Zum Beispiel: Seite 2")
                pult.seite_setzen(self._zahl(teile[i + 1]))
                antworten.append(f"Seite {pult.seite}")
                i += 2
                continue
            if wort == "highlight":
                pult.highlight = not pult.highlight
                antworten.append("Highlight an" if pult.highlight else "Highlight aus")
                i += 1
                continue
            if wort == "grand":
                if i + 1 >= len(teile) or self._wort(teile[i + 1]) != "auf":
                    raise BefehlsFehler("So geht es: Grandmaster auf 80")
                wert, i = self._wert(teile, i + 2)
                pult.grand_setzen(wert, time.monotonic())
                antworten.append(f"Grand Master {round(wert * 100)} %")
                continue
            if wort == "sequenz":
                name, i = self._name_bis_befehl(teile, i + 1)
                self.sequenz = self._sequenz(name)
                antworten.append(f"Sequenz {self.sequenz} gewählt")
                continue
            if wort == "blind":
                pult.programmer.blind = not pult.programmer.blind
                antworten.append("Blind an" if pult.programmer.blind else "Blind aus")
                i += 1
                continue
            raise BefehlsFehler(f"Unbekannt: „{teile[i]}“. Beispiele: Gerät 1 bis 3, Gruppe Spots, auf 80, Farbe Rot.")
        return " · ".join(antworten)

    # --- Hilfen -------------------------------------------------------------

    def _ist_befehl(self, wort: str) -> bool:
        return self._wort(wort) in ENDE_DES_NAMENS

    def _name_bis_befehl(self, teile: list, i: int) -> tuple:
        name = []
        while i < len(teile) and not self._ist_befehl(teile[i]):
            name.append(teile[i])
            i += 1
        if not name:
            raise BefehlsFehler("Da fehlt ein Name.")
        return " ".join(name), i

    @staticmethod
    def _cue_nr(text: str) -> float:
        """Cue-Nummer wie am Pult: 3, 2.5 oder 2,5."""
        try:
            wert = float(text.replace(",", "."))
        except ValueError:
            raise BefehlsFehler(f"„{text}“ ist keine Cue-Nummer.") from None
        if not ist_nr(wert):
            raise BefehlsFehler(f"„{text}“ ist keine Cue-Nummer.")
        return nr_wert(wert)

    @staticmethod
    def _zahl(text: str) -> int:
        if not text.isdigit():
            raise BefehlsFehler(f"„{text}“ ist keine Nummer.")
        return int(text)

    def _fader_nummer(self, teile: list, i: int) -> tuple:
        if i >= len(teile):
            raise BefehlsFehler("Welcher Fader? Zum Beispiel: Fader 3")
        nummer = self._zahl(teile[i])
        self.show.pult.executor(nummer)          # gibt es ihn?
        return nummer, i + 1

    def _optionaler_fader(self, teile: list, i: int) -> tuple:
        """Go Fader 3 oder nur Go (dann der zuletzt benutzte Fader)."""
        if i < len(teile) and self._wort(teile[i]) == "fader":
            return self._fader_nummer(teile, i + 1)
        return self.show.pult.haupt + 1, i

    def _nummern(self, teile: list, i: int) -> tuple:
        nummern = []
        while i < len(teile):
            wort = self._wort(teile[i])
            if teile[i].isdigit():
                nummern.append(int(teile[i]))
            elif wort == "bis" and nummern and i + 1 < len(teile):
                ende = self._zahl(teile[i + 1])
                nummern += list(range(nummern[-1] + 1, ende + 1))
                i += 1
            elif wort != "plus":
                break
            i += 1
        if not nummern:
            raise BefehlsFehler("Welche Geräte? Zum Beispiel: Gerät 1 bis 3")
        return nummern, i

    def _ids(self, nummern: list) -> list:
        geraete = self.show.patch.geraete
        falsch = [n for n in nummern if not 1 <= n <= len(geraete)]
        if falsch:
            raise BefehlsFehler(f"Gerät {falsch[0]} gibt es nicht. Es gibt 1 bis {len(geraete)}.")
        return [geraete[n - 1]["id"] for n in nummern]

    def _wert(self, teile: list, i: int) -> tuple:
        if i >= len(teile):
            raise BefehlsFehler("Auf wie viel? Zum Beispiel: auf 80")
        wort = self._wort(teile[i])
        if wort == "voll":
            return 1.0, i + 1
        if wort == "aus":
            return 0.0, i + 1
        text = teile[i].rstrip("%").replace(",", ".")
        if not re.fullmatch(r"\d+(\.\d+)?", text) or float(text) > 100:
            raise BefehlsFehler("Werte von 0 bis 100.")
        return float(text) / 100, i + 1

    @staticmethod
    def _finde(name: str, moeglich: list, art: str) -> str:
        """Name (auch nur der Anfang) oder Nummer im Pool."""
        for kandidat in moeglich:
            if kandidat.lower() == name.lower():
                return kandidat
        if name.isdigit() and 1 <= int(name) <= len(moeglich):
            return moeglich[int(name) - 1]
        passend = [k for k in moeglich if k.lower().startswith(name.lower())]
        if len(passend) == 1:
            return passend[0]
        raise BefehlsFehler(f"{art} „{name}“ gibt es nicht. Möglich: {', '.join(moeglich)}.")

    def _sequenz(self, name: str) -> str:
        namen = self.show.pult.sequenzen.namen()
        if f"Sequenz {name}" in namen and name not in namen:
            return f"Sequenz {name}"
        return self._finde(name, namen, "Sequenz")

    def _setzen(self, werte: dict) -> None:
        pult = self.show.pult
        if not pult.auswahl:
            raise BefehlsFehler("Zuerst Geräte wählen, zum Beispiel: Gruppe Spots")
        try:
            pult.faecher_setzen(werte)
        except ValueError as fehler:
            raise BefehlsFehler(str(fehler)) from None

    def _attribut_wert(self, attribut: str, teile: list, i: int) -> tuple:
        """Ein Wert für ein Attribut: Dimmer/Zoom/… in Prozent (auch voll/aus), Pan/Tilt in Grad (auch minus)."""
        unten, oben, einheit = ATTRIBUTE[attribut]
        if i >= len(teile):
            raise BefehlsFehler(f"Auf wie viel? Zum Beispiel: {ATTRIBUT_NAMEN[attribut]} auf 50")
        wort = self._wort(teile[i])
        if einheit == "%" and wort in ("voll", "aus"):
            return (1.0 if wort == "voll" else 0.0), i + 1
        text = teile[i].rstrip("%°").replace(",", ".")
        if not re.fullmatch(r"-?\d+(\.\d+)?", text) or not unten <= float(text) <= oben:
            raise BefehlsFehler(f"{ATTRIBUT_NAMEN[attribut]}: Werte von {unten} bis {oben}{'' if einheit == '%' else ' Grad'}.")
        wert = float(text)
        return (wert / 100 if einheit == "%" else wert), i + 1

    def _attribut_setzen(self, attribut: str, teile: list, i: int) -> str:
        """auf 50 · auf 0 bis 100 · auf 0 bis 100 bis 0 (Fächer über die Geräte, die dran sind)."""
        punkte = []
        wert, i = self._attribut_wert(attribut, teile, i)
        punkte.append(wert)
        while i + 1 < len(teile) and self._wort(teile[i]) == "bis":
            wert, i = self._attribut_wert(attribut, teile, i + 1)
            punkte.append(wert)
        self._weiter_bei = i
        pult = self.show.pult
        if not pult.auswahl:
            raise BefehlsFehler("Zuerst Geräte wählen, zum Beispiel: Gruppe Spots")
        nur = self._koennen(attribut)
        if not nur:
            raise BefehlsFehler(f"In der Auswahl hat kein Gerät {ATTRIBUT_NAMEN[attribut]}.")
        werte = {attribut: punkte if len(punkte) > 1 else punkte[0]}
        if attribut in ("pan", "tilt"):           # Winkel gelten nur zu zweit: der andere bleibt, wie er gerade ist
            anderer = "tilt" if attribut == "pan" else "pan"
            try:
                anzahl = self._mit_anderem(werte, anderer, nur)
            except ValueError as fehler:
                raise BefehlsFehler(str(fehler)) from None
        else:
            try:
                anzahl = pult.faecher_setzen(werte, nur)
            except ValueError as fehler:
                raise BefehlsFehler(str(fehler)) from None
        _, _, einheit = ATTRIBUTE[attribut]
        zeige = (lambda w: f"{round(w * 100)} %") if einheit == "%" else (lambda w: f"{round(w)}°")
        text = " bis ".join(zeige(w) for w in punkte)
        return f"{ATTRIBUT_NAMEN[attribut]} {text}" + (f" ({anzahl} Geräte)" if len(punkte) > 1 else "")

    def _koennen(self, attribut: str) -> set:
        """Die gewählten Geräte, die dieses Attribut haben."""
        patch, faehig = self.show.patch, self.show.faehigkeiten
        auswahl = self.show.pult.auswahl
        if attribut in ("pan", "tilt"):
            return {g for g in auswahl if faehig(patch.geraet(g))["beweglich"]}
        if attribut in ("zoom", "fokus", "iris", "frost"):
            return {g for g in auswahl if attribut in faehig(patch.geraet(g)).get("strahl", [])}
        return set(auswahl)

    def _mit_anderem(self, werte: dict, anderer: str, nur: set) -> int:
        """Pan oder Tilt setzen; der andere Winkel kommt aus dem Programmer oder vom Licht, wie es gerade steht."""
        pult = self.show.pult
        ergaenzt = dict(werte)
        anzahl = pult.faecher_setzen(ergaenzt, nur)
        for geraet_id, _ in pult.ziel(nur):
            eintrag = pult.programmer.werte.get(geraet_id, {})
            if anderer not in eintrag:
                live = self.show.letzter_zustand.get(geraet_id)
                eintrag[anderer] = round(float(getattr(live, anderer, 0.0) or 0.0), 4) if live is not None else 0.0
        return anzahl

    def _kennung(self, teile: list, i: int) -> tuple:
        """Preset 4.2 → ("farbe", 2, weiter-bei)."""
        if i >= len(teile):
            raise BefehlsFehler("Welches Preset? Zum Beispiel: Preset 4.2 (4 = Color, 2 = zweites)")
        try:
            art, nr = pr.lies_kennung(teile[i])
        except ValueError as fehler:
            raise BefehlsFehler(str(fehler)) from None
        return art, nr, i + 1

    def _dran_text(self) -> str:
        pult = self.show.pult
        dran = pult.ziel_geraete()
        if len(dran) == 1:
            geraet = self.show.patch.geraet(dran[0])
            nummer = next((i + 1 for i, g in enumerate(self.show.patch.geraete) if g["id"] == dran[0]), "?")
            return f"Gerät {nummer} ({geraet.get('name', dran[0])})"
        return f"{len(dran)} von {len(pult.auswahl)} Geräten"

    def _farbe(self, name: str) -> str:
        if name.isdigit():
            farbe = self._finde(name, list(FARBNAMEN), "Farbe")
        else:
            farbe = DEUTSCHE_FARBEN.get(name.lower(), name.lower().replace("ß", "ss").replace("ü", "ue"))
            farbe = self._finde(farbe, list(FARBNAMEN), "Farbe")
        self._setzen({"farbe": farbe})
        return f"Farbe {farbe}"

    def _position(self, name: str) -> str:
        position = self._finde(name, list(self.show.positionen), "Position")
        self._setzen({"position": position})
        return f"Position {position}"

    def _gobo(self, name: str) -> str:
        gobos = {"Offen"}
        for geraet in self.show.patch.geraete:
            if geraet["id"] in self.show.pult.auswahl:
                for _, kanal in self.show.patch.typ(geraet).kanaele_im_modus(geraet["modus"]):
                    if kanal["typ"] == "gobo":
                        gobos |= {b["name"] for b in kanal.get("bereiche", []) if b["typ"] == "platz"}
        gobos = sorted(gobos)
        if name.isdigit() and f"Gobo {name}" in gobos:
            name = f"Gobo {name}"
        gobo = self._finde(name, gobos, "Gobo")
        self._setzen({"gobo": gobo})
        return gobo

    def _effekt(self, name: str) -> str:
        from .pult import EFFEKT_ARTEN
        namen = {text.lower(): art for art, text in EFFEKT_ARTEN.items()} | {art: art for art in EFFEKT_ARTEN}
        if name.isdigit():
            art = self._finde(name, list(EFFEKT_ARTEN), "Effekt")
        else:
            art = namen.get(name.lower()) or namen.get(self._finde(name, list(namen), "Effekt"))
        pult = self.show.pult
        if not pult.auswahl:
            raise BefehlsFehler("Zuerst Geräte wählen, zum Beispiel: Gruppe Spots")
        pult.merke_programmer()
        pult.programmer.effekt_dazu({"art": art, "ziel": {"geraete": list(pult.auswahl)}, "groesse": 0.5,
                                     "tempo": "musik", "beats": 4, "verteilung": 0.5})
        return f"Effekt {EFFEKT_ARTEN[art]}"

    def _makro(self, teile: list, i: int) -> tuple:
        """Macro 3 (abspielen, wartet es auf Go: weiter) oder Macro Off."""
        pult = self.show.pult
        if self.im_makro:
            raise BefehlsFehler("Ein Macro kann kein Macro starten.")
        if i < len(teile) and self._wort(teile[i]) == "aus":
            nr = pult.makro_stoppen()
            return i + 1, f"Macro {nr} gestoppt" if nr is not None else "Es läuft kein Macro."
        if i >= len(teile) or not teile[i].isdigit():
            raise BefehlsFehler("So geht es: Macro 3 (abspielen) oder Macro Off")
        nr = int(teile[i])
        weiter = pult.makro is not None and pult.makro.nr == nr and pult.makro.wartet_go
        try:
            info = pult.makro_starten(nr, time.monotonic())
        except ValueError as fehler:
            raise BefehlsFehler(str(fehler)) from None
        return i + 1, f"Macro {nr}: weiter" if weiter else f"Macro {nr} „{info['name']}“ läuft"

    def _aufnehmen(self, teile: list, i: int) -> tuple:
        """Record Macro 3 Name (Aufnahme an) und Record Off / Record Macro (speichern)."""
        pult = self.show.pult
        if self.im_makro:
            raise BefehlsFehler("Ein Macro kann nichts aufnehmen.")
        if i < len(teile) and self._wort(teile[i]) == "timecode":
            return self._timecode_aufnehmen(teile, i + 1)
        if i < len(teile) and self._wort(teile[i]) == "makro":
            i += 1
        elif (pult.aufnahme is None and pult.timecode is not None and pult.timecode.aufnahme
              and not (i < len(teile) and teile[i].isdigit())):
            return self._timecode_aufnehmen(teile, i)               # Record Off, während ein Timecode aufnimmt
        if i < len(teile) and teile[i].isdigit():
            name = " ".join(teile[i + 1:]).strip().strip('"„“')
            try:
                info = pult.aufnahme_starten(int(teile[i]), name or None)
            except ValueError as fehler:
                raise BefehlsFehler(str(fehler)) from None
            return len(teile), f"Aufnahme Macro {info['nr']} „{info['name']}“: jeder Befehl kommt hinein, Record Off speichert"
        if i < len(teile) and self._wort(teile[i]) == "aus":
            i += 1
        try:
            eintrag = pult.aufnahme_beenden()
        except ValueError as fehler:
            raise BefehlsFehler(str(fehler)) from None
        return i, f"Macro {eintrag['nr']} „{eintrag['name']}“ gespeichert ({len(eintrag['zeilen'])} Zeilen)"

    def _timecode(self, teile: list, i: int, befehl: Optional[str]) -> tuple:
        """Timecode 1 / Go Timecode 1 (abspielen, angehalten: weiter), Off Timecode / Timecode Off, Pause Timecode."""
        pult, jetzt = self.show.pult, time.monotonic()
        if self.im_timecode:
            raise BefehlsFehler("Ein Timecode startet keinen Timecode.")
        nr = None
        if i < len(teile) and teile[i].isdigit():
            nr, i = int(teile[i]), i + 1
        if befehl is None and i < len(teile) and self._wort(teile[i]) in ("aus", "pause"):
            befehl, i = self._wort(teile[i]), i + 1                  # Timecode Off / Timecode 1 Pause
        lauf = pult.timecode
        try:
            if befehl == "aus":
                if lauf is None or (nr is not None and lauf.nr != nr):
                    return i, "Es läuft kein Timecode." if lauf is None else f"Timecode {nr} läuft nicht."
                eintrag = pult.timecode_stoppen(jetzt)
                return i, f"Timecode {lauf.nr} gestoppt" + (f", Aufnahme gespeichert ({len(eintrag['ereignisse'])} Ereignisse)"
                                                            if eintrag else "")
            if befehl == "pause":
                steht = pult.timecode_pause(jetzt)
                return i, f"Timecode {pult.timecode.nr}: " + ("angehalten" if steht else "läuft weiter")
            if nr is None:
                raise BefehlsFehler("So geht es: Timecode 1 (abspielen), Off Timecode, Record Timecode 1")
            if lauf is not None and lauf.nr == nr and lauf.pause_bei is not None:
                lauf.pause(jetzt)
                return i, f"Timecode {nr}: läuft weiter"
            info = pult.timecode_starten(nr, jetzt)
        except ValueError as fehler:
            raise BefehlsFehler(str(fehler)) from None
        takt = {"song": f" mit dem Song „{info['song']}“", "probe": f" mit der Probe „{info['song']}“"}.get(info["takt"], "")
        return i, f"Timecode {nr} „{info['name']}“ läuft{takt}"

    def _timecode_aufnehmen(self, teile: list, i: int) -> tuple:
        """Record Timecode 1 Name (Aufnahme an) und Record Off / Record Timecode Off (Aufnahme speichern, läuft weiter)."""
        pult, jetzt = self.show.pult, time.monotonic()
        if self.im_timecode:
            raise BefehlsFehler("Ein Timecode nimmt nichts auf.")
        try:
            if i < len(teile) and teile[i].isdigit():
                name = " ".join(teile[i + 1:]).strip().strip('"„“')
                info = pult.timecode_aufnahme(int(teile[i]), jetzt, name or None)
                return len(teile), (f"Aufnahme Timecode {info['nr']} „{info['name']}“: Go und Off auf den Fadern "
                                    "kommen mit der Zeit hinein, Record Off speichert")
            if i < len(teile) and self._wort(teile[i]) == "aus":
                i += 1
            eintrag = pult.timecode_aufnahme_beenden(jetzt)
        except ValueError as fehler:
            raise BefehlsFehler(str(fehler)) from None
        return i, f"Timecode {eintrag['nr']} „{eintrag['name']}“ gespeichert ({len(eintrag['ereignisse'])} Ereignisse)"

    def _pool_abrufen(self, art: str, teile: list, i: int) -> tuple:
        """World 2, World Off, Filter 3, Filter Off, Phaser 4, MAtricks 2."""
        pult, name = self.show.pult, POOL_ARTEN[art]
        an_aus = art in ("world", "filter")
        if i >= len(teile):
            raise BefehlsFehler(f"So geht es: {name} 2" + (f" (oder {name} Off)" if an_aus else ""))
        if an_aus and (self._wort(teile[i]) == "aus" or teile[i] == "0"):
            (pult.world_setzen if art == "world" else pult.filter_setzen)(None)
            return i + 1, "World aus: alle Geräte wählbar" if art == "world" else "Filter aus: Store nimmt alles"
        if not teile[i].isdigit():
            raise BefehlsFehler(f"So geht es: {name} 2" + (f" (oder {name} Off)" if an_aus else ""))
        nr = int(teile[i])
        try:
            if art == "world":
                info = pult.world_setzen(nr)
                return i + 1, f"World {nr} „{info['name']}“: {info['anzahl']} Geräte wählbar"
            if art == "filter":
                info = pult.filter_setzen(nr)
                return i + 1, (f"Filter {nr} „{info['name']}“: Store nimmt nur "
                               + ", ".join(FEATURE_TEXT[f] for f in info["features"]))
            eintrag = pult.pool_abrufen(art, nr)
        except ValueError as fehler:
            raise BefehlsFehler(str(fehler)) from None
        return i + 1, f"{name} {nr} „{eintrag['name']}“"

    def _pool_speichern(self, art: str, teile: list, i: int) -> tuple:
        """Store World 2 Name (Auswahl), Store Filter 3 (Features im Programmer), Store Phaser 4, Store MAtricks 2."""
        name = POOL_ARTEN[art]
        if i >= len(teile) or not teile[i].isdigit():
            raise BefehlsFehler(f"So geht es: Store {name} 2 (danach optional ein Name)")
        nr = int(teile[i])
        titel = " ".join(teile[i + 1:]).strip().strip('"„“') or None      # der Rest ist der Name
        try:
            eintrag = self.show.pult.pool_speichern(art, nr, titel)
        except ValueError as fehler:
            raise BefehlsFehler(str(fehler)) from None
        text = f"{name} {nr} „{eintrag['name']}“ gespeichert"
        if art == "world":
            text += f" ({len(eintrag['geraete'])} Geräte)"
        elif art == "filter":
            text += ": " + ", ".join(FEATURE_TEXT[f] for f in eintrag["features"])
        return len(teile), text

    def _speichern(self, teile: list, i: int) -> tuple:
        """Store [Fader n | Sequenz Name] [Cue 2.5] [Zeit 3] [Verzögerung 1] [Zusammenführen|Überschreiben|Einfügen].
        Gibt es den Cue schon und steht keine Art dabei, wird er überschrieben."""
        pult = self.show.pult
        ziel = self._wort(teile[i]) if i < len(teile) else None
        if ziel in POOL_WOERTER or ziel in ("makro", "timecode"):
            return self._pool_speichern("macro" if ziel == "makro" else ziel, teile, i + 1)
        if ziel == "view":
            raise BefehlsFehler("Store View geht am Bildschirm: Store View 3 in der Befehlszeile unten im Pult.")
        if ziel == "schritt":                                   # Store Step: eigener Phaser Schritt für Schritt
            try:
                return i + 1, pult.schritt_speichern()
            except ValueError as fehler:
                raise BefehlsFehler(str(fehler)) from None
        if ziel == "preset":
            art, nr, i = self._kennung(teile, i + 1)
            name = " ".join(teile[i:]).strip().strip('"„“')    # der Rest ist der Name (wie bei Label)
            i = len(teile)
            try:
                preset = pult.preset_speichern(name, art, nr)
            except ValueError as fehler:
                raise BefehlsFehler(str(fehler)) from None
            return i, f"Preset {pr.kennung(art, nr)} „{preset['name']}“ gespeichert ({len(preset['werte'])} Geräte)"
        fader = None
        if ziel == "fader":
            fader, i = self._fader_nummer(teile, i + 1)
        elif ziel == "sequenz":
            name, i = self._name_bis_befehl(teile, i + 1)
            namen = pult.sequenzen.namen()
            try:
                self.sequenz = self._sequenz(name)
            except BefehlsFehler:
                if name.isdigit() and int(name) <= len(namen):
                    raise
                self.sequenz = name if not name.isdigit() else f"Sequenz {name}"
        nr = None
        if i < len(teile) and self._wort(teile[i]) == "cue":
            nr = self._cue_nr(teile[i + 1] if i + 1 < len(teile) else "")
            i += 2
        zeit = verzoegerung = art = None
        faecher = {}                       # „Fade 0 Thru 3“: eigene Zeit je Gerät, verteilt über die Auswahl
        while i < len(teile):
            wort = self._wort(teile[i])
            if wort in ("zeit", "verzoegerung"):
                punkte = [self._sekunden(teile[i + 1] if i + 1 < len(teile) else "", wort)]
                i += 2
                while i + 1 < len(teile) and self._wort(teile[i]) == "bis":
                    punkte.append(self._sekunden(teile[i + 1], wort))
                    i += 2
                if len(punkte) > 1:
                    faecher["zeit_s" if wort == "zeit" else "verzoegerung_s"] = punkte
                wert = max(punkte) if wort == "zeit" else None
                zeit, verzoegerung = (wert, verzoegerung) if wort == "zeit" else (zeit, punkte[0] if len(punkte) == 1 else None)
            elif wort in STORE_ARTEN:
                art, i = wort, i + 1
            else:
                break
        stellen = dict(pult.ziel()) if faecher else {}
        if fader is not None:
            executor = pult.executor(fader)
            name = executor.sequenz["name"] if executor.sequenz else None
            ziel = {"fader": fader}
        else:
            name = self.sequenz or "Show"
            ziel = {"sequenz": name}
        if art is None and nr is not None and name:
            if index_von_nr(pult.sequenzen.lesen(name) or {"cues": []}, nr) is not None:
                art = "ueberschreiben"
        ergebnis = pult.speichern(ziel, art=art, nr=nr, zeit_s=zeit)
        felder = {}
        if verzoegerung is not None:
            felder["verzoegerung_s"] = verzoegerung
        if zeit is not None and art == "zusammenfuehren":
            felder["zeit_s"] = zeit                     # Zusammenführen behält sonst die alte Zeit
        if felder:
            pult.cue_aendern(ergebnis["sequenz"]["name"], ergebnis["index"] + 1, felder, zusammen=True)
        if faecher:
            from .matricks import faecher as verteilt
            einzeln = {g: {feld: round(verteilt(punkte, stelle), 2) for feld, punkte in faecher.items()}
                       for g, stelle in stellen.items()}
            pult.cue_einzelzeiten(ergebnis["sequenz"]["name"], ergebnis["index"] + 1, einzeln)
        wo = f"auf Fader {fader}: {ergebnis['sequenz']['name']}" if fader is not None else f"in {ergebnis['sequenz']['name']}"
        bis = lambda punkte: " bis ".join(f"{p:g}" for p in punkte)
        extra = "".join([f", Zeit {bis(faecher['zeit_s'])} s" if "zeit_s" in faecher
                         else f", Zeit {zeit:g} s" if zeit is not None else "",
                         f", Verzögerung {bis(faecher['verzoegerung_s'])} s" if "verzoegerung_s" in faecher
                         else f", Verzögerung {verzoegerung:g} s" if verzoegerung is not None else ""])
        return i, f"Gespeichert {wo}, Cue {nr_text(ergebnis['nr'])}{extra}"

    def _kopieren(self, teile: list, i: int, bewegen: bool) -> tuple:
        """Kopieren Cue 3 auf 5 [Überschreiben] / Bewegen Cue 3 auf 5, wahlweise mit Fader n davor."""
        pult = self.show.pult
        ziel = self._wort(teile[i]) if i < len(teile) else None
        if ziel in POOL_VON_WORT:                       # Copy Phaser 3 At 5 / Move Macro 2 At 7
            art = POOL_VON_WORT[ziel]
            von = self._pool_nr(art, teile, i + 1)
            i += 2
            if i < len(teile) and self._wort(teile[i]) == "auf":
                i += 1
            if i < len(teile) and self._wort(teile[i]) == ziel:
                i += 1
            nach = self._pool_nr(art, teile, i)
            try:
                pult.pool_kopieren(art, von, nach, verschieben=bewegen)
            except ValueError as fehler:
                raise BefehlsFehler(str(fehler)) from None
            return i + 1, f"{POOL_ARTEN[art]} {von} {'ist jetzt' if bewegen else 'kopiert nach'} {POOL_ARTEN[art]} {nach}"
        beispiel = "Bewegen Cue 3 auf 5 (Move Cue 3 At 5)" if bewegen else "Kopieren Cue 3 auf 5 (Copy Cue 3 At 5)"
        nummer, i = self._optionaler_fader(teile, i)
        executor = pult.executor(nummer)
        name = executor.sequenz["name"] if executor.sequenz else self.sequenz
        if not name:
            raise BefehlsFehler("Auf dem gewählten Fader liegt keine Sequenz.")
        if i + 1 >= len(teile) or self._wort(teile[i]) != "cue":
            raise BefehlsFehler(f"So geht es: {beispiel}")
        von = self._cue_nr(teile[i + 1])
        i += 2
        if i < len(teile) and self._wort(teile[i]) == "auf":
            i += 1
        if i < len(teile) and self._wort(teile[i]) == "cue":
            i += 1
        if i >= len(teile):
            raise BefehlsFehler(f"Wohin? So geht es: {beispiel}")
        nach = self._cue_nr(teile[i])
        i += 1
        ueberschreiben = i < len(teile) and self._wort(teile[i]) == "ueberschreiben"
        if ueberschreiben:
            i += 1
        if bewegen:
            pult.cue_bewegen(name, von, nach)
            return i, f"{name}: Cue {nr_text(von)} ist jetzt Cue {nr_text(nach)}"
        pult.cue_kopieren(name, von, nach, ueberschreiben)
        return i, f"{name}: Cue {nr_text(von)} kopiert nach Cue {nr_text(nach)}"

    @staticmethod
    def _sekunden(text: str, wort: str) -> float:
        try:
            wert = float(text.lower().rstrip("s").replace(",", "."))
        except ValueError:
            wert = -1.0
        if not 0 <= wert <= 600:
            raise BefehlsFehler(f"{'Zeit' if wort == 'zeit' else 'Verzögerung'} in Sekunden, zum Beispiel: "
                                f"{'Zeit 3' if wort == 'zeit' else 'Verzögerung 1'}")
        return round(wert, 2)

    def _relativ(self, teile: list, i: int) -> tuple:
        """auf +10 / auf -10 / auf - 10 → Änderung als Anteil (0.1 / -0.1)."""
        vorzeichen = 1.0 if teile[i] == "+" else -1.0
        text = teile[i][1:] if teile[i] not in ("+", "-") else (teile[i + 1] if i + 1 < len(teile) else "")
        i += 1 if teile[i] not in ("+", "-") else 2
        text = text.rstrip("%").replace(",", ".")
        if not re.fullmatch(r"\d+(\.\d+)?", text) or float(text) > 100:
            raise BefehlsFehler("So geht es: auf +10 oder auf -10 (Prozent)")
        return vorzeichen * float(text) / 100, i

    def _heller(self, delta: float) -> str:
        """Jedes gewählte Gerät relativ zu seiner jetzigen Helligkeit (wie ein Encoder)."""
        pult = self.show.pult
        if not pult.auswahl:
            raise BefehlsFehler("Zuerst Geräte wählen, zum Beispiel: Gruppe Spots")
        pult.merke_programmer()
        for geraet_id in pult.ziel_geraete():
            jetzt = pult.programmer.werte.get(geraet_id, {}).get("helligkeit")
            if jetzt is None:
                live = self.show.letzter_zustand.get(geraet_id)
                jetzt = live.helligkeit if live is not None else 0.0
            pult.programmer.setzen([geraet_id], {"helligkeit": round(max(0.0, min(1.0, jetzt + delta)), 4)})
        return f"Helligkeit {'+' if delta > 0 else '−'}{round(abs(delta) * 100)} %"

    def _zuweisen(self, teile: list, i: int) -> tuple:
        """Zuweisen Sequenz X auf Fader 3 / Zuweisen Gruppe Spots auf Fader 4 / Zuweisen Tempo auf Fader 10."""
        if i >= len(teile):
            raise BefehlsFehler("So geht es: Zuweisen Sequenz Show auf Fader 3")
        art = self._wort(teile[i])
        if art == "tempo":
            ziel, i = None, i + 1
        elif art in ("sequenz", "gruppe"):
            name, i = self._name_bis_befehl(teile, i + 1)
            ziel = self._sequenz(name) if art == "sequenz" else self._finde(name, self.show.patch.gruppen(), "Gruppe")
        else:
            raise BefehlsFehler("Zuweisen geht mit Sequenz, Gruppe oder Tempo.")
        if i < len(teile) and self._wort(teile[i]) == "auf":
            i += 1
        if i >= len(teile) or self._wort(teile[i]) != "fader":
            raise BefehlsFehler("Auf welchen Fader? Zum Beispiel: … auf Fader 3")
        nummer, i = self._fader_nummer(teile, i + 1)
        self.show.pult.zuweisen(nummer, art, ziel)
        return i, f"Fader {nummer}: {ziel or 'Tempo'}"

    def _pool_nr(self, art: str, teile: list, i: int) -> int:
        if i >= len(teile) or not teile[i].isdigit():
            raise BefehlsFehler(f"Welche Nummer? Zum Beispiel: {POOL_ARTEN[art]} 3")
        return int(teile[i])

    def _speed(self, teile: list, i: int) -> tuple:
        """Speed 1 At 120 (BPM), Speed 1 Off (anhalten), Speed 1 Musik (folgt dem Takt), Speed 1 Tap (tippen)."""
        pult = self.show.pult
        beispiel = "So geht es: Speed 1 At 120 (oder Speed 1 Off, Speed 1 Musik)"
        if i >= len(teile) or not teile[i].isdigit() or not 1 <= int(teile[i]) <= 5:
            raise BefehlsFehler(beispiel + " – Speed-Master 1 bis 5")
        nr, i = int(teile[i]), i + 1
        wort = self._wort(teile[i]) if i < len(teile) else None
        try:
            if wort == "auf" and i + 1 < len(teile):
                text = teile[i + 1].replace(",", ".")
                if self._wort(teile[i + 1]) == "aus" or text in ("0", "0.0"):
                    pult.speed_setzen(nr, stopp=True)
                    return i + 2, f"Speed {nr} angehalten"
                try:
                    bpm = float(text)
                except ValueError:
                    raise BefehlsFehler(beispiel) from None
                pult.speed_setzen(nr, bpm=bpm)
                return i + 2, f"Speed {nr}: {round(bpm, 1):g} BPM"
            if wort == "aus":
                pult.speed_setzen(nr, stopp=True)
                return i + 1, f"Speed {nr} angehalten"
            if i < len(teile) and teile[i].lower() in ("musik", "music"):
                pult.speed_setzen(nr, quelle="musik", stopp=False)
                return i + 1, f"Speed {nr} folgt der Musik"
            if i < len(teile) and teile[i].lower() in ("tap", "learn", "tippen"):
                pult.speed_tap(nr, time.monotonic())
                return i + 1, f"Speed {nr}: Tap"
        except ValueError as fehler:
            raise BefehlsFehler(str(fehler)) from None
        raise BefehlsFehler(beispiel)

    def _loeschen(self, teile: list, i: int) -> tuple:
        pult = self.show.pult
        ziel = self._wort(teile[i]) if i < len(teile) else None
        if ziel in POOL_VON_WORT:
            art = POOL_VON_WORT[ziel]
            nr = self._pool_nr(art, teile, i + 1)
            if pult.pools.lesen(art, nr) is None:
                raise BefehlsFehler(f"{POOL_ARTEN[art]} {nr} gibt es nicht.")
            pult.pool_loeschen(art, nr)
            return i + 2, f"{POOL_ARTEN[art]} {nr} gelöscht"
        if ziel == "schritt":
            try:
                return i + 1, pult.schritt_loeschen()
            except ValueError as fehler:
                raise BefehlsFehler(str(fehler)) from None
        if ziel == "fader":
            nummer, i = self._fader_nummer(teile, i + 1)
            pult.zuweisen(nummer, None)
            return i, f"Fader {nummer} ist frei"
        if ziel == "cue":
            nr = self._cue_nr(teile[i + 1] if i + 1 < len(teile) else "")
            executor = pult.executor(pult.haupt + 1)
            if executor.sequenz is None:
                raise BefehlsFehler("Auf dem gewählten Fader liegt keine Sequenz.")
            stelle = index_von_nr(executor.sequenz, nr)
            if stelle is None:
                raise BefehlsFehler(f"Cue {nr_text(nr)} gibt es in „{executor.sequenz['name']}“ nicht.")
            pult.cue_loeschen(executor.sequenz["name"], stelle + 1)
            return i + 2, f"Cue {nr_text(nr)} gelöscht"
        if ziel == "sequenz":
            name, i = self._name_bis_befehl(teile, i + 1)
            name = self._sequenz(name)
            pult.sequenz_loeschen(name)
            return i, f"Sequenz {name} gelöscht"
        if ziel == "preset":
            art, nr, i = self._kennung(teile, i + 1)
            try:
                pult.preset_loeschen_nr(art, nr)
            except ValueError as fehler:
                raise BefehlsFehler(str(fehler)) from None
            return i, f"Preset {pr.kennung(art, nr)} gelöscht (Cues behalten ihre Werte)"
        raise BefehlsFehler("Was löschen? Löschen Fader 3, Löschen Cue 2 oder Löschen Sequenz Name")
