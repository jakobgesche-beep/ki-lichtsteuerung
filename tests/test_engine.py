"""Die Regeln der Engine: Ton rein, Eigenschaften raus."""
import pytest

from lichtsteuerung.audio.analyse import Messwerte
from lichtsteuerung.buehne import Buehne
from lichtsteuerung.engine import LOOKS, Engine
from lichtsteuerung.farben import farbe
from lichtsteuerung.patch import Patch
from lichtsteuerung.sicherheit import Grenzen

GRUND = {"werte": [{"gruppe": "Farb-PARs", "farbe": "warmweiss", "helligkeit": 0.4}]}
PARTY = {"name": "Party", "palette": ["rot", "blau", "gruen"], "max_helligkeit": 1.0, "bewegung": "voll",
         "beat_reaktion": 1.0, "strobo": {"max_blitze_pro_sekunde": 2, "max_dauer_s": 3},
         "hazer": False, "grundlicht": GRUND}
MUSIK = dict(tempo_bpm=120, bass=0.8, energie=0.7, leise=False)


@pytest.fixture
def engine(pfade, katalog):
    patch = Patch(pfade.fixtures, katalog)
    patch.hinzufuegen("test/par", "6", 2, "PAR 1-2", gruppen=["Farb-PARs"])
    patch.hinzufuegen("test/kopf", "7", 1, "Kopf", gruppen=["Spots", "Effektlicht"])
    buehne = Buehne(pfade.stage)
    buehne.setze_geraet("kopf", {"ort": "traverse", "x": 0, "y": 2, "z": 3.9, "montage": "haengend",
                                 "drehung_grad": 180})
    return Engine(patch, buehne, {"Mitte": {"x": 0, "y": 2, "z": 2.4}}, Grenzen(3, 5, 30))


def einschwingen(engine, profil, werte, von=0.0, dauer=3.0):
    """Lässt die Engine laufen, bis der Übergang zum Musik-Licht fertig ist."""
    schritte = int(dauer * 40)
    ergebnis = None
    for i in range(schritte):
        ergebnis = engine.bewerte(werte, profil, von + i / 40)
    return ergebnis, von + dauer


def test_ohne_analyse_grundlicht_und_kein_blackout(engine):
    zustand = engine.bewerte(None, PARTY, 0.0)
    assert zustand["par-1"].helligkeit == pytest.approx(0.4)
    assert zustand["par-1"].farbe == farbe("warmweiss")


def test_ausfall_mitten_in_der_musik_geht_sofort_aufs_grundlicht(engine):
    einschwingen(engine, PARTY, Messwerte(**MUSIK))
    zustand = engine.bewerte(None, PARTY, 10.0)
    assert zustand["par-1"].helligkeit == pytest.approx(0.4)
    assert zustand["kopf"].strobo_hz == 0 if "kopf" in zustand else True


def test_max_helligkeit_gilt_auch_fuer_das_grundlicht(engine):
    dunkel = {**PARTY, "max_helligkeit": 0.2}
    assert engine.bewerte(None, dunkel, 0.0)["par-1"].helligkeit == pytest.approx(0.2)
    zustand, _ = einschwingen(engine, dunkel, Messwerte(**{**MUSIK, "bass": 1.0}))
    assert max(e.helligkeit for e in zustand.values()) <= 0.2 + 1e-9


def test_viel_energie_bewegt_groesser_als_wenig(engine):
    engine.beats, engine.phase = 16, 2.0       # Muster "Kreuz", Bewegung ganz außen
    klein = abs(engine._muster(0, 8, 0.45)[0])
    assert abs(engine._muster(0, 8, 1.0)[0]) > 2 * klein * 0.99 > 0


def test_profil_ohne_bewegung(engine):
    profil = {**PARTY, "bewegung": "aus"}
    werte = Messwerte(**{**MUSIK, "energie": 0.9})
    a, zeit = einschwingen(engine, profil, werte)
    b, _ = einschwingen(engine, profil, werte, von=zeit, dauer=0.5)
    assert a["kopf"].pan == b["kopf"].pan


