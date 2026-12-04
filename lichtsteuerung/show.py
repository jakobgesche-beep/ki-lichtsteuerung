"""Die Show: hält alle Daten und baut daraus 40-mal pro Sekunde ein DMX-Bild.

Hier läuft alles zusammen. Ein Bild entsteht immer in dieser Reihenfolge:

    Automatik      -> Engine reagiert auf die Musik, sonst Grundlicht
    Pult          -> Executoren und Programmer liegen über der Automatik
    Profil-Grenze  -> maximale Helligkeit und Blitz-Wächter
    Override       -> die Tasten haben immer Vorrang
    DMX-Test       -> nur, wenn er gerade läuft
    Prüfung        -> jeder Wert gegen die Gerätedatei
    Ausgabe        -> Simulator, und wenn eingeschaltet das Enttec
"""
from __future__ import annotations

import dataclasses
import json
import logging
import math
import threading
import time
from pathlib import Path
from typing import Optional

import numpy as np

from . import daten
from .audio import quellen
from .audio.betrieb import AudioBetrieb
from .buehne import Buehne
from .dmx_ausgabe import BILDER_PRO_SEKUNDE, DmxAusgabe
from .engine import Engine, GRUPPE_BEWEGUNG
from .katalog import Katalog
from .overrides import Overrides
from .patch import Patch
from .probe import Proben, show_bauen
from .rueckblick import Rueckblick
from .weitere import Mitschnitt
from .einmessen import Einmessen, FollowSpot
from .gesang import Gesang
from .fernbedienung import Fernbedienung
from .generalprobe import Generalprobe
from .ki import KiKonto
from .ki_show import KiDesign
from .licht_chat import LichtChat
from .regie import KiRegie
from .midi import Midi
from .musik_hinweis import MusikHinweis, schlag_im_takt
from .zwischenlicht import Zwischenlicht
from .tonwunsch import TonWunsch
from .stromwache import Stromwache
from .pult import FADER_NULL, SEITEN, Executor, Pult
from .ablauf import Ablauf
from .nachrichten import Nachrichten
from .x32 import X32Netz
from .profile import Profile, RUHE_PROFIL, strobo_grenzen
from .pruefung import Pruefer, Vorgaben
from .render import Eigenschaften, Renderer
from .sicherheit import BlitzWaechter, Grenzen, StroboWaechter
from .simulator import Simulator
from .songspieler import SongSpieler
from .szenen import loese_auf
from .update import Aktualisierer
from .version import VERSION
from .vorschau import Vorschau


ERSTES_PROFIL = "Schulfest Abend"   # beim allerersten Start, damit das Licht auf Musik reagiert
WARM_POSITION = "Mitte"     # dorthin zeigen die Spots bei Warmweiß
EINMESS_S = 3.0             # so lange blitzt der Strobo beim Einmessen
SOFTWARE_BLITZ_S = 0.05     # so lange ist ein Blitz an, wenn das Programm selbst blitzt
TEST_MAX_S = 120.0          # Ein vergessener DMX-Test endet von selbst.
GERAET_TEST_S = 15 * 60.0   # "Ein Gerät testen" darf länger dauern (Anleitung lesen, ausprobieren)


SCHLAF_AB_S = 5.0          # springt die Wanduhr so viel weiter als die Programm-Uhr, hat der Mac geschlafen


def rollen_pruefen(rollen) -> dict:
    """Kanal-Rollen vom X32 (Kanal-Finder): nur bekannte Rollen, Kanäle 1 bis 64."""
    from .audio.rollen import ROLLEN
    if not rollen:
        return {}
    if not isinstance(rollen, dict):
        raise ValueError("Rollen müssen {Rolle: [Kanäle]} sein.")
    ergebnis = {}
    for rolle, kanaele in rollen.items():
        if rolle not in ROLLEN or rolle == "summe":
            raise ValueError(f"Unbekannte Rolle {rolle!r}.")
        liste = [int(k) for k in (kanaele or [])]
        if any(not 1 <= k <= 64 for k in liste):
            raise ValueError("Kanäle gehen von 1 bis 64.")
        if liste:
            ergebnis[rolle] = tuple(sorted(set(liste)))
    return ergebnis


def vorlauf_fuer(geraet_name: str, eigener_ms: Optional[int] = None) -> float:
    """Wie viel früher das Licht einen Beat zeigen soll (Sekunden). Ton übers X32-USB ist schneller da als
    über ein Mikrofon im Saal (dort kommen noch rund 30–45 ms Schallweg dazu)."""
    from .audio.rollen import ist_x32_usb
    if eigener_ms is not None:
        return max(0, min(300, int(eigener_ms))) / 1000
    return 0.06 if ist_x32_usb(geraet_name) else 0.10


