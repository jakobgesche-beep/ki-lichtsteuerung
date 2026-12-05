"""Neue Oberfläche (frei belegbares Feld): Ansicht im Programm, Views ab Werk, Phaser-Editor-Vorschau,
Schritte am laufenden Effekt, Encoder für Zoom/Fokus/Iris/Frost, Assign auf Speed-Master."""
import json

import pytest
from fastapi.testclient import TestClient

from lichtsteuerung import ansicht
from lichtsteuerung.buehne import Buehne
from lichtsteuerung.patch import Patch
from lichtsteuerung.server import erstelle_app
from lichtsteuerung.show import Show

from test_strahl import TEST_SPOT


@pytest.fixture
def show(ordner, pfade, katalog):
    (ordner / "catalog" / "eigene" / "test" / "spot.json").write_text(
        json.dumps({**TEST_SPOT, "quelle": {"art": "test"}}), encoding="utf-8")
    from lichtsteuerung.katalog import Katalog
    patch = Patch(pfade.fixtures, Katalog(pfade.katalog))
    patch.hinzufuegen("test/par", "6", 4, "PAR 1-4", gruppen=["PARs"])
    patch.hinzufuegen("test/kopf", "7", 2, "Kopf 1-2", gruppen=["Koepfe"])
    patch.hinzufuegen("test/spot", "11", 1, "Spot", gruppen=["Spots"])
    patch.speichern()
    buehne = Buehne(pfade.stage)
    for geraet, x in (("kopf-1", -1.4), ("kopf-2", 1.4), (patch.geraete[-1]["id"], 0.0)):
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


# --- Ansicht und Views -----------------------------------------------------------------------------------

def test_views_ab_werk_sind_gueltig_und_ueberlappen_nicht():
    assert [nr for nr, _, _ in ansicht.STANDARD_VIEWS] == [1, 2, 3, 4, 5]
    for _, name, fenster in ansicht.STANDARD_VIEWS:
        assert ansicht.pruefe({"fenster": fenster}) == [], name
        belegt = set()
        for f in fenster:
            zellen = {(x, y) for x in range(f["x"], f["x"] + f["w"]) for y in range(f["y"], f["y"] + f["h"])}
            assert not zellen & belegt, f"{name}: {f['typ']} überlappt"
            belegt |= zellen


@pytest.mark.parametrize("kaputt", [
    None, {"fenster": "x"}, {"fenster": [{"typ": "drei_d", "x": 20, "y": 0, "w": 6, "h": 2}]},
    {"fenster": [{"typ": "Böse<script>", "x": 0, "y": 0, "w": 2, "h": 2}]},
    {"fenster": [{"typ": "gruppen", "x": 0, "y": 0, "w": 2, "h": 2, "einst": {"a": "x" * 99}}]},
    {"fenster": [{"typ": "gruppen", "x": 0.5, "y": 0, "w": 2, "h": 2}]},
])
def test_kaputte_ansicht_wird_abgelehnt(kaputt):
    assert ansicht.pruefe(kaputt)


def test_erster_start_legt_views_an_und_loeschen_bleibt(client, show, pfade):
    views = client.get("/api/pools").json()["pools"]["view"]
    assert [v["name"] for v in views] == ["Programmieren", "Phaser", "Fahren", "3D", "Show"]
    aktion(client, "pool", art="view", aktion="loeschen", nr=5)
    neu = Show(pfade)                       # Neustart: die gelöschte View kommt nicht wieder
    assert [v["nr"] for v in neu.pult.pools.liste("view")] == [1, 2, 3, 4]


def test_ansicht_bleibt_nach_dem_neustart(client, pfade):
    assert client.get("/api/ansicht").json() == {"ansicht": None}
    fenster = [{"id": "a1", "typ": "drei_d", "x": 0, "y": 0, "w": 12, "h": 6, "einst": {"quelle": "live"}},
               {"id": "a2", "typ": "executor", "x": 0, "y": 9, "w": 24, "h": 3, "einst": {}}]
    antwort = client.post("/api/ansicht", json={"fenster": fenster, "nr": 2})
    assert antwort.status_code == 200
    assert Show(pfade).pult.ansicht == {"fenster": fenster, "nr": 2}
    assert client.post("/api/ansicht", json={"fenster": [{"typ": "x", "x": 30, "y": 0, "w": 1, "h": 1}]}).status_code == 400


def test_store_view_mit_inhalt(client):
    fenster = [{"id": "b1", "typ": "speed", "x": 0, "y": 0, "w": 10, "h": 3, "einst": {}}]
    eintrag = aktion(client, "pool", art="view", aktion="speichern", nr=9, name="Meins", inhalt={"fenster": fenster})["eintrag"]
    assert eintrag == {"nr": 9, "name": "Meins", "fenster": fenster}
    antwort = client.post("/api/aktion/pool", json={"art": "view", "aktion": "speichern", "nr": 10,
                                                    "inhalt": {"fenster": [{"typ": "speed", "x": 0, "y": 0, "w": 99, "h": 3}]}})
    assert antwort.status_code == 400

