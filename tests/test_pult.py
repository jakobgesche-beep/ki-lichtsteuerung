"""Das Lichtpult: Programmer, Effekte, Sequenzen mit Tracking, Executoren."""
import pytest
from fastapi.testclient import TestClient

from lichtsteuerung.buehne import Buehne
from lichtsteuerung.patch import Patch
from lichtsteuerung.pult import pruefe_cue, pruefe_effekt
from lichtsteuerung.server import erstelle_app
from lichtsteuerung.show import Show

DIMMER, ROT, BLAU = 0, 1, 3
KOPF_DIMMER = 16


@pytest.fixture
def show(pfade, katalog):
    patch = Patch(pfade.fixtures, katalog)
    patch.hinzufuegen("test/par", "6", 2, "PAR 1-2", gruppen=["Farb-PARs"])
    patch.hinzufuegen("test/kopf", "7", 2, "Kopf 1-2", gruppen=["Spots"])
    patch.speichern()
    buehne = Buehne(pfade.stage)
    for geraet, x in (("kopf-1", -1.4), ("kopf-2", 1.4)):
        buehne.setze_geraet(geraet, {"ort": "traverse", "x": x, "y": 2, "z": 3.9, "montage": "haengend",
                                     "drehung_grad": 180})
    buehne.speichern()
    s = Show(pfade)
    s.automatik_an = False        # dunkle Bühne: man sieht nur, was das Pult macht
    s.profil = {**s.profil, "max_helligkeit": 1.0}
    return s


def kopf(show, bild, nummer=1):
    return next(g for g in show.simulator.lies(bild) if g["id"] == f"kopf-{nummer}")


def cue(name, werte=None, effekte=None, zeit=0.0, folgen=None):
    c = {"name": name, "zeit_s": zeit, "folgen_s": folgen, "werte": werte or []}
    if effekte is not None:
        c["effekte"] = effekte
    return c


# --- Programmer -----------------------------------------------------------------

def test_programmer_geht_sofort_live(show):
    show.pult.programmer.setzen(["par-1"], {"helligkeit": 0.8, "farbe": "rot"})
    bild = show.baue_bild(0.0)
    assert bild[DIMMER] == round(0.8 * 255) and bild[ROT] == 255
    assert bild[6] == 0                        # PAR 2 bleibt aus


def test_blind_nur_in_der_vorschau(show):
    show.pult.programmer.blind = True
    show.pult.programmer.setzen(["par-1"], {"helligkeit": 1, "farbe": "blau"})
    bild = show.baue_bild(0.0)
    assert bild[DIMMER] == 0
    vorschau = next(g for g in show.live_daten()["vorschau"]["geraete"] if g["id"] == "par-1")
    assert vorschau["hell"] == 1 and vorschau["farbe"] == [0, 0, 1]


def test_programmer_leeren_gibt_die_buehne_frei(show):
    show.pult.programmer.setzen(["par-1"], {"helligkeit": 1})
    show.baue_bild(0.0)
    show.pult.programmer.leeren()
    assert show.baue_bild(0.1)[DIMMER] == 0


def test_neue_position_ersetzt_winkel(show):
    p = show.pult.programmer
    p.setzen(["kopf-1"], {"pan": 10, "tilt": 20})
    p.setzen(["kopf-1"], {"position": "Mitte"})
    assert p.werte["kopf-1"] == {"position": "Mitte"}


def test_blackout_schlaegt_den_programmer(show):
    show.pult.programmer.setzen(["par-1"], {"helligkeit": 1})
    show.overrides.blackout = True
    assert show.baue_bild(0.0)[DIMMER] == 0


# --- Effekte --------------------------------------------------------------------

KREIS = {"art": "kreis", "ziel": {"gruppe": "Spots"}, "groesse": 0.6, "tempo": 120, "beats": 4, "verteilung": 0.5}


def test_kreis_bewegt_die_koepfe_und_bleibt_auf_der_buehne(show):
    show.pult.programmer.setzen(["kopf-1", "kopf-2"], {"helligkeit": 1})
    show.pult.programmer.effekt_dazu(KREIS)
    richtungen = set()
    for i in range(80):
        bild = show.baue_bild(i / 40)
        richtungen.add(tuple(round(w, 2) for w in kopf(show, bild)["richtung"]))
        assert not any("Sperrzone" in m for m in show.meldungen)
    assert len(richtungen) > 20


def test_verteilung_versetzt_die_geraete(show):
    show.pult.programmer.setzen(["kopf-1", "kopf-2"], {"helligkeit": 1})
    show.pult.programmer.effekt_dazu(KREIS)
    bild = show.baue_bild(0.5)
    assert kopf(show, bild, 1)["richtung"] != kopf(show, bild, 2)["richtung"]


def test_ueber_das_publikum_aber_nie_auf_kopfhoehe(show):
    """Der Effekt fährt übers Publikum. Die Sperrzone darf dabei kein einziges Mal anschlagen."""
    show.pult.programmer.setzen(["kopf-1", "kopf-2"], {"helligkeit": 1})
    show.pult.programmer.effekt_dazu({"art": "publikum", "ziel": {"gruppe": "Spots"}, "groesse": 1.0,
                                      "tempo": 120, "beats": 8})
    for i in range(160):
        bild = show.baue_bild(i / 40)
        assert not any("Sperrzone" in m for m in show.meldungen)
        assert kopf(show, bild)["richtung"][1] < 0          # zeigt Richtung Publikum
        assert kopf(show, bild)["hell"] == 1


def test_dimmer_welle_laeuft_durch(show):
    show.pult.programmer.setzen(["par-1"], {"helligkeit": 1})
    show.pult.programmer.effekt_dazu({"art": "dimmer_welle", "ziel": {"geraete": ["par-1"]}, "tempo": 60, "beats": 1,
                                      "tiefe": 0.9})
    werte = {show.baue_bild(i / 10)[DIMMER] for i in range(10)}
    assert min(werte) < 60 and max(werte) > 200


def test_puls_laesst_das_licht_an(show):
    """Ohne Angabe geht der Puls nur bis zur Hälfte herunter: kein Flackern im Dunkeln."""
    show.pult.programmer.setzen(["par-1"], {"helligkeit": 1})
    show.pult.programmer.effekt_dazu({"art": "dimmer_puls", "ziel": {"geraete": ["par-1"]}, "tempo": 60, "beats": 1})
    werte = [show.baue_bild(i / 20)[DIMMER] for i in range(20)]
    assert min(werte) >= 120 and max(werte) == 255 and sum(werte) / len(werte) > 150


def test_farbwechsel(show):
    show.pult.programmer.setzen(["par-1"], {"helligkeit": 1})
    show.pult.programmer.effekt_dazu({"art": "farbwechsel", "ziel": {"geraete": ["par-1"]}, "tempo": 60,
                                      "beats": 2, "farben": ["rot", "blau"]})
    a, b = show.baue_bild(0.1), show.baue_bild(1.1)
    assert (a[ROT], a[BLAU]) == (255, 0) and (b[ROT], b[BLAU]) == (0, 255)


def test_effekt_tempo_folgt_der_musik(show):
    effekte = show.pult.effekte
    effekte.takt(1.0, 128)
    assert effekte.musik_beats == pytest.approx(128 / 60)


