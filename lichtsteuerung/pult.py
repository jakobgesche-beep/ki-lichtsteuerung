"""Das Lichtpult: Programmer, Effekte, Sequenzen und Executoren, angelehnt an grandMA.

    Programmer  Hier stellt man gerade etwas ein: Geräte wählen, Werte setzen,
                Effekte starten. Er liegt über allem außer den Not-Tasten.
                Im Blind-Modus sieht man ihn nur in der 3D-Vorschau.
    Cue         Ein gespeicherter Stand: Werte und Effekte, dazu eine Überblendzeit.
    Sequenz     Cues in fester Reihenfolge. Werte, die ein Cue nicht ändert,
                bleiben aus dem vorigen Cue stehen ("Tracking" wie bei grandMA).
    Executor    Ein Platz mit Fader und Tasten (Go+, Go-, Aus), auf dem eine
                Sequenz liegt. Der Fader blendet sie über die Automatik.

So sieht ein Cue in der Datei aus:
    {"name": "Rot dreht", "zeit_s": 2, "folgen_s": null,
     "werte": [{"gruppe": "Spots", "farbe": "rot", "helligkeit": 1, "gobo": "Gobo 3"}],
     "effekte": [{"art": "kreis", "ziel": {"gruppe": "Spots"}, "groesse": 0.6,
                  "tempo": "musik", "beats": 4, "verteilung": 0.5}]}

Gespeichert werden immer Eigenschaften, nie DMX-Zahlen.
"""
from __future__ import annotations

import copy
import time
from collections import deque
from pathlib import Path
from typing import Optional

from . import ansicht as ansicht_mod, daten, makros, matricks as mx, presets as pr, showtasten, timecode as tc
from .cues import Sequenzen, index_von_nr, ist_nr, naechste_nr, nr_dazwischen, nr_text, nr_wert, nummern_ordnen
from .herkunft import Herkunft
from .phaser import (BEWEGUNGS_ARTEN, EBENEN, EFFEKT_ARTEN, Effekte, ebene_von, effekt_sorte,  # noqa: F401 (für andere Module)
                     effekt_sorten, effekte_zusammenfuehren, faecher_von, pruefe_effekt)
from .phaser import pruefe_effekt as _pruefe_phaser
from .phaser import JE_GERAET, MAX_SCHRITTE, SCHRITT_FELDER, schritt_felder
from .pools import POOL_ARTEN, Pools
from .presets import PRESET_ARTEN, PRESET_NAMEN  # noqa: F401 (für andere Module)
from .render import ZEIT_FEATURES, Eigenschaften, mischen, mischen_je, ueberlagern
from .speed import ANZAHL as SPEED_ANZAHL, SpeedMasters, fader_faktor
from .szenen import loese_auf, pruefe_werte, zielgeraete

# --- Prüfen ------------------------------------------------------------------

def effekte_bis(cues: list) -> list:
    """Welche Effekte nach diesen Cues laufen (Tracking): Ein Cue ohne „effekte“ ändert nichts,
    „effekte“: [] hält alle an, sonst gilt seine Liste."""
    effekte = []
    for cue in cues:
        if "effekte" in cue:
            effekte = cue["effekte"]
    return effekte


def pruefe_cue(cue: dict, patch, positionen: dict) -> list:
    fehler = []
    if not str(cue.get("name", "")).strip():
        fehler.append("Der Cue braucht einen Namen.")
    if not cue.get("werte") and "effekte" not in cue:
        fehler.append("Der Cue ist leer.")
    gruppen, geraete = patch.gruppen(), [g["id"] for g in patch.geraete]
    fehler += pruefe_werte(cue.get("werte", []), gruppen, geraete, positionen)
    for effekt in cue.get("effekte", []):
        fehler += pruefe_effekt(effekt, gruppen, geraete)
    for feld in ("zeit_s", "folgen_s"):
        wert = cue.get(feld)
        if wert is not None and not (isinstance(wert, (int, float)) and wert >= 0):
            fehler.append(f"{feld} darf nicht negativ sein.")
    for feld in ("verzoegerung_s", "warten_s"):
        wert = cue.get(feld)
        if wert is not None and not (isinstance(wert, (int, float)) and 0 <= wert <= 600):
            fehler.append(f"{feld} muss zwischen 0 und 600 s liegen.")
    if "eins" in cue and not isinstance(cue["eins"], bool):
        fehler.append("eins ist true oder false.")
    if "ausloeser" in cue and cue["ausloeser"] not in AUSLOESER:
        fehler.append("Auslöser ist go, folgen oder zeit.")
    if "nr" in cue and not ist_nr(cue["nr"]):
        fehler.append("Die Cue-Nummer muss eine Zahl über 0 sein (zum Beispiel 2 oder 2.5).")
    fehler += pruefe_zeiten(cue.get("zeiten"))
    return fehler


AUSLOESER = {"go": "Go (von Hand)", "folgen": "Folgen (wenn der Cue davor fertig ist)",
             "zeit": "Zeit (nach dem Start des Cues davor)"}


def naechster_ausloeser(sequenz: dict, index: int) -> tuple:
    """Wann kommt nach Cue `index` der nächste von selbst? ("go", 0): gar nicht, nur mit Go.

    Wie am grandMA steht der Auslöser am Cue, der ausgelöst wird (ausloeser + warten_s). Ältere Cues haben
    folgen_s am Cue davor („nach x s weiter“) – das gilt weiter, wenn der nächste Cue keinen Auslöser hat."""
    cues = sequenz.get("cues", []) if sequenz else []
    if not 0 <= index < len(cues):
        return "go", 0.0
    naechster = cues[(index + 1) % len(cues)]
    art = naechster.get("ausloeser")
    if art in ("folgen", "zeit") and len(cues) > 1:
        return art, float(naechster.get("warten_s") or 0.0)
    if art is None and cues[index].get("folgen_s") is not None:
        return "folgen", float(cues[index]["folgen_s"])
    return "go", 0.0


def schrittzeit(sequenz: dict) -> Optional[float]:
    """Wie lange ein Schritt der Sequenz im Mittel dauert (von Go bis zum nächsten Cue von selbst). Für Learn.
    None: Die Sequenz läuft nur mit Go weiter."""
    zeiten = []
    for index, cue in enumerate(sequenz.get("cues", []) if sequenz else []):
        art, warten = naechster_ausloeser(sequenz, index)
        if art == "folgen":
            zeiten.append((cue.get("verzoegerung_s") or 0.0) + (cue.get("zeit_s") or 0.0) + warten)
        elif art == "zeit":
            zeiten.append(warten)
    zeiten = [z for z in zeiten if z > 0]
    return sum(zeiten) / len(zeiten) if zeiten else None


MIB_FELDER = ("farbe", "pan", "tilt", "gobo", "gobo_drehung", "zoom", "fokus", "iris", "frost", "prisma", "farbrad")


def pruefe_zeiten(zeiten) -> list:
    """Zeiten je Feature im Cue: {"position": {"zeit_s": 4, "verzoegerung_s": 1}, …}."""
    if zeiten is None:
        return []
    if not isinstance(zeiten, dict):
        return ["zeiten ist eine Zuordnung Feature → {zeit_s, verzoegerung_s}."]
    fehler = []
    for feature, zeit in zeiten.items():
        if feature not in PRESET_ARTEN:
            fehler.append(f"Zeiten gibt es für Dimmer, Position, Farbe, Gobo und Strahl, nicht für {feature!r}.")
            continue
        if not isinstance(zeit, dict) or not set(zeit) <= {"zeit_s", "verzoegerung_s"}:
            fehler.append(f"Zeit für {feature}: zeit_s und/oder verzoegerung_s.")
            continue
        for feld, wert in zeit.items():
            if not (isinstance(wert, (int, float)) and not isinstance(wert, bool) and 0 <= wert <= 600):
                fehler.append(f"{feld} für {feature} muss zwischen 0 und 600 s liegen.")
    return fehler


def pruefe_sequenz(sequenz: dict, patch, positionen: dict) -> list:
    fehler = [] if str(sequenz.get("name", "")).strip() else ["Die Sequenz braucht einen Namen."]
    if "mib" in sequenz and not isinstance(sequenz["mib"], bool):
        fehler.append("mib ist true oder false.")
    for nummer, cue in enumerate(sequenz.get("cues", []), start=1):
        fehler += [f"Cue {nummer}: {f}" for f in pruefe_cue(cue, patch, positionen)]
    return fehler


# --- Programmer ----------------------------------------------------------------

class OopsSchritt(list):
    """Ein Oops-Schritt (Liste von Ständen vorher). text: welcher Befehl ihn gemacht hat (für die Oops-Liste)."""
    text = ""


ORT_FELDER = {"pan", "tilt", "position", "punkt"}     # gehören zusammen: eine neue Position ersetzt Pan/Tilt


class Programmer:
    def __init__(self):
        self.werte = {}        # Geräte-id -> {"helligkeit": 0.8, "farbe": "rot", ...}
        self.effekte = []
        self.blind = False
        self.pool: Optional[dict] = None     # Phaser-Pool (für „gleiches Feature ersetzt“)

    def setzen(self, geraete: list, werte: dict) -> None:
        """Werte in den Programmer. Mit "presets" (Verweis wie Preset 4.2) bleibt der Verweis stehen; ein Wert
        ohne Verweis macht das Feature „hart“ (der alte Verweis für dieses Feature ist weg)."""
        neue_verweise = werte.get("presets") if isinstance(werte.get("presets"), dict) else {}
        werte = {k: v for k, v in werte.items() if k != "presets"}
        hart = {pr.FEATURE_VON[k] for k in werte if k in pr.FEATURE_VON} - set(neue_verweise)
        for geraet_id in geraete:
            eintrag = self.werte.setdefault(geraet_id, {})
            verweise = {a: n for a, n in (eintrag.get("presets") or {}).items() if a not in hart}
            verweise.update(neue_verweise)
            if verweise:
                eintrag["presets"] = verweise
            else:
                eintrag.pop("presets", None)
            if "position" in werte or "punkt" in werte:
                # Eine neue Position ersetzt die alte und auch direkte Winkel.
                for alt in ("position", "punkt", "pan", "tilt"):
                    eintrag.pop(alt, None)
            if "pan" in werte or "tilt" in werte:
                eintrag.pop("position", None)
                eintrag.pop("punkt", None)
            eintrag.update(werte)

    def effekt_dazu(self, effekt: dict) -> None:
        """Ein neuer Effekt ersetzt den alten derselben Sorte auf denselben Geräten.

        Sorten: Bewegung, Helligkeit, Farbe. Ein Kopf kann nicht gleichzeitig
        einen Kreis und eine Acht fahren.
        """
        self.effekte = effekte_zusammenfuehren(self.effekte, [effekt], self.pool)

    def leeren(self) -> None:
        self.werte, self.effekte = {}, []

    def ist_leer(self) -> bool:
        return not self.werte and not self.effekte

    def als_cue(self, name: str, zeit_s: float = 2.0, folgen_s: Optional[float] = None,
                features: Optional[set] = None) -> dict:
        """Ohne Effekte im Programmer bekommt der Cue keinen „effekte“-Eintrag: Laufende Effekte bleiben.
        features: Filter – nur Werte und Phaser dieser Features kommen in den Cue."""
        werte = [{"geraet": geraet_id, **eintrag} for geraet_id, eintrag in self.werte.items() if eintrag]
        effekte = [{k: v for k, v in e.items() if k != "aufnahme"} for e in self.effekte]
        if features is not None:
            werte = [w for w in (pr.nur_features(w, features) for w in werte) if w]
            effekte = [e for e in effekte
                       if {pr.PHASER_FEATURE.get(f, f) for f in effekt_sorten(e, self.pool)} & features]
        cue = {"name": name, "zeit_s": zeit_s, "folgen_s": folgen_s, "werte": werte}
        if effekte:
            cue["effekte"] = effekte
        return cue

    def aus_cue(self, cue: dict, patch) -> None:
        """Holt einen Cue zum Ändern in den Programmer. Gruppen werden zu Geräten."""
        self.leeren()
        for wert in cue.get("werte", []):
            werte = {k: v for k, v in wert.items() if k not in ("gruppe", "geraet")}
            ids = [wert["geraet"]] if "geraet" in wert else [g["id"] for g in patch.in_gruppe(wert["gruppe"])]
            self.setzen(ids, werte)
        self.effekte = [dict(e) for e in cue.get("effekte", [])]

    def ausgabe(self, zustand: dict, patch, buehne, positionen: dict, effekte: Effekte,
                presets: Optional[pr.Quelle] = None) -> tuple:
        werte = [{"geraet": geraet_id, **eintrag} for geraet_id, eintrag in self.werte.items()]
        ergebnis, meldungen = loese_auf(werte, patch, buehne, positionen, zustand, presets)
        for effekt in self.effekte:
            if effekt.get("aufnahme") and self.aufnahme_verdeckt(effekt):
                continue
            ergebnis = effekte.anwenden(effekt, ergebnis)
        return ergebnis, meldungen

    def aufnahme_verdeckt(self, effekt: dict) -> bool:
        """Store Step: Stehen im Programmer schon Werte für den nächsten Schritt, zeigt das Licht diese Werte
        (wie am Pult beim Bearbeiten eines Schritts), nicht den Phaser."""
        felder = {f for s in effekt.get("schritte", []) if isinstance(s, dict) for f in schritt_felder(s)} - {"uebergang"}
        if felder & ORT_FELDER:
            felder |= ORT_FELDER
        return any(felder & set(self.werte.get(g) or {}) for g in (effekt.get("ziel") or {}).get("geraete", []))

    def aufnahme(self) -> Optional[int]:
        """Nummer des Phasers, der gerade Schritt für Schritt entsteht (Store Step), sonst None."""
        return next((i for i, e in enumerate(self.effekte) if e.get("aufnahme")), None)


# --- Sequenzen und Executoren ------------------------------------------------------

SEITEN = 4                      # Fader-Seiten, wie die Pages am Pult
PRO_SEITE = 10                  # Fader pro Seite
SEITENNAME_MAX = 16             # Seiten-Namen kurz halten: Sie stehen auf kleinen Knöpfen
ANZAHL_EXECUTOREN = SEITEN * PRO_SEITE
SONG_NUMMER = 99                # eigener Platz für Song-Start: nimmt keinem Fader etwas weg
FLASH_MAX_S = 20.0              # eine hängende Flash-Taste geht von selbst aus
FADER_NULL = 0.02               # so tief = „Fader steht unten“: Go zieht ihn dann auf 100 %
# Tasten eines Executors (wie die drei Tasten pro Fader am grandMA): was jede Taste macht
TASTEN_ARTEN = {"go": "Go+", "zurueck": "Go−", "toggle": "An/Aus", "flash": "Flash", "aus": "Aus",
                "temp": "Temp", "pause": "Pause", "anfang": "Anfang", "swop": "Swop", "select": "Select",
                "learn": "Learn", "rate1": "Rate 1"}
# temp     an, solange gedrückt – mit seinem Fader (Flash geht dagegen auf 100 %). Loslassen: aus, wenn Temp
#          ihn eingeschaltet hat. pause: hält die Überblendung an (Effekte laufen weiter), nochmal: weiter.
# anfang   zurück zu Cue 1 (wie „Top“ am Pult)
# swop     solange gedrückt: dieser voll, alle anderen Fader (und die Automatik) ohne Helligkeit
# select   wählt die Geräte des Executors (laufender Cue, sonst Cue 1; Gruppen-Master: seine Gruppe)
# learn    im Takt tippen: Sequenz läuft so schnell (jeder Tipp ein Schritt), Speed-Master: BPM
# rate1    Rate zurück auf normal (1×)
TASTEN_PLAETZE = ("oben", "mitte", "unten")
EXECUTOR_FARBEN = ("#3f7fc0", "#c9a227", "#9b6bd6", "#3aa55c", "#d9534f", "#e07b39", "#2bb3b3", "#d36fb4",
                   "#8d9196", "#5b6cff", "#9acd32", "#f2c200")
EXECUTOR_ARTEN = {"sequenz": "Sequenz", "gruppe": "Gruppen-Master", "tempo": "Speed-Master", "automatik": "Automatik"}
DREH_S = 1.5                    # Drehregler: so lange nach der letzten Bewegung gehört alles zum selben Oops
AUTOMATIK_NUMMER = 98           # der Automatik-Fader, wenn er auf keiner Seite liegt (versteckter Platz)
# Fader-Funktion einer Sequenz (wie „Master“ am grandMA):
#   master        Fader regelt nur die Helligkeit, die höchste gewinnt (HTP). Farbe, Position, Gobo kommen
#                 vom zuletzt gestarteten Executor (LTP), mit der Cue-Zeit.
#   ueberblenden  Fader blendet alles gegen das darunter über (bis 2.6: die einzige Art).
#   xfade         X-Fade: Der Fader IST die Überblendung. Hochschieben fährt in den nächsten Cue, so schnell
#                 wie die Hand; wieder runter: der nächste. Helligkeit immer voll (wie Master auf 100 %).
#   rate          Rate: Der Fader macht alle Cue-Zeiten schneller oder langsamer (Mitte normal, unten ¼,
#                 oben 4-mal). Helligkeit immer voll.
MISCHUNGEN = {"master": "Master (Helligkeit)", "ueberblenden": "Überblenden (alles)",
              "xfade": "X-Fade (von Hand überblenden)", "rate": "Rate (Zeiten schneller/langsamer)"}
FADER_STARTET = ("master", "ueberblenden")     # nur bei diesen startet Fader hoch / schaltet ganz runter aus
STANDARD_MISCHUNG = "master"
RATE_MIN, RATE_MAX = 1 / 16, 16.0
AUS_ZEIT_S = 1.0                # so lange blendet ein Executor beim Aus weg
AUS_ZEIT_MAX_S = 60.0
STORE_ARTEN = {"ueberschreiben": "Überschreiben", "zusammenfuehren": "Zusammenführen", "einfuegen": "Davor einfügen"}
STANDARD_EINSTELLUNGEN = {"store_leeren": True, "hilfe_gesehen": False, "go_auf_eins": False}   # hilfe: Karte im Pult einmal von selbst    # Programmer nach Store leeren (wie „Clear after Store“)
EINS_MAX_S = 4.0                # „Go auf die Eins“: länger als einen langsamen Takt wartet Go nie
LEARN_PAUSE_S = 8.0             # Learn: so lange Pause zwischen zwei Tipps, dann fängt das Tippen neu an
# Eigene Presets (wie bei grandMA): gespeicherte Werte einer Feature-Art, zum Beispiel "Lieblingsblau"


tempo_faktor = fader_faktor      # Speed-Master-Fader (früher Tempo-Fader): unten ¼, Mitte normal, oben 4-mal


def _phaser_pruefen(eintrag: dict) -> list:
    """Ein Phaser im Pool: wie ein Effekt, aber ohne Geräte (die kommen beim Abrufen aus der Auswahl)."""
    return _pruefe_phaser({**eintrag, "ziel": {"gruppe": "-"}}, ["-"], [])


def _ziel_loser_pruefer(art: str):
    def pruefen(eintrag: dict) -> list:
        if art == "matricks":
            return mx.pruefe(eintrag)
        if art == "view":
            return ansicht_mod.pruefe(eintrag)
        if art == "world":
            geraete = eintrag.get("geraete")
            if not isinstance(geraete, list) or not geraete or not all(isinstance(g, str) for g in geraete):
                return ["Eine World braucht Geräte: erst wählen, dann Store World."]
        if art == "filter":
            return pr.pruefe_features(eintrag.get("features"))
        if art == "macro":
            return makros.pruefe(eintrag)
        if art == "timecode":
            return tc.pruefe(eintrag)
        return []
    return pruefen


# Filter ab Werk (wie die Filter-Vorlagen am Pult)
STANDARD_FILTER = ((1, "Nur Dimmer", ["dimmer"]), (2, "Nur Position", ["position"]), (3, "Nur Gobo", ["gobo"]),
                   (4, "Nur Color", ["farbe"]), (5, "Nur Beam", ["strahl"]),
                   (6, "Ohne Dimmer", ["position", "gobo", "farbe", "strahl"]))



def tasten_pruefen(tasten) -> dict:
    """Nur bekannte Plätze und Tasten (aus der Datei oder vom iPad)."""
    if not isinstance(tasten, dict):
        raise ValueError("Tastenbelegung muss {oben, mitte, unten} sein.")
    ergebnis = {}
    for platz, art in tasten.items():
        if platz not in TASTEN_PLAETZE or art not in TASTEN_ARTEN:
            raise ValueError(f"Unbekannte Taste {platz!r}: {art!r}.")
        ergebnis[platz] = art
    return ergebnis

class CueExistiert(ValueError):
    """Store auf einen Cue, den es schon gibt: Die Bedienung fragt, wie (STORE_ARTEN)."""

    def __init__(self, sequenz: str, nr):
        super().__init__(f"Cue {nr_text(nr)} gibt es in „{sequenz}“ schon: Zusammenführen, Überschreiben "
                         "oder davor einfügen?")
        self.sequenz, self.nr = sequenz, nr


