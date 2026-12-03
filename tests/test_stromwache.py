"""Akku und Deckel während der Show (3.12.: Hub ohne Strom → Akku → Deckel zu → Mac schlief 1,5 Stunden)."""
import logging

from lichtsteuerung import daten
from lichtsteuerung.show import Show
from lichtsteuerung.stromwache import Stromwache


def _show(tmp_path):
    daten.einrichten(tmp_path / "d")
    return Show(daten.Pfade(tmp_path / "d", daten.PROJEKT / "catalog"))


def test_zuhause_ohne_dmx_keine_warnung(tmp_path, caplog):
    show = _show(tmp_path)
    stand = {"netzteil": False, "deckel_zu": False}
    wache = Stromwache(show, stand=lambda: stand, dmx_an=lambda: False)
    with caplog.at_level(logging.INFO):
        wache.pruefen()
    assert wache.warnung() is None and "AKKU" not in caplog.text


def test_akku_und_deckel_waehrend_der_show(tmp_path, caplog):
    show = _show(tmp_path)
    stand = {"netzteil": True, "deckel_zu": False}
    wache = Stromwache(show, stand=lambda: stand, dmx_an=lambda: True)   # DMX wird nicht wirklich eingeschaltet
    wache.pruefen()
    assert wache.warnung() is None
    with caplog.at_level(logging.INFO):
        stand["netzteil"] = False
        wache.pruefen()
        assert "AKKU" in wache.warnung()
        stand["deckel_zu"] = True
        wache.pruefen()
        assert "Deckel" in wache.warnung()
        stand.update(netzteil=True, deckel_zu=False)
        wache.pruefen()
    assert wache.warnung() is None
    assert "läuft jetzt auf AKKU" in caplog.text and "Deckel ist ZU" in caplog.text and "wieder am Netzteil" in caplog.text
    tag = show.rueckblick.tage()[0]
    auswertung = show.rueckblick.zusammenfassung(tag)
    texte = [e["text"] for e in auswertung["ereignisse"]]
    assert "Mac läuft auf Akku" in texte and "MacBook-Deckel zu" in texte and "Mac wieder am Netzteil" in texte
    assert any("Netzteil direkt in den Mac" in h for h in auswertung["hinweise"])
    show.stromwache = wache
    assert show.live_daten()["rechner_warnung"] is None
    stand["netzteil"] = False
    wache.pruefen()
    assert "AKKU" in show.live_daten()["rechner_warnung"]
