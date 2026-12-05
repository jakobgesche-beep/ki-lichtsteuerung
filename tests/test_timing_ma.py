"""Timing wie am Profi-Pult: Zeiten je Feature, eigene Zeiten je Gerät (Fade 0 Thru 3), MIB (Move in Black)."""
import pytest

from lichtsteuerung.befehle import Befehlszeile
from lichtsteuerung.buehne import Buehne
from lichtsteuerung.patch import Patch
from lichtsteuerung.render import Eigenschaften, mischen, mischen_je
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


def bild(show, nummer, jetzt):
    return show.pult._executor(show.pult.executor(nummer), {}, jetzt)


def sequenz(show, cues, **mehr):
    s = {"name": "Test", "cues": [{"name": f"C{i + 1}", "nr": i + 1, **c} for i, c in enumerate(cues)], **mehr}
    show.pult.sequenz_speichern(s)
    show.pult.zuweisen(1, "sequenz", "Test")


def test_mischen_je_feature_wie_mischen_wenn_alle_gleich():
    a = Eigenschaften(helligkeit=0.0, farbe=(1, 0, 0), pan=0.0, tilt=0.0, zoom=0.0, gobo="Offen")
    b = Eigenschaften(helligkeit=1.0, farbe=(0, 0, 1), pan=90.0, tilt=40.0, zoom=1.0, gobo="Gobo 2")
    gleich = {f: 0.25 for f in ("dimmer", "farbe", "position", "gobo", "strahl")}
    assert mischen_je(a, b, gleich) == mischen(a, b, 0.25)
    je = mischen_je(a, b, {"dimmer": 1.0, "farbe": 0.5, "position": 0.0, "gobo": 0.0, "strahl": 0.5})
    assert je.helligkeit == 1.0 and je.farbe == (0.5, 0, 0.5) and je.pan == 0.0 and je.gobo == "Offen" and je.zoom == 0.5


def test_zeit_je_feature(show):
    sequenz(show, [{"werte": [{"gruppe": "PARs", "helligkeit": 0.2, "farbe": "rot"}], "zeit_s": 0},
                   {"werte": [{"gruppe": "PARs", "helligkeit": 1.0, "farbe": "blau"}], "zeit_s": 0,
                    "zeiten": {"farbe": {"zeit_s": 4, "verzoegerung_s": 1}}}])
    show.pult.go(1, 0.0)
    bild(show, 1, 0.1)
    show.pult.go(1, 10.0)
    zu = bild(show, 1, 10.5)["par-1"]
    assert zu.helligkeit == 1.0 and zu.farbe == pytest.approx((1, 0, 0))          # Farbe wartet noch (Delay 1)
    zu = bild(show, 1, 13.0)["par-1"]
    assert zu.farbe == pytest.approx((0.5, 0, 0.5))                                 # nach 1 + 2 von 4 Sekunden
    assert bild(show, 1, 15.5)["par-1"].farbe == pytest.approx((0, 0, 1))


def test_faecher_zeiten_beim_store(show, befehl):
    befehl.ausfuehren("Group PARs At 0")
    befehl.ausfuehren("Store Exec 1 Cue 1 Fade 0")
    befehl.ausfuehren("Clear")
    befehl.ausfuehren("Group PARs At 100")
    antwort = befehl.ausfuehren("Store Exec 1 Cue 2 Fade 0 Thru 3")
    assert "Zeit 0 bis 3 s" in antwort
    cue = show.pult.executor(1).sequenz["cues"][1]
    assert [w.get("zeit_s") for w in cue["werte"]] == [0.0, 1.0, 2.0, 3.0]
    befehl.ausfuehren("Clear")
    show.pult.goto(1, 0, 0.0)
    bild(show, 1, 0.1)
    show.pult.go(1, 5.0)
    zu = bild(show, 1, 6.5)
    assert [round(zu[f"par-{i}"].helligkeit, 3) for i in range(1, 5)] == [1.0, 1.0, 0.75, 0.5]


