"""MIDI: Controller-Belegung mit Lernen und Fangen, fertige Vorlagen, Takt vom MIDI-Clock (ohne echtes Gerät)."""
import time

import pytest
from fastapi.testclient import TestClient

from lichtsteuerung import daten, midi
from lichtsteuerung.server import erstelle_app
from lichtsteuerung.show import Show


@pytest.fixture
def show(tmp_path):
    daten.einrichten(tmp_path / "d")
    s = Show(daten.Pfade(tmp_path / "d", daten.PROJEKT / "catalog"))
    s.automatik_an = False
    return s


def cc(nummer, wert, kanal=1):
    return [0xB0 + kanal - 1, nummer, wert]


def note(nummer, an=True, kanal=1):
    return [0x90 + kanal - 1, nummer, 100 if an else 0]


def test_lernen_und_tasten(show):
    m = show.midi
    m.lernen_starten("blackout")
    m.verarbeiten(note(5), 1.0)
    assert m.belegung == {"note:1:5": "blackout"} and m.lernen is None
    m.verarbeiten(note(5, an=False), 1.1)                 # Loslassen tut nichts
    assert not show.overrides.blackout
    m.verarbeiten(note(5), 2.0)
    assert show.overrides.blackout
    m.verarbeiten(note(5), 3.0)
    assert not show.overrides.blackout
    # Halte-Taste: an beim Drücken, aus beim Loslassen
    m.lernen_starten("halten:flash")
    m.verarbeiten(note(7), 4.0)
    m.verarbeiten(note(7), 4.5)
    assert show.pult.halten.get("flash")
    m.verarbeiten(note(7, an=False), 5.0)
    assert not show.pult.halten.get("flash")
    # Look-Taste, und gespeichert in cues/midi.json
    m.lernen_starten("look:ballade")
    m.verarbeiten(note(9), 6.0)
    m.verarbeiten(note(9), 6.1)
    assert show.pult.look == "ballade"
    assert midi.Midi(show).belegung["note:1:9"] == "look:ballade"
    with pytest.raises(ValueError):
        m.lernen_starten("quatsch")


def test_fader_faengt_erst_am_wert_der_software(show):
    m = show.midi
    m.lernen_starten("grand")
    m.verarbeiten(cc(48, 10), 0.0)
    assert show.pult.grand == 1.0                          # Lernen bewegt nichts
    m.verarbeiten(cc(48, 20), 0.1)
    assert show.pult.grand == 1.0                          # weit weg: fängt noch nicht
    m.verarbeiten(cc(48, 127), 0.2)                        # am Wert vorbei (ganz oben): gefangen
    m.verarbeiten(cc(48, 64), 0.3)
    assert abs(show.pult.grand - 64 / 127) < 1e-6
    show.pult.grand_setzen(0.2, 0.4)                       # jemand schiebt mit der Maus
    m.verarbeiten(cc(48, 70), 0.5)
    assert show.pult.grand == 0.2                          # der echte Fader muss erst wieder fangen
    m.verarbeiten(cc(48, 20), 0.6)
    assert abs(show.pult.grand - 20 / 127) < 1e-6


def test_fader_der_aktuellen_seite(show):
    m = show.midi
    m.vorlage_laden("apc_mini")
    show.pult.executor(1).fader, show.pult.executor(11).fader = 0.0, 0.0
    m.verarbeiten(cc(48, 0, kanal=3), 0.0)                 # Vorlagen gelten auf jedem Kanal
    m.verarbeiten(cc(48, 100, kanal=3), 0.1)
    assert abs(show.pult.executor(1).fader - 100 / 127) < 1e-6
    m.verarbeiten(note(84), 0.2)                           # Seite weiter (APC mini mk1, rechts)
    assert show.pult.seite == 2
    m.verarbeiten(cc(48, 90), 0.3)                         # Seite 2: Fader 11 steht auf 0, fängt erst dort
    assert show.pult.executor(11).fader == 0.0
    m.verarbeiten(cc(48, 0), 0.4)
    m.verarbeiten(cc(48, 50), 0.5)
    assert abs(show.pult.executor(11).fader - 50 / 127) < 1e-6
    assert abs(show.pult.executor(1).fader - 100 / 127) < 1e-6


