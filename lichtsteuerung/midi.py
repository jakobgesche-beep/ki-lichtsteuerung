"""MIDI: echte Fader und Tasten (zum Beispiel ein Akai APC mini) und der Takt vom Schlagzeug (MIDI-Clock).

    Controller   Ein MIDI-Gerät am USB. Jeder Regler und jede Taste kann eine Aufgabe bekommen: Fader 1 bis 10
                 der aktuellen Seite, Grand Master, Go+/Go-/Flash/Aus eines Faders, Look-Tasten, Halte-Tasten
                 (Weiß voll, Strobo, Dunkel), Blackout, Tap, Nächster Teil, Teil zurück, Seite.
                 Am einfachsten mit "Lernen": Aufgabe anklicken, dann am Gerät den Regler bewegen oder die
                 Taste drücken. Für drei bekannte Geräte gibt es eine fertige Belegung (ohne Gerät gebaut,
                 darum "ungeprüft": Lernen geht immer).
    Fader        Ein echter Fader fängt erst, wenn er am Wert der Software vorbeikommt (wie an großen Pulten).
                 So springt nach einem Seitenwechsel oder nach der Maus nichts.
    MIDI-Clock   Schickt die Band einen Click (24 Schläge pro Viertel), laufen alle Effekte genau in diesem Tempo
                 und auf diesen Schlägen. Tippen (Tap) geht trotzdem immer vor. Kommt 2 s lang kein Clock mehr,
                 gilt wieder das gehörte Tempo.

    Art          Jede Taste hat eine Art: Drücken (einmal auslösen), Halten (nur solange gedrückt) oder Umschalten
                 (ein Druck an, der nächste aus). Welche Arten gehen, hängt an der Aufgabe (Tap geht nur „Drücken“).
    Gesang       Tasten können das Gesang-Programm schalten (stumm, Clean, Effekte aus, Hall, Echo, Szene laden).
                 Das geht über einen eigenen Faden (gesang.py) – die Taste wartet nie auf Gesang.
    Tastatur     Bei einem Keyboard (Akai LPK25) zeigt die MIDI-Seite die Tasten als Bild; jede Taste anklicken und
                 frei belegen. „Tiefste Taste festlegen“ verschiebt die ganze Belegung mit.
    Pult         Wie am grandMA: Fader wählen, dann springen die Cue-Tasten (Taste 1 = 1. Cue …) in seiner Cue-Liste;
                 Go+, Go−, Pause, Aus für den gewählten Fader; Store, Update, Clear, Oops. Fader-Aufgaben gelten für
                 die aktuelle Seite – oder „fest“ für immer denselben Fader (zum Beispiel „#12“), egal welche Seite.
    Vorher       Eine fertige Belegung laden oder alles löschen merkt die Belegung von vorher: ein Knopf holt sie zurück.
    Rückmeldung  Geräte mit Lämpchen und Motorfadern (Behringer X-Touch, APC mini …) bekommen den Stand zurück: Die Taste
                 leuchtet, solange ihr Fader läuft (Look an, Fader gewählt, Cue aktiv …), Motorfader fahren nach einem
                 Seitenwechsel mit. Gesendet wird auf derselben Taste / demselben Regler, den das Gerät schickt – darum
                 geht es auch mit selbst gelernten Tasten. „An“ = Wert 127, „Behringer“ = Wert 1. Ohne Gerät: nichts.

Die Belegung liegt in cues/midi.json (kommt in jede Sicherung). Wird das Gerät abgesteckt, verbindet sich
das Programm von selbst wieder, sobald es zurück ist. Ohne MIDI-Gerät tut dieses Modul nichts.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from collections import deque
from typing import Optional

from . import daten, gesang, showtasten
from .cues import nr_text
from .pult import ANZAHL_EXECUTOREN, PRO_SEITE

try:                                         # fehlt die Bibliothek, geht alles andere trotzdem
    import rtmidi
except Exception:                            # pragma: no cover - nur ohne python-rtmidi
    rtmidi = None

FANGEN = 0.04                                # so nah am Wert der Software fängt ein Fader sofort
RUECKMELDUNGEN = {"aus": "Aus", "an": "An (Lämpchen mit Wert 127)", "behringer": "An, Behringer X-Touch (Wert 1)"}
RUECKMELDEN_S = 0.1                          # so oft wird der Stand ans Gerät geschickt (nur Änderungen)
SELBST_BEWEGT_S = 0.6                        # so lange nach einer Bewegung am Gerät fährt der Motorfader nicht dagegen
CLOCK_PRO_VIERTEL = 24
CLOCK_WEG_S = 2.0
PRUEFEN_S = 2.0                              # so oft wird nach dem Gerät gesehen (abgesteckt, wieder da?)


MODI = {"druecken": "Drücken", "halten": "Halten", "umschalten": "Umschalten"}
DRUECKEN = ("druecken",)
HALTEN_ZUERST = ("halten", "umschalten")
UMSCHALTEN_ZUERST = ("umschalten", "halten")
ALLE_MODI = ("druecken", "halten", "umschalten")
REGLER = re.compile(r"(note|cc):(\*|[1-9]|1[0-6]):(\d{1,2}|1[01]\d|12[0-7])")
FARB_NAMEN = {"rot": "Rot", "orange": "Orange", "gelb": "Gelb", "gruen": "Grün", "cyan": "Cyan", "blau": "Blau",
              "lila": "Lila", "pink": "Pink", "weiss": "Weiß", "warmweiss": "Warmweiß"}
TASTATUR_TASTEN = 25
CUE_TASTEN = 20                              # Cue-Tasten 1 bis 20 (das LPK25 hat 25 Tasten)
FEST = re.compile(r"(go|zurueck|flash|aus|toggle|waehlen|fader):#(\d{1,2})")   # fester Fader, egal welche Seite
FEST_NAMEN = {"go": "Go+", "zurueck": "Go−", "flash": "Flash", "aus": "Aus", "toggle": "An/Aus", "waehlen": "Wählen"}


def aufgaben(gesang_linien: Optional[list] = None, szenen=(), positionen=()) -> list:
    """Alle Aufgaben, die ein Regler oder eine Taste bekommen kann: Schlüssel, Name, Art (regler/taste), Gruppe und
    die möglichen Arten zu drücken (die erste ist die übliche). Gesang-Linien, -Szenen und Positionen kommen von außen."""
    liste = []

    def dazu(schluessel, name, gruppe, modi=DRUECKEN, art="taste"):
        liste.append({"schluessel": schluessel, "name": name, "art": art, "gruppe": gruppe, "modi": list(modi)})

    for look in showtasten.LOOKS:
        dazu(f"look:{look['id']}", f"Look {look['taste']}: {look['name']}", "Looks", ALLE_MODI)
    dazu("look:aus", "Look aus", "Looks")
    for art, name in showtasten.HALTEN.items():
        dazu(f"halten:{art}", f"Halten: {name}", "Halten und Not", HALTEN_ZUERST)
    dazu("blackout", "Blackout", "Halten und Not", UMSCHALTEN_ZUERST)
    dazu("override:warmweiss", "Warmweiß (Notlicht)", "Halten und Not", UMSCHALTEN_ZUERST)
    dazu("override:strobo_aus", "Strobo sperren", "Halten und Not", UMSCHALTEN_ZUERST)
    dazu("override:pause", "Automatik anhalten", "Halten und Not", UMSCHALTEN_ZUERST)
    dazu("tap", "Tap (Tempo tippen)", "Show")
    dazu("go:haupt", "Go+ (letzter Fader, wie Leertaste)", "Show")
    dazu("teil_vor", "Song: Nächster Teil jetzt", "Show")
    dazu("teil_zurueck", "Song: Teil zurück", "Show")
    dazu("song:los", "Song: Jetzt los (Einsatz)", "Show")
    dazu("song:vorschlag", "Song: „Klingt nach …“ starten", "Show")
    dazu("song:stopp", "Song stoppen", "Show")
    dazu("seite:+", "Fader-Seite weiter", "Show")
    dazu("seite:-", "Fader-Seite zurück", "Show")
    dazu("zurueck:haupt", "Go− (gewählter Fader, wie Pfeil links)", "Show")
    dazu("pause:haupt", "Pause (gewählter Fader: Überblendung anhalten / weiter)", "Show")
    dazu("aus:haupt", "Aus (gewählter Fader)", "Show")
    for k in range(1, CUE_TASTEN + 1):
        dazu(f"cue:{k}", f"Cue-Taste {k}: der {k}. Cue des gewählten Faders", "Cue-Tasten")
    dazu("pult:store", "Store: neuer Cue auf dem gewählten Fader", "Programmieren")
    dazu("pult:update", "Update: laufenden Cue des gewählten Faders ändern", "Programmieren")
    dazu("pult:clear", "Clear: Programmer leeren", "Programmieren")
    dazu("pult:oops", "Oops: rückgängig", "Programmieren")
    namen = list(gesang_linien or [])
    for n in range(1, gesang.LINIEN + 1):
        linie = namen[n - 1] if n <= len(namen) and namen[n - 1] else f"Linie {n}"
        for schalter, (_feld, name) in gesang.SCHALTER.items():
            dazu(f"gesang:{schalter}:{n}", f"Gesang {linie}: {name}", "Gesang", UMSCHALTEN_ZUERST)
    dazu("gesang:alle_stumm", "Gesang: alle stumm", "Gesang", UMSCHALTEN_ZUERST)
    for name in szenen:
        dazu(f"gesang:szene:{name}", f"Gesang-Szene: {name}", "Gesang")
    for name in positionen:
        dazu(f"spot:{name}", f"Spot auf {name}", "Moving Heads", ("umschalten", "halten", "druecken"))
    dazu("spot:aus", "Spot aus", "Moving Heads")
    for farbe, name in FARB_NAMEN.items():
        dazu(f"farbe1:{farbe}", f"Farbe 1: {name}", "Farben")
    for farbe, name in FARB_NAMEN.items():
        dazu(f"farbe2:{farbe}", f"Farbe 2: {name}", "Farben")
    # Fader auf einem Regler: folgt ihm. Auf einer Taste: Halten (100 %, beim Loslassen zurück) oder Umschalten.
    dazu("grand", "Grand Master", "Fader", HALTEN_ZUERST, art="regler")
    for n in range(1, 11):
        dazu(f"fader:{n}", f"Fader {n}", "Fader", HALTEN_ZUERST, art="regler")
    for n in range(1, 11):
        dazu(f"go:{n}", f"Go+ Fader {n}", "Fader")
        dazu(f"zurueck:{n}", f"Go- Fader {n}", "Fader")
        dazu(f"flash:{n}", f"Flash Fader {n}", "Fader", HALTEN_ZUERST)
        dazu(f"aus:{n}", f"Aus Fader {n}", "Fader")
        dazu(f"toggle:{n}", f"An/Aus Fader {n}", "Fader")
        dazu(f"waehlen:{n}", f"Fader {n} wählen (für Go und Cue-Tasten)", "Fader")
    return liste


def dynamisch(aufgabe: str) -> Optional[dict]:
    """Aufgaben mit einem Namen darin (Gesang-Szene, Spot auf Position): gelten auch, wenn Gesang gerade nicht läuft
    oder die Liste noch nicht da ist. Gibt den Katalog-Eintrag oder None."""
    if aufgabe.startswith("gesang:szene:") and 0 < len(aufgabe) - 13 <= 40:
        return {"schluessel": aufgabe, "name": f"Gesang-Szene: {aufgabe[13:]}", "art": "taste", "gruppe": "Gesang",
                "modi": list(DRUECKEN)}
    if aufgabe.startswith("spot:") and aufgabe != "spot:aus" and 0 < len(aufgabe) - 5 <= 60:
        return {"schluessel": aufgabe, "name": f"Spot auf {aufgabe[5:]}", "art": "taste", "gruppe": "Moving Heads",
                "modi": ["umschalten", "halten", "druecken"]}
    treffer = FEST.fullmatch(aufgabe)
    if treffer and 1 <= int(treffer.group(2)) <= ANZAHL_EXECUTOREN:
        art, n = treffer.groups()
        if art == "fader":
            return {"schluessel": aufgabe, "name": f"Fader {n} (fest, jede Seite)", "art": "regler",
                    "gruppe": "Fader fest", "modi": list(HALTEN_ZUERST)}
        return {"schluessel": aufgabe, "name": f"{FEST_NAMEN[art]} Fader {n} (fest, jede Seite)", "art": "taste",
                "gruppe": "Fader fest", "modi": list(HALTEN_ZUERST if art == "flash" else DRUECKEN)}
    return None


def _apc_mini() -> dict:
    belegung = {f"cc:*:{48 + i}": f"fader:{i + 1}" for i in range(8)}
    belegung["cc:*:56"] = "grand"
    for i in range(8):                                   # Raster: unterste Reihe Go+, darüber Flash, darüber Aus
        belegung[f"note:*:{i}"] = f"go:{i + 1}"
        belegung[f"note:*:{8 + i}"] = f"flash:{i + 1}"
        belegung[f"note:*:{16 + i}"] = f"aus:{i + 1}"
    for i, look in enumerate(showtasten.LOOKS[:8]):      # oberste Reihe: Looks 1 bis 8
        belegung[f"note:*:{56 + i}"] = f"look:{look['id']}"
    zweite = [f"look:{showtasten.LOOKS[8]['id']}", "look:aus", "halten:flash", "halten:strobo", "halten:dunkel",
              "blackout", "tap", "go:haupt"]
    for i, aufgabe in enumerate(zweite):                 # zweite Reihe von oben
        belegung[f"note:*:{48 + i}"] = aufgabe
    for start in (82, 112):                              # Tasten rechts (mk1: 82-89, mk2: 112-119)
        for i, aufgabe in enumerate(["teil_vor", "teil_zurueck", "seite:+", "seite:-"]):
            belegung[f"note:*:{start + i}"] = aufgabe
    return belegung


def _nanokontrol2() -> dict:
    belegung = {f"cc:*:{i}": f"fader:{i + 1}" for i in range(8)}
    belegung["cc:*:23"] = "grand"                        # der achte Drehregler
    for i in range(8):
        belegung[f"cc:*:{32 + i}"] = f"flash:{i + 1}"    # S
        belegung[f"cc:*:{48 + i}"] = f"go:{i + 1}"       # M
        belegung[f"cc:*:{64 + i}"] = f"aus:{i + 1}"      # R
    belegung.update({"cc:*:58": "teil_zurueck", "cc:*:59": "teil_vor", "cc:*:46": "tap", "cc:*:43": "seite:-",
                     "cc:*:44": "seite:+", "cc:*:41": "go:haupt", "cc:*:42": "look:aus", "cc:*:45": "blackout"})
    return belegung


def _xtouch_compact() -> dict:
    """Behringer X-Touch Compact im Standard-Modus, Ebene A: Fader 1–8 und der Haupt-Fader (Motorfader: CC 1–9).
    Die Tasten bitte mit „Lernen“ belegen – ihre Lämpchen leuchten dann auf derselben Taste."""
    belegung = {f"cc:*:{1 + i}": f"fader:{i + 1}" for i in range(8)}
    belegung["cc:*:9"] = "grand"
    return belegung


def _xtouch_mini() -> dict:
    belegung = {f"cc:*:{1 + i}": f"fader:{i + 1}" for i in range(8)}   # Drehregler (Ebene A)
    belegung["cc:*:9"] = "grand"                                       # der Fader
    for i in range(8):
        belegung[f"note:*:{8 + i}"] = f"go:{i + 1}"                     # obere Tastenreihe
        belegung[f"note:*:{16 + i}"] = f"flash:{i + 1}"                 # untere Tastenreihe
    return belegung


LPK25_TIEFSTE = 48                          # vermutlich C ganz links ab Werk; sonst „Tiefste Taste festlegen“


def lpk25_plan() -> list:
    """Akai LPK25 (25 Tasten): (Abstand zur tiefsten Taste, Aufgabe). Weiße Tasten links Looks 1–7, rechts Looks 8/9,
    Look aus, Tap, Go+, Teil zurück, Nächster Teil, ganz rechts allein Blackout. Schwarze Tasten: Halten
    (Weiß voll, Strobo, Dunkel) – in beiden Oktaven, damit jede Hand sie erreicht."""
    looks = [look["id"] for look in showtasten.LOOKS]
    weiss_unten = [0, 2, 4, 5, 7, 9, 11]
    plan = [(abstand, f"look:{looks[i]}") for i, abstand in enumerate(weiss_unten)]
    plan += [(12, f"look:{looks[7]}"), (14, f"look:{looks[8]}"), (16, "look:aus"), (17, "tap"), (19, "go:haupt"),
             (21, "teil_zurueck"), (23, "teil_vor"), (24, "blackout")]
    for start in (0, 12):
        plan += [(start + 1, "halten:flash"), (start + 3, "halten:strobo"), (start + 6, "halten:dunkel")]
    return sorted(plan)


def _lpk25(tiefste: int = LPK25_TIEFSTE) -> dict:
    return {f"note:*:{tiefste + abstand}": aufgabe for abstand, aufgabe in lpk25_plan() if 0 <= tiefste + abstand <= 127}


def lpk25_pult_plan() -> list:
    """Akai LPK25 als Pult-Flügel: weiße Tasten = Cue 1–10 des gewählten Faders, schwarze = Fader 1–10 wählen
    (Seite), rechts Pause, Go−, Go+, Tap und ganz rechts allein Blackout."""
    weiss = [0, 2, 4, 5, 7, 9, 11, 12, 14, 16]
    schwarz = [1, 3, 6, 8, 10, 13, 15, 18, 20, 22]
    plan = [(abstand, f"cue:{i + 1}") for i, abstand in enumerate(weiss)]
    plan += [(abstand, f"waehlen:{i + 1}") for i, abstand in enumerate(schwarz)]
    plan += [(17, "pause:haupt"), (19, "zurueck:haupt"), (21, "go:haupt"), (23, "tap"), (24, "blackout")]
    return sorted(plan)


def _lpk25_pult(tiefste: int = LPK25_TIEFSTE) -> dict:
    return {f"note:*:{tiefste + abstand}": aufgabe for abstand, aufgabe in lpk25_pult_plan() if 0 <= tiefste + abstand <= 127}


VORLAGEN = {
    "apc_mini": ("Akai APC mini (mk1 und mk2)", _apc_mini),
    "nanokontrol2": ("Korg nanoKONTROL2", _nanokontrol2),
    "xtouch_mini": ("Behringer X-Touch Mini", _xtouch_mini),
    "lpk25": ("Akai LPK25 (Mini-Keyboard): Looks und Show-Tasten", _lpk25),
    "lpk25_pult": ("Akai LPK25 als Pult: Cue-Tasten, Fader wählen, GO", _lpk25_pult),
    "xtouch_compact": ("Behringer X-Touch Compact (Motorfader; Tasten mit Lernen)", _xtouch_compact),
}
VORLAGEN_RUECKMELDUNG = {"xtouch_mini": "behringer", "xtouch_compact": "behringer", "apc_mini": "an"}
KEYBOARD_VORLAGEN = ("lpk25", "lpk25_pult")
TIEFSTE_LERNEN = "@tiefste"                   # besondere Lern-Aufgabe: nächste Taste = tiefste Taste der LPK25-Belegung


class MidiClock:
    """Tempo und Schläge aus dem MIDI-Clock (24 Takte pro Viertel)."""

    def __init__(self):
        self.ticks: deque = deque(maxlen=2 * CLOCK_PRO_VIERTEL + 1)
        self.zaehler = 0
        self._start = False
        self._beat = False
        self.laeuft = False

    def tick(self, jetzt: float) -> None:
        self.ticks.append(jetzt)
        if self._start:
            self._start, self.zaehler, self._beat = False, 1, True    # erster Clock nach Start: Schlag 1
            return
        self.zaehler += 1
        if (self.zaehler - 1) % CLOCK_PRO_VIERTEL == 0:
            self._beat = True

    def start(self) -> None:
        self._start, self.laeuft = True, True

    def weiter(self) -> None:
        self.laeuft = True

    def stopp(self) -> None:
        self.laeuft = False

    def bpm(self, jetzt: float) -> Optional[float]:
        if len(self.ticks) < CLOCK_PRO_VIERTEL // 2 or jetzt - self.ticks[-1] > CLOCK_WEG_S:
            return None
        pro_tick = (self.ticks[-1] - self.ticks[0]) / (len(self.ticks) - 1)
        if pro_tick <= 0:
            return None
        bpm = 60.0 / (pro_tick * CLOCK_PRO_VIERTEL)
        return round(bpm, 1) if 30.0 <= bpm <= 300.0 else None

    def beat_abholen(self) -> bool:
        beat, self._beat = self._beat, False
        return beat


class Midi:
    def __init__(self, show):
        self.show = show
        self.pfad = show.pfade.sequenzen.parent / "midi.json"
        roh = daten.lese_json_sicher(self.pfad, {}) or {}
        self.belegung: dict = {str(k): str(v) for k, v in (roh.get("belegung") or {}).items()}
        self.geraet: Optional[str] = roh.get("geraet") or None       # gewünschtes Gerät (Name)
        self.clock_an = bool(roh.get("clock", True))
        self.modus: dict = {str(k): str(v) for k, v in (roh.get("modus") or {}).items() if v in MODI}   # nur wenn nicht üblich
        tastatur = roh.get("tastatur") or {}
        self.tastatur_tiefste: Optional[int] = tastatur.get("tiefste") if isinstance(tastatur.get("tiefste"), int) else None
        if self.tastatur_tiefste is None and "tastatur" not in roh:
            self.tastatur_tiefste = self.lpk25_tiefste() or self._tastatur_raten()   # Belegung von vor 2.5.14
        self.rueckmeldung = roh.get("rueckmeldung") if roh.get("rueckmeldung") in RUECKMELDUNGEN else "aus"
        self._ausgang = None                  # MIDI-Ausgang zum Gerät (Lämpchen, Motorfader)
        self._gesendet: dict = {}             # Regler -> zuletzt geschickter Wert
        self._bewegt: dict = {}               # Regler -> wann das Gerät ihn zuletzt bewegt hat
        vorher = roh.get("vorher")
        self.vorher: Optional[dict] = vorher if isinstance(vorher, dict) and isinstance(vorher.get("belegung"), dict) else None
        self.meldung: Optional[dict] = None   # Rückmeldung einer Taste (Gesang geschaltet, Fehler …)
        self.gedrueckt: set = set()           # Tasten, die gerade unten sind (fürs Tastenbild)
        self._vorher: dict = {}               # Look-Taste „Halten“: welcher Look vorher lief
        self._spot: Optional[tuple] = None    # (Position, Punkt), den eine Taste zuletzt gesetzt hat
        self._fader_vorher: dict = {}         # Fader auf einer Taste: (Fader-Nummer, Wert vor dem Drücken)
        self.verbunden: Optional[str] = None
        self.fehler: Optional[str] = None if rtmidi else "Die MIDI-Bibliothek fehlt in diesem Programm."
        self.lernen: Optional[str] = None
        self.zuletzt: Optional[dict] = None
        self.clock = MidiClock()
        self._eingang = None
        self._liste = None
        self._gefangen: dict = {}            # Regler -> (Aufgabe, Seite, zuletzt gesetzter Wert)
        self._letzter: dict = {}             # Regler -> letzter Wert vom Gerät
        self._sperre = threading.Lock()
        self._stopp = threading.Event()

    # --- Gerät ---------------------------------------------------------------

    def geraete(self) -> list:
        if rtmidi is None:
            return []
        try:
            if self._liste is None:
                self._liste = rtmidi.MidiIn()
            return [name for name in self._liste.get_ports() if "Lichtsteuerung" not in name]
        except Exception as fehler:
            self.fehler = f"MIDI-Geräte lassen sich nicht abfragen: {fehler}"
            return []

    def starten(self) -> None:
        """Eigener Thread: verbindet sich mit dem gewünschten Gerät und bleibt dran (abstecken, wieder anstecken)."""
        if rtmidi is None:
            return
        threading.Thread(target=self._wachen, name="MIDI", daemon=True).start()
        threading.Thread(target=self._rueckmelden_schleife, name="MIDI-Rückmeldung", daemon=True).start()

    def stoppen(self) -> None:
        self._stopp.set()
        self._schliessen()

    def _wachen(self) -> None:
        while not self._stopp.is_set():
            try:
                self._verbinden()
            except Exception:
                logging.exception("MIDI")
            self._stopp.wait(PRUEFEN_S)

    def _verbinden(self) -> None:
        with self._sperre:
            if not self.geraet:
                if self.verbunden:
                    self._schliessen()
                return
            vorhanden = self.geraete()
            if self.verbunden == self.geraet and self.geraet in vorhanden:
                return
            if self.verbunden and self.geraet not in vorhanden:
                self._schliessen()
                self.fehler = f"„{self.geraet}“ ist nicht mehr da (abgesteckt?). Sobald es zurück ist, geht es weiter."
                return
            if self.geraet in vorhanden:
                self._schliessen()
                eingang = rtmidi.MidiIn()
                eingang.ignore_types(sysex=True, timing=False, active_sense=True)     # Clock (timing) brauchen wir
                eingang.open_port(vorhanden.index(self.geraet))
                eingang.set_callback(self._nachricht)
                self._eingang, self.verbunden, self.fehler = eingang, self.geraet, None
                self._ausgang_oeffnen()
            elif not self.verbunden:
                self.fehler = f"„{self.geraet}“ ist nicht angeschlossen."

    def _ausgang_oeffnen(self) -> None:
        """Der Ausgang mit demselben Namen (für Lämpchen und Motorfader). Fehlt er, geht alles andere trotzdem."""
        try:
            ausgang = rtmidi.MidiOut()
            namen = ausgang.get_ports()
            if self.geraet in namen:
                ausgang.open_port(namen.index(self.geraet))
                self._ausgang, self._gesendet = ausgang, {}
        except Exception:
            logging.exception("MIDI-Ausgang")

    def _schliessen(self) -> None:
        ausgang, self._ausgang = self._ausgang, None
        if ausgang is not None:
            try:
                ausgang.close_port()
            except Exception:
                logging.exception("MIDI-Ausgang schließen")
        eingang, self._eingang, self.verbunden = self._eingang, None, None
        if eingang is not None:
            try:
                eingang.cancel_callback()
                eingang.close_port()
            except Exception:
                logging.exception("MIDI schließen")

    def geraet_waehlen(self, name: Optional[str]) -> None:
        if name and rtmidi is None:
            raise ValueError("Die MIDI-Bibliothek fehlt in diesem Programm.")
        with self._sperre:
            self.geraet = name or None
            self.fehler = None
        self._speichern()
        threading.Thread(target=self._verbinden, daemon=True).start()

    # --- Belegung -------------------------------------------------------------

    def _speichern(self) -> None:
        daten.schreibe_json(self.pfad, {"geraet": self.geraet, "clock": self.clock_an, "belegung": self.belegung,
                                        "modus": self.modus, "tastatur": {"tiefste": self.tastatur_tiefste},
                                        "vorher": self.vorher, "rueckmeldung": self.rueckmeldung})

    def _vorher_merken(self) -> None:
        """Vor dem Ersetzen (Vorlage, alles löschen): die jetzige Belegung merken – ein Knopf holt sie zurück."""
        if self.belegung:
            self.vorher = {"belegung": dict(self.belegung), "modus": dict(self.modus), "tiefste": self.tastatur_tiefste}

    def vorher_zurueck(self) -> None:
        """Die Belegung von vor der Vorlage zurückholen. Die jetzige wird dafür gemerkt (nochmal = wieder zurück)."""
        if not self.vorher:
            raise ValueError("Es gibt keine Belegung von vorher.")
        alt = self.vorher
        self.vorher = None
        self._vorher_merken()
        self.belegung = {str(k): str(v) for k, v in alt["belegung"].items() if REGLER.fullmatch(str(k))}
        self.modus = {str(k): str(v) for k, v in (alt.get("modus") or {}).items() if v in MODI}
        tiefste = alt.get("tiefste")
        self.tastatur_tiefste = tiefste if isinstance(tiefste, int) else None
        self._gefangen = {}
        self._speichern()

    def vorlage_laden(self, name: str) -> None:
        if name not in VORLAGEN:
            raise ValueError("Diese Vorlage gibt es nicht.")
        self._vorher_merken()
        if name in KEYBOARD_VORLAGEN:
            # Steht die tiefste Taste schon fest (Keyboard auf einer anderen Oktave), gilt sie auch für die Vorlage
            self.tastatur_tiefste = self.tastatur_tiefste if self.tastatur_tiefste is not None else LPK25_TIEFSTE
            self.belegung = VORLAGEN[name][1](self.tastatur_tiefste)
        else:
            self.belegung, self.tastatur_tiefste = VORLAGEN[name][1](), None
        self.modus, self._gefangen = {}, {}
        self.rueckmeldung, self._gesendet = VORLAGEN_RUECKMELDUNG.get(name, "aus"), {}
        self._speichern()

    # --- Freie Belegung ----------------------------------------------------------

    def katalog(self) -> list:
        """Alle Aufgaben mit den Namen von jetzt (Gesang-Linien und -Szenen, Positionen)."""
        g = getattr(self.show, "gesang", None)
        return aufgaben(g.linien_namen() if g else None, list(g.szenen_namen) if g else [],
                        list((getattr(self.show, "positionen", None) or {}).keys()))

    def eintrag(self, aufgabe: str, katalog: Optional[list] = None) -> Optional[dict]:
        for a in katalog or self.katalog():
            if a["schluessel"] == aufgabe:
                return a
        return dynamisch(aufgabe)

    def modus_von(self, regler: str, aufgabe: str) -> str:
        eintrag = self.eintrag(aufgabe) or {"modi": ["druecken"]}
        modus = self.modus.get(regler)
        return modus if modus in eintrag["modi"] else eintrag["modi"][0]

    def belegen(self, regler: str, aufgabe: Optional[str], modus: Optional[str] = None) -> None:
        """Eine Taste (oder einen Regler) frei belegen: Aufgabe und Art (Drücken/Halten/Umschalten). Ohne Aufgabe: leer."""
        if not REGLER.fullmatch(regler or ""):
            raise ValueError("Diese Taste gibt es nicht.")
        if not aufgabe:
            self.belegung.pop(regler, None)
            self.modus.pop(regler, None)
        else:
            eintrag = self.eintrag(aufgabe)
            if eintrag is None:
                raise ValueError("Diese Aufgabe gibt es nicht.")
            modus = modus or eintrag["modi"][0]
            if modus not in eintrag["modi"]:
                raise ValueError(f"„{MODI.get(modus, modus)}“ geht bei dieser Aufgabe nicht.")
            art, kanal, nummer = regler.split(":")
            if kanal == "*":                        # sonst gewänne eine alte Belegung mit festem Kanal
                for k in range(1, 17):
                    self.belegung.pop(f"{art}:{k}:{nummer}", None)
                    self.modus.pop(f"{art}:{k}:{nummer}", None)
            self.belegung[regler] = aufgabe
            if modus == eintrag["modi"][0]:
                self.modus.pop(regler, None)
            else:
                self.modus[regler] = modus
        self._gefangen.pop(regler, None)
        self._speichern()

    def tastatur_setzen(self, tiefste: Optional[int]) -> None:
        """Tastenbild an (tiefste Taste) oder aus (None). Ändert die Belegung nicht."""
        if tiefste is not None and not (isinstance(tiefste, int) and 0 <= tiefste <= 127 - TASTATUR_TASTEN + 1):
            raise ValueError("Diese Taste gibt es nicht.")
        self.tastatur_tiefste = tiefste
        self._speichern()

    def _tiefste_gelernt(self, nummer: int) -> None:
        """„Tiefste Taste festlegen“: Gibt es schon ein Tastenbild, wandert die ganze Belegung der Tasten mit
        (eigene Belegung bleibt). Sonst kommt die LPK25-Belegung ab dieser Taste."""
        alt = self.tastatur_tiefste
        if alt is None:
            self.belegung, self.modus = _lpk25(nummer), {}
        else:
            schieben = nummer - alt

            def neu(regler: str) -> Optional[str]:
                art, kanal, n = regler.split(":")
                if art != "note":
                    return regler
                ziel = int(n) + schieben
                return f"note:{kanal}:{ziel}" if 0 <= ziel <= 127 else None

            self.belegung = {neu(r): a for r, a in self.belegung.items() if neu(r)}
            self.modus = {neu(r): m for r, m in self.modus.items() if neu(r)}
        self.tastatur_tiefste, self._gefangen = nummer, {}
        self._speichern()

    def lernen_starten(self, aufgabe: Optional[str]) -> None:
        if aufgabe and aufgabe != TIEFSTE_LERNEN and self.eintrag(aufgabe) is None:
            raise ValueError("Diese Aufgabe gibt es nicht.")
        self.lernen = aufgabe or None

    def aufgabe_loeschen(self, aufgabe: str) -> None:
        self.belegung = {regler: a for regler, a in self.belegung.items() if a != aufgabe}
        self.modus = {regler: m for regler, m in self.modus.items() if regler in self.belegung}
        self._speichern()

    def alles_loeschen(self) -> None:
        self._vorher_merken()
        self.belegung, self.modus, self._gefangen = {}, {}, {}
        self._speichern()

    def clock_setzen(self, an: bool) -> None:
        self.clock_an = bool(an)
        self._speichern()

    # --- Nachrichten vom Gerät (MIDI-Thread) ----------------------------------------

    def _nachricht(self, ereignis, _daten=None) -> None:
        try:
            nachricht, _abstand = ereignis
            self.verarbeiten(list(nachricht), time.monotonic())
        except Exception:
            logging.exception("MIDI-Nachricht")

    def verarbeiten(self, nachricht: list, jetzt: float) -> None:
        if not nachricht:
            return
        status = nachricht[0]
        if status == 0xF8:
            self.clock.tick(jetzt)
            return
        if status == 0xFA:
            self.clock.start()
            return
        if status == 0xFB:
            self.clock.weiter()
            return
        if status == 0xFC:
            self.clock.stopp()
            return
        if len(nachricht) < 3:
            return
        art, kanal, nummer, wert = status & 0xF0, (status & 0x0F) + 1, nachricht[1], nachricht[2]
        if art == 0xB0:
            regler = f"cc:{kanal}:{nummer}"
            text = f"Regler {nummer} (CC, Kanal {kanal}): {wert}"
        elif art in (0x90, 0x80):
            regler = f"note:{kanal}:{nummer}"
            # Eine Taste ist gedrückt oder nicht – wie fest, ist egal. Anschlagdynamische Tasten (Keyboards wie das
            # LPK25) schicken bei sanftem Druck kleine Werte; früher zählte erst über der Hälfte als „gedrückt“.
            wert = 127 if art == 0x90 and wert > 0 else 0
            text = f"Taste {nummer} (Note, Kanal {kanal}): {'gedrückt' if wert else 'losgelassen'}"
            if wert:
                if len(self.gedrueckt) < 32:
                    self.gedrueckt = self.gedrueckt | {nummer}
            else:
                self.gedrueckt = self.gedrueckt - {nummer}
        else:
            return
        self.zuletzt = {"regler": regler, "text": text}
        self._bewegt[regler] = self._bewegt[f"{regler.split(':')[0]}:*:{nummer}"] = jetzt   # fester Kanal und „alle“
        if self.lernen:
            if art == 0x80 or (art == 0x90 and wert == 0):
                return                                   # Loslassen zählt nicht als Lernen
            if self.lernen == TIEFSTE_LERNEN:
                if art != 0x90:
                    return                               # hier zählt nur eine Taste
                self.lernen = None
                self._tiefste_gelernt(nummer)
                return
            aufgabe, self.lernen = self.lernen, None
            self.belegung = {r: a for r, a in self.belegung.items() if a != aufgabe and r != regler}
            self.belegung[regler] = aufgabe
            self.modus = {r: m for r, m in self.modus.items() if r in self.belegung and r != regler}
            self._speichern()
            return
        schluessel = regler if regler in self.belegung else f"{regler.split(':')[0]}:*:{nummer}"
        aufgabe = self.belegung.get(schluessel)
        if aufgabe:
            try:
                self.ausfuehren(aufgabe, regler, wert / 127.0, jetzt, schluessel)
            except ValueError as fehler:                 # zum Beispiel „Auf Fader 3 liegt nichts.“
                self._melden(False, str(fehler))

    def _melden(self, ok: bool, text: str) -> None:
        self.meldung = {"ok": ok, "text": text, "zeit": time.time()}

    def ausfuehren(self, aufgabe: str, regler: str, wert: float, jetzt: float, schluessel: Optional[str] = None) -> None:
        """Eine Aufgabe ausführen. wert: 0 bis 1 (Tasten: über der Hälfte heißt gedrückt). regler: der echte Regler
        (mit Kanal, fürs Fangen); schluessel: wie er in der Belegung steht (vielleicht „alle Kanäle“). Die Art der
        Taste (Drücken, Halten, Umschalten) steht in self.modus, sonst gilt die übliche der Aufgabe."""
        show, pult = self.show, self.show.pult
        an = wert >= 0.5
        art, _, ziel = aufgabe.partition(":")
        if art in ("fader", "grand") and regler.startswith("note:"):
            self._fader_taste(art, ziel, schluessel or regler, aufgabe, an, jetzt)
            return
        if art in ("fader", "grand"):
            with show.sperre:
                nummer = self._nummer(ziel) if art == "fader" else None
                seite = 0 if ziel.startswith("#") else pult.seite       # fester Fader: Seite egal
                jetziger = pult.executor(nummer).fader if nummer else pult.grand
                if self._fangen(regler, aufgabe, seite, jetziger, wert):
                    pult.fader_setzen(nummer, wert, jetzt) if nummer else pult.grand_setzen(wert, jetzt)
                    self._gefangen[regler] = (aufgabe, seite, wert)
            return
        schluessel = schluessel or regler
        modus = self.modus_von(schluessel, aufgabe)
        if modus == "druecken":
            if an:
                self._ausloesen(art, ziel, jetzt)
            return
        if art == "gesang":                              # Gesang kennt seinen Stand selbst: dort umschalten
            if modus == "umschalten":
                if an:
                    self._gesang(ziel, None)
            else:
                self._gesang(ziel, an)
            return
        if modus == "umschalten":
            if not an:
                return                                   # Loslassen tut nichts
            an = not self._ist_an(art, ziel, jetzt)
        self._schalten(art, ziel, schluessel, an, jetzt)

    def _fader_taste(self, art: str, ziel: str, schluessel: str, aufgabe: str, an: bool, jetzt: float) -> None:
        """Fader oder Grand Master auf einer Taste. Halten: 100 %, solange gedrückt, danach zurück auf den Wert von
        vorher. Umschalten: ein Druck 100 %, der nächste zurück (stand er vorher schon oben: auf 0)."""
        pult, modus = self.show.pult, self.modus_von(schluessel, aufgabe)
        with self.show.sperre:
            if an or schluessel not in self._fader_vorher:
                nummer = self._nummer(ziel) if art == "fader" else None
            else:
                nummer = self._fader_vorher[schluessel][0]        # dieselbe Seite wie beim Drücken
            wert = pult.executor(nummer).fader if nummer else pult.grand
            setzen = (lambda w: pult.fader_setzen(nummer, w, jetzt)) if nummer else (lambda w: pult.grand_setzen(w, jetzt))
            if modus == "umschalten":
                if not an:
                    return
                gemerkt = self._fader_vorher.pop(schluessel, None)
                if wert >= 0.99 and gemerkt is not None and gemerkt[0] == nummer:
                    setzen(gemerkt[1] if gemerkt[1] < 0.99 else 0.0)
                elif wert >= 0.99:
                    setzen(0.0)
                else:
                    self._fader_vorher[schluessel] = (nummer, wert)
                    setzen(1.0)
            elif an:
                if schluessel not in self._fader_vorher:
                    self._fader_vorher[schluessel] = (nummer, wert)
                setzen(1.0)
            elif schluessel in self._fader_vorher:
                setzen(self._fader_vorher.pop(schluessel)[1])

    def _gesang(self, ziel: str, an: Optional[bool]) -> None:
        g = self.show.gesang
        if ziel.startswith("szene:"):
            g.befehl("szene", ziel[6:], fertig=self._melden)
        elif ziel == "alle_stumm":
            g.befehl("alle_stumm", an=an, fertig=self._melden)
        else:
            g.befehl("linie", ziel, an=an, fertig=self._melden)

    def _ausloesen(self, art: str, ziel: str, jetzt: float) -> None:
        """Drücken: einmal auslösen (Go, Look, Tap, Farbe, Szene …)."""
        show, pult = self.show, self.show.pult
        if art in ("teil_vor", "teil_zurueck"):
            show.song.teil_vor() if art == "teil_vor" else show.song.teil_zurueck()
            return
        if art == "song":                                # wie die Knöpfe in der Zeitleiste (sperren selbst)
            {"los": show.song.jetzt_los, "vorschlag": show.song.vorschlag_starten, "stopp": show.song.stoppen}[ziel]()
            return
        if art == "gesang":
            self._gesang(ziel, True)
            return
        with show.sperre:
            if art == "go":
                pult.go(self._nummer(ziel), jetzt, 1)
            elif art == "zurueck":
                pult.go(self._nummer(ziel), jetzt, -1)
            elif art == "aus":
                pult.aus(self._nummer(ziel), jetzt)
            elif art == "pause":
                pult.pause(self._nummer(ziel), jetzt)
            elif art == "toggle":
                pult.taste(self._nummer(ziel), "toggle", jetzt)
            elif art == "waehlen":
                nummer = self._nummer(ziel)
                pult.executor(nummer)
                pult.haupt = nummer - 1
            elif art == "cue":
                self._cue_taste(int(ziel), jetzt)
            elif art == "pult":
                self._pult_taste(ziel)
            elif art == "look":
                pult.look_aus(jetzt) if ziel == "aus" else pult.look_druecken(ziel, jetzt)
            elif art == "blackout":
                show.overrides.umschalten("blackout")
            elif art == "override":
                show.overrides.umschalten(ziel)
            elif art == "tap":
                pult.tap(jetzt)
            elif art == "seite":
                pult.seite_setzen(pult.seite + (1 if ziel == "+" else -1))
            elif art in ("farbe1", "farbe2"):
                pult.farben_setzen(ziel if art == "farbe1" else None, ziel if art == "farbe2" else None, jetzt)
            elif art == "spot":
                show.follow_spot.aus() if ziel == "aus" else self._spot_setzen(ziel)

    def _ist_an(self, art: str, ziel: str, jetzt: float) -> bool:
        """Ist das, was die Taste schaltet, gerade an? (Für „Umschalten“: Es zählt, was wirklich ist – hat jemand
        anders inzwischen ausgeschaltet, schaltet der nächste Druck wieder an.)"""
        show, pult = self.show, self.show.pult
        with show.sperre:
            if art == "halten":
                return bool(pult._halten_jetzt(jetzt).get(ziel))
            if art == "flash":
                return pult.executor(self._nummer(ziel)).flash_seit is not None
            if art == "blackout":
                return show.overrides.blackout
            if art == "override":
                return bool(getattr(show.overrides, ziel, False))
            if art == "look":
                return pult.look == ziel
            if art == "spot":
                return self._spot is not None and self._spot[0] == ziel and show.follow_spot.punkt == self._spot[1]
        return False

    def _schalten(self, art: str, ziel: str, regler: str, an: bool, jetzt: float) -> None:
        """Halten/Umschalten: an oder aus."""
        show, pult = self.show, self.show.pult
        with show.sperre:
            if art == "halten":
                pult.halten_setzen(ziel, an, jetzt)
            elif art == "flash":
                pult.flash(self._nummer(ziel), an, jetzt)
            elif art == "blackout":
                show.overrides.setzen("blackout", an)
            elif art == "override":
                show.overrides.setzen(ziel, an)
            elif art == "look":
                if an:
                    if pult.look != ziel:
                        self._vorher[regler] = pult.look
                    pult.look_druecken(ziel, jetzt)
                elif pult.look == ziel:                  # zurück zum Look davor (oder Look aus)
                    vorher = self._vorher.pop(regler, None)
                    pult.look_druecken(vorher, jetzt) if vorher else pult.look_aus(jetzt)
            elif art == "spot":
                if an:
                    self._spot_setzen(ziel)
                elif self._spot is not None and self._spot[0] == ziel and show.follow_spot.punkt == self._spot[1]:
                    show.follow_spot.aus()

    def _nummer(self, ziel: str) -> int:
        """Fader-Nummer einer Aufgabe: „3“ = Fader 3 der aktuellen Seite, „#12“ = immer Fader 12, „haupt“ = der
        gewählte Fader (hört auf die Leertaste)."""
        pult = self.show.pult
        if ziel == "haupt":
            return pult.haupt + 1
        if ziel.startswith("#"):
            return int(ziel[1:])
        return (pult.seite - 1) * PRO_SEITE + int(ziel)

    def _cue_taste(self, k: int, jetzt: float) -> None:
        """Cue-Taste k: springt zum k-ten Cue des gewählten Faders (wie Goto). Unter show.sperre."""
        pult = self.show.pult
        nummer = pult.haupt + 1
        executor = pult.executor(nummer)
        cues = executor.sequenz["cues"] if executor.art == "sequenz" and executor.sequenz else []
        if not cues:
            raise ValueError(f"Auf dem gewählten Fader {nummer} liegen keine Cues.")
        if k > len(cues):
            raise ValueError(f"Fader {nummer} hat nur {len(cues)} Cue{'' if len(cues) == 1 else 's'}.")
        pult.goto(nummer, k - 1, jetzt)
        self._melden(True, f"Fader {nummer}: Cue {nr_text(cues[k - 1].get('nr', k))} {cues[k - 1].get('name', '')}")

    def _pult_taste(self, ziel: str) -> None:
        """Store, Update, Clear, Oops wie am Pult (Store und Update auf dem gewählten Fader). Unter show.sperre."""
        pult = self.show.pult
        nummer = pult.haupt + 1
        if ziel == "store":
            ergebnis = pult.speichern({"fader": nummer})
            self._melden(True, f"Gespeichert auf Fader {nummer}: Cue {nr_text(ergebnis['nr'])}")
        elif ziel == "update":
            pult.aktualisieren(nummer)
            self._melden(True, f"Update: Fader {nummer}")
        elif ziel == "clear":
            pult.clear()
            self._melden(True, "Programmer geleert")
        elif ziel == "oops":
            self._melden(True, pult.rueckgaengig())

    def _spot_setzen(self, position: str) -> None:
        """Alle Moving Heads auf eine benannte Position (wie der Finger in der Draufsicht). Unter show.sperre."""
        p = (self.show.positionen or {}).get(position)
        if p is None:
            raise ValueError(f"Die Position „{position}“ gibt es nicht mehr (Setup → Positionen).")
        self.show.follow_spot.setzen(p["x"], p["y"])
        self._spot = (position, self.show.follow_spot.punkt)

    def _fangen(self, regler: str, aufgabe: str, seite: int, jetziger: float, wert: float) -> bool:
        """Fängt der echte Fader? Erst wenn er am Wert der Software vorbeikommt (oder schon dort ist)."""
        alt = self._gefangen.get(regler)
        if alt and alt[0] == aufgabe and alt[1] == seite and abs(alt[2] - jetziger) < 0.02:
            return True                                  # schon gefangen, und niemand hat dazwischen geschoben
        vorher = self._letzter.get(regler)
        self._letzter[regler] = wert
        if abs(wert - jetziger) <= FANGEN:
            return True
        return vorher is not None and (vorher - jetziger) * (wert - jetziger) <= 0

    # --- Rückmeldung ans Gerät (Lämpchen, Motorfader) ------------------------------

    def rueckmeldung_setzen(self, art: str) -> None:
        if art not in RUECKMELDUNGEN:
            raise ValueError("Diese Rückmeldung gibt es nicht.")
        self.rueckmeldung, self._gesendet = art, {}
        self._speichern()

    def _rueckmelden_schleife(self) -> None:
        while not self._stopp.wait(RUECKMELDEN_S):
            try:
                self.rueckmelden(time.monotonic())
            except Exception:
                logging.exception("MIDI-Rückmeldung")

    def _leuchtet(self, art: str, ziel: str, jetzt: float) -> Optional[bool]:
        """Soll das Lämpchen dieser Aufgabe leuchten? None: Aufgabe hat kein Lämpchen. Unter show.sperre."""
        show, pult = self.show, self.show.pult
        try:
            if art in ("go", "toggle", "flash") and ziel != "haupt":
                e = pult.executor(self._nummer(ziel))
                if art == "flash":
                    return e.flash_seit is not None
                if e.art == "gruppe":
                    return not e.stumm
                if e.art == "automatik":
                    return e.fader > 0.004
                return e.index >= 0 and e.aus_seit is None
            if art == "waehlen":
                return pult.haupt + 1 == self._nummer(ziel)
            if art == "cue":
                return pult.executor(pult.haupt + 1).index == int(ziel) - 1
            if art == "pause":
                return pult.executor(self._nummer(ziel)).pause_seit is not None
        except (ValueError, IndexError):
            return False
        if art == "look":
            return pult.look == ziel if ziel != "aus" else pult.look is None
        if art == "halten":
            return bool(pult._halten_jetzt(jetzt).get(ziel))
        if art == "blackout":
            return bool(show.overrides.blackout)
        if art == "override":
            return bool(getattr(show.overrides, ziel, False))
        if art in ("farbe1", "farbe2"):
            return (pult.farbe_1 if art == "farbe1" else pult.farbe_2) == ziel
        if art == "spot":
            return ziel != "aus" and self._spot is not None and self._spot[0] == ziel and show.follow_spot.punkt == self._spot[1]
        return None

    def rueckmelden(self, jetzt: float) -> int:
        """Den Stand ans Gerät schicken: nur was sich geändert hat. Gibt die Zahl der Nachrichten zurück."""
        ausgang = self._ausgang
        if ausgang is None or self.rueckmeldung == "aus":
            return 0
        an = 1 if self.rueckmeldung == "behringer" else 127
        soll = {}
        with self.show.sperre:
            pult = self.show.pult
            for regler, aufgabe in list(self.belegung.items()):
                art, _, ziel = aufgabe.partition(":")
                if regler.startswith("cc:") and art in ("fader", "grand"):
                    if jetzt - self._bewegt.get(regler, -1e9) < SELBST_BEWEGT_S:
                        continue                         # wird gerade am Gerät bewegt: nicht dagegen fahren
                    try:
                        wert = pult.executor(self._nummer(ziel)).fader if art == "fader" else pult.grand
                    except ValueError:
                        continue
                    soll[regler] = round(max(0.0, min(1.0, wert)) * 127)
                else:
                    leuchtet = self._leuchtet(art, ziel, jetzt)
                    if leuchtet is not None:
                        soll[regler] = (an if regler.startswith("note:") else 127) if leuchtet else 0
        gesendet = 0
        for regler, wert in soll.items():
            if self._gesendet.get(regler) == wert:
                continue
            art, kanal, nummer = regler.split(":")
            status = (0x90 if art == "note" else 0xB0) + (int(kanal) - 1 if kanal != "*" else 0)
            try:
                ausgang.send_message([status, int(nummer), wert])
            except Exception:
                logging.exception("MIDI senden")
                return gesendet
            self._gesendet[regler] = wert
            gesendet += 1
        return gesendet

    # --- Für die Show ----------------------------------------------------------

    def clock_bpm(self) -> Optional[float]:
        """Tempo vom MIDI-Clock (None: kein Clock oder abgeschaltet). Die Clock-Zeiten kommen aus der echten Uhr."""
        return self.clock.bpm(time.monotonic()) if self.clock_an else None

    def beat_abholen(self) -> Optional[bool]:
        """Schlag vom MIDI-Clock in diesem Bild? None: kein Clock, dann zählt der gehörte Schlag."""
        if self.clock_bpm() is None:
            return None
        return self.clock.beat_abholen()

    def zustand(self) -> dict:
        jetzt = time.monotonic()
        katalog = self.katalog()
        eintraege = {a["schluessel"]: a for a in katalog}

        def beschreibung(regler: str, aufgabe: str) -> dict:
            e = eintraege.get(aufgabe) or dynamisch(aufgabe) or {"name": aufgabe, "gruppe": "", "modi": ["druecken"]}
            modus = self.modus.get(regler)
            return {"regler": regler, "aufgabe": aufgabe, "name": e["name"], "gruppe": e["gruppe"], "art": e.get("art", "taste"),
                    "modus": modus if modus in e["modi"] else e["modi"][0], "modi": e["modi"]}

        return {"verfuegbar": rtmidi is not None, "geraete": self.geraete(), "geraet": self.geraet,
                "verbunden": self.verbunden, "fehler": self.fehler, "lernen": self.lernen, "zuletzt": self.zuletzt,
                "meldung": {**self.meldung, "vor_s": round(time.time() - self.meldung["zeit"], 1)} if self.meldung else None,
                "belegung": [beschreibung(r, a) for r, a in sorted(self.belegung.items())],
                "aufgaben": katalog, "modi": MODI, "vorlagen": [{"id": k, "name": v[0]} for k, v in VORLAGEN.items()],
                "vorher": len(self.vorher["belegung"]) if self.vorher else 0,
                "rueckmeldung": self.rueckmeldung, "rueckmeldungen": RUECKMELDUNGEN, "ausgang": self._ausgang is not None,
                "lpk25": {"tiefste": self.lpk25_tiefste(),
                          "plan": [{"abstand": a, "aufgabe": g, "name": eintraege[g]["name"]} for a, g in lpk25_plan()]},
                "tastatur": self._tastatur(beschreibung),
                "clock": {"an": self.clock_an, "bpm": self.clock.bpm(jetzt), "laeuft": self.clock.laeuft}}

    def _tastatur(self, beschreibung) -> Optional[dict]:
        """Das Tastenbild: 25 Tasten ab der tiefsten, jede mit ihrer Belegung (fester Kanal oder alle Kanäle)."""
        tiefste = self.tastatur_tiefste
        if tiefste is None:
            return None
        tasten = []
        for abstand in range(TASTATUR_TASTEN):
            nummer = tiefste + abstand
            if nummer > 127:
                break
            regler = next((r for r in [f"note:*:{nummer}"] + [f"note:{k}:{nummer}" for k in range(1, 17)]
                           if r in self.belegung), f"note:*:{nummer}")
            taste = {"abstand": abstand, "nummer": nummer, "regler": regler, "unten": nummer in self.gedrueckt}
            if regler in self.belegung:
                taste.update(beschreibung(regler, self.belegung[regler]))
            tasten.append(taste)
        return {"tiefste": tiefste, "tasten": tasten}

    def _tastatur_raten(self) -> Optional[int]:
        """Selbst gelernte Tasten an einem LPK25 (vor 2.5.14): Tastenbild ab dem C unter der tiefsten belegten Taste."""
        if "lpk" not in (self.geraet or "").lower():
            return None
        noten = [int(r.split(":")[2]) for r in self.belegung if r.startswith("note:")]
        if not noten:
            return None
        c = min(noten) - min(noten) % 12
        tiefste = c if max(noten) - c < TASTATUR_TASTEN else min(noten)
        return tiefste if max(noten) - tiefste < TASTATUR_TASTEN and tiefste <= 127 - TASTATUR_TASTEN + 1 else None

    def lpk25_tiefste(self) -> Optional[int]:
        """Ist die LPK25-Belegung geladen? Dann die tiefste Taste (für den Tastenplan), sonst None."""
        erste = showtasten.LOOKS[0]["id"]
        for regler, aufgabe in self.belegung.items():
            if aufgabe == f"look:{erste}" and regler.startswith("note:*:"):
                tiefste = int(regler.split(":")[2])
                if all(self.belegung.get(r) == a for r, a in _lpk25(tiefste).items()):
                    return tiefste
        return None

    def kurz(self) -> dict:
        """Für die Live-Daten (40-mal pro Sekunde): nur das Nötigste."""
        return {"verbunden": self.verbunden, "clock_bpm": self.clock_bpm(), "lernen": self.lernen}
