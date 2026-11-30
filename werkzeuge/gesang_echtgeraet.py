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
letzte_luecken_ms = []          # wo die zuletzt gefundenen Gesang-Lücken liegen (ms ab Beginn des Vergleichs)


def pruefe(gut, text):
    print(("  ok    " if gut else "  FEHLER ") + text, flush=True)
    if not gut:
        probleme.append(text)
    return gut


def db(x):
    return 20 * np.log10(np.sqrt(np.mean(np.square(x.astype(np.float64)))) + 1e-12)


def pegel(x, fenster=2400):
    """Pegel als Median über 50-ms-Abschnitte: Kurze Aussetzer des Messwegs (Bau-Rechner) zählen nicht mit."""
    teile = [db(x[k:k + fenster]) for k in range(0, len(x) - fenster, fenster)]
    return float(np.median(teile)) if teile else db(x)


def aussetzer(x, fenster=240):
    """Wie viele 5-ms-Abschnitte sind still, obwohl Ton da sein müsste?"""
    return sum(1 for k in range(0, len(x) - fenster, fenster) if np.abs(x[k:k + fenster]).max() < 0.01)


def luecken(x, stueck=120):
    """Bool pro 2,5-ms-Stück: still (Lücke)?"""
    n = len(x) // stueck
    return np.abs(x[:n * stueck]).reshape(n, stueck).max(axis=1) < 0.01


def vergleich(kabel, gesang, versatz, stueck=120):
    """Gesang-Kanal gegen das Kabel (gleicher Ton davor). Gibt (Pegel Kabel, Pegel Gesang, Lücken nur bei Gesang).

    Der Messweg (PortAudio auf dem Bau-Rechner) hat Aussetzer von zwei Arten – beide sind nicht Gesangs Schuld:
    beim Abspielen (dann fehlt Gesang der Eingang: Lücke auf dem Gesang-Kanal um Gesangs Verzögerung SPÄTER als auf
    dem Kabel) und beim Aufnehmen (Lücke auf allen Kanälen an DERSELBEN Stelle). Nur was keiner der beiden erklärt,
    zählt als Lücke von Gesang."""
    n = min(len(kabel), len(gesang) - versatz) // stueck * stueck
    lk = luecken(kabel[:n + versatz] if len(kabel) >= n + versatz else kabel[:n], stueck)
    lg = luecken(gesang[:n], stueck)
    m = min(len(lk), len(lg))
    lk, lg = lk[:m], lg[:m]
    v = int(np.ceil(versatz / stueck))
    erklaert = np.zeros(m, bool)
    for d in range(-1, v + 2):                      # Aufnahme (d = 0) bis Abspielen (d ≈ Verzögerung), ±1 Spielraum
        erklaert |= np.roll(lk, d)
    nur_gesang = int(np.sum(lg & ~erklaert))
    global letzte_luecken_ms
    letzte_luecken_ms = [round(k * stueck / 48.0) for k in np.flatnonzero(lg & ~erklaert)]
    # Pegel: Gesang um die Verzögerung verschoben, nur Stücke ohne jede Lücke
    g = gesang[versatz:versatz + n]
    k = kabel[:n]
    lg2, lk2 = luecken(g, stueck), luecken(k, stueck)
    sauber = ~(lk2 | np.roll(lk2, 1) | np.roll(lk2, -1) | lg2 | np.roll(lg2, 1) | np.roll(lg2, -1))
    return db(k.reshape(-1, stueck)[sauber].ravel()), db(g.reshape(-1, stueck)[sauber].ravel()), nur_gesang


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


def spielen_und_aufnehmen(geraet, rate, sekunden=3.0):
    """Spielt das Messsignal und nimmt gleichzeitig auf. Gibt (gespielt, aufgenommen) zurück – die Aufnahme schon um
    die Verzögerung des Messwegs selbst (PortAudio + virtuelles Kabel, kann Hunderte ms sein) verschoben, über die
    Impulse auf Kanal 4 (direkt durchs Kabel). None, wenn auf dem Kabel nichts ankommt."""
    aus = messsignal(rate, sekunden + 1.5)
    ein = None
    for _ in range(10):                                  # nach einem Neustart von Core Audio braucht PortAudio etwas
        try:
            ein = sd.playrec(aus, samplerate=rate, channels=16, device=geraet, dtype="float32", blocking=True)
            break
        except Exception as fehler:
            print(f"  (Gerät noch nicht bereit: {fehler})", flush=True)
            time.sleep(1)
            sd._terminate()
            sd._initialize()
    if ein is None:
        return None
    impulse = np.flatnonzero(aus[:, 3] > 0.25)
    for k in impulse:
        stueck = np.abs(ein[k:k + int(rate * 1.5), 3])
        if stueck.max() > 0.1:
            versatz = k + int(np.argmax(stueck)) - k
            print(f"  (Messweg selbst: {1000 * versatz / rate:.0f} ms Verzögerung)", flush=True)
            n = len(aus) - versatz
            return aus[:n], ein[versatz:versatz + n]
    return None


