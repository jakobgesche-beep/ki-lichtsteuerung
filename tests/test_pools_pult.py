"""Pools, Speed-Master und MAtricks am Pult – über dieselben Aktionen wie am iPad (/api/aktion)."""
import pytest
from fastapi.testclient import TestClient

from lichtsteuerung.buehne import Buehne
from lichtsteuerung.patch import Patch
from lichtsteuerung.server import erstelle_app
from lichtsteuerung.show import Show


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
    s.profil = {**s.profil, "max_helligkeit": 1.0}
    return s


@pytest.fixture
def client(show):
    return TestClient(erstelle_app(show))


def aktion(client, was, **daten):
    antwort = client.post(f"/api/aktion/{was}", json=daten)
    assert antwort.status_code == 200, antwort.json()
    return antwort.json()


def test_store_phaser_und_abrufen_wie_am_pult(client, show):
    aktion(client, "auswahl", gruppe="PARs")
    aktion(client, "effekt", effekt={"art": "dimmer_chase", "beats": 2})
    eintrag = aktion(client, "pool", art="phaser", aktion="speichern", nr=4, name="Schnelle Jagd")["eintrag"]
    assert eintrag == {"nr": 4, "name": "Schnelle Jagd", "art": "dimmer_chase", "beats": 2}
    aktion(client, "leeren", alles=True)
    aktion(client, "auswahl", geraete=["par-2", "par-1"])
    status = aktion(client, "pool", art="phaser", aktion="abrufen", nr=4)["status"]
    assert status["programmer"]["effekte"] == [{"phaser": "4", "ziel": {"geraete": ["par-2", "par-1"]}}]
    # Update am Pool: der Effekt im Programmer läuft gleich anders (Verweis)
    aktion(client, "pool", art="phaser", aktion="speichern", nr=4, inhalt={"art": "regenbogen"})
    show.baue_bild(1.0)
    assert show.letzter_zustand["par-1"].farbe != show.letzter_zustand["par-2"].farbe
    assert client.get("/api/pools").json()["pools"]["phaser"][0]["name"] == "Schnelle Jagd"


def test_oops_holt_den_pool_zurueck(client):
    aktion(client, "pool", art="phaser", aktion="speichern", nr=1, inhalt={"art": "kreis"})
    aktion(client, "pool", art="phaser", aktion="loeschen", nr=1)
    assert client.get("/api/pools").json()["pools"]["phaser"] == []
    aktion(client, "oops")
    assert [e["nr"] for e in client.get("/api/pools").json()["pools"]["phaser"]] == [1]


def test_matricks_im_programmer_und_im_pool(client):
    aktion(client, "auswahl", gruppe="PARs")
    status = aktion(client, "matricks", werte={"wings": 2, "blocks": 2})["status"]
    assert status["matricks"] == {"wings": 2, "blocks": 2} and status["matricks_kurz"] == "B2 W2"
    aktion(client, "pool", art="matricks", aktion="speichern", nr=2)
    aktion(client, "leeren")
    aktion(client, "auswahl", gruppe="PARs")
    assert aktion(client, "matricks", leeren=True)["status"]["matricks"] == {}
    assert aktion(client, "pool", art="matricks", aktion="abrufen", nr=2)["status"]["matricks"] == {"wings": 2, "blocks": 2}
    status = aktion(client, "effekt", effekt={"art": "dimmer_chase"})["status"]
    assert status["programmer"]["effekte"][0]["matricks"] == {"wings": 2, "blocks": 2}


def test_matricks_next_geht_durch_die_auswahl(client):
    aktion(client, "auswahl", gruppe="PARs")
    assert aktion(client, "matricks", weiter=1)["status"]["matricks"] == {"interleave": 4, "teil": 1}
    assert aktion(client, "matricks", weiter=1)["status"]["matricks"]["teil"] == 2
    assert aktion(client, "matricks", weiter=-1)["status"]["matricks"]["teil"] == 1


def test_speed_master_tasten(client, show):
    info = aktion(client, "speed", nr=2, bpm=100)["speed"]
    assert info[1]["bpm"] == 100 and info[1]["quelle"] == "fest"
    assert aktion(client, "speed", nr=2, doppelt=True)["speed"][1]["faktor"] == 2.0
    assert aktion(client, "speed", nr=2, halb=True)["speed"][1]["faktor"] == 1.0
    assert aktion(client, "speed", nr=2, stopp=True)["speed"][1]["stopp"] is True
    assert aktion(client, "speed", nr=1, quelle="fest")["speed"][0]["quelle"] == "fest"
    antwort = client.post("/api/aktion/speed", json={"nr": 2, "bpm": 999})
    assert antwort.status_code == 400 and "BPM" in antwort.json()["fehler"]


def test_effekt_encoder_am_laufenden_effekt(client):
    aktion(client, "auswahl", gruppe="Spots")
    aktion(client, "effekt", effekt={"art": "kreis"})
    neu = aktion(client, "effekt_aendern", nummer=0, felder={"groesse": 0.8, "speed": 3, "phase": [0, 180],
                                                            "richtung": "pendel"})["effekt"]
    assert neu["groesse"] == 0.8 and neu["speed"] == 3 and neu["richtung"] == "pendel"
    assert aktion(client, "effekt_aendern", nummer=0, felder={"speed": None})["effekt"].get("speed") is None
    antwort = client.post("/api/aktion/effekt_aendern", json={"nummer": 0, "felder": {"groesse": 5}})
    assert antwort.status_code == 400
    antwort = client.post("/api/aktion/effekt_aendern", json={"nummer": 0, "felder": {"ziel": {}}})
    assert antwort.status_code == 400


def test_phaser_mit_schritten_ueber_die_aktion(client, show):
    aktion(client, "auswahl", gruppe="PARs")
    aktion(client, "effekt", effekt={"schritte": [{"helligkeit": 1}, {"helligkeit": 0}], "uebergang": "sprung",
                                     "phase": [0, 360]})
    show.baue_bild(1.0)
    hell = [show.letzter_zustand[f"par-{n}"].helligkeit for n in range(1, 5)]
    assert sorted(hell) == [0, 0, 1, 1]
    antwort = client.post("/api/aktion/effekt", json={"effekt": {"schritte": [{"blinken": 1}]}})
    assert antwort.status_code == 400