def test_gleicher_effekt_ersetzt_den_alten(show):
    p = show.pult.programmer
    p.effekt_dazu(KREIS)
    p.effekt_dazu({**KREIS, "groesse": 0.2})
    assert len(p.effekte) == 1 and p.effekte[0]["groesse"] == 0.2


def test_neue_bewegung_ersetzt_die_alte_aber_nicht_den_dimmer(show):
    p = show.pult.programmer
    p.effekt_dazu(KREIS)
    p.effekt_dazu({**KREIS, "art": "dimmer_welle"})
    p.effekt_dazu({**KREIS, "art": "acht"})
    assert sorted(e["art"] for e in p.effekte) == ["acht", "dimmer_welle"]


@pytest.mark.parametrize("effekt", [
    {"art": "tanz", "ziel": {"gruppe": "Spots"}},
    {"art": "kreis", "ziel": {"gruppe": "Gibtsnicht"}},
    {"art": "kreis", "ziel": {}},
    {"art": "kreis", "ziel": {"gruppe": "Spots"}, "groesse": 3},
    {"art": "kreis", "ziel": {"gruppe": "Spots"}, "tempo": 5000},
    {"art": "farbwechsel", "ziel": {"gruppe": "Spots"}, "farben": ["blubb"]},
])
def test_kaputte_effekte_werden_abgelehnt(show, effekt):
    assert pruefe_effekt(effekt, show.patch.gruppen(), [g["id"] for g in show.patch.geraete])


# --- Sequenzen und Executoren ------------------------------------------------------

def sequenz_anlegen(show, cues, name="Show"):
    show.pult.sequenz_speichern({"name": name, "cues": cues})
    show.pult.executor(1).belegen(show.pult.sequenzen.lesen(name))


def test_go_plus_go_minus(show):
    sequenz_anlegen(show, [cue("Rot", [{"gruppe": "Farb-PARs", "farbe": "rot", "helligkeit": 1}]),
                           cue("Blau", [{"gruppe": "Farb-PARs", "farbe": "blau"}])])
    show.pult.go(1, 0.0)
    assert show.baue_bild(0.1)[ROT] == 255
    show.pult.go(1, 1.0)
    bild = show.baue_bild(1.1)
    assert bild[BLAU] == 255 and bild[ROT] == 0
    assert bild[DIMMER] == 255           # Tracking: Helligkeit aus Cue 1 bleibt stehen
    show.pult.go(1, 2.0, -1)
    assert show.baue_bild(2.1)[ROT] == 255


def test_nach_dem_letzten_cue_geht_es_von_vorn_los(show):
    sequenz_anlegen(show, [cue("A", [{"geraet": "par-1", "helligkeit": 1}]), cue("B", [{"geraet": "par-1", "helligkeit": 0.5}])])
    for t in (0, 1, 2):
        show.pult.go(1, t)
    assert show.pult.executor(1).index == 0


def test_ueberblendzeit(show):
    sequenz_anlegen(show, [cue("A", [{"geraet": "par-1", "helligkeit": 1}], zeit=2.0)])
    show.pult.go(1, 0.0)
    werte = [show.baue_bild(t)[DIMMER] for t in (0.0, 1.0, 2.0)]
    assert werte[0] < werte[1] < werte[2] == 255


def test_folgezeit_startet_den_naechsten_cue(show):
    sequenz_anlegen(show, [cue("A", [{"geraet": "par-1", "helligkeit": 1}], folgen=1.0),
                           cue("B", [{"geraet": "par-1", "helligkeit": 0.2}])])
    show.pult.go(1, 0.0)
    show.baue_bild(0.5)
    assert show.pult.executor(1).index == 0
    show.baue_bild(1.1)
    assert show.pult.executor(1).index == 1


def test_fader_blendet_ueber_die_automatik(show):
    show.automatik_an = True
    sequenz_anlegen(show, [cue("Blau", [{"gruppe": "Farb-PARs", "farbe": "blau", "helligkeit": 1}])])
    show.pult.go(1, 0.0)
    show.pult.executor(1).fader = 0.0
    unten = show.baue_bild(0.1)
    show.pult.executor(1).fader = 1.0
    oben = show.baue_bild(0.2)
    assert unten[ROT] > 0 and oben[ROT] == 0 and oben[BLAU] == 255


def test_executor_aus_blendet_weg(show):
    sequenz_anlegen(show, [cue("A", [{"geraet": "par-1", "helligkeit": 1}])])
    show.pult.go(1, 0.0)
    show.baue_bild(0.1)
    show.pult.executor(1).aus(1.0)
    assert 0 < show.baue_bild(1.5)[DIMMER] < 255
    assert show.baue_bild(2.1)[DIMMER] == 0


def test_zuletzt_gestarteter_executor_liegt_oben(show):
    show.pult.sequenz_speichern({"name": "Rot", "cues": [cue("r", [{"geraet": "par-1", "farbe": "rot", "helligkeit": 1}])]})
    show.pult.sequenz_speichern({"name": "Blau", "cues": [cue("b", [{"geraet": "par-1", "farbe": "blau", "helligkeit": 1}])]})
    show.pult.executor(1).belegen(show.pult.sequenzen.lesen("Rot"))
    show.pult.executor(2).belegen(show.pult.sequenzen.lesen("Blau"))
    show.pult.go(1, 0.0)
    show.pult.go(2, 0.1)
    assert show.baue_bild(0.2)[BLAU] == 255
    show.pult.go(1, 0.3)
    assert show.baue_bild(0.4)[ROT] == 255



def _rot_und_blau(show, mischung, blau_hell=0.6, zeit=0.0):
    """Fader 1: PAR 1 rot und voll. Fader 2 (später gestartet): PAR 1 blau."""
    show.pult.sequenz_speichern({"name": "Rot", "cues": [cue("r", [{"geraet": "par-1", "farbe": "rot", "helligkeit": 1}])]})
    show.pult.sequenz_speichern({"name": "Blau", "cues": [cue("b", [{"geraet": "par-1", "farbe": "blau",
                                                                      "helligkeit": blau_hell}], zeit=zeit)]})
    show.pult.zuweisen(1, "sequenz", "Rot")
    show.pult.zuweisen(2, "sequenz", "Blau")
    show.pult.einstellungen_setzen(1, mischung)
    show.pult.einstellungen_setzen(2, mischung)
    show.pult.go(1, 0.0)
    show.pult.go(2, 0.1)


def test_ueberblenden_wie_bisher(show):
    """Fader-Funktion „Überblenden“ (bis 2.6 die einzige): Der Fader blendet alles gegen das darunter."""
    _rot_und_blau(show, "ueberblenden")
    show.pult.executor(2).fader = 0.5
    bild = show.baue_bild(0.2)
    assert bild[DIMMER] == round(0.8 * 255) and abs(bild[ROT] - 128) <= 1 and abs(bild[BLAU] - 128) <= 1
    show.pult.executor(2).fader = 1.0
    bild = show.baue_bild(0.3)
    assert bild[DIMMER] == round(0.6 * 255) and bild[ROT] == 0 and bild[BLAU] == 255


def test_master_htp_helligkeit_ltp_farbe(show):
    """Fader-Funktion „Master“ wie am grandMA: Die hellere Helligkeit gewinnt, die Farbe kommt vom zuletzt
    gestarteten Fader – auch wenn der Fader nur halb oben steht."""
    _rot_und_blau(show, "master")
    show.pult.executor(2).fader = 0.5
    bild = show.baue_bild(0.2)
    assert bild[DIMMER] == 255 and bild[ROT] == 0 and bild[BLAU] == 255
    show.pult.go(1, 0.3)                      # Rot wieder zuletzt gestartet: Rot liegt oben
    bild = show.baue_bild(0.4)
    assert bild[ROT] == 255 and bild[BLAU] == 0


