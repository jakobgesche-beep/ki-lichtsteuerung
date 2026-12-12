"""Setup → Bühne: echte Maße eintragen (Bühne, Publikum = Sperrzone, Traverse, Halle) und in stage.json speichern."""
import copy

import pytest
from fastapi.testclient import TestClient

from lichtsteuerung import daten
from lichtsteuerung.buehne import Buehne
from lichtsteuerung.server import erstelle_app
from lichtsteuerung.show import Show


@pytest.fixture
def show(tmp_path):
    daten.einrichten(tmp_path / "d")
    s = Show(daten.Pfade(tmp_path / "d", daten.PROJEKT / "catalog"))
    s.automatik_an = False
    return s


def _gemessen(masse):
    neu = copy.deepcopy({k: masse[k] for k in ("buehne", "publikum", "traverse")})
    neu["buehne"].update(breite_m=10.0, tiefe_m=6.0, hoehe_kante_m=1.0)
    neu["publikum"].update(x_von_m=-7.0, x_bis_m=6.0, y_von_m=-18.0, y_bis_m=-1.5, kopfhoehe_m=2.1)
    neu["traverse"].update(x_von_m=-3.0, x_bis_m=3.0, y_m=1.0, hoehe_m=5.0)
    neu["raum"] = None
    return neu


def test_masse_lesen_und_speichern(show):
    with TestClient(erstelle_app(show)) as client:
        masse = client.get("/api/buehne/masse").json()
        assert masse["platzhalter"] is True and masse["raum_eigen"] is False
        assert masse["raum"] == masse["raum_auto"]
        rest = daten.lese_json(show.pfade.stage)["traverse"].get("max_geraete")
        antwort = client.post("/api/buehne/masse", json=_gemessen(masse))
        assert antwort.status_code == 200, antwort.text
        neu = antwort.json()
        assert neu["platzhalter"] is False
        assert neu["buehne"]["breite_m"] == 10.0 and neu["publikum"]["y_von_m"] == -18.0
        assert neu["traverse"]["hoehe_m"] == 5.0
        # Halle passt sich von selbst an (Decke über der höheren Traverse, Wand hinter dem längeren Publikum)
        assert neu["raum"]["hoehe_m"] == 7.5 and neu["raum"]["vorne_m"] == -21.0
        gespeichert = daten.lese_json(show.pfade.stage)
        assert gespeichert["platzhalter"] is False and "PLATZHALTER" not in gespeichert.get("_hinweis", "")
        assert gespeichert["traverse"].get("max_geraete") == rest                       # der Rest bleibt
        assert "raum" not in gespeichert
        # Die 3D-Vorschau und die Bewegungen rechnen sofort mit den neuen Maßen
        aufbau = client.get("/api/buehne").json()
        assert aufbau["buehne"]["breite_m"] == 10.0 and aufbau["raum"]["hoehe_m"] == 7.5
        assert show.buehne.publikum["kopfhoehe_m"] == 2.1


def test_eigene_halle(show):
    with TestClient(erstelle_app(show)) as client:
        neu = _gemessen(client.get("/api/buehne/masse").json())
        neu["raum"] = {"breite_m": 30.0, "hoehe_m": 9.0, "hinten_m": 8.0, "vorne_m": -25.0}
        masse = client.post("/api/buehne/masse", json=neu).json()
        assert masse["raum_eigen"] is True and masse["raum"]["breite_m"] == 30.0
        assert daten.lese_json(show.pfade.stage)["raum"]["vorne_m"] == -25.0
        # Zurück auf automatisch
        neu["raum"] = None
        assert client.post("/api/buehne/masse", json=neu).json()["raum_eigen"] is False


@pytest.mark.parametrize("teil, feld, wert, fehler", [
    ("buehne", "breite_m", 0.2, "Bühne"),
    ("buehne", "tiefe_m", "viel", "Bühne"),
    ("publikum", "kopfhoehe_m", 1.2, "Kopfhöhe"),                     # nie tiefer als 1,8 m: Sperrzone bleibt sicher
    ("publikum", "sicherheitsabstand_m", 0.0, "Sicherheitsabstand"),
    ("publikum", "y_bis_m", 2.0, "erste Reihe"),                     # Publikum steht vor der Bühne
    ("publikum", "y_von_m", -1.0, "letzte Reihe"),                   # letzte Reihe weiter weg als die erste
    ("publikum", "x_bis_m", -9.0, "Publikum"),
    ("traverse", "hoehe_m", 40.0, "Traverse"),
    ("traverse", "x_von_m", 4.0, "Traverse"),
])
def test_unsinnige_masse_werden_abgelehnt(show, teil, feld, wert, fehler):
    with TestClient(erstelle_app(show)) as client:
        vorher = daten.lese_json(show.pfade.stage)
        neu = _gemessen(client.get("/api/buehne/masse").json())
        neu[teil][feld] = wert
        antwort = client.post("/api/buehne/masse", json=neu)
        assert antwort.status_code == 400
        assert fehler in antwort.json()["fehler"]
        assert daten.lese_json(show.pfade.stage) == vorher                # nichts halb gespeichert
        assert show.buehne.publikum == vorher["publikum"]


@pytest.mark.parametrize("raum, fehler", [
    ({"breite_m": 8.0, "hoehe_m": 9.0, "hinten_m": 8.0, "vorne_m": -25.0}, "Breite"),    # Publikum ist breiter
    ({"breite_m": 30.0, "hoehe_m": 4.0, "hinten_m": 8.0, "vorne_m": -25.0}, "Decke"),     # Traverse hängt höher
    ({"breite_m": 30.0, "hoehe_m": 9.0, "hinten_m": 3.0, "vorne_m": -25.0}, "Rückwand"),
    ({"breite_m": 30.0, "hoehe_m": 9.0, "hinten_m": 8.0, "vorne_m": -10.0}, "hintere Wand"),
    ({"breite_m": 30.0, "hoehe_m": 9.0}, "Halle"),
])
def test_halle_muss_alles_umschliessen(show, raum, fehler):
    with TestClient(erstelle_app(show)) as client:
        neu = _gemessen(client.get("/api/buehne/masse").json())
        neu["raum"] = raum
        antwort = client.post("/api/buehne/masse", json=neu)
        assert antwort.status_code == 400 and fehler in antwort.json()["fehler"]


def test_fehlende_teile(tmp_path):
    pfad = tmp_path / "stage.json"
    daten.schreibe_json(pfad, {"buehne": {"breite_m": 8, "tiefe_m": 5, "hoehe_kante_m": 0.8},
                               "publikum": {"x_von_m": -8, "x_bis_m": 8, "y_von_m": -14, "y_bis_m": -2,
                                            "kopfhoehe_m": 2.0, "sicherheitsabstand_m": 0.5},
                               "traverse": {"x_von_m": -1.5, "x_bis_m": 1.5, "y_m": 2, "hoehe_m": 3.9}})
    b = Buehne(pfad)
    with pytest.raises(ValueError, match="Publikum"):
        b.masse_setzen({"buehne": {"breite_m": 8, "tiefe_m": 5, "hoehe_kante_m": 0.8}})
    with pytest.raises(ValueError):
        b.masse_setzen("quatsch")
