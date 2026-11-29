"""Beenden und Neu-Öffnen ohne Absturz.

Am 29.11. stürzte die Lichtsteuerung beim Nutzer zweimal beim Beenden ab (PortAudio CloseStream: „pointer being
freed was not allocated“ / SIGSEGV). Ursachen: Show.stopp() lief zweimal gleichzeitig (uvicorn + start.beenden), und
AudioBetrieb.stoppen() schloss den Tonstrom von außen, während der Audio-Faden ihn beim Neu-Öffnen auch schloss.
Hier mit nachgebauten Tonströmen, die jedes gleichzeitige oder doppelte Schließen als Fehler melden.
"""
import threading
import time

import numpy as np

from lichtsteuerung import daten
from lichtsteuerung.audio import quellen
from lichtsteuerung.audio.betrieb import AudioBetrieb
from lichtsteuerung.audio.quellen import ABTASTRATE, BLOCK, AudioFehler, Eingang
from lichtsteuerung.show import Show

FEHLER = []


class StrengerStrom:
    """Wie ein PortAudio-Strom, nur strenger: gleichzeitiges oder zweites close() ist ein Fehler (echt: Absturz)."""

    def __init__(self):
        self.drin = 0
        self.geschlossen = False

    def stop(self):
        time.sleep(0.01)

    def close(self):
        self.drin += 1
        if self.drin > 1 or self.geschlossen:
            FEHLER.append("doppelt geschlossen")
        time.sleep(0.02)                               # Zeit, in der ein zweiter Faden dazwischenkommen könnte
        self.geschlossen = True
        self.drin -= 1


def eingang_mit(strom):
    e = Eingang.__new__(Eingang)                       # ohne echtes Gerät
    e.strom = strom
    return e


def test_eingang_schliessen_aus_vielen_faeden_genau_einmal():
    FEHLER.clear()
    e = eingang_mit(StrengerStrom())
    faeden = [threading.Thread(target=e.schliessen) for _ in range(20)]
    for f in faeden:
        f.start()
    for f in faeden:
        f.join()
    assert not FEHLER and e.strom is None


class LangsamWiederQuelle:
    """Ton reißt sofort ab; das Neu-Öffnen dauert 0,6 s (Mac wacht auf) – genau dann wird gestoppt."""

    alle = []

    def __init__(self):
        self.strom = StrengerStrom()
        self.eingang = eingang_mit(self.strom)
        LangsamWiederQuelle.alle.append(self)

    def lies(self):
        time.sleep(0.01)
        raise AudioFehler("Vom Audio-Eingang kommt nichts mehr.")

    def neu_oeffnen(self):
        self.schliessen()
        time.sleep(0.6)
        return LangsamWiederQuelle()

    def schliessen(self):
        self.eingang.schliessen()


def test_stoppen_waehrend_neu_oeffnen_schliesst_nie_doppelt(monkeypatch):
    FEHLER.clear()
    LangsamWiederQuelle.alle.clear()
    monkeypatch.setattr("lichtsteuerung.audio.betrieb.ERSTE_PAUSE_S", 0.05)
    betrieb = AudioBetrieb()
    betrieb.starten(LangsamWiederQuelle(), "Eingang: Test")
    time.sleep(0.3)                                    # jetzt hängt der Faden im Neu-Öffnen
    stopper = [threading.Thread(target=betrieb.stoppen) for _ in range(3)]   # mehrere stoppen gleichzeitig
    for f in stopper:
        f.start()
    for f in stopper:
        f.join(10)
    time.sleep(1.0)                                    # der Faden räumt selbst auf
    assert not FEHLER, FEHLER
    assert all(q.strom.geschlossen for q in LangsamWiederQuelle.alle)   # keine Quelle bleibt offen


def test_neu_starten_waehrend_alter_faden_neu_oeffnet(monkeypatch):
    """Quelle wechseln, während der alte Faden noch wartet: Er darf die neue Quelle weder ersetzen noch schließen."""
    FEHLER.clear()
    LangsamWiederQuelle.alle.clear()
    monkeypatch.setattr("lichtsteuerung.audio.betrieb.ERSTE_PAUSE_S", 0.05)
    betrieb = AudioBetrieb()
    betrieb.starten(LangsamWiederQuelle(), "alt")

    class GuteQuelle:
        def __init__(self):
            self.zu = False

        def lies(self):
            time.sleep(BLOCK / ABTASTRATE)
            return (np.random.default_rng(1).standard_normal(BLOCK) * 0.1).astype(np.float32)

        def schliessen(self):
            self.zu = True

    time.sleep(0.3)
    gut = GuteQuelle()
    betrieb.starten(gut, "neu")
    time.sleep(1.5)
    assert betrieb.quelle is gut and not gut.zu and betrieb.frisch() is not None
    betrieb.stoppen()
    assert gut.zu and not FEHLER