def test_master_fader_regelt_nur_helligkeit(show):
    sequenz_anlegen(show, [cue("Blau", [{"geraet": "par-1", "farbe": "blau", "helligkeit": 1}])])
    show.pult.einstellungen_setzen(1, "master")
    show.pult.go(1, 0.0)
    show.pult.executor(1).fader = 0.5
    bild = show.baue_bild(0.1)
    assert abs(bild[DIMMER] - 128) <= 1 and bild[BLAU] == 255


def test_master_farbe_erst_ueber_fader_null(show):
    _rot_und_blau(show, "master")
    show.pult.executor(2).fader = 0.0
    bild = show.baue_bild(0.2)
    assert bild[ROT] == 255 and bild[BLAU] == 0 and bild[DIMMER] == 255


def test_master_farbe_kommt_mit_der_cue_zeit(show):
    _rot_und_blau(show, "master", zeit=2.0)
    bild = show.baue_bild(1.1)                # halbe Cue-Zeit: halb von Rot nach Blau
    assert abs(bild[ROT] - 128) <= 2 and abs(bild[BLAU] - 128) <= 2 and bild[DIMMER] == 255
    bild = show.baue_bild(2.2)
    assert bild[ROT] == 0 and bild[BLAU] == 255


def test_master_aus_gibt_farbe_nach_unten_zurueck(show):
    _rot_und_blau(show, "master")
    show.baue_bild(0.2)
    show.pult.aus(2, 1.0)
    bild = show.baue_bild(1.5)                # halbe Aus-Zeit: halb zurück zu Rot
    assert abs(bild[ROT] - 128) <= 2 and bild[DIMMER] == 255
    assert show.baue_bild(2.1)[ROT] == 255


def test_aus_zeit_pro_executor(show):
    sequenz_anlegen(show, [cue("A", [{"geraet": "par-1", "helligkeit": 1}])])
    show.pult.belegung_speichern()
    show.pult.einstellungen_setzen(1, aus_zeit_s=4.0)
    show.pult.go(1, 0.0)
    show.baue_bild(0.1)
    show.pult.aus(1, 1.0)
    assert abs(show.baue_bild(3.0)[DIMMER] - 128) <= 1     # nach 2 von 4 s halb
    assert show.baue_bild(5.1)[DIMMER] == 0
    show.pult.einstellungen_setzen(1, aus_zeit_s=0)
    show.pult.go(1, 6.0)
    show.baue_bild(6.1)
    show.pult.aus(1, 7.0)
    assert show.baue_bild(7.0)[DIMMER] == 0


def test_executor_einstellungen_ueber_den_mac(show, pfade):
    show.pult.sequenz_speichern({"name": "S", "cues": [cue("a", [{"geraet": "par-1", "helligkeit": 1}])]})
    client = TestClient(erstelle_app(show))
    client.post("/api/executor/3/belegen", json={"sequenz": "S"})
    r = client.post("/api/executor/3/einstellungen", json={"mischung": "master", "aus_zeit_s": 2.5})
    info = r.json()["executoren"][2]
    assert info["mischung"] == "master" and info["aus_zeit_s"] == 2.5
    r = client.post("/api/executor/3/tasten", json={"tasten": {"oben": "go", "mitte": "flash", "unten": "zurueck"}})
    assert r.json()["executoren"][2]["tasten"]["unten"] == "zurueck"
    r = client.post("/api/executor/3/farbe", json={"farbe": "#3aa55c"})
    assert r.json()["executoren"][2]["farbe"] == "#3aa55c"
    r = client.post("/api/executor/3/taste", json={"taste": "toggle"})
    assert r.json()["executoren"][2]["laeuft"]
    r = client.post("/api/executor/3/taste", json={"taste": "toggle"})
    assert not r.json()["executoren"][2]["laeuft"]
    assert client.post("/api/executor/3/einstellungen", json={"mischung": "quatsch"}).status_code == 400
    assert client.post("/api/executor/3/einstellungen", json={"aus_zeit_s": -1}).status_code == 400
    assert client.post("/api/executor/4/einstellungen", json={"mischung": "master"}).status_code == 400
    neu = Show(pfade)                         # bleibt nach dem Neustart
    assert neu.pult.executor(3).mischung == "master" and neu.pult.executor(3).aus_zeit_s == 2.5
    show.pult.einstellungen_setzen(3, "ueberblenden")
    show.pult.rueckgaengig()                  # Oops nimmt die Einstellung zurück
    assert show.pult.executor(3).mischung == "master"



def test_alte_belegung_wird_master_songs_blenden_ueber(show, pfade):
    """Umwandlung beim Laden (nur im Speicher): Fader ohne Fader-Funktion werden Master, Songs (mit Zeitcode)
    blenden weiter über wie bisher. Die Datei bleibt beim Laden unverändert (Sicherung läuft parallel)."""
    from lichtsteuerung import daten
    show.pult.sequenz_speichern({"name": "Szene", "cues": [cue("a", [{"geraet": "par-1", "helligkeit": 1}])]})
    show.pult.sequenz_speichern({"name": "Hh", "zeitcode": [0.0], "cues": [cue("a", [{"geraet": "par-1", "helligkeit": 1}])]})
    alt = {"executoren": [{"art": "sequenz", "sequenz": "Hh", "fader": 0.0},
                          {"art": "sequenz", "sequenz": "Szene", "fader": 1.0}], "grand": 0.0}
    daten.schreibe_json(pfade.executoren, alt)
    neu = Show(pfade)
    assert neu.pult.executor(1).mischung == "ueberblenden" and neu.pult.executor(2).mischung == "master"
    assert daten.lese_json(pfade.executoren, {}) == alt
    neu.pult.zuweisen(3, "sequenz", "Hh")     # Song neu auf einen Fader: überblenden
    neu.pult.zuweisen(4, "sequenz", "Szene")  # Szene: Master
    assert neu.pult.executor(3).mischung == "ueberblenden" and neu.pult.executor(4).mischung == "master"
    assert daten.lese_json(pfade.executoren, {})["executoren"][1]["mischung"] == "master"


def test_alte_sequenz_bekommt_cue_nummern_nur_im_speicher(show, pfade):
    from lichtsteuerung import daten
    alt = {"name": "Alt", "cues": [cue("a", [{"geraet": "par-1", "helligkeit": 1}]), cue("b", [{"geraet": "par-1", "helligkeit": 0.5}])]}
    datei = pfade.sequenzen / "Alt.json"
    daten.schreibe_json(datei, alt)
    roh = datei.read_bytes()
    sequenz = show.pult.sequenzen.lesen("Alt")
    assert [c["nr"] for c in sequenz["cues"]] == [1, 2] and datei.read_bytes() == roh
    show.pult.cue_aendern("Alt", 2, {"name": "B"})         # beim nächsten Speichern kommen sie in die Datei
    assert [c["nr"] for c in daten.lese_json(datei, {})["cues"]] == [1, 2]


