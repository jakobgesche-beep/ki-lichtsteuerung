"""Phaser, Formen, Speed-Master, MAtricks und Pools – wie am Profi-Pult."""
import json

import pytest

from lichtsteuerung import matricks as mx
from lichtsteuerung.buehne import Buehne
from lichtsteuerung.patch import Patch
from lichtsteuerung.phaser import (BEWEGUNGS_ARTEN, EFFEKT_ARTEN, FORM_GRUPPEN, Effekte, effekte_zusammenfuehren,
                                   pruefe_effekt)
from lichtsteuerung.pools import Pools
from lichtsteuerung.render import Eigenschaften
from lichtsteuerung.show import Show
from lichtsteuerung.speed import SpeedMasters

PARS = ["par-1", "par-2", "par-3", "par-4"]


@pytest.fixture
def welt(pfade, katalog):
    patch = Patch(pfade.fixtures, katalog)
    patch.hinzufuegen("test/par", "6", 4, "PAR 1-4", gruppen=["PARs"])
    patch.hinzufuegen("test/kopf", "7", 2, "Kopf 1-2", gruppen=["Spots"])
    patch.speichern()
    buehne = Buehne(pfade.stage)
    for geraet, x in (("kopf-1", -1.4), ("kopf-2", 1.4)):
        buehne.setze_geraet(geraet, {"ort": "traverse", "x": x, "y": 2, "z": 3.9, "montage": "haengend",
                                     "drehung_grad": 180})
    buehne.speichern()
    return patch, buehne


@pytest.fixture
def effekte(welt):
    patch, buehne = welt
    return Effekte(patch, buehne, {"Mitte": {"x": 0, "y": 3, "z": 0.8}})


def _an(effekte, effekt, beats, geraete=PARS):
    effekte.musik_beats = beats
    zustand = {g: Eigenschaften(helligkeit=1.0, pan=0.0, tilt=0.0) for g in geraete}
    return effekte.anwenden(effekt, zustand)


def _hell(ergebnis, geraete=PARS):
    return [round(ergebnis[g].helligkeit, 3) for g in geraete]


# --- MAtricks --------------------------------------------------------------------------------------------

def test_matricks_ohne_alles_von_vorn_nach_hinten():
    assert mx.stellen(5) == [0, 0.25, 0.5, 0.75, 1]
    assert mx.stellen(1) == [0.0] and mx.stellen(0) == []


def test_matricks_blocks_groups_wings():
    assert mx.stellen(8, {"blocks": 2}) == pytest.approx([0, 0, 1 / 3, 1 / 3, 2 / 3, 2 / 3, 1, 1])
    assert mx.stellen(6, {"groups": 2}) == [0, 1, 0, 1, 0, 1]
    assert mx.stellen(8, {"wings": 2}) == pytest.approx([0, 1 / 3, 2 / 3, 1, 1, 2 / 3, 1 / 3, 0])


def test_matricks_interleave_mit_und_ohne_teil():
    assert mx.stellen(6, {"interleave": 2, "teil": 1}) == [0, None, 0.5, None, 1, None]
    assert mx.stellen(6, {"interleave": 2, "teil": 2}) == [None, 0, None, 0.5, None, 1]
    assert mx.stellen(6, {"interleave": 2}) == [0, 0, 0.5, 0.5, 1, 1]       # jede Spalte für sich


def test_matricks_shuffle_ist_immer_dieselbe_zufalls_reihenfolge():
    a, b = mx.stellen(8, {"shuffle": 3}), mx.stellen(8, {"shuffle": 3})
    assert a == b and sorted(a) == mx.stellen(8) and a != mx.stellen(8)


def test_matricks_next_prev_und_anzeige():
    m = {"interleave": 3}
    m = mx.weiter(m)
    assert m["teil"] == 1
    assert mx.weiter(mx.weiter(m))["teil"] == 3 and mx.weiter(mx.weiter(mx.weiter(m)))["teil"] == 1
    assert mx.weiter(m, -1)["teil"] == 3
    assert mx.kurz({"interleave": 2, "teil": 1, "wings": 2}) == "I2.1 W2"
    assert mx.verteilen(0, 100, 0.25) == 25 and mx.verteilen("rot", "blau", 0.5) == "rot"


def test_matricks_pruefung():
    assert mx.pruefe({"wings": 2, "blocks": 3}) == []
    assert mx.pruefe({"wings": "zwei"}) and mx.pruefe({"teil": 1}) and mx.pruefe({"interleave": 2, "teil": 3})
    assert mx.pruefe({"farbe": 1})


