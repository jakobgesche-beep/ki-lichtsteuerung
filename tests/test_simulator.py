"""Der Simulator liest aus den DMX-Zahlen wieder heraus, was das Licht tut."""
import pytest
from fastapi.testclient import TestClient

from lichtsteuerung.buehne import Buehne
from lichtsteuerung.pantilt import Montage, richtung, winkel_fuer_ziel
from lichtsteuerung.patch import Patch
from lichtsteuerung.render import Eigenschaften, Renderer
from lichtsteuerung.server import erstelle_app
from lichtsteuerung.show import Show
from lichtsteuerung.simulator import Simulator


@pytest.fixture
def aufbau(pfade, katalog):
    patch = Patch(pfade.fixtures, katalog)
    patch.hinzufuegen("test/par", "6", 1, "PAR")
    patch.hinzufuegen("test/kopf", "7", 1, "Kopf")
    buehne = Buehne(pfade.stage)
    buehne.setze_geraet("par", {"ort": "traverse", "x": 0, "y": 2, "z": 3.9, "montage": "haengend",
                                "drehung_grad": 180, "neigung_grad": 20})
    buehne.setze_geraet("kopf", {"ort": "traverse", "x": 1, "y": 2, "z": 3.9, "montage": "haengend",
                                 "drehung_grad": 180})
    return patch, buehne, Renderer(patch), Simulator(patch, buehne)


def test_farbe_und_helligkeit_kommen_zurueck(aufbau):
    _, _, renderer, simulator = aufbau
    par = simulator.lies(renderer.bild({"par": Eigenschaften(helligkeit=0.8, farbe=(1, 0, 0))}))[0]
    assert par["hell"] == pytest.approx(0.8, abs=0.01)
    assert par["farbe"] == [1, 0, 0]


def test_farbrad_nimmt_den_naechsten_platz(aufbau):
    _, _, renderer, simulator = aufbau
    kopf = simulator.lies(renderer.bild({"kopf": Eigenschaften(helligkeit=1, farbe=(0.9, 0.1, 0.0))}))[1]
    assert kopf["farbe"] == [1, 0, 0]


def test_richtung_stimmt_mit_der_rechnung_ueberein(aufbau):
    _, buehne, renderer, simulator = aufbau
    montage = Montage.aus_buehne(buehne.geraet("kopf"))
    pan, tilt = winkel_fuer_ziel(montage, (0, 3, 0.8), 540, 270)
    kopf = simulator.lies(renderer.bild({"kopf": Eigenschaften(helligkeit=1, pan=pan, tilt=tilt)}))[1]
    assert kopf["richtung"] == pytest.approx(richtung(montage, pan, tilt), abs=0.002)


def test_blackout_zeigt_nichts(aufbau):
    _, _, renderer, simulator = aufbau
    assert all(g["hell"] == 0 for g in simulator.lies(renderer.bild({
        "par": Eigenschaften(helligkeit=0), "kopf": Eigenschaften(helligkeit=0)})))


def test_fester_par_zeigt_nach_neigung(aufbau):
    _, _, renderer, simulator = aufbau
    par = simulator.lies(renderer.bild({}))[0]
    assert par["richtung"][2] < 0 and par["richtung"][1] < 0     # nach unten, Richtung Publikum


def test_live_verbindung(pfade):
    with TestClient(erstelle_app(Show(pfade))) as client:
        with client.websocket_connect("/api/live") as leitung:
            daten = leitung.receive_json()
    assert daten["dmx_ein"] is False


def test_show_sendet_laufend_40_bilder(pfade):
    import time
    show = Show(pfade)
    show.start()
    zaehler = []
    original = show.baue_bild
    show.baue_bild = lambda *a: (zaehler.append(1), original(*a))[1]
    time.sleep(0.5)
    show.stopp()
    # Nach oben genau, nach unten großzügig: Testrechner können langsam sein.
    assert 5 <= len(zaehler) <= 21


# --- 3D-Vorschau 4.0: Modell, Aufhängung, Zoom, Halle ---------------------------------------------------

def test_aufbau_kennt_modell_aufhaengung_und_kegel(aufbau):
    _, _, _, simulator = aufbau
    par, kopf = simulator.aufbau()
    assert par["art"] == "par" and kopf["art"] == "kopf"
    assert par["montage"] == "haengend"
    assert par["kegel_min"] == par["kegel_max"] == par["kegel"]          # ohne Zoom-Kanal: fester Kegel


def test_geraete_art_und_zoom_bereich():
    from lichtsteuerung.simulator import geraete_art, zoom_bereich
    assert geraete_art({"typen": {"nebel": 0}}) == "nebel"
    assert geraete_art({"typen": {"dimmer": 0}, "kategorien": ["Hazer"]}) == "nebel"
    assert geraete_art({"typen": {"dimmer": 0, "strobo": 0}, "kategorien": ["Strobe"]}) == "strobo"
    assert geraete_art({"typen": {"rot": 0, "strobo": 0}, "kategorien": ["Strobe", "Color Changer"]}) == "par"
    assert geraete_art({"typen": {"rot": 0}, "kategorien": ["Pixel Bar"]}) == "leiste"
    assert geraete_art({"typen": {"dimmer": 0}, "kategorien": ["Blinder"]}) == "blinder"
    assert zoom_bereich({"kegel": 20, "typen": {"zoom": 0}}) == (10.0, 30.0)
    assert zoom_bereich({"kegel": 20, "typen": {"zoom": 0}, "zoom_grad": [40, 6]}) == (6.0, 40.0)
    assert zoom_bereich({"kegel": 20, "typen": {}}) == (20.0, 20.0)


def test_halle_passt_um_buehne_und_publikum(pfade):
    buehne = Buehne(pfade.stage)
    raum = buehne.raum
    b, p = buehne.daten["buehne"], buehne.publikum
    assert raum["hinten_m"] > b["tiefe_m"] and raum["vorne_m"] < p["y_von_m"]
    assert raum["breite_m"] / 2 > max(abs(p["x_von_m"]), abs(p["x_bis_m"]), b["breite_m"] / 2)
    assert raum["hoehe_m"] > buehne.traverse["hoehe_m"]
    buehne.daten["raum"] = {"hoehe_m": 9, "breite_m": "falsch"}
    assert buehne.raum["hoehe_m"] == 9.0 and buehne.raum["breite_m"] == raum["breite_m"]


def test_api_buehne_hat_die_halle(pfade, katalog):
    show = Show(pfade)
    with TestClient(erstelle_app(show)) as client:
        daten = client.get("/api/buehne").json()
    assert set(daten["raum"]) == {"breite_m", "hoehe_m", "hinten_m", "vorne_m"}