def test_kaputte_cue_nummern_werden_neu_vergeben(show, pfade, caplog):
    import logging
    from lichtsteuerung import daten
    daten.schreibe_json(pfade.sequenzen / "Kaputt.json", {"name": "Kaputt", "cues": [
        dict(cue("a", [{"geraet": "par-1", "helligkeit": 1}]), nr=3), dict(cue("b", [{"geraet": "par-1", "helligkeit": 1}]), nr=2)]})
    with caplog.at_level(logging.INFO):
        assert [c["nr"] for c in show.pult.sequenzen.lesen("Kaputt")["cues"]] == [1, 2]
        show.pult.sequenzen.lesen("Kaputt")
    assert caplog.text.count("neu vergeben") == 1


def test_verschieben_behaelt_die_nummern(show):
    show.pult.sequenz_speichern({"name": "S", "cues": [cue("a", [{"geraet": "par-1", "helligkeit": 1}]),
                                                      cue("b", [{"geraet": "par-1", "helligkeit": 0.5}])]})
    sequenz = show.pult.cue_verschieben("S", 1, 1)
    assert [c["name"] for c in sequenz["cues"]] == ["b", "a"] and [c["nr"] for c in sequenz["cues"]] == [1, 2]


def test_store_mit_nummer_im_song_nicht_einfuegen(show):
    show.pult.sequenz_speichern({"name": "Song", "zeitcode": [0.0, 5.0], "cues": [
        cue("a", [{"geraet": "par-1", "helligkeit": 1}]), cue("b", [{"geraet": "par-1", "helligkeit": 0.5}])]})
    show.pult.programmer.setzen(["par-1"], {"helligkeit": 0.2})
    with pytest.raises(ValueError, match="Song"):
        show.pult.cue_speichern("Song", "neu", 1.0, None, nr=1.5)
    sequenz = show.pult.cue_speichern("Song", "b neu", 1.0, None, nr=2)          # überschreiben geht
    assert len(sequenz["cues"]) == 2 and sequenz["cues"][1]["name"] == "b neu" and sequenz["cues"][1]["nr"] == 2


def test_verzoegerung_pro_cue(show):
    sequenz_anlegen(show, [dict(cue("A", [{"geraet": "par-1", "helligkeit": 1}], zeit=2.0), verzoegerung_s=1.0)])
    show.pult.go(1, 0.0)
    assert show.baue_bild(0.9)[DIMMER] == 0                    # Verzögerung läuft noch
    assert abs(show.baue_bild(2.0)[DIMMER] - 128) <= 1        # 1 s Verzögerung + halbe Zeit
    assert show.baue_bild(3.1)[DIMMER] == 255


def test_ausloeser_folgen_und_zeit(show):
    werte = [{"geraet": "par-1", "helligkeit": 1}]
    sequenz_anlegen(show, [cue("A", werte, zeit=1.0),
                           dict(cue("B", [{"geraet": "par-1", "farbe": "blau"}]), ausloeser="folgen", warten_s=0.5),
                           dict(cue("C", [{"geraet": "par-1", "farbe": "rot"}]), ausloeser="zeit", warten_s=2.0),
                           cue("D", [{"geraet": "par-1", "farbe": "gruen"}])])
    show.pult.go(1, 0.0)
    show.baue_bild(1.4)
    assert show.pult.executor(1).index == 0                    # A: 1 s Zeit + 0,5 s warten
    show.baue_bild(1.6)
    assert show.pult.executor(1).index == 1
    show.baue_bild(3.5)
    assert show.pult.executor(1).index == 1                    # C: 2 s nach dem Start von B
    show.baue_bild(3.7)
    assert show.pult.executor(1).index == 2
    show.baue_bild(20.0)
    assert show.pult.executor(1).index == 2                    # D hat keinen Auslöser: wartet auf Go


def test_alter_folgen_eintrag_gilt_weiter_und_wird_ersetzt(show):
    werte = [{"geraet": "par-1", "helligkeit": 1}]
    sequenz_anlegen(show, [cue("A", werte, folgen=1.0), cue("B", [{"geraet": "par-1", "farbe": "blau"}])])
    show.pult.go(1, 0.0)
    show.baue_bild(1.1)
    assert show.pult.executor(1).index == 1
    sequenz = show.pult.cue_aendern("Show", 2, {"ausloeser": "zeit", "warten_s": 3, "verzoegerung_s": 0.5})
    assert "folgen_s" not in sequenz["cues"][0] or sequenz["cues"][0]["folgen_s"] is None
    assert sequenz["cues"][1]["ausloeser"] == "zeit" and sequenz["cues"][1]["warten_s"] == 3
    assert sequenz["cues"][1]["verzoegerung_s"] == 0.5
    sequenz = show.pult.cue_aendern("Show", 2, {"ausloeser": "go", "verzoegerung_s": 0})
    assert "ausloeser" not in sequenz["cues"][1] and "warten_s" not in sequenz["cues"][1]
    assert "verzoegerung_s" not in sequenz["cues"][1]
    with pytest.raises(ValueError):
        show.pult.cue_aendern("Show", 2, {"ausloeser": "quatsch"})


def test_go_auf_die_eins(show):
    """Go etwas zu früh gedrückt: Der Cue startet genau auf der nächsten Eins (120 BPM: alle 2 s ein Takt)."""
    sequenz_anlegen(show, [cue("A", [{"geraet": "par-1", "helligkeit": 1}]), cue("B", [{"geraet": "par-1", "helligkeit": 0.5}])])
    show.pult.einstellungen_setzen(1, go_auf_eins=True)
    show.baue_bild(0.0)
    show.baue_bild(0.5)
    show.pult.go(1, 0.5)
    assert show.pult.executor(1).index == -1 and show.pult.executor_info(show.pult.executor(1))["wartet"]
    assert show.pult.executor_info(show.pult.executor(1))["wartet_nr"] == "1"
    assert show.baue_bild(1.9)[DIMMER] == 0                     # noch im ersten Takt
    assert show.baue_bild(2.05)[DIMMER] == 255                  # neue Eins: Cue 1 läuft
    show.pult.go(1, 2.5)
    show.pult.go(1, 2.6)                                        # zweites Go: sofort
    assert show.pult.executor(1).index == 1 and not show.pult.executor(1).vorgemerkt
    show.pult.go(1, 2.7)
    show.pult.go(1, 2.8, -1)                                    # Go− hebt das wartende Go auf
    assert show.pult.executor(1).vorgemerkt is None
    show.pult.go(1, 2.9)
    show.pult.aus(1, 3.0)                                       # Aus auch
    show.baue_bild(4.5)
    assert show.pult.executor(1).index == -1
    neu = Show(show.pfade)                                      # Einstellung bleibt nach dem Neustart
    assert neu.pult.executor(1).go_auf_eins


def test_go_auf_die_eins_pro_cue_und_hoechstens_ein_takt(show):
    sequenz_anlegen(show, [cue("A", [{"geraet": "par-1", "helligkeit": 1}]),
                           dict(cue("Drop", [{"geraet": "par-1", "helligkeit": 0.5}]), eins=True)])
    show.baue_bild(0.0)
    show.pult.go(1, 0.0)
    assert show.pult.executor(1).index == 0                     # Cue A ohne „Eins“: sofort
    show.pult.go(1, 0.1)
    assert show.pult.executor(1).index == 0 and show.pult.executor(1).vorgemerkt
    show.pult.effekte.musik_beats = -1e9                        # Takt stimmt nicht mehr: spätestens nach 4 s
    show.pult._vorgemerkte(4.2)
    assert show.pult.executor(1).index == 1
    sequenz = show.pult.cue_aendern("Show", 2, {"eins": False})
    assert "eins" not in sequenz["cues"][1]