def test_midi_clock_gibt_tempo_und_schlaege(show):
    m = show.midi
    beginn = time.monotonic() - 2.0
    m.verarbeiten([0xFA], beginn)
    takt = 60.0 / 128.0 / 24
    schlaege = 0
    for i in range(24 * 3):
        m.verarbeiten([0xF8], beginn + 1.0 + i * takt)
        schlaege += m.clock.beat_abholen()
    assert schlaege == 3
    assert m.clock.bpm(beginn + 1.0 + 71 * takt) == pytest.approx(128.0, abs=0.2)
    # In der Show: Das Tempo kommt jetzt vom Clock (vor Song und Ton), Tap geht trotzdem vor
    m.clock.ticks = type(m.clock.ticks)([time.monotonic() - 1.0 + i * takt for i in range(48)], maxlen=49)
    assert show._musik_bpm() == pytest.approx(128.0, abs=0.2)
    m.clock_setzen(False)
    assert show._musik_bpm() != pytest.approx(128.0, abs=0.2)


def test_ueber_den_server(show):
    with TestClient(erstelle_app(show)) as client:
        zustand = client.get("/api/midi").json()
        assert zustand["verfuegbar"] and any(a["schluessel"] == "fader:1" for a in zustand["aufgaben"])
        assert client.post("/api/midi/lernen", json={"aufgabe": "quatsch"}).status_code == 400
        assert client.post("/api/midi/lernen", json={"aufgabe": "tap"}).json()["lernen"] == "tap"
        assert client.post("/api/midi/lernen", json={"aufgabe": None}).json()["lernen"] is None
        belegung = client.post("/api/midi/vorlage", json={"id": "nanokontrol2"}).json()["belegung"]
        assert any(b["aufgabe"] == "fader:1" for b in belegung)
        assert client.post("/api/midi/loeschen", json={"alles": True}).json()["belegung"] == []
        assert client.post("/api/midi/clock", json={"an": False}).json()["clock"]["an"] is False


def test_sanfter_tastendruck_zaehlt(show):
    """Anschlagdynamische Tasten (Keyboard): sanft gedrückt = gedrückt. Früher zählte erst Anschlag über 63."""
    m = show.midi
    m.lernen_starten("look:ballade")
    m.verarbeiten([0x90, 60, 12], 1.0)                    # ganz sanft
    assert m.belegung == {"note:1:60": "look:ballade"}
    m.verarbeiten([0x90, 60, 12], 2.0)
    assert show.pult.look == "ballade"
    m.lernen_starten("halten:strobo")
    m.verarbeiten([0x90, 61, 20], 3.0)
    m.verarbeiten([0x90, 61, 20], 3.5)
    assert show.pult.halten.get("strobo")
    m.verarbeiten([0x80, 61, 40], 4.0)                     # Loslassen als echte Note-Off (mit Wert)
    assert not show.pult.halten.get("strobo")


def test_lpk25_vorlage_und_tiefste_taste(show):
    m = show.midi
    m.vorlage_laden("lpk25")
    assert m.lpk25_tiefste() == midi.LPK25_TIEFSTE == 48
    m.verarbeiten(note(48), 1.0)                          # ganz links: Look 1
    assert show.pult.look == showtasten_looks()[0]
    m.verarbeiten(note(49), 2.0)                          # erste schwarze Taste: Weiß voll halten
    assert show.pult.halten.get("flash")
    m.verarbeiten(note(49, an=False), 2.5)
    assert not show.pult.halten.get("flash")
    m.verarbeiten(note(72), 3.0)                          # ganz rechts: Blackout
    assert show.overrides.blackout
    m.verarbeiten(note(72), 3.5)
    assert not show.overrides.blackout
    # Keyboard steht eine Oktave tiefer: tiefste Taste festlegen, dann passt alles wieder
    m.lernen_starten(midi.TIEFSTE_LERNEN)
    m.verarbeiten([0xB0, 64, 127], 4.0)                    # ein Regler zählt nicht
    assert m.lernen == midi.TIEFSTE_LERNEN
    m.verarbeiten(note(36), 4.5)
    assert m.lernen is None and m.lpk25_tiefste() == 36
    m.verarbeiten(note(36 + 14), 5.0)                     # D der oberen Oktave: Look 9
    assert show.pult.look == showtasten_looks()[8]
    assert midi.Midi(show).lpk25_tiefste() == 36           # gespeichert
    # Eine einzelne Taste umlernen: dann ist es keine reine LPK25-Belegung mehr
    m.lernen_starten("tap")
    m.verarbeiten(note(100), 6.0)
    assert m.lpk25_tiefste() is None
    with TestClient(erstelle_app(show)) as client:
        z = client.get("/api/midi").json()
        assert z["lpk25"]["tiefste"] is None and len(z["lpk25"]["plan"]) == 21
        assert any(v["id"] == "lpk25" for v in z["vorlagen"])
        assert client.post("/api/midi/lernen", json={"aufgabe": "@tiefste"}).json()["lernen"] == "@tiefste"


def showtasten_looks():
    from lichtsteuerung import showtasten
    return [look["id"] for look in showtasten.LOOKS]