def test_ruhende_spots_zeigen_auf_die_buehne_und_nicht_nach_oben(engine):
    from lichtsteuerung.pantilt import Montage, richtung
    zustand, _ = einschwingen(engine, {**PARTY, "bewegung": "aus"}, Messwerte(**{**MUSIK, "energie": 0.2}))
    e = zustand["kopf"]
    strahl = richtung(Montage.aus_buehne(engine.buehne.geraet("kopf")), e.pan, e.tilt)
    assert strahl[2] < 0


def test_leise_stelle_blendet_zum_grundlicht(engine):
    _, zeit = einschwingen(engine, PARTY, Messwerte(**MUSIK))
    zustand, _ = einschwingen(engine, PARTY, Messwerte(leise=True), von=zeit)
    assert zustand["par-1"].helligkeit == pytest.approx(0.4)


def test_rede_gibt_grundlicht(engine):
    _, zeit = einschwingen(engine, PARTY, Messwerte(**MUSIK))
    zustand, _ = einschwingen(engine, PARTY, Messwerte(leise=False, rede=True), von=zeit)
    assert zustand["par-1"].farbe == farbe("warmweiss")


def test_automatik_aus_im_theaterprofil(engine):
    theater = {**PARTY, "beat_reaktion": 0.0, "bewegung": "aus"}
    zustand, _ = einschwingen(engine, theater, Messwerte(beat=True, **MUSIK))
    assert zustand["par-1"].farbe == farbe("warmweiss")


def test_strobo_erst_nach_langer_hoher_energie_und_nur_wenn_erlaubt(engine):
    werte = Messwerte(**{**MUSIK, "energie": 0.95})
    zustand, zeit = einschwingen(engine, PARTY, werte, dauer=1.0)
    assert zustand["kopf"].strobo_hz == 0
    zustand, _ = einschwingen(engine, PARTY, werte, von=zeit, dauer=2.0)
    assert zustand["kopf"].strobo_hz == 2
    zustand, _ = einschwingen(engine, {**PARTY, "strobo": "aus"}, werte, von=zeit + 2, dauer=4.0)
    assert zustand["kopf"].strobo_hz == 0


# Nachgestellt: Nur Moving Heads im Patch, das Grundlicht kennt aber nur Farb-PARs.

@pytest.fixture
def nur_spots(pfade, katalog):
    patch = Patch(pfade.fixtures, katalog)
    patch.hinzufuegen("test/kopf", "7", 2, "Front 1-2", gruppen=["Frontlicht", "Spots"])
    buehne = Buehne(pfade.stage)
    for geraet, x in (("front-1", -3.5), ("front-2", 3.5)):
        buehne.setze_geraet(geraet, {"ort": "stativ", "x": x, "y": -1, "z": 2.5, "montage": "stehend"})
    return Engine(patch, buehne, {}, Grenzen(3, 5, 30))


def test_nur_moving_heads_bleiben_ohne_ton_nicht_dunkel(nur_spots):
    zustand = nur_spots.bewerte(None, PARTY, 0.0)
    assert all(e.helligkeit == 0.5 and e.pan is not None for e in zustand.values())


def test_nur_moving_heads_reagieren_auf_musik(nur_spots):
    zustand, _ = einschwingen(nur_spots, PARTY, Messwerte(**{**MUSIK, "energie": 0.9}))
    assert all(e.helligkeit > 0.5 and e.farbe in [farbe(f) for f in PARTY["palette"]] for e in zustand.values())


def test_geraet_ohne_gruppe_zaehlt_nach_seinen_faehigkeiten(pfade, katalog):
    patch = Patch(pfade.fixtures, katalog)
    patch.hinzufuegen("test/kopf", "7", 1, "Kopf")
    patch.hinzufuegen("test/par", "6", 1, "Par")
    assert [g["id"] for g in patch.in_gruppe("Spots")] == ["kopf"]
    assert [g["id"] for g in patch.in_gruppe("Farb-PARs")] == ["par"]