def test_go_auf_die_eins_fuer_alle_fader(show):
    """Ein Schalter im GO-Block: Jedes Go wartet auf die nächste Eins, auch ohne Einstellung am Fader."""
    sequenz_anlegen(show, [cue("A", [{"geraet": "par-1", "helligkeit": 1}]), cue("B", [{"geraet": "par-1", "helligkeit": 0.5}])])
    show.pult.einstellung_setzen(go_auf_eins=True)
    assert not show.pult.executor(1).go_auf_eins
    show.baue_bild(0.0)
    show.baue_bild(0.5)
    show.pult.go(1, 0.5)
    assert show.pult.executor(1).vorgemerkt and show.pult.executor(1).index == -1
    assert show.baue_bild(2.05)[DIMMER] == 255
    assert Show(show.pfade).pult.einstellungen["go_auf_eins"] is True          # bleibt nach dem Neustart


def test_bei_ansage_wartet_go_nicht_auf_die_eins(show):
    """Redet jemand (oder Applaus, Stille, Band hat aufgehört), gibt es keinen Takt: Go kommt sofort."""
    import time
    from lichtsteuerung.audio.analyse import Messwerte
    sequenz_anlegen(show, [cue("A", [{"geraet": "par-1", "helligkeit": 1}]), cue("B", [{"geraet": "par-1", "helligkeit": 0.5}])])
    show.pult.einstellungen_setzen(1, go_auf_eins=True)
    show.baue_bild(0.0)
    show.audio.messwerte, show.audio.zeitpunkt = Messwerte(tempo_bpm=120, leise=False, rede=True), time.monotonic()
    show.pult.go(1, 0.5)
    assert show.pult.executor(1).index == 0 and show.pult.executor(1).vorgemerkt is None
    show.audio.messwerte = Messwerte(tempo_bpm=120, leise=False, energie=0.6)    # Musik: wieder warten
    show.pult.go(1, 0.6)
    assert show.pult.executor(1).index == 0 and show.pult.executor(1).vorgemerkt
    show.audio.messwerte = Messwerte(tempo_bpm=120, leise=False, stopp=True)      # Band hört auf: sofort los
    show.pult._vorgemerkte(0.7)
    assert show.pult.executor(1).index == 1 and show.pult.executor(1).vorgemerkt is None


def test_store_fragt_bei_vorhandenem_cue_und_kennt_drei_arten(show):
    from lichtsteuerung.pult import CueExistiert
    p, pult = show.pult.programmer, show.pult
    for nr, hell in ((1, 0.2), (2, 0.4), (3, 0.6)):
        p.setzen(["par-1"], {"helligkeit": hell})
        ergebnis = pult.speichern({"fader": 2}, nr=nr)
        assert ergebnis["nr"] == nr and p.ist_leer()          # Clear nach Store
    assert pult.executor(2).sequenz["name"] == "Sequenz 1" and pult.executor(2).mischung == "master"
    p.setzen(["par-2"], {"farbe": "rot"})
    with pytest.raises(CueExistiert, match="Cue 2"):
        pult.speichern({"fader": 2}, nr=2)
    assert not p.ist_leer()                                      # Frage: nichts gespeichert, nichts geleert
    ergebnis = pult.speichern({"fader": 2}, art="zusammenfuehren", nr=2, leeren=False)
    werte = {w["geraet"]: w for w in ergebnis["cue"]["werte"]}
    assert werte["par-1"]["helligkeit"] == 0.4 and werte["par-2"]["farbe"] == "rot"
    ergebnis = pult.speichern({"fader": 2}, art="einfuegen", nr=3, leeren=False, name="Strophe")
    assert ergebnis["nr"] == 2.5 and ergebnis["index"] == 2 and ergebnis["cue"]["name"] == "Strophe"
    ergebnis = pult.speichern({"fader": 2}, art="ueberschreiben", nr=1, zeit_s=4)
    assert ergebnis["cue"]["werte"] == [{"geraet": "par-2", "farbe": "rot"}] and ergebnis["cue"]["name"] == "Cue 1"
    assert ergebnis["cue"]["zeit_s"] == 4
    assert [c["nr"] for c in ergebnis["sequenz"]["cues"]] == [1, 2, 2.5, 3]
    pult.rueckgaengig()                                          # Oops: Cue 1 und der Programmer kommen zurück
    assert pult.sequenzen.lesen("Sequenz 1")["cues"][0]["werte"][0]["helligkeit"] == 0.2
    assert p.werte == {"par-2": {"farbe": "rot"}}


def test_store_leeren_ist_eine_einstellung(show, pfade):
    show.pult.einstellung_setzen(store_leeren=False)
    show.pult.programmer.setzen(["par-1"], {"helligkeit": 1})
    show.pult.speichern({"sequenz": "S"})
    assert not show.pult.programmer.ist_leer()
    assert Show(pfade).pult.einstellungen["store_leeren"] is False
    with pytest.raises(ValueError):
        show.pult.einstellung_setzen(store_leeren="ja")


def test_cue_kopieren_und_bewegen(show):
    from lichtsteuerung.pult import CueExistiert
    show.pult.sequenz_speichern({"name": "S", "cues": [cue("a", [{"geraet": "par-1", "helligkeit": 1}]),
                                                      cue("b", [{"geraet": "par-1", "helligkeit": 0.5}])]})
    sequenz = show.pult.cue_kopieren("S", 1, 5)
    assert [(c["nr"], c["name"]) for c in sequenz["cues"]] == [(1, "a"), (2, "b"), (5, "a")]
    with pytest.raises(CueExistiert):
        show.pult.cue_kopieren("S", 2, 5)
    sequenz = show.pult.cue_kopieren("S", 2, 5, ueberschreiben=True)
    assert sequenz["cues"][2]["name"] == "b"
    sequenz = show.pult.cue_bewegen("S", 1, 2.5)
    assert [(c["nr"], c["name"]) for c in sequenz["cues"]] == [(2, "b"), (2.5, "a"), (5, "b")]
    with pytest.raises(ValueError, match="Cue 7"):
        show.pult.cue_bewegen("S", 7, 8)
    show.pult.sequenz_speichern({"name": "Song", "zeitcode": [0.0], "cues": [cue("a", [{"geraet": "par-1", "helligkeit": 1}])]})
    with pytest.raises(ValueError, match="Song"):
        show.pult.cue_kopieren("Song", 1, 2)


