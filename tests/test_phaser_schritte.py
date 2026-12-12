"""Eigene Phaser Schritt für Schritt wie am Pult: Werte setzen, Store Step, nächste Werte, Store Step, Store Phaser."""
import pytest

from lichtsteuerung.befehle import BefehlsFehler, Befehlszeile
from lichtsteuerung.buehne import Buehne
from lichtsteuerung.patch import Patch
from lichtsteuerung.show import Show

PARS = ["par-1", "par-2", "par-3", "par-4"]


@pytest.fixture
def show(pfade, katalog):
    patch = Patch(pfade.fixtures, katalog)
    patch.hinzufuegen("test/par", "6", 4, "PAR 1-4", gruppen=["PARs"])
    patch.hinzufuegen("test/kopf", "7", 2, "Kopf 1-2", gruppen=["Spots"])
    patch.speichern()
    buehne = Buehne(pfade.stage)
    for geraet, x in (("kopf-1", -1.4), ("kopf-2", 1.4)):
        buehne.setze_geraet(geraet, {"ort": "traverse", "x": x, "y": 2, "z": 3.9, "montage": "haengend",
                                     "drehung_grad": 180})
    buehne.speichern()
    s = Show(pfade)
    s.automatik_an = False
    return s


@pytest.fixture
def befehl(show):
    return Befehlszeile(show)


def _hell(show, beats):
    """Licht nach `beats` Schlägen (Phaser mit festem Tempo, damit die Musik nicht mitspielt)."""
    pult = show.pult
    pult.effekte.musik_beats = beats
    bild = pult.anwenden({}, 0.0, 120.0)
    return [round(bild[g].helligkeit, 2) for g in PARS]


def test_store_step_baut_einen_dimmer_phaser(show, befehl):
    pult = show.pult
    befehl.ausfuehren("Group PARs At 100")
    assert befehl.ausfuehren("Store Step").startswith("Step 1 gespeichert")
    assert pult.programmer.werte == {}                       # der Wert steckt jetzt im Phaser
    befehl.ausfuehren("At 0")
    assert _hell(show, 0.0) == [0, 0, 0, 0]                  # neue Werte für Step 2 sieht man sofort
    assert "Phaser läuft" in befehl.ausfuehren("Store Step")
    effekt = pult.programmer.effekte[0]
    assert effekt["schritte"] == [{"helligkeit": 1.0}, {"helligkeit": 0.0}]
    assert effekt["ziel"] == {"geraete": PARS} and effekt["relativ"] == [] and effekt["beats"] == 4
    assert pult.status()["aufnahme_schritte"] == 2
    assert _hell(show, 0.0) == [1, 1, 1, 1]                  # alle zusammen (Phase 0), Step 1
    assert _hell(show, 2.0) == [0, 0, 0, 0]                  # nach 2 Schlägen Step 2


def test_store_phaser_nimmt_die_aufnahme_und_beendet_sie(show, befehl):
    pult = show.pult
    for wert in (100, 30, 0):
        befehl.ausfuehren(f"Group PARs At {wert}")
        befehl.ausfuehren("Store Step")
    befehl.ausfuehren("Group PARs")
    pult.programmer.effekt_dazu({"art": "kreis", "ziel": {"gruppe": "Spots"}})   # ein anderer Effekt kam danach
    befehl.ausfuehren('Store Phaser 7 "Atmen"')
    eintrag = pult.pools.lesen("phaser", 7)
    assert eintrag["name"] == "Atmen" and len(eintrag["schritte"]) == 3 and "aufnahme" not in eintrag
    assert pult.status()["aufnahme_schritte"] == 0
    assert all("aufnahme" not in e for e in pult.programmer.effekte)
    befehl.ausfuehren("Group PARs At 50")
    befehl.ausfuehren("Store Step")                          # neue Aufnahme ersetzt den fertigen Dimmer-Phaser
    dimmer = [e for e in pult.programmer.effekte if e.get("schritte")]
    assert len(dimmer) == 1 and dimmer[0]["schritte"] == [{"helligkeit": 0.5}]