def test_spots_wechseln_sich_auf_dem_beat_ab(nur_spots):
    _, zeit = einschwingen(nur_spots, PARTY, Messwerte(**{**MUSIK, "energie": 0.1}))
    erzwinge(nur_spots, "Stehen")
    a = nur_spots.bewerte(Messwerte(beat=True, **{**MUSIK, "energie": 0.1}), PARTY, zeit)
    b = nur_spots.bewerte(Messwerte(beat=True, **{**MUSIK, "energie": 0.1}), PARTY, zeit + 0.5)
    assert (a["front-1"].helligkeit > a["front-2"].helligkeit) != (b["front-1"].helligkeit > b["front-2"].helligkeit)


def test_bewegung_springt_nicht(nur_spots):
    werte = Messwerte(**{**MUSIK, "energie": 0.9})
    letzte, groesster = None, 0.0
    for i in range(40 * 40):           # 40 Sekunden, also mehrere Musterwechsel
        m = Messwerte(beat=i % 20 == 0, **{**MUSIK, "energie": 0.9})
        pan = nur_spots.bewerte(m, PARTY, i / 40).get("front-1").pan
        if letzte is not None and i > 80:
            groesster = max(groesster, abs(pan - letzte))
        letzte = pan
    assert groesster <= 5.51    # 220 Grad pro Sekunde bei 40 Bildern


def test_muster_bleiben_auf_der_buehne(nur_spots):
    masse = nur_spots.buehne.daten["buehne"]
    for beats in range(0, 64, 16):
        nur_spots.beats = beats
        for i in range(200):
            nur_spots.phase = i / 10
            for nummer in (0, 1, 2):
                x, y = nur_spots._muster(nummer, 8, 1.0)
                assert abs(x) <= masse["breite_m"] / 2 and 0 <= y <= masse["tiefe_m"]


def test_profil_mit_wenig_reaktion_bleibt_ruhig(nur_spots):
    ruhig = {**PARTY, "beat_reaktion": 0.15, "bewegung": "langsam"}
    z, _ = einschwingen(nur_spots, ruhig, Messwerte(beat=True, **MUSIK))
    assert z["front-1"].gobo is None



# --- Looks: Ruhe statt Dauerwechsel ------------------------------------------------

def look(name):
    return next(l for l in LOOKS if l.name == name)


def erzwinge(engine, name):
    """Setzt einen Look von Hand, als hätte die Engine ihn gerade gewählt."""
    engine.look, engine.look_seit = look(name), engine.beats
    engine.look_nummer = max(engine.look_nummer, 1)
    engine.look_offen = False


def beats_spielen(engine, profil, anzahl, energie, von=0.0, bpm=120, **werte):
    """Spielt Beats im Takt. Gibt (Zeit, Liste der Looks pro Beat) zurück."""
    abstand = 60 / bpm
    looks = []
    zeit = von
    for _ in range(anzahl):
        for schritt in range(int(abstand * 40)):
            m = Messwerte(beat=schritt == 0, tempo_bpm=bpm, energie=energie, leise=False, bass=werte.get("bass", 0.5))
            engine.bewerte(m, profil, zeit)
            zeit += 1 / 40
        looks.append(engine.look.name)
    return zeit, looks


def test_startet_gleich_mit_passendem_look(engine):
    beats_spielen(engine, PARTY, 2, 0.9)
    assert engine.look.stufe == 3


def test_look_bleibt_mindestens_eine_phrase_stehen(engine):
    zeit, looks = beats_spielen(engine, PARTY, 4, 0.5)
    erster = engine.look
    # Energie springt mitten in der Phrase hin und her: Der Look bleibt.
    for energie in (0.7, 0.45, 0.7, 0.45):
        zeit, neu = beats_spielen(engine, PARTY, 2, energie, von=zeit)
        looks += neu
    assert set(looks[2:12]) == {erster.name}


def test_mehr_energie_wechselt_am_ende_der_phrase(engine):
    zeit, _ = beats_spielen(engine, PARTY, 4, 0.5)
    alt = engine.look
    zeit, looks = beats_spielen(engine, PARTY, 30, 0.7, von=zeit)
    assert engine.look.stufe == 2 and engine.look != alt
    wechsel = next(i for i, name in enumerate(looks) if name != alt.name) + 4
    assert wechsel >= 16                     # nicht vor dem Ende der Phrase


