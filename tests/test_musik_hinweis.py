"""Musik hilft dem Menschen am Pult: Takt-Punkte, Tempo und Hinweise (Drop kommt, Ansage, Applaus …)."""
import time
from dataclasses import replace

import pytest

from lichtsteuerung import daten, tablet
from lichtsteuerung.audio.analyse import Messwerte
from lichtsteuerung.musik_hinweis import MusikHinweis, schlag_im_takt
from lichtsteuerung.show import Show

MUSIK = Messwerte(tempo_bpm=120.0, leise=False, energie=0.6)


@pytest.fixture
def show(tmp_path):
    daten.einrichten(tmp_path / "d")
    return Show(daten.Pfade(tmp_path / "d", daten.PROJEKT / "catalog"))


def test_schlag_im_takt_zaehlt_eins_bis_vier():
    assert [schlag_im_takt(b) for b in (0, 0.9, 1.0, 2.5, 3.99, 4.0, 7.2)] == [1, 1, 2, 3, 4, 1, 4]


def test_hinweise_mit_vorrang():
    h = MusikHinweis()
    assert h.hinweis(None, 0, 0.0) is None
    assert h.hinweis(MUSIK, 0, 0.0) is None                                     # Musik läuft, nichts Besonderes
    assert h.hinweis(replace(MUSIK, leise=True), 0, 0.1)["text"] == "leise"
    assert h.hinweis(replace(MUSIK, applaus=True, leise=True), 0, 0.2)["art"] == "applaus"
    rede = h.hinweis(replace(MUSIK, rede=True, applaus=True), 0, 0.3)
    assert rede == {"art": "rede", "text": "Ansage", "farbe": "gelb"}
    assert h.hinweis(replace(MUSIK, spannung=0.5, rede=True), 0, 0.4)["text"] == "Drop kommt"
    assert h.hinweis(replace(MUSIK, stopp=True, spannung=0.5), 0, 0.5)["farbe"] == "rot"
    assert h.hinweis(replace(MUSIK, schlagzeug_solo=True), 0, 0.6)["text"] == "Schlagzeug-Solo"


def test_drop_bleibt_drei_sekunden_stehen():
    h = MusikHinweis()
    assert h.hinweis(MUSIK, 4, 10.0) is None              # erster Blick: Zähler nur merken, kein alter Drop
    assert h.hinweis(MUSIK, 5, 10.1)["text"] == "DROP!"   # der Drop-Zähler ist weitergegangen
    assert h.hinweis(replace(MUSIK, stopp=True), 5, 12.9)["art"] == "drop"
    assert h.hinweis(MUSIK, 5, 13.2) is None


def test_takt_stand_fuer_mac_und_ipad(show):
    show.pult.effekte.musik_beats = 6.5                    # dritter Schlag im zweiten Takt
    stand = show.takt_stand()
    assert stand["schlag"] == 3 and stand["musik"] is False and stand["hinweis"] is None and stand["bpm"] > 0
    show.audio.messwerte, show.audio.zeitpunkt = replace(MUSIK, rede=True), time.monotonic()
    assert show.takt_stand()["musik"] is True and show.takt_stand()["hinweis"]["text"] == "Ansage"
    assert show.live_daten()["takt"]["schlag"] == 3
    with show.sperre:
        musik = tablet.stand(show, False)["musik"]
    assert musik["schlag"] == 3 and musik["hinweis"]["art"] == "rede"