def test_store_ueber_den_server(show):
    client = TestClient(erstelle_app(show))
    show.pult.programmer.setzen(["par-1"], {"helligkeit": 1})
    antwort = client.post("/api/speichern", json={"fader": 4, "name": "Intro", "zeit_s": 3}).json()
    assert antwort["nr"] == 1 and antwort["cue"]["name"] == "Intro" and antwort["cue"]["zeit_s"] == 3
    assert antwort["status"]["executoren"][3]["sequenz"] == antwort["sequenz"]
    show.pult.programmer.setzen(["par-1"], {"helligkeit": 0.5})
    frage = client.post("/api/speichern", json={"fader": 4, "nr": 1})
    assert frage.status_code == 409 and frage.json()["store_frage"]["nr"] == 1
    assert set(frage.json()["store_frage"]["arten"]) == {"ueberschreiben", "zusammenfuehren", "einfuegen"}
    antwort = client.post("/api/speichern", json={"fader": 4, "nr": 1, "art": "einfuegen"}).json()
    assert antwort["nr"] == 0.5
    name = antwort["sequenz"]
    assert client.post(f"/api/sequenzen/{name}/cue_nr/0.5/kopieren", json={"nach": 3}).status_code == 200
    sequenz = client.post(f"/api/sequenzen/{name}/cue_nr/3/bewegen", json={"nach": 2}).json()
    assert [c["nr"] for c in sequenz["cues"]] == [0.5, 1, 2]
    status = client.post("/api/pult/einstellungen", json={"store_leeren": False}).json()
    assert status["einstellungen"]["store_leeren"] is False
    assert client.post("/api/pult/einstellungen", json={"quatsch": 1}).status_code == 400

# --- Automatik-Fader ---------------------------------------------------------------

def test_automatik_fader_startet_bei_0(pfade):
    from lichtsteuerung import daten
    daten.schreibe_json(pfade.sitzung, {"automatik": True})     # so stand es bis 2.6 in der Sitzung
    neu = Show(pfade)
    assert not neu.automatik_an and neu.pult.automatik_executor().fader == 0.0
    assert neu.pult.status()["automatik"]["art"] == "automatik"


def test_automatik_fader_regelt_den_anteil(show):
    from lichtsteuerung.render import Eigenschaften
    musik = {"par-1": Eigenschaften(helligkeit=0.8, farbe=(1.0, 0.0, 0.0), strobo_hz=5.0, nebel=0.5)}
    show.pult.fader_setzen(98, 0.5, 0.0)
    halb = show.pult._automatik_einmischen(musik)["par-1"]
    assert abs(halb.helligkeit - 0.4) < 1e-9 and halb.farbe == (1.0, 0.0, 0.0) and halb.strobo_hz == 0.0
    assert abs(halb.nebel - 0.25) < 1e-9
    show.pult.fader_setzen(98, 1.0, 0.0)
    assert show.pult._automatik_einmischen(musik)["par-1"].strobo_hz == 5.0
    show.pult.fader_setzen(98, 0.0, 0.0)
    assert show.pult._automatik_einmischen(musik) == {} and not show.automatik_an
    show.pult.flash(98, True, 0.0)            # Flash: so lange gedrückt, Automatik voll
    assert show.automatik_an and show.pult.automatik_anteil() == 1.0
    show.pult.flash(98, False, 0.1)
    assert not show.automatik_an


def test_automatik_auf_einen_fader_legen(show):
    show.pult.automatik_schalten(True)
    show.pult.fader_setzen(98, 0.6, 0.0)
    show.pult.zuweisen(5, "automatik")
    assert show.pult.executor(5).art == "automatik" and show.pult.executor(98) is show.pult.executor(5)
    assert show.pult.executor(5).fader == 0.6                 # der Stand wandert mit: kein Sprung
    show.pult.zuweisen(6, "automatik")                        # nur ein Automatik-Fader
    assert show.pult.executor(5).art is None and show.pult.executor(6).fader == 0.6
    show.pult.taste(6, "toggle", 1.0)
    assert not show.automatik_an
    show.pult.go(6, 1.1)
    assert show.automatik_an and show.pult.executor(6).fader == 1.0
    show.pult.aus(6, 1.2)
    assert not show.automatik_an
    show.pult.programmer.setzen(["par-1"], {"helligkeit": 1})
    with pytest.raises(ValueError):
        show.pult.speichern_auf(6, None)                      # Store auf den Automatik-Fader geht nicht
    show.pult.fader_setzen(6, 0.3, 2.0)
    show.pult.zuweisen(6, None)                               # wieder frei: der versteckte Platz übernimmt
    assert show.pult.executor(98) is show.pult.automatik_platz and show.pult.automatik_platz.fader == 0.3
    info = show.pult.status()["automatik"]
    assert info["name"] == "Automatik" and info["laeuft"] and info["fader"] == 0.3


def test_automatik_schalter_faehrt_den_fader(show):
    client = TestClient(erstelle_app(show))
    assert client.post("/api/automatik", json={"an": True}).json() == {"automatik": True, "fader": 1.0}
    assert client.post("/api/automatik", json={"fader": 0.25}).json() == {"automatik": True, "fader": 0.25}
    assert client.post("/api/automatik", json={"an": True}).json()["fader"] == 0.25   # an bleibt an
    assert client.post("/api/automatik", json={"an": False}).json() == {"automatik": False, "fader": 0.0}
    assert client.post("/api/executor/98/fader", json={"wert": 0.5}).json()["automatik"]["fader"] == 0.5

def test_effekte_im_cue_und_tracking_der_effekte(show):
    sequenz_anlegen(show, [cue("Kreis", [{"gruppe": "Spots", "helligkeit": 1}], [KREIS]),
                           cue("Rot", [{"gruppe": "Spots", "farbe": "rot"}]),
                           cue("Stopp", [], [])])
    show.pult.go(1, 0.0)
    a = kopf(show, show.baue_bild(0.1))["richtung"]
    b = kopf(show, show.baue_bild(0.6))["richtung"]
    assert a != b
    show.pult.go(1, 1.0)                     # Cue 2 hat keine Effekte: Der Kreis läuft weiter
    a = kopf(show, show.baue_bild(1.1))["richtung"]
    b = kopf(show, show.baue_bild(1.6))["richtung"]
    assert a != b and kopf(show, show.baue_bild(1.7))["farbe"] == [1, 0, 0]
    show.pult.go(1, 2.0)                     # Cue 3 setzt "effekte": [] und hält an
    a = kopf(show, show.baue_bild(2.1))["richtung"]
    assert kopf(show, show.baue_bild(2.6))["richtung"] == a


def test_programmer_als_cue_speichern_und_wieder_laden(show):
    p = show.pult.programmer
    p.setzen(["kopf-1", "kopf-2"], {"helligkeit": 1, "farbe": "rot", "gobo": "Rot"})
    p.effekt_dazu(KREIS)
    sequenz = show.pult.cue_speichern("Weihnachten", "Rot dreht", 2.0, None)
    assert sequenz["cues"][0]["effekte"][0]["art"] == "kreis"
    assert pruefe_cue(sequenz["cues"][0], show.patch, show.positionen) == []
    p.leeren()
    p.aus_cue(sequenz["cues"][0], show.patch)
    assert p.werte["kopf-2"]["farbe"] == "rot" and p.effekte[0]["art"] == "kreis"


def test_leerer_programmer_laesst_sich_nicht_speichern(show):
    with pytest.raises(ValueError):
        show.pult.cue_speichern("X", "leer", 1.0, None)


def test_cue_ueberschreiben(show):
    show.pult.programmer.setzen(["par-1"], {"helligkeit": 1})
    show.pult.cue_speichern("S", "eins", 1, None)
    show.pult.programmer.setzen(["par-1"], {"helligkeit": 0.3})
    sequenz = show.pult.cue_speichern("S", "eins neu", 1, None, nummer=1)
    assert len(sequenz["cues"]) == 1 and sequenz["cues"][0]["werte"][0]["helligkeit"] == 0.3