def test_drop_wechselt_sofort_mit_akzent(engine):
    start, _ = beats_spielen(engine, PARTY, 20, 0.3)
    zeit, looks = beats_spielen(engine, PARTY, 6, 0.95, von=start)
    assert engine.look.stufe == 3 and looks.index(engine.look.name) <= 1     # sofort, nicht erst nach der Phrase
    assert start <= engine.letzter_akzent < start + 1.5                       # mit einem hellen Akzent


def test_farben_bleiben_innerhalb_der_phrase(engine):
    """Kein Dauer-Farbwechsel mehr (vor 2.3.0 tauschten die Farben alle 4 Beats)."""
    zeit, _ = beats_spielen(engine, PARTY, 1, 0.65)
    erzwinge(engine, "Stehen mit Akzent")
    farben = []
    for beat in range(14):              # innerhalb einer Phrase, vor dem nächsten Look
        zeit, _ = beats_spielen(engine, PARTY, 1, 0.65, von=zeit)
        farben.append(engine.bewerte(Messwerte(tempo_bpm=120, energie=0.65, leise=False), PARTY, zeit)["kopf"].farbe)
    assert len(set(farben)) == 1


def takte_spielen(engine, profil, takte, energie, von=0.0, bpm=120):
    """Spielt Takte mit bekannter Eins (wie vom Takt-Folger). Gibt (Zeit, [(Beat-Nummer, Look, Eins?)]) zurück."""
    abstand = 60 / bpm
    zeit, verlauf = von, []
    for nummer in range(takte * 4):
        for schritt in range(int(abstand * 40)):
            m = Messwerte(beat=schritt == 0, eins=schritt == 0 and nummer % 4 == 0, tempo_bpm=bpm, energie=energie,
                          leise=False, bass=0.5)
            engine.bewerte(m, profil, zeit)
            zeit += 1 / 40
        verlauf.append((engine.beats, engine.look.name, nummer % 4 == 0))
    return zeit, verlauf


def test_eine_stufe_leiser_wechselt_nur_zu_beginn_einer_8_takt_phrase(engine):
    zeit, verlauf = takte_spielen(engine, PARTY, 9, 0.7)
    zeit, neu = takte_spielen(engine, PARTY, 12, 0.45, von=zeit)     # eine Stufe ruhiger, mitten in Phrase 2
    verlauf += neu
    # (der erste Look des Songs kommt kurz nach dem ersten Schlag, er zählt hier nicht)
    wechsel = [i for i in range(2, len(verlauf)) if verlauf[i][1] != verlauf[i - 1][1]]
    assert wechsel and engine.look.stufe == 1
    # Auf der Eins: Abwechslung zu Beginn einer 8-Takt-Phrase, ruhiger erst einen Takt danach (2.5.2: auf der
    # Phrasen-Eins kennt der Pegel einen neuen, vielleicht lauteren Teil noch nicht).
    assert all(verlauf[i][2] and i % 32 in (0, 4) for i in wechsel)
    assert any(i % 32 == 4 and verlauf[i][1] != verlauf[i - 1][1] for i in wechsel)


def test_deutlich_lauterer_neuer_teil_wechselt_gleich_auf_der_eins(engine):
    """2.5.2: Wird es deutlich lauter (Refrain), wartet das Licht nicht bis zum Ende der Phrase, auch ohne Becken."""
    zeit, verlauf = takte_spielen(engine, PARTY, 10, 0.45)          # Strophe, mitten in Phrase 2
    alt = engine.look
    zeit, neu = takte_spielen(engine, PARTY, 4, 0.7, von=zeit)
    namen = [alt.name] + [n for _, n, _ in neu]
    wechsel = [i - 1 for i in range(1, len(namen)) if namen[i] != namen[i - 1]]
    assert engine.look.stufe == 2 and engine.look != alt
    assert wechsel and neu[wechsel[0]][2] and wechsel[0] <= 4        # auf einer Eins, spätestens im zweiten Takt
    assert len(wechsel) == 1                                          # und dann bleibt er


def test_grosser_sprung_wechselt_auf_der_naechsten_eins(engine):
    zeit, verlauf = takte_spielen(engine, PARTY, 9, 0.9)
    zeit, neu = takte_spielen(engine, PARTY, 4, 0.2, von=zeit)          # plötzlich ganz ruhig
    wechsel = [i for i in range(1, len(neu)) if neu[i][1] != neu[i - 1][1]]
    assert wechsel and all(neu[i][2] for i in wechsel) and wechsel[0] <= 8