# --- Freie Belegung: Art pro Taste, Gesang, Spot, Farben, Tastenbild (2.5.14) ------------------------------------

def test_art_pro_taste_drucken_halten_umschalten(show):
    m, pult = show.midi, show.pult
    m.belegen("note:*:60", "halten:strobo", "umschalten")
    m.verarbeiten(note(60), 1.0)
    m.verarbeiten(note(60, an=False), 1.2)
    assert pult.halten.get("strobo")                       # Loslassen lässt es an
    m.verarbeiten(note(60), 2.0)
    assert not pult.halten.get("strobo")
    m.belegen("note:*:61", "blackout", "halten")
    m.verarbeiten(note(61), 3.0)
    assert show.overrides.blackout
    m.verarbeiten(note(61, an=False), 3.5)
    assert not show.overrides.blackout
    # Look halten: danach wieder der Look von vorher
    pult.look_druecken("ruhig", 4.0)
    m.belegen("note:*:62", "look:ballade", "halten")
    m.verarbeiten(note(62), 4.1)
    assert pult.look == "ballade"
    m.verarbeiten(note(62, an=False), 4.5)
    assert pult.look == "ruhig"
    # Look umschalten: zweiter Druck = zurück
    m.belegen("note:*:63", "look:solo", "umschalten")
    m.verarbeiten(note(63), 5.0)
    m.verarbeiten(note(63, an=False), 5.1)
    assert pult.look == "solo"
    m.verarbeiten(note(63), 6.0)
    assert pult.look == "ruhig"
    # Umschalten richtet sich nach dem echten Stand: Blackout von woanders aus, Taste schaltet wieder an
    m.belegen("note:*:64", "override:warmweiss")           # übliche Art: Umschalten
    m.verarbeiten(note(64), 7.0)
    assert show.overrides.warmweiss
    show.overrides.setzen("warmweiss", False)
    m.verarbeiten(note(64), 8.0)
    assert show.overrides.warmweiss
    # gespeichert, nur die unüblichen Arten
    neu = midi.Midi(show)
    assert neu.modus == {"note:*:60": "umschalten", "note:*:61": "halten", "note:*:62": "halten", "note:*:63": "umschalten"}
    assert neu.belegung["note:*:64"] == "override:warmweiss"
    # Ungültiges
    for regler, aufgabe, modus in [("note:*:65", "tap", "halten"), ("note:*:65", "grand", "druecken"),
                                   ("quatsch", "tap", None), ("note:*:65", "gibt_es_nicht", None),
                                   ("note:*:128", "tap", None), ("note:17:5", "tap", None)]:
        with pytest.raises(ValueError):
            m.belegen(regler, aufgabe, modus)
    m.belegen("cc:*:20", "grand")                          # Fader auf einen Regler geht
    m.belegen("note:*:60", None)                           # leer machen
    assert "note:*:60" not in m.belegung and "note:*:60" not in m.modus


def test_belegen_fuer_alle_kanaele_ersetzt_gelernte_taste(show):
    m = show.midi
    m.lernen_starten("tap")
    m.verarbeiten(note(70, kanal=2), 1.0)
    assert m.belegung == {"note:2:70": "tap"}
    m.belegen("note:*:70", "look:aus")
    assert m.belegung == {"note:*:70": "look:aus"}


def test_farben_spot_und_fehler_als_meldung(show):
    m, pult = show.midi, show.pult
    m.belegen("note:*:40", "farbe1:blau")
    m.belegen("note:*:41", "farbe2:pink")
    m.verarbeiten(note(40), 1.0)
    m.verarbeiten(note(41), 1.1)
    assert (pult.farbe_1, pult.farbe_2) == ("blau", "pink")
    m.belegen("note:*:42", "spot:Sänger links")            # übliche Art: Umschalten
    m.verarbeiten(note(42), 2.0)
    p = show.positionen["Sänger links"]
    assert show.follow_spot.an and show.follow_spot.punkt[:2] == (round(p["x"], 2), round(p["y"], 2))
    m.verarbeiten(note(42), 3.0)
    assert not show.follow_spot.an
    m.belegen("note:*:43", "spot:Mitte", "halten")
    m.verarbeiten(note(43), 4.0)
    assert show.follow_spot.an
    m.verarbeiten(note(43, an=False), 4.5)
    assert not show.follow_spot.an
    # Position gelöscht: keine Ausnahme, sondern eine Meldung
    m.belegen("note:*:44", "spot:Gibt es bald nicht")
    m.verarbeiten(note(44), 5.0)
    assert m.meldung and not m.meldung["ok"] and "gibt es nicht mehr" in m.meldung["text"]
    m.belegen("note:*:45", "flash:7")
    m.verarbeiten(note(45), 6.0)                           # auf Fader 7 liegt nichts
    assert "Fader 7" in m.meldung["text"]
    m.belegen("note:*:46", "song:vorschlag")
    m.verarbeiten(note(46), 7.0)                           # kein Song erkannt: Meldung statt Absturz
    assert "keinen erkannten Song" in m.meldung["text"]
    m.belegen("note:*:47", "song:stopp")
    m.verarbeiten(note(47), 8.0)                           # läuft keiner: tut nichts


