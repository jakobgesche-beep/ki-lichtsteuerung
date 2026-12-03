"""Wunsch-Eingang (3.12.): X-USB fehlte beim Start, kam nach dem Anstecken nicht in die Liste, das MacBook-Mikrofon
wurde gespeichert. Jetzt: Wunsch bleibt gemerkt, wird gesucht, kommt von selbst zurück; Notlösung überschreibt nichts."""
import logging
import time

import numpy as np
import pytest

from lichtsteuerung import daten
from lichtsteuerung.audio import quellen
from lichtsteuerung.audio.quellen import ABTASTRATE, BLOCK, AudioFehler
from lichtsteuerung.show import Show

MIKRO = "MacBook Air-Mikrofon"
X32 = "X-USB"


class Rechner:
    """Was angesteckt ist (`da`) und was PortAudio davon sieht (`pa`, nur nach neu_einlesen aktuell)."""

    def __init__(self, da=(MIKRO,)):
        self.da = set(da)
        self.pa = set(self.da)
        self.offen = []
        self.eingelesen = 0

    def neu_einlesen(self):
        assert not self.offen, "PortAudio neu eingelesen, obwohl ein Tonstrom offen war (der wäre abgerissen)"
        self.eingelesen += 1
        self.pa = set(self.da)

    def eingaenge(self):
        return [{"nummer": i, "name": n, "kanaele": 2, "api": "Core Audio"} for i, n in enumerate(sorted(self.pa))]

    def geraet_suchen(self, name, api=None):
        return 0 if name in self.pa else None

    def im_system(self):
        return set(self.da)

    def eingang(self):
        rechner = self

        class Eingang:
            def __init__(self, geraet=None, kanaele=(1,), name=None, api=None, rollen=None):
                if name is None:
                    name = sorted(rechner.pa)[geraet]
                if name not in rechner.pa:
                    raise AudioFehler(f"Der Eingang „{name}“ ist nicht da. Ist das Gerät angesteckt?")
                self.geraet_name, self.api_name, self.kanaele, self.rollen = name, "Core Audio", tuple(kanaele), None
                rechner.offen.append(self)

            def lies(self):
                time.sleep(BLOCK / ABTASTRATE)
                return np.zeros(BLOCK, np.float32)

            def schliessen(self):
                if self in rechner.offen:
                    rechner.offen.remove(self)

        return Eingang


@pytest.fixture
def aufbau(tmp_path, monkeypatch):
    rechner = Rechner(da=(MIKRO, X32))
    monkeypatch.setattr(quellen, "Eingang", rechner.eingang())
    monkeypatch.setattr(quellen, "neu_einlesen", rechner.neu_einlesen)
    monkeypatch.setattr(quellen, "eingaenge", rechner.eingaenge)
    monkeypatch.setattr(quellen, "geraet_suchen", rechner.geraet_suchen)
    daten.einrichten(tmp_path / "d")
    pfade = daten.Pfade(tmp_path / "d", daten.PROJEKT / "catalog")
    erste = Show(pfade)
    erste.audio_quelle_setzen({"art": "eingang", "name": X32})        # so war es gemerkt
    erste.audio.stoppen()
    assert erste.audio_auftrag["name"] == X32

    def neue_show(da):
        rechner.da = set(da)
        rechner.pa = set(da)                                           # PortAudio liest beim Start einmal ein
        show = Show(pfade)
        show.tonwunsch.im_system = rechner.im_system
        return show

    yield rechner, neue_show, pfade


def test_x_usb_fehlt_beim_start_und_geht_von_selbst_auf(aufbau, caplog):
    rechner, neue_show, _ = aufbau
    show = neue_show([MIKRO])
    with caplog.at_level(logging.INFO):
        show._audio_wiederherstellen()
        assert show.tonwunsch.wartet_auf == X32 and "fehlt" in show.audio.fehler
        assert show.audio_stand() == {"wartet_auf": X32, "notloesung": False}
        assert show.tonwunsch.schritt() is None                       # noch nicht angesteckt
        rechner.da.add(X32)                                           # jetzt angesteckt (PortAudio sieht es noch nicht)
        assert show.tonwunsch.schritt() == X32
    assert show.audio.name == f"Eingang: {X32}" and show.tonwunsch.wartet_auf is None
    assert "beim Start nicht da" in caplog.text and "wieder da – automatisch geöffnet" in caplog.text
    show.audio.stoppen()


