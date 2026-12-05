"""Drehregler (Encoder) wie am Pult: relativ, für alle gewählten Geräte, ein Dreh = ein Oops-Schritt."""
import colorsys

import pytest
from fastapi.testclient import TestClient

from lichtsteuerung import aktionen
from lichtsteuerung.buehne import Buehne
from lichtsteuerung.farben import farbe
from lichtsteuerung.patch import Patch
from lichtsteuerung.server import erstelle_app
from lichtsteuerung.show import Show


@pytest.fixture
def show(pfade, katalog):
    patch = Patch(pfade.fixtures, katalog)
    patch.hinzufuegen("test/par", "6", 2, "PAR 1-2", gruppen=["Farb-PARs"])
    patch.hinzufuegen("test/kopf", "7", 1, "Kopf 1", gruppen=["Spots"])
    patch.speichern()
    buehne = Buehne(pfade.stage)
    buehne.setze_geraet("kopf-1", {"ort": "traverse", "x": 0, "y": 2, "z": 3.9, "montage": "haengend", "drehung_grad": 180})
    buehne.speichern()
    s = Show(pfade)
    s.automatik_an = False
    return s


def drehen(show, attribut, delta, fein=False):
    aktionen.encoder(show, {"attribut": attribut, "delta": delta, "fein": fein}, None)


def test_jedes_geraet_relativ_zu_seinem_wert(show):
    p = show.pult
    p.programmer.setzen(["par-1"], {"helligkeit": 0.2})
    p.programmer.setzen(["par-2"], {"helligkeit": 0.6})
    p.waehlen(["par-1", "par-2"])
    drehen(show, "helligkeit", 0.1)
    assert p.programmer.werte["par-1"]["helligkeit"] == pytest.approx(0.3)
    assert p.programmer.werte["par-2"]["helligkeit"] == pytest.approx(0.7)
    drehen(show, "helligkeit", 0.4, fein=True)            # fein: ein Viertel
    assert p.programmer.werte["par-1"]["helligkeit"] == pytest.approx(0.4)
    drehen(show, "helligkeit", 5)                         # bleibt in den Grenzen
    assert p.programmer.werte["par-2"]["helligkeit"] == 1.0


def test_farbton_und_saettigung(show):
    p = show.pult
    p.programmer.setzen(["par-1"], {"farbe": "rot"})
    p.waehlen(["par-1"])
    drehen(show, "farbton", 120)                          # Rot + 120° = Grün
    assert farbe(p.programmer.werte["par-1"]["farbe"]) == pytest.approx((0.0, 1.0, 0.0))
    drehen(show, "saettigung", -0.5)
    h, s, v = colorsys.rgb_to_hsv(*farbe(p.programmer.werte["par-1"]["farbe"]))
    assert s == pytest.approx(0.5, abs=0.01) and h == pytest.approx(1 / 3, abs=0.01)
    p.waehlen(["kopf-1"])                                 # Farbrad: ohne Farbe im Programmer gilt die jetzige (Weiß)
    drehen(show, "saettigung", 1.0)
    assert farbe(p.programmer.werte["kopf-1"]["farbe"]) == pytest.approx((1.0, 0.0, 0.0))


def test_strobo_und_pan_nur_fuer_passende_geraete(show):
    p = show.pult
    p.waehlen(["par-1", "kopf-1"])
    drehen(show, "strobo_hz", 2)
    drehen(show, "strobo_hz", 5)
    assert p.programmer.werte["par-1"]["strobo_hz"] == 3.0          # höchstens 3 pro Sekunde
    drehen(show, "pan", 30)
    assert p.programmer.werte["kopf-1"]["pan"] == 30 and "pan" not in p.programmer.werte["par-1"]
    p.waehlen(["par-1"])
    with pytest.raises(ValueError, match="kein Moving Head"):
        drehen(show, "pan", 10)
    with pytest.raises(ValueError, match="kein Gerät Zoom"):          # Zoom-Encoder gibt es (4.0), der PAR hat keinen
        drehen(show, "zoom", 1)
    with pytest.raises(ValueError, match="gibt es nicht"):
        drehen(show, "nebel", 1)


def test_ein_dreh_ist_ein_oops_schritt(show, monkeypatch):
    p = show.pult
    p.waehlen(["par-1"])
    uhr = [100.0]
    monkeypatch.setattr(aktionen.time, "monotonic", lambda: uhr[0])
    for _ in range(5):                                    # ein Dreh: fünf Bewegungen kurz hintereinander
        drehen(show, "helligkeit", 0.1)
        uhr[0] += 0.05
    uhr[0] += 3.0                                         # Pause: neuer Dreh
    drehen(show, "helligkeit", 0.1)
    assert p.programmer.werte["par-1"]["helligkeit"] == pytest.approx(0.6)
    p.rueckgaengig()
    assert p.programmer.werte["par-1"]["helligkeit"] == pytest.approx(0.5)
    p.rueckgaengig()
    assert "par-1" not in p.programmer.werte


def test_ueber_den_server(show):
    with TestClient(erstelle_app(show)) as client:
        client.post("/api/auswahl", json={"geraete": ["par-1"]})
        status = client.post("/api/programmer/encoder", json={"attribut": "helligkeit", "delta": 0.25}).json()
        assert status["programmer"]["werte"]["par-1"]["helligkeit"] == 0.25
        assert client.post("/api/programmer/encoder", json={"attribut": "zoom", "delta": 1}).status_code == 400
