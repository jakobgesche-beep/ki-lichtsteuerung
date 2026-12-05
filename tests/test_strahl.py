"""Zoom, Fokus, Iris, Frost, Prisma und Farbrad direkt: vom Wert bis auf den DMX-Kanal und zurück in die 3D-Vorschau."""
import json

import pytest

from lichtsteuerung.buehne import Buehne
from lichtsteuerung.katalog import Katalog
from lichtsteuerung.patch import Patch
from lichtsteuerung.render import Eigenschaften, Renderer, mischen, ueberlagern
from lichtsteuerung.simulator import Simulator
from lichtsteuerung.szenen import loese_auf, pruefe_werte

TEST_SPOT = {
    "id": "test/spot", "hersteller": "Test", "name": "Spot", "physik": {"gewicht_kg": 9.0},
    "kanaele": {
        "Pan": {"typ": "pan", "standard": 128, "grad": 540},
        "Tilt": {"typ": "tilt", "standard": 128, "grad": 270},
        "Dimmer": {"typ": "dimmer", "standard": 0},
        "Farbe": {"typ": "farbrad", "standard": 0, "bereiche": [
            {"von": 0, "bis": 9, "typ": "platz", "name": "Offen", "farbe": "#ffffff"},
            {"von": 10, "bis": 19, "typ": "platz", "name": "Rot", "farbe": "#ff0000"},
            {"von": 20, "bis": 29, "typ": "platz", "name": "CTO", "farbe": "#ffb070"},
            {"von": 30, "bis": 39, "typ": "platz", "name": "Orange", "farbe": "#ff8000"}]},
        "Zoom": {"typ": "zoom", "standard": 0},
        "Fokus": {"typ": "fokus", "standard": 0},
        "Iris": {"typ": "iris", "standard": 0},
        "Frost": {"typ": "frost", "standard": 0},
        "Prisma": {"typ": "prisma", "standard": 0, "bereiche": [
            {"von": 0, "bis": 19, "typ": "aus"}, {"von": 20, "bis": 127, "typ": "sonstiges"},
            {"von": 128, "bis": 255, "typ": "sonstiges"}]},
    },
    "modi": [{"name": "11", "kanaele": ["Pan", "Tilt", "Dimmer", "Farbe", "Zoom", "Fokus", "Iris", "Frost", "Prisma"]}],
}


@pytest.fixture
def welt(ordner, pfade):
    (ordner / "catalog" / "eigene" / "test" / "spot.json").write_text(
        json.dumps({**TEST_SPOT, "quelle": {"art": "test"}}), encoding="utf-8")
    patch = Patch(pfade.fixtures, Katalog(pfade.katalog))
    patch.hinzufuegen("test/spot", "11", 1, "Spot", gruppen=["Spots"])
    buehne = Buehne(pfade.stage)
    buehne.setze_geraet(patch.geraete[0]["id"], {"ort": "traverse", "x": 0, "y": 2, "z": 3.9, "montage": "haengend",
                                   "drehung_grad": 180})
    return patch, buehne


def _kanaele(patch, bild):
    geraet = patch.geraete[0]
    typ = patch.typ(geraet)
    return {kanal["typ"]: bild[geraet["adresse"] - 1 + versatz] for versatz, kanal in typ.kanaele_im_modus(geraet["modus"])}


def test_strahl_werte_landen_auf_ihren_kanaelen(welt):
    patch, buehne = welt
    zustand, meldungen = loese_auf([{"gruppe": "Spots", "helligkeit": 1, "zoom": 0.5, "fokus": 0.25, "iris": 1.0,
                                     "frost": 0.2, "prisma": True, "farbrad": "CTO"}], patch, buehne, {})
    assert meldungen == []
    kanal = _kanaele(patch, Renderer(patch).bild(zustand))
    assert kanal["zoom"] == 128 and kanal["fokus"] == 64 and kanal["iris"] == 255 and kanal["frost"] == 51
    assert kanal["prisma"] == 20                                  # erster Bereich nach „aus“
    assert kanal["farbrad"] == 20                                 # CTO direkt, nicht die nächste Farbe


def test_ohne_angabe_bleiben_die_kanaele_auf_standard(welt):
    patch, buehne = welt
    zustand, _ = loese_auf([{"gruppe": "Spots", "helligkeit": 1}], patch, buehne, {})
    kanal = _kanaele(patch, Renderer(patch).bild(zustand))
    assert kanal["zoom"] == kanal["fokus"] == kanal["iris"] == kanal["frost"] == kanal["prisma"] == 0


def test_prisma_raus_und_farbrad_nach_farbe(welt):
    patch, buehne = welt
    zustand, _ = loese_auf([{"gruppe": "Spots", "helligkeit": 1, "prisma": False, "farbe": "orange"}],
                           patch, buehne, {})
    kanal = _kanaele(patch, Renderer(patch).bild(zustand))
    assert kanal["prisma"] == 0 and kanal["farbrad"] == 30


def test_3d_vorschau_liest_den_strahl_zurueck(welt):
    patch, buehne = welt
    zustand, _ = loese_auf([{"gruppe": "Spots", "helligkeit": 1, "zoom": 1.0, "prisma": True, "iris": 0.5}],
                           patch, buehne, {})
    gelesen = Simulator(patch, buehne).lies(bytes(Renderer(patch).bild(zustand)))[0]
    assert gelesen["zoom"] == 1.0 and gelesen["prisma"] is True and gelesen["iris"] == pytest.approx(0.5, abs=0.01)


def test_zahlen_blenden_weich_schalter_springen():
    a = Eigenschaften(helligkeit=1, zoom=0.0, iris=1.0, prisma=False, farbrad="Rot")
    b = Eigenschaften(helligkeit=1, zoom=1.0, iris=0.0, prisma=True, farbrad="CTO")
    halb = mischen(a, b, 0.5)
    assert halb.zoom == pytest.approx(0.5) and halb.iris == pytest.approx(0.5)
    oben = ueberlagern(a, b, 1.0, 0.25)
    assert oben.zoom == pytest.approx(0.25) and oben.prisma is False and oben.farbrad == "Rot"     # noch unten
    oben = ueberlagern(a, b, 1.0, 0.75)
    assert oben.prisma is True and oben.farbrad == "CTO"


def test_pruefung_kennt_die_neuen_werte():
    assert pruefe_werte([{"gruppe": "Spots", "zoom": 0.3, "prisma": True, "farbrad": "Rot"}]) == []
    assert pruefe_werte([{"gruppe": "Spots", "zoom": 2}])
    assert pruefe_werte([{"gruppe": "Spots", "prisma": "ja"}])
    assert pruefe_werte([{"gruppe": "Spots", "farbrad": ""}])
