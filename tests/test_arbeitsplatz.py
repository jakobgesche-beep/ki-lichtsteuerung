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
    {"fenster": [{"typ": "drei_d", "x": 0, "y": 0, "w": 2, "h": 2, "einst": {"k": [[[[1]]]]}}]},       # zu tief
    {"fenster": [{"typ": "drei_d", "x": 0, "y": 0, "w": 2, "h": 2, "einst": {"k": [1] * 13}}]},        # zu lang
    {"fenster": [{"typ": "drei_d", "x": 0, "y": 0, "w": 2, "h": 2, "einst": {"k": float("nan")}}]},
    {"fenster": [{"typ": "drei_d", "x": 0, "y": 0, "w": 2, "h": 2,
                  "einst": {f"k{i}": ["x" * 40] * 12 for i in range(5)}}]},                          # zu viel
])
def test_kaputte_ansicht_wird_abgelehnt(kaputt):
    assert ansicht.pruefe(kaputt)


def test_3d_fenster_merkt_kamera_und_schalter():
    kamera = {"pos": [0.2, 3.6, -6.8], "ziel": [0, 3.4, -2]}
    gut = {"fenster": [{"typ": "drei_d", "x": 0, "y": 0, "w": 12, "h": 6, "einst": {
        "quelle": "auto", "dunst": 0.35, "sperrzone": True, "glanz": False, "kamera": kamera, "kameras": [kamera] * 6}}]}
    assert ansicht.pruefe(gut) == []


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


# --- Phaser-Editor ------------------------------------------------------------------------------------------

def test_vorschau_zeigt_eine_runde_je_geraet_ohne_das_licht_zu_aendern(client, show):
    aktion(client, "auswahl", gruppe="Koepfe")
    aktion(client, "effekt", effekt={"art": "kreis", "groesse": 0.5})
    show.baue_bild(0.5)
    winkel_vorher = dict(show.pult.effekte.winkel)
    vorschau = client.get("/api/phaser/vorschau/0").json()
    assert vorschau["punkte"] == 48
    assert [g["id"] for g in vorschau["geraete"]] == ["kopf-1", "kopf-2"]
    for g in vorschau["geraete"]:
        pans = {p[0] for p in g["kurve"]}
        assert len(pans) > 10                                  # der Kreis bewegt Pan
    assert show.pult.effekte.winkel == winkel_vorher
    assert client.get("/api/phaser/vorschau/3").status_code == 400


def test_vorschau_zeigt_die_phase_eines_chases(client):
    aktion(client, "auswahl", gruppe="PARs")
    aktion(client, "effekt", effekt={"art": "dimmer_chase"})
    vorschau = client.get("/api/phaser/vorschau/0").json()
    assert [g["phase"] for g in vorschau["geraete"]] == [0.0, 90.0, 180.0, 270.0]
    hell = [[p[2] for p in g["kurve"]] for g in vorschau["geraete"]]
    assert all(max(h) > 0.9 and min(h) < 0.05 for h in hell)
    assert hell[0].index(max(hell[0])) != hell[1].index(max(hell[1]))   # versetzt, nicht alle gleich


def test_schritte_machen_aus_einer_form_einen_phaser(client):
    aktion(client, "auswahl", gruppe="Koepfe")
    aktion(client, "effekt", effekt={"art": "kreis", "beats": 8})
    effekt = aktion(client, "effekt_aendern", nummer=0, felder={"schritte": [{"pan": -10, "tilt": 0}, {"pan": 10, "tilt": 0}]})["effekt"]
    assert "art" not in effekt and effekt["beats"] == 8 and len(effekt["schritte"]) == 2


def test_schritte_am_verweis_packen_den_pool_phaser_aus(client):
    aktion(client, "pool", art="phaser", aktion="speichern", nr=3, name="Hin und her",
           inhalt={"schritte": [{"pan": -20}, {"pan": 20}], "beats": 2})
    aktion(client, "auswahl", gruppe="Koepfe")
    aktion(client, "pool", art="phaser", aktion="abrufen", nr=3)
    effekt = aktion(client, "effekt_aendern", nummer=0, felder={"schritte": [{"pan": -30}, {"pan": 30}]})["effekt"]
    assert "phaser" not in effekt and effekt["beats"] == 2 and effekt["schritte"][1] == {"pan": 30}


def test_store_phaser_nimmt_den_gewaehlten_effekt(client):
    aktion(client, "auswahl", gruppe="PARs")
    aktion(client, "effekt", effekt={"art": "dimmer_chase"})
    aktion(client, "auswahl", gruppe="Koepfe")
    aktion(client, "effekt", effekt={"art": "kreis"})
    eintrag = aktion(client, "pool", art="phaser", aktion="speichern", nr=7, effekt=0)["eintrag"]
    assert eintrag["art"] == "dimmer_chase"
    antwort = client.post("/api/aktion/pool", json={"art": "phaser", "aktion": "speichern", "nr": 8, "effekt": 5})
    assert antwort.status_code == 400


# --- Encoder und Assign ----------------------------------------------------------------------------------

def test_zoom_encoder_nur_fuer_geraete_mit_zoom(client, show):
    spot = show.patch.geraete[-1]["id"]
    aktion(client, "auswahl", geraete=["par-1", spot])
    aktion(client, "encoder", attribut="zoom", delta=0.3)
    werte = show.pult.programmer.werte
    assert werte[spot]["zoom"] == pytest.approx(0.3) and "zoom" not in werte.get("par-1", {})
    aktion(client, "encoder", attribut="zoom", delta=5)
    assert werte[spot]["zoom"] == 1.0
    aktion(client, "auswahl", geraete=["par-1"])
    antwort = client.post("/api/aktion/encoder", json={"attribut": "iris", "delta": 0.1})
    assert antwort.status_code == 400 and "Iris" in antwort.json()["fehler"]


def test_assign_legt_den_speed_master_auf_den_fader(client, show):
    status = client.post("/api/executor/4/belegen", json={"art": "tempo", "speed": 3}).json()
    assert status["executoren"][3]["art"] == "tempo" and status["executoren"][3]["speed"] == 3
    status = client.post("/api/executor/5/belegen", json={"art": "tempo"}).json()
    assert status["executoren"][4]["speed"] == 1
