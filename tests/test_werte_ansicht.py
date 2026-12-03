"""Werte-Ansicht: Woher kommt welcher Wert? (Programmer, Fader, Automatik, Master, Not-Tasten)"""
import pytest
from fastapi.testclient import TestClient

from lichtsteuerung.herkunft import ANSEHEN_S, ansicht
from lichtsteuerung.patch import Patch
from lichtsteuerung.server import erstelle_app
from lichtsteuerung.show import Show


@pytest.fixture
def show(pfade, katalog):
    patch = Patch(pfade.fixtures, katalog)
    patch.hinzufuegen("test/par", "6", 2, "PAR 1-2", gruppen=["Farb-PARs"])
    patch.speichern()
    s = Show(pfade)
    s.automatik_an = False
    s.profil = {**s.profil, "max_helligkeit": 1.0}
    return s


def werte(show, jetzt):
    """Wie die Ansicht: fragen (schaltet das Mitschreiben an), ein Bild bauen, wieder fragen."""
    with show.sperre:
        ansicht(show, jetzt)
    show.baue_bild(jetzt)
    with show.sperre:
        return {g["id"]: g for g in ansicht(show, jetzt)["geraete"]}


def test_programmer_und_fader_als_quelle(show):
    pult = show.pult
    pult.waehlen(["par-1"])
    pult.programmer.setzen(["par-1"], {"helligkeit": 1.0, "farbe": "rot"})
    pult.speichern({"fader": 2}, name="Rot", zeit_s=0)   # Clear nach Store
    pult.go(2, 0.0)
    g = werte(show, 1.0)
    assert g["par-1"]["quelle"] == {"helligkeit": "Fader 2 · Sequenz 1", "farbe": "Fader 2 · Sequenz 1"}
    assert g["par-1"]["helligkeit"] == 1.0 and g["par-1"]["farbname"] == "rot"
    assert g["par-2"]["quelle"] == {}
    # Programmer nur mit Farbe darüber: Helligkeit bleibt vom Fader, Farbe kommt vom Programmer
    pult.waehlen(["par-1"])
    pult.programmer.setzen(["par-1"], {"farbe": "blau"})
    g = werte(show, 2.0)
    assert g["par-1"]["quelle"] == {"helligkeit": "Fader 2 · Sequenz 1", "farbe": "Programmer"}
    assert g["par-1"]["programmer"] and g["par-1"]["gewaehlt"] and g["par-1"]["farbname"] == "blau"


def test_master_dimmen_und_not_tasten(show):
    pult = show.pult
    pult.programmer.setzen(["par-1", "par-2"], {"helligkeit": 1.0})
    pult.grand = 0.5
    g = werte(show, 1.0)
    assert g["par-1"]["quelle"]["helligkeit"] == "Programmer" and g["par-1"]["gedimmt"] == ["Grand 50 %"]
    assert g["par-1"]["helligkeit"] == 0.5
    show.overrides.setzen("blackout", True)
    g = werte(show, 2.0)
    assert g["par-1"]["quelle"]["helligkeit"] == "Not-Taste Blackout" and g["par-1"]["helligkeit"] == 0.0
    with show.sperre:
        hinweise = ansicht(show, 2.0)["hinweise"]
    assert any("Blackout" in h for h in hinweise) and any("Grand" in h for h in hinweise)


def test_automatik_ganz_unten_und_ihr_fader_dimmt(show):
    show.pult.automatik_executor().fader = 0.4
    g = werte(show, 1.0)
    quellen = [q for x in g.values() for q in x["quelle"].values()]
    assert quellen and set(quellen) == {"Automatik"}
    assert all(x["gedimmt"] == ["Automatik-Fader 40 %"] for x in g.values() if x["quelle"])


def test_schreibt_nur_mit_wenn_jemand_hinschaut(show):
    show.baue_bild(1.0)
    assert not show.pult.herkunft.aktiv
    werte(show, 2.0)
    assert show.pult.herkunft.aktiv
    show.baue_bild(2.0 + ANSEHEN_S + 0.1)
    assert not show.pult.herkunft.aktiv


def test_ueber_den_server(show):
    with TestClient(erstelle_app(show)) as client:
        antwort = client.get("/api/werte").json()
    assert {g["id"] for g in antwort["geraete"]} == {"par-1", "par-2"}
    assert {"helligkeit", "farbe", "pan", "tilt", "quelle", "gedimmt"} <= set(antwort["geraete"][0])
