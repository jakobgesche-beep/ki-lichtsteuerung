"""Timecode wie am Profi-Pult: Cues auf einer Zeitleiste, eigene Uhr oder Song-Stelle, Springen, Aufnehmen."""
import time

import pytest
from fastapi.testclient import TestClient

from lichtsteuerung import timecode as tc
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
    sequenz(s, 1, "Strophe", [{"werte": [{"gruppe": "PARs", "helligkeit": h}], "zeit_s": 0} for h in (0.3, 0.6, 0.9)])
    return s


@pytest.fixture
def befehl(show):
    return Befehlszeile(show)


def sequenz(show, nummer, name, cues):
    show.pult.sequenz_speichern({"name": name, "cues": [{"name": f"C{i + 1}", "nr": i + 1, **c} for i, c in enumerate(cues)]})
    show.pult.zuweisen(nummer, "sequenz", name)


EREIGNISSE = [{"t": 1.0, "executor": 1, "aktion": "cue", "cue": 1},
              {"t": 3.0, "executor": 1, "aktion": "cue", "cue": 2},
              {"t": 5.0, "executor": 1, "aktion": "aus"}]


def index(show, nummer=1):
    return show.pult.executor(nummer).index


class Folger:
    """Statt des echten Song-Folgers: Die Stelle setzt der Test."""

    def __init__(self):
        self.stelle = 0.0

    def setzen(self, stelle):
        self.stelle = stelle


def test_pruefen():
    assert not tc.pruefe({"dauer_s": 60, "ereignisse": EREIGNISSE})
    assert not tc.pruefe({"ereignisse": [{"t": 2, "aktion": "befehl", "befehl": "Macro 2"}], "song": "Hh"})
    assert tc.pruefe({"ereignisse": [{"t": 2, "aktion": "befehl", "befehl": "Timecode 1"}]})   # kein Timecode im Timecode
    assert tc.pruefe({"ereignisse": [{"t": -1, "executor": 1, "aktion": "aus"}]})
    assert tc.pruefe({"ereignisse": [{"t": 1, "executor": 1, "aktion": "cue"}]})              # welcher Cue?
    assert tc.pruefe({"ereignisse": [{"t": 1, "aktion": "springen"}]})
    assert tc.pruefe({"dauer_s": 0, "ereignisse": []})


def test_uhr_feuert_nur_was_dazwischen_liegt_und_erkennt_spruenge():
    lauf = tc.Lauf({"nr": 1, "name": "A", "ereignisse": EREIGNISSE}, jetzt=10.0)
    assert lauf.weiter(0.0, EREIGNISSE) == (True, [])                 # Start: alles neu stellen
    assert lauf.weiter(0.5, EREIGNISSE) == (False, [])
    assert lauf.weiter(1.2, EREIGNISSE) == (False, [EREIGNISSE[0]])
    assert lauf.weiter(1.3, EREIGNISSE) == (False, [])
    assert lauf.weiter(4.0, EREIGNISSE)[0] is True                    # zu weit: Sprung
    assert lauf.weiter(2.0, EREIGNISSE)[0] is True                    # zurück: Sprung
    assert tc.stand_bei(EREIGNISSE, 3.5) == {1: EREIGNISSE[1]}
    assert tc.stand_bei(EREIGNISSE, 0.5) == {1: None}


def test_eigene_uhr_spielt_cues_ab_und_endet(show):
    show.pult.pools.speichern("timecode", 1, {"dauer_s": 8, "ereignisse": EREIGNISSE}, "Intro")
    show.pult.timecode_starten(1, 0.0)
    for jetzt, erwartet in ((0.0, -1), (0.5, -1), (1.05, 0), (2.0, 0), (3.02, 1), (4.0, 1), (5.01, -1)):
        show.pult.anwenden({}, jetzt, 120.0)
        assert index(show) == erwartet, jetzt
    assert show.pult.status()["timecode"]["stelle"] == pytest.approx(5.01)
    for jetzt in (6.0, 7.0, 8.1):
        show.pult.anwenden({}, jetzt, 120.0)
    assert show.pult.timecode is None                                 # hinter dem Ende: von selbst gestoppt


def test_springen_stellt_die_fader_wie_an_dieser_stelle(show):
    show.pult.pools.speichern("timecode", 1, {"ereignisse": EREIGNISSE}, "Intro")
    show.pult.timecode_starten(1, 0.0, ab_s=3.5)
    show.pult.anwenden({}, 0.0, 120.0)
    assert index(show) == 1                                           # ab 3,5 s: Cue 2, ohne Cue 1 abzuwarten
    show.pult.timecode_setzen(1.5, 0.1)
    show.pult.anwenden({}, 0.1, 120.0)
    assert index(show) == 0
    show.pult.timecode_setzen(0.0, 0.2)
    show.pult.anwenden({}, 0.2, 120.0)
    assert index(show) == -1                                          # vor dem ersten Ereignis: aus


