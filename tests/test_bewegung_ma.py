"""Bewegungen wie an der grandMA: jeder Kopf mit eigenem Weg (Fächer), über das Publikum, hoch in den Raum,
Ballyhoo, Fächer auf/zu, Kreuzen – und die Sperrzone Publikum muss dabei nie eingreifen."""
import pytest

from lichtsteuerung import daten
from lichtsteuerung.buehne import Buehne
from lichtsteuerung.licht_chat import aus_vorschlag, einfach_verstehen, pruefen, werkzeuge
from lichtsteuerung.pantilt import Montage, richtung
from lichtsteuerung.patch import Patch
from lichtsteuerung.pult import BEWEGUNGS_ARTEN, EBENEN, pruefe_effekt
from lichtsteuerung.show import Show

AUFHAENGUNGEN = {
    "traverse": {"ort": "traverse", "y": 2, "z": 3.9, "montage": "haengend", "drehung_grad": 180},
    "buehnenboden": {"ort": "boden", "y": 3.0, "z": 0.8, "montage": "stehend", "drehung_grad": 0},
    "stativ_vorne": {"ort": "stativ", "y": -1.0, "z": 2.5, "montage": "stehend", "drehung_grad": 0},
}


def _show(pfade, katalog, aufhaengung="traverse"):
    patch = Patch(pfade.fixtures, katalog)
    patch.hinzufuegen("test/kopf", "7", 2, "Kopf 1-2", gruppen=["Spots"])
    patch.speichern()
    buehne = Buehne(pfade.stage)
    for geraet, x in (("kopf-1", -1.4), ("kopf-2", 1.4)):
        buehne.setze_geraet(geraet, {**AUFHAENGUNGEN[aufhaengung], "x": x})
    buehne.speichern()
    s = Show(pfade)
    s.automatik_an = False
    s.profil = {**s.profil, "max_helligkeit": 1.0}
    s.pult.programmer.setzen(["kopf-1", "kopf-2"], {"helligkeit": 1})
    return s


@pytest.fixture
def show(pfade, katalog):
    return _show(pfade, katalog)


def _ziel(show, geraet):
    """Wohin der Strahl zeigt: an die hintere Wand (x, z) oder auf den Boden (x, y)."""
    e, ort = show.letzter_zustand[geraet], show.buehne.geraet(geraet)
    if e.pan is None or e.tilt is None:
        return "still", 0.0, 0.0                                                    # macht nicht mit (bleibt stehen)
    d = richtung(Montage.aus_buehne(ort), e.pan, e.tilt)
    wand = show.buehne.publikum["y_von_m"] - show.buehne.publikum["sicherheitsabstand_m"]
    if d[1] < -0.3:
        k = (wand - ort["y"]) / d[1]
        return "wand", ort["x"] + k * d[0], ort["z"] + k * d[2]
    k = (0.8 - ort["z"]) / d[2]
    return "boden", ort["x"] + k * d[0], ort["y"] + k * d[1]


def _laufen(show, effekt, bilder=80):
    """Eine ganze Runde (120 BPM, 4 Beats = 2 s, 40 Bilder pro Sekunde). Gibt die Ziele beider Köpfe zurück."""
    show.pult.programmer.effekt_dazu({"ziel": {"gruppe": "Spots"}, "tempo": 120, "beats": 4, **effekt})
    ziele, sperre = [], []
    for i in range(bilder):
        show.baue_bild(10 + i / 40)
        sperre += [m for m in show.meldungen if "Sperrzone" in m]
        ziele.append((_ziel(show, "kopf-1"), _ziel(show, "kopf-2")))
    return ziele, sperre


@pytest.mark.parametrize("aufhaengung", list(AUFHAENGUNGEN))
@pytest.mark.parametrize("ebene", list(EBENEN))
def test_keine_bewegung_greift_in_die_sperrzone(pfade, katalog, aufhaengung, ebene):
    """Jede Bewegung, überall, in voller Größe und ganz aufgefächert: Die Sperrzone muss nie eingreifen."""
    show = _show(pfade, katalog, aufhaengung)
    for art in sorted(BEWEGUNGS_ARTEN):
        show.pult.programmer.effekte.clear()
        _ziele, sperre = _laufen(show, {"art": art, "ebene": ebene, "groesse": 1.0, "faecher": 1.0, "verteilung": 0.5})
        assert sperre == [], f"{art} auf {ebene}: {sperre[:1]}"


def test_ueber_das_publikum_fliegen_die_strahlen_knapp_ueber_die_koepfe(show):
    ziele, sperre = _laufen(show, {"art": "publikum", "groesse": 1.0})
    assert sperre == []
    assert all(z[0] == "wand" for paar in ziele for z in paar)                     # alle Strahlen in den Saal
    hoehen = [z[2] for paar in ziele for z in paar]
    kopf = show.buehne.publikum["kopfhoehe_m"]
    assert kopf + 1.0 <= min(hoehen) and max(hoehen) < kopf + 4.0                   # über den Köpfen, nicht an die Decke
    links = [paar[0][1] for paar in ziele]
    rechts = [paar[1][1] for paar in ziele]
    assert sum(l < r for l, r in zip(links, rechts)) > len(links) * 0.7                # meist links links, rechts rechts
    assert min(links) < -7 and max(rechts) > 7                                      # über die ganze Saalbreite


def test_raum_zielt_hoeher_als_publikum(show):
    unten, _ = _laufen(show, {"art": "schwenk", "ebene": "publikum"})
    show.pult.programmer.effekte.clear()
    oben, sperre = _laufen(show, {"art": "schwenk", "ebene": "raum"})
    assert sperre == []
    assert min(z[2] for paar in oben for z in paar) > max(z[2] for paar in unten for z in paar) + 2