# --- Speed-Master ------------------------------------------------------------------------------------------

def test_speed_master_1_folgt_der_musik_die_anderen_haben_feste_bpm():
    sm = SpeedMasters()
    assert sm[1].quelle == "musik" and all(sm[n].quelle == "fest" for n in range(2, 6))
    sm.takt(1.0, 0.0, 2.0)
    assert sm[1].stand(2.0) == pytest.approx(2.0) and sm[2].stand(2.0) == pytest.approx(2.0)   # 120 BPM: 2 Beats
    with pytest.raises(ValueError):
        sm[6]


def test_speed_master_tap_learn_und_faktor_ohne_sprung():
    sm = SpeedMasters()[3]
    for t in (0.0, 0.5, 1.0, 1.5):
        sm.tap(t, 0.0)
    assert sm.bpm == pytest.approx(120.0)
    sm.takt(10.0, 0.0, 0.0)
    vorher = sm.stand(0.0)
    sm.faktor_setzen(2.0, 0.0)
    assert sm.stand(0.0) == pytest.approx(vorher)
    sm.takt(1.0, 0.0, 0.0)
    assert sm.stand(0.0) == pytest.approx(vorher + 4.0)                 # 120 BPM mal 2


def test_speed_master_stopp_und_wechsel_der_quelle_springen_nicht():
    sm = SpeedMasters()[1]
    sm.faktor_setzen(2.0, 10.0)
    stand = sm.stand(10.0)
    sm.stopp = True
    sm.takt(1.0, 10.0, 12.0)
    assert sm.stand(12.0) == pytest.approx(stand)
    sm.stopp = False
    sm.quelle_setzen("fest", 12.0)
    assert sm.stand(12.0) == pytest.approx(stand)
    with pytest.raises(ValueError):
        sm.bpm_setzen(400, 12.0)


def test_speed_master_am_pult_gespeichert_und_mit_fader(pfade, katalog, welt):
    show = Show(pfade)
    pult = show.pult
    pult.speed_setzen(2, bpm=128, name="Strophe")
    pult.speed_setzen(3, faktor=0.5)
    pult.zuweisen(5, "tempo", "2")
    pult.fader_setzen(5, 0.75, 0.0)
    assert pult.speed[2].faktor == pytest.approx(2.0)
    assert pult.executor_info(pult.executor(5))["name"] == "Speed 2"
    datei = json.loads((pfade.executoren if hasattr(pfade, "executoren") else pult.belegung_pfad).read_text())
    eintraege = {e["nr"]: e for e in datei["speed"]}
    assert eintraege[2]["bpm"] == 128 and eintraege[2]["name"] == "Strophe" and eintraege[3]["faktor"] == 0.5
    neu = Show(pfade).pult
    assert neu.speed[2].bpm == 128 and neu.speed[3].grund == 0.5 and neu.executor(5).speed_nr == 2


def test_phaser_laeuft_auf_seinem_speed_master(effekte):
    effekte.speed[2].bpm_setzen(60, 0.0)                              # 1 Beat pro Sekunde
    effekt = {"schritte": [{"helligkeit": 1.0}, {"helligkeit": 0.0}], "uebergang": "sprung", "speed": 2,
              "beats": 2, "ziel": {"geraete": ["par-1"]}}
    zustand = {"par-1": Eigenschaften(helligkeit=1.0)}
    effekte.takt(0.5, 120.0)
    assert effekte.anwenden(effekt, zustand)["par-1"].helligkeit == 1.0
    effekte.takt(1.0, 120.0)                                          # 1,5 Beats: zweiter Schritt
    assert effekte.anwenden(effekt, zustand)["par-1"].helligkeit == 0.0


# --- Formen -------------------------------------------------------------------------------------------------

def test_alle_formen_haben_eine_gruppe():
    assert sorted(a for liste in FORM_GRUPPEN.values() for a in liste) == sorted(EFFEKT_ARTEN)


def test_dimmer_chase_eine_lampe_nach_der_anderen(effekte):
    effekt = {"art": "dimmer_chase", "ziel": {"gruppe": "PARs"}, "beats": 4}
    for stelle, an in ((0.5, 0), (1.5, 1), (2.5, 2), (3.5, 3)):
        hell = _hell(_an(effekte, effekt, stelle))
        assert hell.count(1.0) == 1 and hell.count(0.0) == 3 and hell[an] == 1.0, (stelle, hell)


