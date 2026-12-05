"""Executoren wie am Profi-Pult: Tasten Swop, Select, Learn, Rate 1 und die Fader-Funktionen X-Fade und Rate."""
import pytest
from fastapi.testclient import TestClient

from lichtsteuerung.befehle import BefehlsFehler, Befehlszeile
from lichtsteuerung.patch import Patch
from lichtsteuerung.pult import schrittzeit, tasten_pruefen
from lichtsteuerung.render import Eigenschaften
from lichtsteuerung.server import erstelle_app
from lichtsteuerung.show import Show


@pytest.fixture
def show(ordner, pfade, katalog):
    from lichtsteuerung.katalog import Katalog
    patch = Patch(pfade.fixtures, Katalog(pfade.katalog))
    patch.hinzufuegen("test/par", "6", 4, "PAR 1-4", gruppen=["PARs"])
    patch.hinzufuegen("test/kopf", "7", 2, "Kopf 1-2", gruppen=["Koepfe"])
    patch.speichern()
    s = Show(pfade)
    s.automatik_an = False
    return s


def sequenz(show, nummer, name, cues):
    show.pult.sequenz_speichern({"name": name, "cues": [{"name": f"C{i + 1}", "nr": i + 1, **c} for i, c in enumerate(cues)]})
    show.pult.zuweisen(nummer, "sequenz", name)


def hell(zustand, geraet):
    e = zustand.get(geraet)
    return round(e.helligkeit, 3) if e is not None else 0.0


def bild(show, nummer, jetzt):
    return show.pult._executor(show.pult.executor(nummer), {}, jetzt)


# --- Swop -----------------------------------------------------------------------------------------------------

def test_swop_macht_alle_anderen_dunkel(show):
    sequenz(show, 1, "Pars", [{"werte": [{"gruppe": "PARs", "helligkeit": 0.5, "farbe": "rot"}], "zeit_s": 0}])
    sequenz(show, 2, "Koepfe", [{"werte": [{"gruppe": "Koepfe", "helligkeit": 1.0, "farbe": "blau"}], "zeit_s": 0}])
    show.pult.go(1, 0.0)
    show.pult.go(2, 0.0)
    show.pult.fader_setzen(1, 0.4, 0.0)
    zustand = show.pult.anwenden({}, 0.1, 120.0)
    assert hell(zustand, "par-1") == 0.2 and hell(zustand, "kopf-1") == 1.0
    show.pult.taste(1, "swop", 0.2, an=True)
    zustand = show.pult.anwenden({}, 0.3, 120.0)
    assert hell(zustand, "par-1") == 0.5                        # der gedrückte mit Fader voll
    assert hell(zustand, "kopf-1") == 0.0                       # alle anderen ohne Helligkeit …
    assert zustand["kopf-1"].farbe == pytest.approx((0, 0, 1))  # … Farbe bleibt
    show.pult.taste(1, "swop", 0.4, an=False)
    zustand = show.pult.anwenden({}, 0.5, 120.0)
    assert hell(zustand, "par-1") == 0.2 and hell(zustand, "kopf-1") == 1.0


def test_swop_auf_ausgeschalteter_sequenz_startet_und_endet_sie(show):
    sequenz(show, 1, "Pars", [{"werte": [{"gruppe": "PARs", "helligkeit": 0.8}], "zeit_s": 0}])
    show.pult.automatik_schalten(True)
    musik = {f"kopf-{i}": Eigenschaften(helligkeit=1.0) for i in (1, 2)}
    show.pult.taste(1, "swop", 0.0, an=True)
    zustand = show.pult.anwenden(dict(musik), 0.1, 120.0)
    assert hell(zustand, "par-1") == 0.8 and hell(zustand, "kopf-1") == 0.0     # Automatik auch dunkel
    show.pult.taste(1, "swop", 0.2, an=False)
    assert show.pult.executor(1).index < 0                                      # Swop hatte ihn gestartet
    zustand = show.pult.anwenden(dict(musik), 0.3, 120.0)
    assert hell(zustand, "kopf-1") == 1.0


def test_swop_haengt_nicht_ewig(show):
    sequenz(show, 1, "Pars", [{"werte": [{"gruppe": "PARs", "helligkeit": 1.0}], "zeit_s": 0}])
    show.pult.taste(1, "swop", 0.0, an=True)
    show.pult.anwenden({}, 30.0, 120.0)                                         # Taste klemmt: nach 20 s los
    assert not show.pult.executor(1).swop