def test_faecher_verzoegerung(show, befehl):
    befehl.ausfuehren("Group PARs At 100")
    befehl.ausfuehren("Store Exec 1 Cue 1 Fade 0 Delay 0 Thru 3")
    cue = show.pult.executor(1).sequenz["cues"][0]
    assert [w.get("verzoegerung_s") for w in cue["werte"]] == [0.0, 1.0, 2.0, 3.0]
    befehl.ausfuehren("Clear")
    show.pult.go(1, 0.0)
    zu = bild(show, 1, 1.5)
    assert [zu[f"par-{i}"].helligkeit for i in range(1, 5)] == [1.0, 1.0, 0.0, 0.0]


def test_mib_faehrt_im_dunkeln_vor(show):
    cues = [{"werte": [{"gruppe": "Koepfe", "helligkeit": 1.0, "pan": 0, "tilt": 30}], "zeit_s": 0},
            {"werte": [{"gruppe": "Koepfe", "helligkeit": 0.0}], "zeit_s": 2},
            {"werte": [{"gruppe": "Koepfe", "helligkeit": 1.0, "pan": 60, "tilt": 30}], "zeit_s": 2}]
    sequenz(show, cues)
    show.pult.go(1, 0.0)
    bild(show, 1, 0.1)
    show.pult.go(1, 1.0)
    assert bild(show, 1, 4.0)["kopf-1"].pan == 0                       # ohne MIB: bleibt stehen
    sequenz(show, cues, mib=True)
    show.pult.go(1, 0.0)
    bild(show, 1, 0.1)
    show.pult.go(1, 1.0)
    halb = bild(show, 1, 2.0)["kopf-1"]
    assert halb.helligkeit == pytest.approx(0.5) and halb.pan == 0      # erst ausblenden …
    dunkel = bild(show, 1, 6.0)["kopf-1"]
    assert dunkel.helligkeit == 0 and dunkel.pan == pytest.approx(60)   # … dann im Dunkeln hinfahren


def test_kaputte_zeiten_werden_abgelehnt(show):
    from lichtsteuerung.pult import pruefe_cue
    gut = {"name": "A", "werte": [{"gruppe": "PARs", "helligkeit": 1}]}
    assert not pruefe_cue({**gut, "zeiten": {"farbe": {"zeit_s": 2}}}, show.patch, show.positionen)
    assert pruefe_cue({**gut, "zeiten": {"nebel": {"zeit_s": 2}}}, show.patch, show.positionen)
    assert pruefe_cue({**gut, "zeiten": {"farbe": {"zeit_s": -1}}}, show.patch, show.positionen)
    assert pruefe_cue({"name": "A", "werte": [{"gruppe": "PARs", "helligkeit": 1, "zeit_s": 700}]},
                      show.patch, show.positionen)


def test_sequence_sheet_aendert_zeit_je_feature(show):
    sequenz(show, [{"werte": [{"gruppe": "PARs", "helligkeit": 1}]}])
    show.pult.cue_aendern("Test", 1, {"zeiten": {"position": {"zeit_s": 3, "verzoegerung_s": 0.5}}})
    assert show.pult.sequenzen.lesen("Test")["cues"][0]["zeiten"] == {"position": {"zeit_s": 3.0, "verzoegerung_s": 0.5}}
    show.pult.cue_aendern("Test", 1, {"zeiten": {"position": None}})
    assert "zeiten" not in show.pult.sequenzen.lesen("Test")["cues"][0]


def test_mib_schalter_ueber_den_server(show):
    from fastapi.testclient import TestClient
    from lichtsteuerung.server import erstelle_app
    sequenz(show, [{"werte": [{"gruppe": "PARs", "helligkeit": 1}]}])
    client = TestClient(erstelle_app(show))
    assert client.post("/api/sequenzen/Test/mib", json={"an": True}).json()["mib"] is True
    assert "mib" not in client.post("/api/sequenzen/Test/mib", json={"an": False}).json()
    assert client.post("/api/sequenzen/Gibtsnicht/mib", json={"an": True}).status_code == 400