def test_tastenbild_und_tiefste_taste_verschiebt_eigene_belegung(show):
    m = show.midi
    assert m.zustand()["tastatur"] is None
    m.vorlage_laden("lpk25")
    m.belegen("note:*:50", "gesang:stumm:1")               # eigene Belegung (D, statt Look 2)
    m.belegen("note:*:49", "halten:strobo", "umschalten")
    m.lernen_starten(midi.TIEFSTE_LERNEN)
    m.verarbeiten(note(60), 1.0)                           # Keyboard eine Oktave höher
    assert m.tastatur_tiefste == 60
    assert m.belegung["note:*:62"] == "gesang:stumm:1" and m.modus == {"note:*:61": "umschalten"}
    assert "note:*:50" not in m.belegung
    m.verarbeiten(note(62), 2.0)
    z = m.zustand()
    tasten = z["tastatur"]["tasten"]
    assert len(tasten) == 25 and tasten[0]["nummer"] == 60
    assert tasten[2]["aufgabe"] == "gesang:stumm:1" and tasten[2]["unten"] and tasten[2]["gruppe"] == "Gesang"
    assert tasten[1]["modus"] == "umschalten" and tasten[1]["modi"] == ["halten", "umschalten"]
    m.verarbeiten(note(62, an=False), 2.5)
    assert not m.zustand()["tastatur"]["tasten"][2]["unten"]
    assert midi.Midi(show).tastatur_tiefste == 60          # gespeichert
    m.tastatur_setzen(None)
    assert m.zustand()["tastatur"] is None and m.belegung["note:*:62"] == "gesang:stumm:1"
    with pytest.raises(ValueError):
        m.tastatur_setzen(120)                             # 25 Tasten passen nicht mehr


def test_belegung_aus_2_5_13_zeigt_weiter_das_tastenbild(show):
    daten.schreibe_json(show.midi.pfad, {"geraet": None, "clock": True, "belegung": midi._lpk25(36)})
    assert midi.Midi(show).tastatur_tiefste == 36


def test_katalog_hat_gruppen_und_arten(show):
    katalog = show.midi.katalog()
    schluessel = {a["schluessel"]: a for a in katalog}
    assert len(schluessel) == len(katalog)                 # nichts doppelt
    assert schluessel["look:ruhig"]["modi"] == ["druecken", "halten", "umschalten"]
    assert schluessel["tap"]["modi"] == ["druecken"]
    assert schluessel["gesang:hall:2"]["gruppe"] == "Gesang" and schluessel["gesang:hall:2"]["name"] == "Gesang Linie 2: Hall"
    assert schluessel["gesang:tonhoehe:4"]["modi"] == ["umschalten", "halten"]
    assert "spot:Rednerpult" in schluessel and schluessel["grand"]["art"] == "regler"
    assert {a["gruppe"] for a in katalog} == {"Looks", "Halten und Not", "Show", "Cue-Tasten", "Programmieren", "Gesang",
                                              "Moving Heads", "Farben", "Fader"}


def test_belegen_ueber_den_server(show):
    with TestClient(erstelle_app(show)) as client:
        z = client.post("/api/midi/tastatur", json={"tiefste": 48}).json()
        assert z["tastatur"]["tiefste"] == 48 and z["modi"]["umschalten"] == "Umschalten"
        z = client.post("/api/midi/belegen", json={"regler": "note:*:48", "aufgabe": "gesang:alle_stumm", "modus": "halten"}).json()
        assert z["tastatur"]["tasten"][0]["name"] == "Gesang: alle stumm" and z["tastatur"]["tasten"][0]["modus"] == "halten"
        assert client.post("/api/midi/belegen", json={"regler": "note:*:48", "aufgabe": "tap", "modus": "halten"}).status_code == 400
        z = client.post("/api/midi/belegen", json={"regler": "note:*:48", "aufgabe": None}).json()
        assert "aufgabe" not in z["tastatur"]["tasten"][0]
        assert client.post("/api/midi/tastatur", json={"tiefste": None}).json()["tastatur"] is None


# --- Gesang über MIDI-Tasten (gegen ein nachgebautes Gesang-Programm) -------------------------------------------