# --- Select ---------------------------------------------------------------------------------------------------

def test_select_waehlt_die_geraete_des_executors(show):
    sequenz(show, 3, "Koepfe", [{"werte": [{"gruppe": "Koepfe", "helligkeit": 1.0}]},
                                {"werte": [{"geraet": "par-2", "helligkeit": 1.0}]}])
    show.pult.taste(3, "select", 0.0)
    assert show.pult.auswahl == ["kopf-1", "kopf-2"] and show.pult.haupt == 2   # aus: Cue 1
    show.pult.go(3, 0.0)
    show.pult.go(3, 1.0)
    show.pult.taste(3, "select", 2.0)
    assert show.pult.auswahl == ["par-2", "kopf-1", "kopf-2"]                   # bis zum laufenden Cue (Tracking)
    show.pult.zuweisen(4, "gruppe", "PARs")
    show.pult.taste(4, "select", 3.0)
    assert show.pult.auswahl == ["par-1", "par-2", "par-3", "par-4"]


# --- Learn und Rate ---------------------------------------------------------------------------------------------

def test_schrittzeit_und_learn(show):
    cues = [{"werte": [{"gruppe": "PARs", "helligkeit": h}], "zeit_s": 0, "ausloeser": "folgen", "warten_s": 2}
            for h in (0.2, 1.0)]
    sequenz(show, 1, "Chase", cues)
    assert schrittzeit(show.pult.executor(1).sequenz) == 2.0
    for tipp in (10.0, 11.0, 12.0):                     # jede Sekunde ein Tipp: doppelt so schnell
        rate = show.pult.learn(1, tipp)
    assert rate == pytest.approx(2.0)
    show.pult.go(1, 20.0)
    bild(show, 1, 20.1)
    bild(show, 1, 21.05)                                # nach 1 s (statt 2 s) kommt der nächste Cue
    assert show.pult.executor(1).index == 1
    show.pult.taste(1, "rate1", 22.0)
    assert show.pult.executor(1).rate == 1.0


def test_learn_ohne_eigenen_ablauf_sagt_bescheid(show):
    sequenz(show, 1, "Szenen", [{"werte": [{"gruppe": "PARs", "helligkeit": 1.0}]}])
    with pytest.raises(ValueError, match="von selbst weiterläuft"):
        show.pult.learn(1, 0.0)


def test_rate_macht_zeiten_kuerzer_und_aendert_sich_weich(show):
    sequenz(show, 1, "Fade", [{"werte": [{"gruppe": "PARs", "helligkeit": 0.0}], "zeit_s": 0},
                              {"werte": [{"gruppe": "PARs", "helligkeit": 1.0}], "zeit_s": 4}])
    show.pult.go(1, 0.0)
    bild(show, 1, 0.1)
    show.pult.go(1, 10.0)
    assert hell(bild(show, 1, 12.0), "par-1") == 0.5    # normal: nach 2 von 4 s halb
    show.pult.rate_setzen(1, 2.0, 12.0)
    assert hell(bild(show, 1, 12.0), "par-1") == 0.5    # kein Sprung beim Umstellen …
    assert hell(bild(show, 1, 12.5), "par-1") == 0.75   # … ab jetzt doppelt so schnell
    assert hell(bild(show, 1, 13.0), "par-1") == 1.0


def test_rate_fader(show):
    sequenz(show, 1, "Fade", [{"werte": [{"gruppe": "PARs", "helligkeit": 1.0}], "zeit_s": 4}])
    show.pult.einstellungen_setzen(1, mischung="rate")
    executor = show.pult.executor(1)
    assert executor.fader == 0.5 and executor.rate_jetzt() == 1.0      # Mitte: normal
    show.pult.fader_setzen(1, 1.0, 0.0)
    assert executor.index < 0                                          # Rate-Fader startet nichts
    assert executor.rate_jetzt() == pytest.approx(4.0)
    show.pult.go(1, 0.0)
    assert hell(bild(show, 1, 0.5), "par-1") == 0.5                    # 4 s Fade in 1 s
    show.pult.fader_setzen(1, 0.0, 2.0)
    assert executor.index == 0                                         # ganz runter: läuft weiter
    zustand = show.pult.anwenden({}, 3.0, 120.0)
    assert hell(zustand, "par-1") == 1.0                               # Helligkeit bleibt voll
    show.pult.taste(1, "rate1", 3.0)
    assert executor.fader == 0.5 and executor.rate_jetzt() == 1.0