def test_breite_macht_den_chase_laenger(effekte):
    effekt = {"art": "dimmer_chase", "ziel": {"gruppe": "PARs"}, "beats": 4, "breite": 0.5}
    assert _hell(_an(effekte, effekt, 0.5)).count(1.0) == 2


def test_regenbogen_gobo_wechsel_zoom_pump(effekte):
    farben = [e.farbe for e in _an(effekte, {"art": "regenbogen", "ziel": {"gruppe": "PARs"}}, 0.0).values()]
    assert len(set(farben)) == 4
    zoom = [_an(effekte, {"art": "zoom_pump", "ziel": {"gruppe": "PARs"}, "groesse": 1.0}, b)["par-1"].zoom
            for b in (0.0, 2.0)]
    assert zoom[0] == pytest.approx(0.0) and zoom[1] == pytest.approx(1.0)
    gobos = {_an(effekte, {"art": "gobo_wechsel", "ziel": {"gruppe": "PARs"}, "gobos": ["A", "B"]}, b)["par-1"].gobo
             for b in (0.5, 2.5)}
    assert gobos == {"A", "B"}


def test_welle_und_zufall_bewegen_jeden_kopf_anders(effekte):
    for art in ("welle", "zufall"):
        ergebnis = _an(effekte, {"art": art, "ziel": {"gruppe": "Spots"}, "groesse": 0.5}, 1.0, ["kopf-1", "kopf-2"])
        assert ergebnis["kopf-1"].tilt is not None
        assert (ergebnis["kopf-1"].pan, ergebnis["kopf-1"].tilt) != (ergebnis["kopf-2"].pan, ergebnis["kopf-2"].tilt)
    assert {"welle", "zufall"} <= BEWEGUNGS_ARTEN


def test_richtung_zurueck_und_pendel(effekte):
    vor = {"art": "dimmer_chase", "ziel": {"gruppe": "PARs"}, "beats": 4}
    zurueck = {**vor, "richtung": "zurueck"}
    assert [_hell(_an(effekte, vor, b)).index(1.0) for b in (0.5, 1.5, 2.5, 3.5)] == [0, 1, 2, 3]
    assert [_hell(_an(effekte, zurueck, b)).index(1.0) for b in (0.5, 1.5, 2.5, 3.5)] == [3, 2, 1, 0]
    pendel = {"schritte": [{"helligkeit": 0.0}, {"helligkeit": 1.0}], "uebergang": "linear", "richtung": "pendel",
              "ziel": {"geraete": ["par-1"]}, "beats": 4}
    werte = [_an(effekte, pendel, b, ["par-1"])["par-1"].helligkeit for b in (0.0, 2.0, 4.0, 6.0, 8.0)]
    assert werte == pytest.approx([0.0, 0.5, 1.0, 0.5, 0.0])                 # hin und zurück, ohne Sprung


def test_alte_effekte_rechnen_wie_in_3_4(effekte):
    """Ohne die neuen Felder: dieselbe Phase wie früher (verteilung · Nummer / Anzahl)."""
    effekt = {"art": "dimmer_welle", "ziel": {"gruppe": "PARs"}, "verteilung": 0.5, "tiefe": 1.0}
    hell = _hell(_an(effekte, effekt, 1.0))
    import math
    erwartet = [round(1 - (0.5 - 0.5 * math.sin(2 * math.pi * ((0.25 + 0.5 * n / 4) % 1))), 3) for n in range(4)]
    assert hell == erwartet


# --- Phaser mit Schritten ------------------------------------------------------------------------------------

def test_phaser_schritte_sprung_und_linear(effekte):
    sprung = {"schritte": [{"helligkeit": 1.0}, {"helligkeit": 0.2}], "uebergang": "sprung",
              "ziel": {"geraete": ["par-1"]}, "beats": 4}
    assert _an(effekte, sprung, 1.0, ["par-1"])["par-1"].helligkeit == 1.0
    assert _an(effekte, sprung, 3.0, ["par-1"])["par-1"].helligkeit == 0.2
    linear = {**sprung, "uebergang": "linear"}
    assert _an(effekte, linear, 1.0, ["par-1"])["par-1"].helligkeit == pytest.approx(0.6)