@pytest.fixture
def gesang_attrappe():
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    zustand = {"linien": [{"name": n, "an": i < 2, "stumm": False, "clean": False, "bypass": False, "hall_an": False,
                           "echo_an": False} for i, n in enumerate(["Lead", "Chor", "Kanal", "Kanal"])],
               "posts": []}

    class Antwort(BaseHTTPRequestHandler):
        def _json(self, inhalt, code=200):
            roh = json.dumps(inhalt).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(roh)))
            self.end_headers()
            self.wfile.write(roh)

        def do_GET(self):
            if self.path == "/api/stand":
                self._json({"zustand": "laeuft", "linien": [{"nummer": i + 1, "name": l["name"], "an": l["an"]}
                                                           for i, l in enumerate(zustand["linien"])]})
            elif self.path == "/api/einstellungen":
                self._json({"linien": zustand["linien"]})
            elif self.path == "/api/szenen":
                self._json({"namen": ["Ballade", "Rock"]})
            else:
                self._json({"fehler": "Gibt es nicht."}, 404)

        def do_POST(self):
            inhalt = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            zustand["posts"].append((self.path, inhalt))
            if self.path == "/api/setzen":
                zustand["linien"][inhalt["linie"]].update(inhalt["werte"])
                self._json({"einstellungen": {}})
            elif self.path == "/api/szene/laden":
                if inhalt["name"] not in ("Ballade", "Rock"):
                    self._json({"fehler": "Szene gibt es nicht."}, 400)
                else:
                    self._json({"einstellungen": {}})
            else:
                self._json({"fehler": "Gibt es nicht."}, 404)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Antwort)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    zustand["adresse"] = f"http://127.0.0.1:{server.server_address[1]}"
    yield zustand
    server.shutdown()


def warten_bis(bedingung, sekunden=3.0):
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        if bedingung():
            return True
        time.sleep(0.02)
    return False


def test_gesang_tasten(show, gesang_attrappe):
    from lichtsteuerung.gesang import Gesang
    show.gesang = Gesang(gesang_attrappe["adresse"])
    show.gesang.holen()
    m, linien = show.midi, gesang_attrappe["linien"]
    assert {a["name"] for a in m.katalog()} >= {"Gesang Lead: Stumm", "Gesang Chor: Hall"}
    m.belegen("note:*:50", "gesang:stumm:2")               # übliche Art: Umschalten
    m.verarbeiten(note(50), 1.0)
    m.verarbeiten(note(50, an=False), 1.1)
    assert warten_bis(lambda: linien[1]["stumm"])
    assert warten_bis(lambda: m.meldung and m.meldung["text"] == "Gesang Chor: Stumm an")
    m.verarbeiten(note(50), 2.0)
    assert warten_bis(lambda: not linien[1]["stumm"])
    # Halten: alle stumm, solange gedrückt („Husten-Taste“)
    m.belegen("note:*:51", "gesang:alle_stumm", "halten")
    m.verarbeiten(note(51), 3.0)
    assert warten_bis(lambda: all(l["stumm"] for l in linien))
    m.verarbeiten(note(51, an=False), 3.5)
    assert warten_bis(lambda: not any(l["stumm"] for l in linien))
    # Hall, Effekte aus, Clean
    for n, aufgabe, feld in [(52, "gesang:hall:1", "hall_an"), (53, "gesang:bypass:1", "bypass"), (54, "gesang:clean:1", "clean")]:
        m.belegen(f"note:*:{n}", aufgabe)
        m.verarbeiten(note(n), 4.0)
        assert warten_bis(lambda: linien[0][feld]), aufgabe
    # Szene laden; unbekannte Szene gibt eine Meldung
    m.belegen("note:*:55", "gesang:szene:Rock")
    m.verarbeiten(note(55), 5.0)
    assert warten_bis(lambda: ("/api/szene/laden", {"name": "Rock"}) in gesang_attrappe["posts"])
    m.belegen("note:*:56", "gesang:szene:Weg")
    m.verarbeiten(note(56), 6.0)
    assert warten_bis(lambda: m.meldung and not m.meldung["ok"] and "Szene gibt es nicht" in m.meldung["text"])


def test_gesang_taste_ohne_gesang_wartet_nicht(show):
    from lichtsteuerung.gesang import Gesang
    show.gesang = Gesang("http://127.0.0.1:9")             # dort antwortet niemand
    m = show.midi
    m.belegen("note:*:50", "gesang:stumm:1")
    vorher = time.monotonic()
    m.verarbeiten(note(50), 1.0)
    assert time.monotonic() - vorher < 0.05                # die MIDI-Taste wartet nie auf Gesang
    assert warten_bis(lambda: m.meldung and not m.meldung["ok"] and "antwortet nicht" in m.meldung["text"])


