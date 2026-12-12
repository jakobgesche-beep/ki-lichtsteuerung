"""Die Befehlszeile."""
import pytest

from lichtsteuerung.befehle import BefehlsFehler, Befehlszeile
from lichtsteuerung.buehne import Buehne
from lichtsteuerung.patch import Patch
from lichtsteuerung.show import Show


@pytest.fixture
def zeile(pfade, katalog):
    patch = Patch(pfade.fixtures, katalog)
    patch.hinzufuegen("test/par", "6", 3, "PAR 1-3", gruppen=["Farb-PARs"])
    patch.hinzufuegen("test/kopf", "7", 2, "Kopf 1-2", gruppen=["Spots"])
    patch.speichern()
    buehne = Buehne(pfade.stage)
    for g, x in (("kopf-1", -1), ("kopf-2", 1)):
        buehne.setze_geraet(g, {"ort": "traverse", "x": x, "y": 2, "z": 3.9, "montage": "haengend", "drehung_grad": 180})
    buehne.speichern()
    show = Show(pfade)
    return Befehlszeile(show)


def test_geraete_bis_und_auf(zeile):
    antwort = zeile.ausfuehren("Gerät 1 bis 3 auf 80")
    assert zeile.show.pult.auswahl == ["par-1", "par-2", "par-3"]
    assert zeile.show.pult.programmer.werte["par-2"]["helligkeit"] == 0.8
    assert "80 %" in antwort


def test_englisch_wie_bei_grandma(zeile):
    zeile.ausfuehren("Fixture 1 + 3 At Full")
    assert zeile.show.pult.auswahl == ["par-1", "par-3"]
    assert zeile.show.pult.programmer.werte["par-3"]["helligkeit"] == 1.0


def test_gruppe_farbe_position_gobo_effekt(zeile):
    zeile.ausfuehren("Gruppe Spots Farbe Rot Position Mitte Gobo Offen Effekt Kreis")
    werte = zeile.show.pult.programmer.werte["kopf-1"]
    assert werte["farbe"] == "rot" and werte["position"] == "Mitte" and werte["gobo"] == "Offen"
    assert zeile.show.pult.programmer.effekte[0]["art"] == "kreis"


def test_clear_in_stufen_wie_am_pult(zeile):
    """Seit 4.0 wie am Profi-Pult: 1× Clear = Auswahl weg (Werte bleiben), 2× = Programmer leer. ClearAll: beides."""
    zeile.ausfuehren("Gerät 1 auf 50")
    assert zeile.ausfuehren("Clear").startswith("Auswahl weg")
    assert zeile.show.pult.auswahl == [] and zeile.show.pult.programmer.werte
    assert zeile.ausfuehren("Clear") == "Auswahl und Programmer geleert"
    assert zeile.show.pult.programmer.ist_leer()
    assert zeile.ausfuehren("Clear") == "Nichts zu leeren"
    zeile.show.pult.rueckgaengig()
    assert zeile.show.pult.programmer.werte and not zeile.show.pult.auswahl
    zeile.show.pult.rueckgaengig()
    assert zeile.show.pult.auswahl and zeile.show.pult.programmer.werte     # Oops holt die Auswahl zurück
    zeile.ausfuehren("ClearAll")
    assert zeile.show.pult.programmer.ist_leer() and not zeile.show.pult.auswahl
    zeile.ausfuehren("Gerät 1 auf 50")
    zeile.ausfuehren("Leeren Alle")                                          # Clear All = ClearAll
    assert zeile.show.pult.programmer.ist_leer() and not zeile.show.pult.clear()


def test_speichern_und_go(zeile):
    zeile.sequenz = "Weihnachten"
    zeile.ausfuehren("Gruppe Farb Farbe Rot auf voll")
    assert "Cue 1" in zeile.ausfuehren("Speichern")
    assert zeile.show.pult.programmer.ist_leer() and not zeile.show.pult.auswahl   # Clear nach Store
    zeile.ausfuehren("Gruppe Farb Farbe Blau")
    zeile.ausfuehren("Speichern Cue 1")
    sequenz = zeile.show.pult.sequenzen.lesen("Weihnachten")
    assert len(sequenz["cues"]) == 1 and sequenz["cues"][0]["werte"][0]["farbe"] == "blau"
    zeile.show.pult.executor(1).belegen(sequenz)
    assert "Cue 1" in zeile.ausfuehren("Go")