def test_pause_haelt_die_uhr_an(show):
    show.pult.pools.speichern("timecode", 1, {"ereignisse": EREIGNISSE}, "Intro")
    show.pult.timecode_starten(1, 0.0)
    show.pult.anwenden({}, 0.0, 120.0)
    assert show.pult.timecode_pause(0.5) is True
    show.pult.anwenden({}, 9.0, 120.0)
    assert index(show) == -1 and show.pult.timecode.info()["stelle"] == 0.5
    assert show.pult.timecode_pause(9.0) is False
    show.pult.anwenden({}, 9.6, 120.0)
    assert index(show) == 0                                           # 0,5 + 0,6 = 1,1 s


def test_aufnahme_merkt_die_hand_aber_nicht_folgen(show):
    sequenz(show, 2, "Lauf", [{"werte": [{"gruppe": "PARs", "farbe": "rot"}], "zeit_s": 0},
                              {"werte": [{"gruppe": "PARs", "farbe": "blau"}], "zeit_s": 0, "ausloeser": "folgen",
                               "warten_s": 0.5}])
    show.pult.timecode_aufnahme(4, 0.0, "Live")
    show.pult.anwenden({}, 0.0, 120.0)
    show.pult.go(1, 1.0)
    show.pult.anwenden({}, 1.0, 120.0)
    show.pult.go(2, 1.5)                                              # Cue 2 auf Fader 2 folgt von selbst
    for jetzt in (1.5, 1.8, 2.2, 2.5):
        show.pult.anwenden({}, jetzt, 120.0)
    assert index(show, 2) == 1
    show.pult.go(1, 3.0)
    show.pult.anwenden({}, 3.0, 120.0)
    show.pult.aus(1, 4.0)
    show.pult.anwenden({}, 4.0, 120.0)
    eintrag = show.pult.timecode_aufnahme_beenden(4.0)
    assert eintrag["name"] == "Live"
    assert eintrag["ereignisse"] == [{"t": 1.0, "executor": 1, "aktion": "cue", "cue": 1},
                                     {"t": 1.5, "executor": 2, "aktion": "cue", "cue": 1},
                                     {"t": 3.0, "executor": 1, "aktion": "cue", "cue": 2},
                                     {"t": 4.0, "executor": 1, "aktion": "aus"}]
    assert show.pult.timecode is not None and not show.pult.timecode.aufnahme     # läuft weiter


def test_aufnahme_dazu_spielt_das_alte_mit_und_doppelt_nichts(show):
    show.pult.pools.speichern("timecode", 1, {"ereignisse": EREIGNISSE[:2]}, "Intro")
    show.pult.timecode_aufnahme(1, 0.0)
    for jetzt in (0.0, 1.05, 2.0, 3.05):
        show.pult.anwenden({}, jetzt, 120.0)
    assert index(show) == 1                                           # die alten Ereignisse liefen mit
    show.pult.aus(1, 4.0)
    show.pult.anwenden({}, 4.0, 120.0)
    eintrag = show.pult.timecode_stoppen(4.0)
    assert [e["aktion"] for e in eintrag["ereignisse"]] == ["cue", "cue", "aus"]
    assert show.pult.status()["oops"]                                 # Oops nimmt die Aufnahme zurück


def test_song_timecode_laeuft_beim_song_start_von_selbst(show):
    show.pult.pools.speichern("timecode", 2, {"song": "Hh", "ereignisse": EREIGNISSE}, "Hh-Licht")
    show.song.folger, show.song.name = Folger(), "Hh"
    show.pult.anwenden({}, 0.0, 120.0)
    assert show.pult.status()["timecode"]["takt"] == "song"
    show.song.folger.stelle = 3.2                                     # „nächster Teil“: Sprung
    show.pult.anwenden({}, 0.1, 120.0)
    assert index(show) == 1
    show.pult.timecode_setzen(1.2, 0.2)                               # Klick in die Zeitleiste: der Song springt mit
    assert show.song.folger.stelle == 1.2
    show.pult.anwenden({}, 0.2, 120.0)
    assert index(show) == 0
    show.song.folger = None                                           # Song gestoppt
    show.pult.anwenden({}, 0.3, 120.0)
    assert show.pult.timecode is None and index(show) == -1           # „Am Ende aus“
    show.song.folger = Folger()                                       # nächster Start: läuft wieder mit
    show.pult.anwenden({}, 0.4, 120.0)
    assert show.pult.timecode is not None and show.pult.timecode.nr == 2