def test_fader_und_grand_master_auf_einer_taste(show):
    """Wie beim Nutzer (LPK25, selbst gelernt): Fader 1 und Grand Master auf Klaviertasten. Früher stand der Fader
    nach dem ersten Loslassen auf 0 – beim Grand Master war dann die Bühne dunkel."""
    m, pult = show.midi, show.pult
    m.lernen_starten("grand")
    m.verarbeiten(note(72), 1.0)
    m.lernen_starten("fader:1")
    m.verarbeiten(note(48), 1.1)
    assert m.belegung == {"note:1:72": "grand", "note:1:48": "fader:1"}
    m.verarbeiten(note(72), 2.0)
    m.verarbeiten(note(72, an=False), 2.2)
    assert pult.grand == 1.0                               # Halten: bleibt hell
    pult.executor(1).fader = 0.3
    m.verarbeiten(note(48), 3.0)
    assert pult.executor(1).fader == 1.0
    m.verarbeiten(note(48, an=False), 3.3)
    assert abs(pult.executor(1).fader - 0.3) < 1e-9        # zurück auf den Wert von vorher
    # Umschalten: ein Druck 100 %, der nächste zurück
    m.belegen("note:1:48", "fader:1", "umschalten")
    m.verarbeiten(note(48), 4.0)
    m.verarbeiten(note(48, an=False), 4.1)
    assert pult.executor(1).fader == 1.0
    m.verarbeiten(note(48), 5.0)
    assert abs(pult.executor(1).fader - 0.3) < 1e-9
    # Grand Master umschalten = aus / wieder an
    m.belegen("note:1:72", "grand", "umschalten")
    m.verarbeiten(note(72), 6.0)
    assert pult.grand == 0.0
    m.verarbeiten(note(72), 7.0)
    assert pult.grand == 1.0
    # Ein echter Regler folgt weiter (Fangen), Art spielt dort keine Rolle
    m.belegen("cc:*:20", "fader:2", "umschalten")
    pult.executor(2).fader = 0.0
    m.verarbeiten(cc(20, 0), 8.0)
    m.verarbeiten(cc(20, 64), 8.1)
    assert abs(pult.executor(2).fader - 64 / 127) < 1e-6


def test_selbst_gelernte_lpk25_belegung_bekommt_das_tastenbild(show):
    belegung = {"note:1:48": "fader:1", "note:1:49": "look:ruhig", "note:1:71": "blackout", "note:1:72": "grand"}
    daten.schreibe_json(show.midi.pfad, {"geraet": "LPK25", "clock": True, "belegung": belegung})
    m = midi.Midi(show)
    assert m.tastatur_tiefste == 48
    tasten = m.zustand()["tastatur"]["tasten"]
    assert tasten[0]["regler"] == "note:1:48" and tasten[0]["aufgabe"] == "fader:1" and tasten[0]["modus"] == "halten"
    assert tasten[24]["aufgabe"] == "grand" and tasten[24]["modi"] == ["halten", "umschalten"]
    daten.schreibe_json(show.midi.pfad, {"geraet": "APC mini", "clock": True, "belegung": belegung})
    assert midi.Midi(show).tastatur_tiefste is None        # kein Keyboard: kein Tastenbild von selbst


def _sequenz(show, name, anzahl, fader):
    gruppe = show.patch.gruppen()[0]
    show.pult.sequenz_speichern({"name": name, "cues": [
        {"name": f"{name} {i + 1}", "zeit_s": 2, "werte": [{"gruppe": gruppe, "helligkeit": (i + 1) / anzahl}]}
        for i in range(anzahl)]})
    show.pult.zuweisen(fader, "sequenz", name)


def test_lpk25_pult_cue_tasten_und_fader_waehlen(show):
    """Wie am grandMA: schwarze Taste wählt den Fader, weiße Taste k springt zu seinem k-ten Cue."""
    _sequenz(show, "Song", 3, 2)
    m, p = show.midi, show.pult
    m.vorlage_laden("lpk25_pult")
    assert m.tastatur_tiefste == 48 and m.belegung["note:*:51"] == "waehlen:2" and m.belegung["note:*:52"] == "cue:3"
    m.verarbeiten(note(51), 1.0)                          # schwarze Taste 2: Fader 2 wählen
    assert p.haupt == 1
    m.verarbeiten(note(52), 1.1)                          # weiße Taste 3: Cue 3
    assert p.executor(2).index == 2 and m.meldung["ok"] and "Song 3" in m.meldung["text"]
    m.verarbeiten(note(55), 1.2)                          # Cue 5 gibt es nicht
    assert p.executor(2).index == 2 and not m.meldung["ok"] and "nur 3 Cues" in m.meldung["text"]
    m.verarbeiten(note(48 + 19), 1.3)                     # Go−
    assert p.executor(2).index == 1
    m.verarbeiten(note(48 + 17), 1.4)                     # Pause
    assert p.executor_info(p.executor(2))["pausiert"]
    m.verarbeiten(note(48 + 21), 1.5)                     # Go+
    assert p.executor(2).index == 2
    m.verarbeiten(note(49), 1.6)                          # Fader 1 wählen: leer, Cue-Taste meldet es
    m.verarbeiten(note(48), 1.7)
    assert p.haupt == 0 and "keine Cues" in m.meldung["text"]


