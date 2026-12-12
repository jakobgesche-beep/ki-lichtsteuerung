"""Befehlszeile wie am Profi-Pult (4.0): Clear in Stufen, Knockout, Solo, Release, Speed, Pool-Befehle, Oops-Liste."""
import pytest
from fastapi.testclient import TestClient

from lichtsteuerung.befehle import BefehlsFehler, Befehlszeile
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


def test_clear_selection_und_knockout(show, befehl):
    pult = show.pult
    befehl.ausfuehren("Group PARs At 50")
    assert befehl.ausfuehren("ClearSelection") == "Auswahl weg (Programmer bleibt)"
    assert not pult.auswahl and len(pult.programmer.werte) == 4
    befehl.ausfuehren("Fixture 1 + 2")
    assert befehl.ausfuehren("Knockout") == "2 Geräte aus dem Programmer genommen"
    assert set(pult.programmer.werte) == {"par-3", "par-4"} and not pult.auswahl
    pult.rueckgaengig()
    assert len(pult.programmer.werte) == 4 and len(pult.auswahl) == 2
    with pytest.raises(BefehlsFehler, match="Zuerst die Geräte"):
        befehl.ausfuehren("ClearSelection Knockout")


def test_knockout_nimmt_geraete_auch_aus_dem_phaser(show, befehl):
    pult = show.pult
    befehl.ausfuehren("Group PARs")
    pult.programmer.effekt_dazu({"art": "dimmer_chase", "ziel": {"gruppe": "PARs"}})
    befehl.ausfuehren("Fixture 1")
    befehl.ausfuehren("Knockout")
    assert pult.programmer.effekte[0]["ziel"] == {"geraete": ["par-2", "par-3", "par-4"]}
    befehl.ausfuehren("Fixture 2 Thru 4 Knockout")
    assert pult.programmer.effekte == []


def test_solo_macht_alle_anderen_dunkel(show, befehl):
    pult = show.pult
    befehl.ausfuehren("Group PARs At 80")
    befehl.ausfuehren("Fixture 2")
    assert befehl.ausfuehren("Solo").startswith("Solo an")
    bild = pult.anwenden({}, 0.0, 120.0)
    assert bild["par-2"].helligkeit == 0.8 and bild["par-1"].helligkeit == 0 and bild["par-4"].helligkeit == 0
    assert pult.status()["solo"] is True
    befehl.ausfuehren("Solo")
    assert pult.anwenden({}, 0.1, 120.0)["par-1"].helligkeit == 0.8


def test_release_ist_off(show, befehl):
    befehl.ausfuehren("Group PARs At 100")
    befehl.ausfuehren("Store Exec 2")
    befehl.ausfuehren("Go Exec 2")
    assert show.pult.executor(2).index == 0
    assert befehl.ausfuehren("Release Exec 2") == "Fader 2 aus"
    assert show.pult.executor(2).index == -1


def test_speed_master_per_befehl(show, befehl):
    assert befehl.ausfuehren("Speed 2 At 128") == "Speed 2: 128 BPM"
    info = show.pult.speed_info()[1]
    assert info["bpm"] == 128 and info["quelle"] == "fest"
    assert befehl.ausfuehren("Speed 2 Off") == "Speed 2 angehalten"
    assert show.pult.speed_info()[1]["stopp"] is True
    assert befehl.ausfuehren("Speed 2 Musik") == "Speed 2 folgt der Musik"
    assert show.pult.speed_info()[1]["quelle"] == "musik"
    with pytest.raises(BefehlsFehler, match="1 bis 5"):
        befehl.ausfuehren("Speed 9 At 120")
    with pytest.raises(BefehlsFehler):
        befehl.ausfuehren("Speed 1 At 9000")


def test_pool_befehle_fuer_alle_pools(show, befehl):
    pult = show.pult
    pult.pools.speichern("macro", 2, {"zeilen": [{"befehl": "Clear"}]}, "Leer")
    assert befehl.ausfuehren("Label Macro 2 Aufräumen") == "Macro 2 heißt jetzt Aufräumen"
    assert befehl.ausfuehren("Copy Macro 2 At 5") == "Macro 2 kopiert nach Macro 5"
    assert befehl.ausfuehren("Move Macro 5 At Macro 7") == "Macro 5 ist jetzt Macro 7"
    assert [e["nr"] for e in pult.pools.liste("macro")] == [2, 7]
    assert befehl.ausfuehren("Delete Macro 2") == "Macro 2 gelöscht"
    with pytest.raises(BefehlsFehler, match="gibt es nicht"):
        befehl.ausfuehren("Delete Macro 2")
    befehl.ausfuehren("Store Timecode 1 Intro")
    assert befehl.ausfuehren("Delete Timecode 1") == "Timecode 1 gelöscht"
    befehl.ausfuehren("Fixture 1")
    befehl.ausfuehren("Store World 3")
    assert befehl.ausfuehren("Label World 3 Vorne") == "World 3 heißt jetzt Vorne"
    with pytest.raises(BefehlsFehler, match="Bildschirm"):
        befehl.ausfuehren("Store View 4")
    with pytest.raises(BefehlsFehler, match="Bildschirm"):
        befehl.ausfuehren("View 1")


def test_oops_liste_zeigt_die_befehle_und_nimmt_mehrere_zurueck(show, befehl):
    pult = show.pult
    befehl.ausfuehren("Group PARs At 100")
    befehl.ausfuehren("Store Exec 1")
    befehl.ausfuehren("Fixture 1 At 30")
    liste = pult.status()["oops_liste"]
    assert liste[0] == "Fixture 1 At 30" and liste[1] == "Store Exec 1"
    pult.programmer.setzen(["par-2"], {"helligkeit": 0.1})        # ohne Befehlszeile: Text aus dem Stand
    pult.merke_programmer()
    assert pult.oops_liste()[0] == "Programmer"
    assert pult.rueckgaengig_bis(3) == "Rückgängig: 3 Schritte"
    assert pult.executor(1).sequenz is None                         # Store Exec 1 ist zurückgenommen
    with pytest.raises(ValueError, match="So viele"):
        pult.rueckgaengig_bis(99)


def test_clear_und_oops_ueber_die_api(show):
    client = TestClient(erstelle_app(show))
    show.pult.waehlen(["par-1"])
    show.pult.programmer.setzen(["par-1"], {"helligkeit": 0.5})
    assert client.post("/api/aktion/leeren", json={}).json()["stufe"] == "auswahl"
    assert client.post("/api/aktion/leeren", json={}).json()["stufe"] == "alles"
    assert client.post("/api/aktion/leeren", json={}).json()["stufe"] == ""
    antwort = client.post("/api/aktion/oops", json={"schritte": 2}).json()
    assert antwort["text"] == "Rückgängig: 2 Schritte" and antwort["status"]["auswahl"] == ["par-1"]