@pytest.mark.parametrize("text, teil", [
    ("Gerät 9", "gibt es nicht"), ("auf 80", "Zuerst Geräte"), ("Gerät 1 auf 300", "0 bis 100"),
    ("Farbe Lila-Blassblau", "gibt es nicht"), ("Tanzen", "Unbekannt"), ("", "Kein Befehl"),
    ("Gruppe", "fehlt ein Name"),
])
def test_verstaendliche_fehler(zeile, text, teil):
    with pytest.raises(BefehlsFehler, match=teil):
        zeile.ausfuehren(text)


def test_server(zeile):
    from fastapi.testclient import TestClient
    from lichtsteuerung.server import erstelle_app
    with TestClient(erstelle_app(zeile.show)) as client:
        assert client.post("/api/befehl", json={"text": "Gerät 4 bis 5"}).json()["status"]["auswahl"] == ["kopf-1", "kopf-2"]
        assert client.post("/api/befehl", json={"text": "Quatsch"}).status_code == 400
        assert client.post("/api/auswahl", json={"gruppe": "Farb-PARs", "art": "dazu"}).json()["auswahl"][-1] == "par-3"
        assert client.post("/api/programmer/werte", json={"werte": {"helligkeit": 0.4}}).status_code == 200
        assert zeile.show.pult.programmer.werte["par-1"]["helligkeit"] == 0.4


def test_goto_cue_wie_am_grandma(tmp_path):
    from lichtsteuerung import daten
    from lichtsteuerung.befehle import BefehlsFehler, Befehlszeile
    from lichtsteuerung.show import Show
    daten.einrichten(tmp_path / "d")
    show = Show(daten.Pfade(tmp_path / "d", daten.PROJEKT / "catalog"))
    cues = [{"name": n, "zeit_s": 0, "werte": [{"gruppe": "Spots", "helligkeit": 1.0}]} for n in ("Intro", "Strophe", "Refrain")]
    show.pult.sequenz_speichern({"name": "Ablauf", "cues": cues})
    show.pult.zuweisen(2, "sequenz", "Ablauf")
    show.pult.executor(2).fader = 0.0
    zeile = Befehlszeile(show)
    assert "Cue 3 (Refrain)" in zeile.ausfuehren("Goto Exec 2 Cue 3")
    assert show.pult.executor(2).index == 2 and show.pult.executor(2).fader == 1.0      # Fader auf 0 fährt hoch
    assert "Cue 1" in zeile.ausfuehren("Gehe zu Cue 1")                                 # zuletzt benutzter Fader
    assert show.pult.executor(2).index == 0
    for falsch in ("Goto Cue 9", "Goto", "Goto Fader 2"):
        with pytest.raises(BefehlsFehler):
            zeile.ausfuehren(falsch)


def test_cue_nummern_mit_komma(zeile):
    """Wie am grandMA: Store Cue 2.5 fügt zwischen 2 und 3 ein, die anderen behalten ihre Nummer."""
    for nr in (1, 2, 3):
        zeile.ausfuehren(f"Gerät 1 auf {nr * 20} Speichern Cue {nr}")
    zeile.ausfuehren("Gerät 2 auf 50")
    assert "Cue 2.5" in zeile.ausfuehren("Speichern Cue 2,5")
    sequenz = zeile.show.pult.sequenzen.lesen("Show")
    assert [c["nr"] for c in sequenz["cues"]] == [1, 2, 2.5, 3]
    assert [c["name"] for c in sequenz["cues"]] == ["Cue 1", "Cue 2", "Cue 2.5", "Cue 3"]
    zeile.ausfuehren("Zuweisen Sequenz Show auf Fader 1")
    assert "Cue 2.5" in zeile.ausfuehren("Goto Fader 1 Cue 2.5")
    assert zeile.show.pult.executor(1).index == 2
    assert zeile.show.pult.executor_info(zeile.show.pult.executor(1))["cue_nr"] == "2.5"
    assert zeile.show.pult.executor_info(zeile.show.pult.executor(1))["naechster_nr"] == "3"
    with pytest.raises(BefehlsFehler, match="Es gibt: 1, 2, 2.5, 3"):
        zeile.ausfuehren("Goto Fader 1 Cue 7")
    zeile.ausfuehren("Löschen Cue 2")
    assert [c["nr"] for c in zeile.show.pult.sequenzen.lesen("Show")["cues"]] == [1, 2.5, 3]
    zeile.ausfuehren("Gerät 3 auf 10")
    assert "Cue 4" in zeile.ausfuehren("Speichern")                          # hinten dran: nächste ganze Zahl