def test_farben_tauschen_zu_beginn_der_phrase(engine):
    zeit, _ = takte_spielen(engine, PARTY, 1, 0.65)
    erzwinge(engine, "Stehen mit Akzent")
    vorher = engine.bewerte(Messwerte(tempo_bpm=120, energie=0.65, leise=False), PARTY, zeit)
    zeit, _ = takte_spielen(engine, PARTY, 8, 0.65, von=zeit)          # die neunte Eins beginnt Phrase 2
    erzwinge(engine, "Stehen mit Akzent")      # derselbe Look in der nächsten Phrase
    nachher = engine.bewerte(Messwerte(tempo_bpm=120, energie=0.65, leise=False), PARTY, zeit)
    assert vorher["kopf"].farbe != nachher["kopf"].farbe
    assert vorher["kopf"].farbe == pytest.approx(nachher["par-1"].farbe, abs=0.01)   # Spots und PARs getauscht


def test_jeder_song_hat_zwei_eigene_farben(engine):
    profil = {**PARTY, "palette": ["rot", "blau", "gruen", "pink", "cyan", "lila"]}
    farben_pro_song = []
    zeit = 0.0
    for song in range(2):
        gesehen = set()
        for energie in (0.4, 0.65, 0.9):
            zeit, _ = takte_spielen(engine, profil, 8, energie, von=zeit)
            z = engine.bewerte(Messwerte(tempo_bpm=120, energie=energie, leise=False), profil, zeit)
            gesehen |= {tuple(round(x, 2) for x in z[g].farbe) for g in ("kopf", "par-1")}
        farben_pro_song.append(gesehen)
        for i in range(5 * 40):                  # Pause zwischen den Songs
            engine.bewerte(Messwerte(tempo_bpm=0, leise=True), profil, zeit + i / 40)
        zeit += 5.0
    assert all(len(f) == 2 for f in farben_pro_song), farben_pro_song
    assert farben_pro_song[0] != farben_pro_song[1]


def test_schnelle_songs_pulsen_auf_eins_und_drei(engine):
    takte_spielen(engine, PARTY, 4, 0.65, bpm=170)
    vorher = engine.pulse
    takte_spielen(engine, PARTY, 4, 0.65, von=100.0, bpm=170)
    assert engine.pulse - vorher == 8                                  # 16 Beats, 8 Pulse


def test_bewegung_bleibt_bei_schnellen_songs_ruhig(engine):
    erzwinge(engine, "Nicken")                                         # 4 Beats pro Runde: bei 176 BPM 1,4 s
    for tempo in (90, 120, 176, 200):
        engine.tempo = tempo
        assert engine._runde_beats("voll") * 60 / tempo >= 4.0
    engine.tempo = 120
    assert engine._runde_beats("voll") == 8 and engine._runde_beats("langsam") == 8


def test_stehender_look_bewegt_sich_nicht(engine):
    zeit, _ = beats_spielen(engine, PARTY, 2, 0.5)
    erzwinge(engine, "Stehen")
    zeit, _ = beats_spielen(engine, PARTY, 4, 0.5, von=zeit)
    a = engine.bewerte(Messwerte(tempo_bpm=120, energie=0.5, leise=False), PARTY, zeit)["kopf"]
    _, _ = beats_spielen(engine, PARTY, 4, 0.5, von=zeit + 0.025)
    b = engine.bewerte(Messwerte(tempo_bpm=120, energie=0.5, leise=False), PARTY, zeit + 2.1)["kopf"]
    assert a.pan == pytest.approx(b.pan, abs=0.01) and a.tilt == pytest.approx(b.tilt, abs=0.01)