class Executor:
    """Ein Platz mit Fader und Tasten. Darauf liegt eine Sequenz, ein Gruppen-Master oder der Tempo-Fader.

        Sequenz          Go+, Go-, Flash, Aus. Fader hoch startet sie, Fader ganz runter schaltet sie aus.
        Gruppen-Master   Der Fader regelt die Helligkeit einer Gruppe. Flash: Gruppe voll. Aus: Gruppe dunkel.
        Speed-Master     Der Fader macht die Phaser auf seinem Speed-Master (1 bis 5) langsamer oder schneller.
                         Learn: im Takt tippen. Speed-Master 1 ist der frühere Tempo-Fader.
        Automatik        Der Fader bestimmt, wie viel vom Musik-Licht (Automatik) zu sehen ist. Startet bei 0.
    """

    def __init__(self, nummer: int, mischung: str = "ueberblenden"):
        self.nummer = nummer
        self.standard_mischung = mischung
        self.mischung = mischung      # Fader-Funktion: "master" oder "ueberblenden" (MISCHUNGEN)
        self.aus_zeit_s = AUS_ZEIT_S
        self.art: Optional[str] = None      # "sequenz", "gruppe", "tempo" (Speed-Master), "automatik" oder None
        self.speed_nr = 1                   # bei "tempo": welcher Speed-Master
        self.sequenz: Optional[dict] = None
        self.gruppe: Optional[str] = None
        self.label: Optional[str] = None
        self.index = -1               # -1: noch kein Cue, also aus
        self.fader = 1.0
        self.start = 0.0
        self.vorher = {}              # Bild des Executors beim letzten Go, für die Überblendung
        self.zuletzt = {}             # das zuletzt ausgegebene Bild
        self.aus_seit: Optional[float] = None
        self.reihenfolge = 0          # wer zuletzt Go hatte, liegt oben
        self.zeitcode = False         # beim Nachspielen der Probe: Cues folgen der Aufnahme
        self.flash_seit: Optional[float] = None
        self.flash_startete = False   # Flash hat die Sequenz eingeschaltet: Loslassen schaltet sie wieder aus
        self.sofort = False           # diese Überblendung ohne Zeit (Flash)
        self.stumm = False            # Gruppen-Master: Gruppe aus
        self.tasten: Optional[dict] = None   # eigene Tastenbelegung {"oben": "go", …}, None = Standard
        self.farbe: Optional[str] = None     # eigene Farbe des Executors (wie am Pult), None = nach Art
        self.go_auf_eins = False      # Go wartet auf die nächste Eins im Takt
        self.vorgemerkt: Optional[dict] = None   # Go wartet gerade: {"index", "takt", "seit"}
        self.temp_seit: Optional[float] = None     # Temp-Taste hält ihn gerade an (und hat ihn eingeschaltet)
        self.pause_seit: Optional[float] = None    # Pause: Überblendung steht seit …
        self.swop = False             # Swop-Taste gedrückt (läuft wie Flash, dazu sind alle anderen dunkel)
        self.rate = 1.0               # Rate: 2 = alle Zeiten halb so lang (Learn, Rate 1)
        self.xfade_von: Optional[tuple] = None     # X-Fade von Hand: (Fader beim Anfang, nach oben?)
        self.learn_tipps: list = []
        self.letzte_rate = 1.0        # Rate beim letzten Bild: ändert sie sich, läuft die Überblendung weich weiter

    @property
    def aktiv(self) -> bool:
        return self.sequenz is not None and (self.index >= 0 or self.aus_seit is not None)

    def belegen(self, sequenz: Optional[dict]) -> None:
        self.sequenz, self.index, self.vorher, self.zuletzt, self.aus_seit = sequenz, -1, {}, {}, None
        self.art = "sequenz" if sequenz else None
        self.gruppe, self.label, self.zeitcode, self.stumm = None, None, False, False
        self.flash_seit, self.flash_startete, self.sofort, self.vorgemerkt = None, False, False, None
        self.temp_seit = self.pause_seit = self.xfade_von = None
        self.swop, self.learn_tipps = False, []
        if sequenz is None:
            self.tasten, self.farbe, self.go_auf_eins = None, None, False
            self.mischung, self.aus_zeit_s, self.rate = self.standard_mischung, AUS_ZEIT_S, 1.0

    def belegen_gruppe(self, gruppe: str) -> None:
        self.belegen(None)
        self.art, self.gruppe, self.fader = "gruppe", gruppe, 1.0

    def belegen_tempo(self, nr: int = 1) -> None:
        self.belegen(None)
        self.art, self.fader, self.speed_nr = "tempo", 0.5, nr

    def belegen_automatik(self) -> None:
        self.belegen(None)
        self.art, self.fader = "automatik", 0.0

    def eintrag(self) -> Optional[dict]:
        """So steht die Belegung in der Datei."""
        if self.art is None:
            return None
        eintrag = {"art": self.art, "fader": round(self.fader, 3)}
        if self.sequenz:
            eintrag["sequenz"] = self.sequenz["name"]
        if self.gruppe:
            eintrag["gruppe"] = self.gruppe
        if self.label:
            eintrag["label"] = self.label
        if self.tasten:
            eintrag["tasten"] = dict(self.tasten)
        if self.farbe:
            eintrag["farbe"] = self.farbe
        if self.art == "tempo" and self.speed_nr != 1:
            eintrag["speed"] = self.speed_nr
        if self.art == "sequenz":
            eintrag["mischung"] = self.mischung
            if self.aus_zeit_s != AUS_ZEIT_S:
                eintrag["aus_zeit_s"] = self.aus_zeit_s
            if self.go_auf_eins:
                eintrag["go_auf_eins"] = True
            if self.rate != 1.0:
                eintrag["rate"] = round(self.rate, 4)
        return eintrag

    def wirksam(self) -> float:
        """Der Fader, wie er gerade auf die Helligkeit wirkt: Flash zählt als ganz oben. Bei X-Fade und Rate
        macht der Fader etwas anderes – die Helligkeit ist dann voll."""
        if self.flash_seit is not None or (self.art == "sequenz" and self.mischung not in FADER_STARTET):
            return 1.0
        return self.fader

    def rate_jetzt(self) -> float:
        """Wie schnell die Cue-Zeiten gerade laufen: Rate (Learn) mal Rate-Fader. Nach Song-Zeit: immer normal."""
        if self.zeitcode:
            return 1.0
        return self.rate * (fader_faktor(self.fader) if self.mischung == "rate" else 1.0)

    def xfade_anteil(self) -> Optional[float]:
        """X-Fade von Hand: wie weit die Hand die Überblendung geschoben hat (0 bis 1). None: läuft nach Zeit."""
        if self.xfade_von is None:
            return None
        von, hoch = self.xfade_von
        weg = (self.fader - von) / (1.0 - von) if hoch else (von - self.fader) / von
        return max(0.0, min(1.0, weg))

    def go(self, jetzt: float, schritt: int = 1) -> bool:
        if not self.sequenz or not self.sequenz["cues"]:
            return False
        neu = self.index + schritt
        if neu >= len(self.sequenz["cues"]):
            neu = 0                   # nach dem letzten Cue geht es wieder von vorn los
        if neu < 0:
            return False
        self.gehe_zu(neu, jetzt)
        return True

    def gehe_zu(self, index: int, jetzt: float) -> None:
        """Zu Cue `index`. Hat er eine Verzögerung, beginnt die Überblendung erst danach."""
        verzoegerung = (self.sequenz["cues"][index].get("verzoegerung_s") or 0.0) if self.sequenz else 0.0
        self.vorher = dict(self.zuletzt)
        self.letzte_rate = self.rate_jetzt()
        self.index, self.start, self.aus_seit, self.sofort = index, jetzt + verzoegerung / self.letzte_rate, None, False
        self.vorgemerkt = self.pause_seit = self.xfade_von = None

    def aus(self, jetzt: float) -> None:
        self.vorgemerkt = self.pause_seit = self.temp_seit = self.xfade_von = None
        if self.index >= 0:
            self.vorher = dict(self.zuletzt)
            self.index, self.start, self.aus_seit, self.sofort = -1, jetzt, jetzt, False

    def sofort_aus(self) -> None:
        """Ohne Ausblenden aus, zum Beispiel beim Loslassen von Flash."""
        self.index, self.aus_seit, self.vorher, self.zuletzt, self.sofort = -1, None, {}, {}, False
        self.vorgemerkt = self.pause_seit = self.temp_seit = self.xfade_von = None

    def pause(self, jetzt: float) -> bool:
        """Pause wie am Pult: Die Überblendung (und Folgen-Zeiten) stehen. Nochmal: Es geht weiter, wo es stand.
        Gibt zurück, ob er jetzt pausiert."""
        if self.pause_seit is not None:
            verschoben = jetzt - self.pause_seit
            self.start += verschoben
            if self.aus_seit is not None:
                self.aus_seit += verschoben
            self.pause_seit = None
            return False
        if self.index < 0 and self.aus_seit is None:
            return False                      # läuft nicht: nichts anzuhalten
        self.pause_seit = jetzt
        return True

    def naechster_index(self) -> Optional[int]:
        if not self.sequenz or not self.sequenz["cues"]:
            return None
        return self.index + 1 if self.index + 1 < len(self.sequenz["cues"]) else 0

    def cue(self) -> Optional[dict]:
        return self.sequenz["cues"][self.index] if self.sequenz and self.index >= 0 else None

    def tracking(self, patch, buehne, positionen: dict, presets: Optional[pr.Quelle] = None,
                 bis: Optional[int] = None) -> tuple:
        """Alle Cues bis zum aktuellen (oder bis Cue-Stelle `bis`) übereinandergelegt: Was nicht neu ist, bleibt.
        presets: Preset-Verweise im Cue bekommen die Werte, die jetzt im Preset stehen."""
        zustand, meldungen = {}, []
        cues = self.sequenz["cues"][: (self.index if bis is None else bis) + 1]
        for cue in cues:
            zustand, meldungen = loese_auf(cue.get("werte", []), patch, buehne, positionen, zustand, presets)
        return zustand, effekte_bis(cues), meldungen


