"""Auswahl wie am Profi-Pult: Reihenfolge zählt, Fächer („At 0 Thru 100“), Next/Prev/All, MAtricks wirken auf
Werte, Attribute in der Befehlszeile (Pan At -90 Thru 90), Align am Encoder."""
import json

import pytest
from fastapi.testclient import TestClient

from lichtsteuerung import matricks as mx
from lichtsteuerung.befehle import BefehlsFehler, Befehlszeile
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
    patch.hinzufuegen("test/par", "6", 4, "PAR 1-4", gruppen=["PARs"])       # Geräte 1–4
    patch.hinzufuegen("test/kopf", "7", 2, "Kopf 1-2", gruppen=["Koepfe"])   # Geräte 5–6
    patch.hinzufuegen("test/spot", "11", 1, "Spot", gruppen=["Spots"])       # Gerät 7
    patch.speichern()
    buehne = Buehne(pfade.stage)
    for geraet, x in (("kopf-1", -1.4), ("kopf-2", 1.4), (patch.geraete[-1]["id"], 0.0)):
        buehne.setze_geraet(geraet, {"ort": "traverse", "x": x, "y": 2, "z": 3.9, "montage": "haengend",
                                     "drehung_grad": 180})
    buehne.speichern()
    s = Show(pfade)
    s.automatik_an = False
    return s


@pytest.fixture
def befehl(show):
    return Befehlszeile(show)


def hell(show, *ids):
    return [show.pult.programmer.werte.get(g, {}).get("helligkeit") for g in ids]


# --- Fächer ------------------------------------------------------------------------------------------------

def test_faecher_ueber_mehrere_punkte():
    assert [mx.faecher([0, 100], s) for s in (0, 0.5, 1)] == [0, 50, 100]
    assert [mx.faecher([0, 100, 0], s) for s in (0, 0.25, 0.5, 0.75, 1)] == [0, 50, 100, 50, 0]
    assert mx.faecher([30], 0.7) == 30 and mx.faecher([0, 1], None) is None


def test_at_thru_folgt_der_wahl_reihenfolge(show, befehl):
    befehl.ausfuehren("Fixture 3 + 1 + 2 At 0 Thru 100")
    assert hell(show, "par-3", "par-1", "par-2") == [0.0, 0.5, 1.0]


def test_at_thru_thru_und_wings(show, befehl):
    befehl.ausfuehren("Fixture 1 Thru 4 At 0 Thru 100 Thru 0")
    assert hell(show, "par-1", "par-2", "par-3", "par-4") == pytest.approx([0.0, 0.6667, 0.6667, 0.0], abs=1e-3)
    show.pult.matricks_setzen({"wings": 2})
    befehl.ausfuehren("At 0 Thru 100")
    assert hell(show, "par-1", "par-2", "par-3", "par-4") == [0.0, 1.0, 1.0, 0.0]


# --- Next / Prev / All ----------------------------------------------------------------------------------------

def test_next_prev_all(show, befehl):
    befehl.ausfuehren("Group PARs At 20")
    assert "Gerät 1" in befehl.ausfuehren("Next")
    befehl.ausfuehren("At 80")
    assert hell(show, "par-1", "par-2") == [0.8, 0.2]
    befehl.ausfuehren("Next")
    befehl.ausfuehren("At 60")
    assert hell(show, "par-1", "par-2", "par-3") == [0.8, 0.6, 0.2]
    assert "Gerät 1" in befehl.ausfuehren("Prev")
    assert befehl.ausfuehren("All") == "Alle 4 Geräte"
    befehl.ausfuehren("At 10")
    assert hell(show, "par-1", "par-2", "par-3", "par-4") == [0.1, 0.1, 0.1, 0.1]
    assert show.pult.matricks == {}


def test_next_endet_mit_neuer_auswahl_und_clear(show, befehl):
    befehl.ausfuehren("Group PARs")
    befehl.ausfuehren("Next")
    befehl.ausfuehren("Group Koepfe")
    assert show.pult.matricks == {} and show.pult.ziel_geraete() == ["kopf-1", "kopf-2"]
    befehl.ausfuehren("Next")
    show.pult.clear()
    assert show.pult.matricks == {}