def test_bewegter_look_bewegt_sich_weich(engine):
    einschwingen(engine, PARTY, Messwerte(**{**MUSIK, "energie": 0.9}))
    erzwinge(engine, "Kreis")
    pans = []
    for i in range(160):
        pans.append(engine.bewerte(Messwerte(beat=i % 20 == 0, tempo_bpm=120, energie=0.9, leise=False), PARTY, 3 + i / 40)["kopf"].pan)
    assert max(pans) - min(pans) > 10
    assert max(abs(a - b) for a, b in zip(pans[20:], pans[21:])) <= 5.51     # höchstens 220° pro Sekunde


def test_puls_auf_dem_beat_und_akzent_auf_der_eins(engine):
    zeit, _ = beats_spielen(engine, PARTY, 4, 0.65, bass=0.0)
    erzwinge(engine, "Stehen mit Akzent")
    engine.letzter_akzent = -99
    zeit, _ = beats_spielen(engine, PARTY, 3 - engine.beats % 4 if engine.beats % 4 != 3 else 4, 0.65, von=zeit, bass=0.0)
    erzwinge(engine, "Stehen mit Akzent")
    engine.letzter_akzent = -99
    zwischen = engine.bewerte(Messwerte(tempo_bpm=120, energie=0.65, leise=False, bass=0.0), PARTY, zeit + 0.2)["kopf"].helligkeit
    engine.bewerte(Messwerte(beat=True, tempo_bpm=120, energie=0.65, leise=False, bass=0.0), PARTY, zeit + 0.25)
    auf_eins = engine.bewerte(Messwerte(tempo_bpm=120, energie=0.65, leise=False, bass=0.0), PARTY, zeit + 0.3)
    assert engine.beats % 4 == 0
    assert auf_eins["kopf"].helligkeit > 0.9 > zwischen


def test_gobo_bleibt_im_look_und_wechselt_mit_dem_look(pfade, katalog):
    from pathlib import Path
    from lichtsteuerung.importe import qxf
    from lichtsteuerung.importe.gemeinsam import speichere_import
    speichere_import(qxf.wandle((Path(__file__).parent / "beispiele/Varytec-Hero-Spot-60.qxf").read_bytes()), pfade.katalog)
    katalog.neu_laden()
    patch = Patch(pfade.fixtures, katalog)
    patch.hinzufuegen("varytec/hero-spot-60", "14 Channel", 1, "Spot", gruppen=["Spots"])
    buehne = Buehne(pfade.stage)
    buehne.setze_geraet("spot", {"ort": "traverse", "x": 0, "y": 2, "z": 3.9, "montage": "haengend", "drehung_grad": 180})
    e = Engine(patch, buehne, {}, Grenzen(3, 5, 30))
    zeit, _ = beats_spielen(e, PARTY, 2, 0.65)
    erzwinge(e, "Kreuz")
    gobos = set()
    for _ in range(8):
        zeit, _ = beats_spielen(e, PARTY, 1, 0.65, von=zeit)
        gobos.add(e.bewerte(Messwerte(tempo_bpm=120, energie=0.65, leise=False), PARTY, zeit)["spot"].gobo)
    assert len(gobos) == 1 and gobos != {"Offen"}
    e.look_nummer += 1
    z = e.bewerte(Messwerte(tempo_bpm=120, energie=0.65, leise=False), PARTY, zeit + 0.1)
    assert z["spot"].gobo not in gobos and z["spot"].gobo_drehung


def test_ohne_bewegung_im_profil_nur_stehende_looks(engine):
    beats_spielen(engine, {**PARTY, "bewegung": "aus"}, 40, 0.95)
    assert engine.look.bewegung is None


# --- Drop im Licht ----------------------------------------------------------------

