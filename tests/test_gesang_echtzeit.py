"""Gesang in Echtzeit ohne X32: simuliertes Gerät („Gesang --motor --sim“) mit demselben Ton-Faden-Code wie live.

Geprüft wird, was man live nicht sehen kann:
- Im Ton-Faden wird nie Speicher angefordert oder freigegeben (Zähler tests/gesang_zaehler.c per DYLD_INSERT_LIBRARIES).
- Jeder Block ist rechtzeitig fertig, auch wenn Einstellungen im Dauerfeuer kommen (Handy, EQ ziehen).
- Einstellungen kommen wirklich im Ton an.
- Wachhund, „Eingang lässt sich nicht lesen“ und „Kanal ist still“ springen an und erholen sich.
"""
import json
import os
import random
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

PROJEKT = Path(__file__).resolve().parent.parent
GESANG = PROJEKT / "gesang" / "build" / "Gesang"
CI = bool(os.environ.get("CI"))

pytestmark = pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("swiftc") or not shutil.which("clang"),
                                reason="Gesang gibt es nur auf dem Mac (braucht swiftc und clang)")


@pytest.fixture(scope="module")
def gesang():
    quellen = list((PROJEKT / "gesang" / "Sources").glob("*.swift"))
    if not GESANG.exists() or any(q.stat().st_mtime > GESANG.stat().st_mtime for q in quellen):
        subprocess.run([str(PROJEKT / "gesang" / "bauen.sh")], check=True, capture_output=True, timeout=600)
    return GESANG


@pytest.fixture(scope="module")
def zaehler(tmp_path_factory):
    ziel = tmp_path_factory.mktemp("zaehler") / "zaehler.dylib"
    subprocess.run(["clang", "-dynamiclib", "-O2", "-o", str(ziel), str(PROJEKT / "tests" / "gesang_zaehler.c")],
                   check=True, capture_output=True)
    return ziel