def test_delete_step_und_oops(show, befehl):
    pult = show.pult
    befehl.ausfuehren("Group PARs At 100")
    befehl.ausfuehren("Store Step")
    befehl.ausfuehren("At 20")
    befehl.ausfuehren("Store Step")
    assert befehl.ausfuehren("Delete Step") == "Step 2 weg, 1 bleiben."
    assert pult.programmer.effekte[0]["schritte"] == [{"helligkeit": 1.0}] and pult.programmer.effekte[0]["beats"] == 2
    pult.rueckgaengig()                                      # Oops holt Step 2 zurück
    assert len(pult.programmer.effekte[0]["schritte"]) == 2
    pult.rueckgaengig()                                      # und davor: der Wert stand im Programmer
    assert pult.programmer.werte["par-1"]["helligkeit"] == 0.2 and pult.programmer.effekte[0]["schritte"] == [{"helligkeit": 1.0}]
    assert befehl.ausfuehren("Delete Step").startswith("Letzter Step weg")
    assert pult.programmer.effekte == [] and pult.programmer.werte["par-1"]["helligkeit"] == 0.2
    with pytest.raises(BefehlsFehler, match="kein Phaser"):
        befehl.ausfuehren("Delete Step")


def test_store_step_ohne_werte_und_im_cue_ohne_merker(show, befehl):
    pult = show.pult
    with pytest.raises(BefehlsFehler, match="Erst Geräte wählen"):
        befehl.ausfuehren("Store Step")
    befehl.ausfuehren("Group PARs At 100")
    befehl.ausfuehren("Store Step")
    befehl.ausfuehren("At 0")
    befehl.ausfuehren("Store Step")
    cue = pult.programmer.als_cue("Test")
    assert cue["effekte"][0]["schritte"] and "aufnahme" not in cue["effekte"][0]


def test_store_step_mit_positionen_auf_koepfen(show, befehl):
    pult = show.pult
    befehl.ausfuehren("Group Spots")
    pult.programmer.setzen(["kopf-1", "kopf-2"], {"position": "Mitte", "helligkeit": 1.0})
    befehl.ausfuehren("Store Step")
    befehl.ausfuehren("Pan At 40")
    befehl.ausfuehren("Store Step")
    effekt = pult.programmer.effekte[0]
    assert effekt["schritte"][0] == {"position": "Mitte", "helligkeit": 1.0}
    assert effekt["schritte"][1] == {"pan": 40.0, "tilt": 0.0}
    assert effekt["ziel"] == {"geraete": ["kopf-1", "kopf-2"]}
    assert not any(k in w for w in pult.programmer.werte.values() for k in ("pan", "tilt", "position"))
    # Gemischt: von der Position (auf jeden Kopf anders gezielt) zu Pan 40 – der Kopf fährt dazwischen
    pult.effekte.musik_beats = 0.0
    start = pult.anwenden({}, 0.0, 120.0)["kopf-1"]
    pult.effekte.musik_beats = 1.0
    mitte = pult.anwenden({}, 0.0, 120.0)["kopf-1"]
    pult.effekte.musik_beats = 2.0
    ende = pult.anwenden({}, 0.0, 120.0)["kopf-1"]
    assert ende.pan == pytest.approx(40.0) and ende.tilt == pytest.approx(0.0)
    assert start.pan != pytest.approx(40.0)
    assert min(start.pan, ende.pan) < mitte.pan < max(start.pan, ende.pan)


def test_store_step_mit_verschiedenen_werten_je_geraet(show, befehl):
    """Ein Fächer (Pan -30 … 30) als Schritt: jeder Kopf behält seinen eigenen Wert, wie am Pult."""
    pult = show.pult
    befehl.ausfuehren("Group Spots")
    befehl.ausfuehren("Pan At -30 Thru 30")
    befehl.ausfuehren("At 100")
    befehl.ausfuehren("Store Step")
    befehl.ausfuehren("Pan At 0")
    befehl.ausfuehren("Store Step")
    schritte = pult.programmer.effekte[0]["schritte"]
    assert schritte[0]["helligkeit"] == 1.0
    assert schritte[0]["je_geraet"] == {"kopf-1": {"pan": -30.0}, "kopf-2": {"pan": 30.0}}
    assert "je_geraet" not in schritte[1]
    pult.effekte.musik_beats = 0.0
    bild = pult.anwenden({}, 0.0, 120.0)
    assert bild["kopf-1"].pan == pytest.approx(-30.0) and bild["kopf-2"].pan == pytest.approx(30.0)
    pult.effekte.musik_beats = 2.0
    bild = pult.anwenden({}, 0.0, 120.0)
    assert bild["kopf-1"].pan == pytest.approx(0.0) and bild["kopf-2"].pan == pytest.approx(0.0)
    befehl.ausfuehren('Store Phaser 9 "Fächer zu"')
    assert pult.pools.lesen("phaser", 9)["schritte"][0]["je_geraet"]["kopf-2"] == {"pan": 30.0}