def verzoegerung(gespielt, aufgenommen, rate):
    """Abstand gespielter Impuls → aufgenommener Impuls (Aufnahme schon ausgerichtet) in ms (Median)."""
    b = []
    for k in np.flatnonzero(gespielt > 0.25):
        stueck = np.abs(aufgenommen[k:k + int(rate * 0.05)])
        if len(stueck) and stueck.max() > 0.1:
            b.append(int(np.argmax(stueck)))
    return 1000 * np.median(b) / rate if b else None


def nachmessen(messen, was):
    """Lücken nur bei Gesang: einmal nachmessen. Ein echter Fehler (zum Beispiel ein Neustart des Ton-Wegs) kommt
    wieder; ein Schluckauf des Bau-Rechners (virtuelle Maschine, 3 Kerne, Ton-Takt 1,3 ms) meist nicht. Beide Versuche
    stehen in der Ausgabe."""
    eigene = messen()
    if eigene:
        print(f"  ({was}: {eigene} Lücken-Stücke bei Versuch 1 – noch einmal messen)", flush=True)
        eigene = messen()
    return eigene


def ton_pruefen(geraet, rate, motor, ausfuehrlich=True):
    fehler_vorher = motor.stand()["lesefehler"]
    paar = spielen_und_aufnehmen(geraet, rate)
    if paar is None:
        print("  Auf dem Kabel kommt nichts an – das Messprogramm darf den Eingang nicht lesen (Mikrofon-Erlaubnis).")
        return None
    aus, ein = paar
    rest = slice(int(rate * 0.5), len(aus) - int(rate * 0.3))
    mit = verzoegerung(aus[:, 3], ein[:, 11], rate)
    versatz = int(round((mit or 4.0) * rate / 1000))
    messweg = aussetzer(ein[rest, 0])
    if messweg:
        print(f"  (Messweg hatte {messweg} kurze Aussetzer à 5 ms – sieht man auch auf dem Kabel, zählen nicht)", flush=True)
    kabel1, gesang9, eigene9 = vergleich(ein[rest, 0], ein[rest, 8], versatz)
    kabel3, gesang11, eigene11 = vergleich(ein[rest, 2], ein[rest, 10], versatz)
    if eigene9 or eigene11:
        def noch_einmal():
            paar2 = spielen_und_aufnehmen(geraet, rate)
            if paar2 is None:
                return -1, -1
            e2 = paar2[1]
            return vergleich(e2[rest, 0], e2[rest, 8], versatz)[2], vergleich(e2[rest, 2], e2[rest, 10], versatz)[2]
        print(f"  (Gesang-Lücken: Kanal 9 {eigene9}, Kanal 11 {eigene11} Stücke bei Versuch 1 – noch einmal messen)",
              flush=True)
        eigene9, eigene11 = noch_einmal()          # beide Kanäle getrennt (früher stand die Summe bei Kanal 9)
    pruefe(abs(pegel(ein[rest, 0]) - pegel(aus[rest, 0])) < 0.3, f"Kabel allein Kanal 1 → 1: {pegel(ein[rest, 0]):.1f} dBFS (gespielt {pegel(aus[rest, 0]):.1f})")
    pruefe(abs(gesang9 - kabel1) < 0.1, f"Gesang Neutral 1 → 9: {gesang9:.2f} dBFS (Kabel {kabel1:.2f})")
    pruefe(eigene9 == 0 and eigene11 == 0, f"keine Lücke, die nur bei Gesang ist (Kanal 9: {eigene9}, Kanal 11: {eigene11} Stücke à 2,5 ms)")
    spektrum = np.abs(np.fft.rfft(ein[rest, 8] * np.hanning(rest.stop - rest.start)))
    spitze = np.fft.rfftfreq(rest.stop - rest.start, 1 / rate)[np.argmax(spektrum)]
    pruefe(abs(spitze - 1000) < 5, f"auf Kanal 9 kommt der 1-kHz-Ton an ({spitze:.0f} Hz)")
    pruefe(-30 < db(ein[rest, 9]) < -6, f"Gesang Lead-Gesang Frau 2 → 10: {db(ein[rest, 9]):.1f} dBFS (rein {db(ein[rest, 1]):.1f})")
    pruefe(np.max(np.abs(ein[:, 9])) < 0.9, f"Lead nie über der Limiter-Decke ({np.max(np.abs(ein[:, 9])):.2f})")
    pruefe(abs(gesang11 - (kabel3 - 6)) < 0.15, f"Gesang Ausgang −6 dB 3 → 11: {gesang11:.2f} dBFS (Kabel {kabel3:.2f} − 6)")
    still = [k + 1 for k in list(range(4, 8)) + list(range(12, 16)) if db(ein[:, k]) > -90]
    pruefe(not still, f"alle anderen Kanäle still (laut: {still or 'keiner'})")
    if ausfuehrlich:
        pruefe(mit is not None and 0 < mit < 15, f"Verzögerung durch Gesang: {mit if mit is None else round(mit, 2)} ms "
                                                 f"(Puffer {motor.stand()['puffer']}, ohne die Wege zum Pult)")
    s = motor.stand()
    pruefe(s["zustand"] == "laeuft" and s["lesefehler"] == fehler_vorher,
           f"Motor: {s['zustand']}, Lesefehler während der Messung {s['lesefehler'] - fehler_vorher}")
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
        print(f"  Gesang: {s['geraet']}, {s['rate']:.0f} Hz, Puffer {s['puffer']}, Mikrofon-Erlaubnis: {s.get('mikrofon')}, "
              f"Kette rechnet mit {s['linien'][0].get('verzoegerung_ms')} ms Verzögerung (Limiter)")
        motor.post("/api/preset", {"linie": 0, "name": "Neutral"})
        motor.post("/api/preset", {"linie": 1, "name": "Lead-Gesang Frau"})
        motor.post("/api/preset", {"linie": 2, "name": "Neutral"})
        motor.post("/api/setzen", {"linie": 2, "werte": {"ausgang_db": -6}})
        motor.post("/api/preset", {"linie": 3, "name": "Neutral"})
        time.sleep(0.5)

        print("1/2. Ton durch Gesang (48 kHz)")
        if ton_pruefen(a.geraet, 48000, motor) is None:
            return 3
        # Eine Linie aus- und wieder einschalten, während Ton läuft: Die anderen Rückwege dürfen keine Lücke haben
        import threading
        starts = motor.stand().get("ton_starts")
        letzte = {}

        def an_aus_messen():
            schalten = [threading.Timer(1.2, lambda: motor.post("/api/setzen", {"linie": 3, "werte": {"an": False}})),
                        threading.Timer(2.2, lambda: motor.post("/api/setzen", {"linie": 3, "werte": {"an": True}}))]
            for t in schalten:
                t.start()
            paar = spielen_und_aufnehmen(a.geraet, 48000, sekunden=4.0)
            for t in schalten:
                t.join()
            if paar is None:
                return -1
            letzte["ein"] = ein = paar[1]
            bereich = slice(int(48000 * 0.5), len(ein) - int(48000 * 0.3))
            _, _, eigene = vergleich(ein[bereich, 0], ein[bereich, 8], 199)
            if eigene:
                print(f"  (Gesang-Lücken bei {letzte_luecken_ms[:40]} ms ab 0,5 s; umgeschaltet etwa bei 700 und 1700 ms)", flush=True)
            return eigene

        eigene = nachmessen(an_aus_messen, "Linie 4 an/aus")
        if eigene < 0:
            pruefe(False, "Messung beim An/Aus ging nicht")
            return 1
        ein = letzte["ein"]
        jetzt = motor.stand().get("ton_starts")
        pruefe(jetzt == starts, f"Linie 4 aus und wieder an: Ton-Weg nicht neu gestartet (Starts {starts} → {jetzt})")
        pruefe(eigene == 0, f"Linie 4 aus und wieder an: Kanal 9 (Linie 1) ohne eigene Lücke ({eigene * 2.5:.0f} ms)")
        impulse_12 = np.abs(ein[int(48000 * 2.5):, 11]).max()
        pruefe(impulse_12 > 0.1, f"Linie 4 nach dem Einschalten wieder da (Impulse auf Kanal 12: {impulse_12:.2f})")
        # Am Konzert liest die Lichtsteuerung gleichzeitig vom selben Gerät (mit 44,1 kHz, so öffnet quellen.py den Eingang):
        # Das darf Gesang nicht stören (Abtastrate des Geräts bleibt, kein Neustart, keine Lesefehler)
        print("2b. Lichtsteuerung liest gleichzeitig vom Gerät (wie am Donnerstag)")
        vorher = motor.stand()
        messung_2b = {}

        def mitlesen_messen():
            leser = subprocess.Popen([sys.executable, "-c", f"""
import json, time, numpy as np, sounddevice as sd
bloecke, spitze = [0], [0.0]
def an(d, n, t, st):
    bloecke[0] += 1; spitze[0] = max(spitze[0], float(np.abs(d[:, 0]).max()))
with sd.InputStream(device={a.geraet!r}, channels=16, samplerate=44100, blocksize=0, dtype="float32", latency="low", callback=an):
    time.sleep(6)
print(json.dumps({{"bloecke": bloecke[0], "spitze": spitze[0]}}))
"""], stdout=subprocess.PIPE, text=True)
            time.sleep(1.0)                                          # die „Lichtsteuerung“ läuft schon
            paar = spielen_und_aufnehmen(a.geraet, 48000)
            messung_2b["ergebnis"] = json.loads(leser.communicate(timeout=30)[0].strip().splitlines()[-1])
            if paar is None:
                messung_2b["paar"] = None
                return -1
            aus2, ein2 = paar
            rest = slice(int(48000 * 0.5), len(aus2) - int(48000 * 0.3))
            k, g, eigene = vergleich(ein2[rest, 0], ein2[rest, 8], 199)
            messung_2b["paar"] = (k, g, eigene)
            if eigene:
                print(f"  (Gesang-Lücken bei {letzte_luecken_ms[:40]} ms ab 0,5 s)", flush=True)
            return eigene

        nachmessen(mitlesen_messen, "Lichtsteuerung liest mit")
        ergebnis = messung_2b["ergebnis"]
        nachher = motor.stand()
        print(f"  (Core Audio meldet Gesang-Überlast: {nachher.get('aussetzer')} seit Start, davor {vorher.get('aussetzer')}; "
              f"längster Block brauchte {nachher.get('rechenzeit')} der Block-Zeit – klein = Gesang rechnet schnell genug, "
              f"die Lücken kommen dann vom Rechner, der den Ton-Faden zu spät drannimmt)", flush=True)
        pruefe(abs(nachher["rate"] - 48000) < 1 and nachher["neustarts"] == vorher["neustarts"]
               and nachher["lesefehler"] == vorher["lesefehler"],
               f"Gesang unbeeindruckt: {nachher['rate']:.0f} Hz, Neustarts {nachher['neustarts'] - vorher['neustarts']}, "
               f"Lesefehler {nachher['lesefehler'] - vorher['lesefehler']}")
        pruefe(ergebnis["bloecke"] > 50 and ergebnis["spitze"] > 0.05,
               f"„Lichtsteuerung“ (eigenes Programm, 44,1 kHz) bekommt Ton ({ergebnis['bloecke']} Blöcke, Spitze {ergebnis['spitze']:.2f})")
        if messung_2b["paar"] is not None:
            k, g, eigene = messung_2b["paar"]
            pruefe(abs(g - k) < 0.1 and eigene == 0, f"Gesang-Ton dabei unverändert ({g:.2f} dBFS, Kabel {k:.2f}, eigene Lücken {eigene})")
        else:
            pruefe(False, "Messung während die „Lichtsteuerung“ mitliest ging nicht")
        # Rückweg-Testton (Setup): 2 s 1 kHz −30 dBFS statt Gesang auf Linie 3 → Kanal 11
        print("2c. Rückweg-Testton")
        ausloeser = threading.Timer(0.4, lambda: motor.post("/api/testton", {"linie": 2}))
        ausloeser.start()
        paar = spielen_und_aufnehmen(a.geraet, 48000, sekunden=4.0)
        ausloeser.join()
        if paar is not None:
            ein3 = paar[1]
            stueck = ein3[int(48000 * 1.0):int(48000 * 2.0), 10]
            spektrum = np.abs(np.fft.rfft(stueck * np.hanning(len(stueck))))
            spitze = np.fft.rfftfreq(len(stueck), 1 / 48000)[int(np.argmax(spektrum))]
            pruefe(abs(db(stueck) - (-33.0)) < 1.5 and abs(spitze - 1000) < 5,
                   f"Testton kommt auf Kanal 11 an: {db(stueck):.1f} dB effektiv (−30-dBFS-Sinus = −33), {spitze:.0f} Hz")
            danach = ein3[int(48000 * 3.2):int(48000 * 3.8), 10]
            pruefe(abs(db(danach) - (-30.0)) < 1.5, f"danach wieder Gesang (Rauschen −24 − 6 dB: {db(danach):.1f} dB)")
        else:
            pruefe(False, "Messung beim Testton ging nicht")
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
            time.sleep(1)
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