def test_notloesung_ueberschreibt_den_wunsch_nicht(aufbau):
    """Genau der Fehler vom 3.12.: MacBook-Mikro gewählt, gespeichert, X-USB war für den Abend weg."""
    rechner, neue_show, pfade = aufbau
    show = neue_show([MIKRO])
    show._audio_wiederherstellen()
    show.audio_quelle_setzen({"art": "eingang", "geraet": 0})       # in der Not: MacBook-Mikrofon
    assert show.audio.name == f"Eingang: {MIKRO}"
    assert show.audio_auftrag["name"] == X32 and show.audio_stand() == {"wartet_auf": X32, "notloesung": True}
    assert Show(pfade).audio_auftrag["name"] == X32                   # auch auf der Platte bleibt der Wunsch
    assert show.tonwunsch.schritt() is None                           # X-USB noch nicht da: Notlösung läuft weiter
    assert show.audio.name == f"Eingang: {MIKRO}"
    eingelesen = rechner.eingelesen
    rechner.da.add(X32)
    assert show.tonwunsch.schritt() == X32                            # Systemliste sieht es → umschalten
    assert show.audio.name == f"Eingang: {X32}" and rechner.eingelesen == eingelesen + 1
    assert show.audio_notloesung is None and show.audio_stand()["wartet_auf"] is None
    show.audio.stoppen()


def test_nicht_mehr_warten_macht_die_notloesung_zum_wunsch(aufbau):
    _, neue_show, pfade = aufbau
    show = neue_show([MIKRO])
    show._audio_wiederherstellen()
    show.audio_quelle_setzen({"art": "eingang", "geraet": 0})
    show.audio_wunsch_aufgeben()
    assert show.audio_auftrag["name"] == MIKRO and show.tonwunsch.wartet_auf is None
    assert Show(pfade).audio_auftrag["name"] == MIKRO
    show.audio.stoppen()


def test_aus_waehlen_beendet_das_warten(aufbau):
    _, neue_show, _ = aufbau
    show = neue_show([MIKRO])
    show._audio_wiederherstellen()
    show.audio_quelle_setzen({"art": "aus"})
    assert show.tonwunsch.wartet_auf is None and show.audio_auftrag == {"art": "aus"}


def test_geraete_neu_suchen_ohne_neustart(aufbau):
    """X-USB nach dem Start angesteckt: Knopf „Geräte neu suchen“ – es steht in der Liste, der Ton läuft weiter."""
    rechner, neue_show, _ = aufbau
    show = neue_show([MIKRO])
    show.audio_quelle_setzen({"art": "eingang", "geraet": 0})       # MacBook-Mikro läuft (bewusst gewählt)
    rechner.da.add(X32)
    assert X32 not in [e["name"] for e in quellen.eingaenge()]       # PortAudio kennt es noch nicht
    liste = show.audio_geraete_neu_suchen()
    assert X32 in [e["name"] for e in liste]
    assert show.audio.name == f"Eingang: {MIKRO}"                     # danach läuft derselbe Eingang wieder
    show.audio.stoppen()


def test_neu_suchen_oeffnet_den_fehlenden_wunsch(aufbau):
    rechner, neue_show, _ = aufbau
    show = neue_show([MIKRO])
    show._audio_wiederherstellen()
    show.audio_quelle_setzen({"art": "eingang", "geraet": 0})       # Notlösung
    rechner.da.add(X32)
    show.audio_geraete_neu_suchen()
    assert show.audio.name == f"Eingang: {X32}" and show.audio_stand() == {"wartet_auf": None, "notloesung": False}
    show.audio.stoppen()


def test_x_usb_faellt_waehrend_der_show_aus_notloesung_bleibt_notloesung(aufbau):
    rechner, neue_show, _ = aufbau
    show = neue_show([MIKRO, X32])
    show._audio_wiederherstellen()
    assert show.audio.name == f"Eingang: {X32}"
    show.audio.weg_seit = time.time()                                 # Kabel ab: der Ton-Faden meldet „weg“
    rechner.da.discard(X32)
    rechner.pa.discard(X32)
    show.audio_quelle_setzen({"art": "eingang", "name": MIKRO})
    assert show.audio_auftrag["name"] == X32 and show.audio_stand() == {"wartet_auf": X32, "notloesung": True}
    show.audio.stoppen()