def test_befehl_ereignisse_und_fehler(show):
    show.pult.pools.speichern("macro", 1, {"zeilen": [{"befehl": "Group PARs At 40"}]}, "Vierzig")
    show.pult.pools.speichern("timecode", 1, {"ereignisse": [
        {"t": 0.5, "aktion": "befehl", "befehl": "Group Gibtsnicht"},
        {"t": 1.0, "aktion": "befehl", "befehl": "Macro 1"},
        {"t": 1.5, "executor": 7, "aktion": "cue", "cue": 1},
        {"t": 2.0, "executor": 1, "aktion": "cue", "cue": 9}]}, "Befehle")
    basis = time.monotonic()                      # „Macro 1“ startet mit der echten Uhr (wie die Befehlszeile)
    show.pult.timecode_starten(1, basis)
    for jetzt in (0.0, 0.6, 1.1, 1.6, 2.1):
        show.pult.anwenden({}, basis + jetzt, 120.0)
    assert show.pult.programmer.werte["par-1"]["helligkeit"] == 0.4
    hinweise = " ".join(show.pult.aktuelle_hinweise(basis + 2.1))
    assert "Group Gibtsnicht" in hinweise and "Fader 7" in hinweise and "keinen Cue 9" in hinweise
    assert show.pult.timecode is not None                             # Fehler halten den Timecode nicht an


def test_befehlszeile(show, befehl):
    assert befehl.ausfuehren("Store Timecode 3 Intro") == "Timecode 3 „Intro“ gespeichert"
    with pytest.raises(BefehlsFehler, match="gibt es schon"):
        befehl.ausfuehren("Store Timecode 3")
    assert befehl.ausfuehren("Timecode 3") == "Timecode 3 „Intro“ läuft"
    assert befehl.ausfuehren("Pause Timecode") == "Timecode 3: angehalten"
    assert befehl.ausfuehren("Go Timecode 3") == "Timecode 3: läuft weiter"
    assert befehl.ausfuehren("Off Timecode") == "Timecode 3 gestoppt"
    with pytest.raises(BefehlsFehler, match="Timecode 9 ist leer"):
        befehl.ausfuehren("Timecode 9")
    assert befehl.ausfuehren("Record Timecode 5 Live").startswith("Aufnahme Timecode 5 „Live“")
    with pytest.raises(BefehlsFehler, match="Nichts aufgenommen"):
        befehl.ausfuehren("Record Off")
    befehl.ausfuehren("Record Timecode 5")
    show.pult.anwenden({}, time.monotonic(), 120.0)
    befehl.ausfuehren("Go Exec 1")
    show.pult.anwenden({}, time.monotonic(), 120.0)
    assert befehl.ausfuehren("Record Off").startswith("Timecode 5 „Live“ gespeichert (1 Ereignisse)")
    assert show.pult.pools.lesen("timecode", 5)["ereignisse"][0]["cue"] == 1


def test_pool_api_und_midi(show):
    client = TestClient(erstelle_app(show))
    kaputt = client.post("/api/aktion/pool", json={"art": "timecode", "aktion": "speichern", "nr": 1,
                                                    "inhalt": {"ereignisse": [{"t": 1, "aktion": "cue"}]}})
    assert kaputt.status_code == 400
    assert client.post("/api/aktion/pool", json={"art": "timecode", "aktion": "speichern", "nr": 1, "name": "A",
                                                  "inhalt": {"ereignisse": EREIGNISSE}}).status_code == 200
    antwort = client.post("/api/aktion/pool", json={"art": "timecode", "aktion": "abrufen", "nr": 1})
    assert antwort.json()["status"]["timecode"]["nr"] == 1
    assert client.post("/api/aktion/timecode", json={"pause": True}).json()["pause"] is True
    assert client.post("/api/aktion/timecode", json={"setzen": 3.5}).json()["timecode"]["stelle"] == 3.5
    assert client.post("/api/aktion/timecode", json={"stopp": True}).json()["status"]["timecode"] is None
    assert client.get("/api/proben/Gibtsnicht/ton").status_code == 400
    assert client.get("/api/proben/..%2Ffixtures/ton").status_code in (400, 404)
    assert any(a["schluessel"] == "timecode:1" for a in show.midi.katalog())
    show.midi.ausfuehren("timecode:1", "note:0:60", 1.0, 0.0)
    assert show.pult.timecode is not None and show.pult.timecode.nr == 1