def test_phaser_farbe_und_uebergang_pro_schritt(effekte):
    phaser = {"schritte": [{"farbe": "rot", "uebergang": "sprung"}, {"farbe": "blau"}], "ziel": {"geraete": ["par-1"]},
              "beats": 4, "uebergang": "linear"}
    assert _an(effekte, phaser, 1.0, ["par-1"])["par-1"].farbe == (1.0, 0.0, 0.0)          # Sprung: bleibt rot
    assert _an(effekte, phaser, 3.0, ["par-1"])["par-1"].farbe == pytest.approx((0.5, 0.0, 0.5))   # linear zurück


def test_phaser_relativ_auf_die_grundstellung(effekte):
    phaser = {"schritte": [{"pan": -10, "tilt": 0}, {"pan": 10, "tilt": 0}], "uebergang": "sprung",
              "ziel": {"geraete": ["kopf-1"]}, "beats": 4, "groesse": 0.5}
    effekte.musik_beats = 3.0
    ergebnis = effekte.anwenden(phaser, {"kopf-1": Eigenschaften(helligkeit=1, pan=20.0, tilt=-30.0)})
    assert ergebnis["kopf-1"].pan == pytest.approx(25.0) and ergebnis["kopf-1"].tilt == pytest.approx(-30.0)


def test_phase_von_bis_und_wings(effekte):
    phaser = {"schritte": [{"helligkeit": 1.0}, {"helligkeit": 0.0}], "uebergang": "sprung",
              "ziel": {"gruppe": "PARs"}, "beats": 4, "phase": [0, 360]}
    assert _hell(_an(effekte, phaser, 0.0)) == [1.0, 0.0, 0.0, 1.0]          # ganzer Kreis: gleichmäßig verteilt
    gespiegelt = {**phaser, "matricks": {"wings": 2}, "phase": [0, 180]}
    hell = _hell(_an(effekte, gespiegelt, 1.5))
    assert hell[0] == hell[3] and hell[1] == hell[2]


def test_interleave_nur_jedes_zweite_geraet(effekte):
    phaser = {"schritte": [{"helligkeit": 0.0}], "ziel": {"gruppe": "PARs"}, "matricks": {"interleave": 2, "teil": 1}}
    assert _hell(_an(effekte, phaser, 0.0)) == [0.0, 1.0, 0.0, 1.0]


def test_phaser_aus_dem_pool_aendert_sich_mit(effekte):
    effekte.pool["3"] = {"nr": 3, "name": "Blinken", "schritte": [{"helligkeit": 0.0}]}
    verweis = {"phaser": "3", "ziel": {"geraete": ["par-1"]}}
    assert _an(effekte, verweis, 0.0, ["par-1"])["par-1"].helligkeit == 0.0
    effekte.pool["3"]["schritte"] = [{"helligkeit": 0.4}]
    assert _an(effekte, verweis, 0.0, ["par-1"])["par-1"].helligkeit == 0.4
    del effekte.pool["3"]
    assert _an(effekte, verweis, 0.0, ["par-1"])["par-1"].helligkeit == 1.0      # gelöscht: tut nichts


def test_xyz_schritte_ueber_dem_publikum_werden_sicher_angehoben(pfade, katalog):
    patch = Patch(pfade.fixtures, katalog)
    patch.hinzufuegen("test/kopf", "7", 2, "Kopf 1-2", gruppen=["Spots"])
    patch.speichern()
    buehne = Buehne(pfade.stage)
    for geraet, x in (("kopf-1", -1.4), ("kopf-2", 1.4)):
        buehne.setze_geraet(geraet, {"ort": "traverse", "x": x, "y": 2, "z": 3.9, "montage": "haengend",
                                     "drehung_grad": 180})
    buehne.speichern()
    show = Show(pfade)
    show.automatik_an = False
    show.profil = {**show.profil, "max_helligkeit": 1.0}
    pub = show.buehne.publikum
    mitten_rein = {"x": 0.0, "y": (pub["y_von_m"] + pub["y_bis_m"]) / 2, "z": 1.0}       # mitten in die Leute
    show.pult.programmer.setzen(["kopf-1", "kopf-2"], {"helligkeit": 1})
    show.pult.programmer.effekt_dazu({"schritte": [{"punkt": mitten_rein}, {"punkt": {"x": 2, "y": 3, "z": 0.8}}],
                                      "ziel": {"gruppe": "Spots"}, "beats": 2, "tempo": 120})
    sperre = []
    for i in range(80):
        show.baue_bild(10 + i / 40)
        sperre += [m for m in show.meldungen if "Sperrzone" in m]
        assert show.letzter_zustand["kopf-1"].tilt is not None
    assert sperre == []