def test_drop_ablauf_im_licht(nur_spots):
    """Aufbau: heller und weißer, Strahlen zur Mitte. Pause: dunkel. Drop: weißer Schlag, dann Farbe und Bewegung."""
    e = nur_spots
    zeit, _ = beats_spielen(e, PARTY, 8, 0.6)
    aufbau = None
    for i in range(80):
        m = Messwerte(beat=i % 20 == 0, tempo_bpm=120, energie=0.6, leise=False, spannung=0.3 + 0.007 * i)
        aufbau = e.bewerte(m, PARTY, zeit + i / 40)
    assert e.zustand_text.startswith("Aufbau")
    assert min(aufbau["front-1"].farbe) > 0.6                    # fast weiß
    pause = e.bewerte(Messwerte(tempo_bpm=120, energie=0.6, leise=False, spannung=0.9, vor_drop=True), PARTY, zeit + 2.1)
    assert pause["front-1"].helligkeit < 0.05 and e.zustand_text == "Pause vor dem Drop"
    schlag = e.bewerte(Messwerte(beat=True, drop=True, tempo_bpm=120, energie=0.9, leise=False), PARTY, zeit + 2.2)
    assert schlag["front-1"].helligkeit == 1.0 and schlag["front-1"].farbe == (1.0, 1.0, 1.0)
    pans, hell = [], []
    for i in range(1, 160):
        z = e.bewerte(Messwerte(beat=i % 20 == 0, tempo_bpm=120, energie=0.9, leise=False), PARTY, zeit + 2.2 + i / 40)
        pans.append(z["front-1"].pan)
        hell.append(z["front-1"].helligkeit)
    assert e.zustand_text == "DROP"
    assert z["front-1"].farbe != (1.0, 1.0, 1.0) and z["front-1"].farbe != z["front-2"].farbe
    assert max(pans) - min(pans) > 40                         # große Bewegung
    assert max(hell) == 1.0 and min(hell) < 0.3               # harte Schläge auf jedem Beat


def test_drop_haelt_32_beats_dann_starker_look(nur_spots):
    e = nur_spots
    zeit, _ = beats_spielen(e, PARTY, 4, 0.9)
    e.bewerte(Messwerte(beat=True, drop=True, tempo_bpm=120, energie=0.9, leise=False), PARTY, zeit)
    zeit, _ = beats_spielen(e, PARTY, 31, 0.9, von=zeit + 0.025)
    assert e.drop_laeuft()
    beats_spielen(e, PARTY, 2, 0.9, von=zeit)
    assert not e.drop_laeuft() and e.look.stufe >= 2


def test_ruhiges_profil_kennt_keinen_drop(nur_spots):
    ruhig = {**PARTY, "beat_reaktion": 0.15}
    zeit, _ = beats_spielen(nur_spots, ruhig, 4, 0.9)
    nur_spots.bewerte(Messwerte(beat=True, drop=True, tempo_bpm=120, energie=0.9, leise=False), ruhig, zeit)
    assert not nur_spots.drop_laeuft()


def test_drop_bleibt_unter_der_blitz_grenze_auch_bei_174_bpm(pfade):
    """Der ganze EDM-Song durch die echte Show: Schläge auf jedem Beat, aber nie mehr als 3 pro Sekunde."""
    import numpy as np
    from lichtsteuerung import daten
    from lichtsteuerung.audio.analyse import Analyse, EigeneBeatErkennung
    from lichtsteuerung.audio.quellen import BLOCK, erzeuge_edm
    from lichtsteuerung.show import Show
    daten.einrichten(pfade.wurzel / "d")
    show = Show(daten.Pfade(pfade.wurzel / "d", daten.PROJEKT / "catalog"))
    show.automatik_an = True                  # der Automatik-Fader startet bei 0

    class Ton:
        name, fehler, beat_zaehler, beat_erkennung, werte = "t", None, 0, "t", None
        def aktuell(self, jetzt=None): return self.werte
        abholen = aktuell
        def stoppen(self): pass
        def position_s(self): return None
    ton_quelle = Ton()
    show.audio = ton_quelle
    ton, _ = erzeuge_edm(174)
    analyse = Analyse(EigeneBeatErkennung())
    stelle, bild_nr = 0, 0
    hell_verlauf = []
    while stelle + BLOCK < len(ton):
        beat = drop = False
        # Die Analyse läuft schneller als das Licht: Beats und Drop dazwischen nicht verlieren.
        while stelle + BLOCK < min(int((bild_nr + 1) / 40 * 44100), len(ton)):
            werte = analyse.verarbeite(ton[stelle:stelle + BLOCK])
            stelle += BLOCK
            beat |= werte.beat
            drop |= werte.drop
        werte.beat, werte.drop = beat, drop
        ton_quelle.werte = werte
        bild = show.baue_bild(bild_nr / 40)
        bild_nr += 1
        hell_verlauf.append(next(g for g in show.simulator.lies(bild) if g["id"] == "front-1")["hell"])
        assert not any("Sperrzone" in m for m in show.meldungen)
    assert show.engine.drop_zeit > 0
    spruenge = [i for i, (a, b) in enumerate(zip(hell_verlauf, hell_verlauf[1:])) if b - a >= 0.4]
    for i, start in enumerate(spruenge):
        assert sum(1 for s in spruenge[i:] if s - start < 40) <= 3     # höchstens 3 in einer Sekunde