def test_store_mit_zeit_verzoegerung_und_art(zeile):
    """Store Exec 5 Cue 3 Fade 2 Delay 1 wie am grandMA, Merge/Overwrite/Insert als Wort."""
    pult = zeile.show.pult
    antwort = zeile.ausfuehren("Gerät 1 auf 50 Store Exec 5 Cue 3 Fade 2 Delay 1")
    assert "Fader 5" in antwort and "Cue 3" in antwort and "Zeit 2 s" in antwort
    cue = pult.executor(5).sequenz["cues"][0]
    assert (cue["nr"], cue["zeit_s"], cue["verzoegerung_s"]) == (3, 2.0, 1.0)
    zeile.ausfuehren("Oops")                                       # Store und Verzögerung: ein Schritt
    assert pult.executor(5).sequenz is None
    zeile.ausfuehren("Gerät 1 auf 50 Speichern Fader 5 Cue 1 Zeit 4")
    zeile.ausfuehren("Gerät 2 auf 70 Speichern Fader 5 Cue 1 Zusammenführen Zeit 1,5")
    cue = pult.executor(5).sequenz["cues"][0]
    assert {w["geraet"] for w in cue["werte"]} == {"par-1", "par-2"} and cue["zeit_s"] == 1.5
    zeile.ausfuehren("Gerät 3 auf 20 Store Exec 5 Cue 1 Insert")
    assert [c["nr"] for c in pult.executor(5).sequenz["cues"]] == [0.5, 1]
    with pytest.raises(BefehlsFehler, match="Zeit in Sekunden"):
        zeile.ausfuehren("Gerät 1 auf 10 Store Fade schnell")


def test_auf_plus_minus_relativ(zeile):
    pult = zeile.show.pult
    zeile.ausfuehren("Gerät 1 auf 50")
    zeile.ausfuehren("Gerät 1 + 2 auf +10")
    assert pult.programmer.werte["par-1"]["helligkeit"] == pytest.approx(0.6)
    assert pult.programmer.werte["par-2"]["helligkeit"] == pytest.approx(0.1)   # war dunkel
    assert "−20 %" in zeile.ausfuehren("At -20")
    assert pult.programmer.werte["par-1"]["helligkeit"] == pytest.approx(0.4)
    zeile.ausfuehren("auf - 90")
    assert pult.programmer.werte["par-1"]["helligkeit"] == 0.0
    zeile.ausfuehren("Oops")
    assert pult.programmer.werte["par-1"]["helligkeit"] == pytest.approx(0.4)


def test_cue_kopieren_und_bewegen(zeile):
    pult = zeile.show.pult
    for nr in (1, 2):
        zeile.ausfuehren(f"Gerät 1 auf {nr * 30} Speichern Fader 1 Cue {nr}")
    assert "kopiert nach Cue 5" in zeile.ausfuehren("Copy Cue 1 At 5")
    assert [c["nr"] for c in pult.executor(1).sequenz["cues"]] == [1, 2, 5]
    with pytest.raises(ValueError):
        zeile.ausfuehren("Kopieren Cue 2 auf 5")                     # gibt es schon
    zeile.ausfuehren("Kopieren Fader 1 Cue 2 auf Cue 5 Überschreiben")
    assert pult.executor(1).sequenz["cues"][2]["werte"][0]["helligkeit"] == 0.6
    assert "jetzt Cue 1.5" in zeile.ausfuehren("Move Cue 5 At 1.5")
    assert [c["nr"] for c in pult.executor(1).sequenz["cues"]] == [1, 1.5, 2]
    with pytest.raises(BefehlsFehler, match="So geht es"):
        zeile.ausfuehren("Copy 3 At 5")


def test_pause_in_der_befehlszeile(zeile):
    zeile.ausfuehren("Gerät 1 auf 50 Speichern Fader 1")
    zeile.ausfuehren("Go Fader 1")
    assert "Pause" in zeile.ausfuehren("Pause Fader 1")
    assert zeile.show.pult.executor(1).pause_seit is not None
    assert "läuft weiter" in zeile.ausfuehren("Pause")
    zeile.ausfuehren("Gerät 1 auf 20 Speichern Sequenz Pause")         # „Pause“ als Name geht weiter
    assert "Pause" in zeile.show.pult.sequenzen.namen()