class Show:
    def __init__(self, pfade: Optional[daten.Pfade] = None, ausgabe: Optional[DmxAusgabe] = None):
        self.pfade = pfade or daten.standard_pfade()
        self.katalog = Katalog(self.pfade.katalog, self.pfade.eingebauter_katalog)
        self.patch = Patch(self.pfade.fixtures, self.katalog)
        self.buehne = Buehne(self.pfade.stage)
        self.positionen = daten.lese_json(self.pfade.positions, {"positionen": {}})["positionen"]
        self.grenzen = Grenzen.laden(self.pfade.sicherheit)
        self.ausgabe = ausgabe or DmxAusgabe()
        art = (daten.lese_json_sicher(self.pfade.wurzel / "daten" / "dmx.json", {}) or {}).get("art", "auto")
        if art in ("open", "open2", "pro"):
            import lichtsteuerung.dmx_ausgabe as dmx_modul
            dmx_modul.ART_ERZWUNGEN = art          # von Hand gewählte Enttec-Art (nur dieser Rechner)
        self.update = Aktualisierer(self)
        self.audio = AudioBetrieb()
        # Tonquelle wählen, Wunsch-Gerät zurückholen und Geräte neu einlesen: nie gleichzeitig
        self.audio_sperre = threading.RLock()
        self.audio_notloesung: Optional[dict] = None    # in der Not gewählt, solange das Wunsch-Gerät fehlt
        self.tonwunsch = TonWunsch(self)
        self.stromwache = Stromwache(self)              # Akku/Deckel während der Show (rot oben, Logbuch)
        self.profile = Profile(self.pfade.profile)
        self.profil = RUHE_PROFIL
        self.overrides = Overrides()
        self.pult = Pult(self, self.pfade.sequenzen, self.pfade.executoren)
        self.proben = Proben(self.pfade.proben)
        self.song = SongSpieler(self)
        self.ablauf = Ablauf(self.pfade.sequenzen.parent / "ablauf.json", seiten=SEITEN)   # Reihenfolge des Abends
        self.nachrichten = Nachrichten(beim_senden=self._nachricht_merken)                 # Kurznachrichten der Plätze
        self.x32 = X32Netz(self.pfade.x32)                # X32 übers Netzwerk, nur lesen (Funk-Platz, Rednerpult-Hinweis)
        self._beat = False                 # kam in diesem Bild ein Schlag? (für das Einrasten der Effekte)
        self._eins = False                 # ... und war es die Eins im Takt?
        self._letztes_tempo: Optional[float] = None
        self.aufnahme_name: Optional[str] = None
        self.aufnahme_marken = []
        self.aufnahme_weitere = False          # die Aufnahme ist eine weitere Aufnahme eines Songs
        self.audio_auftrag: Optional[dict] = None
        self.vorlauf_ms: Optional[int] = None    # None: automatisch je nach Tonquelle (siehe vorlauf_fuer)
        self.vorschau = Vorschau(self)
        self.vorschau_geraete = None
        self.ki = KiKonto(self.pfade.lokal)     # Claude: Schlüssel, Modelle, Kosten (Chat, Lichtdesign, Regie)
        self.ki_design = KiDesign(self)
        self.regie = KiRegie(self)
        self.chat = LichtChat(self)
        self.zwischenlicht = Zwischenlicht(self)
        self.generalprobe = Generalprobe(self)
        self.rueckblick = Rueckblick(self)
        self.mitschnitt = Mitschnitt(self)
        self.midi = Midi(self)
        self.fernbedienung = Fernbedienung(self)
        self.gesang = Gesang()                 # eigenes Programm: hier nur Anzeige (gesang.py)
        self.einmessen = Einmessen(self)
        self.follow_spot = FollowSpot(self)
        self.pult.extra.append(self.zwischenlicht.platz)
        self._messwerte = None
        self.musik_hinweis = MusikHinweis()
        self.letzter_zustand = {}               # Eigenschaften je Gerät im letzten Bild
        self.chat_platz = Executor(-1)          # spielt den Vorschlag des Licht-Chats, nur für die Vorschau
        self.chat_platz.quelle = "Licht-Chat"
        self.chat_vorschau_geraete = None
        self.blitze = BlitzWaechter()
        self.vorschau_blitze = BlitzWaechter()
        self.blitzt = False
        self.software_strobos = set()        # reine Strobos ohne bekanntes Tempo: das Programm blitzt selbst
        self.software_blitzt = set()
        self.software_waechter = StroboWaechter()
        self._software_letzter = {}
        self._software_schritt = {}

        self.sperre = threading.RLock()     # Oberfläche und Show-Schleife wechseln sich ab
        self.test_geraet: Optional[str] = None
        self.test_kanaele = {}              # DMX-Kanal (ab 1) -> Wert
        self.test_seit: Optional[float] = None
        self.test_nur = False               # "Ein Gerät testen": alle anderen Kanäle bleiben auf 0
        self.test_max_s = TEST_MAX_S
        self.test_bewegen: Optional[tuple] = None   # (Pan-Kanal, Tilt-Kanal): langsamer Kreis zum Testen
        self.pruefer: Optional[Pruefer] = None
        self.meldungen = []
        self.letztes_bild = bytes(512)
        self._stopp = threading.Event()
        self._stopp_sperre = threading.Lock()
        self._stopp_begonnen = False
        self._stopp_fertig = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.aufbauen()
        self._sitzung_laden()

    def aufbauen(self) -> None:
        """Muss nach jeder Änderung am Patch oder an der Bühne laufen."""
        with self.sperre:
            self.renderer = Renderer(self.patch)
            alter_waechter = self.pruefer.strobo if self.pruefer else None
            alte_einmessung = self.pruefer.einmessen_bis if self.pruefer else {}
            self.pruefer = Pruefer(self.patch, self.buehne, self.grenzen)
            self.pruefer.einmessen_bis = alte_einmessung
            if alter_waechter:
                # Eine Patch-Änderung darf die Strobo-Dauer nicht zurücksetzen.
                self.pruefer.strobo = alter_waechter
            self.simulator = Simulator(self.patch, self.buehne)
            self.engine = Engine(self.patch, self.buehne, self.positionen, self.grenzen)
            self.pult.aufbauen()
            self.vorschau_pruefer = Pruefer(self.patch, self.buehne, self.grenzen)
            self.chat_pruefer = Pruefer(self.patch, self.buehne, self.grenzen)
            ziel, _ = loese_auf([{"gruppe": GRUPPE_BEWEGUNG, "position": WARM_POSITION}],
                                self.patch, self.buehne, self.positionen)
            self.warm_stellung = {i: (e.pan, e.tilt) for i, e in ziel.items() if e.pan is not None}
            self.software_strobos = {g["id"] for g in self.patch.geraete if self.strobo_art(g) == "software"}

    def strobo_art(self, geraet: dict) -> str:
        """"eingemessen": blitzt mit eigenem Tempo. "software": reiner Strobo ohne bekanntes Tempo,
        das Programm blitzt selbst über die Helligkeit. "gesperrt": Strobo-Kanal ohne Tempo. "": keiner."""
        kanaele = [k for _, k in self.patch.typ(geraet).kanaele_im_modus(geraet["modus"])]
        typen = {k["typ"] for k in kanaele}
        if "strobo" not in typen:
            return ""
        bekannt = any(b.get("hz_bis") for k in kanaele if k["typ"] == "strobo"
                      for b in k.get("bereiche", []) if b["typ"] == "strobo")
        if bekannt:
            return "eingemessen"
        rein = not typen & {"rot", "gruen", "blau", "weiss", "amber", "uv", "pan", "tilt", "farbrad", "gobo"}
        return "software" if rein and "dimmer" in typen else "gesperrt"

    @property
    def automatik_an(self) -> bool:
        """Läuft das Musik-Licht? Das bestimmt jetzt der Automatik-Fader (über 0 = an)."""
        return self.pult.automatik_anteil() > FADER_NULL

    @automatik_an.setter
    def automatik_an(self, an: bool) -> None:
        self.pult.automatik_schalten(bool(an))

    # --- Ein Bild bauen ---------------------------------------------------

    def baue_bild(self, jetzt: Optional[float] = None) -> bytes:
        jetzt = time.monotonic() if jetzt is None else jetzt
        with self.sperre:
            self._test_pruefen(jetzt)
            self._einmessen_pruefen(jetzt)
            zustand = self._automatik(jetzt)
            if not self._test_laeuft():
                self.zwischenlicht.takt(jetzt, self._messwerte)
                zustand = self.pult.anwenden(zustand, jetzt, self._musik_bpm(), self._beat, self._eins,
                                             self.song.takt_stelle() if self._beat else None)
                self._blind_vorschau(zustand if self.pult.programmer.blind else None, jetzt)
                zustand = self._software_blitz(zustand, jetzt)
                herkunft = self.pult.herkunft
                vorher = zustand
                zustand = self.follow_spot.anwenden(zustand)     # Follow-Spot und Einmessen liegen über allem,
                herkunft.schritt(vorher, zustand, "Follow-Spot")
                vorher = zustand
                zustand = self.einmessen.anwenden(zustand)       # die Not-Tasten und Grenzen gelten trotzdem
                herkunft.schritt(vorher, zustand, "Einmessen")
            else:
                self.software_blitzt = set()
            self.rueckblick.takt(jetzt)
            self.mitschnitt.takt(jetzt)
            if self.pult.herkunft.aktiv and not self._test_laeuft():
                grenze = self.profil["max_helligkeit"]
                self.pult.herkunft.dimmen([i for i, e in zustand.items() if e.helligkeit > grenze + 0.004],
                                          f"Profil höchstens {round(grenze * 100)} %")
            zustand = self._profil_grenzen(zustand, jetzt)
            vorher = zustand
            zustand = self.overrides.anwenden(zustand, self.patch.geraete, self.warm_stellung)
            if self.pult.herkunft.aktiv:
                tasten = [n for t, n in (("blackout", "Blackout"), ("warmweiss", "Warmweiß"), ("strobo_aus", "Strobo aus"))
                          if getattr(self.overrides, t)]
                if tasten:
                    self.pult.herkunft.schritt(vorher, zustand, "Not-Taste " + " + ".join(tasten))
            self.letzter_zustand = zustand            # für Encoder am iPad: relativ zum aktuellen Wert
            bild = self.renderer.bild(zustand)
            self._test_einmischen(bild)
            bild, meldungen, blitzt = self.pruefer.pruefe(bild, self._vorgaben(), jetzt)
            if self.test_nur:
                bild = self._nur_testgeraet(jetzt)
            self.blitzt = blitzt or bool(self.software_blitzt)
            self.meldungen = meldungen + self.pult.meldungen
            self.letztes_bild = bytes(bild)
            try:
                self._chat_vorschau(jetzt)
            except Exception:
                logging.exception("Vorschau des Licht-Chats")
                self.chat_vorschau_geraete = None
            return self.letztes_bild

    def test_setzen(self, geraet: Optional[str], kanaele: dict, nur: bool = False,
                    bewegen: Optional[tuple] = None) -> None:
        """DMX-Test. nur=True ("Ein Gerät testen"): Nur diese Kanäle bekommen Werte, alle anderen bleiben auf 0,
        damit kein Gerät aus dem Patch dazwischenfunkt. bewegen: (Pan-Kanal, Tilt-Kanal) fahren einen Kreis."""
        with self.sperre:
            self.test_geraet, self.test_kanaele = geraet, kanaele
            self.test_nur, self.test_bewegen = bool(nur and (kanaele or bewegen)), bewegen if nur else None
            self.test_max_s = GERAET_TEST_S if self.test_nur else TEST_MAX_S
            self.test_seit = time.monotonic()

    def _test_ende(self) -> None:
        self.test_geraet, self.test_kanaele, self.test_seit = None, {}, None
        self.test_nur, self.test_bewegen = False, None

    def _test_pruefen(self, jetzt: float) -> None:
        if self.test_seit is not None and time.monotonic() - self.test_seit > self.test_max_s:
            self._test_ende()

    def strobo_einmessen(self, geraet_id: str, wert: int, jetzt: Optional[float] = None) -> None:
        """Lässt einen Strobo EINMESS_S Sekunden lang mit diesem Tempo-Wert blitzen."""
        if not 1 <= wert <= 255:
            raise ValueError("Tempo-Wert von 1 bis 255.")
        geraet = self.patch.geraet(geraet_id)
        kanaele = {}
        for versatz, kanal in self.patch.typ(geraet).kanaele_im_modus(geraet["modus"]):
            if kanal["typ"] == "strobo":
                kanaele[geraet["adresse"] + versatz] = wert
            elif kanal["typ"] == "dimmer":
                kanaele[geraet["adresse"] + versatz] = 255
        if not any(w == wert for w in kanaele.values()):
            raise ValueError(f"{geraet['name']} hat keinen Strobo-Kanal.")
        jetzt = time.monotonic() if jetzt is None else jetzt
        with self.sperre:
            self.test_setzen(None, kanaele)
            self.pruefer.einmessen_bis[geraet_id] = jetzt + EINMESS_S
            self.einmessen_ende = (geraet_id, jetzt + EINMESS_S)

    def _einmessen_pruefen(self, jetzt: float) -> None:
        ende = getattr(self, "einmessen_ende", None)
        if ende and jetzt >= ende[1]:
            self._test_ende()
            self.pruefer.einmessen_bis.pop(ende[0], None)
            self.einmessen_ende = None

    def strobo_auswerten(self, geraet_id: str, messungen: list) -> dict:
        """Aus gezählten Blitzen wird ein eingemessener Gerätetyp. Gibt das Ergebnis zurück."""
        geraet = self.patch.geraet(geraet_id)
        typ = self.patch.typ(geraet)
        werte = sorted((int(m["wert"]), float(m["blitze"]) / float(m.get("sekunden", EINMESS_S))) for m in messungen)
        if len(werte) < 2 or len({w for w, _ in werte}) < 2:
            raise ValueError("Bitte mindestens zwei verschiedene Werte messen.")
        hz = [h for _, h in werte]
        if any(b <= a for a, b in zip(hz, hz[1:])) or hz[0] <= 0:
            raise ValueError("Die Messung passt nicht: Ein höherer Wert muss schneller blitzen. Bitte noch einmal zählen.")
        # float(): numpy-Zahlen lassen sich nicht an die Oberfläche schicken.
        steigung, achse = (float(x) for x in np.polyfit([w for w, _ in werte], hz, 1))
        unten, oben = werte[0][0], werte[-1][0]
        hz_unten, hz_oben = max(0.1, steigung * unten + achse), steigung * oben + achse
        eintrag = json.loads(json.dumps(typ.daten))
        name, kanal = next((n, k) for n, k in eintrag["kanaele"].items() if k["typ"] == "strobo")
        # Nur den Strobo-Bereich aufteilen, in dem gemessen wurde. "Shutter zu", "offen" und
        # alles andere bleibt, wie es im Katalog steht.
        neu_bereiche, getroffen = [], False
        for bereich in kanal.get("bereiche", []):
            if bereich["typ"] == "strobo" and bereich["von"] <= unten and oben <= bereich["bis"]:
                getroffen = True
                neu_bereiche += [
                    {**bereich, "bis": unten - 1, "hz_von": None, "hz_bis": None},
                    {**bereich, "von": unten, "bis": oben, "hz_von": round(hz_unten, 2), "hz_bis": round(hz_oben, 2)},
                    {**bereich, "von": oben + 1, "hz_von": None, "hz_bis": None},
                ]
            else:
                neu_bereiche.append(bereich)
        if not getroffen:
            raise ValueError("Die gemessenen Werte liegen nicht alle im Strobo-Bereich dieses Geräts.")
        kanal["bereiche"] = [b for b in neu_bereiche if b["von"] <= b["bis"]]
        eintrag["basis"] = typ.daten.get("basis", typ.id)       # damit man die Einmessung zurücknehmen kann
        basis_name = typ.daten["name"].removesuffix(" eingemessen")
        eintrag.update(id=f"technik-ag/{geraet_id}-eingemessen", name=f"{basis_name} eingemessen",
                       hersteller="Technik-AG", platzhalter=False, eingemessen=messungen)
        eintrag["_hinweis"] = (f"Eingemessen: Wert {unten} ≈ {hz_unten:.1f} Blitze/s, Wert {oben} ≈ {hz_oben:.1f} Blitze/s. "
                               "Werte außerhalb bleiben gesperrt.")
        neu = self.katalog.speichere_eigenen(eintrag)
        with self.sperre:
            self.patch.tauschen(geraet_id, neu.id, geraet["modus"])
            self.patch.speichern()
            self.aufbauen()
        grenze = self.grenzen.strobo_max_hz
        nutzbar = bool(hz_unten <= grenze)
        return {"typ": neu.id, "von": unten, "bis": oben, "hz_von": round(hz_unten, 2), "hz_bis": round(hz_oben, 2),
                "nutzbar": nutzbar,
                "text": (f"Fertig. Bis {grenze:g} Blitze pro Sekunde darf er jetzt blitzen." if nutzbar else
                         f"Schon der kleinste Wert blitzt {hz_unten:.1f}-mal pro Sekunde, das ist über der Grenze von "
                         f"{grenze:g}. Bitte noch einen kleineren Wert messen.")}

    def _software_blitz(self, zustand: dict, jetzt: float) -> dict:
        """Strobo ohne bekanntes Tempo: Das Programm blitzt selbst über die Helligkeit.

        So bestimmt das Programm das Tempo, nicht das unbekannte Gerät: kurze Blitze
        (50 ms) auf dem Beat, nie öfter als erlaubt (3 pro Sekunde), nach der Höchstdauer
        kommt die Pause. Ohne Blitz-Wunsch bleibt der Strobo dunkel (kein Dauerlicht).
        """
        self.software_blitzt = set()
        if not self.software_strobos:
            return zustand
        hz, dauer = strobo_grenzen(self.profil, self.grenzen)
        grenze = 0.0 if self.overrides.strobo_aus else min(hz, self.grenzen.strobo_max_hz)
        wunsch = {i for i in self.software_strobos
                  if i in zustand and zustand[i].strobo_hz > 0 and zustand[i].helligkeit > 0}
        erlaubt = grenze > 0 and bool(wunsch) and self.software_waechter.erlaubt(jetzt)
        self.software_waechter.melde(erlaubt, jetzt, min(dauer, self.grenzen.strobo_max_dauer_s),
                                     self.grenzen.strobo_pause_s)
        beats = self.pult.effekte.musik_beats if self.pult.effekte is not None else jetzt * 2.0
        beat_hz = self._musik_bpm() / 60.0
        ergebnis = dict(zustand)
        for geraet_id in self.software_strobos:
            e = ergebnis.get(geraet_id)
            if e is None:
                continue
            if not erlaubt or geraet_id not in wunsch:
                ergebnis[geraet_id] = e.kopie(helligkeit=0.0, strobo_hz=0.0)
                self._software_schritt.pop(geraet_id, None)
                continue
            rate = min(e.strobo_hz, grenze)
            # Blitze pro Beat: so viele wie möglich, aber nie schneller als erlaubt
            pro_beat = next((teil for teil in (4, 2, 1, 0.5, 0.25) if beat_hz * teil <= rate + 1e-6), 0.25)
            schritt = math.floor(beats * pro_beat)
            vorher = self._software_schritt.get(geraet_id)
            seit = jetzt - self._software_letzter.get(geraet_id, -99.0)
            if (vorher is None or schritt != vorher) and seit >= 1.0 / grenze - 1e-3:
                self._software_letzter[geraet_id] = jetzt
            self._software_schritt[geraet_id] = schritt
            an = jetzt - self._software_letzter.get(geraet_id, -99.0) < SOFTWARE_BLITZ_S
            ergebnis[geraet_id] = e.kopie(helligkeit=e.helligkeit if an else 0.0, strobo_hz=0.0)
            if an:
                self.software_blitzt.add(geraet_id)
        return ergebnis

    def strobo_zuruecksetzen(self, geraet_id: str) -> dict:
        """Nimmt eine Einmessung zurück: Das Gerät bekommt wieder seinen ursprünglichen Typ."""
        geraet = self.patch.geraet(geraet_id)
        typ = self.patch.typ(geraet)
        basis = typ.daten.get("basis")
        if basis is None and typ.id.endswith("-eingemessen"):
            name = typ.daten["name"].removesuffix(" eingemessen")
            kanaele = set(typ.daten["kanaele"])
            basis = next((t.id for t in self.katalog.typen.values()
                          if t.daten["name"] == name and set(t.daten["kanaele"]) == kanaele
                          and not t.id.endswith("-eingemessen")), None)
        if basis is None:
            raise ValueError(f"{geraet['name']} ist nicht eingemessen.")
        with self.sperre:
            self.patch.tauschen(geraet_id, basis, geraet["modus"])
            self.patch.speichern()
            self.aufbauen()
        return {"typ": basis, "text": f"{geraet['name']}: Einmessung zurückgenommen. Sein Strobo ist wieder gesperrt."}

    def _test_laeuft(self) -> bool:
        return self.test_geraet is not None or bool(self.test_kanaele) or self.test_nur

    def _automatik(self, jetzt: float) -> dict:
        self._beat, self._eins = False, False
        clock_beat = self.midi.beat_abholen()          # MIDI-Clock: genaue Schläge statt gehörter
        if self._test_laeuft():
            zustand = {}
            if self.test_geraet is not None:
                zustand[self.test_geraet] = Eigenschaften(helligkeit=1.0, farbe=(1.0, 1.0, 1.0))
            return zustand
        if not self.automatik_an:
            werte = self._mit_clock(self.audio.abholen(jetzt), clock_beat)   # Beats trotzdem abholen
            self._beat = bool(werte is not None and werte.beat) if clock_beat is None else clock_beat
            self._eins = bool(werte is not None and werte.eins) if clock_beat is None else False
            self._messwerte = werte
            return {}
        try:
            messwerte = self._mit_clock(self.audio.abholen(jetzt), clock_beat)
            self._messwerte = messwerte
            self._beat = bool(messwerte is not None and messwerte.beat) if clock_beat is None else clock_beat
            self._eins = bool(messwerte is not None and messwerte.eins) if clock_beat is None else False
            self.regie.messen(messwerte, jetzt)            # KI-Regie sammelt nur (pro Sekunde zusammengefasst)
            return self.engine.bewerte(messwerte, self.profil, jetzt, self.overrides.pause)
        except Exception:
            # Sicherer Rückfall: Auch ein Fehler in den Regeln führt zum Grundlicht.
            logging.exception("Fehler in der Engine")
            return self.engine.bewerte(None, self.profil, jetzt)

    def _mit_clock(self, messwerte, clock_beat: Optional[bool]):
        """Läuft ein MIDI-Clock, gelten seine Schläge und sein Tempo (auch für die Automatik)."""
        if clock_beat is None or messwerte is None:
            return messwerte
        return dataclasses.replace(messwerte, beat=clock_beat, tempo_bpm=self.midi.clock_bpm() or messwerte.tempo_bpm)

    def _musik_bpm(self) -> float:
        """Tempo für alle Effekte. Fällt der Ton aus, läuft das Licht im letzten Tempo weiter.

        Reihenfolge: getippt (Tap) > MIDI-Clock > Song-Start (Tempo der Probe, wie schnell die Band
        gerade spielt) > gehörtes Tempo > zuletzt gehörtes oder getipptes > 120.
        """
        if self.pult.tempo_quelle == "tap" and self.pult.tempo_getippt:
            return self.pult.tempo_getippt
        clock = self.midi.clock_bpm()
        if clock:
            return clock
        song = self.song.tempo()
        if song and 40 <= song <= 240:
            return song
        werte = self.audio.aktuell()
        if werte and 40 <= werte.tempo_bpm <= 240:
            self._letztes_tempo = werte.tempo_bpm
            return werte.tempo_bpm
        return self._letztes_tempo or self.pult.tempo_getippt or 120.0

    def _blind_vorschau(self, zustand: Optional[dict], jetzt: float) -> None:
        """Im Blind-Modus: Programmer nur in die 3D-Vorschau, nie an den Ausgang."""
        if zustand is None or self.pult.programmer.ist_leer():
            self.vorschau_geraete = None
            return
        vorschau = self._profil_grenzen(self.pult.vorschau(zustand), jetzt, eigener_waechter=True)
        bild = self.renderer.bild(vorschau)
        hz, dauer = self.grenzen.strobo_max_hz, self.grenzen.strobo_max_dauer_s
        bild, _, _ = self.vorschau_pruefer.pruefe(bild, Vorgaben(strobo_max_hz=hz, strobo_max_dauer_s=dauer), jetzt)
        self.vorschau_geraete = self.simulator.lies(bytes(bild))

    def _chat_vorschau(self, jetzt: float) -> None:
        """Licht-Chat: Der Vorschlag läuft nur in der 3D-Vorschau, nie am Ausgang (Grundregel)."""
        entwurf = self.chat.entwurf
        if entwurf is None or not (entwurf.get("sequenz") or {}).get("cues"):
            self.chat_vorschau_geraete = None
            return
        zeiten = entwurf["sequenz"].get("zeitcode")
        if entwurf.get("abspielen") and zeiten:
            # Song-Vorschlag mit der Aufnahme: der Cue folgt der Stelle im Song (nur in der Vorschau)
            stelle = self.audio.position_s()
            if stelle is not None:
                entwurf["cue"] = max((i for i, z in enumerate(zeiten) if z <= stelle + 0.05), default=0)
        platz = self.chat_platz
        platz.sequenz = entwurf["sequenz"]
        platz.index = max(0, min(entwurf["cue"], len(entwurf["sequenz"]["cues"]) - 1))
        zustand, effekte, _ = platz.tracking(self.patch, self.buehne, self.positionen)
        for effekt in effekte:
            zustand = self.pult.effekte.anwenden(effekt, zustand)
        zustand = self._profil_grenzen(zustand, jetzt, eigener_waechter=True)
        bild = self.renderer.bild(zustand)
        hz, dauer = self.grenzen.strobo_max_hz, self.grenzen.strobo_max_dauer_s
        bild, _, _ = self.chat_pruefer.pruefe(bild, Vorgaben(strobo_max_hz=hz, strobo_max_dauer_s=dauer), jetzt)
        self.chat_vorschau_geraete = self.simulator.lies(bytes(bild))

    def _profil_grenzen(self, zustand: dict, jetzt: float, eigener_waechter: bool = False) -> dict:
        grenze = self.profil["max_helligkeit"]
        waechter = self.vorschau_blitze if eigener_waechter else self.blitze
        ergebnis = {}
        for geraet_id, e in zustand.items():
            hell = e.helligkeit if self._test_laeuft() else min(e.helligkeit, grenze)
            hell = waechter.begrenze(geraet_id, hell, jetzt, self.grenzen.strobo_max_hz)
            ergebnis[geraet_id] = e.kopie(helligkeit=hell)
        return ergebnis

    def _nur_testgeraet(self, jetzt: float) -> bytearray:
        """"Ein Gerät testen": nur seine Kanäle, alles andere 0. Blackout und Warmweiß machen es dunkel."""
        bild = bytearray(512)
        if self.overrides.blackout or self.overrides.warmweiss:
            return bild
        for kanal, wert in self.test_kanaele.items():
            bild[kanal - 1] = wert
        if self.test_bewegen:
            pan, tilt = self.test_bewegen
            winkel = 2 * math.pi * (time.monotonic() % 8.0) / 8.0      # ein Kreis in 8 Sekunden
            if pan:
                bild[pan - 1] = int(128 + 70 * math.sin(winkel))
            if tilt:
                bild[tilt - 1] = int(128 + 45 * math.cos(winkel))
        return bild

    def _test_einmischen(self, bild: bytearray) -> None:
        """Rohe Testwerte gelten nur, solange keine Override-Taste gedrückt ist."""
        if not (self.overrides.blackout or self.overrides.warmweiss):
            for kanal, wert in self.test_kanaele.items():
                bild[kanal - 1] = wert

    def _vorgaben(self) -> Vorgaben:
        hz, dauer = strobo_grenzen(self.profil, self.grenzen)
        if self.overrides.strobo_aus:
            hz = 0.0
        return Vorgaben(strobo_max_hz=hz, strobo_max_dauer_s=dauer, blackout=self.overrides.blackout,
                        strobo_aus=self.overrides.strobo_aus, software_blitz=frozenset(self.software_blitzt),
                        hazer_erlaubt=self.profil["hazer"] and not self.overrides.blackout)

    def notbild(self) -> bytes:
        """Falls beim Bauen etwas schiefgeht: letztes Bild halten, Blackout bleibt Blackout."""
        return bytes(512) if self.overrides.blackout else self.letztes_bild

    # --- Profile und Sitzung ----------------------------------------------

    def profil_laden(self, name: str) -> None:
        profil = self.profile.laden(name)
        with self.sperre:
            self.profil = profil
        self._sitzung_speichern()

    def profil_gespeichert(self, name: str) -> bool:
        """Wurde gerade das AKTIVE Profil gespeichert, gilt die neue Fassung sofort. Früher galt live weiter die alte,
        nach einem Neustart plötzlich die neue – was man sah, war nicht, was gespeichert war."""
        if name != self.profil.get("name"):
            return False
        self.profil_laden(name)
        return True

    def _sitzung_speichern(self) -> None:
        daten.schreibe_json(self.pfade.sitzung, {"profil": self.profil["name"], "automatik": self.automatik_an,
                                                 "audio": self.audio_auftrag, "ki_regie": self.regie.an,
                                                 "vorlauf_ms": self.vorlauf_ms,
                                                 "ton_bezug": dict(self.audio.bezuege)})

    def audio_quelle_setzen(self, auftrag: dict, merken: bool = True) -> str:
        """Tonquelle wählen. Gemerkt wird sie, damit sie nach einem Neustart von selbst wieder da ist.
        Fehlt gerade das gemerkte Gerät (zum Beispiel X-USB), ist eine andere Wahl nur die Notlösung: Der Wunsch bleibt,
        und sobald das Gerät wieder da ist, schaltet die App zurück (siehe tonwunsch.py)."""
        with self.audio_sperre:
            art = auftrag.get("art", "aus")
            wunsch = self.audio_auftrag or {}
            # Fehlt der Wunsch gerade? Beim Start nicht gefunden – oder er lief und ist weg (Kabel ab, Hub ohne Strom)
            wartet = self.tonwunsch.wartet_auf or (
                wunsch.get("name") if wunsch.get("art") == "eingang" and self.audio.weg_seit is not None
                and getattr(self.audio.quelle, "geraet_name", None) == wunsch.get("name") else None)
            try:
                if art != "eingang":
                    self.audio.vorlauf_setzen(0.0)          # Dateien und Testsignal: kein Weg durch die Luft
                if art == "aus":
                    self.audio.stoppen()
                elif art == "test":
                    self.audio.starten(quellen.Testsignal(float(auftrag.get("bpm", 120))), "Testsignal")
                elif art == "test_drop":
                    self.audio.starten(quellen.Testsignal(128, "drop"), "Testsong mit Drop")
                elif art == "datei":
                    name = Path(auftrag["name"]).name     # nie aus dem Ordner hinaus
                    self.audio.starten(quellen.Datei(self.pfade.audio / name), name)
                    auftrag = {"art": "datei", "name": name}
                elif art == "eingang":
                    kanaele = tuple(int(k) for k in (auftrag.get("kanaele") or (1,)))
                    rollen = rollen_pruefen(auftrag.get("rollen"))
                    quelle = quellen.Eingang(auftrag.get("geraet"), kanaele, name=auftrag.get("name"),
                                             api=auftrag.get("api"), rollen=rollen)
                    self.audio.vorlauf_setzen(vorlauf_fuer(quelle.geraet_name, self.vorlauf_ms))
                    self.audio.starten(quelle, f"Eingang: {quelle.geraet_name}")
                    auftrag = {"art": "eingang", "name": quelle.geraet_name, "api": quelle.api_name,
                               "kanaele": list(kanaele)}
                    if rollen:
                        auftrag["rollen"] = {r: list(k) for r, k in rollen.items()}
                else:
                    raise ValueError(f"Unbekannte Audioquelle: {art}")
            except quellen.AudioFehler as fehler:
                if not merken and art == "eingang" and auftrag.get("name") and auftrag.get("name") == wunsch.get("name"):
                    self.tonwunsch.warten(auftrag["name"])     # zum Beispiel nach „Probe ansehen“: weiter suchen
                raise ValueError(str(fehler)) from fehler
            if merken:
                if art != "aus" and wartet and auftrag.get("name") != wartet:
                    self.tonwunsch.warten(wartet)
                    self.audio_notloesung = auftrag
                    logging.warning("Ton: Notlösung „%s“ – „%s“ wird weiter gesucht und kommt automatisch zurück",
                                    self.audio.name, wartet)
                else:
                    self.audio_auftrag = {"art": "aus"} if art == "aus" else auftrag
                    self.audio_notloesung = None
                    self.tonwunsch.warten(None)
                    self._sitzung_speichern()
            return self.audio.name

    def audio_wunsch_oeffnen(self) -> None:
        """Das Wunsch-Gerät ist wieder da: Notlösung beenden, Geräteliste neu einlesen, Wunsch öffnen."""
        with self.audio_sperre:
            notloesung = self.audio_notloesung
            self.audio.stoppen()
            quellen.neu_einlesen()
            try:
                self.audio_quelle_setzen(self.audio_auftrag, merken=False)
            except ValueError:
                if notloesung:                         # dann wenigstens die Notlösung wieder
                    try:
                        self.audio_quelle_setzen(notloesung, merken=False)
                    except ValueError:
                        pass
                raise
            self.audio_notloesung = None
            self.tonwunsch.warten(None)

    def audio_geraete_neu_suchen(self) -> list:
        """Knopf „Geräte neu suchen“: Geräteliste neu einlesen, ohne die App neu zu starten. Läuft ein Eingang, gibt es
        dabei eine kurze Ton-Pause (PortAudio beendet beim Neu-Einlesen alle offenen Tonströme)."""
        with self.audio_sperre:
            laeuft = isinstance(self.audio.quelle, quellen.Eingang)
            aktuell = (self.audio_notloesung or self.audio_auftrag) if laeuft else None
            if laeuft:
                self.audio.stoppen()
            quellen.neu_einlesen()
            wunsch = self.audio_auftrag or {}
            if self.tonwunsch.wartet_auf and quellen.geraet_suchen(self.tonwunsch.wartet_auf, wunsch.get("api")) is not None:
                try:
                    self.audio_quelle_setzen(wunsch, merken=False)
                    self.audio_notloesung = None
                    self.tonwunsch.warten(None)
                    logging.info("Ton-Eingang „%s“ nach „Geräte neu suchen“ geöffnet", wunsch.get("name"))
                    aktuell = None
                except ValueError as fehler:
                    self.audio.fehler = str(fehler)
            if aktuell:
                try:
                    self.audio_quelle_setzen(aktuell, merken=False)
                except ValueError as fehler:
                    self.audio.fehler = str(fehler)
            return quellen.eingaenge()

    def audio_wunsch_aufgeben(self) -> None:
        """„Nicht mehr warten“: Die Notlösung wird das neue gemerkte Gerät."""
        with self.audio_sperre:
            if self.audio_notloesung:
                self.audio_auftrag = self.audio_notloesung
            self.audio_notloesung = None
            self.tonwunsch.warten(None)
            self._sitzung_speichern()

    def audio_stand(self) -> dict:
        """Für die Oberfläche: Was fehlt, was läuft als Notlösung."""
        return {"wartet_auf": self.tonwunsch.wartet_auf,
                "notloesung": bool(self.audio_notloesung) and self.tonwunsch.wartet_auf is not None}

    def _audio_wiederherstellen(self) -> None:
        """Nach dem Start: den zuletzt gewählten Eingang wieder öffnen (DMX bleibt trotzdem aus).
        Fehlt er, wird er alle 3 s gesucht und geht von selbst auf, sobald er angesteckt ist."""
        auftrag = self.audio_auftrag
        if not auftrag or auftrag.get("art") in (None, "aus"):
            return
        try:
            self.audio_quelle_setzen(auftrag, merken=False)
        except Exception as fehler:
            if auftrag.get("art") == "eingang" and auftrag.get("name"):
                self.tonwunsch.warten(auftrag["name"])
                logging.warning("Ton-Eingang „%s“ beim Start nicht da – wird alle 3 s gesucht", auftrag["name"])
                self.audio.fehler = (f"„{auftrag['name']}“ fehlt. Anstecken – es geht dann von selbst auf "
                                     f"(sucht alle 3 s).")
            else:
                logging.warning("Ton-Quelle ging beim Start nicht auf: %s", fehler)
                self.audio.fehler = f"Der zuletzt gewählte Ton-Eingang ging nicht auf ({fehler}). Auf der Live-Seite neu wählen."

    def _sitzung_laden(self) -> None:
        """Nach einem Neustart: Letztes Profil und Executor-Belegung kommen zurück. DMX bleibt aus."""
        sitzung = daten.lese_json(self.pfade.sitzung, {})
        try:
            self.profil = self.profile.laden(sitzung.get("profil") or ERSTES_PROFIL)
        except ValueError:
            self.profil = RUHE_PROFIL
        # Der Automatik-Fader startet immer bei 0 (3.12.: Das Licht soll ein Mensch fahren). Alter Schalter egal.
        self.audio_auftrag = sitzung.get("audio") if isinstance(sitzung.get("audio"), dict) else None
        vorlauf = sitzung.get("vorlauf_ms")
        self.vorlauf_ms = int(vorlauf) if isinstance(vorlauf, (int, float)) else None
        bezuege = sitzung.get("ton_bezug")
        self.audio.bezuege = {str(k): float(v) for k, v in bezuege.items() if isinstance(v, (int, float))} \
            if isinstance(bezuege, dict) else {}
        self.audio.bezug_gelernt = self._sitzung_speichern
        # KI-Regie: gemerkt wie gewählt; beim ersten Mal an, wenn ein Claude-Schlüssel da ist
        self.regie.an = bool(sitzung.get("ki_regie", self.ki.bereit()))
        self.regie.meldung = "wartet auf Musik" if self.regie.an else "aus"
        palette = self.profil.get("palette") or ["rot", "blau"]
        self.pult.farbe_1, self.pult.farbe_2 = palette[0], palette[1 % len(palette)]

    def faehigkeiten(self, geraet: dict) -> dict:
        """Was die Bedienung (und der Licht-Chat) zu einem Gerät wissen muss."""
        kanaele = [k for _, k in self.patch.typ(geraet).kanaele_im_modus(geraet["modus"])]
        typen = {k["typ"] for k in kanaele}
        grad = {k["typ"]: k.get("grad") for k in kanaele if k["typ"] in ("pan", "tilt")}
        gobos, farbrad = [], []
        for kanal in kanaele:
            plaetze = [b for b in kanal.get("bereiche", []) if b["typ"] == "platz"]
            if kanal["typ"] == "gobo":
                gobos = [b["name"] for b in plaetze]
            if kanal["typ"] == "farbrad":
                farbrad = [{"name": b.get("name"), "farbe": b.get("farbe")} for b in plaetze if b.get("farbe")]
        return {"id": geraet["id"], "name": geraet["name"], "gruppen": self.patch.alle_gruppen_von(geraet),
                "dimmer": "dimmer" in typen or bool(typen & {"rot", "gruen", "blau", "weiss"}),
                "farbe": "mischung" if typen & {"rot", "gruen", "blau"} else "rad" if farbrad else None,
                "farbrad": farbrad, "beweglich": "pan" in typen or "tilt" in typen, "gobos": gobos,
                "pan_grad": grad.get("pan"), "tilt_grad": grad.get("tilt"),
                "nummer": self.patch.geraete.index(geraet) + 1,
                "drehung": any(b["typ"] == "drehung" for k in kanaele for b in k.get("bereiche", []))}

    def positionen_setzen(self, positionen: dict) -> None:
        """Benannte Positionen ändern (Setup → Positionen). Alle Teile der Show benutzen dasselbe Verzeichnis."""
        buehne = self.buehne.daten.get("buehne", {"breite_m": 8.0, "tiefe_m": 5.0})
        neu = {}
        for name, punkt in (positionen or {}).items():
            name = str(name).strip()
            if not name or len(name) > 40:
                raise ValueError("Jede Position braucht einen Namen (höchstens 40 Zeichen).")
            try:
                x, y, z = (float(punkt[k]) for k in ("x", "y", "z"))
            except (KeyError, TypeError, ValueError) as fehler:
                raise ValueError(f"„{name}“: x, y und z müssen Zahlen sein (Meter).") from fehler
            if abs(x) > buehne["breite_m"] / 2 + 3 or not -3 <= y <= buehne["tiefe_m"] + 3 or not 0 <= z <= 8:
                raise ValueError(f"„{name}“ liegt zu weit weg von der Bühne.")
            neu[name] = {"x": round(x, 2), "y": round(y, 2), "z": round(z, 2)}
        with self.sperre:
            self.positionen.clear()
            self.positionen.update(neu)
            daten.schreibe_json(self.pfade.positions, {"_hinweis": "Benannte Positionen auf der Bühne (Meter). "
                                "x nach rechts vom Publikum aus, y in die Bühne, z nach oben (Kopfhöhe: Bühnenkante + 1,6 m).",
                                "platzhalter": False, "positionen": self.positionen})

    def gobos_der_gruppe(self, gruppe: str) -> list:
        """Gobo-Namen, die alle Geräte der Gruppe haben (ohne "Offen")."""
        listen = []
        for geraet in self.patch.in_gruppe(gruppe):
            namen = []
            for _, kanal in self.patch.typ(geraet).kanaele_im_modus(geraet["modus"]):
                if kanal["typ"] == "gobo":
                    namen += [b["name"] for b in kanal.get("bereiche", []) if b["typ"] == "platz"]
            listen.append([n for n in namen if n != "Offen"])
        gemeinsam = [n for n in (listen[0] if listen else []) if all(n in l for l in listen)]
        return gemeinsam or (listen[0] if listen else [])

    def show_aus_probe(self, name: str) -> dict:
        """Baut aus einer analysierten Probe die Sequenz mit demselben Namen."""
        analyse = self.proben.neu_analysieren(name)
        if analyse is None:
            raise ValueError(f"Probe {name!r} gibt es nicht.")
        vergeben = []                      # Farbpaare der anderen Songs: jeder Song bekommt möglichst sein eigenes
        for anderer in self.proben.namen():
            alte = self.pult.sequenzen.lesen(anderer) if anderer != name else None
            if alte and len(alte.get("farben") or []) == 2:
                vergeben.append(tuple(alte["farben"]))
        sequenz = show_bauen(analyse, self.patch, self.profil["palette"], self.gobos_der_gruppe, self.positionen,
                             vergeben=tuple(vergeben))
        with self.sperre:
            self.pult.sequenz_speichern(sequenz)
        return sequenz

    def _nachricht_merken(self, nachricht: dict) -> None:
        logging.info("Nachricht %s → %s: %s", nachricht["von"], nachricht["an"], nachricht["text"])
        self.rueckblick.ereignis("nachricht", von=nachricht["von"], an=nachricht["an"], text=nachricht["text"])

    def ablauf_schalten(self, wohin, wer: str = "") -> Optional[dict]:
        """Show-Ablauf: "weiter", "zurueck" oder eine Punkt-Nummer (ab 0, -1 = vor dem Anfang).
        Steht beim Punkt eine Fader-Seite und ist „Licht folgt“ an, blättert das Licht dorthin. Muss unter der Sperre laufen."""
        if wohin == "weiter":
            punkt = self.ablauf.weiter()
        elif wohin == "zurueck":
            punkt = self.ablauf.zurueck()
        else:
            punkt = self.ablauf.gehe_zu(int(wohin))
        if punkt and punkt["seite"] and self.ablauf.licht_seite_folgen:
            self.pult.seite_setzen(punkt["seite"])
        titel = punkt["titel"] if punkt else "vor dem Anfang"
        logging.info("Ablauf: jetzt %s (%s)", titel, wer or "?")
        self.rueckblick.ereignis("ablauf", punkt=titel, nummer=self.ablauf.aktuell + 1, wer=wer)
        return punkt

    def takt_stand(self, jetzt: Optional[float] = None) -> dict:
        """Für die Anzeige am Pult: Schlag im Takt (1 bis 4, so zählt auch „Go auf die Eins“), Tempo, Musik-Hinweis."""
        jetzt = time.monotonic() if jetzt is None else jetzt
        werte = self.audio.aktuell(jetzt)
        effekte = self.pult.effekte
        return {"schlag": schlag_im_takt(effekte.musik_beats) if effekte is not None else 0,
                "musik": werte is not None or bool(self.midi.clock_bpm()),
                "bpm": round(self._musik_bpm(), 1),
                "hinweis": self._hinweis_mit_x32(self.musik_hinweis.hinweis(werte, self.audio.drop_zaehler, jetzt))}

    def _hinweis_mit_x32(self, hinweis: Optional[dict]) -> Optional[dict]:
        """Rednerpult-Mikro am X32 offen (übers Netzwerk gelesen): ein Hinweis fürs Licht, nichts schaltet von selbst.
        Drop, Stopp und „Drop kommt“ sind wichtiger; „Ansage“ aus dem Ton wird dadurch genauer."""
        if hinweis is not None and hinweis.get("art") in ("drop", "stopp", "drop_kommt"):
            return hinweis
        if self.x32.ip and self.x32.rednerpult_offen():
            return {"art": "rednerpult", "text": "Rednerpult offen", "farbe": "gelb"}
        return hinweis

    def live_daten(self) -> dict:
        """Das schickt der Server laufend an die 3D-Vorschau."""
        with self.sperre:
            werte = self.audio.aktuell()
            return {"geraete": self.simulator.lies(self.letztes_bild),
                    "dmx_ein": self.ausgabe.eingeschaltet, "dmx": self.ausgabe.status(),
                    "rechner_warnung": self.stromwache.warnung(),
                    "meldungen": sorted(set(self.meldungen)),
                    "gesang": self.gesang.zustand(),
                    "profil": self.profil["name"], "engine": self.engine.zustand_text,
                    "reagiert": self.profil["beat_reaktion"] > 0,
                    "overrides": vars(self.overrides), "blitzt": self.blitzt,
                    "test_laeuft": self._test_laeuft(), "version": VERSION,
                    "update": self.update.status(),
                    "pult": self.pult.status(), "automatik": self.automatik_an,
                    "song": self.song.zustand(), "tempo": round(self._musik_bpm(), 1), "takt": self.takt_stand(),
                    "ablauf": self.ablauf.kurz(), "nachrichten": self.nachrichten.stand(),
                    "plaetze": self.fernbedienung.hub.plaetze(), "x32": self.x32.kurz(),
                    "erkennung": self.song.erkennung_zustand(), "zwischenlicht": self.zwischenlicht.status(),
                    "mitschnitt": {"song": self.mitschnitt.song, "status": self.mitschnitt.status},
                    "midi": self.midi.kurz(), "follow_spot": self.follow_spot.zustand(),
                    "einmessen": self.einmessen.geraet["id"] if self.einmessen.geraet else None,
                    "aufnahme": {"name": self.aufnahme_name, "weitere": self.aufnahme_weitere,
                                 "sekunden": round(len(self.audio.aufnahme or []) * 512 / 44100, 1),
                                 "markierungen": len(self.aufnahme_marken)},
                    "vorschau": {"geraete": self.vorschau_geraete},
                    "chat_vorschau": ({"geraete": self.chat_vorschau_geraete, "cue": self.chat.entwurf["cue"]}
                                      if self.chat_vorschau_geraete is not None and self.chat.entwurf else None),
                    "chat_denkt": self.chat.denkt, "start_meldungen": daten.START_MELDUNGEN,
                    "ki_regie": self.regie.status(),
                    "strobo_erlaubt": self.profil["strobo"] != "aus",
                    "hazer_erlaubt": self.profil["hazer"],
                    "audio": {"quelle": self.audio.name, "fehler": self.audio.fehler, **self.audio_stand(),
                              "erkennung": self.audio.beat_erkennung, "beats": self.audio.beat_zaehler,
                              "werte": vars(werte) if werte else None, "gesundheit": self.audio.gesundheit()}}

    def buehnen_aufbau(self) -> dict:
        return {"buehne": self.buehne.daten["buehne"], "publikum": self.buehne.publikum,
                "traverse": self.buehne.traverse, "geraete": self.simulator.aufbau(),
                "positionen": self.positionen}

    # --- Die Schleife -----------------------------------------------------

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return                                    # läuft schon (nie zwei Show-Threads)
        self.rueckblick.ereignis("programm", version=VERSION)
        self.midi.starten()
        self.regie.starten()
        if self.x32.ip:
            self.x32.starten()
        self._stopp.clear()
        self._thread = threading.Thread(target=self._schleife, name="Show", daemon=True)
        self._thread.start()
        threading.Thread(target=self._audio_wiederherstellen, name="Ton wieder öffnen", daemon=True).start()
        self.tonwunsch.starten()
        self.stromwache.starten()
        threading.Thread(target=self.fernbedienung.automatisch_starten, name="Netz-Server", daemon=True).start()
        threading.Thread(target=self._erkennen_schleife, name="Song-Erkennung", daemon=True).start()

    def stopp(self) -> None:
        """Beenden. Läuft genau einmal (beim Beenden riefen es uvicorn und start.beenden() gleichzeitig auf – das
        schloss den Ton doppelt und stürzte ab). Ein zweiter Aufruf wartet, bis der erste fertig ist.
        Reihenfolge: Bild-Takt anhalten, dann sofort Blackout, dann der Rest. Jeder Schritt einzeln abgesichert."""
        with self._stopp_sperre:
            erster = not self._stopp_begonnen
            self._stopp_begonnen = True
        if not erster:
            self._stopp_fertig.wait(timeout=8.0)
            return
        try:
            self._stopp.set()
            schritte = [("Bild-Takt", lambda: self._thread is not None and self._thread.join(timeout=1.0)),
                        ("DMX aus (Blackout)", self.ausgabe.ausschalten),
                        ("Ton-Wunsch", self.tonwunsch.stoppen), ("Stromwache", self.stromwache.stoppen), ("Ton", self.audio.stoppen), ("MIDI", self.midi.stoppen), ("KI-Regie", self.regie.stoppen), ("X32", self.x32.stoppen),
                        ("Fernbedienung", self.fernbedienung.ausschalten)]
            for name, schritt in schritte:
                try:
                    schritt()
                except Exception:
                    logging.exception("Beenden: %s", name)
        finally:
            self._stopp_fertig.set()

    def _geschlafen(self, sekunden: float) -> None:
        minuten = round(sekunden / 60, 1)
        logging.warning("Der Mac hat geschlafen (etwa %s Minuten). Deckel offen lassen, Netzteil anstecken.", minuten)
        try:
            self.rueckblick.ereignis("schlaf", minuten=minuten)
        except Exception:
            logging.exception("Rückblick")

    def _erkennen_schleife(self) -> None:
        """Song-Erkennung: alle 0,5 s vergleichen, alle 10 s neue oder geänderte Aufnahmen einlesen."""
        vorbereitet = -99.0
        while not self._stopp.wait(0.5):
            try:
                if time.monotonic() - vorbereitet > 10.0:
                    vorbereitet = time.monotonic()
                    self.song.erkennen_vorbereiten()
                self.song.erkennen_takt()
            except Exception:
                logging.exception("Song-Erkennung")

    def _schleife(self) -> None:
        abstand = 1.0 / BILDER_PRO_SEKUNDE
        naechstes = time.monotonic()
        wand_vorher, uhr_vorher = time.time(), time.monotonic()
        while not self._stopp.is_set():
            beginn = time.monotonic()
            # Hat der Mac geschlafen? Dann ist die Wanduhr weit gesprungen, die Programm-Uhr aber nicht.
            wand = time.time()
            geschlafen = (wand - wand_vorher) - (beginn - uhr_vorher)
            wand_vorher, uhr_vorher = wand, beginn
            if geschlafen > SCHLAF_AB_S:
                self._geschlafen(geschlafen)
                naechstes = beginn
            try:
                bild = self.baue_bild(beginn)
            except Exception as fehler:
                # Die Show läuft weiter, auch wenn ein Bild misslingt.
                logging.exception("Bild konnte nicht gebaut werden")
                self.meldungen = [f"Interner Fehler: {fehler}"]
                bild = self.notbild()
            self.ausgabe.setze_bild(bild)
            # Fester Takt: Verspätete Bilder verschieben nicht alle folgenden.
            naechstes += abstand
            rest = naechstes - time.monotonic()
            if rest > 0:
                time.sleep(rest)
            else:
                naechstes = time.monotonic()