class Pult:
    def __init__(self, show, ordner: Path, belegung_pfad: Path):
        self.show = show
        self.sequenzen = Sequenzen(ordner)
        self.belegung_pfad = Path(belegung_pfad)
        self.programmer = Programmer()
        roh = daten.lese_json(Path(belegung_pfad), {"executoren": []})
        self.speed = SpeedMasters(roh.get("speed"))      # Speed-Master 1–5 (1 = früher der Tempo-Fader)
        self.musik_bpm = 120.0
        pools_pfad = Path(belegung_pfad).parent / "pools.json"
        pools_neu = not pools_pfad.exists()
        self.pools = Pools(pools_pfad,
                           {"phaser": _phaser_pruefen, **{a: _ziel_loser_pruefer(a) for a in POOL_ARTEN if a != "phaser"}})
        if pools_neu:                                   # erster Start mit Pools: Views und Filter ab Werk
            for nr, name, fenster in ansicht_mod.STANDARD_VIEWS:
                self.pools.speichern("view", nr, {"fenster": fenster}, name)
            for nr, name, features in STANDARD_FILTER:
                self.pools.speichern("filter", nr, {"features": features}, name)
        self.programmer.pool = self.pools.nach_nr("phaser")
        self.matricks: dict = {}       # MAtricks im Programmer (wie die MAtricks-Leiste am Pult)
        self.einzeln_auto = False      # Next/Prev hat das Interleave selbst gesetzt (All nimmt es wieder weg)
        self.align: Optional[str] = None   # Align am Encoder: <, >, ><, <> (None = aus)
        self.world: Optional[int] = None   # aktive World: nur ihre Geräte sind wählbar (None = alle)
        self.filter: Optional[int] = None  # aktiver Filter: Store/Update nehmen nur seine Features (None = alles)
        self.makro: Optional[makros.Lauf] = None   # Macro, das gerade läuft
        self.aufnahme: Optional[dict] = None       # Record Macro: {"nr", "name", "zeilen"}
        self._makro_zeile = None                   # eigene Befehlszeile für Macros (zeichnet nichts auf)
        self.timecode: Optional[tc.Lauf] = None    # Timecode, der gerade läuft (oder aufnimmt)
        self._tc_bekannt: dict = {}                # beim Aufnehmen: Fader -> (Sequenz, Cue) beim letzten Bild
        self._tc_zeile = None                      # eigene Befehlszeile für Befehle im Timecode
        self._tc_auto: Optional[tuple] = None      # (Song, Folger/Tondatei): für diesen Start lief der Timecode schon
        self.auswahl = []              # gewählte Geräte, wie die gelbe Auswahl bei grandMA
        self.executoren = [Executor(n, STANDARD_MISCHUNG) for n in range(1, ANZAHL_EXECUTOREN + 1)]
        self.song_platz = Executor(SONG_NUMMER)
        self.haupt = 0                 # dieser Executor hört auf die Leertaste
        self.seite = 1                 # welche Fader-Seite die Oberfläche zeigt
        self.grand = 1.0               # Grand Master: Helligkeit von allem
        self.highlight = False         # gewählte Geräte hell und weiß, zum Finden auf der Bühne
        self.solo = False              # Solo: nur die gewählten Geräte leuchten, alle anderen sind dunkel
        self.oops = []                 # Rückgängig: Schritte mit dem Stand von vorher
        self._gleitend = None          # Drehregler: Zeit der letzten Bewegung (ein Dreh = ein Oops-Schritt)
        self._speichern_ab: Optional[float] = None
        self.zaehler = 0
        self.meldungen = []
        self.hinweise = deque(maxlen=20)   # kurze Hinweise für die Bedienung: (Zeit, Text), z. B. „Fader war auf 0“
        self.effekte = None
        self.letzte_zeit: Optional[float] = None
        # Show-Tasten: ein eigener Executor (nicht unter den acht), dazu Halten und Tap
        self.tasten = Executor(0)
        # Automatik-Fader: liegt er auf keiner Seite, regelt ihn dieser versteckte Platz (Schalter „Automatik“)
        self.automatik_platz = Executor(AUTOMATIK_NUMMER)
        self.automatik_platz.belegen_automatik()
        self.extra = []                 # weitere eigene Plätze, zum Beispiel das Zwischenlicht
        self.herkunft = Herkunft()      # Werte-Ansicht: woher kommt welcher Wert (nur wenn jemand hinschaut)
        self.look: Optional[str] = None
        self.farbe_1, self.farbe_2 = "rot", "blau"
        self.halten = {art: None for art in showtasten.HALTEN}     # seit wann gedrückt
        self.tipps = []
        self.tempo_getippt: Optional[float] = None
        self.tempo_quelle = "ton"         # "ton": vom Mikrofon, "tap": getippt
        self.grand = max(0.0, min(1.0, float(roh.get("grand", 1.0))))
        ansicht = roh.get("ansicht")
        self.ansicht = ansicht_mod.bereinigt(ansicht) if ansicht and not ansicht_mod.pruefe(ansicht) else None
        # Weitere Bildschirme (zweiter Laptop „station“, iPad-Feld „ipad“ …) haben je ein eigenes Fenster-Feld
        andere = roh.get("ansichten") if isinstance(roh.get("ansichten"), dict) else {}
        self.ansichten = {name: ansicht_mod.bereinigt(a) for name, a in list(andere.items())[:ansicht_mod.MAX_BILDSCHIRME]
                          if ansicht_mod.bildschirm_ok(name) and name != "mac" and a and not ansicht_mod.pruefe(a)}
        einstellungen = roh.get("einstellungen") if isinstance(roh.get("einstellungen"), dict) else {}
        self.einstellungen = {k: einstellungen[k] if isinstance(einstellungen.get(k), type(v)) else v
                              for k, v in STANDARD_EINSTELLUNGEN.items()}
        self._eintraege_anwenden(roh.get("executoren", []))
        namen = roh.get("seiten_namen") if isinstance(roh.get("seiten_namen"), list) else []
        self.seiten_namen = [str(n)[:SEITENNAME_MAX] if isinstance(n, str) else "" for n in (namen + [""] * SEITEN)[:SEITEN]]
        self.presets_pfad = Path(self.belegung_pfad).parent / "presets.json"
        self.presets = pr.nummerieren([
            p for p in (daten.lese_json_sicher(self.presets_pfad, {}) or {}).get("presets", [])
            if isinstance(p, dict) and p.get("name") and p.get("art") in PRESET_ARTEN
            and isinstance(p.get("werte"), dict) and p["werte"]
            and (p.get("nr") is None or (isinstance(p["nr"], int) and 1 <= p["nr"] <= pr.MAX_NR))])

    def _eintraege_anwenden(self, eintraege: list) -> None:
        """Belegung aus der Datei (oder aus dem Rückgängig-Stapel) auf die Fader legen."""
        for executor, eintrag in zip(self.executoren, list(eintraege) + [None] * len(self.executoren)):
            if isinstance(eintrag, str):          # ältere Versionen speicherten nur den Namen
                eintrag = {"art": "sequenz", "sequenz": eintrag}
            if not isinstance(eintrag, dict):
                executor.belegen(None)
                continue
            art = eintrag.get("art")
            sequenz = self.sequenzen.lesen(eintrag.get("sequenz") or "") if art == "sequenz" else None
            if art == "sequenz" and sequenz is not None:
                if not (executor.sequenz and executor.sequenz["name"] == sequenz["name"]):
                    executor.belegen(sequenz)
            elif art == "gruppe" and eintrag.get("gruppe"):
                if executor.art != "gruppe" or executor.gruppe != eintrag["gruppe"]:
                    executor.belegen_gruppe(eintrag["gruppe"])
            elif art == "tempo":
                nr = eintrag.get("speed", 1) if eintrag.get("speed") in range(1, SPEED_ANZAHL + 1) else 1
                if executor.art != "tempo" or executor.speed_nr != nr:
                    executor.belegen_tempo(nr)
            elif art == "automatik":
                if executor.art != "automatik":
                    executor.belegen_automatik()       # startet immer bei 0
                eintrag = {k: v for k, v in eintrag.items() if k != "fader"}
            else:
                executor.belegen(None)
                continue
            executor.label = eintrag.get("label")
            try:
                executor.tasten = tasten_pruefen(eintrag["tasten"]) if eintrag.get("tasten") else None
            except ValueError:
                executor.tasten = None             # kaputte Belegung in der Datei: Standard-Tasten
            executor.farbe = eintrag["farbe"] if eintrag.get("farbe") in EXECUTOR_FARBEN else None
            if executor.art == "sequenz":
                executor.mischung = (eintrag["mischung"] if eintrag.get("mischung") in MISCHUNGEN
                                     else self.mischung_fuer(executor.sequenz))
                zeit = eintrag.get("aus_zeit_s")
                executor.aus_zeit_s = (float(zeit) if isinstance(zeit, (int, float)) and 0 <= zeit <= AUS_ZEIT_MAX_S
                                       else AUS_ZEIT_S)
                executor.go_auf_eins = eintrag.get("go_auf_eins") is True
                rate = eintrag.get("rate")
                executor.rate = (float(rate) if isinstance(rate, (int, float)) and not isinstance(rate, bool)
                                 and RATE_MIN <= rate <= RATE_MAX else 1.0)
            if isinstance(eintrag.get("fader"), (int, float)):
                executor.fader = max(0.0, min(1.0, float(eintrag["fader"])))
        self._tempo_anwenden()

    @staticmethod
    def mischung_fuer(sequenz: Optional[dict]) -> str:
        """Fader-Funktion für eine neu belegte Sequenz. Songs (Cues nach der Aufnahme) blenden über."""
        return "ueberblenden" if sequenz and sequenz.get("zeitcode") else STANDARD_MISCHUNG

    def aufbauen(self) -> None:
        self.effekte = Effekte(self.show.patch, self.show.buehne, self.show.positionen, speed=self.speed,
                               pool=self.pools.nach_nr("phaser"))
        self._tempo_anwenden()

    def belegung_speichern(self) -> None:
        self._speichern_ab = None
        daten.schreibe_json(self.belegung_pfad, {"executoren": [e.eintrag() for e in self.executoren],
                                                 "grand": round(self.grand, 3), "einstellungen": self.einstellungen,
                                                 "seiten_namen": self.seiten_namen, "speed": self.speed.eintraege(),
                                                 **({"ansicht": self.ansicht} if self.ansicht else {}),
                                                 **({"ansichten": self.ansichten} if self.ansichten else {})})

    def ansicht_von(self, bildschirm: str = "mac") -> Optional[dict]:
        """Das Fenster-Feld eines Bildschirms, wie es zuletzt war (None: dort noch nie eingerichtet)."""
        if not ansicht_mod.bildschirm_ok(bildschirm):
            raise ValueError("Unbekannter Bildschirm.")
        return self.ansicht if bildschirm == "mac" else self.ansichten.get(bildschirm)

    def ansicht_setzen(self, ansicht: dict, bildschirm: str = "mac") -> dict:
        """Das Fenster-Feld der Oberfläche, wie es gerade ist (nicht der View-Pool). Jeder Bildschirm hat sein
        eigenes: das MacBook „mac“, der zweite Laptop „station“, das iPad „ipad“."""
        if not ansicht_mod.bildschirm_ok(bildschirm):
            raise ValueError("Unbekannter Bildschirm.")
        fehler = ansicht_mod.pruefe(ansicht)
        if fehler:
            raise ValueError(" ".join(fehler))
        if bildschirm == "mac":
            self.ansicht = ansicht_mod.bereinigt(ansicht)
        else:
            if bildschirm not in self.ansichten and len(self.ansichten) >= ansicht_mod.MAX_BILDSCHIRME:
                raise ValueError(f"Höchstens {ansicht_mod.MAX_BILDSCHIRME} weitere Bildschirme.")
            self.ansichten[bildschirm] = ansicht_mod.bereinigt(ansicht)
        self.belegung_speichern()
        return self.ansicht_von(bildschirm)

    def einstellung_setzen(self, **werte) -> None:
        """Pult-Einstellungen, zum Beispiel store_leeren (Programmer nach Store leeren)."""
        for name, wert in werte.items():
            if name not in STANDARD_EINSTELLUNGEN or not isinstance(wert, type(STANDARD_EINSTELLUNGEN[name])):
                raise ValueError(f"Unbekannte Einstellung {name!r}.")
            self.einstellungen[name] = wert
        self.belegung_speichern()

    def executor(self, nummer: int) -> Executor:
        if nummer == SONG_NUMMER:
            return self.song_platz
        if nummer == AUTOMATIK_NUMMER:
            return self.automatik_executor()
        if not 1 <= nummer <= ANZAHL_EXECUTOREN:
            raise ValueError(f"Fader {nummer} gibt es nicht (1 bis {ANZAHL_EXECUTOREN}).")
        return self.executoren[nummer - 1]

    # --- Automatik-Fader ------------------------------------------------------

    def automatik_executor(self) -> Executor:
        """Der Automatik-Fader: auf einer Seite, sonst der versteckte Platz."""
        return next((e for e in self.executoren if e.art == "automatik"), self.automatik_platz)

    def automatik_anteil(self) -> float:
        """Wie viel vom Musik-Licht gerade zu sehen ist (0 bis 1, Flash zählt als 1)."""
        return self.automatik_executor().wirksam()

    def automatik_schalten(self, an: bool, jetzt: Optional[float] = None) -> None:
        """Der alte Schalter „Automatik an/aus“: fährt nur den Automatik-Fader (an: 100 %, wenn er unten stand)."""
        executor = self.automatik_executor()
        if an and executor.fader <= FADER_NULL:
            executor.fader = 1.0
        elif not an:
            executor.fader = 0.0
        if jetzt is not None:
            self._speichern_ab = jetzt + 1.5

    def _automatik_einmischen(self, zustand: dict) -> dict:
        """Das Musik-Licht liegt ganz unten. Sein Fader regelt Helligkeit und Nebel, Strobo nur ganz oben."""
        stufe = self.automatik_anteil()
        if stufe >= 0.999:
            return zustand
        if stufe <= FADER_NULL:
            return {}
        return {i: e.kopie(helligkeit=e.helligkeit * stufe, nebel=e.nebel * stufe, strobo_hz=0.0)
                for i, e in zustand.items()}

    # --- Fader und ihre Tasten ----------------------------------------------

    def go(self, nummer: int, jetzt: float, schritt: int = 1) -> None:
        executor = self.executor(nummer)
        if executor.art == "gruppe":
            executor.stumm = False if schritt > 0 else executor.stumm
            return
        if executor.art == "tempo":
            if schritt > 0:
                self.speed_tap(executor.speed_nr, jetzt)
            return
        if executor.art == "automatik":
            if schritt > 0:
                self.automatik_schalten(True, jetzt)
            return
        if executor.sequenz is None:
            raise ValueError(f"Auf Fader {nummer} liegt nichts. Erst eine Sequenz zuweisen (Assign) oder speichern (Store).")
        if schritt > 0 and not executor.zeitcode:
            self._fader_hoch(executor, nummer, jetzt)
        self.haupt = nummer - 1
        song = getattr(self.show, "song", None)
        if executor.zeitcode == "song" and song is not None and song.laeuft_auf(nummer):
            # Im Song-Modus heißt Go+: nächster Teil jetzt. Go-: Teil zurück.
            song.teil_vor() if schritt > 0 else song.teil_zurueck()
            self.nach_oben(executor, jetzt, umschalten=False)
            return
        if schritt < 0:
            executor.vorgemerkt = None                       # Go− hebt ein wartendes Go auf
        elif executor.vorgemerkt is not None:
            self._vorgemerkt_ausloesen(executor, jetzt)     # zweites Go: nicht warten, sofort
            return
        ziel = executor.naechster_index()
        if (schritt > 0 and ziel is not None and self.effekte is not None and not executor.zeitcode
                and (executor.go_auf_eins or self.einstellungen["go_auf_eins"] or executor.sequenz["cues"][ziel].get("eins"))
                and self._takt_laeuft()):
            executor.vorgemerkt = {"index": ziel, "takt": self._takt_nr(), "seit": jetzt}
            return
        if executor.go(jetzt, schritt):
            self.nach_oben(executor, jetzt, umschalten=False)

    def _takt_laeuft(self) -> bool:
        """Lohnt das Warten auf die Eins? Bei Ansage, Applaus, Stille oder wenn die Band aufgehört hat: nein, Go sofort.
        Ohne Ton-Eingang zählt die Effekt-Uhr weiter (Tap, MIDI-Clock, letztes Tempo): dann wird gewartet."""
        midi = getattr(self.show, "midi", None)
        if midi is not None and midi.clock_bpm():
            return True
        audio = getattr(self.show, "audio", None)
        werte = audio.aktuell() if audio is not None else None
        return werte is None or not (werte.leise or werte.rede or werte.rede_sicher or werte.applaus or werte.stopp)

    def _takt_nr(self) -> int:
        """Der wievielte Takt der Effekt-Uhr (Vielfache von 4 Beats liegen auf der Eins)."""
        return int(self.effekte.musik_beats // 4) if self.effekte is not None else 0

    def _vorgemerkt_ausloesen(self, executor: Executor, jetzt: float) -> None:
        index = executor.vorgemerkt["index"]
        if executor.sequenz and 0 <= index < len(executor.sequenz["cues"]):
            executor.gehe_zu(index, jetzt)
            self.nach_oben(executor, jetzt, umschalten=False)
        executor.vorgemerkt = None

    def _vorgemerkte(self, jetzt: float) -> None:
        """Go auf die Eins: Ist ein neuer Takt angefangen, startet der Cue (spätestens nach EINS_MAX_S)."""
        wartende = [e for e in self.executoren if e.vorgemerkt is not None]
        if not wartende:
            return
        takt, musik = self._takt_nr(), self._takt_laeuft()     # Ansage fängt an: nicht länger warten
        for executor in wartende:
            v = executor.vorgemerkt
            if takt > v["takt"] or jetzt - v["seit"] >= EINS_MAX_S or not musik:
                self._vorgemerkt_ausloesen(executor, jetzt)

    def _fader_hoch(self, executor: Executor, nummer: int, jetzt: float) -> None:
        """Fader stand unten: Go würde unsichtbar starten. Wie ein Motorfader: hochfahren und Bescheid sagen."""
        if executor.fader <= FADER_NULL and executor.mischung in FADER_STARTET:
            executor.fader = 1.0
            self._speichern_ab = jetzt + 1.5
            self.hinweis(f"Fader {nummer} stand auf 0 und ist jetzt auf 100 %.", jetzt)

    def nach_oben(self, executor: Executor, jetzt: float, umschalten: bool = True) -> None:
        """Dieser Executor liegt jetzt oben (wie "zuletzt gedrückt" am Pult)."""
        if umschalten and executor.index < 0:
            executor.go(jetzt)
        self.zaehler += 1
        executor.reihenfolge = self.zaehler

    def aus(self, nummer: int, jetzt: float) -> None:
        executor = self.executor(nummer)
        if executor.art == "gruppe":
            executor.stumm = not executor.stumm          # Aus-Taste beim Gruppen-Master: dunkel und wieder an
        elif executor.art == "tempo":
            self.fader_setzen(nummer, 0.5, jetzt)        # Tempo wieder normal
        elif executor.art == "automatik":
            self.automatik_schalten(False, jetzt)
        else:
            executor.aus(jetzt)

    def fader_setzen(self, nummer: int, wert: float, jetzt: float) -> None:
        """Fader schieben. Bei Sequenzen wie am Pult: hoch startet, ganz runter schaltet aus."""
        executor = self.executor(nummer)
        alt, executor.fader = executor.fader, max(0.0, min(1.0, float(wert)))
        if executor.art == "sequenz" and executor.zeitcode is False and executor.mischung == "xfade":
            self._xfade_bewegt(executor, nummer, alt, jetzt)
        elif executor.art == "sequenz" and executor.zeitcode is False and executor.mischung in FADER_STARTET:
            if alt <= 0.0 < executor.fader and executor.index < 0:
                if executor.go(jetzt):
                    self.haupt = nummer - 1
                    self.nach_oben(executor, jetzt, umschalten=False)
            elif executor.fader <= 0.0 < alt and executor.index >= 0:
                executor.aus(jetzt)
        if executor.art == "tempo":
            self._tempo_anwenden()
        self._speichern_ab = jetzt + 1.5      # nicht bei jeder Bewegung auf die Platte schreiben

    def _xfade_bewegt(self, executor: Executor, nummer: int, alt: float, jetzt: float) -> None:
        """X-Fade: Fängt der Fader an zu fahren, startet der nächste Cue – und die Hand ist die Überblendung.
        Ist er am anderen Ende angekommen, steht der Cue. Die nächste Bewegung (zurück) holt den nächsten Cue."""
        if executor.fader == alt:
            return
        if executor.xfade_von is None:
            if not executor.go(jetzt):
                return
            executor.xfade_von = (alt, executor.fader > alt)
            self.haupt = nummer - 1
            self.nach_oben(executor, jetzt, umschalten=False)
        if executor.xfade_anteil() >= 1.0:
            executor.xfade_von, executor.sofort = None, True     # angekommen: dieser Cue steht ganz

    def flash(self, nummer: int, an: bool, jetzt: float) -> None:
        """Flash: solange gedrückt, steht der Fader ganz oben (bei Gruppen: Gruppe voll)."""
        executor = self.executor(nummer)
        if executor.art == "tempo":
            if an:
                self.speed_tap(executor.speed_nr, jetzt)
            return
        if executor.art is None:
            raise ValueError(f"Auf Fader {nummer} liegt nichts.")
        if not an:
            self._flash_loslassen(executor)
            return
        if executor.flash_seit is not None:
            return
        executor.flash_seit = jetzt
        if executor.art == "sequenz":
            if executor.index < 0 and executor.go(jetzt):
                executor.flash_startete, executor.sofort = True, True
            self.nach_oben(executor, jetzt, umschalten=False)

    def _flash_loslassen(self, executor: Executor) -> None:
        executor.flash_seit, executor.swop = None, False
        if executor.flash_startete:
            executor.flash_startete = False
            executor.sofort_aus()

    def grand_setzen(self, wert: float, jetzt: float) -> None:
        self.grand = max(0.0, min(1.0, float(wert)))
        self._speichern_ab = jetzt + 1.5

    def seite_setzen(self, seite: int) -> None:
        self.seite = max(1, min(SEITEN, int(seite)))

    def seite_benennen(self, seite: int, name: str) -> None:
        """Name einer Fader-Seite („Band“, „Chor“, „Rede“). Leer: wieder nur die Nummer."""
        if not isinstance(seite, int) or not 1 <= seite <= SEITEN:
            raise ValueError(f"Seite {seite} gibt es nicht (1 bis {SEITEN}).")
        self.seiten_namen[seite - 1] = " ".join(str(name or "").split())[:SEITENNAME_MAX]
        self.belegung_speichern()

    def _tempo_anwenden(self) -> None:
        """Speed-Master: Faktor = ½×/2×-Tasten mal Fader (wenn einer auf einem Executor liegt)."""
        musik_beats = self.effekte.musik_beats if self.effekte is not None else 0.0
        for nr in range(1, SPEED_ANZAHL + 1):
            fader = next((e for e in self.executoren if e.art == "tempo" and e.speed_nr == nr), None)
            sm = self.speed[nr]
            sm.faktor_setzen(sm.grund * (fader_faktor(fader.fader) if fader else 1.0), musik_beats)

    # --- Speed-Master ---------------------------------------------------------

    def speed_tap(self, nr: int, jetzt: float) -> Optional[float]:
        """Learn/Tap auf einem Speed-Master. Folgt er der Musik, ist es das Tippen im Takt wie bisher."""
        sm = self.speed[nr]
        if sm.quelle == "musik":
            sm.stopp = False
            return self.tap(jetzt)
        return sm.tap(jetzt, self.effekte.musik_beats if self.effekte is not None else 0.0)

    def speed_setzen(self, nr: int, bpm: Optional[float] = None, quelle: Optional[str] = None,
                     faktor: Optional[float] = None, stopp: Optional[bool] = None, name: Optional[str] = None) -> dict:
        """Speed 2 At 128 (bpm), an die Musik koppeln (quelle), ½×/2× (faktor), Stopp, Name."""
        sm = self.speed[nr]
        beats = self.effekte.musik_beats if self.effekte is not None else 0.0
        if quelle is not None:
            sm.quelle_setzen(quelle, beats)
        if bpm is not None:
            sm.bpm_setzen(bpm, beats)
        if faktor is not None:
            if not isinstance(faktor, (int, float)) or isinstance(faktor, bool) or not 1 / 16 <= faktor <= 16:
                raise ValueError("Der Faktor geht von 1/16 bis 16.")
            sm.grund = float(faktor)
        if stopp is not None:
            sm.stopp = bool(stopp)
        if name is not None:
            sm.name = " ".join(str(name).split())[:16]
        self._tempo_anwenden()
        self.belegung_speichern()
        return sm.info(self.musik_bpm, beats)

    def speed_info(self) -> list:
        return self.speed.info(self.musik_bpm, self.effekte.musik_beats if self.effekte is not None else 0.0)

    # --- Zuweisen, Speichern, Update, Label, Löschen (wie Assign/Store/Update am Pult) ---

    def zuweisen(self, nummer: int, art: Optional[str], ziel: Optional[str] = None, zusammen: bool = False) -> None:
        """Legt etwas auf einen Fader. art None macht ihn frei. zusammen: ein Oops-Schritt mit dem vorigen."""
        executor = self.executor(nummer)
        if executor is self.song_platz:
            raise ValueError("Der Song-Platz wird nur über Song-Start belegt.")
        sequenz = None
        if art == "sequenz":
            sequenz = self.sequenzen.lesen(str(ziel or ""))
            if sequenz is None:
                raise ValueError(f"Sequenz „{ziel}“ gibt es nicht.")
        elif art == "gruppe":
            if ziel not in self.show.patch.gruppen():
                raise ValueError(f"Gruppe „{ziel}“ gibt es nicht. Es gibt: {', '.join(self.show.patch.gruppen())}.")
        elif art == "tempo":
            ziel = 1 if ziel in (None, "") else ziel
            if str(ziel) not in {str(n) for n in range(1, SPEED_ANZAHL + 1)}:
                raise ValueError(f"Speed-Master {ziel} gibt es nicht (1 bis {SPEED_ANZAHL}).")
        elif art not in ("automatik", None):
            raise ValueError(f"Unbekannte Fader-Art {art!r}.")
        if executor is self.automatik_platz:
            raise ValueError("Der versteckte Automatik-Platz wird nicht belegt. Lege die Automatik auf einen Fader.")
        self.merke_belegung(zusammen=zusammen)
        automatik_vorher = self.automatik_executor()
        automatik_stand = (automatik_vorher.fader, automatik_vorher.flash_seit)
        if art == "sequenz":
            frei = executor.art != "sequenz"
            executor.belegen(sequenz)
            if frei or sequenz.get("zeitcode"):
                executor.mischung = self.mischung_fuer(sequenz)
            if executor.fader <= FADER_NULL:
                executor.fader = 1.0           # sonst zeigt Go auf diesem Fader nichts (Fehler bis 2.4.2)
        elif art == "gruppe":
            executor.belegen_gruppe(ziel)
        elif art == "tempo":
            nr = int(ziel)
            for andere in self.executoren:          # pro Speed-Master gibt es einen Fader
                if andere.art == "tempo" and andere.speed_nr == nr:
                    andere.belegen(None)
            executor.belegen_tempo(nr)
        elif art == "automatik":
            for andere in self.executoren:          # es gibt nur einen Automatik-Fader
                if andere.art == "automatik":
                    andere.belegen(None)
            executor.belegen_automatik()
        else:
            executor.belegen(None)
        automatik = self.automatik_executor()
        if automatik is not automatik_vorher:          # Fader-Stand wandert mit: kein Sprung im Licht
            automatik.fader, automatik.flash_seit = automatik_stand
        self._tempo_anwenden()
        self.belegung_speichern()

    def hinweis(self, text: str, jetzt: Optional[float] = None) -> None:
        self.hinweise.append((time.monotonic() if jetzt is None else jetzt, text))

    def aktuelle_hinweise(self, jetzt: Optional[float] = None, dauer_s: float = 6.0) -> list:
        jetzt = time.monotonic() if jetzt is None else jetzt
        return [text for zeit, text in self.hinweise if jetzt - zeit < dauer_s]

    def tasten_fuer(self, executor: Executor) -> dict:
        """Was die drei Tasten eines Executors gerade machen (eigene Belegung oder Standard).

        Standard wie beim spontanen Fahren am grandMA: oben An/Aus (bei mehreren Cues: Go+), Mitte Flash,
        unten Aus. Gruppen-Master: An/Aus, Flash, Aus. Tempo: Tippen (Go), Tippen, Normal (Aus)."""
        standard = {"oben": "toggle", "mitte": "flash", "unten": "aus"}
        if executor.art == "sequenz" and executor.sequenz and len(executor.sequenz["cues"]) > 1:
            standard["oben"] = "go"
        if executor.art == "tempo":
            standard = {"oben": "go", "mitte": "flash", "unten": "aus"}
        return {**standard, **(executor.tasten or {})}

    def tasten_setzen(self, nummer: int, tasten: Optional[dict]) -> None:
        executor = self.executor(nummer)
        if executor.art is None:
            raise ValueError(f"Auf Fader {nummer} liegt nichts.")
        self.merke_belegung()
        executor.tasten = tasten_pruefen(tasten) if tasten else None
        self.belegung_speichern()

    def farbe_setzen(self, nummer: int, farbe: Optional[str]) -> None:
        executor = self.executor(nummer)
        if executor.art is None:
            raise ValueError(f"Auf Fader {nummer} liegt nichts.")
        if farbe and farbe not in EXECUTOR_FARBEN:
            raise ValueError("Diese Farbe gibt es für Executoren nicht.")
        self.merke_belegung()
        executor.farbe = farbe or None
        self.belegung_speichern()

    def einstellungen_setzen(self, nummer: int, mischung: Optional[str] = None,
                             aus_zeit_s: Optional[float] = None, go_auf_eins: Optional[bool] = None) -> None:
        """Fader-Funktion (Master, Überblenden, X-Fade, Rate), Aus-Zeit und „Go auf die Eins“ einer Sequenz."""
        executor = self.executor(nummer)
        if executor.art != "sequenz":
            raise ValueError(f"Auf Fader {nummer} liegt keine Sequenz.")
        if mischung is not None and mischung not in MISCHUNGEN:
            raise ValueError(f"Unbekannte Fader-Funktion {mischung!r}.")
        if aus_zeit_s is not None:
            if not isinstance(aus_zeit_s, (int, float)) or not 0 <= aus_zeit_s <= AUS_ZEIT_MAX_S:
                raise ValueError(f"Die Aus-Zeit muss zwischen 0 und {AUS_ZEIT_MAX_S:g} s liegen.")
        self.merke_belegung()
        if mischung is not None and mischung != executor.mischung:
            vorher, executor.mischung, executor.xfade_von = executor.mischung, mischung, None
            if mischung == "rate":
                executor.fader = 0.5                     # Rate-Fader: Mitte ist normal schnell
            elif mischung in FADER_STARTET and vorher not in FADER_STARTET and executor.index >= 0:
                executor.fader = 1.0                     # regelt wieder die Helligkeit: nicht plötzlich halb dunkel
        if aus_zeit_s is not None:
            executor.aus_zeit_s = round(float(aus_zeit_s), 2)
        if go_auf_eins is not None:
            executor.go_auf_eins = bool(go_auf_eins)
            if not executor.go_auf_eins:
                executor.vorgemerkt = None
        self.belegung_speichern()

    def taste(self, nummer: int, taste: str, jetzt: float, an: bool = True, erwartet: Optional[bool] = None) -> None:
        """Eine Executor-Taste wie am Pult. toggle: an, wenn aus, sonst aus. `erwartet` (für Netz-Geräte):
        So soll es danach sein. Stimmt das schon (Druck kam doppelt an), passiert nichts."""
        if taste not in TASTEN_ARTEN:
            raise ValueError(f"Unbekannte Taste {taste!r}.")
        executor = self.executor(nummer)
        if taste == "flash":
            self.flash(nummer, an, jetzt)
        elif taste == "go":
            self.go(nummer, jetzt, 1)
        elif taste == "zurueck":
            self.go(nummer, jetzt, -1)
        elif taste == "aus":
            self.aus(nummer, jetzt)                # zweimal Aus schadet nie
        elif taste == "temp":
            self.temp(nummer, an, jetzt)
        elif taste == "pause":
            if an:
                self.pause(nummer, jetzt)
        elif taste == "anfang":
            if an and executor.art == "sequenz" and executor.sequenz and executor.sequenz["cues"]:
                self.goto(nummer, 0, jetzt)
        elif taste == "swop":
            self.swop(nummer, an, jetzt)
        elif taste == "select":
            if an:
                self.executor_waehlen(nummer)
        elif taste == "learn":
            if an:
                self.learn(nummer, jetzt)
        elif taste == "rate1":
            if an:
                self.rate_setzen(nummer, 1.0, jetzt)
        elif taste == "toggle":
            if executor.art == "gruppe":
                laeuft = not executor.stumm
            elif executor.art == "automatik":
                laeuft = executor.fader > FADER_NULL
            else:
                laeuft = executor.index >= 0
            if erwartet is not None and erwartet == laeuft:
                return
            if executor.art == "gruppe":
                executor.stumm = laeuft
            elif executor.art == "automatik":
                self.automatik_schalten(not laeuft, jetzt)
            elif executor.art == "tempo":
                self.speed_tap(executor.speed_nr, jetzt)
            elif laeuft:
                self.aus(nummer, jetzt)
            else:
                self.go(nummer, jetzt, 1)

    def swop(self, nummer: int, an: bool, jetzt: float) -> None:
        """Swop: solange gedrückt, steht dieser Fader voll (wie Flash) – alle anderen Fader und die Automatik
        geben keine Helligkeit. Farbe und Position der anderen bleiben, wie sie sind."""
        executor = self.executor(nummer)
        if executor.art == "tempo":
            self.flash(nummer, an, jetzt)                # beim Speed-Master: Tippen
            return
        if not an:
            if executor.swop:
                self._flash_loslassen(executor)
            return
        self.flash(nummer, True, jetzt)
        executor.swop = True

    def executor_waehlen(self, nummer: int) -> list:
        """Select-Taste: Dieser Executor wird der Haupt-Executor (Leertaste), und seine Geräte sind gewählt –
        alles, was die Sequenz bis zum laufenden Cue (sonst Cue 1) benutzt. Beim Gruppen-Master: die Gruppe."""
        executor = self.executor(nummer)
        if executor.art == "gruppe":
            geraete = [g["id"] for g in self.show.patch.in_gruppe(executor.gruppe)]
        elif executor.art == "sequenz" and executor.sequenz and executor.sequenz["cues"]:
            stand, effekte, _ = executor.tracking(*self._welt(), presets=self.preset_werte,
                                                 bis=max(executor.index, 0))
            benutzt = set(stand)
            for effekt in effekte:
                ziel = effekt.get("ziel") or {}
                if ziel.get("gruppe"):
                    benutzt |= {g["id"] for g in self.show.patch.in_gruppe(ziel["gruppe"])}
                benutzt |= set(ziel.get("geraete") or [])
            geraete = [g["id"] for g in self.show.patch.geraete if g["id"] in benutzt]
        else:
            raise ValueError("Select wählt die Geräte einer Sequenz oder eines Gruppen-Masters.")
        if executor in self.executoren:
            self.haupt = nummer - 1
        if not geraete:
            raise ValueError(f"Auf Fader {nummer} sind keine Geräte.")
        self.waehlen(geraete)
        return self.auswahl

    def learn(self, nummer: int, jetzt: float) -> Optional[float]:
        """Learn: im Takt tippen. Speed-Master: BPM. Sequenz, die von selbst weiterläuft: Rate so, dass jeder
        Schritt einen Tipp lang dauert. Gibt die neue Rate (oder BPM) zurück, sobald zwei Tipps da sind."""
        executor = self.executor(nummer)
        if executor.art == "tempo":
            return self.speed_tap(executor.speed_nr, jetzt)
        if executor.art != "sequenz" or not executor.sequenz:
            raise ValueError("Learn geht bei Sequenzen und Speed-Mastern.")
        schritt = schrittzeit(executor.sequenz)
        if not schritt:
            raise ValueError("Learn braucht eine Sequenz, die von selbst weiterläuft (Cues mit Folgen oder Zeit). "
                             "Für Phaser: Learn am Speed-Master.")
        tipps = executor.learn_tipps
        if tipps and jetzt - tipps[-1] > LEARN_PAUSE_S:
            tipps = []
        executor.learn_tipps = tipps = (tipps + [jetzt])[-8:]
        if len(tipps) < 2:
            return None
        abstand = (tipps[-1] - tipps[0]) / (len(tipps) - 1)
        if abstand <= 0:
            return None
        executor.rate = max(RATE_MIN, min(RATE_MAX, schritt / abstand))
        self._speichern_ab = jetzt + 1.5
        return executor.rate

    def rate_setzen(self, nummer: int, rate: float, jetzt: float) -> None:
        """Rate eines Sequenz-Executors (1 = normal, 2 = alle Zeiten halb so lang). Rate 1 stellt auch einen
        Rate-Fader in die Mitte. Beim Speed-Master: Tempo wieder normal."""
        executor = self.executor(nummer)
        if executor.art == "tempo":
            self.fader_setzen(nummer, 0.5, jetzt)
            return
        if executor.art != "sequenz":
            raise ValueError(f"Auf Fader {nummer} liegt keine Sequenz.")
        if not isinstance(rate, (int, float)) or isinstance(rate, bool) or not RATE_MIN <= rate <= RATE_MAX:
            raise ValueError("Die Rate geht von 1/16 bis 16.")
        executor.rate, executor.learn_tipps = float(rate), []
        if rate == 1.0 and executor.mischung == "rate":
            executor.fader = 0.5
        self._speichern_ab = jetzt + 1.5

    def temp(self, nummer: int, an: bool, jetzt: float) -> None:
        """Temp: solange gedrückt an, mit seinem Fader (Flash geht auf 100 %). Loslassen schaltet nur aus, was
        Temp eingeschaltet hat – ein Fader, der schon lief, läuft weiter."""
        executor = self.executor(nummer)
        if executor.art is None:
            raise ValueError(f"Auf Fader {nummer} liegt nichts.")
        if executor.art == "tempo":
            if an:
                self.speed_tap(executor.speed_nr, jetzt)
            return
        if not an:
            if executor.temp_seit is not None:
                executor.temp_seit = None
                if executor.art == "gruppe":
                    executor.stumm = True
                elif executor.art == "automatik":
                    self.automatik_schalten(False, jetzt)
                else:
                    self.aus(nummer, jetzt)
            return
        if executor.art == "gruppe":
            if executor.stumm:
                executor.stumm, executor.temp_seit = False, jetzt
        elif executor.art == "automatik":
            if executor.fader <= FADER_NULL:
                self.automatik_schalten(True, jetzt)
                executor.temp_seit = jetzt
        elif executor.index < 0:
            if executor.sequenz is None or not executor.sequenz["cues"]:
                raise ValueError(f"Auf Fader {nummer} liegt nichts.")
            self._fader_hoch(executor, nummer, jetzt)
            executor.gehe_zu(0, jetzt)            # sofort, auch wenn der Fader sonst auf die Eins wartet
            self.nach_oben(executor, jetzt, umschalten=False)
            executor.temp_seit = jetzt

    def pause(self, nummer: int, jetzt: float) -> bool:
        """Pause-Taste: Überblendung anhalten oder weiterlaufen lassen. Gibt zurück, ob er jetzt pausiert."""
        executor = self.executor(nummer)
        if executor.zeitcode:
            raise ValueError("Dieser Fader läuft nach der Zeit im Song. Pause geht hier nicht.")
        return executor.pause(jetzt)

    def label_setzen(self, nummer: int, text: str) -> None:
        executor = self.executor(nummer)
        if executor.art is None:
            raise ValueError(f"Auf Fader {nummer} liegt nichts.")
        self.merke_belegung()
        executor.label = str(text).strip()[:24] or None
        self.belegung_speichern()

    def neuer_sequenzname(self, basis: str = "Sequenz") -> str:
        namen = set(self.sequenzen.namen())
        nummer = 1
        while f"{basis} {nummer}" in namen:
            nummer += 1
        return f"{basis} {nummer}"

    def speichern_auf(self, nummer: int, cue_name: Optional[str] = None, zeit_s: float = 2.0,
                      leeren: Optional[bool] = None) -> dict:
        """Store auf einen Fader: Programmer als neuer Cue hinten dran. Leerer Fader bekommt eine neue Sequenz."""
        return self.speichern({"fader": nummer}, name=cue_name, zeit_s=zeit_s, leeren=leeren)["sequenz"]

    def speichern(self, ziel: dict, art: Optional[str] = None, nr=None, name: Optional[str] = None,
                  zeit_s: Optional[float] = None, leeren: Optional[bool] = None) -> dict:
        """Store wie am Pult. ziel: {"fader": n} oder {"sequenz": Name}. Ohne nr kommt der Cue hinten dran.

        Gibt es Cue nr schon, braucht es art (sonst CueExistiert): ueberschreiben, zusammenfuehren (Programmer
        in den Cue einarbeiten) oder einfuegen (neuer Cue direkt davor, zum Beispiel 2.5 vor 3).
        Danach wird der Programmer geleert, wenn leeren (oder die Einstellung store_leeren) es sagt – im selben
        Oops-Schritt. Gibt {"sequenz", "nr", "index", "cue"} zurück."""
        if self.programmer.ist_leer():
            raise ValueError("Der Programmer ist leer: erst Geräte wählen und Werte setzen.")
        if art is not None and art not in STORE_ARTEN:
            raise ValueError(f"Unbekannte Store-Art {art!r}.")
        executor = None
        if "fader" in ziel:
            nummer = int(ziel["fader"])
            executor = self.executor(nummer)
            if executor.art in ("gruppe", "tempo", "automatik"):
                raise ValueError(f"Auf Fader {nummer} liegt ein {EXECUTOR_ARTEN[executor.art]}-Fader. "
                                 "Erst löschen (Delete).")
            if executor is self.song_platz:
                raise ValueError("Auf den Song-Platz wird nichts gespeichert.")
            sequenz_name = executor.sequenz["name"] if executor.sequenz else self.neuer_sequenzname()
        else:
            sequenz_name = str(ziel.get("sequenz") or "").strip()
            if not sequenz_name:
                raise ValueError("In welche Sequenz?")
        vorhanden = self.sequenzen.lesen(sequenz_name) or {"name": sequenz_name, "cues": []}
        cues = vorhanden["cues"]
        zeit = 2.0 if zeit_s is None else max(0.0, min(600.0, float(zeit_s)))
        if nr is not None and not ist_nr(nr):
            raise ValueError("Die Cue-Nummer muss eine Zahl über 0 sein (zum Beispiel 2 oder 2.5).")
        stelle = index_von_nr(vorhanden, nr) if nr is not None else None
        if stelle is not None and art is None:
            raise CueExistiert(sequenz_name, nr_wert(nr))
        if stelle is not None and art == "zusammenfuehren":
            sequenz = copy.deepcopy(vorhanden)
            self._einarbeiten(sequenz, stelle)
            if name:
                sequenz["cues"][stelle]["name"] = str(name).strip()[:60]
            self.sequenz_speichern(sequenz)
            ziel_nr = sequenz["cues"][stelle]["nr"]
        elif stelle is not None and art == "ueberschreiben":
            alt = cues[stelle]
            sequenz = self.cue_speichern(sequenz_name, name or alt["name"], zeit if zeit_s is not None
                                         else alt.get("zeit_s", 2.0), alt.get("folgen_s"), nummer=stelle + 1)
            ziel_nr = alt["nr"]
        else:
            if stelle is not None:                   # einfuegen: neue Nummer direkt vor dem vorhandenen Cue
                ziel_nr = nr_dazwischen(cues[stelle - 1]["nr"] if stelle > 0 else None, cues[stelle]["nr"])
                if ziel_nr is None:
                    raise ValueError(f"Vor Cue {nr_text(nr)} ist keine Nummer mehr frei.")
            else:
                ziel_nr = nr_wert(nr) if nr is not None else naechste_nr(cues)
            sequenz = self.cue_speichern(sequenz_name, name or f"Cue {nr_text(ziel_nr)}", zeit, None, nr=ziel_nr)
        if executor is not None and executor.sequenz is None:
            self.merke_belegung(zusammen=True)
            frei = executor.art != "sequenz"
            executor.belegen(sequenz)
            if frei:
                executor.mischung = self.mischung_fuer(sequenz)
            if executor.fader <= FADER_NULL:
                executor.fader = 1.0
            self.belegung_speichern()
        if self.einstellungen["store_leeren"] if leeren is None else leeren:
            self.clear(zusammen=True)
        index = index_von_nr(sequenz, ziel_nr)
        return {"sequenz": sequenz, "nr": ziel_nr, "index": index, "cue": sequenz["cues"][index]}

    def aktualisieren(self, nummer: int) -> dict:
        """Update: Programmer in den gerade laufenden Cue dieses Faders einarbeiten."""
        executor = self.executor(nummer)
        if executor.sequenz is None or executor.index < 0:
            raise ValueError("Update geht nur auf einen laufenden Cue: erst Go drücken.")
        if self.programmer.ist_leer():
            raise ValueError("Der Programmer ist leer: erst Werte setzen, dann Update.")
        sequenz = copy.deepcopy(self.sequenzen.lesen(executor.sequenz["name"]) or executor.sequenz)
        self._einarbeiten(sequenz, executor.index)
        self.sequenz_speichern(sequenz)
        return sequenz

    def _einarbeiten(self, sequenz: dict, index: int) -> None:
        """Programmer in Cue `index` einarbeiten: neue Werte ersetzen gleiche, der Rest bleibt (Merge)."""
        cue = sequenz["cues"][index]
        neu = self.programmer.als_cue(cue["name"], features=self.filter_features())
        self._filter_leer(neu)
        werte = [dict(w) for w in cue.get("werte", [])]
        for wert in neu["werte"]:
            vorhanden = next((w for w in werte if w.get("geraet") == wert["geraet"]), None)
            if vorhanden is None:
                werte.append(dict(wert))
                continue
            if any(k in wert for k in ("position", "punkt", "pan", "tilt")):
                for alt in ("position", "punkt", "pan", "tilt"):
                    vorhanden.pop(alt, None)
            vorhanden.update(wert)
        cue["werte"] = werte
        if neu.get("effekte"):
            laufen = effekte_bis(sequenz["cues"][: index + 1])
            cue["effekte"] = effekte_zusammenfuehren(laufen, neu["effekte"], self.pools.nach_nr("phaser"))

    def _sequenz_mit_cue(self, name: str, nummer: int) -> dict:
        sequenz = self.sequenzen.lesen(name)
        if sequenz is None:
            raise ValueError(f"Sequenz „{name}“ gibt es nicht.")
        if not 1 <= nummer <= len(sequenz["cues"]):
            raise ValueError(f"Cue {nummer} gibt es in „{name}“ nicht.")
        return copy.deepcopy(sequenz)

    def cue_aendern(self, name: str, nummer: int, felder: dict, zusammen: bool = False) -> dict:
        """Name, Überblendzeit und Folgen-Zeit eines Cues ändern (wie im Sequence Sheet).
        zusammen: gehört zum Oops-Schritt davor (zum Beispiel Store … Delay 1)."""
        sequenz = self._sequenz_mit_cue(name, nummer)
        cue = sequenz["cues"][nummer - 1]
        if "name" in felder:
            cue["name"] = str(felder["name"]).strip()[:60] or cue["name"]
        if "zeit_s" in felder:
            cue["zeit_s"] = max(0.0, min(600.0, float(felder["zeit_s"])))
        if "folgen_s" in felder:
            wert = felder["folgen_s"]
            cue["folgen_s"] = None if wert in (None, "") else max(0.0, min(600.0, float(wert)))
        for feld in ("verzoegerung_s", "warten_s"):
            if feld in felder:
                wert = felder[feld]
                if wert in (None, "", 0):
                    cue.pop(feld, None)
                else:
                    cue[feld] = round(max(0.0, min(600.0, float(wert))), 2)
        if "eins" in felder:
            if felder["eins"]:
                cue["eins"] = True
            else:
                cue.pop("eins", None)
        if "zeiten" in felder:                           # Zeit je Feature; None nimmt sie wieder weg
            if not isinstance(felder["zeiten"], dict):
                raise ValueError("zeiten ist eine Zuordnung Feature → {zeit_s, verzoegerung_s}.")
            zeiten = dict(cue.get("zeiten") or {})
            for feature, zeit in felder["zeiten"].items():
                if zeit in (None, {}):
                    zeiten.pop(feature, None)
                elif isinstance(zeit, dict):
                    zeiten[feature] = {k: round(float(v), 2) for k, v in zeit.items() if v not in (None, "")}
                    if not zeiten[feature]:
                        zeiten.pop(feature)
            fehler = pruefe_zeiten(zeiten)
            if fehler:
                raise ValueError(" ".join(fehler))
            if zeiten:
                cue["zeiten"] = zeiten
            else:
                cue.pop("zeiten", None)
        if "ausloeser" in felder:
            art = felder["ausloeser"] or "go"
            if art not in AUSLOESER:
                raise ValueError("Auslöser ist go, folgen oder zeit.")
            if art == "go":
                cue.pop("ausloeser", None)
                cue.pop("warten_s", None)
            else:
                cue["ausloeser"] = art
            davor = sequenz["cues"][nummer - 2] if nummer >= 2 else None
            if davor is not None:
                davor.pop("folgen_s", None)       # alter Auslöser am Cue davor: der neue ersetzt ihn
        self.sequenz_speichern(sequenz, zusammen=zusammen)
        return sequenz

    def cue_einzelzeiten(self, name: str, nummer: int, zeiten: dict, zusammen: bool = True) -> dict:
        """Eigene Zeiten je Gerät im Cue (wie „Fade 0 Thru 3“ am Pult): {Geräte-id: {"zeit_s": …,
        "verzoegerung_s": …}}. Werte für ganze Gruppen werden dafür in einzelne Geräte aufgeteilt."""
        sequenz = self._sequenz_mit_cue(name, nummer)
        cue = sequenz["cues"][nummer - 1]
        neu = []
        for wert in cue.get("werte", []):
            if "gruppe" in wert and any(g["id"] in zeiten for g in self.show.patch.in_gruppe(wert["gruppe"])):
                basis = {k: v for k, v in wert.items() if k != "gruppe"}
                neu += [{"geraet": g["id"], **basis} for g in self.show.patch.in_gruppe(wert["gruppe"])]
            else:
                neu.append(dict(wert))
        for wert in neu:
            for feld, zahl in (zeiten.get(wert.get("geraet")) or {}).items():
                wert[feld] = round(float(zahl), 2)
        cue["werte"] = neu
        self.sequenz_speichern(sequenz, zusammen=zusammen)
        return sequenz

    def sequenz_mib(self, name: str, an: bool) -> dict:
        """MIB (Move in Black): Ein dunkles Gerät fährt schon vor seinem nächsten Auftritt dorthin."""
        sequenz = self.sequenzen.lesen(name)
        if sequenz is None:
            raise ValueError(f"Sequenz „{name}“ gibt es nicht.")
        if an:
            sequenz["mib"] = True
        else:
            sequenz.pop("mib", None)
        self.sequenz_speichern(sequenz)
        return sequenz

    def cue_loeschen(self, name: str, nummer: int) -> dict:
        sequenz = self._sequenz_mit_cue(name, nummer)
        if sequenz.get("zeitcode"):
            raise ValueError("Diese Sequenz gehört zu einem Song. Cues dort nicht löschen, sondern in der Probe „Show neu bauen“.")
        del sequenz["cues"][nummer - 1]
        if not sequenz["cues"]:
            raise ValueError("Der letzte Cue bleibt. Ganze Sequenz löschen geht im Sequenzen-Pool.")
        self.sequenz_speichern(sequenz)
        return sequenz

    def cue_verschieben(self, name: str, nummer: int, richtung: int) -> dict:
        sequenz = self._sequenz_mit_cue(name, nummer)
        ziel = nummer - 1 + (1 if richtung > 0 else -1)
        if not 0 <= ziel < len(sequenz["cues"]):
            return sequenz
        cues = sequenz["cues"]
        cues[nummer - 1], cues[ziel] = cues[ziel], cues[nummer - 1]
        cues[nummer - 1]["nr"], cues[ziel]["nr"] = cues[ziel].get("nr"), cues[nummer - 1].get("nr")
        self.sequenz_speichern(sequenz)
        return sequenz

    def cue_kopieren(self, name: str, von_nr, nach_nr, ueberschreiben: bool = False) -> dict:
        """Copy Cue 3 At 5: Kopie des Cues unter einer neuen Nummer (gibt es die schon: nur mit ueberschreiben)."""
        sequenz = copy.deepcopy(self._sequenz_lesen(name))
        von = self._stelle(sequenz, von_nr)
        if sequenz.get("zeitcode"):
            raise ValueError("Diese Sequenz gehört zu einem Song: Dort keine Cues kopieren.")
        kopie = copy.deepcopy(sequenz["cues"][von])
        self._cue_ablegen(sequenz, kopie, nach_nr, ueberschreiben)
        self.sequenz_speichern(sequenz)
        return sequenz

    def cue_bewegen(self, name: str, von_nr, nach_nr) -> dict:
        """Move Cue 2 At 7: Der Cue bekommt eine neue Nummer und rutscht an ihre Stelle."""
        sequenz = copy.deepcopy(self._sequenz_lesen(name))
        von = self._stelle(sequenz, von_nr)
        if sequenz.get("zeitcode"):
            raise ValueError("Diese Sequenz gehört zu einem Song: Dort keine Cues verschieben.")
        cue = sequenz["cues"].pop(von)
        self._cue_ablegen(sequenz, cue, nach_nr, False)
        self.sequenz_speichern(sequenz)
        return sequenz

    def _sequenz_lesen(self, name: str) -> dict:
        sequenz = self.sequenzen.lesen(name)
        if sequenz is None:
            raise ValueError(f"Sequenz „{name}“ gibt es nicht.")
        return sequenz

    @staticmethod
    def _stelle(sequenz: dict, nr) -> int:
        stelle = index_von_nr(sequenz, nr)
        if stelle is None:
            raise ValueError(f"Cue {nr_text(nr) if ist_nr(nr) else nr} gibt es in „{sequenz['name']}“ nicht.")
        return stelle

    @staticmethod
    def _cue_ablegen(sequenz: dict, cue: dict, nr, ueberschreiben: bool) -> None:
        if not ist_nr(nr):
            raise ValueError("Die Cue-Nummer muss eine Zahl über 0 sein (zum Beispiel 2 oder 2.5).")
        cue["nr"] = nr_wert(nr)
        stelle = index_von_nr(sequenz, nr)
        if stelle is not None:
            if not ueberschreiben:
                raise CueExistiert(sequenz["name"], cue["nr"])
            sequenz["cues"][stelle] = cue
            return
        sequenz["cues"].insert(sum(1 for c in sequenz["cues"] if c["nr"] < cue["nr"]), cue)

    def sequenz_loeschen(self, name: str) -> None:
        if self.sequenzen.lesen(name) is None:
            raise ValueError(f"Sequenz „{name}“ gibt es nicht.")
        self.merke_sequenz(name)
        self.merke_belegung(zusammen=True)
        for executor in self.executoren:
            if executor.sequenz and executor.sequenz["name"] == name:
                executor.belegen(None)
        self.sequenzen.loeschen(name)
        self.belegung_speichern()

    # --- Oops: Rückgängig -------------------------------------------------------

    def _merken(self, eintrag: tuple, zusammen: bool) -> None:
        self._gleitend = None                  # ein anderer Schritt beendet den Dreh am Encoder
        if zusammen and self.oops:
            self.oops[-1].append(eintrag)
        else:
            self.oops.append(OopsSchritt([eintrag]))
        del self.oops[:-50]

    def merke_sequenz(self, name: str, zusammen: bool = False) -> None:
        self._merken(("sequenz", name, copy.deepcopy(self.sequenzen.lesen(name))), zusammen)

    def merke_programmer_gleitend(self, jetzt: float) -> None:
        """Drehregler: Bewegungen kurz hintereinander sind ein Oops-Schritt (ein Dreh = ein Schritt)."""
        weiter = self._gleitend is not None and jetzt - self._gleitend < DREH_S
        self.merke_programmer(zusammen=weiter)
        self._gleitend = jetzt

    def merke_belegung(self, zusammen: bool = False) -> None:
        self._merken(("belegung", [e.eintrag() for e in self.executoren], self.grand), zusammen)

    # --- Eigene Presets ---------------------------------------------------------

    def preset_werte_aus_programmer(self, art: str) -> dict:
        """Die Werte dieses Features im Programmer, für die Geräte, die dran sind."""
        if art not in PRESET_ARTEN:
            raise ValueError("Presets gibt es für Dimmer, Position, Farbe, Gobo und Strahl.")
        if not self.auswahl:
            raise ValueError("Zuerst Geräte wählen und ihnen im Programmer Werte geben.")
        features = self.filter_features()
        if features is not None and art not in features:
            raise ValueError(f"Der Filter „{self.filter_info()['name']}“ lässt {PRESET_NAMEN[art]} nicht durch.")
        werte = {}
        for geraet_id in self.ziel_geraete():
            eintrag = {k: v for k, v in self.programmer.werte.get(geraet_id, {}).items() if k in PRESET_ARTEN[art]}
            if eintrag:
                werte[geraet_id] = eintrag
        if not werte:
            raise ValueError(f"Im Programmer steht für die gewählten Geräte noch keine {PRESET_NAMEN[art]}.")
        return werte

    def preset_finden(self, art: str, nr: int) -> Optional[dict]:
        return next((p for p in self.presets if p["art"] == art and p["nr"] == nr), None)

    def preset_werte(self, art: str, nr: int, geraet_id: str) -> Optional[dict]:
        """Für Cues und Programmer: was Preset art.nr jetzt für dieses Gerät sagt (None: gibt es nicht mehr)."""
        preset = self.preset_finden(art, nr)
        return pr.werte_fuer(preset, geraet_id) if preset else None

    def preset_speichern(self, name: str, art: str, nr: Optional[int] = None) -> dict:
        """Store Preset: die Werte dieses Features aus dem Programmer (für jedes Gerät, das dran ist).
        Ohne Nummer: gleicher Name ersetzt, sonst der nächste freie Platz. Mit Nummer: dieser Platz (überschreibt).
        Danach zeigen die Werte im Programmer auf das Preset (wie am Pult)."""
        name = str(name or "").strip()
        if nr is not None and not (isinstance(nr, int) and 1 <= nr <= pr.MAX_NR):
            raise ValueError(f"Preset-Nummern gehen von 1 bis {pr.MAX_NR}.")
        werte = self.preset_werte_aus_programmer(art)
        alt = self.preset_finden(art, nr) if nr is not None else next(
            (p for p in self.presets if p["art"] == art and p["name"] == name), None) if name else None
        if nr is None:
            nr = alt["nr"] if alt else pr.naechste_nr(self.presets, art)
        if not name:
            name = alt["name"] if alt else f"{PRESET_NAMEN[art].split(' ')[0]} {nr}"
        preset = {"name": name, "art": art, "nr": nr, "werte": werte}
        self.merke_programmer()
        self.presets = [p for p in self.presets if p is not alt] + [preset]
        self.presets.sort(key=lambda p: (pr.FEATURE_NR[p["art"]], p["nr"]))
        self._presets_speichern()
        for geraet_id in werte:
            self.programmer.setzen([geraet_id], {"presets": {art: nr}})
        return preset

    def preset_eintragen(self, name: str, art: str, werte: dict, nr: Optional[int] = None) -> dict:
        """Ein Preset mit fertigen Werten (ohne Programmer), z. B. bei der Umstellung auf 4.0. Ohne Nummer: der
        nächste freie Platz im Pool des Features. Ein belegter Platz wird nicht überschrieben."""
        if art not in PRESET_ARTEN:
            raise ValueError(f"Preset-Feature {art!r} gibt es nicht.")
        if not isinstance(werte, dict) or not werte:
            raise ValueError("Ein Preset braucht Werte für mindestens ein Gerät.")
        nr = pr.naechste_nr(self.presets, art) if nr is None else nr
        if not (isinstance(nr, int) and 1 <= nr <= pr.MAX_NR):
            raise ValueError(f"Preset-Nummern gehen von 1 bis {pr.MAX_NR}.")
        if self.preset_finden(art, nr) is not None:
            raise ValueError(f"Preset {pr.kennung(art, nr)} ist schon belegt.")
        preset = {"name": str(name).strip() or f"{PRESET_NAMEN[art].split(' ')[0]} {nr}", "art": art, "nr": nr,
                  "werte": copy.deepcopy(werte)}
        self.presets.append(preset)
        self.presets.sort(key=lambda p: (pr.FEATURE_NR[p["art"]], p["nr"]))
        self._presets_speichern()
        return preset

    def preset_update(self, art: str, nr: int) -> dict:
        """Update Preset: die Werte aus dem Programmer kommen dazu (andere Geräte im Preset bleiben).
        Alle Cues, die das Preset benutzen, sehen danach so aus."""
        preset = self.preset_finden(art, nr)
        if preset is None:
            raise ValueError(f"Preset {pr.kennung(art, nr)} gibt es nicht.")
        werte = self.preset_werte_aus_programmer(art)
        self.merke_programmer()
        preset["werte"] = {**preset["werte"], **werte}
        self._presets_speichern()
        for geraet_id in werte:
            self.programmer.setzen([geraet_id], {"presets": {art: nr}})
        return preset

    def preset_anwenden(self, nummer: int) -> None:
        """Preset (Platz in der Liste) auf die Auswahl."""
        if not 0 <= nummer < len(self.presets):
            raise ValueError("Dieses Preset gibt es nicht.")
        self.preset_abrufen(self.presets[nummer]["art"], self.presets[nummer]["nr"])

    def preset_abrufen(self, art: str, nr: int) -> int:
        """Preset art.nr auf die Geräte, die dran sind: jedes bekommt seine Werte (oder die des ersten Geräts im
        Preset) und den Verweis. Gibt zurück, wie viele Geräte es bekamen."""
        preset = self.preset_finden(art, nr)
        if preset is None:
            raise ValueError(f"Preset {pr.kennung(art, nr)} gibt es nicht.")
        ziel = self.ziel_geraete()
        if not ziel:
            raise ValueError("Zuerst Geräte oder eine Gruppe wählen.")
        self.merke_programmer()
        for geraet_id in ziel:
            self.programmer.setzen([geraet_id], {**copy.deepcopy(pr.werte_fuer(preset, geraet_id)), "presets": {art: nr}})
        return len(ziel)

    def preset_benennen(self, art: str, nr: int, name: str) -> dict:
        preset = self.preset_finden(art, nr)
        if preset is None:
            raise ValueError(f"Preset {pr.kennung(art, nr)} gibt es nicht.")
        if not str(name or "").strip():
            raise ValueError("Welcher Name?")
        preset["name"] = str(name).strip()[:40]
        self._presets_speichern()
        return preset

    def preset_loeschen(self, nummer: int) -> None:
        """Preset weg. Cues, die es benutzen, behalten ihre Werte; im Programmer wird der Verweis zum harten Wert."""
        if not 0 <= nummer < len(self.presets):
            raise ValueError("Dieses Preset gibt es nicht.")
        preset = self.presets.pop(nummer)
        for eintrag in self.programmer.werte.values():
            verweise = eintrag.get("presets") or {}
            if verweise.get(preset["art"]) == preset["nr"]:
                del verweise[preset["art"]]
                if not verweise:
                    eintrag.pop("presets", None)
        self._presets_speichern()

    def preset_loeschen_nr(self, art: str, nr: int) -> None:
        preset = self.preset_finden(art, nr)
        if preset is None:
            raise ValueError(f"Preset {pr.kennung(art, nr)} gibt es nicht.")
        self.preset_loeschen(self.presets.index(preset))

    def _presets_speichern(self) -> None:
        daten.schreibe_json(self.presets_pfad, {"presets": self.presets})

    def merke_programmer(self, zusammen: bool = False) -> None:
        self._merken(("programmer", copy.deepcopy(self.programmer.werte), copy.deepcopy(self.programmer.effekte),
                      list(self.auswahl), dict(self.matricks)), zusammen)

    def merke_pool(self, art: str, zusammen: bool = False) -> None:
        self._merken(("pool", art, self.pools.liste(art)), zusammen)

    # --- Pools (Phaser, MAtricks, Macros, Worlds, Filter, Views) ------------------------------------

    def pool_speichern(self, art: str, nr=None, name: Optional[str] = None, inhalt: Optional[dict] = None,
                       effekt: Optional[int] = None) -> dict:
        """Store Phaser 3 / Store MAtricks 2 … Ohne Inhalt nimmt der Phaser-Pool den Effekt aus dem Programmer
        (den zuletzt dazugekommenen oder den mit der Nummer `effekt`), der MAtricks-Pool die MAtricks des
        Programmers."""
        if inhalt is None:
            if art == "phaser":
                if not self.programmer.effekte:
                    raise ValueError("Im Programmer läuft kein Effekt. Erst eine Form oder Schritte setzen, dann Store Phaser.")
                if effekt is not None and not 0 <= int(effekt) < len(self.programmer.effekte):
                    raise ValueError("Diesen Effekt gibt es im Programmer nicht.")
                if effekt is None and self.programmer.aufnahme() is not None:
                    effekt = self.programmer.aufnahme()                  # Store Step … dann Store Phaser
                quelle = self.programmer.effekte[-1 if effekt is None else int(effekt)]
                inhalt = {k: v for k, v in quelle.items() if k not in ("ziel", "aufnahme")}
                if "phaser" in inhalt:                          # Verweis: den Phaser selbst mit den Änderungen
                    vorlage = self.pools.lesen("phaser", inhalt["phaser"]) or {}
                    inhalt = {**{k: v for k, v in vorlage.items() if k not in ("nr", "name")},
                              **{k: v for k, v in inhalt.items() if k != "phaser"}}
            elif art == "matricks":
                if mx.leer(self.matricks):
                    raise ValueError("MAtricks ist leer: erst Blocks, Groups, Wings oder Interleave einstellen.")
                inhalt = dict(self.matricks)
            elif art == "world":
                if not self.auswahl:
                    raise ValueError("Zuerst Geräte wählen: Die Auswahl wird die World.")
                inhalt = {"geraete": list(self.auswahl)}
            elif art == "macro":
                raise ValueError("Macros nimmt man auf: Record Macro 3, dann die Befehle, dann Record Off. "
                                 "Oder Zeilen im Fenster „Macro Editor“ eintragen.")
            elif art == "timecode":
                if nr not in (None, "") and self.pools.lesen("timecode", nr) is not None:
                    raise ValueError(f"Timecode {nr} gibt es schon. Ändern im Fenster „Timecode“, "
                                     f"dazu aufnehmen mit Record Timecode {nr}.")
                inhalt = {"dauer_s": tc.STANDARD_DAUER_S, "ereignisse": []}
            elif art == "filter":
                da = {pr.FEATURE_VON[k] for werte in self.programmer.werte.values() for k in werte if k in pr.FEATURE_VON}
                da |= {pr.PHASER_FEATURE.get(f, f) for e in self.programmer.effekte
                       for f in effekt_sorten(e, self.pools.nach_nr("phaser"))}
                features = [f for f in PRESET_ARTEN if f in da]
                if not features:
                    raise ValueError("Im Programmer steht nichts: erst Werte setzen (zum Beispiel Pan), dann Store Filter. "
                                     "Oder im Filter-Pool die Features anklicken.")
                inhalt = {"features": features}
            else:
                raise ValueError(f"Was soll in den {POOL_ARTEN.get(art, art)}-Pool?")
        self.merke_pool(art)
        gespeichert = self.pools.speichern(art, nr, inhalt, name)
        if art == "phaser" and self.programmer.aufnahme() is not None:
            self._merken(("programmer", copy.deepcopy(self.programmer.werte), copy.deepcopy(self.programmer.effekte),
                          list(self.auswahl), dict(self.matricks)), zusammen=True)
            for e in self.programmer.effekte:                         # gespeichert: die Aufnahme ist fertig
                e.pop("aufnahme", None)
        return gespeichert

    # --- Eigene Phaser Schritt für Schritt (Store Step) ------------------------------------------------

    def schritt_speichern(self) -> str:
        """Store Step wie am Pult: Die Werte im Programmer (Position, Dimmer, Farbe, Gobo, Zoom …) werden der nächste
        Schritt eines Phasers auf diesen Geräten. Danach neue Werte setzen und wieder Store Step; am Ende
        Store Phaser 7. Zwischen den Schritten läuft der Phaser schon; neue Werte zeigt das Licht sofort."""
        ids = [g for g in self.auswahl if self.programmer.werte.get(g)]
        if not ids:
            ids = [g for g, w in self.programmer.werte.items() if w]
        if not ids:
            raise ValueError("Erst Geräte wählen und Werte setzen (zum Beispiel Preset 2.1 oder At 80), dann Store Step.")
        je = {g: {k: v for k, v in self.programmer.werte[g].items() if k in SCHRITT_FELDER and k != "uebergang"}
              for g in ids}
        je = {g: w for g, w in je.items() if w}
        ids = list(je)
        schritt = {}
        if je:                                   # gleich auf allen Geräten: gemeinsam, sonst je Gerät (wie ein Fächer)
            erste = je[ids[0]]
            schritt = {k: copy.deepcopy(v) for k, v in erste.items() if all(w.get(k, object()) == v for w in je.values())}
            eigen = {g: {k: copy.deepcopy(v) for k, v in w.items() if k not in schritt} for g, w in je.items()}
            eigen = {g: w for g, w in eigen.items() if w}
            if eigen:
                schritt[JE_GERAET] = eigen
        if not schritt:
            raise ValueError("Diese Werte kann ein Phaser-Schritt nicht: Dimmer, Farbe, Position, Pan/Tilt, Gobo, "
                             "Zoom, Fokus, Iris, Prisma oder Frost setzen.")
        nummer = self.programmer.aufnahme()
        alt = self.programmer.effekte[nummer] if nummer is not None else None
        if alt is not None and len(alt["schritte"]) >= MAX_SCHRITTE:
            raise ValueError(f"Ein Phaser hat höchstens {MAX_SCHRITTE} Schritte. Jetzt Store Phaser.")
        self.merke_programmer()
        if alt is None:
            effekt = {"schritte": [schritt], "ziel": {"geraete": ids}, "relativ": [], "phase": [0, 0],
                      "beats": 2, "aufnahme": True}
            if not mx.leer(self.matricks):
                effekt["matricks"] = dict(self.matricks)
            self.programmer.effekt_dazu(effekt)
        else:
            n = len(alt["schritte"])
            geraete = list(dict.fromkeys([*alt["ziel"].get("geraete", []), *ids]))
            effekt = {**alt, "schritte": [*alt["schritte"], schritt], "ziel": {"geraete": geraete},
                      "beats": min(64, max(0.25, alt.get("beats", 2 * n) * (n + 1) / n))}
            self.programmer.effekte[nummer] = effekt
        felder = schritt_felder(schritt)
        felder |= ORT_FELDER if felder & ORT_FELDER else set()
        for geraet_id in effekt["ziel"]["geraete"]:              # die Werte stecken jetzt im Phaser: Licht zeigt ihn
            eintrag = self.programmer.werte.get(geraet_id)
            if not eintrag:
                continue
            for feld in felder:
                eintrag.pop(feld, None)
            verweise = {a: n for a, n in (eintrag.get("presets") or {}).items()
                        if not any(pr.FEATURE_VON.get(f) == a for f in felder)}
            if verweise:
                eintrag["presets"] = verweise
            else:
                eintrag.pop("presets", None)
            if not eintrag:
                del self.programmer.werte[geraet_id]
        anzahl = len(effekt["schritte"])
        weiter = "Jetzt die Werte für den nächsten Schritt setzen und wieder Store Step"
        return (f"Step {anzahl} gespeichert. {weiter}." if anzahl < 2
                else f"Step {anzahl} gespeichert, der Phaser läuft. {weiter} – oder Store Phaser "
                     f"{self.pools.naechste_nr('phaser')} zum Behalten.")

    def schritt_loeschen(self) -> str:
        """Delete Step: den letzten Schritt der Aufnahme wieder weg."""
        nummer = self.programmer.aufnahme()
        if nummer is None:
            raise ValueError("Gerade entsteht kein Phaser mit Store Step.")
        self.merke_programmer()
        effekt = self.programmer.effekte[nummer]
        if len(effekt["schritte"]) <= 1:
            del self.programmer.effekte[nummer]
            return "Letzter Step weg – die Aufnahme ist leer."
        n = len(effekt["schritte"])
        self.programmer.effekte[nummer] = {**effekt, "schritte": effekt["schritte"][:-1],
                                          "beats": min(64, max(0.25, effekt.get("beats", 2 * n) * (n - 1) / n))}
        return f"Step {n} weg, {n - 1} bleiben."

    def pool_abrufen(self, art: str, nr) -> dict:
        """Ein Pool-Platz antippen: Phaser läuft auf der Auswahl (mit den MAtricks des Programmers),
        MAtricks kommen in den Programmer. Views gibt es zurück (die Oberfläche baut sie auf)."""
        eintrag = self.pools.lesen(art, nr)
        if eintrag is None:
            raise ValueError(f"{POOL_ARTEN.get(art, art)} {nr} ist leer.")
        if art == "phaser":
            if not self.auswahl:
                raise ValueError("Zuerst Geräte oder eine Gruppe wählen.")
            effekt = {"phaser": str(eintrag["nr"]), "ziel": {"geraete": list(self.auswahl)}}
            if not mx.leer(self.matricks):
                effekt["matricks"] = dict(self.matricks)
            self.merke_programmer()
            self.programmer.effekt_dazu(effekt)
        elif art == "matricks":
            self.merke_programmer()
            self.matricks = {k: v for k, v in eintrag.items() if k in mx.FELDER}
        elif art == "world":
            self.world_setzen(None if self.world == eintrag["nr"] else eintrag["nr"])   # nochmal antippen: aus
        elif art == "filter":
            self.filter_setzen(None if self.filter == eintrag["nr"] else eintrag["nr"])
        elif art == "macro":
            self.makro_starten(eintrag["nr"], time.monotonic())
        elif art == "timecode":
            jetzt = time.monotonic()
            if self.timecode is not None and self.timecode.nr == eintrag["nr"] and self.timecode.takt == "intern":
                self.timecode.pause(jetzt)              # nochmal antippen: anhalten / weiter
            elif self.timecode is not None and self.timecode.nr == eintrag["nr"]:
                self.timecode_stoppen(jetzt)
            else:
                self.timecode_starten(eintrag["nr"], jetzt)
        return eintrag

    # --- Macros ---------------------------------------------------------------------------------------------

    def makro_starten(self, nr, jetzt: float) -> dict:
        """Macro abspielen. Wartet genau dieses Macro auf Go: weiter. Sonst fängt es (wieder) vorn an."""
        eintrag = self.pools.lesen("macro", nr)
        if eintrag is None:
            raise ValueError(f"Macro {nr} ist leer.")
        if self.makro is not None and self.makro.nr == eintrag["nr"] and self.makro.wartet_go:
            self.makro.go(jetzt)
        else:
            self.makro = makros.Lauf(eintrag["nr"], eintrag["name"], eintrag["zeilen"], jetzt)
        return self.makro.info()

    def makro_stoppen(self) -> Optional[int]:
        nr = self.makro.nr if self.makro is not None else None
        self.makro = None
        return nr

    def _makro_befehlszeile(self):
        if self._makro_zeile is None:
            from .befehle import Befehlszeile          # befehle braucht das Pult: erst hier laden
            self._makro_zeile = Befehlszeile(self.show)
            self._makro_zeile.im_makro = True
        return self._makro_zeile

    def _makro_weiter(self, jetzt: float) -> None:
        """Was im laufenden Macro jetzt dran ist, ausführen. Ein Fehler hält das Macro an (mit Hinweis)."""
        lauf = self.makro
        if lauf is None:
            return
        for zeile, befehl in lauf.faellige(jetzt):
            try:
                self._makro_befehlszeile().ausfuehren(befehl)
            except Exception as fehler:          # ein kaputtes Macro darf nie die Show anhalten
                self.hinweis(f"Macro {lauf.nr} Zeile {zeile} („{befehl}“): {fehler}", jetzt)
                if self.makro is lauf:
                    self.makro = None
                return
            if self.makro is not lauf:           # die Zeile hat das Macro gestoppt
                return
        if lauf.fertig and self.makro is lauf:
            self.makro = None

    def aufnahme_starten(self, nr, name: Optional[str] = None) -> dict:
        """Record Macro 3: Ab jetzt kommt jede Befehlszeile (die klappt) in dieses Macro."""
        if not isinstance(nr, int) or isinstance(nr, bool) or not 1 <= nr <= 999:
            raise ValueError("Macro-Nummern gehen von 1 bis 999.")
        alt = self.pools.lesen("macro", nr)
        name = " ".join(str(name or "").split())[:32] or (alt["name"] if alt else f"Macro {nr}")
        self.aufnahme = {"nr": nr, "name": name, "zeilen": []}
        return self.aufnahme_info()

    def aufnahme_merken(self, befehl: str) -> None:
        if self.aufnahme is not None and len(self.aufnahme["zeilen"]) < makros.MAX_ZEILEN:
            self.aufnahme["zeilen"].append(makros.zeile(befehl))

    def aufnahme_beenden(self) -> dict:
        """Record Off: das Aufgenommene als Macro speichern (ein Oops-Schritt)."""
        aufnahme, self.aufnahme = self.aufnahme, None
        if aufnahme is None:
            raise ValueError("Es läuft keine Aufnahme. Starten: Record Macro 3.")
        if not aufnahme["zeilen"]:
            raise ValueError(f"Nichts aufgenommen: Macro {aufnahme['nr']} bleibt, wie es war.")
        return self.pool_speichern("macro", aufnahme["nr"], aufnahme["name"], {"zeilen": aufnahme["zeilen"]})

    def aufnahme_verwerfen(self) -> None:
        self.aufnahme = None

    def aufnahme_info(self) -> Optional[dict]:
        a = self.aufnahme
        return {"nr": a["nr"], "name": a["name"], "zeilen": len(a["zeilen"])} if a else None

    # --- Timecode -----------------------------------------------------------------------------------------

    def _tc_befehlszeile(self):
        if self._tc_zeile is None:
            from .befehle import Befehlszeile
            self._tc_zeile = Befehlszeile(self.show)
            self._tc_zeile.im_timecode = True
        return self._tc_zeile

    def _tc_eintrag(self, nr) -> Optional[dict]:
        """Der Pool-Eintrag, wie er gerade ist (kein Abzug: Änderungen im Fenster wirken sofort)."""
        return self.pools.nach_nr("timecode").get(str(nr))

    def _tc_takt(self, song: Optional[str]) -> str:
        """Woher die Uhr kommt: Läuft gerade der Song (Song-Start oder Probe ansehen), von dort. Sonst eigene Uhr."""
        if song:
            spieler = getattr(self.show, "song", None)
            if spieler is not None and spieler.folger is not None and spieler.name == song:
                return "song"
            audio = getattr(self.show, "audio", None)
            if audio is not None and getattr(audio, "name", None) == f"Probe: {song}":
                return "probe"
        return "intern"

    def _tc_stelle(self, lauf: tc.Lauf, jetzt: float) -> Optional[float]:
        """Wo die Uhr steht. None: Der Song, dem der Timecode folgt, läuft nicht mehr."""
        if lauf.takt == "song":
            spieler = getattr(self.show, "song", None)
            if spieler is None or spieler.folger is None or spieler.name != lauf.song:
                return None
            return float(spieler.folger.stelle)
        if lauf.takt == "probe":
            audio = self.show.audio
            return audio.position_s() if getattr(audio, "name", None) == f"Probe: {lauf.song}" else None
        return lauf.intern(jetzt)

    def timecode_starten(self, nr, jetzt: float, ab_s: float = 0.0, aufnahme: bool = False,
                         name: Optional[str] = None, takt: Optional[str] = None) -> dict:
        """Timecode abspielen (oder aufnehmen). Läuft sein Song gerade, folgt er dem Song, sonst der eigenen Uhr."""
        eintrag = self.pools.lesen("timecode", nr)
        if eintrag is None and not aufnahme:
            raise ValueError(f"Timecode {nr} ist leer. Aufnehmen: Record Timecode {nr}.")
        if eintrag is None:
            if not isinstance(nr, int) or isinstance(nr, bool) or not 1 <= nr <= 999:
                raise ValueError("Timecode-Nummern gehen von 1 bis 999.")
            spieler = getattr(self.show, "song", None)
            song = spieler.name if spieler is not None and spieler.folger is not None else None
            eintrag = {"nr": nr, "name": " ".join(str(name or "").split())[:32] or f"Timecode {nr}",
                       "dauer_s": tc.STANDARD_DAUER_S, "ereignisse": [], **({"song": song} if song else {})}
        elif name:
            eintrag["name"] = " ".join(str(name).split())[:32]
        if self.timecode is not None:
            self.timecode_stoppen(jetzt)
        lauf = tc.Lauf(eintrag, jetzt, ab_s, takt or self._tc_takt(eintrag.get("song")), aufnahme)
        self.timecode = lauf
        if aufnahme:
            self._tc_stand_merken()
        return lauf.info()

    def timecode_aufnahme(self, nr, jetzt: float, name: Optional[str] = None, ab_s: float = 0.0) -> dict:
        """Record Timecode 3: läuft er schon, nimmt er ab jetzt auf. Sonst startet er (bei ab_s) und nimmt auf."""
        lauf = self.timecode
        if lauf is not None and lauf.nr == nr:
            lauf.aufnahme = True
            if name:
                lauf.name = " ".join(str(name).split())[:32]
            self._tc_stand_merken()
            return lauf.info()
        return self.timecode_starten(nr, jetzt, ab_s, aufnahme=True, name=name)

    def timecode_pause(self, jetzt: float) -> bool:
        lauf = self.timecode
        if lauf is None:
            raise ValueError("Es läuft kein Timecode.")
        if lauf.takt != "intern":
            raise ValueError("Dieser Timecode folgt dem Song: Anhalten geht dort (Song stoppen).")
        return lauf.pause(jetzt)

    def timecode_setzen(self, stelle: float, jetzt: float) -> None:
        """In der Zeitleiste klicken: dorthin springen. Folgt er dem Song, springt der Song mit."""
        lauf = self.timecode
        if lauf is None:
            raise ValueError("Es läuft kein Timecode.")
        stelle = max(0.0, float(stelle))
        if lauf.takt == "song":
            self.show.song.folger.setzen(stelle)
        elif lauf.takt == "probe":
            quelle = self.show.audio.quelle
            if quelle is not None and hasattr(quelle, "stelle"):
                quelle.stelle = int(stelle * 44100) % max(1, len(quelle.ton))
        lauf.setzen(stelle, jetzt)

    def _tc_aufnahme_speichern(self, lauf: tc.Lauf) -> Optional[dict]:
        """Das Aufgenommene in den Pool (ein Oops-Schritt). Der Timecode wird länger, wenn nötig."""
        neu, lauf.neu, lauf.aufnahme = lauf.neu, [], False
        if not neu:
            return None
        alt = self.pools.lesen("timecode", lauf.nr)
        ereignisse = tc.zusammenfuehren((alt or {}).get("ereignisse", []), neu)
        inhalt = {k: v for k, v in (alt or {}).items() if k not in ("nr", "name")}
        inhalt["ereignisse"] = ereignisse
        inhalt["dauer_s"] = round(min(tc.MAX_DAUER_S, max(inhalt.get("dauer_s", tc.STANDARD_DAUER_S),
                                                          ereignisse[-1]["t"] + 5.0)), 1)
        if lauf.song and "song" not in inhalt:
            inhalt["song"] = lauf.song
        return self.pool_speichern("timecode", lauf.nr, lauf.name, inhalt)

    def timecode_aufnahme_beenden(self, jetzt: float) -> dict:
        """Record Off: Das Aufgenommene speichern, der Timecode läuft weiter."""
        lauf = self.timecode
        if lauf is None or not lauf.aufnahme:
            raise ValueError("Es läuft keine Timecode-Aufnahme. Starten: Record Timecode 1.")
        if not lauf.neu:
            lauf.aufnahme = False
            raise ValueError(f"Nichts aufgenommen: Timecode {lauf.nr} bleibt, wie er war.")
        return self._tc_aufnahme_speichern(lauf)

    def timecode_stoppen(self, jetzt: float, speichern: bool = True) -> Optional[dict]:
        """Stopp. Hat er aufgenommen, kommt das Neue in den Pool (ein Oops-Schritt). „Am Ende aus“: seine Fader aus."""
        lauf, self.timecode = self.timecode, None
        if lauf is None:
            return None
        eintrag = self._tc_aufnahme_speichern(lauf) if lauf.aufnahme and speichern else None
        quelle = eintrag or self._tc_eintrag(lauf.nr)
        if lauf.ende_aus and quelle:
            for nummer in tc.executoren(quelle.get("ereignisse", [])):
                executor = self._tc_executor(nummer)
                if executor is not None and executor.index >= 0:
                    executor.aus(jetzt)
        return eintrag

    def _tc_executor(self, nummer: int) -> Optional[Executor]:
        """Ein Fader, den der Timecode steuern darf (Sequenz, nicht gerade vom Song gesteuert)."""
        if not 1 <= nummer <= ANZAHL_EXECUTOREN:
            return None
        executor = self.executoren[nummer - 1]
        return executor if executor.art == "sequenz" and not executor.zeitcode else None

    def _tc_stand_merken(self) -> None:
        self._tc_bekannt = {e.nummer: (e.sequenz["name"] if e.sequenz else None, e.index) for e in self.executoren}

    def _tc_hand(self, lauf: tc.Lauf) -> None:
        """Aufnahme: Was hat sich seit dem letzten Bild an den Fadern geändert? (Go, Go−, Goto, Off, Flash …)"""
        for executor in self.executoren:
            stand = (executor.sequenz["name"] if executor.sequenz else None, executor.index)
            if self._tc_bekannt.get(executor.nummer, stand) == stand or self._tc_executor(executor.nummer) is None:
                continue
            if executor.index < 0:
                lauf.merken({"executor": executor.nummer, "aktion": "aus"})
            else:
                cue = executor.sequenz["cues"][executor.index]
                lauf.merken({"executor": executor.nummer, "aktion": "cue", "cue": cue.get("nr", executor.index + 1)})

    def _tc_ausloesen(self, lauf: tc.Lauf, ereignis: dict, jetzt: float) -> None:
        wann = tc.zeit_text(ereignis["t"])
        if ereignis["aktion"] == "befehl":
            try:
                self._tc_befehlszeile().ausfuehren(ereignis["befehl"])
            except Exception as fehler:            # ein kaputtes Ereignis darf nie die Show anhalten
                self.hinweis(f"Timecode {lauf.nr} bei {wann} („{ereignis['befehl']}“): {fehler}", jetzt)
            return
        nummer = ereignis["executor"]
        executor = self._tc_executor(nummer)
        if executor is None:
            self.hinweis(f"Timecode {lauf.nr} bei {wann}: Auf Fader {nummer} liegt keine Sequenz.", jetzt)
            return
        if ereignis["aktion"] == "aus":
            if executor.index >= 0:
                executor.aus(jetzt)
            return
        index = index_von_nr(executor.sequenz, ereignis["cue"])
        if index is None:
            self.hinweis(f"Timecode {lauf.nr} bei {wann}: Fader {nummer} hat keinen Cue {nr_text(ereignis['cue'])}.",
                         jetzt)
        elif executor.index != index:
            self._fader_hoch(executor, nummer, jetzt)     # wie Goto, aber der Haupt-Fader bleibt, wie er war
            executor.gehe_zu(index, jetzt)
            self.zaehler += 1
            executor.reihenfolge = self.zaehler

    def _tc_stellen(self, lauf: tc.Lauf, ereignisse: list, stelle: float, jetzt: float) -> None:
        """Nach einem Sprung: jeden Fader des Timecodes so, wie er an dieser Stelle steht."""
        for nummer, ereignis in tc.stand_bei(ereignisse, stelle).items():
            executor = self._tc_executor(nummer)
            if executor is None:
                continue
            if ereignis is None or ereignis["aktion"] == "aus":
                if executor.index >= 0:
                    executor.aus(jetzt)
            else:
                self._tc_ausloesen(lauf, ereignis, jetzt)

    def _tc_song_start(self) -> None:
        """Song-Start und Probe ansehen: Gehört ein Timecode zu diesem Song, läuft er von selbst mit (einmal pro Start).
        _tc_auto hält den Folger (oder die Tondatei) dieses Starts fest: ein neuer Start ist ein neues Objekt."""
        spieler, audio = getattr(self.show, "song", None), getattr(self.show, "audio", None)
        if spieler is not None and spieler.folger is not None and spieler.name:
            song, start, takt = spieler.name, spieler.folger, "song"
        elif audio is not None and str(getattr(audio, "name", "")).startswith("Probe: ") and audio.quelle is not None:
            song, start, takt = audio.name[len("Probe: "):], audio.quelle, "probe"
        else:
            self._tc_auto = None
            return
        if self._tc_auto is not None and self._tc_auto[1] is start:
            return
        self._tc_auto = (song, start)
        if self.timecode is not None and (self.timecode.aufnahme or self.timecode.song == song):
            if self.timecode.song == song:
                self.timecode.takt = takt              # lief schon von Hand: ab jetzt im Takt des Songs
            return
        passend = [e for e in self.pools.liste("timecode") if e.get("song") == song]
        if passend:
            self.timecode_starten(passend[0]["nr"], time.monotonic(), takt=takt)

    def _timecode_weiter(self, jetzt: float) -> None:
        """Jedes Bild: Uhr weiter, fällige Ereignisse auslösen (nach einem Sprung: alle Fader neu stellen)."""
        self._tc_song_start()
        lauf = self.timecode
        if lauf is None:
            return
        eintrag = self._tc_eintrag(lauf.nr)
        if eintrag is None and not lauf.aufnahme:
            self.timecode = None                  # im Pool gelöscht
            return
        ereignisse = (eintrag or {}).get("ereignisse", [])
        if eintrag is not None:
            lauf.dauer, lauf.ende_aus = float(eintrag.get("dauer_s", lauf.dauer)), bool(eintrag.get("ende_aus", True))
        stelle = self._tc_stelle(lauf, jetzt)
        if stelle is None:                       # der Song ist vorbei (oder gestoppt)
            self.timecode_stoppen(jetzt)
            return
        sprung, faellig = lauf.weiter(stelle, ereignisse)
        if lauf.aufnahme and not sprung:
            self._tc_hand(lauf)
        if sprung:
            self._tc_stellen(lauf, ereignisse, stelle, jetzt)
        for ereignis in faellig:
            self._tc_ausloesen(lauf, ereignis, jetzt)
            if self.timecode is not lauf:        # ein Befehl hat ihn gestoppt
                return
        if lauf.aufnahme:
            self._tc_stand_merken()
        if lauf.am_ende:
            self.timecode_stoppen(jetzt)

    # --- World und Filter ---------------------------------------------------------------------------------

    def world_geraete(self) -> Optional[set]:
        """Die Geräte der aktiven World (None: keine World, alle wählbar)."""
        eintrag = self.pools.lesen("world", self.world) if self.world is not None else None
        return set(eintrag["geraete"]) if eintrag else None

    def world_setzen(self, nr) -> Optional[dict]:
        """World an (Pool-Nummer) oder aus (None). Gewählte Geräte außerhalb der World fallen aus der Auswahl."""
        if nr is None:
            self.world = None
            return None
        eintrag = self.pools.lesen("world", nr)
        if eintrag is None:
            raise ValueError(f"World {nr} ist leer.")
        self.world = eintrag["nr"]
        welt = set(eintrag["geraete"])
        self.auswahl = [g for g in self.auswahl if g in welt]
        return self.world_info()

    def world_info(self) -> Optional[dict]:
        eintrag = self.pools.lesen("world", self.world) if self.world is not None else None
        if not eintrag:
            return None
        bekannt = {g["id"] for g in self.show.patch.geraete}
        return {"nr": eintrag["nr"], "name": eintrag["name"], "anzahl": len(set(eintrag["geraete"]) & bekannt)}

    def filter_features(self) -> Optional[set]:
        """Die Features des aktiven Filters (None: kein Filter, Store nimmt alles)."""
        eintrag = self.pools.lesen("filter", self.filter) if self.filter is not None else None
        return set(eintrag["features"]) if eintrag else None

    def filter_setzen(self, nr) -> Optional[dict]:
        if nr is None:
            self.filter = None
            return None
        eintrag = self.pools.lesen("filter", nr)
        if eintrag is None:
            raise ValueError(f"Filter {nr} ist leer.")
        self.filter = eintrag["nr"]
        return self.filter_info()

    def filter_info(self) -> Optional[dict]:
        eintrag = self.pools.lesen("filter", self.filter) if self.filter is not None else None
        if not eintrag:
            return None
        return {"nr": eintrag["nr"], "name": eintrag["name"], "features": [f for f in PRESET_ARTEN if f in eintrag["features"]]}

    def _filter_leer(self, cue: dict) -> None:
        if self.filter_features() is not None and not cue["werte"] and not cue.get("effekte"):
            raise ValueError(f"Der Filter „{self.filter_info()['name']}“ lässt nichts aus dem Programmer durch.")

    def pool_loeschen(self, art: str, nr) -> None:
        self.merke_pool(art)
        self.pools.loeschen(art, nr)

    def pool_benennen(self, art: str, nr, name: str) -> dict:
        self.merke_pool(art)
        return self.pools.benennen(art, nr, name)

    def pool_kopieren(self, art: str, von, nach, verschieben: bool = False) -> dict:
        self.merke_pool(art)
        return self.pools.kopieren(art, von, nach, verschieben)

    # --- MAtricks im Programmer ----------------------------------------------------------------

    def matricks_setzen(self, werte: Optional[dict], zusammen: bool = False) -> dict:
        """MAtricks-Leiste: Werte setzen (0 oder None = aus). Leeres dict: alles aus."""
        neu = {} if not werte else {**self.matricks, **werte}
        neu = {k: v for k, v in neu.items() if k in mx.FELDER and v not in (None, 0)}
        if not neu.get("interleave"):
            neu.pop("teil", None)
        fehler = mx.pruefe(neu)
        if fehler:
            raise ValueError(" ".join(fehler))
        self.merke_programmer(zusammen=zusammen)
        self.matricks = neu
        return neu

    def matricks_weiter(self, schritt: int = 1) -> dict:
        """MAtricks Next/Prev: die nächste Interleave-Spalte (ohne Interleave: das nächste Gerät der Auswahl)."""
        if not self.auswahl:
            raise ValueError("Zuerst Geräte oder eine Gruppe wählen.")
        if not self.matricks.get("interleave") and len(self.auswahl) > 1:
            self.matricks_setzen({"interleave": len(self.auswahl), "teil": 1 if schritt > 0 else len(self.auswahl)})
            self.einzeln_auto = True
            return self.matricks
        self.merke_programmer()
        self.matricks = mx.weiter(self.matricks, schritt)
        return self.matricks

    def auswahl_alle(self) -> dict:
        """All: wieder die ganze Auswahl (nach Next/Prev oder Interleave-Teil)."""
        neu = {k: v for k, v in self.matricks.items() if k != "teil" and not (k == "interleave" and self.einzeln_auto)}
        self.einzeln_auto = False
        if neu != self.matricks:
            self.merke_programmer()
            self.matricks = neu
        return self.matricks

    def ziel(self, nur=None) -> list:
        """Die gewählten Geräte, die gerade dran sind (MAtricks: Interleave-Teil, Next/Prev), mit ihrer Stelle
        0 bis 1 im Fächer: [(Geräte-id, Stelle), …] in Auswahl-Reihenfolge. `nur`: nur diese Geräte zählen
        (zum Beispiel für Pan nur die Moving Heads – der Fächer läuft dann über sie)."""
        auswahl = [g for g in self.auswahl if nur is None or g in nur]
        stellen = mx.stellen(len(auswahl), self.matricks)
        return [(g, s) for g, s in zip(auswahl, stellen) if s is not None]

    def ziel_geraete(self) -> list:
        return [g for g, _ in self.ziel()]

    def align_setzen(self, art: Optional[str]) -> Optional[str]:
        if art not in (None, *mx.ALIGN):
            raise ValueError("Align gibt es als <, >, >< oder <>.")
        self.align = art
        return art

    def faecher_setzen(self, werte: dict, nur=None) -> int:
        """Werte auf die Geräte, die dran sind. Eine Liste ist ein Fächer („At 0 Thru 100“): jedes Gerät bekommt
        seinen Wert nach seiner Stelle. Gibt zurück, wie viele Geräte etwas bekamen."""
        ziel = self.ziel(nur)
        if not ziel:
            raise ValueError("Zuerst Geräte oder eine Gruppe wählen." if not self.auswahl
                             else "Gerade ist kein passendes Gerät dran (Next/Prev, MAtricks).")
        self.merke_programmer()
        for geraet_id, stelle in ziel:
            eintrag = {k: (mx.faecher(v, stelle) if isinstance(v, list) else v) for k, v in werte.items()}
            self.programmer.setzen([geraet_id], {k: (round(v, 4) if isinstance(v, float) else v) for k, v in eintrag.items()})
        return len(ziel)

    def effekt_aendern(self, nummer: int, felder: dict, jetzt: Optional[float] = None) -> dict:
        """Encoder am laufenden Effekt im Programmer: Size, Speed, Phase, Width, Wings, Richtung …"""
        if not 0 <= nummer < len(self.programmer.effekte):
            raise ValueError("Diesen Effekt gibt es im Programmer nicht.")
        erlaubt = {"groesse", "beats", "tempo", "speed", "phase", "breite", "richtung", "matricks", "verteilung",
                   "ebene", "faecher", "uebergang", "tiefe", "farben", "schritte", "relativ", "gobos", "mitte",
                   "art", "phaser"}       # art/phaser: None, wenn eine Form oder ein Verweis zu eigenen Schritten wird
        fremd = set(felder) - erlaubt
        if fremd:
            raise ValueError(f"Am Effekt lässt sich {', '.join(sorted(fremd))} nicht ändern.")
        neu = dict(self.programmer.effekte[nummer])
        if felder.get("schritte") is not None and "phaser" in neu and "phaser" not in felder:
            vorlage = self.pools.lesen("phaser", neu["phaser"]) or {}      # Verweis auspacken: eigene Schritte
            neu = {**{k: v for k, v in vorlage.items() if k not in ("nr", "name")},
                   **{k: v for k, v in neu.items() if k != "phaser"}}
        if felder.get("schritte") is not None and "art" in neu and "art" not in felder:
            neu.pop("art")                                                  # Form wird zu eigenen Schritten
        for feld, wert in felder.items():
            if wert is None:
                neu.pop(feld, None)
            else:
                neu[feld] = wert
        fehler = pruefe_effekt(neu, self.show.patch.gruppen(), [g["id"] for g in self.show.patch.geraete])
        if fehler:
            raise ValueError(" ".join(fehler))
        if jetzt is None:
            self.merke_programmer()
        else:
            self.merke_programmer_gleitend(jetzt)
        self.programmer.effekte[nummer] = neu
        return neu

    def effekt_vorschau(self, nummer: int) -> dict:
        """Phaser-Editor: eine Runde des Effekts im Programmer für jedes Gerät (ohne das Licht zu ändern)."""
        if not 0 <= nummer < len(self.programmer.effekte):
            raise ValueError("Diesen Effekt gibt es im Programmer nicht.")
        if self.effekte is None:
            raise ValueError("Das Pult startet noch.")
        grund = {}
        for geraet_id, e in (self.show.letzter_zustand or {}).items():
            grund[geraet_id] = e.kopie(helligkeit=1.0) if isinstance(e, Eigenschaften) else Eigenschaften(helligkeit=1.0)
        for geraet_id, werte in self.programmer.werte.items():           # Grundwerte aus dem Programmer
            e = grund.get(geraet_id, Eigenschaften(helligkeit=1.0))
            felder = {k: werte[k] for k in ("pan", "tilt") if isinstance(werte.get(k), (int, float))}
            grund[geraet_id] = e.kopie(**felder)
        return self.effekte.vorschau(self.programmer.effekte[nummer], grund)

    def oops_benennen(self, vorher: set, text: str) -> None:
        """Die Schritte, die ein Befehl gerade gemacht hat (nicht in `vorher`), bekommen seinen Text."""
        for schritt in self.oops:
            if id(schritt) not in vorher and isinstance(schritt, OopsSchritt) and not schritt.text:
                schritt.text = " ".join(str(text).split())[:80]

    @staticmethod
    def _oops_text(schritt: list) -> str:
        if getattr(schritt, "text", ""):
            return schritt.text
        namen = {"belegung": "Fader-Belegung", "programmer": "Programmer"}
        teile = [f"Sequenz {e[1]}" if e[0] == "sequenz" else f"{POOL_ARTEN.get(e[1], e[1])}-Pool" if e[0] == "pool"
                 else namen.get(e[0], e[0]) for e in schritt]
        return ", ".join(dict.fromkeys(teile))

    def oops_liste(self, anzahl: int = 12) -> list:
        """Die letzten Schritte, die Oops zurücknehmen kann (der neueste zuerst)."""
        return [self._oops_text(s) for s in reversed(self.oops[-anzahl:])]

    def rueckgaengig_bis(self, schritte: int) -> str:
        """Oops-Liste: mehrere Schritte auf einmal zurück (der neueste zuerst)."""
        if not isinstance(schritte, int) or isinstance(schritte, bool) or schritte < 1:
            raise ValueError("Wie viele Schritte? (1 oder mehr)")
        if schritte > len(self.oops):
            raise ValueError(f"So viele Schritte gibt es nicht (nur {len(self.oops)}).")
        if schritte == 1:
            return self.rueckgaengig()
        for _ in range(schritte):
            self.rueckgaengig()
        return f"Rückgängig: {schritte} Schritte"

    def rueckgaengig(self) -> str:
        """Oops: Macht den letzten Schritt rückgängig (Speichern, Löschen, Zuweisen, Programmer)."""
        if not self.oops:
            raise ValueError("Es gibt nichts zum Rückgängigmachen.")
        texte = []
        for eintrag in reversed(self.oops.pop()):
            if eintrag[0] == "sequenz":
                _, name, alt = eintrag
                if alt is None:
                    self.sequenzen.loeschen(name)
                    for executor in self.executoren:
                        if executor.sequenz and executor.sequenz["name"] == name:
                            executor.belegen(None)
                    self.belegung_speichern()
                else:
                    self.sequenzen.schreiben(alt)
                    self._sequenz_auffrischen(alt)
                texte.append(f"Sequenz {name}")
            elif eintrag[0] == "belegung":
                _, eintraege, grand = eintrag
                self._eintraege_anwenden(eintraege)
                self.grand = grand
                self.belegung_speichern()
                texte.append("Fader-Belegung")
            elif eintrag[0] == "programmer":
                _, werte, effekte, auswahl, matricks = eintrag
                self.programmer.werte, self.programmer.effekte, self.auswahl = werte, effekte, auswahl
                self.matricks = matricks
                texte.append("Programmer")
            elif eintrag[0] == "pool":
                _, art, eintraege = eintrag
                self.pools.ersetzen(art, eintraege)
                texte.append(f"{POOL_ARTEN[art]}-Pool")
        return "Rückgängig: " + ", ".join(dict.fromkeys(texte))

    # --- Show-Tasten ------------------------------------------------------

    def look_druecken(self, look_id: str, jetzt: float) -> None:
        gobos = self.show.gobos_der_gruppe("Spots") if "Spots" in self.show.patch.gruppen() else []
        welt = (self.show.patch, self.farbe_1, self.farbe_2, gobos, self.show.positionen)
        cues = showtasten.drop_folge(*welt) if look_id == "drop" else [showtasten.look_bauen(look_id, *welt)]
        self.tasten.sequenz = {"name": "Show-Tasten", "cues": cues}
        self.tasten.gehe_zu(0, jetzt)
        self.look = look_id
        self.nach_oben(self.tasten, jetzt, umschalten=False)

    def look_aus(self, jetzt: float) -> None:
        self.tasten.aus(jetzt)
        self.look = None

    def farben_setzen(self, farbe_1: Optional[str], farbe_2: Optional[str], jetzt: float) -> None:
        for farbe in (farbe_1, farbe_2):
            if farbe is not None and not showtasten.ist_farbe(farbe):
                raise ValueError(f"Unbekannte Farbe {farbe!r}.")
        self.farbe_1 = farbe_1 or self.farbe_1
        self.farbe_2 = farbe_2 or self.farbe_2
        if self.look and self.look != "drop" and self.tasten.index >= 0:
            # Der laufende Look nimmt die neue Farbe gleich mit (weich überblendet)
            reihenfolge = self.tasten.reihenfolge
            self.look_druecken(self.look, jetzt)
            self.tasten.reihenfolge = reihenfolge

    def halten_setzen(self, art: str, an: bool, jetzt: float) -> None:
        if art not in self.halten:
            raise ValueError(f"Unbekannte Halte-Taste {art!r}.")
        self.halten[art] = jetzt if an else None

    def tap(self, jetzt: float) -> Optional[float]:
        if self.tipps and jetzt - self.tipps[-1] > 2.0:
            self.tipps = []                  # nach einer Pause beginnt das Tippen neu
        self.tipps = (self.tipps + [jetzt])[-8:]
        tempo = showtasten.tap_tempo(self.tipps)
        if tempo:
            self.tempo_getippt, self.tempo_quelle = tempo, "tap"
        if self.effekte is not None:
            self.effekte.auf_schlag()
        return tempo

    def _halten_jetzt(self, jetzt: float) -> dict:
        for art, seit in self.halten.items():
            if seit is not None and jetzt - seit > showtasten.HALTEN_MAX_S:
                self.halten[art] = None
        return {art: seit is not None for art, seit in self.halten.items()}

    def clear(self, zusammen: bool = False) -> bool:
        """Clear wie am Pult, mit einem Druck: Auswahl und Programmer leer (ein Oops-Schritt holt beides zurück).
        Gibt zurück, ob etwas zu leeren war."""
        if self.programmer.ist_leer() and not self.auswahl:
            return False
        self.merke_programmer(zusammen=zusammen)
        self.programmer.leeren()
        self.auswahl = []
        self._einzeln_beenden()
        self.matricks.pop("teil", None)
        return True

    def clear_stufe(self) -> str:
        """Clear wie am Pult in Stufen: Gibt es eine Auswahl und Werte, ist zuerst nur die Auswahl weg ("auswahl").
        Der nächste Druck leert den Programmer ("alles"). "": Es war nichts zu leeren."""
        if self.auswahl and not self.programmer.ist_leer():
            self.auswahl_leeren()
            return "auswahl"
        return "alles" if self.clear() else ""

    def auswahl_leeren(self) -> bool:
        """ClearSelection: nur die Auswahl weg, die Werte im Programmer bleiben (ein Oops-Schritt)."""
        if not self.auswahl:
            return False
        self.merke_programmer()
        self.auswahl = []
        self._einzeln_beenden()
        self.matricks.pop("teil", None)
        return True

    def knockout(self) -> int:
        """Knockout: Die gewählten Geräte kommen aus dem Programmer (Werte und Phaser) und aus der Auswahl."""
        weg = set(self.auswahl)
        if not weg:
            raise ValueError("Zuerst die Geräte wählen, die aus dem Programmer sollen.")
        self.merke_programmer()
        for geraet_id in weg:
            self.programmer.werte.pop(geraet_id, None)
        effekte = []
        for effekt in self.programmer.effekte:
            ziel = effekt.get("ziel") or {}
            ids = ([g["id"] for g in self.show.patch.in_gruppe(ziel["gruppe"])] if ziel.get("gruppe")
                   else list(ziel.get("geraete") or []))
            rest = [g for g in ids if g not in weg]
            if rest == ids:
                effekte.append(effekt)
            elif rest:
                effekte.append({**effekt, "ziel": {"geraete": rest}})
        self.programmer.effekte = effekte
        self.auswahl = []
        self._einzeln_beenden()
        self.matricks.pop("teil", None)
        return len(weg)

    def _einzeln_beenden(self) -> None:
        """Next/Prev ohne eigenes Interleave ist vorbei (neue Auswahl, Clear): das selbst gesetzte Interleave weg."""
        if self.einzeln_auto:
            self.matricks = {k: v for k, v in self.matricks.items() if k not in ("interleave", "teil")}
        self.einzeln_auto = False

    def cue_in_programmer(self, cue: dict) -> list:
        """Einen Cue (zum Beispiel einen Vorschlag aus dem KI-Chat) in den Programmer holen und seine Geräte wählen:
        mit den Drehreglern anpassen, dann Store und Fader-Taste. Oops holt den alten Programmer zurück."""
        self.merke_programmer()
        self.programmer.aus_cue(cue, self.show.patch)
        geraete = list(self.programmer.werte)
        for effekt in self.programmer.effekte:
            ziel = effekt.get("ziel") or {}
            if ziel.get("gruppe"):
                geraete += [g["id"] for g in self.show.patch.in_gruppe(ziel["gruppe"])]
            geraete += list(ziel.get("geraete") or [])
        self.waehlen(geraete)
        return self.auswahl

    def waehlen(self, geraete: list, art: str = "setzen") -> None:
        """art: setzen (nur diese), dazu, umschalten (an/aus) oder weg."""
        bekannt = [g["id"] for g in self.show.patch.geraete]
        welt = self.world_geraete()
        geraete = [g for g in geraete if g in bekannt and (welt is None or g in welt)]
        self._einzeln_beenden()
        if art == "setzen":
            self.auswahl = list(dict.fromkeys(geraete))
        elif art == "dazu":
            self.auswahl += [g for g in geraete if g not in self.auswahl]
        elif art == "weg":
            self.auswahl = [g for g in self.auswahl if g not in geraete]
        elif art == "umschalten":
            if geraete and all(g in self.auswahl for g in geraete):
                self.auswahl = [g for g in self.auswahl if g not in geraete]
            else:
                self.auswahl += [g for g in geraete if g not in self.auswahl]
        else:
            raise ValueError(f"Unbekannte Auswahl-Art {art!r}.")

    def goto(self, nummer: int, index: int, jetzt: float) -> None:
        """Direkt zu einem Cue springen, wie Goto am Pult."""
        executor = self.executor(nummer)
        if not executor.sequenz or not 0 <= index < len(executor.sequenz["cues"]):
            raise ValueError("Diesen Cue gibt es nicht.")
        song = getattr(self.show, "song", None)
        if executor.zeitcode == "song" and song is not None and song.laeuft_auf(nummer):
            song.zu_cue(index)               # der Song läuft von dort aus weiter
            return
        executor.zeitcode = False
        self._fader_hoch(executor, nummer, jetzt)
        executor.gehe_zu(index, jetzt)
        self.haupt = nummer - 1
        self.zaehler += 1
        executor.reihenfolge = self.zaehler

    def sequenz_speichern(self, sequenz: dict, merken: bool = True, zusammen: bool = False) -> None:
        fehler = pruefe_sequenz(sequenz, self.show.patch, self.show.positionen)
        if not fehler:
            nummern_ordnen(sequenz)
        if fehler:
            raise ValueError(" ".join(fehler))
        if merken:
            self.merke_sequenz(sequenz["name"], zusammen=zusammen)
        self.sequenzen.schreiben(sequenz)
        self._sequenz_auffrischen(sequenz)

    def _sequenz_auffrischen(self, sequenz: dict) -> None:
        """Fader mit dieser Sequenz bekommen den neuen Stand."""
        for executor in self.executoren + [self.song_platz]:
            if executor.sequenz and executor.sequenz["name"] == sequenz["name"]:
                executor.sequenz = sequenz
                executor.index = min(executor.index, len(sequenz["cues"]) - 1)

    def cue_speichern(self, sequenz_name: str, name: str, zeit_s: float, folgen_s: Optional[float],
                      nummer: Optional[int] = None, effekte_stoppen: bool = False, nr=None) -> dict:
        """Speichert den Programmer als Cue. Ohne Angabe kommt er ans Ende. nummer: Stelle (1 …) überschreiben.
        nr: Cue-Nummer wie am Pult (2.5) – gibt es sie, wird sie überschrieben, sonst an ihrer Stelle eingefügt.

        Effekte tracken wie am Pult: Effekte aus früheren Cues laufen weiter, neue Effekte aus dem Programmer
        kommen dazu (gleiche Sorte auf denselben Geräten wird ersetzt). Nur mit effekte_stoppen hält der Cue
        alle laufenden Effekte an (außer denen, die gerade im Programmer stehen)."""
        if self.programmer.ist_leer():
            raise ValueError("Der Programmer ist leer: erst Geräte wählen und Werte setzen.")
        sequenz = self.sequenzen.lesen(sequenz_name) or {"name": sequenz_name, "cues": []}
        cue = self.programmer.als_cue(name, zeit_s, folgen_s, self.filter_features())
        self._filter_leer(cue)
        einfuegen_bei = None
        if nr is not None:
            if not ist_nr(nr):
                raise ValueError("Die Cue-Nummer muss eine Zahl über 0 sein (zum Beispiel 2 oder 2.5).")
            stelle = index_von_nr(sequenz, nr)
            if stelle is not None:
                nummer = stelle + 1
            else:
                if sequenz.get("zeitcode"):
                    raise ValueError("Diese Sequenz gehört zu einem Song: Dort keine Cues einfügen.")
                einfuegen_bei = sum(1 for c in sequenz["cues"] if c["nr"] < nr_wert(nr))
                cue["nr"] = nr_wert(nr)
        if effekte_stoppen:
            cue["effekte"] = cue.get("effekte", [])
        elif cue.get("effekte"):
            bis = einfuegen_bei if einfuegen_bei is not None else (len(sequenz["cues"]) if nummer is None else nummer - 1)
            cue["effekte"] = effekte_zusammenfuehren(effekte_bis(sequenz["cues"][:bis]), cue["effekte"],
                                                     self.pools.nach_nr("phaser"))
        if einfuegen_bei is not None:
            sequenz["cues"].insert(einfuegen_bei, cue)
        elif nummer is None:
            cue["nr"] = naechste_nr(sequenz["cues"])
            sequenz["cues"].append(cue)
        else:
            cue["nr"] = sequenz["cues"][nummer - 1].get("nr")
            sequenz["cues"][nummer - 1] = cue
        self.sequenz_speichern(sequenz)
        return sequenz

    # --- Ein Bild ---------------------------------------------------------

    def anwenden(self, zustand: dict, jetzt: float, musik_bpm: float, beat: bool = False, eins: bool = False,
                 takt_stelle: Optional[float] = None) -> dict:
        """Legt Executoren, Show-Tasten, Programmer, Gruppen-Master, Halte-Tasten und Grand Master
        über die Automatik."""
        dauer = 0.0 if self.letzte_zeit is None else max(0.0, jetzt - self.letzte_zeit)
        self.letzte_zeit = jetzt
        self.musik_bpm = musik_bpm
        self.effekte.takt(dauer, musik_bpm, beat, eins, takt_stelle)
        self._makro_weiter(jetzt)
        self._vorgemerkte(jetzt)
        self._timecode_weiter(jetzt)
        self.meldungen = []
        for executor in self.executoren + [self.automatik_platz]:
            if executor.flash_seit is not None and jetzt - executor.flash_seit > FLASH_MAX_S:
                self._flash_loslassen(executor)        # hängende Flash-Taste
            if executor.temp_seit is not None and jetzt - executor.temp_seit > FLASH_MAX_S:
                self.temp(executor.nummer, False, jetzt)   # hängende Temp-Taste
        zustand = self._automatik_einmischen(zustand)
        herkunft = self.herkunft
        herkunft.beginnen(jetzt, zustand)
        stufe = self.automatik_anteil()
        if FADER_NULL < stufe < 0.999:
            herkunft.dimmen(zustand, f"Automatik-Fader {round(stufe * 100)} %")

        def ebene(name, neu, vorher):
            if herkunft.aktiv:
                herkunft.schritt(vorher, neu, name)
            return neu

        aktive = sorted((e for e in self.executoren + [self.song_platz, self.tasten] + self.extra if e.aktiv),
                        key=lambda e: e.reihenfolge)
        swop = sorted((e for e in self.executoren + [self.automatik_platz] if e.swop), key=lambda e: e.reihenfolge)
        automatik = zustand
        for executor in aktive:
            if executor in swop:
                continue                                  # kommt nach Swop ganz oben drauf
            vorher = dict(zustand)
            zustand = ebene(self.quelle_name(executor), self._executor(executor, zustand, jetzt), vorher)
        if swop:
            vorher = dict(zustand)
            zustand = ebene("Swop", self._swop(swop, automatik, zustand, jetzt), vorher)
        if not self.programmer.blind:
            if not self.programmer.ist_leer():
                vorher = dict(zustand)
                zustand, meldungen = self.programmer.ausgabe(zustand, *self._welt(), self.effekte, self.preset_werte)
                zustand = ebene("Programmer", zustand, vorher)
                self.meldungen += meldungen
            vorher = dict(zustand)
            zustand = ebene("Highlight", self._hervorheben(zustand), vorher)
        zustand = self._gruppen_master(zustand)
        grenzen = getattr(self.show, "grenzen", None)
        strobo_hz = min(3.0, grenzen.strobo_max_hz) if grenzen is not None else 3.0
        vorher = dict(zustand)
        zustand = ebene("Halte-Taste", showtasten.halten_anwenden(zustand, self._halten_jetzt(jetzt), self.show.patch,
                                                                  strobo_hz), vorher)
        if self.grand < 1.0:
            herkunft.dimmen(zustand, f"Grand {round(self.grand * 100)} %")
            zustand = {i: e.kopie(helligkeit=e.helligkeit * self.grand) for i, e in zustand.items()}
        if self._speichern_ab is not None and jetzt >= self._speichern_ab:
            try:
                self.belegung_speichern()
            except OSError:
                self._speichern_ab = jetzt + 5.0
        if self.timecode is not None and self.timecode.aufnahme:
            self._tc_stand_merken()              # was jetzt (auch durch Folgen) passiert ist, war nicht die Hand
        return zustand

    def _swop(self, swop: list, automatik: dict, zustand: dict, jetzt: float) -> dict:
        """Swop: Alles andere ohne Helligkeit (Farbe, Position bleiben), dann die gedrückten Fader voll darüber.
        Gruppen-Master: Seine Gruppe behält ihr Licht (Flash macht sie danach voll). Automatik: ihr Licht."""
        ergebnis = {i: e.kopie(helligkeit=0.0) for i, e in zustand.items()}
        for executor in swop:
            if executor.art == "sequenz" and executor.aktiv:
                ergebnis = self._executor(executor, ergebnis, jetzt)
            elif executor.art == "gruppe" and executor.gruppe:
                for geraet in self.show.patch.in_gruppe(executor.gruppe):
                    if geraet["id"] in zustand:
                        ergebnis[geraet["id"]] = zustand[geraet["id"]]
            elif executor.art == "automatik":
                for i, e in automatik.items():
                    if i in ergebnis:
                        ergebnis[i] = ergebnis[i].kopie(helligkeit=max(ergebnis[i].helligkeit, e.helligkeit))
                    else:
                        ergebnis[i] = e
        return ergebnis

    def _hervorheben(self, zustand: dict) -> dict:
        """Highlight: Die gewählten Geräte leuchten hell und weiß. Solo: Alle anderen sind dunkel."""
        if not self.auswahl or not (self.highlight or self.solo):
            return zustand
        ergebnis = dict(zustand)
        if self.solo:
            gewaehlt = set(self.auswahl)
            for geraet_id, alt in zustand.items():
                if geraet_id not in gewaehlt and alt.helligkeit > 0:
                    ergebnis[geraet_id] = alt.kopie(helligkeit=0.0)
                    self.herkunft.setzen(geraet_id, "helligkeit", "Solo")
        if not self.highlight:
            return ergebnis
        for geraet_id in self.auswahl:
            alt = ergebnis.get(geraet_id, Eigenschaften())
            ergebnis[geraet_id] = alt.kopie(helligkeit=1.0, farbe=(1.0, 1.0, 1.0), gobo="Offen",
                                            gobo_drehung=0.0, strobo_hz=0.0, prisma=False, farbrad=None,
                                            iris=1.0 if alt.iris is not None else None,
                                            frost=0.0 if alt.frost is not None else None)
        return ergebnis

    def _gruppen_master(self, zustand: dict) -> dict:
        master = [e for e in self.executoren if e.art == "gruppe" and e.gruppe]
        if not master:
            return zustand
        ergebnis = dict(zustand)
        for executor in master:
            name = f"Gruppen-Master {executor.nummer} ({executor.gruppe})"
            for geraet in self.show.patch.in_gruppe(executor.gruppe):
                alt = ergebnis.get(geraet["id"])
                if executor.flash_seit is not None:
                    alt = alt or Eigenschaften(farbe=(1.0, 1.0, 1.0))
                    ergebnis[geraet["id"]] = alt.kopie(helligkeit=1.0)
                    self.herkunft.setzen(geraet["id"], "helligkeit", name + " Flash")
                elif alt is not None:
                    stufe = 0.0 if executor.stumm else executor.fader
                    ergebnis[geraet["id"]] = alt.kopie(helligkeit=alt.helligkeit * stufe)
                    if stufe < 0.999:
                        self.herkunft.dimmen([geraet["id"]], f"{name} {round(stufe * 100)} %")
        return ergebnis

    def vorschau(self, zustand: dict) -> dict:
        """Was der Programmer zeigen würde. Für Blind und später für die KI."""
        ergebnis, _ = self.programmer.ausgabe(zustand, *self._welt(), self.effekte, self.preset_werte)
        return self._hervorheben(ergebnis)

    def _welt(self) -> tuple:
        return self.show.patch, self.show.buehne, self.show.positionen

    def _zeitcode(self, executor: Executor, jetzt: float, stelle: Optional[float] = None) -> None:
        """Probe ansehen und Song-Start: Der Cue richtet sich nach der Stelle im Song."""
        stelle = self.show.audio.position_s() if stelle is None else stelle
        zeiten = executor.sequenz.get("zeitcode") if executor.sequenz else None
        if stelle is None or not zeiten:
            return
        ziel = max((i for i, z in enumerate(zeiten) if z <= stelle + 0.05), default=0)
        ziel = min(ziel, len(executor.sequenz["cues"]) - 1)     # falls im Pult Cues gelöscht wurden
        if ziel != executor.index:
            executor.gehe_zu(ziel, jetzt)

    def _mib(self, executor: Executor, ziel: dict) -> set:
        """MIB (Move in Black): Wer jetzt dunkel ist und im nächsten Cue leuchtet, bekommt schon jetzt Position,
        Farbe, Gobo und Strahl von dort. Gibt die Geräte zurück, die vorfahren."""
        naechste = executor.index + 1
        if naechste >= len(executor.sequenz["cues"]):
            return set()
        spaeter, _, _ = executor.tracking(*self._welt(), presets=self.preset_werte, bis=naechste)
        vor = set()
        for geraet_id, jetzt in list(ziel.items()):
            dann = spaeter.get(geraet_id)
            if dann is None or jetzt.helligkeit > 0.001 or dann.helligkeit <= 0.001:
                continue
            ziel[geraet_id] = jetzt.kopie(**{f: getattr(dann, f) for f in MIB_FELDER})
            vor.add(geraet_id)
        return vor

    def _zeit_plan(self, cue: dict, ziel: dict, mib: set) -> Optional[dict]:
        """Zeiten je Gerät und Feature: {Gerät: {Feature: (Fade, Delay)}}. Eigene Zeit des Geräts (Fade 0 Thru 3)
        vor Zeit des Features vor Zeit des Cues. None: alles läuft gleich (wie bisher)."""
        je_feature = cue.get("zeiten") or {}
        je_geraet = {}
        for wert in cue.get("werte", []):
            if "zeit_s" in wert or "verzoegerung_s" in wert:
                for geraet in zielgeraete(wert, self.show.patch):
                    je_geraet[geraet["id"]] = (wert.get("zeit_s"), wert.get("verzoegerung_s"))
        if not je_feature and not je_geraet and not mib:
            return None
        basis_zeit, basis_verz = cue.get("zeit_s") or 0.0, cue.get("verzoegerung_s") or 0.0
        plan = {}
        for geraet_id in ziel:
            eigen_zeit, eigen_verz = je_geraet.get(geraet_id, (None, None))
            zeiten = {}
            for feature in ZEIT_FEATURES:
                fz = je_feature.get(feature) or {}
                zeiten[feature] = (eigen_zeit if eigen_zeit is not None else fz.get("zeit_s", basis_zeit),
                                   eigen_verz if eigen_verz is not None else fz.get("verzoegerung_s", basis_verz))
            if geraet_id in mib:                     # erst dunkel werden, dann im Dunkeln hinfahren
                fade, verz = zeiten["dimmer"]
                for feature in ZEIT_FEATURES[1:]:
                    zeiten[feature] = (basis_zeit or 1.0, verz + fade)
            plan[geraet_id] = zeiten
        return plan

    @staticmethod
    def _anteile(zeiten: Optional[dict], seit_go: float, sofort: bool) -> Optional[dict]:
        if zeiten is None:
            return None
        if sofort:
            return dict.fromkeys(ZEIT_FEATURES, 1.0)
        anteile = {}
        for feature, (fade, verz) in zeiten.items():
            t = seit_go - verz
            anteile[feature] = 0.0 if t < 0 else (1.0 if fade <= 0 else min(1.0, t / fade))
        return anteile

    def _executor(self, executor: Executor, zustand: dict, jetzt: float) -> dict:
        if executor.pause_seit is not None:
            jetzt = executor.pause_seit          # Pause: Für die Überblendung steht die Uhr
        if executor.zeitcode == "song":
            song = getattr(self.show, "song", None)
            stelle = song.stelle(jetzt) if song is not None and song.laeuft_auf(executor.nummer) else None
            if stelle is not None:
                self._zeitcode(executor, jetzt, stelle)
        elif executor.zeitcode:
            self._zeitcode(executor, jetzt)
        cue = executor.cue()
        plan = None
        verz = (cue.get("verzoegerung_s") or 0.0) if cue is not None else 0.0
        rate = executor.rate_jetzt()
        if rate != executor.letzte_rate and cue is not None:     # Rate geändert: von hier aus schneller/langsamer
            schon = (jetzt - (executor.start - verz / executor.letzte_rate)) * executor.letzte_rate
            executor.start = jetzt + (verz - schon) / rate
        executor.letzte_rate = rate
        # uhr: Sekunden Cue-Zeit seit Go. Rate macht sie schneller oder langsamer, bei X-Fade schiebt die Hand.
        uhr = (jetzt - (executor.start - verz / rate)) * rate
        if cue is not None:
            ziel, effekte, meldungen = executor.tracking(*self._welt(), presets=self.preset_werte)
            self.meldungen += meldungen
            mib = self._mib(executor, ziel) if executor.sequenz.get("mib") else set()
            for effekt in effekte:
                ziel = self.effekte.anwenden(effekt, ziel)
            zeit = cue.get("zeit_s") or 0.0
            plan = self._zeit_plan(cue, ziel, mib)
            fertig = zeit                            # Folgen erst, wenn auch die längste eigene Zeit fertig ist
            if plan:
                fertig = max(zeit, max(f + d for zeiten in plan.values() for f, d in zeiten.values()) - verz)
            hand = executor.xfade_anteil()
            if hand is not None:
                if verz + fertig <= 0:
                    zeit = fertig = 1.0             # Cue ohne Zeit: Die Hand blendet trotzdem weich
                uhr = hand * (verz + fertig)
            art, warten = naechster_ausloeser(executor.sequenz, executor.index)
            # folgen: wenn dieser Cue fertig ist (Verzögerung + Zeit) und noch warten_s. zeit: warten_s nach Go.
            faellig = fertig + warten if art == "folgen" else warten - verz
            # Läuft die Sequenz nach der Zeit (Song-Start, Probe ansehen), bestimmt nur die Stelle im Song
            # den Cue. Ein Akzent darf dort nicht "Go" auslösen: Im Song-Modus hieße das "nächster Teil".
            # Bei X-Fade von Hand geht es erst weiter, wenn die Hand angekommen ist.
            if (art != "go" and not executor.zeitcode and executor.pause_seit is None and hand is None
                    and uhr - verz >= faellig):
                if executor is self.tasten:
                    executor.go(jetzt)          # Show-Tasten: zum Beispiel vom weißen Schlag in den Drop
                else:
                    self.go(executor.nummer, jetzt)
        else:
            ziel, zeit = {}, 0.0
            if executor.aus_seit is not None and jetzt - executor.aus_seit >= executor.aus_zeit_s:
                executor.aus_seit, executor.vorher = None, {}
                return zustand
        if executor.sofort:
            anteil = 1.0
        elif uhr < verz:
            anteil = 0.0                      # Verzögerung läuft noch
        else:
            anteil = 1.0 if zeit <= 0 else min(1.0, (uhr - verz) / zeit)
        if cue is None:
            anteil = min(1.0, (jetzt - executor.aus_seit) / executor.aus_zeit_s)
        bild = {}
        ltp = {}       # Master: wie weit Farbe/Position schon von unten zum Executor gewechselt sind
        for geraet_id in set(ziel) | set(executor.vorher):
            alt = executor.vorher.get(geraet_id)
            neu = ziel.get(geraet_id)
            je = self._anteile(plan.get(geraet_id), uhr, executor.sofort) if plan else None
            if neu is None:
                neu = alt.kopie(helligkeit=0.0)
                ltp[geraet_id] = 1.0 - anteil         # geht aus: Farbe/Position gehen nach unten zurück
            if je is not None:                         # eigene Zeiten je Feature oder Gerät, MIB
                if alt is None:
                    bild[geraet_id] = neu.kopie(helligkeit=neu.helligkeit * je["dimmer"])
                    ltp[geraet_id] = anteil
                elif self._weg_gesperrt(geraet_id, alt, neu):
                    bild[geraet_id] = mischen_je(alt, neu, je).kopie(
                        pan=neu.pan, tilt=neu.tilt, helligkeit=neu.helligkeit * je["dimmer"])
                else:
                    bild[geraet_id] = mischen_je(alt, neu, je)
                continue
            if alt is None:
                bild[geraet_id] = neu.kopie(helligkeit=neu.helligkeit * anteil)
                ltp[geraet_id] = anteil               # kommt dazu: Farbe/Position mit der Cue-Zeit
            elif self._weg_gesperrt(geraet_id, alt, neu):
                # Kein weicher Schwenk durchs Publikum: direkt hinfahren und dort aufblenden.
                bild[geraet_id] = mischen(alt, neu, anteil).kopie(
                    pan=neu.pan, tilt=neu.tilt, helligkeit=neu.helligkeit * anteil)
            else:
                bild[geraet_id] = mischen(alt, neu, anteil)
        executor.zuletzt = bild
        fader = executor.wirksam()
        ergebnis = dict(zustand)
        if executor.mischung != "ueberblenden":           # Master, X-Fade, Rate: Helligkeit HTP, der Rest LTP
            an = fader > FADER_NULL
            for geraet_id, e in bild.items():
                unten = ergebnis.get(geraet_id, Eigenschaften())
                wechsel = ltp.get(geraet_id, 1.0) if an else 0.0
                if 0 < wechsel < 1 and self._weg_gesperrt(geraet_id, unten, e):
                    wechsel = 1.0                     # kein weicher Schwenk durchs Publikum
                ergebnis[geraet_id] = ueberlagern(unten, e, fader, wechsel)
            return ergebnis
        for geraet_id, e in bild.items():
            unten = ergebnis.get(geraet_id, Eigenschaften(farbe=e.farbe, pan=e.pan, tilt=e.tilt))
            gemischt = mischen(unten, e, fader)
            ergebnis[geraet_id] = gemischt.kopie(gobo=e.gobo if fader > 0.5 else unten.gobo,
                                                 gobo_drehung=e.gobo_drehung if fader > 0.5 else unten.gobo_drehung,
                                                 prisma=e.prisma if fader > 0.5 else unten.prisma,
                                                 farbrad=e.farbrad if fader > 0.5 else unten.farbrad,
                                                 strobo_hz=e.strobo_hz if fader >= 1 else 0.0)
        return ergebnis

    def _weg_gesperrt(self, geraet_id: str, alt: Eigenschaften, neu: Eigenschaften) -> bool:
        if None in (alt.pan, alt.tilt, neu.pan, neu.tilt) or (alt.pan, alt.tilt) == (neu.pan, neu.tilt):
            return False
        pruefer = getattr(self.show, "pruefer", None)
        return pruefer is not None and not pruefer.weg_frei(geraet_id, (alt.pan, alt.tilt), (neu.pan, neu.tilt))

    def quelle_name(self, executor: Executor) -> str:
        """Wie die Werte-Ansicht einen Platz nennt: „Fader 3 · Strophe“, „Song“, „Look-Taste“ …"""
        if executor is self.song_platz:
            name = self.anzeigename(executor)
            return f"Song · {name}" if name else "Song"
        if executor is self.tasten:
            look = next((l["name"] for l in showtasten.LOOKS if l["id"] == self.look), self.look)
            return f"Look-Taste · {look}" if look else "Look-Taste"
        if executor in self.executoren:
            name = self.anzeigename(executor)
            return f"Fader {executor.nummer} · {name}" if name else f"Fader {executor.nummer}"
        return getattr(executor, "quelle", None) or self.anzeigename(executor) or f"Platz {executor.nummer}"

    def anzeigename(self, executor: Executor) -> str:
        if executor.label:
            return executor.label
        if executor.sequenz:
            return executor.sequenz["name"]
        if executor.art == "gruppe":
            return executor.gruppe or ""
        if executor.art == "automatik":
            return "Automatik"
        return f"Speed {executor.speed_nr}" if executor.art == "tempo" else ""

    def executor_info(self, executor: Executor) -> dict:
        """Was die Fader-Leiste über einen Fader wissen muss (ohne die ganze Cue-Liste)."""
        cues = executor.sequenz["cues"] if executor.sequenz else []
        info = {"nummer": executor.nummer, "art": executor.art, "name": self.anzeigename(executor),
                "label": executor.label, "sequenz": executor.sequenz["name"] if executor.sequenz else None,
                "gruppe": executor.gruppe, "index": executor.index, "anzahl": len(cues),
                "fader": round(executor.fader, 3), "flash": executor.flash_seit is not None,
                "stumm": executor.stumm, "song": executor.zeitcode == "song",
                "laeuft": (not executor.stumm if executor.art == "gruppe"
                           else executor.wirksam() > FADER_NULL if executor.art == "automatik"
                           else executor.index >= 0),
                "tasten": self.tasten_fuer(executor), "farbe": executor.farbe,
                "mischung": executor.mischung, "aus_zeit_s": executor.aus_zeit_s,
                "go_auf_eins": executor.go_auf_eins, "wartet": executor.vorgemerkt is not None,
                "pausiert": executor.pause_seit is not None, "temp": executor.temp_seit is not None,
                "swop": executor.swop}
        if executor.art == "sequenz":
            info["rate"] = round(executor.rate_jetzt(), 3)
        if executor.vorgemerkt is not None and executor.sequenz:
            stelle = executor.vorgemerkt["index"]
            info["wartet_nr"] = nr_text(executor.sequenz["cues"][stelle].get("nr", stelle + 1))
        if 0 <= executor.index < len(cues):
            info["cue"] = cues[executor.index]["name"]
            info["cue_nr"] = nr_text(cues[executor.index].get("nr", executor.index + 1))
            # Wie weit die Überblendung ist (Balken unter dem Cue). Verzögerung: 0, Pause: Balken steht.
            dauer = float(cues[executor.index].get("zeit_s") or 0) / executor.rate_jetzt()
            uhr = executor.pause_seit if executor.pause_seit is not None else time.monotonic()
            hand = executor.xfade_anteil()
            info["blende"] = (round(hand, 2) if hand is not None else 1.0 if dauer <= 0 or executor.sofort
                              else round(max(0.0, min(1.0, (uhr - executor.start) / dauer)), 2))
        if cues:
            stelle = executor.index + 1 if executor.index + 1 < len(cues) else 0
            info["naechster"] = cues[stelle]["name"]
            info["naechster_nr"] = nr_text(cues[stelle].get("nr", stelle + 1))
        if executor.art == "tempo":
            info["faktor"] = round(tempo_faktor(executor.fader), 2)
            info["speed"] = executor.speed_nr
            info["bpm"] = round(self.speed[executor.speed_nr].tempo(self.musik_bpm), 1)
        return info

    def status(self) -> dict:
        try:
            haupt = self.executor(self.haupt + 1)
        except ValueError:
            haupt = self.executoren[0]
        return {
            "haupt": self.haupt + 1, "blind": self.programmer.blind, "auswahl": self.auswahl,
            "programmer": {"werte": self.programmer.werte, "effekte": self.programmer.effekte},
            "executoren": [self.executor_info(e) for e in self.executoren],
            "song_platz": self.executor_info(self.song_platz),
            "automatik": self.executor_info(self.automatik_executor()),
            "haupt_info": self.executor_info(haupt),
            "haupt_cues": [c["name"] for c in haupt.sequenz["cues"]] if haupt.sequenz else [],
            "haupt_nrs": [nr_text(c.get("nr", i + 1)) for i, c in enumerate(haupt.sequenz["cues"])] if haupt.sequenz else [],
            "seite": self.seite, "seiten": SEITEN, "pro_seite": PRO_SEITE, "seiten_namen": list(self.seiten_namen),
            "grand": round(self.grand, 3), "highlight": self.highlight, "oops": len(self.oops),
            "oops_liste": self.oops_liste(), "solo": self.solo,
            "aufnahme_schritte": (len(self.programmer.effekte[self.programmer.aufnahme()]["schritte"])
                                  if self.programmer.aufnahme() is not None else 0),
            "einstellungen": dict(self.einstellungen),
            "presets": [{"nummer": i, "name": p["name"], "art": p["art"], "nr": p["nr"], "kennung": pr.kennung(p["art"], p["nr"]),
                         **({"farbe": next(iter(p["werte"].values())).get("farbe")} if p["art"] == "farbe" else {})}
                        for i, p in enumerate(self.presets)],
            "effekt_tempo": round(self.effekte.faktor, 2) if self.effekte else 1.0,
            "speed": self.speed_info(), "matricks": dict(self.matricks), "matricks_kurz": mx.kurz(self.matricks),
            "ziel": self.ziel_geraete(), "align": self.align, "world": self.world_info(), "filter": self.filter_info(),
            "makro": self.makro.info() if self.makro is not None else None, "aufnahme": self.aufnahme_info(),
            "timecode": self.timecode.info() if self.timecode is not None else None,
            "tasten": {"look": self.look if self.tasten.index >= 0 else None, "farbe_1": self.farbe_1,
                       "farbe_2": self.farbe_2, "halten": {a: s is not None for a, s in self.halten.items()},
                       "tempo_quelle": self.tempo_quelle,
                       "tempo_getippt": round(self.tempo_getippt, 1) if self.tempo_getippt else None},
        }
