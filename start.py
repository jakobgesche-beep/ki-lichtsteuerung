#!/usr/bin/env python3
"""Startet das Programm:  python start.py

Mit --netz ist die Oberfläche auch vom Tablet aus erreichbar. In der fertigen
App (Mac und Windows) öffnet sich statt des Browsers ein eigenes Fenster.
"""
import argparse
import json
import logging
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

import uvicorn

from lichtsteuerung import daten
from lichtsteuerung.server import erstelle_app
from lichtsteuerung.show import Show


def freier_port(wunsch: int) -> int:
    for port in (wunsch, 0):
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
                return probe.getsockname()[1]
            except OSError:
                continue
    raise OSError("Kein freier Port gefunden.")


def starte_server(show: Show, host: str, port: int) -> uvicorn.Server:
    konfiguration = uvicorn.Config(erstelle_app(show), host=host, port=port,
                                   log_level="warning", log_config=None)
    server = uvicorn.Server(konfiguration)
    threading.Thread(target=server.run, name="Server", daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    return server


def _sicher(aufgabe, *argumente) -> None:
    try:
        aufgabe(*argumente)
    except Exception:
        logging.exception("Automatische Sicherung")


def beenden(show: Show, server: uvicorn.Server) -> None:
    try:
        server.should_exit = True
        time.sleep(0.3)
        show.stopp()               # läuft nur einmal; ruft es uvicorn gerade auch auf, wird hier gewartet
    finally:
        os._exit(0)


def selbsttest(adresse: str) -> None:
    """Für die automatische Prüfung der gebauten App."""
    with urllib.request.urlopen(adresse + "/api/patch", timeout=10) as antwort:
        patch = json.load(antwort)
    with urllib.request.urlopen(adresse + "/api/katalog", timeout=10) as antwort:
        katalog = json.load(antwort)
    with urllib.request.urlopen(adresse + "/vendor/three.module.min.js", timeout=10) as antwort:
        assert antwort.status == 200
    assert len(patch["geraete"]) == 10 and katalog["gesamt"] > 600
    import sounddevice, soundfile  # noqa: E401,F401  Audio muss sich laden lassen
    import webview  # noqa: F401  das eigene Fenster muss sich laden lassen
    if sys.platform == "win32":
        import clr  # noqa: F401  unter Windows braucht das Fenster pythonnet
    from lichtsteuerung.dmx_ausgabe import standard_wege
    for weg in standard_wege():
        weg.suchen()                     # jeder Weg zum Enttec muss sich laden lassen (ohne Gerät: leere Liste)
    import anthropic  # noqa: F401  der Licht-Chat muss sich laden lassen (auch ohne Schlüssel)
    import rtmidi
    rtmidi.MidiIn().get_ports()          # MIDI muss sich laden lassen (ohne Gerät: leere Liste)
    from lichtsteuerung.licht_chat import MAX_UNIONEN, unionen, werkzeuge
    assert len(werkzeuge()) == 5 and unionen(werkzeuge()) <= MAX_UNIONEN   # sonst lehnt Claude jede Anfrage ab
    from lichtsteuerung.ki_show import SCHEMA
    assert unionen(SCHEMA) == 0                                              # KI-Lichtdesign laden
    # Die Musik-Analyse mit dem Takt-Folger muss in der gebauten App laufen: 12 s Takt rein, Beats und Tempo raus.
    from lichtsteuerung.audio.analyse import Analyse, beat_erkennung
    from lichtsteuerung.audio.quellen import BLOCK, erzeuge_takt
    analyse, ton, beats = Analyse(beat_erkennung()), erzeuge_takt(120, 12), 0
    for start in range(0, len(ton) - BLOCK, BLOCK):
        werte = analyse.verarbeite(ton[start:start + BLOCK])
        beats += werte.beat
    assert analyse.beat.name == "takt" and beats >= 8 and 110 <= werte.tempo_bpm <= 130, (beats, werte.tempo_bpm)
    # iPad-Pult: Netz-Server, Seite, Dateien und Live-Verbindung müssen in der gebauten App gehen
    netz = urllib.request.Request(adresse + "/api/netz/an", data=b"{}", method="POST",
                                  headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(netz, timeout=10) as antwort:
        port = json.load(antwort)["port"]
    try:
        for pfad in ("/pult/", "/pult/static/app.js", "/pult/static/stil.css", "/gemeinsam/dip.js"):
            with urllib.request.urlopen(f"http://127.0.0.1:{port}{pfad}", timeout=10) as antwort:
                assert antwort.status == 200 and len(antwort.read()) > 100, pfad
        from websockets.exceptions import ConnectionClosed
        from websockets.sync.client import connect
        with connect(f"ws://127.0.0.1:{port}/pult/ws", open_timeout=10) as ws:
            ws.send(json.dumps({"typ": "hallo", "token": "falsch"}))
            try:
                ws.recv(timeout=10)
                raise AssertionError("falscher Schlüssel wurde angenommen")
            except ConnectionClosed as zu:
                assert zu.rcvd is not None and zu.rcvd.code == 4401, zu
    finally:
        aus = urllib.request.Request(adresse + "/api/netz/aus", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(aus, timeout=10).read()
    print("Selbsttest bestanden")


def app_fenster(adresse: str, show: Show, server: uvicorn.Server) -> None:
    """Eigenes Fenster. Klappt das nicht, tut es auch der Browser."""
    try:
        import webview
        # Fenster schließen = Programm aus = Blackout. Solange DMX an ist, fragt das Fenster deshalb nach
        # (pywebview schaut erst beim Schließen auf confirm_close; ein kleiner Faden hält es aktuell).
        fenster = webview.create_window("Lichtsteuerung", adresse, width=1400, height=900, localization={
            "global.quitConfirmation": "DMX ist an: Beim Beenden geht das Licht auf der Bühne aus (Blackout). "
                                       "Lichtsteuerung wirklich beenden?",
            "global.quit": "Beenden", "global.cancel": "Abbrechen"})

        def rueckfrage_aktuell_halten():
            while True:
                fenster.confirm_close = bool(show.ausgabe.eingeschaltet)
                time.sleep(0.3)

        threading.Thread(target=rueckfrage_aktuell_halten, name="Fenster-Rückfrage", daemon=True).start()
        webview.start()
    except Exception:
        logging.exception("Fenster ließ sich nicht öffnen, nehme den Browser")
        webbrowser.open(adresse)
        threading.Event().wait()
    beenden(show, server)


def main() -> None:
    parser = argparse.ArgumentParser(description="Lichtsteuerung der Technik-AG")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--netz", action="store_true",
                        help="auch für andere Geräte im Netz erreichbar machen (Tablet)")
    parser.add_argument("--kein-browser", action="store_true", help="den Browser nicht selbst öffnen")
    parser.add_argument("--selbsttest", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    pfade = daten.standard_pfade()
    if daten.ALS_APP:
        from lichtsteuerung import logdrossel
        logdrossel.einrichten(pfade.wurzel / "logbuch.txt")      # höchstens 3 × 5 MB, keine Flut gleicher Meldungen
        for laut in ("httpx", "httpcore", "anthropic"):
            logging.getLogger(laut).setLevel(logging.WARNING)   # sonst eine Zeile pro Claude-Anfrage
    from lichtsteuerung import sicherung, umstellung
    if not args.selbsttest and not umstellung.erledigt(pfade.wurzel):
        # Vor dem Laden: Beim Laden richten sich alte Daten schon auf 4.0 ein. So bleibt der alte Stand unverändert
        # in sicherungen/vor-version-4.0-….zip (wird nie automatisch gelöscht).
        _sicher(sicherung.vor_umstellung_sichern, pfade.wurzel, umstellung.VERSION)
    show = Show(pfade)
    if not args.selbsttest:
        try:
            meldung = umstellung.umstellen(show)
            if meldung:
                daten.START_MELDUNGEN.append(meldung)
        except Exception:
            logging.exception("Umstellung auf %s", umstellung.VERSION)    # darf den Start nie verhindern
        # Bei jedem Start eine kleine Sicherung der Show (die letzten 10 bleiben, ohne Aufnahmen)
        threading.Thread(target=_sicher, args=(sicherung.automatisch_sichern, show.pfade.wurzel),
                         name="Sicherung", daemon=True).start()
    port = freier_port(args.port)
    adresse = f"http://localhost:{port}"
    server = starte_server(show, "0.0.0.0" if args.netz else "127.0.0.1", port)
    show.update.beenden = lambda: beenden(show, server)

    if args.selbsttest:
        # Fehler ergeben einen Exit-Code statt eines Fensters: Die Prüfung läuft ohne Bildschirm.
        try:
            selbsttest(adresse)
            code = 0
            if daten.ALS_APP:
                # Für die Prüfung im Bau: Ein Fenster-Programm hat keine Konsole für "bestanden".
                (daten.datenordner() / "selbsttest.txt").write_text("bestanden", encoding="utf-8")
        except BaseException:
            logging.exception("Selbsttest fehlgeschlagen")
            code = 1
        show.stopp()
        os._exit(code)
    show.update.im_hintergrund_pruefen()
    from lichtsteuerung import wachhalten
    wachhalten.einschalten()             # der Laptop schläft nicht ein, solange das Programm läuft
    if daten.ALS_APP:
        app_fenster(adresse, show, server)
        return
    print(f"Lichtsteuerung läuft: {adresse}  (Beenden mit Strg+C)")
    if not args.kein_browser:
        webbrowser.open(adresse)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        beenden(show, server)


if __name__ == "__main__":
    sys.exit(main())
