"""Kurznachrichten zwischen den Plätzen: an einen Platz oder alle, blinkt bis OK, steht im Rückblick."""
import pytest
from fastapi.testclient import TestClient

from lichtsteuerung import aktionen, daten, tablet
from lichtsteuerung.nachrichten import MAX_NACHRICHTEN, Nachrichten
from lichtsteuerung.server import erstelle_app
from lichtsteuerung.show import Show


@pytest.fixture
def show(tmp_path):
    daten.einrichten(tmp_path / "d")
    return Show(daten.Pfade(tmp_path / "d", daten.PROJEKT / "catalog"))


def test_an_einen_platz_oder_alle_bis_ok():
    gesendet = []
    n = Nachrichten(uhr=lambda: 0.0, beim_senden=gesendet.append)
    a = n.senden("funk", "ton", art="mikro", name="Handy Lea")
    assert a["text"] == "Mikro tauschen" and a["von_name"] == "Handy Lea" and gesendet == [a]
    n.senden("licht", "alle", text="  Gleich   geht's los  ")
    assert [x["text"] for x in n.offen_fuer("ton")] == ["Mikro tauschen", "Gleich geht's los"]
    assert [x["text"] for x in n.offen_fuer("licht")] == []                   # eigene blinkt nicht
    assert [x["text"] for x in n.offen_fuer("monitor")] == ["Gleich geht's los"]
    n.gesehen(a["nr"], "ton")
    assert [x["text"] for x in n.offen_fuer("ton")] == ["Gleich geht's los"]
    assert n.stand()["liste"][0]["gesehen"] == ["ton"]                         # der Absender sieht das ✓
    for falsch in ({"von": "chef", "an": "ton", "art": "los"}, {"von": "funk", "an": "keiner", "art": "los"},
                   {"von": "funk", "an": "ton", "text": "   "}):
        with pytest.raises(ValueError):
            n.senden(**falsch)


def test_nur_die_letzten_bleiben():
    n = Nachrichten()
    for i in range(MAX_NACHRICHTEN + 5):
        n.senden("funk", "alle", text=f"Nr {i}")
    assert len(n.liste) == MAX_NACHRICHTEN and len(n.stand()["liste"]) == 15 and n.stand()["nummer"] == MAX_NACHRICHTEN + 5


def test_mac_ipad_und_rueckblick(show):
    with TestClient(erstelle_app(show)) as client:
        stand = client.post("/api/nachricht", json={"an": "ton", "art": "achtung"}).json()
        assert stand["liste"][-1]["von"] == "licht" and stand["liste"][-1]["text"] == "Achtung!"
        assert client.post("/api/nachricht", json={"an": "ton"}).status_code == 400
    aktionen.ausfuehren(show, "nachricht", {"an": "licht", "art": "hilfe"}, aktionen.Sitzung(show, "Funk-Handy", "funk"))
    nr = show.nachrichten.offen_fuer("licht")[0]["nr"]
    assert show.live_daten()["nachrichten"]["liste"][-1]["von_name"] == "Funk-Handy"
    with show.sperre:
        assert tablet.stand(show, False)["nachrichten"]["liste"][-1]["text"] == "Hilfe, bitte kommen"
    aktionen.ausfuehren(show, "nachricht_gesehen", {"nr": nr}, aktionen.Sitzung(show))       # iPad = Platz Licht
    assert show.nachrichten.offen_fuer("licht") == []
    rueckblick = "".join(p.read_text() for p in show.rueckblick.ordner.glob("*.jsonl"))
    assert "Hilfe, bitte kommen" in rueckblick and "Achtung!" in rueckblick