def test_fader_aufgaben_seite_oder_fest(show):
    _sequenz(show, "Eins", 1, 2)
    _sequenz(show, "Zwoelf", 1, 12)
    m, p = show.midi, show.pult
    m.belegen("note:*:30", "go:#12")                      # fest: immer Fader 12
    m.belegen("note:*:31", "toggle:2")                    # Seite: Fader 2 der aktuellen Seite
    assert m.eintrag("go:#12")["gruppe"] == "Fader fest" and m.eintrag("go:#41") is None
    m.verarbeiten(note(30), 1.0)
    assert p.seite == 1 and p.executor(12).index == 0
    m.verarbeiten(note(31), 1.1)
    assert p.executor(2).index == 0
    m.verarbeiten(note(31), 1.2)                          # An/Aus: nochmal = aus
    assert p.executor(2).aus_seit is not None             # blendet aus
    p.seite_setzen(2)
    m.verarbeiten(note(31), 1.3)                          # Seite 2: dieselbe Taste ist Fader 12
    assert p.executor(12).aus_seit is not None and p.executor(2).aus_seit is not None
    m.belegen("cc:*:7", "fader:#12")
    p.seite_setzen(3)                                     # fest: Seite egal
    m.verarbeiten(cc(7, 127), 2.0)                        # fängt bei 100 % (Go hat Fader 12 hochgeschoben)
    m.verarbeiten(cc(7, 64), 2.1)
    assert abs(p.executor(12).fader - 64 / 127) < 0.01


def test_pult_tasten_store_clear_oops(show):
    m, p = show.midi, show.pult
    for nummer, aufgabe in ((40, "pult:store"), (41, "pult:clear"), (42, "pult:oops"), (43, "waehlen:3")):
        m.belegen(f"note:*:{nummer}", aufgabe)
    m.verarbeiten(note(43), 1.0)
    p.waehlen([g["id"] for g in show.patch.geraete[:1]])
    p.programmer.setzen(p.auswahl, {"helligkeit": 0.7})
    m.verarbeiten(note(40), 1.1)                          # Store auf den gewählten Fader 3
    assert p.executor(3).art == "sequenz" and len(p.executor(3).sequenz["cues"]) == 1
    assert p.programmer.ist_leer() and "Fader 3" in m.meldung["text"]
    p.waehlen([g["id"] for g in show.patch.geraete[:1]])
    p.programmer.setzen(p.auswahl, {"helligkeit": 0.2})
    m.verarbeiten(note(41), 1.2)                          # Clear
    assert p.programmer.ist_leer()
    m.verarbeiten(note(42), 1.3)                          # Oops: Programmer wieder da
    assert not p.programmer.ist_leer()
    m.verarbeiten(note(40), 1.4)                          # zweiter Store: Cue 2
    assert len(p.executor(3).sequenz["cues"]) == 2


def test_vorlage_merkt_die_belegung_von_vorher(show):
    m = show.midi
    with pytest.raises(ValueError, match="keine Belegung von vorher"):
        m.vorher_zurueck()
    eigene = {"note:1:48": "fader:1", "note:1:49": "look:ruhig", "note:1:72": "grand"}
    for regler, aufgabe in eigene.items():
        m.belegen(regler, aufgabe)
    m.vorlage_laden("lpk25_pult")
    assert m.belegung != eigene and m.zustand()["vorher"] == 3
    assert midi.Midi(show).vorher["belegung"] == eigene      # gespeichert
    m.vorher_zurueck()
    assert m.belegung == eigene
    m.vorher_zurueck()                                      # nochmal: wieder die Vorlage
    assert m.belegung["note:*:51"] == "waehlen:2"
    m.vorher_zurueck()
    m.alles_loeschen()
    assert m.belegung == {}
    m.vorher_zurueck()                                      # auch „Alles löschen“ lässt sich zurückholen
    assert m.belegung == eigene
    with TestClient(erstelle_app(show)) as client:
        client.post("/api/midi/vorlage", json={"id": "apc_mini"})
        assert client.post("/api/midi/vorher").json()["belegung"][0]["regler"] in eigene