class Sim:
    """Ein Motor mit simuliertem Gerät auf einem freien Port."""

    def __init__(self, gesang, daten, zaehler=None):
        # Zwei Versuche (auf dem Bau-Rechner kann ein frisch gewählter Port schon wieder belegt sein). Klappt es nicht,
        # steht in der Meldung, ob Gesang beendet wurde und was es gemeldet hat.
        berichte = []
        for _ in range(2):
            s = socket.socket()
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
            s.close()
            umgebung = {**os.environ, "GESANG_PORT": str(self.port), "GESANG_DATEN": str(daten), "GESANG_TEST": "1"}
            if zaehler:
                umgebung["DYLD_INSERT_LIBRARIES"] = str(zaehler)
            self.p = subprocess.Popen([str(gesang), "--motor", "--sim"], env=umgebung, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.PIPE)
            zuletzt = None
            for _ in range(300):
                if self.p.poll() is not None:
                    break
                try:
                    zuletzt = self.stand()
                    if zuletzt["zustand"] == "laeuft":
                        return
                except OSError:
                    pass
                time.sleep(0.05)
            if self.p.poll() is None:
                self.p.kill()
            self.p.wait(5)
            fehler = self.p.stderr.read().decode(errors="replace")[-400:]
            berichte.append(f"Port {self.port}: Ende {self.p.returncode}, Stand {zuletzt and zuletzt.get('zustand')}, "
                            f"Meldung: {fehler!r}")
        raise RuntimeError("Simulation startet nicht: " + " | ".join(berichte))

    def stand(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/stand", timeout=3) as a:
            return json.load(a)

    def post(self, pfad, daten):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{pfad}", data=json.dumps(daten).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as a:
            return json.load(a)

    def linie(self, i, **werte):
        return self.post("/api/setzen", {"linie": i, "werte": werte})

    def warten_bis(self, bedingung, sekunden):
        ende = time.monotonic() + sekunden
        while time.monotonic() < ende:
            s = self.stand()
            if bedingung(s):
                return s
            time.sleep(0.1)
        return self.stand()

    def ende(self):
        self.p.kill()
        self.p.wait(5)


@pytest.fixture
def sim(gesang, zaehler, tmp_path):
    s = Sim(gesang, tmp_path, zaehler)
    yield s
    s.ende()


def test_ton_faden_ohne_speicher_und_rechtzeitig(sim):
    """4 Linien mit allem (Tonhöhe auf zweien), dabei 6 s lang Einstellungen im Dauerfeuer wie beim EQ-Ziehen."""
    for i, preset in enumerate(["Lead-Gesang Frau", "Lead-Gesang Mann", "Akustikgitarre", "Bass (DI)"]):
        sim.post("/api/preset", {"linie": i, "name": preset})
        sim.linie(i, an=True, eingang=i + 1, ausgang=9 + i, tonhoehe_an=i < 2)
    time.sleep(0.5)
    vorher = sim.stand()["sim"]
    laeuft, fehler = [True], []

    def feuer():
        rnd = random.Random(3)
        while laeuft[0]:
            i = rnd.randrange(4)
            try:
                wurf = rnd.random()
                if wurf < 0.03:
                    sim.post("/api/testton", {"linie": i})                 # Rückweg-Testton mitten im Feuer
                elif wurf < 0.8:
                    baender = [{"art": rnd.choice(["glocke", "tief", "hoch"]), "hz": rnd.uniform(30, 16000),
                                "db": rnd.uniform(-18, 18), "q": rnd.uniform(0.3, 10)} for _ in range(6)]
                    sim.linie(i, baender=baender, komp_verhaeltnis=rnd.uniform(1, 20), eingang_db=rnd.uniform(-10, 10),
                              hall_an=rnd.random() < 0.7, hall_zeit_s=rnd.uniform(0.3, 6), hall_vor_ms=rnd.uniform(0, 100),
                              echo_an=rnd.random() < 0.5, echo_ms=rnd.uniform(30, 1200), echo_rueckkopplung=rnd.uniform(0, 0.75))
                else:
                    sim.post("/api/preset", {"linie": i, "name": rnd.choice(["Chor / Background", "Snare", "Bläser", "Neutral"])})
            except OSError as f:
                fehler.append(f)
            time.sleep(0.02)

    def fragen():
        while laeuft[0]:
            try:
                sim.stand()
            except OSError as f:
                fehler.append(f)
            time.sleep(0.1)

    faeden = [threading.Thread(target=feuer)] + [threading.Thread(target=fragen) for _ in range(2)]
    for f in faeden:
        f.start()
    time.sleep(6)
    laeuft[0] = False
    for f in faeden:
        f.join()
    s = sim.stand()
    nachher = s["sim"]
    assert not fehler, fehler[:3]
    assert s["zustand"] == "laeuft" and sim.p.poll() is None
    assert nachher["allokationen"] == 0, "Speicher im Ton-Faden angefordert/freigegeben"
    bloecke = nachher["bloecke"] - vorher["bloecke"]
    assert bloecke > 4000                                         # 6 s bei 64er-Puffer ≈ 4500 Blöcke
    verpasst = nachher["verpasst"] - vorher["verpasst"]
    # Zeit: Auf den geteilten Bau-Rechnern bei GitHub (CI, virtuelle Maschinen; der Intel-Rechner ist ~3,5-mal langsamer
    # als ein MacBook Air) ist sie nicht aussagekräftig – dort nur ausgeben. Am Mac darf höchstens 1 von 1000 Blöcken
    # knapp werden (wenn gerade etwas anderes viel tut). Die harte Regel ist „0 Speicher im Ton-Faden“, die steht oben.
    print(f"verpasst {verpasst} von {bloecke} Blöcken, langsamster {nachher['langsamster_block']}")
    if not CI:
        assert verpasst <= bloecke // 1000, (verpasst, bloecke)
    assert all(not l["ausgelassen"] for l in s["linien"]), [l.get("gruende") for l in s["linien"]]


def test_einstellungen_kommen_im_ton_an(sim):
    sim.post("/api/preset", {"linie": 0, "name": "Neutral"})
    sim.linie(0, an=True, eingang=3, ausgang=9, lowcut_an=False)
    sim.warten_bis(lambda s: s["linien"][0]["aus_db"] > -40, 3)
    time.sleep(0.5)                                               # Einschalten blendet 10 ms ein
    s = sim.stand()
    ein, aus = s["linien"][0]["ein_db"], s["linien"][0]["aus_db"]
    assert abs(ein - aus) < 1.5, (ein, aus)                       # neutral: raus wie rein
    sim.linie(0, ausgang_db=-12)
    time.sleep(1.2)
    s = sim.stand()
    assert -15 < s["linien"][0]["aus_db"] - s["linien"][0]["ein_db"] < -9, s["linien"][0]
    sim.linie(0, stumm=True)
    s = sim.warten_bis(lambda s: s["linien"][0]["aus_db"] < -60, 6)       # Anzeige fällt 20 dB/s
    assert s["linien"][0]["zustand"] == "stumm" and s["linien"][0]["aus_db"] < -60


def test_wachhund_startet_haengenden_ton_neu(sim):
    sim.linie(0, an=True)
    sim.post("/api/test_haengen", {"sekunden": 2.5})
    s = sim.warten_bis(lambda s: s["neustarts"] >= 1, 6)
    assert s["neustarts"] >= 1 and any("Ton hing" in w for w in s["warnungen"])
    vorher = s["sim"]["bloecke"]
    time.sleep(0.5)
    s = sim.stand()
    assert s["zustand"] == "laeuft" and s["sim"]["bloecke"] > vorher      # neuer Ton-Faden läuft


def test_eingang_nicht_lesbar_rot_und_erholt_sich(sim):
    sim.linie(0, an=True, clean_kanal="Kanal 1")
    sim.post("/api/test_haengen", {"lesefehler": True})
    s = sim.warten_bis(lambda s: s["zustand"] == "fehler", 4)
    assert s["zustand"] == "fehler" and s["banner_art"] == "rot" and "CLEAN" in s["banner"]
    assert "lässt sich nicht lesen" in s["meldung"]
    s = sim.warten_bis(lambda s: s["zustand"] == "laeuft", 5)            # neuer Versuch nach 2 s
    assert s["zustand"] == "laeuft"


def test_stiller_eingang_gibt_hinweis(sim):
    sim.linie(1, an=True, eingang=20, name="Gesang 2")                   # Kanal 20 ist in der Simulation still
    s = sim.warten_bis(lambda s: s["linien"][1].get("eingang_still"), 6)
    assert s["linien"][1]["eingang_still"] is True
    assert s["banner_art"] == "gelb" and "USB-Kanal 20" in s["banner"] and "Gesang 2" in s["banner"]
    sim.linie(1, eingang=2)                                              # Kanal mit Ton: Hinweis weg
    s = sim.warten_bis(lambda s: not s["linien"][1].get("eingang_still"), 3)
    assert not s["linien"][1]["eingang_still"] and s["banner"] == ""


def test_linie_an_aus_ohne_neustart(sim):
    """Früher: An/Aus startete den Ton-Weg neu (auf dem echten Gerät ~0,7 s alle Rückwege still). Jetzt blendet nur
    diese Linie in 10 ms ein oder aus; die anderen laufen ohne Lücke weiter."""
    for i in range(2):
        sim.post("/api/preset", {"linie": i, "name": "Neutral"})
    sim.linie(0, an=True)
    sim.linie(1, an=True)
    s = sim.warten_bis(lambda s: s["linien"][0]["aus_db"] > -40 and s["linien"][1]["aus_db"] > -40, 3)
    vorher = s["sim"]["bloecke"]
    sim.linie(1, an=False)                                      # aus …
    time.sleep(0.3)
    sim.linie(1, an=True)                                       # … und wieder an
    sim.linie(3, an=True)                                       # eine, die vorher aus war
    time.sleep(1.0)
    s = sim.stand()
    assert s["neustarts"] == 0 and not s["warnungen"], s["warnungen"]
    assert s["sim"]["bloecke"] > vorher + 500                   # derselbe Ton-Faden lief einfach weiter (kein Neustart)
    assert s["linien"][0]["aus_db"] > -40 and s["linien"][1]["aus_db"] > -40 and s["linien"][3]["aus_db"] > -40
    assert all(l["zustand"] == "ok" for l in (s["linien"][0], s["linien"][1], s["linien"][3]))


def test_einschalten_auf_belegtem_rueckweg_startet_neu_mit_hinweis(sim):
    sim.linie(0, an=True, ausgang=9)
    sim.linie(1, an=False, ausgang=9)                           # aus, Rückweg schon belegt → kein fester Platz
    time.sleep(0.3)
    sim.linie(1, an=True)                                       # jetzt doch an: Neustart, Hinweis doppelter Rückweg
    s = sim.warten_bis(lambda s: "denselben Rückweg" in s["banner"], 3)
    assert "denselben Rückweg (USB 9)" in s["banner"] and s["zustand"] == "laeuft"


def test_sicherheitsmodus_alles_clean_bis_normal_weiter(gesang, tmp_path):
    """Nach mehreren Abstürzen startet der Wächter den Motor mit GESANG_SICHER=1: alle Kanäle CLEAN, Einstellungen
    bleiben gespeichert; „Normal weiterarbeiten“ schaltet zurück, ohne Neustart."""
    (tmp_path / "einstellungen.json").write_text(json.dumps(
        {"linien": [{"an": True, "name": "Lead", "eingang": 1, "ausgang": 9, "preset": "Lead-Gesang Frau", "komp_an": True}]}))
    alt = os.environ.get("GESANG_SICHER")
    os.environ["GESANG_SICHER"] = "1"
    try:
        s = Sim(gesang, tmp_path)
    finally:
        if alt is None:
            os.environ.pop("GESANG_SICHER", None)
        else:
            os.environ["GESANG_SICHER"] = alt
    try:
        st = s.warten_bis(lambda st: st["linien"][0]["zustand"] == "clean", 3)
        assert st["sicher"] is True and st["linien"][0]["zustand"] == "clean"
        assert st["banner_art"] == "gelb" and "SICHERHEITSMODUS" in st["banner"]
        starts = st["ton_starts"]
        s.post("/api/sicher_aus", {})
        st = s.warten_bis(lambda st: st["linien"][0]["zustand"] == "ok", 3)
        assert st["sicher"] is False and st["linien"][0]["zustand"] == "ok" and st["ton_starts"] == starts
        gespeichert = json.loads((tmp_path / "einstellungen.json").read_text())
        assert gespeichert["linien"][0].get("clean", False) is False   # die gespeicherten Einstellungen blieben unberührt
    finally:
        s.ende()


def test_protokoll_ueber_neustarts(gesang, tmp_path):
    """Starts, Zustand, ausgelassene Stationen und das Ende stehen in protokoll.txt – auch nach einem Absturz."""
    s = Sim(gesang, tmp_path)
    try:
        s.linie(0, an=True)
        s.post("/api/preset", {"linie": 0, "name": "Lead-Gesang Frau"})
        s.post("/api/test_fehler", {"linie": 0, "station": "komp"})
        time.sleep(1.2)
    finally:
        s.ende()                                                     # SIGKILL wie ein Absturz
    s = Sim(gesang, tmp_path)
    try:
        time.sleep(0.8)
        with urllib.request.urlopen(f"http://127.0.0.1:{s.port}/api/protokoll", timeout=3) as a:
            zeilen = json.load(a)["zeilen"]
        text = "\n".join(zeilen)
        assert text.count("[Motor] Start v") == 2 and "mit Simulation" in text
        assert "Zustand: laeuft" in text
        assert "Station ausgelassen – Kompressor (rechnete Unsinn)" in text
    finally:
        s.ende()


def test_rueckweg_testton(sim):
    """Setup → Testton: 2 s 1 kHz −30 dBFS statt Gesang auf dem Rückweg, weich ein und aus; Kanal aus: abgelehnt."""
    sim.post("/api/preset", {"linie": 1, "name": "Neutral"})
    sim.linie(1, an=True, eingang=2, ausgang=10)
    time.sleep(0.8)
    assert sim.post("/api/testton", {"linie": 1})["sekunden"] == 2
    beginn, werte = time.monotonic(), []
    while time.monotonic() - beginn < 1.4:                       # nur innerhalb der 2 s messen (Bau-Rechner sind langsam)
        time.sleep(0.1)
        s = sim.stand()
        if time.monotonic() - beginn < 1.6:
            werte.append((s["sim"]["aus_db"][1], s["sim"]["aus_hz"][1], s["testton"][1]))
    werte = [w for w in werte if w[2]]                           # während der Ton läuft
    assert len(werte) >= 4, werte
    pegel = sorted(w[0] for w in werte)
    hz = sorted(w[1] for w in werte)
    assert abs(pegel[len(pegel) // 2] - (-33.0)) < 1.5, werte      # Effektivwert eines −30-dBFS-Sinus
    assert 600 < hz[len(hz) // 2] < 1500, werte
    s = sim.warten_bis(lambda s: not s["testton"][1], 3)
    assert not s["testton"][1]
    nachher = []
    for _ in range(10):                                           # wieder Gesang: der Pegel bewegt sich (die künstliche
        time.sleep(0.1)                                           # Stimme wird im Sekundentakt lauter und leiser)
        nachher.append(sim.stand()["sim"]["aus_db"][1])
    assert max(abs(v - (-33.0)) for v in nachher) > 2, nachher
    sim.linie(3, an=False)
    time.sleep(0.3)
    req = urllib.request.Request(f"http://127.0.0.1:{sim.port}/api/testton", data=json.dumps({"linie": 3}).encode(),
                                 method="POST", headers={"Content-Type": "application/json"})
    with pytest.raises(urllib.error.HTTPError) as fehler:
        urllib.request.urlopen(req, timeout=5)
    assert fehler.value.code == 409 and "aus" in json.loads(fehler.value.read())["fehler"]


def test_einpegeln_misst_und_empfiehlt(sim):
    """Einpegeln: ein paar Sekunden zuhören → laute Stellen, Spitze, Empfehlung für den Gain am X32."""
    sim.post("/api/preset", {"linie": 0, "name": "Neutral"})
    sim.linie(0, an=True, eingang=1, ausgang=9, eingang_db=0)
    time.sleep(0.5)
    e = sim.post("/api/einpegeln", {"linie": 0, "sekunden": 2})
    # Wie viele 50-ms-Fenster in 2 s zusammenkommen, hängt in der Simulation am Rechner (der Intel-Bau-Rechner kommt
    # nicht ganz in Echtzeit hinterher); mit echtem Gerät kommt der Ton immer in Echtzeit.
    assert e["ok"] and 1.0 <= e["sekunden"] < 3.2, e
    assert -60 < e["laut_dbfs"] < 0 and e["spitze_dbfs"] >= e["laut_dbfs"], e
    erwartet = round(min(-18 - e["laut_dbfs"], -6 - e["spitze_dbfs"]) * 2) / 2
    assert abs(e["x32_gain_db"] - erwartet) <= 0.5 and e["text"], e
    # Ausgleich hier im Gesang: danach misst die Anzeige nach dem Eingang entsprechend lauter
    if "eingang_vorschlag_db" in e:
        assert abs(e["eingang_vorschlag_db"] - e["x32_gain_db"]) <= 0.5
    # Gemessen wird vor „Eingang“: ein verstellter Eingang ändert weder Messung noch Vorschlag
    sim.linie(0, eingang_db=-25)
    time.sleep(0.3)
    e2 = sim.post("/api/einpegeln", {"linie": 0, "sekunden": 2})
    assert abs(e2["laut_dbfs"] - e["laut_dbfs"]) < 1.5 and e2.get("eingang_vorschlag_db") == e.get("eingang_vorschlag_db"), (e, e2)
    sim.linie(0, eingang_db=0)
    # Stiller Eingang (USB 20 ist in der Simulation nicht belegt): keine Empfehlung, sondern ein Hinweis
    sim.linie(0, eingang=20)
    time.sleep(0.5)
    still = sim.post("/api/einpegeln", {"linie": 0, "sekunden": 2})
    assert still["ok"] is False and "nichts an" in still["text"]
    sim.linie(2, an=False)
    time.sleep(0.3)
    req = urllib.request.Request(f"http://127.0.0.1:{sim.port}/api/einpegeln", data=json.dumps({"linie": 2}).encode(),
                                 method="POST", headers={"Content-Type": "application/json"})
    with pytest.raises(urllib.error.HTTPError) as fehler:
        urllib.request.urlopen(req, timeout=5)
    assert fehler.value.code == 409


def test_lichtsteuerung_schaltet_gesang_auch_im_show_modus(sim):
    """MIDI-Tasten der Lichtsteuerung schalten das echte Gesang: stumm, Hall, Echo, Effekte aus, Clean, alle stumm,
    Szene laden – auch im Show-Modus (die Lichtsteuerung läuft auf demselben Mac)."""
    from lichtsteuerung.gesang import Gesang
    g = Gesang(f"http://127.0.0.1:{sim.port}")
    sim.linie(0, name="Lead", an=True)
    sim.post("/api/szene/speichern", {"name": "Grundklang"})
    sim.post("/api/setzen", {"global": {"show_modus": True}})
    einst = lambda: g._anfrage("GET", "/api/einstellungen")["linien"]
    assert g.schalten("linie", "stumm:1") == "Gesang Lead: Stumm an" and einst()[0]["stumm"]
    assert g.schalten("linie", "stumm:1") == "Gesang Lead: Stumm aus" and not einst()[0]["stumm"]
    for schalter, feld in [("hall", "hall_an"), ("echo", "echo_an"), ("tonhoehe", "tonhoehe_an"), ("bypass", "bypass"),
                           ("clean", "clean")]:
        g.schalten("linie", f"{schalter}:1", True)
        assert einst()[0][feld], schalter
    g.schalten("alle_stumm", an=True)
    assert all(l["stumm"] for l in einst())
    g.schalten("alle_stumm")                                # umschalten: alle wieder an
    assert not any(l["stumm"] for l in einst())
    assert g.schalten("szene", "Grundklang") == "Gesang: Szene „Grundklang“ geladen"
    l = einst()[0]
    assert not (l["hall_an"] or l["echo_an"]) and l["bypass"] and l["clean"]   # Szene: nur der Klang, Schalter bleiben
    import pytest as _pytest
    with _pytest.raises(ValueError, match="Szene"):
        g.schalten("szene", "Gibt es nicht")
    assert sim.p.poll() is None and sim.stand()["show_modus"] is True