def test_kreuzen_ist_eine_schere(show):
    ziele, _ = _laufen(show, {"art": "kreuzen", "groesse": 0.8})
    assert any(paar[0][1] > paar[1][1] + 6 for paar in ziele)                       # links zeigt weit nach rechts
    assert any(paar[1][1] > paar[0][1] + 6 for paar in ziele)                       # und umgekehrt
    assert all(abs(paar[0][1] + paar[1][1]) < 0.3 for paar in ziele)                # immer gespiegelt


def test_faecher_geht_auf_und_zu(show):
    ziele, _ = _laufen(show, {"art": "faecher", "groesse": 1.0})
    abstand = [paar[1][1] - paar[0][1] for paar in ziele]
    assert min(abstand) < 1.0 and max(abstand) > 12                                 # zu: beieinander, auf: weit


def test_ballyhoo_faehrt_hoch_runter_und_quer(show):
    ziele, sperre = _laufen(show, {"art": "ballyhoo", "groesse": 1.0})
    assert sperre == []
    xs = [paar[0][1] for paar in ziele]
    zs = [paar[0][2] for paar in ziele]
    assert max(xs) - min(xs) > 5 and max(zs) - min(zs) > 2


def test_ohne_angabe_bleiben_kreis_und_acht_auf_der_buehne_wie_frueher(show):
    ziele, _ = _laufen(show, {"art": "kreis", "groesse": 0.5})
    assert all(z[0] == "boden" for paar in ziele for z in paar)
    assert all(-3 < z[1] < 3 and 0 < z[2] < 5 for paar in ziele for z in paar)


def test_faecher_auf_der_buehne_verteilt_die_koepfe(show):
    ziele, _ = _laufen(show, {"art": "kreis", "groesse": 0.2, "faecher": 1.0})
    assert all(paar[0][1] < -1.5 and paar[1][1] > 1.5 for paar in ziele)           # jeder kreist auf seiner Seite


def test_pruefung_der_neuen_felder():
    gut = {"art": "ballyhoo", "ziel": {"gruppe": "Spots"}, "ebene": "raum", "faecher": 0.5}
    assert pruefe_effekt(gut, ["Spots"], []) == []
    assert pruefe_effekt({**gut, "ebene": "decke"}, ["Spots"], [])
    assert pruefe_effekt({**gut, "faecher": 2}, ["Spots"], [])


# --- Chat --------------------------------------------------------------------------------------

@pytest.fixture
def chat_show(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    daten.einrichten(tmp_path / "d")
    s = Show(daten.Pfade(tmp_path / "d", daten.PROJEKT / "catalog"))
    s.automatik_an = False
    return s


def _bewegung(vorschlag):
    effekte = vorschlag["sequenz"]["cues"][0]["effekte"]
    return next(e for e in effekte if e["art"] in BEWEGUNGS_ARTEN)


@pytest.mark.parametrize("satz, art, ebene", [
    ("Spots blau, schweifen über das Publikum", "publikum", "publikum"),
    ("Kreis über die Köpfe der Leute", "kreis", "publikum"),
    ("Party durchs Publikum", "ballyhoo", "publikum"),
    ("Spots weiß, Strahlen an die Decke", "schwenk", "raum"),
    ("Spots rot kreuzen", "kreuzen", None),
    ("Ballyhoo in grün", "ballyhoo", None),
    ("Fächer im Saal", "faecher", "publikum"),
])
def test_chat_ohne_schluessel_versteht_publikum_und_raum(chat_show, satz, art, ebene):
    vorschlag = einfach_verstehen(chat_show, satz)
    effekt = _bewegung(vorschlag)
    assert effekt["art"] == art and effekt.get("ebene") == ebene, effekt
    assert pruefen(chat_show, vorschlag["sequenz"]) == []


def test_chat_ohne_schluessel_buehne_bleibt_buehne(chat_show):
    effekt = _bewegung(einfach_verstehen(chat_show, "Spots blau, langsamer Kreis"))
    assert effekt["art"] == "kreis" and "ebene" not in effekt


def test_claude_kann_ebene_und_faecher_schicken(chat_show):
    schema = next(w for w in werkzeuge() if w["name"] == "vorschlag_machen")["input_schema"]
    effekt_schema = schema["properties"]["cues"]["items"]["properties"]["effekte"]["items"]
    assert effekt_schema["properties"]["ebene"]["enum"] == ["buehne", "publikum", "raum"]
    assert "faecher" in effekt_schema["properties"]
    assert {"ballyhoo", "faecher", "kreuzen"} <= set(effekt_schema["properties"]["art"]["enum"])
    eingabe = {"name": "Über die Köpfe", "erklaerung": "Strahlen über das Publikum.", "fader": None, "ersetzt": False,
               "cues": [{"name": "Strahlen", "zeit_s": 0.5, "folgen_s": None,
                         "werte": [{"gruppe": "Spots", "geraet": None, "helligkeit": 1.0, "farbe": "blau",
                                    "position": None, "gobo": None, "gobo_drehung": None, "strobo_hz": None}],
                         "effekte": [{"art": "kreuzen", "gruppe": "Spots", "groesse": 0.8, "beats": 4.0,
                                      "verteilung": None, "tempo": None, "tiefe": None, "farben": None, "mitte": None,
                                      "ebene": "publikum", "faecher": 0.6}]}]}
    sequenz = aus_vorschlag(eingabe)
    effekt = sequenz["cues"][0]["effekte"][0]
    assert effekt["ebene"] == "publikum" and effekt["faecher"] == 0.6
    assert pruefen(chat_show, sequenz) == []
