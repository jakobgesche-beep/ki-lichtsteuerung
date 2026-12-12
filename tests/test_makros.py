"""Macros wie am Profi-Pult: Befehlszeilen nacheinander, mit Wartezeit oder „warten auf Go“; Aufnehmen mit
Record Macro 3 … Record Off."""
import time

import pytest
from fastapi.testclient import TestClient

from lichtsteuerung import makros
from lichtsteuerung.befehle import BefehlsFehler, Befehlszeile
from lichtsteuerung.patch import Patch
from lichtsteuerung.server import erstelle_app
from lichtsteuerung.show import Show


@pytest.fixture
def show(ordner, pfade, katalog):
    from lichtsteuerung.katalog import Katalog
    patch = Patch(pfade.fixtures, Katalog(pfade.katalog))
    patch.hinzufuegen("test/par", "6", 4, "PAR 1-4", gruppen=["PARs"])
    patch.speichern()
    s = Show(pfade)
    s.automatik_an = False
    return s


@pytest.fixture
def befehl(show):
    return Befehlszeile(show)


def hell(show, geraet="par-1"):
    return show.pult.programmer.werte.get(geraet, {}).get("helligkeit")


ZEILEN = [{"befehl": "Group PARs At 50", "warten": 2},
          {"befehl": "Group PARs At 100", "warten": "go"},
          {"befehl": "ClearAll"}]


def test_pruefen():
    assert not makros.pruefe({"zeilen": ZEILEN})
    assert makros.pruefe({"zeilen": []})
    assert makros.pruefe({"zeilen": [{"befehl": "Macro 2"}]})                 # kein Macro im Macro
    assert makros.pruefe({"zeilen": [{"befehl": "Clear", "warten": -1}]})
    assert makros.pruefe({"zeilen": [{"befehl": "Clear", "warten": "bald"}]})
    assert makros.pruefe({"zeilen": [{"befehl": "  "}]})


def test_macro_laeuft_mit_wartezeit_und_go(show):
    show.pult.pools.speichern("macro", 1, {"zeilen": ZEILEN}, "Ablauf")
    show.pult.makro_starten(1, 0.0)
    show.pult.anwenden({}, 0.0, 120.0)
    assert hell(show) == 0.5
    show.pult.anwenden({}, 1.0, 120.0)
    assert hell(show) == 0.5                                     # wartet noch 2 s
    show.pult.anwenden({}, 2.1, 120.0)
    assert hell(show) == 1.0
    assert show.pult.status()["makro"] == {"nr": 1, "name": "Ablauf", "zeile": 3, "von": 3, "wartet_go": True}
    show.pult.anwenden({}, 30.0, 120.0)
    assert hell(show) == 1.0                                     # wartet auf Go, egal wie lange
    show.pult.makro_starten(1, 31.0)                             # nochmal drücken: weiter
    show.pult.anwenden({}, 31.0, 120.0)
    assert hell(show) is None and show.pult.status()["makro"] is None


def test_macro_per_befehlszeile_und_stopp(show, befehl):
    show.pult.pools.speichern("macro", 2, {"zeilen": ZEILEN}, "Ablauf")
    assert befehl.ausfuehren("Macro 2") == "Macro 2 „Ablauf“ läuft"
    jetzt = time.monotonic()                                     # die Befehlszeile startet mit der echten Uhr
    show.pult.anwenden({}, jetzt, 120.0)
    assert befehl.ausfuehren("Macro Off") == "Macro 2 gestoppt"
    show.pult.anwenden({}, jetzt + 5.0, 120.0)
    assert hell(show) == 0.5
    with pytest.raises(BefehlsFehler, match="Macro 7 ist leer"):
        befehl.ausfuehren("Macro 7")


def test_fehler_im_macro_haelt_es_an(show):
    show.pult.pools.speichern("macro", 1, {"zeilen": [{"befehl": "Group Gibtsnicht"}, {"befehl": "Group PARs At 10"}]},
                              "Kaputt")
    show.pult.makro_starten(1, 0.0)
    show.pult.anwenden({}, 0.0, 120.0)
    assert show.pult.status()["makro"] is None and hell(show) is None
    assert any("Macro 1" in h and "Zeile 1" in h for h in show.pult.aktuelle_hinweise(0.0))


def test_aufnehmen(show, befehl):
    assert befehl.ausfuehren("Record Macro 5 Licht an").startswith("Aufnahme Macro 5")
    assert show.pult.status()["aufnahme"] == {"nr": 5, "name": "Licht an", "zeilen": 0}
    befehl.ausfuehren("Group PARs At 80")
    with pytest.raises(BefehlsFehler):
        befehl.ausfuehren("Group Gibtsnicht")                    # Fehler kommen nicht ins Macro
    befehl.ausfuehren("Store Exec 1")
    assert befehl.ausfuehren("Record Off") == "Macro 5 „Licht an“ gespeichert (2 Zeilen)"
    assert show.pult.pools.lesen("macro", 5)["zeilen"] == [{"befehl": "Group PARs At 80"}, {"befehl": "Store Exec 1"}]
    assert show.pult.status()["aufnahme"] is None


def test_leere_aufnahme_aendert_nichts(show, befehl):
    befehl.ausfuehren("Record Macro 4")
    with pytest.raises(BefehlsFehler, match="Nichts aufgenommen"):
        befehl.ausfuehren("Record Off")
    assert show.pult.pools.lesen("macro", 4) is None


def test_macro_ueber_pool_und_api(show):
    client = TestClient(erstelle_app(show))
    kaputt = client.post("/api/aktion/pool", json={"art": "macro", "aktion": "speichern", "nr": 1,
                                                    "inhalt": {"zeilen": [{"befehl": "Macro 1"}]}})
    assert kaputt.status_code == 400
    assert client.post("/api/aktion/pool", json={"art": "macro", "aktion": "speichern", "nr": 1, "name": "A",
                                                  "inhalt": {"zeilen": ZEILEN}}).status_code == 200
    antwort = client.post("/api/aktion/pool", json={"art": "macro", "aktion": "abrufen", "nr": 1})
    assert antwort.status_code == 200 and antwort.json()["status"]["makro"]["nr"] == 1
    assert client.post("/api/aktion/makro", json={"stopp": True}).json()["status"]["makro"] is None


def test_macro_auf_midi_taste(show):
    show.pult.pools.speichern("macro", 3, {"zeilen": [{"befehl": "Group PARs At 30"}]}, "Dreißig")
    assert any(a["schluessel"] == "makro:3" for a in show.midi.katalog())
    show.midi.ausfuehren("makro:3", "note:0:60", 1.0, 0.0)
    show.pult.anwenden({}, 0.0, 120.0)
    assert hell(show) == 0.3