def test_effekte_laufen_nach_store_weiter(show):
    """3.12.: Jeder gespeicherte Cue hielt alle Effekte an. Jetzt tracken Effekte wie am Pult."""
    p = show.pult.programmer
    p.setzen(["kopf-1", "kopf-2"], {"helligkeit": 1})
    p.effekt_dazu(KREIS)
    show.pult.cue_speichern("Song", "Kreis", 0.0, None)
    p.leeren()
    p.setzen(["kopf-1", "kopf-2"], {"farbe": "rot"})
    sequenz = show.pult.cue_speichern("Song", "Rot", 0.0, None)
    assert "effekte" not in sequenz["cues"][1]
    show.pult.executor(1).belegen(show.pult.sequenzen.lesen("Song"))
    show.pult.go(1, 0.0)
    show.pult.go(1, 1.0)                     # Cue 2 wurde ohne Effekte gespeichert: Der Kreis läuft weiter
    a = kopf(show, show.baue_bild(1.1))["richtung"]
    b = kopf(show, show.baue_bild(1.6))["richtung"]
    assert a != b and kopf(show, show.baue_bild(1.7))["farbe"] == [1, 0, 0]


def test_store_fuehrt_effekte_zusammen(show):
    p = show.pult.programmer
    farbwechsel = {"art": "farbwechsel", "ziel": {"gruppe": "Farb-PARs"}, "farben": ["rot", "blau"], "tempo": 120}
    p.setzen(["kopf-1"], {"helligkeit": 1})
    p.effekt_dazu(KREIS)
    show.pult.cue_speichern("Song", "Kreis", 0.0, None)
    p.leeren()
    p.effekt_dazu(farbwechsel)
    sequenz = show.pult.cue_speichern("Song", "Farben dazu", 0.0, None)
    assert [e["art"] for e in sequenz["cues"][1]["effekte"]] == ["kreis", "farbwechsel"]
    p.leeren()
    acht = dict(KREIS, art="acht")           # gleiche Sorte (Bewegung) auf denselben Geräten ersetzt den Kreis
    p.effekt_dazu(acht)
    sequenz = show.pult.cue_speichern("Song", "Acht", 0.0, None)
    assert [e["art"] for e in sequenz["cues"][2]["effekte"]] == ["farbwechsel", "acht"]
    p.leeren()
    p.setzen(["par-1"], {"helligkeit": 0})
    sequenz = show.pult.cue_speichern("Song", "Stopp", 0.0, None, effekte_stoppen=True)
    assert sequenz["cues"][3]["effekte"] == []
    p.leeren()
    p.effekt_dazu(farbwechsel)               # Überschreiben von Cue 2 schaut nur auf Cue 1 davor
    sequenz = show.pult.cue_speichern("Song", "Neu 2", 0.0, None, nummer=2)
    assert [e["art"] for e in sequenz["cues"][1]["effekte"]] == ["kreis", "farbwechsel"]


def test_update_fuegt_effekt_zu_getrackten_dazu(show):
    sequenz_anlegen(show, [cue("Kreis", [{"gruppe": "Spots", "helligkeit": 1}], [KREIS]),
                           cue("Rot", [{"gruppe": "Spots", "farbe": "rot"}])])
    show.pult.go(1, 0.0)
    show.pult.go(1, 1.0)
    show.pult.programmer.effekt_dazu({"art": "farbwechsel", "ziel": {"gruppe": "Farb-PARs"}, "farben": ["rot", "blau"]})
    sequenz = show.pult.aktualisieren(1)
    assert [e["art"] for e in sequenz["cues"][1]["effekte"]] == ["kreis", "farbwechsel"]

def test_cue_ueberlebt_den_geraetetausch(show):
    sequenz_anlegen(show, [cue("Rot", [{"gruppe": "Farb-PARs", "farbe": "rot", "helligkeit": 1}])])
    show.patch.tauschen("par-1", "test/par", "4")
    show.aufbauen()
    show.pult.go(1, 0.0)
    bild = show.baue_bild(0.1)
    assert bild[0] == 255 and bild[3] == 255      # Rot und Dimmer an den neuen Stellen


def test_belegung_bleibt_nach_neustart(show, pfade):
    sequenz_anlegen(show, [cue("A", [{"geraet": "par-1", "helligkeit": 1}])])
    show.pult.belegung_speichern()
    neu = Show(pfade)
    assert neu.pult.executor(1).sequenz["name"] == "Show" and neu.pult.executor(1).index == -1


def test_kaputte_sequenz_wird_abgelehnt(show):
    with pytest.raises(ValueError):
        show.pult.sequenz_speichern({"name": "x", "cues": [cue("a", [{"gruppe": "Gibtsnicht", "helligkeit": 1}])]})


def test_automatik_aus_macht_dunkel_automatik_an_bringt_grundlicht(show):
    assert show.baue_bild(0.0)[DIMMER] == 0
    show.automatik_an = True
    assert show.baue_bild(0.1)[DIMMER] > 0


# --- Profil-Entwürfe gehen weiter nur über Vorschau und Übernehmen ---------------

PROFIL = {"name": "KI-Profil", "palette": ["rot"], "max_helligkeit": 0.5, "bewegung": "aus",
          "beat_reaktion": 0.5, "strobo": "aus", "hazer": False,
          "grundlicht": {"werte": [{"gruppe": "Farb-PARs", "farbe": "rot", "helligkeit": 0.3}]}}


def test_profil_entwurf_geht_nicht_live_und_wird_erst_beim_uebernehmen_gespeichert(show):
    vorher = show.baue_bild(0.0)
    show.vorschau.entwurf_setzen("profil", PROFIL)
    assert show.baue_bild(0.1) == vorher and "KI-Profil" not in show.profile.namen()
    show.vorschau.uebernehmen()
    assert "KI-Profil" in show.profile.namen() and show.profil["name"] != "KI-Profil"


def test_kaputter_profil_entwurf(show):
    with pytest.raises(ValueError):
        show.vorschau.entwurf_setzen("profil", {**PROFIL, "palette": []})


# --- Über den Server ----------------------------------------------------------------

def test_ablauf_ueber_den_server(show):
    with TestClient(erstelle_app(show)) as client:
        info = client.get("/api/pult").json()
        koepfe = [g for g in info["geraete"] if g["beweglich"]]
        assert len(koepfe) == 2 and koepfe[0]["farbe"] == "rad" and info["effekte"]["kreis"] == "Kreis"
        assert client.post("/api/programmer/werte", json={"geraete": [], "werte": {"helligkeit": 1}}).status_code == 400
        assert client.post("/api/programmer/werte", json={"geraete": ["par-1"], "werte": {"helligkeit": 7}}).status_code == 400
        client.post("/api/programmer/werte", json={"geraete": ["par-1", "par-2"], "werte": {"helligkeit": 1, "farbe": "rot"}})
        client.post("/api/programmer/effekt", json={**KREIS})
        sequenz = client.post("/api/sequenzen/Weihnachten/speichern", json={"cue_name": "Rot", "zeit_s": 1}).json()
        assert sequenz["cues"][0]["name"] == "Rot"
        client.post("/api/programmer/leeren")
        client.post("/api/executor/1/belegen", json={"sequenz": "Weihnachten"})
        assert client.post("/api/go/plus").json()["executoren"][0]["index"] == 0
        assert client.post("/api/executor/1/fader", json={"wert": 0.5}).json()["executoren"][0]["fader"] == 0.5
        assert client.post("/api/executor/1/aus").json()["executoren"][0]["index"] == -1
        assert client.post("/api/executor/9/go").status_code == 400
        assert client.post("/api/sequenzen/Weihnachten/cue/1/laden").json()["programmer"]["effekte"]
        assert client.delete("/api/sequenzen/Weihnachten").json()["sequenzen"] == []


