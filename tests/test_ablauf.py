"""Show-Ablauf: Reihenfolge des Abends, Notizen pro Platz, Mikro-Plan, Weiter/Zurück, Licht folgt der Seite."""
import pytest
from fastapi.testclient import TestClient

from lichtsteuerung import aktionen, daten, tablet
from lichtsteuerung.ablauf import Ablauf, tausch
from lichtsteuerung.server import erstelle_app
from lichtsteuerung.show import Show

PUNKTE = [
    {"art": "ansage", "titel": "Begrüßung", "notizen": {"licht": "Seite 2, Rednerpult", "funk": "Funk 1 an Frau K."},
     "seite": 2, "mikros": {"Funk 1": "Frau K."}},
    {"art": "song", "titel": "Boböd", "song": "Boböd", "notizen": {"gesang": "Szene Hall groß"}, "seite": 1,
     "mikros": {"Funk 1": "Max", "Funk 2": "Lea"}},
    {"art": "pause", "titel": "Pause", "mikros": {"Funk 2": "Lea"}},
]


@pytest.fixture
def show(tmp_path):
    daten.einrichten(tmp_path / "d")
    return Show(daten.Pfade(tmp_path / "d", daten.PROJEKT / "catalog"))


def test_punkte_werden_sauber_und_bleiben_nach_dem_neustart(tmp_path):
    a = Ablauf(tmp_path / "ablauf.json", uhr=lambda: 1000.0)
    a.punkte_setzen(PUNKTE + [{"art": "quatsch", "titel": "  viel   Platz  ", "seite": 9, "notizen": {"licht": "x" * 400}}])
    letzter = a.punkte[-1]
    assert letzter["art"] == "sonst" and letzter["titel"] == "viel Platz" and letzter["seite"] is None
    assert len(letzter["notizen"]["licht"]) == 300 and set(letzter["notizen"]) == {"licht", "ton", "monitor", "gesang", "funk"}
    assert a.aktuell == -1 and a.jetzt() is None and a.naechster()["titel"] == "Begrüßung"
    a.weiter()
    assert a.jetzt()["titel"] == "Begrüßung" and a.seit == 1000.0
    neu = Ablauf(tmp_path / "ablauf.json")
    assert neu.aktuell == 0 and neu.punkte == a.punkte
    with pytest.raises(ValueError, match="Liste"):
        a.punkte_setzen({"punkte": []})


def test_weiter_zurueck_und_grenzen(tmp_path):
    a = Ablauf(tmp_path / "ablauf.json")
    a.punkte_setzen(PUNKTE)
    with pytest.raises(ValueError, match="noch nicht angefangen"):
        a.zurueck()
    for _ in PUNKTE:
        a.weiter()
    with pytest.raises(ValueError, match="letzte Punkt"):
        a.weiter()
    assert a.zurueck()["titel"] == "Boböd"
    a.punkte_setzen(PUNKTE[:1])                                  # Liste kürzer: Stelle rutscht mit
    assert a.aktuell == 0


def test_mikro_tausch_fuer_die_funk_person():
    schritte = tausch(PUNKTE[0], PUNKTE[1])
    assert [s["text"] for s in schritte] == ["Funk 1: Frau K. → Max", "Funk 2 an Lea"]
    assert [s["text"] for s in tausch(PUNKTE[1], PUNKTE[2])] == ["Funk 1 von Max zurück"]
    assert tausch(None, PUNKTE[0])[0]["text"] == "Funk 1 an Frau K."


def test_setlist_uebernehmen_und_akkus(tmp_path):
    a = Ablauf(tmp_path / "ablauf.json", uhr=lambda: 0.0)
    a.punkte_setzen(PUNKTE)
    assert a.aus_setlist(["Boböd", "Hh", "Jingle"]) == 2               # Boböd steht schon drin
    assert [p["titel"] for p in a.punkte[-2:]] == ["Hh", "Jingle"] and a.punkte[-1]["art"] == "song"
    a.akku_gewechselt("Funk 2")
    mikros = a.mikros()
    assert [m["name"] for m in mikros] == ["Funk 1", "Funk 2"] and mikros[1]["akku"] and mikros[0]["akku"] is None


def test_licht_folgt_der_seite_und_alle_sehen_es(show):
    show.ablauf.punkte_setzen(PUNKTE)
    with show.sperre:
        show.ablauf_schalten("weiter", "Test")
    assert show.pult.seite == 1                                         # „Licht folgt“ ist aus
    show.ablauf.licht_folgen_setzen(True)
    with show.sperre:
        show.ablauf_schalten("zurueck", "Test")
        show.ablauf_schalten("weiter", "Test")
    assert show.pult.seite == 2
    assert show.live_daten()["ablauf"]["jetzt"]["titel"] == "Begrüßung"
    with show.sperre:
        stand = tablet.stand(show, False)
    assert stand["ablauf"]["naechster"]["titel"] == "Boböd" and stand["ablauf"]["tausch_naechster"]
    aktionen.ausfuehren(show, "ablauf_weiter", {}, aktionen.Sitzung(show, "Funk-Handy"))
    assert show.ablauf.jetzt()["titel"] == "Boböd" and show.pult.seite == 1
    aktionen.ausfuehren(show, "akku", {"mikro": "Funk 1"}, aktionen.Sitzung(show))
    assert show.ablauf.akkus["Funk 1"]


def test_ablauf_ueber_den_server(show):
    with TestClient(erstelle_app(show)) as client:
        stand = client.post("/api/ablauf", json={"punkte": PUNKTE}).json()
        assert len(stand["punkte"]) == 3 and stand["aktuell"] == -1 and stand["arten"]["umbau"] == "Umbau"
        assert client.post("/api/ablauf/schalten", json={"wohin": "weiter"}).json()["jetzt"]["titel"] == "Begrüßung"
        assert client.post("/api/ablauf/schalten", json={"wohin": 2}).json()["jetzt"]["titel"] == "Pause"
        assert client.post("/api/ablauf/schalten", json={"wohin": "weiter"}).status_code == 400
        assert client.post("/api/ablauf/schalten", json={"wohin": True}).status_code == 400
        assert client.post("/api/ablauf/licht_folgen", json={"an": True}).json()["licht_seite_folgen"] is True
        assert client.post("/api/ablauf/akku", json={"mikro": "Funk 3"}).json()["mikros"][-1]["name"] == "Funk 3"
        assert "setlist" in client.get("/api/ablauf").json()
