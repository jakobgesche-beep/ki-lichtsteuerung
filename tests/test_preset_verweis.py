"""Presets als Verweis wie am Profi-Pult: Nummern je Feature („Preset 4.2“), Cues merken sich den Verweis,
Update am Preset ändert alle Cues, Drehen am Wert löst den Verweis, gelöschte Presets lassen die Cues stehen."""
import json

import pytest
from fastapi.testclient import TestClient

from lichtsteuerung import presets as pr
from lichtsteuerung.befehle import BefehlsFehler, Befehlszeile
from lichtsteuerung.farben import farbe as lies_farbe
from lichtsteuerung.patch import Patch
from lichtsteuerung.server import erstelle_app
from lichtsteuerung.show import Show


@pytest.fixture
def show(ordner, pfade, katalog):
    from lichtsteuerung.katalog import Katalog
    patch = Patch(pfade.fixtures, Katalog(pfade.katalog))
    patch.hinzufuegen("test/par", "6", 4, "PAR 1-4", gruppen=["PARs"])
    patch.speichern()
    s = Show(pfade)
    s.automatik_an = False
    return s


@pytest.fixture
def befehl(show):
    return Befehlszeile(show)


def farbe_im_bild(show, geraet):
    """Die Farbe, die der Fader gerade ausgibt (aus dem Tracking des laufenden Cues)."""
    executor = show.pult.executor(1)
    zustand, _, _ = executor.tracking(*show.pult._welt(), presets=show.pult.preset_werte)
    return tuple(round(x, 3) for x in zustand[geraet].farbe)


def test_kennung_hin_und_zurueck():
    assert pr.kennung("farbe", 2) == "4.2" and pr.lies_kennung("4,2") == ("farbe", 2)
    for falsch in ("9.1", "4.0", "rot", "4.1000"):
        with pytest.raises(ValueError):
            pr.lies_kennung(falsch)


def test_alte_presets_bekommen_nummern():
    alt = [{"name": "A", "art": "farbe", "werte": {}}, {"name": "B", "art": "dimmer", "werte": {}},
           {"name": "C", "art": "farbe", "werte": {}, "nr": 1}]
    assert [p["nr"] for p in pr.nummerieren(alt)] == [2, 1, 1]


def test_store_preset_und_cue_merkt_den_verweis(show, befehl):
    befehl.ausfuehren("Group PARs Color Rot")
    assert befehl.ausfuehren("Store Preset 4.3 Meine Farbe") == "Preset 4.3 „Meine Farbe“ gespeichert (4 Geräte)"
    assert show.pult.programmer.werte["par-1"]["presets"] == {"farbe": 3}
    befehl.ausfuehren("Store Exec 1")
    cue = show.pult.executor(1).sequenz["cues"][0]
    assert all(w.get("presets") == {"farbe": 3} for w in cue["werte"])


def test_update_am_preset_aendert_den_cue(show, befehl):
    befehl.ausfuehren("Group PARs Color Rot")
    befehl.ausfuehren("Store Preset 4.1")
    befehl.ausfuehren("Store Exec 1")
    befehl.ausfuehren("Clear")
    show.pult.go(1, 0.0)
    assert farbe_im_bild(show, "par-1") == tuple(round(x, 3) for x in lies_farbe("rot"))
    befehl.ausfuehren("Group PARs Color Blau")
    assert befehl.ausfuehren("Update Preset 4.1") == "Preset 4.1 geändert (4 Geräte)"
    assert farbe_im_bild(show, "par-1") == tuple(round(x, 3) for x in lies_farbe("blau"))


def test_preset_abrufen_per_nummer_und_drehen_loest_den_verweis(show, befehl):
    befehl.ausfuehren("Group PARs Dimmer At 70")
    befehl.ausfuehren("Store Preset 1.2 Siebzig")
    befehl.ausfuehren("Clear")
    befehl.ausfuehren("Fixture 1 + 2 Preset 1.2")
    assert show.pult.programmer.werte["par-1"] == {"helligkeit": 0.7, "presets": {"dimmer": 2}}
    befehl.ausfuehren("At 40")                           # hart gesetzt: kein Verweis mehr
    assert show.pult.programmer.werte["par-1"] == {"helligkeit": 0.4}


def test_verweis_auf_anderes_feature_bleibt(show, befehl):
    befehl.ausfuehren("Group PARs Color Rot")
    befehl.ausfuehren("Store Preset 4.1")
    befehl.ausfuehren("At 50")
    assert show.pult.programmer.werte["par-1"]["presets"] == {"farbe": 1}


def test_geloeschtes_preset_laesst_den_cue_stehen(show, befehl):
    befehl.ausfuehren("Group PARs Color Gruen")
    befehl.ausfuehren("Store Preset 4.5")
    befehl.ausfuehren("Store Exec 1")
    befehl.ausfuehren("Clear")
    befehl.ausfuehren("Delete Preset 4.5")
    show.pult.go(1, 0.0)
    assert farbe_im_bild(show, "par-1") == tuple(round(x, 3) for x in lies_farbe("gruen"))
    with pytest.raises(BefehlsFehler, match="Preset 4.5 gibt es nicht"):
        befehl.ausfuehren("Group PARs Preset 4.5")


def test_preset_fuer_neue_geraete_nimmt_das_erste(show, befehl):
    befehl.ausfuehren("Fixture 1 Color Rot")
    befehl.ausfuehren("Store Preset 4.1")
    befehl.ausfuehren("Clear")
    befehl.ausfuehren("Fixture 3 Preset 4.1")
    assert show.pult.programmer.werte["par-3"]["farbe"] == "rot"


def test_api_status_und_neustart(show, pfade, befehl):
    befehl.ausfuehren("Group PARs Color Rot")
    befehl.ausfuehren("Store Preset 4.2 Rot")
    client = TestClient(erstelle_app(show))
    eintrag = client.get("/api/pult").json()["status"]["presets"][0]
    assert eintrag["nr"] == 2 and eintrag["kennung"] == "4.2" and eintrag["name"] == "Rot"
    assert [(p["art"], p["nr"]) for p in Show(pfade).pult.presets] == [("farbe", 2)]
    befehl.ausfuehren("Clear")
    client.post("/api/aktion/auswahl", json={"gruppe": "PARs"})
    assert client.post("/api/presets/0/anwenden").status_code == 200
    assert show.pult.programmer.werte["par-2"]["presets"] == {"farbe": 2}


def test_alte_presets_datei_wird_nummeriert(ordner, pfade, katalog):
    pfade.executoren.parent.mkdir(parents=True, exist_ok=True)
    (pfade.executoren.parent / "presets.json").write_text(json.dumps({"presets": [
        {"name": "Blau", "art": "farbe", "werte": {"par-1": {"farbe": "blau"}}},
        {"name": "Hell", "art": "dimmer", "werte": {"par-1": {"helligkeit": 1.0}}}]}), encoding="utf-8")
    s = Show(pfade)
    assert [(p["name"], p["nr"]) for p in s.pult.presets] == [("Blau", 1), ("Hell", 1)]


def test_cue_mit_kaputtem_verweis_wird_abgelehnt(show):
    from lichtsteuerung.szenen import pruefe_werte
    assert pruefe_werte([{"geraet": "par-1", "presets": {"farbe": 0}}])
    assert pruefe_werte([{"geraet": "par-1", "presets": {"nebel": 1}}])
    assert not pruefe_werte([{"geraet": "par-1", "farbe": "rot", "presets": {"farbe": 2}}])
