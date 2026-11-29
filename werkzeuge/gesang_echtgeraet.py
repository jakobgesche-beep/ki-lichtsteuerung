"""Gesang mit einem ECHTEN Ton-Gerät prüfen (Core Audio, AUHAL) – ohne X32.

Gedacht für den Bau-Rechner bei GitHub (Zweig mac-probe) mit „BlackHole 16ch“: einem virtuellen Gerät mit 16 Ein- und
Ausgängen, bei dem alles, was auf Ausgang k geht, auf Eingang k wieder ankommt (wie ein Kabel). So läuft derselbe Weg
wie am X32:

    Messprogramm → Ausgang 1–4 → (Kabel) → Eingang 1–4 → GESANG → Ausgang 9–12 → (Kabel) → Eingang 9–12 → Messprogramm

Geprüft:
  1. Ton kommt durch, auf dem richtigen Kanal, im richtigen Pegel (Neutral = wie rein, Ausgang −6 dB = 6 dB leiser),
     bearbeitete Linie (Lead-Gesang Frau) klingt nicht kaputt, alle anderen Kanäle bleiben still.
  2. Verzögerung durch Gesang (Impuls auf Kanal 4 → 12), Lesefehler 0, keine Stations-Fehler.
  3. Core Audio startet neu (wie ein Treiber-Schluckauf): Gesang fängt sich und der Ton läuft wieder.
  4. Abtastrate wechselt (48 → 44,1 kHz, wie am Pult umgestellt): Gesang startet mit der neuen neu.
  5. Gerät verschwindet (wie USB-Kabel gezogen): rotes Banner „auf die Clean-Kanäle“, Gerät wieder da → Ton läuft.
Schritte 3–5 brauchen sudo (nur mit --mit-sudo, auf dem Bau-Rechner).

Aufruf: python werkzeuge/gesang_echtgeraet.py [--geraet "BlackHole 16ch"] [--gesang gesang/build/Gesang] [--mit-sudo]
Ende 0 = alles gut, 1 = Fehler gefunden, 3 = Eingang ist still (keine Mikrofon-Erlaubnis für das Messprogramm).
"""
import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import numpy as np
import sounddevice as sd

PROJEKT = Path(__file__).resolve().parent.parent
probleme = []


def pruefe(gut, text):
    print(("  ok    " if gut else "  FEHLER ") + text, flush=True)
    if not gut:
        probleme.append(text)
    return gut


def db(x):
    return 20 * np.log10(np.sqrt(np.mean(np.square(x.astype(np.float64)))) + 1e-12)


