"""Worlds und Filter wie am Profi-Pult: Eine World legt fest, welche Geräte man wählen kann. Ein Filter legt fest,
welche Features Store und Update aus dem Programmer nehmen (zum Beispiel nur Position)."""
import pytest
from fastapi.testclient import TestClient

from lichtsteuerung.befehle import BefehlsFehler, Befehlszeile
from lichtsteuerung.buehne import Buehne
from lichtsteuerung.patch import Patch
from lichtsteuerung.server import erstelle_app
from lichtsteuerung.show import Show


@pytest.fixture
def show(ordner, pfade, katalog):
    from lichtsteuerung.katalog import Katalog
    patch = Patch(pfade.fixtures, Katalog(pfade.katalog))
    patch.hinzufuegen("test/par", "6", 4, "PAR 1-4", gruppen=["PARs"])
    patch.hinzufuegen("test/kopf", "7", 2, "Kopf 1-2", gruppen=["Koepfe"])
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


# --- World --------------------------------------------------------------------------------------------------

def test_world_begrenzt_die_auswahl(show, befehl):
    befehl.ausfuehren("Fixture 1 + 2")
    assert befehl.ausfuehren("Store World 2 Vorne") == "World 2 „Vorne“ gespeichert (2 Geräte)"
    befehl.ausfuehren("Clear")
    assert befehl.ausfuehren("World 2") == "World 2 „Vorne“: 2 Geräte wählbar"
    befehl.ausfuehren("Group PARs")
    assert show.pult.auswahl == ["par-1", "par-2"]
    befehl.ausfuehren("Fixture 5")
    assert show.pult.auswahl == []
    assert show.pult.status()["world"] == {"nr": 2, "name": "Vorne", "anzahl": 2}
    assert befehl.ausfuehren("World Off") == "World aus: alle Geräte wählbar"
    befehl.ausfuehren("Group PARs")
    assert len(show.pult.auswahl) == 4


def test_world_wirkt_sofort_auf_die_auswahl(show):
    show.pult.waehlen(["par-1", "par-3", "kopf-1"])
    show.pult.pools.speichern("world", 1, {"geraete": ["par-3", "kopf-1"]}, "Mitte")
    show.pult.pool_abrufen("world", 1)
    assert show.pult.auswahl == ["par-3", "kopf-1"]
    show.pult.pool_abrufen("world", 1)                    # nochmal antippen: aus
    assert show.pult.world is None


def test_world_braucht_geraete(show, befehl):
    with pytest.raises(BefehlsFehler, match="Zuerst Geräte"):
        befehl.ausfuehren("Store World 3")
    assert show.pult.pools.lesen("world", 3) is None
    from lichtsteuerung.pult import _ziel_loser_pruefer
    assert _ziel_loser_pruefer("world")({"geraete": []})
    assert not _ziel_loser_pruefer("world")({"geraete": ["par-1"]})


# --- Filter --------------------------------------------------------------------------------------------------

def test_filter_ab_werk(show):
    namen = [e["name"] for e in show.pult.pools.liste("filter")]
    assert "Nur Position" in namen and "Ohne Dimmer" in namen


def test_store_mit_filter_nimmt_nur_position(show, befehl):
    befehl.ausfuehren("Group Koepfe At 100")
    befehl.ausfuehren("Pan At 30")
    befehl.ausfuehren("Color Rot")
    nr = next(e["nr"] for e in show.pult.pools.liste("filter") if e["name"] == "Nur Position")
    assert befehl.ausfuehren(f"Filter {nr}") == f"Filter {nr} „Nur Position“: Store nimmt nur Position"
    befehl.ausfuehren("Store Exec 1")
    werte = show.pult.executor(1).sequenz["cues"][0]["werte"]
    assert all(set(w) <= {"geraet", "pan", "tilt"} for w in werte) and len(werte) == 2
    befehl.ausfuehren("Filter Off")
    befehl.ausfuehren("Group Koepfe At 100")            # Store hat den Programmer geleert
    befehl.ausfuehren("Store Exec 2")
    assert "helligkeit" in show.pult.executor(2).sequenz["cues"][0]["werte"][0]


def test_filter_bei_update_und_phaser(show, befehl):
    befehl.ausfuehren("Group PARs At 50")
    befehl.ausfuehren("Store Exec 1")
    befehl.ausfuehren("Clear")
    show.pult.go(1, 0.0)
    show.pult.pools.speichern("filter", 9, {"features": ["farbe"]}, "Farbe")
    show.pult.filter_setzen(9)
    befehl.ausfuehren("Group PARs At 100")
    befehl.ausfuehren("Color Blau")
    show.pult.programmer.effekt_dazu({"art": "dimmer_puls", "ziel": {"gruppe": "PARs"}})
    befehl.ausfuehren("Update")
    cue = show.pult.executor(1).sequenz["cues"][0]
    assert all(w["helligkeit"] == 0.5 and w["farbe"] == "blau" for w in cue["werte"])   # Dimmer blieb
    assert not cue.get("effekte")                                                      # Dimmer-Effekt auch


def test_filter_laesst_nichts_durch(show, befehl):
    befehl.ausfuehren("Group PARs At 100")
    show.pult.pools.speichern("filter", 9, {"features": ["gobo"]}, "Gobo")
    show.pult.filter_setzen(9)
    with pytest.raises(ValueError, match="Filter „Gobo“ lässt nichts"):
        befehl.ausfuehren("Store Exec 1")
    with pytest.raises(BefehlsFehler, match="Filter „Gobo“"):
        befehl.ausfuehren("Store Preset 1.1")


def test_store_filter_aus_dem_programmer(show, befehl):
    befehl.ausfuehren("Group Koepfe")
    befehl.ausfuehren("Pan At 10")
    befehl.ausfuehren("Color Rot")
    assert befehl.ausfuehren("Store Filter 12") == "Filter 12 „Filter 12“ gespeichert: Position, Color"
    assert show.pult.pools.lesen("filter", 12)["features"] == ["position", "farbe"]


def test_filter_api_und_status(show):
    client = TestClient(erstelle_app(show))
    show.pult.pools.speichern("filter", 9, {"features": ["position"]}, "Pos")
    assert client.post("/api/aktion/pool", json={"art": "filter", "aktion": "abrufen", "nr": 9}).status_code == 200
    assert client.get("/api/pult").json()["status"]["filter"] == {"nr": 9, "name": "Pos", "features": ["position"]}
    antwort = client.post("/api/aktion/pool", json={"art": "filter", "aktion": "speichern", "nr": 9,
                                                     "inhalt": {"features": ["position", "nebel"]}})
    assert antwort.status_code == 400


def test_pool_befehle_phaser_und_matricks(show, befehl):
    befehl.ausfuehren("Group PARs")
    show.pult.matricks_setzen({"wings": 2})
    assert befehl.ausfuehren("Store MAtricks 3") == "MAtricks 3 „MAtricks 3“ gespeichert"
    show.pult.matricks_setzen({})
    assert befehl.ausfuehren("MAtricks 3") == "MAtricks 3 „MAtricks 3“"
    assert show.pult.matricks == {"wings": 2}
    show.pult.pools.speichern("phaser", 4, {"art": "kreis"}, "Mein Kreis")
    befehl.ausfuehren("Group Koepfe")
    assert befehl.ausfuehren("Phaser 4") == "Phaser 4 „Mein Kreis“"
    assert show.pult.programmer.effekte[-1]["phaser"] == "4"
