"""Belastungsprobe mit ECHTEM PortAudio: Öffnen, Schließen und Neu-Einlesen aus mehreren Fäden gleichzeitig.

Am 29.11. stürzte die Lichtsteuerung beim Nutzer zweimal in PortAudio CloseStream ab (doppelt geschlossen beim
Beenden bzw. nach „Audio-Eingang weg“). Die Tests im Repo prüfen das mit Attrappen; das hier mit dem echten Treiber.
Gedacht für den Bau-Rechner (Zweig mac-probe) mit „BlackHole 16ch“. Ein Absturz beendet den Prozess (Ende ≠ 0).

Aufruf: python werkzeuge/portaudio_stress.py [--geraet "BlackHole 16ch"] [--runden 40]
"""
import argparse
import random
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lichtsteuerung.audio.betrieb import AudioBetrieb  # noqa: E402
from lichtsteuerung.audio.quellen import Eingang  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--geraet", default="BlackHole 16ch")
    ap.add_argument("--runden", type=int, default=40)
    a = ap.parse_args()
    fehler = []

    # 1. Ein Eingang, viele Fäden schließen ihn gleichzeitig; dazu Neu-Öffnen (mit Neu-Einlesen von PortAudio)
    for runde in range(a.runden):
        e = Eingang(name=a.geraet, kanaele=(1, 2))
        aktionen = [e.schliessen] * 4 + [lambda: e.neu_oeffnen().schliessen()]
        random.shuffle(aktionen)
        faeden = [threading.Thread(target=f) for f in aktionen]
        for f in faeden:
            f.start()
        for f in faeden:
            f.join(10)
    print(f"1. {a.runden}× gleichzeitig schließen/neu öffnen: überlebt", flush=True)

    # 2. Audio-Betrieb wie in der Show: starten, Ton lesen, dann von zwei Seiten gleichzeitig stoppen (wie uvicorn
    #    und start.beenden beim Beenden), dazwischen Neustarts (Quelle wechseln)
    betrieb = AudioBetrieb()
    for runde in range(a.runden):
        betrieb.starten(Eingang(name=a.geraet, kanaele=(1, 2)), "Stress")
        time.sleep(random.uniform(0.02, 0.25))
        if runde % 3 == 0:
            betrieb.starten(Eingang(name=a.geraet, kanaele=(1, 2)), "Stress neu")   # Quelle wechseln
            time.sleep(random.uniform(0.02, 0.15))
        stopper = [threading.Thread(target=betrieb.stoppen) for _ in range(2)]
        for f in stopper:
            f.start()
        for f in stopper:
            f.join(10)
        if any(f.is_alive() for f in stopper):
            fehler.append(f"Runde {runde}: stoppen hängt")
    print(f"2. {a.runden}× starten/Quelle wechseln/doppelt stoppen: überlebt", flush=True)

    # 3. Erzwungener Abriss: Audio-Faden öffnet neu, während gestoppt wird
    for runde in range(a.runden // 2):
        betrieb.starten(Eingang(name=a.geraet, kanaele=(1, 2)), "Abriss")
        time.sleep(0.1)
        quelle = betrieb.quelle
        threading.Thread(target=lambda: quelle.neu_oeffnen().schliessen()).start()      # wie nach dem Aufwachen
        time.sleep(random.uniform(0.0, 0.1))
        betrieb.stoppen()
    print(f"3. {a.runden // 2}× Neu-Öffnen während des Stoppens: überlebt", flush=True)
    print("ERGEBNIS:", "alles gut" if not fehler else fehler)
    return 1 if fehler else 0


if __name__ == "__main__":
    sys.exit(main())