class Motor:
    def __init__(self, gesang, geraet):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        self.port = s.getsockname()[1]
        s.close()
        self.daten = Path(tempfile.mkdtemp(prefix="gesang-echt-"))
        linien = [{"name": n, "an": True, "eingang": e, "ausgang": a, "clean_kanal": f"Kanal {e}"}
                  for n, e, a in [("Neutral", 1, 9), ("Lead", 2, 10), ("Leiser", 3, 11), ("Impuls", 4, 12)]]
        (self.daten / "einstellungen.json").write_text(json.dumps({"geraet": geraet, "puffer": 64, "linien": linien}))
        umgebung = {**os.environ, "GESANG_PORT": str(self.port), "GESANG_DATEN": str(self.daten)}
        self.log = open(self.daten / "motor.log", "w")
        self.p = subprocess.Popen([str(gesang), "--motor"], env=umgebung, stdout=self.log, stderr=subprocess.STDOUT)

    def stand(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/stand", timeout=3) as a:
            return json.load(a)

    def post(self, pfad, daten):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{pfad}", data=json.dumps(daten).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as a:
            return json.load(a)

    def warten(self, bedingung, sekunden):
        ende = time.monotonic() + sekunden
        s = None
        while time.monotonic() < ende:
            try:
                s = self.stand()
                if bedingung(s):
                    return s
            except OSError:
                pass
            time.sleep(0.2)
        return s

    def ende(self):
        self.p.terminate()
        try:
            self.p.wait(5)
        except subprocess.TimeoutExpired:
            self.p.kill()


def messsignal(rate, sekunden=3.0):
    """16 Kanäle: 1 = 1 kHz −20 dBFS, 2 = Stimme 220 Hz, 3 = Rauschen −24 dBFS, 4 = Impulse alle 0,5 s, Rest still."""
    n = int(rate * sekunden)
    t = np.arange(n) / rate
    aus = np.zeros((n, 16), np.float32)
    aus[:, 0] = 0.1 * np.sin(2 * np.pi * 1000 * t)
    phase = 2 * np.pi * np.cumsum(220 * 2 ** ((10 / 1200) * np.sin(2 * np.pi * 5 * t))) / rate
    stimme = sum(np.sin(k * phase) / k for k in range(1, 9))
    aus[:, 1] = 0.25 * stimme / np.max(np.abs(stimme))
    aus[:, 2] = np.random.default_rng(1).normal(0, 10 ** (-24 / 20), n)
    for k in range(int(rate * 0.5), n - int(rate * 0.1), int(rate * 0.5)):
        aus[k, 3] = 0.5
    return aus


def spielen_und_aufnehmen(geraet, rate):
    aus = messsignal(rate)
    ein = sd.playrec(aus, samplerate=rate, channels=16, device=geraet, dtype="float32", blocking=True)
    return aus, ein


def verzoegerung(gespielt, aufgenommen, rate):
    """Abstand der Impulse (Spitzen) in ms."""
    a = np.flatnonzero(gespielt > 0.25)
    b = []
    for k in a:
        stueck = np.abs(aufgenommen[k:k + int(rate * 0.1)])
        if stueck.max() > 0.1:
            b.append(int(np.argmax(stueck)))
    return 1000 * np.median(b) / rate if b else None


def ton_pruefen(geraet, rate, motor, ausfuehrlich=True):
    aus, ein = spielen_und_aufnehmen(geraet, rate)
    rest = slice(int(rate * 0.6), int(rate * 2.8))         # Anfang auslassen (Einschwingen)
    if db(ein[rest, 0]) < -90:
        print("  Eingang ist ganz still – das Messprogramm darf den Eingang nicht lesen (Mikrofon-Erlaubnis).")
        return None
    pruefe(abs(db(ein[rest, 0]) - db(aus[rest, 0])) < 0.5, f"Kabel (ohne Gesang) Kanal 1 → 1: {db(ein[rest, 0]):.1f} dBFS")
    pruefe(abs(db(ein[rest, 8]) - db(aus[rest, 0])) < 1.0, f"Gesang Neutral 1 → 9: {db(ein[rest, 8]):.1f} dBFS (rein {db(aus[rest, 0]):.1f})")
    spektrum = np.abs(np.fft.rfft(ein[rest, 8] * np.hanning(rest.stop - rest.start)))
    spitze = np.fft.rfftfreq(rest.stop - rest.start, 1 / rate)[np.argmax(spektrum)]
    pruefe(abs(spitze - 1000) < 5, f"auf Kanal 9 kommt der 1-kHz-Ton an ({spitze:.0f} Hz)")
    pruefe(-30 < db(ein[rest, 9]) < -6, f"Gesang Lead-Gesang Frau 2 → 10: {db(ein[rest, 9]):.1f} dBFS (rein {db(aus[rest, 1]):.1f})")
    pruefe(np.max(np.abs(ein[:, 9])) < 0.9, f"Lead nie über der Limiter-Decke ({np.max(np.abs(ein[:, 9])):.2f})")
    pruefe(abs(db(ein[rest, 10]) - (db(aus[rest, 2]) - 6)) < 1.0, f"Gesang Ausgang −6 dB 3 → 11: {db(ein[rest, 10]):.1f} dBFS (rein {db(aus[rest, 2]):.1f})")
    still = [k + 1 for k in list(range(4, 8)) + list(range(12, 16)) if db(ein[:, k]) > -90]
    pruefe(not still, f"alle anderen Kanäle still (laut: {still or 'keiner'})")
    kabel = verzoegerung(aus[:, 3], ein[:, 3], rate)
    mit = verzoegerung(aus[:, 3], ein[:, 11], rate)
    if ausfuehrlich and kabel is not None and mit is not None:
        pruefe(0 < mit - kabel < 15, f"Verzögerung durch Gesang: {mit - kabel:.1f} ms (Kabel allein {kabel:.1f} ms)")
    s = motor.stand()
    pruefe(s["zustand"] == "laeuft" and s["lesefehler"] == 0, f"Motor: {s['zustand']}, Lesefehler {s['lesefehler']}, Rechenzeit {s['rechenzeit']}")
    pruefe(all(l["zustand"] == "ok" and not l.get("eingang_still") for l in s["linien"]),
           f"alle 4 Linien ok: {[(l['name'], l['zustand']) for l in s['linien']]}")
    return True


def coreaudio_neu():
    subprocess.run(["sudo", "killall", "coreaudiod"], check=False)
    time.sleep(3)
    sd._terminate()
    sd._initialize()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--geraet", default="BlackHole 16ch")
    ap.add_argument("--gesang", default=str(PROJEKT / "gesang" / "build" / "Gesang"))
    ap.add_argument("--mit-sudo", action="store_true")
    a = ap.parse_args()
    print(f"Geräte: {[d['name'] for d in sd.query_devices()]}")
    info = sd.query_devices(a.geraet)
    print(f"Gerät „{a.geraet}“: {info['max_input_channels']} ein, {info['max_output_channels']} aus, {info['default_samplerate']:.0f} Hz")
    motor = Motor(a.gesang, a.geraet)
    try:
        s = motor.warten(lambda s: s["zustand"] == "laeuft", 20)
        if not pruefe(s and s["zustand"] == "laeuft", f"Gesang startet auf dem Gerät ({s and s['zustand']}: {s and s['meldung']})"):
            print((motor.daten / "motor.log").read_text()[-2000:])
            return 1
        print(f"  Gesang: {s['geraet']}, {s['rate']:.0f} Hz, Puffer {s['puffer']}, Mikrofon-Erlaubnis: {s.get('mikrofon')}")
        motor.post("/api/preset", {"linie": 0, "name": "Neutral"})
        motor.post("/api/preset", {"linie": 1, "name": "Lead-Gesang Frau"})
        motor.post("/api/preset", {"linie": 2, "name": "Neutral"})
        motor.post("/api/setzen", {"linie": 2, "werte": {"ausgang_db": -6}})
        motor.post("/api/preset", {"linie": 3, "name": "Neutral"})
        time.sleep(0.5)

        print("1/2. Ton durch Gesang (48 kHz)")
        if ton_pruefen(a.geraet, 48000, motor) is None:
            return 3
        # Wie lange sind die Rückwege still, wenn eine Linie an/aus geschaltet wird (Ton-Weg startet neu)?
        import threading
        aus = messsignal(48000, 4.0)
        umschalten = threading.Timer(1.5, lambda: motor.post("/api/setzen", {"linie": 3, "werte": {"an": False}}))
        umschalten.start()
        ein = sd.playrec(aus, samplerate=48000, channels=16, device=a.geraet, dtype="float32", blocking=True)
        umschalten.join()
        huelle = np.abs(ein[:, 8])
        fenster = 240                                           # 5 ms
        still = [k for k in range(int(48000 * 1.0), len(huelle) - fenster, fenster) if huelle[k:k + fenster].max() < 0.01]
        print(f"  Linie aus → Ton-Weg startet neu: Kanal 9 still für etwa {len(still) * 5} ms (Ton von Linie 1 lief weiter: "
              f"{db(ein[int(48000 * 3.0):, 8]):.1f} dBFS danach)", flush=True)
        pruefe(len(still) * 5 < 1000, "Unterbrechung beim Umschalten unter 1 s")
        motor.post("/api/setzen", {"linie": 3, "werte": {"an": True}})
        motor.warten(lambda s: s["zustand"] == "laeuft", 10)
        time.sleep(0.5)
        # Ein Block Einstellungen während der Ton läuft (wie am Handy): darf nichts kaputt machen
        for k in range(20):
            motor.post("/api/setzen", {"linie": 1, "werte": {"eingang_db": (k % 5) - 2}})
        motor.post("/api/setzen", {"linie": 1, "werte": {"eingang_db": 0}})

        if a.mit_sudo:
            print("3. Core Audio startet neu (Treiber-Schluckauf)")
            coreaudio_neu()
            s = motor.warten(lambda s: s["zustand"] == "laeuft" and s["neustarts"] >= 1, 20)
            pruefe(s and s["zustand"] == "laeuft" and s["neustarts"] >= 1,
                   f"Gesang fängt sich ({s and s['zustand']}, Neustarts {s and s['neustarts']}, {s and s['warnungen'][-2:]})")
            ton_pruefen(a.geraet, 48000, motor, ausfuehrlich=False)

            print("4. Abtastrate 48 → 44,1 kHz (wie am Pult umgestellt)")
            with sd.OutputStream(device=a.geraet, samplerate=44100, channels=2,
                                 extra_settings=sd.CoreAudioSettings(change_device_parameters=True)):
                time.sleep(0.5)
            s = motor.warten(lambda s: s["zustand"] == "laeuft" and abs(s["rate"] - 44100) < 1, 10)
            pruefe(s and abs(s["rate"] - 44100) < 1, f"Gesang läuft mit {s and s['rate']:.0f} Hz ({s and s['warnungen'][-1:]})")
            ton_pruefen(a.geraet, 44100, motor, ausfuehrlich=False)
            with sd.OutputStream(device=a.geraet, samplerate=48000, channels=2,
                                 extra_settings=sd.CoreAudioSettings(change_device_parameters=True)):
                time.sleep(0.5)
            motor.warten(lambda s: abs(s["rate"] - 48000) < 1, 10)

            print("5. Gerät verschwindet (wie USB-Kabel gezogen) und kommt wieder")
            treiber = Path("/Library/Audio/Plug-Ins/HAL/BlackHole16ch.driver")
            weg = Path(tempfile.mkdtemp()) / treiber.name
            if treiber.exists():
                subprocess.run(["sudo", "mv", str(treiber), str(weg)], check=True)
                coreaudio_neu()
                s = motor.warten(lambda s: s["zustand"] == "geraet_fehlt", 15)
                pruefe(s and s["zustand"] == "geraet_fehlt" and s["banner_art"] == "rot" and "CLEAN" in s["banner"],
                       f"Gerät weg → {s and s['zustand']}: „{s and s['banner'][:80]}“")
                subprocess.run(["sudo", "mv", str(weg), str(treiber)], check=True)
                coreaudio_neu()
                s = motor.warten(lambda s: s["zustand"] == "laeuft", 20)
                pruefe(s and s["zustand"] == "laeuft", f"Gerät wieder da → {s and s['zustand']}")
                time.sleep(1)
                ton_pruefen(a.geraet, 48000, motor, ausfuehrlich=False)
            else:
                pruefe(False, f"Treiber nicht gefunden: {treiber}")
        pruefe(motor.p.poll() is None, "Gesang lief die ganze Zeit (kein Absturz)")
    finally:
        motor.ende()
        print("\n--- Motor-Log (Ende) ---\n" + (motor.daten / "motor.log").read_text()[-1500:])
    print("\nERGEBNIS:", "alles gut" if not probleme else f"{len(probleme)} Fehler: {probleme}")
    return 1 if probleme else 0


if __name__ == "__main__":
    sys.exit(main())