def test_eigenes_interleave_bleibt_bei_all(show, befehl):
    befehl.ausfuehren("Group PARs")
    show.pult.matricks_setzen({"interleave": 2, "teil": 1})
    befehl.ausfuehren("At 50")
    assert hell(show, "par-1", "par-2", "par-3", "par-4") == [0.5, None, 0.5, None]
    befehl.ausfuehren("All")
    assert show.pult.matricks == {"interleave": 2}


# --- Attribute in der Befehlszeile --------------------------------------------------------------------------

def test_pan_faecher_nur_ueber_die_koepfe(show, befehl):
    befehl.ausfuehren("Fixture 1 + 5 + 6")              # ein PAR und zwei Köpfe
    antwort = befehl.ausfuehren("Pan At -90 Thru 90")
    assert antwort == "Pan -90° bis 90° (2 Geräte)"
    werte = show.pult.programmer.werte
    assert werte["kopf-1"]["pan"] == -90 and werte["kopf-2"]["pan"] == 90
    assert "tilt" in werte["kopf-1"] and "par-1" not in werte


def test_zoom_und_dimmer_woerter(show, befehl):
    spot = show.patch.geraete[-1]["id"]
    befehl.ausfuehren("Fixture 7 Zoom At 40 Dimmer At Full")
    assert show.pult.programmer.werte[spot] == {"zoom": 0.4, "helligkeit": 1.0}
    befehl.ausfuehren("Fixture 1")
    with pytest.raises(BefehlsFehler, match="kein Gerät Zoom"):
        befehl.ausfuehren("Zoom At 50")
    with pytest.raises(BefehlsFehler, match="Tilt: Werte von -135 bis 135"):
        befehl.ausfuehren("Fixture 5 Tilt At 200")


def test_gruppe_alle_bleibt_ein_name(show, befehl):
    show.patch.eigene_gruppe_speichern("Alle PARs", ["par-1", "par-2"])
    assert befehl.ausfuehren("Gruppe Alle PARs") == "Gruppe Alle PARs gewählt"


# --- Encoder: Next und Align -----------------------------------------------------------------------------------

def test_encoder_wirkt_nur_auf_wer_dran_ist(show):
    client = TestClient(erstelle_app(show))
    client.post("/api/aktion/auswahl", json={"gruppe": "PARs"})
    client.post("/api/aktion/matricks", json={"weiter": 1})
    client.post("/api/aktion/matricks", json={"weiter": 1})
    assert client.post("/api/aktion/encoder", json={"attribut": "helligkeit", "delta": 0.5}).status_code == 200
    assert hell(show, "par-1", "par-2", "par-3") == [None, 0.5, None]
    assert client.post("/api/aktion/matricks", json={"alle": True}).json()["matricks"] == {}


def test_align_macht_aus_dem_dreh_einen_faecher(show):
    client = TestClient(erstelle_app(show))
    client.post("/api/aktion/auswahl", json={"gruppe": "PARs"})
    client.post("/api/aktion/werte", json={"werte": {"helligkeit": 0}})
    assert client.post("/api/aktion/align", json={"art": "<"}).json()["align"] == "<"
    client.post("/api/aktion/encoder", json={"attribut": "helligkeit", "delta": 0.9})
    assert hell(show, "par-1", "par-2", "par-3", "par-4") == pytest.approx([0.0, 0.3, 0.6, 0.9])
    client.post("/api/aktion/align", json={"art": "><"})
    client.post("/api/aktion/werte", json={"werte": {"helligkeit": 0}})
    client.post("/api/aktion/encoder", json={"attribut": "helligkeit", "delta": 0.6})
    assert hell(show, "par-1", "par-2", "par-3", "par-4") == pytest.approx([0.0, 0.4, 0.4, 0.0])
    assert client.get("/api/pult").json()["status"]["align"] == "><"
    assert client.post("/api/aktion/align", json={"art": "x"}).status_code == 400