# --- Zusammenführen und Prüfen ----------------------------------------------------------------------------

def test_neuer_bewegungs_phaser_ersetzt_den_kreis_aber_nicht_das_dimmen():
    kreis = {"art": "kreis", "ziel": {"gruppe": "Spots"}}
    welle = {"art": "dimmer_welle", "ziel": {"gruppe": "Spots"}}
    pan = {"schritte": [{"pan": 10}, {"pan": -10}], "ziel": {"gruppe": "Spots"}}
    ergebnis = effekte_zusammenfuehren([kreis, welle], [pan])
    assert welle in ergebnis and pan in ergebnis and kreis not in ergebnis
    pool = {"2": {"nr": 2, "name": "Farben", "schritte": [{"farbe": "rot"}, {"farbe": "gelb"}]}}
    farbe = {"art": "farbwechsel", "ziel": {"gruppe": "Spots"}}
    assert effekte_zusammenfuehren([farbe], [{"phaser": "2", "ziel": {"gruppe": "Spots"}}], pool) == \
        [{"phaser": "2", "ziel": {"gruppe": "Spots"}}]


@pytest.mark.parametrize("effekt", [
    {"art": "kreis", "schritte": [{"pan": 1}]},
    {"schritte": []},
    {"schritte": [{"helligkeit": 2}]},
    {"schritte": [{"blinken": 1}]},
    {"schritte": [{"pan": 1, "uebergang": "wackeln"}]},
    {"art": "kreis", "speed": 9},
    {"art": "kreis", "phase": [0]},
    {"art": "kreis", "richtung": "seitwaerts"},
    {"art": "kreis", "breite": 0},
    {"art": "kreis", "matricks": {"wings": -1}},
    {"art": "kreis", "relativ": ["farbe"]},
])
def test_pruefung_findet_fehler(effekt):
    assert pruefe_effekt({**effekt, "ziel": {"gruppe": "Spots"}}, ["Spots"], [])


def test_pruefung_laesst_gute_phaser_durch():
    gut = {"schritte": [{"pan": -20, "tilt": 5, "uebergang": "linear"}, {"pan": 20, "helligkeit": 1}],
           "ziel": {"gruppe": "Spots"}, "speed": 2, "phase": [0, 360], "breite": 0.5, "richtung": "pendel",
           "matricks": {"wings": 2}, "groesse": 0.8}
    assert pruefe_effekt(gut, ["Spots"], []) == []
    assert pruefe_effekt({"phaser": "4", "ziel": {"gruppe": "Spots"}}, ["Spots"], []) == []


# --- Pools -----------------------------------------------------------------------------------------------------

def test_pool_speichern_benennen_kopieren_loeschen(tmp_path):
    pools = Pools(tmp_path / "pools.json", {"matricks": mx.pruefe})
    live = pools.nach_nr("phaser")
    pools.speichern("phaser", 3, {"art": "kreis", "groesse": 0.8})
    assert live["3"]["name"] == "Phaser 3"                         # dasselbe Wörterbuch wird aufgefrischt
    pools.benennen("phaser", 3, "  Großer   Kreis ")
    pools.kopieren("phaser", 3, 4)
    pools.kopieren("phaser", 4, 7, verschieben=True)
    assert [e["nr"] for e in pools.liste("phaser")] == [3, 7] and pools.lesen("phaser", 7)["name"] == "Großer Kreis"
    with pytest.raises(ValueError):
        pools.kopieren("phaser", 3, 7)                              # belegt
    with pytest.raises(ValueError):
        pools.speichern("matricks", 1, {"wings": "viele"})
    pools.loeschen("phaser", 3)
    neu = Pools(tmp_path / "pools.json")
    assert [e["nr"] for e in neu.liste("phaser")] == [7] and neu.naechste_nr("phaser") == 1
    with pytest.raises(ValueError):
        neu.lesen("phaser", "abc")


def test_kaputte_pool_eintraege_werden_beim_laden_weggelassen(tmp_path):
    (tmp_path / "pools.json").write_text(json.dumps({"matricks": [{"nr": 1, "wings": 2}, {"nr": 2, "wings": "x"},
                                                                   {"nr": "z"}, "quatsch"]}))
    assert [e["nr"] for e in Pools(tmp_path / "pools.json", {"matricks": mx.pruefe}).liste("matricks")] == [1]