# --- X-Fade -------------------------------------------------------------------------------------------------------

def test_xfade_die_hand_ist_die_ueberblendung(show):
    sequenz(show, 1, "Hand", [{"werte": [{"gruppe": "PARs", "helligkeit": 0.0}], "zeit_s": 0},
                              {"werte": [{"gruppe": "PARs", "helligkeit": 1.0}], "zeit_s": 3}])
    show.pult.einstellungen_setzen(1, mischung="xfade")
    executor = show.pult.executor(1)
    show.pult.fader_setzen(1, 0.0, 0.0)                     # Fader stand oben: runter holt Cue 1, ganz da
    assert executor.index == 0 and executor.xfade_von is None
    bild(show, 1, 0.1)
    show.pult.fader_setzen(1, 0.25, 1.0)                    # hoch: Cue 2, so weit wie die Hand
    assert executor.index == 1
    assert hell(bild(show, 1, 50.0), "par-1") == 0.25       # die Zeit zählt nicht, nur die Hand
    show.pult.fader_setzen(1, 0.75, 51.0)
    assert hell(bild(show, 1, 51.0), "par-1") == 0.75
    show.pult.fader_setzen(1, 1.0, 52.0)                    # angekommen
    assert executor.xfade_von is None
    assert hell(show.pult.anwenden({}, 52.1, 120.0), "par-1") == 1.0
    show.pult.fader_setzen(1, 0.6, 53.0)                    # wieder runter: der nächste Cue (von vorn: Cue 1)
    assert executor.index == 0
    assert hell(bild(show, 1, 53.0), "par-1") == 0.6


def test_xfade_go_taste_laeuft_nach_zeit(show):
    sequenz(show, 1, "Hand", [{"werte": [{"gruppe": "PARs", "helligkeit": 0.0}], "zeit_s": 0},
                              {"werte": [{"gruppe": "PARs", "helligkeit": 1.0}], "zeit_s": 2}])
    show.pult.einstellungen_setzen(1, mischung="xfade")
    show.pult.go(1, 0.0)
    bild(show, 1, 0.1)
    show.pult.go(1, 1.0)
    assert hell(bild(show, 1, 2.0), "par-1") == 0.5


# --- Tasten, Befehlszeile, Speichern ------------------------------------------------------------------------------

def test_neue_tasten_belegbar_und_ueber_api(show):
    assert tasten_pruefen({"oben": "swop", "mitte": "learn", "unten": "rate1"})["oben"] == "swop"
    sequenz(show, 1, "Pars", [{"werte": [{"gruppe": "PARs", "helligkeit": 1.0}]}])
    client = TestClient(erstelle_app(show))
    status = client.post("/api/executor/1/taste", json={"taste": "swop", "an": True}).json()
    assert status["executoren"][0]["swop"] is True and status["executoren"][0]["rate"] == 1.0
    status = client.post("/api/executor/1/taste", json={"taste": "swop", "an": False}).json()
    assert status["executoren"][0]["swop"] is False
    assert client.post("/api/executor/1/taste", json={"taste": "select"}).status_code == 200
    assert show.pult.auswahl == ["par-1", "par-2", "par-3", "par-4"]
    assert "X-Fade" in client.get("/api/pult").json()["mischungen"]["xfade"]


def test_befehlszeile_rate_und_selfix(show, pfade):
    sequenz(show, 2, "Pars", [{"werte": [{"gruppe": "PARs", "helligkeit": 1.0}]}])
    befehl = Befehlszeile(show)
    assert befehl.ausfuehren("Rate Exec 2 At 2") == "Fader 2: Rate 2×"
    assert befehl.ausfuehren("SelFix Exec 2") == "Fader 2: 4 Geräte gewählt"
    with pytest.raises(BefehlsFehler, match="1/16 bis 16"):
        befehl.ausfuehren("Rate Exec 2 At 50")
    show.pult.einstellungen_setzen(2, mischung="xfade")
    show.pult.belegung_speichern()
    neu = Show(pfade).pult.executor(2)
    assert neu.rate == 2.0 and neu.mischung == "xfade"