def test_wechsel_vom_publikum_auf_die_buehne_schwenkt_nie_durch_die_koepfe(show):
    publikum = {"art": "publikum", "ziel": {"gruppe": "Spots"}, "groesse": 1.0, "tempo": 120, "beats": 8}
    sequenz_anlegen(show, [cue("Oben", [{"gruppe": "Spots", "helligkeit": 1}], [publikum], zeit=0),
                           cue("Bühne", [{"gruppe": "Spots", "position": "Mitte"}], [], zeit=3.0)])
    show.pult.go(1, 0.0)
    for i in range(40):
        show.baue_bild(i / 40)
    show.pult.go(1, 1.0)
    for i in range(200):
        show.baue_bild(1.0 + i / 40)
        assert not any("Sperrzone" in m for m in show.meldungen)
    assert kopf(show, show.baue_bild(7.0))["hell"] == 1


# --- Neue Tastenarten: Temp, Pause, Anfang ---------------------------------------------------------------

def _zwei_cues(show, zeit=4.0):
    show.pult.sequenz_speichern({"name": "Z", "cues": [
        cue("a", [{"geraet": "par-1", "helligkeit": 1}], zeit=0.0),
        cue("b", [{"geraet": "par-1", "helligkeit": 0.0}], zeit=zeit)]})
    show.pult.zuweisen(1, "sequenz", "Z")


def test_temp_nur_solange_gedrueckt_und_mit_seinem_fader(show):
    _zwei_cues(show)
    p = show.pult
    p.executor(1).fader = 0.5
    p.taste(1, "temp", 0.0, an=True)
    bild = show.baue_bild(0.1)
    assert p.executor(1).index == 0 and bild[DIMMER] == round(0.5 * 255)     # sein Fader, nicht 100 % wie Flash
    p.taste(1, "temp", 0.2, an=False)
    assert p.executor(1).index == -1
    p.go(1, 1.0)                                         # läuft schon: Temp schaltet beim Loslassen nicht aus
    p.taste(1, "temp", 1.1, an=True)
    p.taste(1, "temp", 1.2, an=False)
    assert p.executor(1).index == 0


def test_haengende_temp_taste_geht_von_selbst_los(show):
    from lichtsteuerung.pult import FLASH_MAX_S
    _zwei_cues(show)
    show.pult.taste(1, "temp", 0.0, an=True)
    show.baue_bild(FLASH_MAX_S + 1)
    assert show.pult.executor(1).index == -1


def test_pause_haelt_die_ueberblendung_an(show):
    _zwei_cues(show, zeit=4.0)
    p = show.pult
    p.go(1, 0.0)
    show.baue_bild(0.5)
    p.go(1, 1.0)                                         # Cue b blendet 4 s auf 0
    assert show.baue_bild(3.0)[DIMMER] == round(0.5 * 255)
    p.taste(1, "pause", 3.0)
    assert p.executor_info(p.executor(1))["pausiert"]
    assert show.baue_bild(10.0)[DIMMER] == round(0.5 * 255)                   # steht
    p.taste(1, "pause", 10.0)                                                  # weiter, wo es stand
    assert show.baue_bild(11.0)[DIMMER] == round(0.25 * 255)
    assert show.baue_bild(12.5)[DIMMER] == 0


def test_pause_haelt_auch_folgen_an(show):
    show.pult.sequenz_speichern({"name": "F", "cues": [
        cue("a", [{"geraet": "par-1", "helligkeit": 1}], zeit=0.0, folgen=1.0),
        cue("b", [{"geraet": "par-1", "helligkeit": 0.2}], zeit=0.0)]})
    show.pult.zuweisen(1, "sequenz", "F")
    show.pult.go(1, 0.0)
    show.pult.pause(1, 0.5)
    show.baue_bild(5.0)
    assert show.pult.executor(1).index == 0
    show.pult.pause(1, 5.0)
    show.baue_bild(5.6)
    assert show.pult.executor(1).index == 1


def test_anfang_springt_zu_cue_1(show):
    _zwei_cues(show, zeit=0.0)
    p = show.pult
    p.go(1, 0.0)
    p.go(1, 0.5)
    assert p.executor(1).index == 1
    p.taste(1, "anfang", 1.0)
    assert p.executor(1).index == 0


def test_ipad_laesst_temp_beim_abbruch_los(show):
    from lichtsteuerung import aktionen
    _zwei_cues(show)
    sitzung = aktionen.Sitzung(show)
    aktionen.taste(show, {"nr": 1, "taste": "temp", "an": True}, sitzung)
    assert show.pult.executor(1).index == 0 and sitzung.temps == {1}
    aktionen.loslassen(show, sitzung)
    assert show.pult.executor(1).index == -1


def test_blende_zeigt_wie_weit_die_ueberblendung_ist(show, monkeypatch):
    """Für den Balken unter dem Cue (Mac und iPad): 0 bis 1, steht bei Pause."""
    from lichtsteuerung import pult as pult_modul
    _zwei_cues(show, zeit=4.0)
    p = show.pult
    uhr = [0.0]
    monkeypatch.setattr(pult_modul.time, "monotonic", lambda: uhr[0])
    p.go(1, 0.0)
    assert p.executor_info(p.executor(1))["blende"] == 1.0          # Cue a hat Zeit 0
    p.go(1, 1.0)
    uhr[0] = 2.0
    assert p.executor_info(p.executor(1))["blende"] == 0.25
    p.taste(1, "pause", 2.0)
    uhr[0] = 9.0
    assert p.executor_info(p.executor(1))["blende"] == 0.25          # Pause: Balken steht


def test_seiten_namen_bleiben_gespeichert(show, pfade):
    p = show.pult
    p.seite_benennen(2, "  Band   live ")
    assert p.status()["seiten_namen"][:2] == ["", "Band live"]
    p.seite_benennen(3, "x" * 40)
    assert len(p.seiten_namen[2]) == 16                    # kurz: steht auf kleinen Knöpfen
    with pytest.raises(ValueError, match="Seite 9"):
        p.seite_benennen(9, "Zu weit")
    assert Show(pfade).pult.seiten_namen[1] == "Band live"
    p.seite_benennen(2, "")
    assert Show(pfade).pult.seiten_namen[1] == ""


def test_seiten_namen_ueber_befehlszeile_server_und_ipad(show):
    from lichtsteuerung import aktionen
    with TestClient(erstelle_app(show)) as client:
        assert client.post("/api/befehl", json={"text": "Label Seite 2 Chor"}).status_code == 200
        assert show.pult.seiten_namen[1] == "Chor"
        status = client.post("/api/pult/seite/name", json={"seite": 3, "name": "Rede"}).json()
        assert status["seiten_namen"][2] == "Rede"
    aktionen.ausfuehren(show, "seite_name", {"seite": 1, "name": "Band"}, aktionen.Sitzung(show))
    aktionen.ausfuehren(show, "seite", {"seite": 4}, aktionen.Sitzung(show))
    assert show.pult.seiten_namen[0] == "Band" and show.pult.seite == 4