def test_fehler_in_einem_block_beendet_die_analyse_nicht():
    """Früher: ein Fehler in der Analyse = Faden tot für den Rest der Show (Automatik nur noch Grundlicht)."""
    class Quelle:
        def lies(self):
            time.sleep(BLOCK / ABTASTRATE)
            return (np.random.default_rng(2).standard_normal(BLOCK) * 0.1).astype(np.float32)

        def schliessen(self):
            pass

    betrieb = AudioBetrieb()
    betrieb.starten(Quelle(), "Test")
    time.sleep(0.3)
    echt = betrieb._analyse.verarbeite
    zaehler = {"n": 0}

    def manchmal_kaputt(*a, **k):
        zaehler["n"] += 1
        if zaehler["n"] % 3 == 0:
            raise ValueError("kaputter Block")
        return echt(*a, **k)

    betrieb._analyse.verarbeite = manchmal_kaputt
    time.sleep(0.6)
    vorher = betrieb.zeitpunkt
    time.sleep(0.4)
    assert betrieb._thread is not None and betrieb._thread.is_alive()
    assert betrieb.zeitpunkt > vorher                  # es kommen weiter Messwerte
    betrieb.stoppen()


def test_show_stopp_gleichzeitig_laeuft_einmal_und_blackout_zuerst(tmp_path):
    daten.einrichten(tmp_path / "d")
    show = Show(daten.Pfade(tmp_path / "d", daten.PROJEKT / "catalog"))
    reihenfolge = []
    show.ausgabe.ausschalten = lambda: reihenfolge.append("blackout")
    echt_ton = show.audio.stoppen
    show.audio.stoppen = lambda: (reihenfolge.append("ton"), time.sleep(0.2), echt_ton())
    faeden = [threading.Thread(target=show.stopp) for _ in range(2)]   # uvicorn + start.beenden
    for f in faeden:
        f.start()
    for f in faeden:
        f.join(10)
    assert reihenfolge == ["blackout", "ton"]


def test_beenden_blackout_auch_wenn_ein_schritt_kaputt_ist(tmp_path):
    daten.einrichten(tmp_path / "d")
    show = Show(daten.Pfade(tmp_path / "d", daten.PROJEKT / "catalog"))
    reihenfolge = []
    show.ausgabe.ausschalten = lambda: reihenfolge.append("blackout")

    def kaputt():
        raise RuntimeError("MIDI hängt")

    show.midi.stoppen = kaputt
    show.fernbedienung.ausschalten = lambda: reihenfolge.append("fernbedienung")
    show.stopp()
    assert reihenfolge == ["blackout", "fernbedienung"]                # nach dem Fehler geht es weiter


def test_fenster_fragt_vor_dem_schliessen_nur_wenn_dmx_an(tmp_path, monkeypatch):
    """Fenster schließen = Programm aus = Blackout. Mit DMX an fragt es nach, sonst nicht."""
    import sys
    import types

    import start

    class Fenster:
        confirm_close = None

    erstellt = {}

    def create_window(*a, **k):
        erstellt.update(k)
        erstellt["fenster"] = Fenster()
        return erstellt["fenster"]

    monkeypatch.setitem(sys.modules, "webview", types.SimpleNamespace(create_window=create_window, start=lambda: None))
    monkeypatch.setattr(start, "beenden", lambda show, server: None)
    daten.einrichten(tmp_path / "d")
    show = Show(daten.Pfade(tmp_path / "d", daten.PROJEKT / "catalog"))
    start.app_fenster("http://127.0.0.1:1", show, None)
    fenster = erstellt["fenster"]
    assert "Blackout" in erstellt["localization"]["global.quitConfirmation"]
    time.sleep(0.5)
    assert fenster.confirm_close is False                     # DMX aus: keine Rückfrage
    show.ausgabe.gewuenscht = True                            # DMX an (ohne echtes Enttec)
    time.sleep(0.5)
    assert fenster.confirm_close is True
    show.ausgabe.gewuenscht = False


def test_live_ansicht_haelt_den_server_nicht_an(tmp_path):
    """Hält jemand die Show-Sperre (zum Beispiel ein langer Vorgang), darf die 3D-Vorschau nicht den ganzen Server
    blockieren: andere Anfragen kommen weiter durch. Mit echtem uvicorn (eine Ereignis-Schleife wie in der App)."""
    import socket
    import urllib.request

    import uvicorn
    from websockets.sync.client import connect

    from lichtsteuerung.server import erstelle_app
    daten.einrichten(tmp_path / "d")
    show = Show(daten.Pfade(tmp_path / "d", daten.PROJEKT / "catalog"))
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    server = uvicorn.Server(uvicorn.Config(erstelle_app(show), host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=1)
            break
        except OSError:
            time.sleep(0.05)
    gehalten = threading.Event()

    def sperre_halten():
        with show.sperre:
            gehalten.set()
            time.sleep(2.0)

    try:
        with connect(f"ws://127.0.0.1:{port}/api/live", open_timeout=5) as ws:
            ws.recv(timeout=5)
            threading.Thread(target=sperre_halten).start()
            gehalten.wait(2)
            time.sleep(0.2)                                 # die Vorschau wartet jetzt auf die Sperre
            beginn = time.monotonic()
            urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5).read()
            dauer = time.monotonic() - beginn
        assert dauer < 0.8, f"Server stand {dauer:.1f} s"
    finally:
        server.should_exit = True