def test_neuer_teil_mit_becken_wechselt_sofort_auf_der_eins(engine):
    zeit, _ = takte_spielen(engine, PARTY, 5, 0.45)
    alt = engine.look
    # Drei Takte lauter, dann ein Becken auf der Eins (der Refrain beginnt), mitten in der Phrase
    zeit, _ = takte_spielen(engine, PARTY, 1, 0.7, von=zeit)
    m = Messwerte(beat=True, eins=True, schlag=True, tempo_bpm=120, energie=0.7, leise=False, bass=0.5)
    engine.bewerte(m, PARTY, zeit)
    assert engine.look != alt and engine.look.stufe == 2
    assert engine.phrase_basis == engine.takte - 1


# --- 2.5.2: Stopp-Treffer, lebendigere Looks -------------------------------------------------------------

def test_stopp_in_kraeftiger_musik_macht_licht_aus_und_der_einsatz_knallt(engine):
    _, zeit = einschwingen(engine, PARTY, Messwerte(**{**MUSIK, "energie": 0.9}))
    erzwinge(engine, "Kreis")
    for i in range(8):                                     # Band hört schlagartig auf (0,2 s)
        bild = engine.bewerte(Messwerte(**{**MUSIK, "energie": 0.9}, stopp=True), PARTY, zeit + i / 40)
    assert all(e.helligkeit == 0.0 for gid, e in bild.items() if gid in ("kopf", "par-1", "par-2"))
    assert engine.zustand_text == "Stopp"
    wieder = zeit + 0.2
    bild = engine.bewerte(Messwerte(**{**MUSIK, "energie": 0.9}, beat=True), PARTY, wieder)
    assert engine.letzter_akzent == wieder and bild["kopf"].helligkeit >= 0.9


def test_stopp_in_ruhigem_look_macht_kein_dunkel(engine):
    _, zeit = einschwingen(engine, PARTY, Messwerte(**{**MUSIK, "energie": 0.45}))
    erzwinge(engine, "Sanfter Schwenk")
    bild = engine.bewerte(Messwerte(**{**MUSIK, "energie": 0.45}, stopp=True), PARTY, zeit)
    assert bild["kopf"].helligkeit > 0.1


def test_neue_muster_bleiben_auf_der_buehne(nur_spots):
    """Acht, Gegenlauf und Ballyhoo: über eine ganze Runde immer auf dem Bühnenboden (nie im Publikum)."""
    masse = nur_spots.buehne.daten["buehne"]
    for muster in ("acht", "gegenkreis", "ballyhoo"):
        for nummer in (0, 1):
            for schritt in range(64):
                nur_spots.phase = schritt / 4
                x, y = nur_spots._muster(nummer, 8, 1.0, muster)
                assert abs(x) <= 0.5 * masse["breite_m"] and 0.1 * masse["tiefe_m"] <= y <= 0.9 * masse["tiefe_m"]


def test_farb_lauf_wandert_alle_vier_takte(engine):
    zeit, _ = takte_spielen(engine, PARTY, 1, 0.95)
    erzwinge(engine, "Farb-Lauf")
    farben = []
    for _ in range(12):
        zeit, _ = takte_spielen(engine, PARTY, 1, 0.95, von=zeit)
        farben.append(engine.bewerte(Messwerte(tempo_bpm=120, energie=0.95, leise=False), PARTY, zeit)["kopf"].farbe)
    wechsel = sum(1 for a, b in zip(farben, farben[1:]) if a != b)
    assert 2 <= wechsel <= 3                               # 12 Takte: alle 4 Takte eine neue Farbe
    assert len({tuple(round(x, 2) for x in f) for f in farben}) == 3          # drei Farben