def test_keyboard_vorlage_nimmt_die_festgelegte_tiefste_taste(show):
    m = show.midi
    m.tastatur_setzen(36)                                  # Keyboard steht eine Oktave tiefer
    m.vorlage_laden("lpk25_pult")
    assert m.tastatur_tiefste == 36 and m.belegung["note:*:36"] == "cue:1" and m.belegung["note:*:60"] == "blackout"


class FalscherAusgang:
    """Statt eines echten Geräts: merkt sich, was geschickt wurde."""

    def __init__(self):
        self.nachrichten = []

    def send_message(self, nachricht):
        self.nachrichten.append(list(nachricht))


def test_rueckmeldung_laempchen_und_motorfader(show):
    _sequenz(show, "Song", 3, 2)
    m, p = show.midi, show.pult
    for e in p.executoren:
        e.fader = 0.0                                      # wie in einer echten Show: Fader unten
    m.vorlage_laden("xtouch_compact")
    assert m.rueckmeldung == "behringer" and m.belegung["cc:*:9"] == "grand"
    for nummer, aufgabe in ((16, "go:2"), (17, "waehlen:2"), (18, "cue:2"), (19, "blackout"), (20, "zurueck:2")):
        m.belegen(f"note:*:{nummer}", aufgabe)
    ausgang = FalscherAusgang()
    m._ausgang = ausgang
    m.rueckmelden(1.0)                                     # beim ersten Mal alles
    assert [0xB0, 2, 0] in ausgang.nachrichten and [0xB0, 9, 127] in ausgang.nachrichten
    assert [0x90, 16, 0] in ausgang.nachrichten and not any(n[1] == 20 for n in ausgang.nachrichten)   # Go− hat kein Lämpchen
    ausgang.nachrichten.clear()
    assert m.rueckmelden(1.1) == 0                         # nichts geändert: nichts geschickt
    p.go(2, 1.2)
    p.haupt = 1
    m.rueckmelden(1.3)
    assert [0xB0, 2, 127] in ausgang.nachrichten           # Go schiebt Fader 2 hoch: der Motorfader fährt mit
    assert [0x90, 16, 1] in ausgang.nachrichten and [0x90, 17, 1] in ausgang.nachrichten   # läuft, gewählt (Behringer: 1)
    ausgang.nachrichten.clear()
    p.goto(2, 1, 1.4)
    m.rueckmelden(1.5)
    assert ausgang.nachrichten == [[0x90, 18, 1]]          # Cue 2 ist dran
    ausgang.nachrichten.clear()
    p.seite_setzen(2)                                      # Seitenwechsel: Motorfader zeigen die neue Seite
    m.rueckmelden(1.6)
    assert [0xB0, 2, 0] in ausgang.nachrichten and [0x90, 16, 0] in ausgang.nachrichten
    p.seite_setzen(1)
    m.rueckmelden(1.7)
    ausgang.nachrichten.clear()
    m.verarbeiten(cc(1, 0), 2.0)                            # am Gerät bewegt: nicht dagegen fahren
    m.verarbeiten(cc(1, 64), 2.05)
    m.rueckmelden(2.1)
    assert not any(n[:2] == [0xB0, 1] for n in ausgang.nachrichten)
    m.rueckmelden(3.0)                                      # danach wieder (jetzt mit dem neuen Wert)
    assert [0xB0, 1, 64] in ausgang.nachrichten
    m.rueckmeldung_setzen("an")                             # andere Geräte: Lämpchen mit 127
    m.rueckmelden(3.1)
    assert [0x90, 16, 127] in ausgang.nachrichten
    m.rueckmeldung_setzen("aus")
    assert m.rueckmelden(3.2) == 0
    assert midi.Midi(show).rueckmeldung == "aus"
    with pytest.raises(ValueError):
        m.rueckmeldung_setzen("blinken")


def test_rueckmeldung_aus_ohne_geraet_und_fuer_lpk25(show):
    m = show.midi
    m.vorlage_laden("lpk25_pult")
    assert m.rueckmeldung == "aus"                         # Keyboard hat keine Lämpchen
    m.rueckmeldung_setzen("an")
    assert m.rueckmelden(1.0) == 0                         # kein Ausgang (kein Gerät): nichts
    with TestClient(erstelle_app(show)) as client:
        z = client.post("/api/midi/rueckmeldung", json={"art": "behringer"}).json()
        assert z["rueckmeldung"] == "behringer" and not z["ausgang"] and "aus" in z["rueckmeldungen"]
