"""Gesang: Web-Schnittstelle des Motors (ohne Ton-Gerät), Kopplung fürs Handy, Presets, Fallback-Banner."""
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

PROJEKT = Path(__file__).resolve().parent.parent
GESANG = PROJEKT / "gesang" / "build" / "Gesang"
PORT = 18772

pytestmark = pytest.mark.skipif(sys.platform != "darwin" or shutil.which("swiftc") is None,
                                reason="Gesang gibt es nur auf dem Mac (braucht swiftc)")


def anfrage(pfad, daten=None, kopf=None, host="127.0.0.1"):
    req = urllib.request.Request(f"http://{host}:{PORT}{pfad}", data=None if daten is None else json.dumps(daten).encode(),
                                 headers={"Content-Type": "application/json", **(kopf or {})},
                                 method="GET" if daten is None else "POST")
    try:
        with urllib.request.urlopen(req, timeout=5) as a:
            return a.status, json.loads(a.read() or b"{}")
    except urllib.error.HTTPError as f:
        return f.code, json.loads(f.read() or b"{}")


def gespeichert(ordner, bedingung=lambda e: True, sekunden=3.0):
    """Gesang schreibt die Einstellungen gebündelt nach ~0,5 s im Hintergrund – so lange warten."""
    ende = time.monotonic() + sekunden
    while True:
        try:
            e = json.loads((ordner / "einstellungen.json").read_text())
            if bedingung(e) or time.monotonic() > ende:
                return e
        except (OSError, ValueError):
            if time.monotonic() > ende:
                raise
        time.sleep(0.1)


@pytest.fixture(scope="module")
def motor(tmp_path_factory):
    quellen = list((PROJEKT / "gesang" / "Sources").glob("*.swift"))
    if not GESANG.exists() or any(q.stat().st_mtime > GESANG.stat().st_mtime for q in quellen):
        subprocess.run([str(PROJEKT / "gesang" / "bauen.sh")], check=True, capture_output=True, timeout=600)
    daten = tmp_path_factory.mktemp("gesang-daten")
    umgebung = {**os.environ, "GESANG_PORT": str(PORT), "GESANG_DATEN": str(daten), "GESANG_TEST": "1"}
    p = subprocess.Popen([str(GESANG), "--motor", "--ohne-geraet"], env=umgebung, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    for _ in range(100):
        try:
            if anfrage("/api/stand")[0] == 200:
                break
        except OSError:
            time.sleep(0.05)
    yield daten
    p.terminate()
    p.wait(5)


def test_stand_und_vier_linien(motor):
    status, s = anfrage("/api/stand")
    assert status == 200 and s["zustand"] == "ohne_geraet" and len(s["linien"]) == 4
    assert [l["eingang"] for l in s["linien"]] == [1, 2, 3, 4] and s["banner"] == ""


def test_setzen_und_gespeichert(motor):
    status, a = anfrage("/api/setzen", {"linie": 0, "werte": {"an": True, "name": "Lead", "eingang": 7, "ausgang": 17,
                                                               "clean_kanal": "Kanal 7", "komp_schwelle_db": -999}})
    assert status == 200
    l = a["einstellungen"]["linien"][0]
    assert l["name"] == "Lead" and l["eingang"] == 7 and l["komp_schwelle_db"] == -60       # begrenzt, nie kaputt
    e = gespeichert(motor, lambda e: e["linien"][0]["clean_kanal"] == "Kanal 7")
    assert e["linien"][0]["clean_kanal"] == "Kanal 7"
    assert anfrage("/api/setzen", {"quatsch": 1})[0] == 400


def test_presets(motor):
    _, p = anfrage("/api/presets")
    assert len(p["linien"]) == 13 and "Gesang kräftig" in p["komp"]
    status, a = anfrage("/api/preset", {"linie": 1, "name": "Akustikgitarre"})
    l = a["einstellungen"]["linien"][1]
    assert status == 200 and l["preset"] == "Akustikgitarre" and l["komp_preset"] == "Akustik natürlich"
    assert len(l["baender"]) == 6 and l["eingang"] == 2                       # Kanäle bleiben
    status, a = anfrage("/api/komp_preset", {"linie": 1, "name": "Starker Limiter"})
    assert a["einstellungen"]["linien"][1]["komp_verhaeltnis"] == 8
    assert anfrage("/api/preset", {"linie": 1, "name": "Gibt es nicht"})[0] == 400
    # eigenes Preset speichern, wieder anwenden, löschen; eingebaute Namen sind geschützt
    assert anfrage("/api/preset/speichern", {"linie": 1, "name": "Akustikgitarre"})[0] == 400
    _, a = anfrage("/api/preset/speichern", {"linie": 1, "name": "Tom am Mikro"})
    assert "Tom am Mikro" in a["eigene"]
    _, a = anfrage("/api/preset", {"linie": 2, "name": "Tom am Mikro"})
    assert a["einstellungen"]["linien"][2]["komp_verhaeltnis"] == 8
    _, a = anfrage("/api/preset/loeschen", {"name": "Tom am Mikro"})
    assert "Tom am Mikro" not in a["eigene"]


def test_fallback_meldung_und_erneut_versuchen(motor):
    anfrage("/api/setzen", {"linie": 3, "werte": {"an": True, "name": "Chor"}})
    assert anfrage("/api/test_fehler", {"linie": 3, "station": "eq"})[0] == 200
    anfrage("/api/setzen", {"linie": 3, "werte": {"baender": [{"art": "glocke", "hz": 1000, "db": 3, "q": 1}] * 6}})
    # ohne Gerät rechnet niemand: Stand zeigt noch „ok“. Der Test-Schalter wirkt erst im Ton-Thread.
    status, s = anfrage("/api/stand")
    assert status == 200 and s["linien"][3]["name"] == "Chor"
    assert anfrage("/api/erneut", {"linie": 3})[0] == 200


def lan_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
        except OSError:
            return None
    return None if ip.startswith("127.") else ip


def test_handy_koppeln_nur_mit_pin(motor):
    status, fenster = anfrage("/api/koppeln/fenster", {})
    assert status == 200 and len(fenster["pin"]) == 6 and fenster["qr"].startswith("data:image/png;base64,")
    assert any(":%d/?pin=" % PORT in l for l in fenster["links"])
    ip = lan_ip()
    if ip is None:
        pytest.skip("kein WLAN/LAN für den Fern-Test")
    time.sleep(0.3)                                    # der Server hört jetzt auch im WLAN
    # aus dem WLAN ohne Schlüssel: abgewiesen
    assert anfrage("/api/stand", host=ip)[0] == 401
    assert anfrage("/api/koppeln", {"pin": "000000" if fenster["pin"] != "000000" else "111111"}, host=ip)[0] == 403
    status, k = anfrage("/api/koppeln", {"pin": fenster["pin"], "name": "Handy Test"}, host=ip)
    assert status == 200 and len(k["token"]) > 20
    assert anfrage("/api/stand", host=ip, kopf={"X-Gesang-Token": k["token"]})[0] == 200
    assert anfrage("/api/stand", host=ip, kopf={"X-Gesang-Token": "falsch"})[0] == 401
    # das Fenster koppelt genau ein Gerät
    assert anfrage("/api/koppeln", {"pin": fenster["pin"]}, host=ip)[0] == 403
    # Handy darf keine Kopplungen verwalten und „Handy-Zugriff“ nicht ändern
    assert anfrage("/api/koppeln/entfernen", {"alle": True}, host=ip, kopf={"X-Gesang-Token": k["token"]})[0] == 403
    e = gespeichert(motor, lambda e: e.get("gekoppelt"))
    assert e["gekoppelt"][0]["name"] == "Handy Test" and len(e["gekoppelt"][0]["hash"]) == 64
    assert k["token"] not in json.dumps(e)                                 # nur der Fingerabdruck liegt auf der Platte
    assert "gekoppelt" not in json.dumps(anfrage("/api/einstellungen")[1])  # und geht nie an eine Oberfläche


def _eigener_motor(tmp_path, port):
    umgebung = {**os.environ, "GESANG_PORT": str(port), "GESANG_DATEN": str(tmp_path / "eigen")}
    p = subprocess.Popen([str(GESANG), "--motor", "--ohne-geraet"], env=umgebung, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    from lichtsteuerung.gesang import Gesang
    anzeige = Gesang(f"http://127.0.0.1:{port}")
    for _ in range(100):
        if anzeige.holen():
            return p, anzeige
        time.sleep(0.05)
    p.kill()
    raise AssertionError("Motor startet nicht")


def test_absichtlich_beendet_gibt_keinen_alarm(motor, tmp_path):
    """⌘Q im Gesang-Fenster schickt SIGTERM: Der Motor meldet kurz „beendet“, die Lichtsteuerung bleibt ruhig."""
    p, anzeige = _eigener_motor(tmp_path, PORT + 1)
    assert anzeige.zustand()["laeuft"]
    beginn = time.monotonic()
    p.terminate()
    gesehen = []
    while p.poll() is None and time.monotonic() - beginn < 5:
        stand = anzeige.holen()
        if stand:
            gesehen.append(stand["zustand"])
        time.sleep(0.2)
    assert p.wait(5) == 0 and "beendet" in gesehen
    assert 1.0 < time.monotonic() - beginn < 3.0                 # 1,2 s „beendet“ melden, dann aus
    anzeige.zeit -= 3.0
    z = anzeige.zustand()
    assert not z["laeuft"] and not z["weg"] and z["banner"] == ""
    assert anzeige.check_punkt() is None


def test_absturz_gibt_alarm(motor, tmp_path):
    p, anzeige = _eigener_motor(tmp_path, PORT + 2)
    p.kill()                                                      # Absturz: kein „beendet“
    p.wait(5)
    anzeige.zeit -= 3.0
    z = anzeige.zustand()
    assert z["weg"] and z["banner_art"] == "rot"


def _roh(daten, warten=2.0):
    """Rohe Bytes an den Server (für kaputte Anfragen), Antwort-Anfang zurück."""
    with socket.create_connection(("127.0.0.1", PORT), timeout=warten) as s:
        s.sendall(daten)
        try:
            return s.recv(64)
        except socket.timeout:
            return b""


@pytest.mark.parametrize("roh", [
    b"POST /api/setzen HTTP/1.1\r\nContent-Length: -5\r\n\r\n",               # brachte den Motor früher zum Absturz
    b"POST /api/setzen HTTP/1.1\r\nContent-Length: 99999999999999999999\r\n\r\n",
    b"GET /api/stand\xff\xfe HTTP/1.1\r\nX: \xc3\x28\r\n\r\n",                 # kein UTF-8 (früher: keine Antwort)
    b"GET\r\n\r\n",
    b"\r\n\r\n",
])
def test_kaputte_anfragen_400_und_motor_lebt(motor, roh):
    assert _roh(roh).startswith(b"HTTP/1.1 400")
    assert anfrage("/api/stand")[0] == 200


def test_fremde_webseite_kommt_nicht_durch(motor):
    """Eine Webseite im Browser des Macs dürfte sonst über 127.0.0.1 alles (zum Beispiel Gesang beenden)."""
    assert anfrage("/api/stand", kopf={"Host": f"boese.example:{PORT}"})[0] == 403          # DNS-Rebinding
    assert anfrage("/api/beenden", {}, kopf={"Origin": "http://boese.example"})[0] == 403   # fremde Seite (CSRF)
    assert anfrage("/api/setzen", {"linie": 0, "werte": {}}, kopf={"Origin": "null"})[0] == 403
    # die eigene Seite (Fenster am Mac) und Programme ohne Origin (Lichtsteuerung) dürfen
    assert anfrage("/api/setzen", {"linie": 0, "werte": {}}, kopf={"Origin": f"http://127.0.0.1:{PORT}"})[0] == 200
    assert anfrage("/api/stand", kopf={"Host": f"localhost:{PORT}"})[0] == 200
    with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/stand", timeout=5) as a:
        assert "Access-Control-Allow-Origin" not in a.headers


def test_falscher_typ_behaelt_alten_wert(motor):
    anfrage("/api/setzen", {"linie": 2, "werte": {"an": True, "eingang_db": 4.5}})
    status, a = anfrage("/api/setzen", {"linie": 2, "werte": {"an": "ja", "eingang_db": "laut"}})
    l = a["einstellungen"]["linien"][2]
    assert status == 200 and l["an"] is True and l["eingang_db"] == 4.5
    anfrage("/api/setzen", {"linie": 2, "werte": {"an": False, "eingang_db": 0}})


def test_lange_aufnahme_blockiert_den_motor_nicht(motor, tmp_path):
    """Früher: 4 min Aufnahme = 2,8 s keine Antwort → Lichtsteuerung zeigte „Gesang weg!“, Wächter hätte neu gestartet."""
    import threading
    import numpy as np
    sf = pytest.importorskip("soundfile")
    t = np.arange(48000 * 120) / 48000
    sf.write(tmp_path / "lang.wav", (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32), 48000, subtype="PCM_16")
    luecken = []
    fertig = threading.Event()

    def fragen():
        while not fertig.is_set():
            beginn = time.monotonic()
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/stand", timeout=0.4).read()
            except OSError:
                luecken.append(time.monotonic() - beginn)
            time.sleep(0.05)

    faden = threading.Thread(target=fragen)
    faden.start()
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/datei?linie=0&name=lang.wav",
                                 data=(tmp_path / "lang.wav").read_bytes(), method="POST", headers={"Content-Type": "audio/wav"})
    with urllib.request.urlopen(req, timeout=60) as a:
        j = json.loads(a.read())
    fertig.set()
    faden.join()
    assert j["messung"]["proben"] == 48000 * 120
    assert not luecken, f"{len(luecken)} Abfragen ohne Antwort"


def test_kuhschwanz_steilheit_hoechstens_1(motor):
    _, a = anfrage("/api/setzen", {"linie": 3, "werte": {"baender": [{"art": "tief", "hz": 100, "db": 12, "q": 5},
                                                                     {"art": "glocke", "hz": 1000, "db": 3, "q": 5}]}})
    b = a["einstellungen"]["linien"][3]["baender"]
    assert b[0]["q"] == 1 and b[1]["q"] == 5


def test_einstellungen_ueberleben_beenden_und_absturz(motor, tmp_path):
    """Gespeichert wird im Hintergrund (gebündelt nach 0,5 s). Nichts darf verloren gehen: nicht bei einem Absturz
    eine Sekunde später, nicht beim sofortigen Beenden (⌘Q schreibt vorher fertig), und von vielen schnellen
    Änderungen zählt die letzte."""
    import signal

    def start():
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        p = subprocess.Popen([str(GESANG), "--motor", "--ohne-geraet"],
                             env={**os.environ, "GESANG_PORT": str(port), "GESANG_DATEN": str(tmp_path)},
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/stand", timeout=1)
                break
            except OSError:
                time.sleep(0.05)
        return p, port

    def name(port, neu=None):
        if neu is not None:
            req = urllib.request.Request(f"http://127.0.0.1:{port}/api/setzen", method="POST",
                                         data=json.dumps({"linie": 0, "werte": {"name": neu}}).encode(),
                                         headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=5).read()
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/einstellungen", timeout=5) as a:
            return json.loads(a.read())["linien"][0]["name"]

    p, port = start()
    for k in range(30):                                   # EQ ziehen: viele Änderungen hintereinander
        name(port, f"Zug {k}")
    time.sleep(1.0)
    p.send_signal(signal.SIGKILL)
    p.wait(5)
    p, port = start()
    assert name(port) == "Zug 29"
    name(port, "Gleich beendet")
    p.send_signal(signal.SIGTERM)                         # wie ⌘Q: schreibt vorher fertig
    p.wait(10)
    p, port = start()
    assert name(port) == "Gleich beendet"
    p.kill()
    p.wait(5)


def test_ohne_x32_einstellen_stuerzt_nicht_ab(motor, tmp_path):
    """Der Fall beim Nutzer zuhause (29.11.): echter Motor (kein Test-Schalter), aber das X32 ist nicht angesteckt.
    Früher stürzte JEDE Einstellung ab (die Ketten fehlten) – 25 Abstürze, nichts wurde gespeichert."""
    (tmp_path / "einstellungen.json").write_text(json.dumps({"geraet": "Gibt-es-nicht-X32"}))
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    p = subprocess.Popen([str(GESANG), "--motor"], env={**os.environ, "GESANG_PORT": str(port), "GESANG_DATEN": str(tmp_path)},
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"

    def post(pfad, daten):
        req = urllib.request.Request(url + pfad, data=json.dumps(daten).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as a:
            return json.loads(a.read())

    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(url + "/api/stand", timeout=1)
                break
            except OSError:
                time.sleep(0.05)
        time.sleep(0.5)
        post("/api/setzen", {"linie": 0, "werte": {"an": True, "name": "Lead"}})
        post("/api/preset", {"linie": 0, "name": "Lead-Gesang Frau"})
        post("/api/komp_preset", {"linie": 0, "name": "Gesang sanft"})
        for k in range(20):                                   # EQ ziehen
            post("/api/setzen", {"linie": 0, "werte": {"baender": [{"art": "glocke", "hz": 3000, "db": k * 0.5, "q": 1}]}})
        post("/api/erneut", {"linie": 0})
        post("/api/setzen", {"linie": 1, "werte": {"an": True, "stumm": True}})
        time.sleep(1.0)
        assert p.poll() is None, "Motor ist abgestürzt"
        with urllib.request.urlopen(url + "/api/stand", timeout=3) as a:
            st = json.loads(a.read())
        assert st["zustand"] == "geraet_fehlt"
        assert st["banner_art"] == "gelb" and "Kein X32 angeschlossen" in st["banner"]      # kein roter Alarm zuhause
        e = gespeichert(tmp_path, lambda e: e["linien"][0]["baender"][0]["db"] == 9.5)
        assert e["linien"][0]["preset"] == "Lead-Gesang Frau" and e["linien"][0]["baender"][0]["db"] == 9.5
    finally:
        p.kill()
        p.wait(5)


def test_aufnahme_rechnet_nach_aenderung_neu(motor, tmp_path):
    """Beim Nutzer (29.11.): Aufnahme hineingezogen, DANACH EQ/Kompressor extrem verstellt – „Nachher“ blieb gleich,
    weil es nur beim Hochladen gerechnet wurde. Jetzt rechnet /api/datei/<id>/neu mit den Einstellungen von jetzt."""
    import numpy as np
    sf = pytest.importorskip("soundfile")
    rng = np.random.default_rng(3)
    x = rng.normal(0, 0.05, 48000 * 2).astype(np.float32)
    sf.write(tmp_path / "memo.wav", x, 48000)
    flach = [{"art": "glocke", "hz": 1000, "db": 0, "q": 1}] * 6
    anfrage("/api/setzen", {"linie": 3, "werte": {"baender": flach, "lowcut_an": False, "komp_an": False, "deesser_an": False,
                                                   "highcut_an": False}})
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/datei?linie=3&name=memo.wav", data=(tmp_path / "memo.wav").read_bytes(),
                                 method="POST", headers={"Content-Type": "audio/wav"})
    with urllib.request.urlopen(req, timeout=30) as a:
        hoch = json.loads(a.read())

    def band(url, f0=2500):
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}{url}", timeout=10) as a:
            (tmp_path / "n.wav").write_bytes(a.read())
        y, _ = sf.read(tmp_path / "n.wav")
        spektrum = np.abs(np.fft.rfft(y))
        f = np.fft.rfftfreq(len(y), 1 / 48000)
        return 20 * np.log10(np.sqrt(np.mean(spektrum[(f > f0 / 1.15) & (f < f0 * 1.15)] ** 2)))

    vorher = band(hoch["nachher"])
    anfrage("/api/setzen", {"linie": 3, "werte": {"baender": [{"art": "glocke", "hz": 2500, "db": 12, "q": 1}] + flach[1:]}})
    status, neu = anfrage(f"/api/datei/{hoch['id']}/neu?linie=3", {})
    assert status == 200 and neu["nachher"] != hoch["nachher"]
    assert band(neu["nachher"]) - vorher > 10                                  # der EQ ist jetzt drin
    assert anfrage("/api/datei/gibtsnicht/neu?linie=3", {})[0] == 404


def test_leise_stereo_aufnahme_wird_angeglichen_und_vorher_hoert_dieselbe_fassung(motor, tmp_path):
    """Handy-Memos sind oft 20–30 dB leiser als Gesang am X32 – dann greifen Kompressor und De-Esser nicht wie live.
    „Auf Bühnenpegel angleichen“ hebt sie an; „Vorher“ spielt genau diese Fassung. Stereo: beide Kanäle zur Mitte,
    ein stummer Kanal zählt nicht (früher: nur links)."""
    import numpy as np
    sf = pytest.importorskip("soundfile")
    rng = np.random.default_rng(5)
    n = 48000 * 3
    stimme = (rng.normal(0, 1, n) * (0.5 + 0.5 * np.sin(2 * np.pi * 2 * np.arange(n) / 48000))).astype(np.float32)
    stimme *= 10 ** (-45 / 20) / np.sqrt(np.mean(stimme ** 2))           # sehr leise: −45 dBFS
    stereo = np.stack([np.zeros(n, np.float32), stimme], axis=1)          # nur RECHTS belegt
    sf.write(tmp_path / "memo.wav", stereo, 48000)
    anfrage("/api/preset", {"linie": 2, "name": "Lead-Gesang Frau"})

    def laden(url):
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}{url}", timeout=10) as a:
            (tmp_path / "x.wav").write_bytes(a.read())
        y, _ = sf.read(tmp_path / "x.wav")
        return y

    def laut(y):
        f = np.array([np.sqrt(np.mean(y[i:i + 2400] ** 2)) for i in range(0, len(y) - 2400, 2400)])
        return 20 * np.log10(np.percentile(f, 95))

    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/datei?linie=2&name=memo.wav",
                                 data=(tmp_path / "memo.wav").read_bytes(), method="POST", headers={"Content-Type": "audio/wav"})
    with urllib.request.urlopen(req, timeout=30) as a:
        hoch = json.loads(a.read())
    auf = hoch["aufnahme"]
    assert auf["kanaele"] == 2 and auf["genutzt"] == 1 and auf["angleichen"] is True
    assert 20 < auf["angleichen_db"] < 35
    vorher = laden(hoch["vorher"])
    assert vorher.ndim == 1 and abs(laut(vorher) - (-18)) < 1.0            # auf Bühnenpegel, nur der belegte Kanal
    assert hoch["messung"]["komp_min_db"] < -2                             # der Kompressor arbeitet wie live

    status, aus = anfrage(f"/api/datei/{hoch['id']}/neu?linie=2&angleichen=0", {})
    assert status == 200 and aus["vorher"] != hoch["vorher"] and aus["aufnahme"]["angleichen_db"] == 0
    assert abs(laut(laden(aus["vorher"])) - laut(stimme)) < 1.0            # jetzt die Aufnahme, wie sie war
    assert aus["messung"]["komp_min_db"] > -1.5                            # so leise greift der Kompressor kaum
    status, wieder = anfrage(f"/api/datei/{hoch['id']}/neu?linie=2", {})   # ohne Angabe: bleibt, wie zuletzt
    assert status == 200 and wieder["aufnahme"]["angleichen"] is False


def test_rueckgaengig_nur_klang_pro_kanal(motor):
    """Rückgängig nimmt Klang-Änderungen zurück (EQ ziehen = ein Schritt), lässt Stumm/An/Kanal-Zuordnung in Ruhe."""
    anfrage("/api/preset", {"linie": 1, "name": "Neutral"})
    time.sleep(1.6)
    start = anfrage("/api/stand")[1]["rueckgaengig"][1]

    def band4(db):
        b = anfrage("/api/einstellungen")[1]["linien"][1]["baender"]
        b[3] = {**b[3], "db": db}
        return anfrage("/api/setzen", {"linie": 1, "werte": {"baender": b}})

    for db in (1, 2, 3, 4, 5, 6):                                   # EQ-Punkt ziehen: ein Schritt
        band4(db)
        time.sleep(0.1)
    time.sleep(1.6)
    band4(12)                                                       # später: neuer Schritt
    anfrage("/api/setzen", {"linie": 1, "werte": {"stumm": True}})  # Schalter: kein Klang-Schritt
    anfrage("/api/setzen", {"linie": 2, "werte": {"eingang_db": 4}})   # anderer Kanal: eigener Verlauf
    assert anfrage("/api/stand")[1]["rueckgaengig"][1] == start + 2

    status, a = anfrage("/api/rueckgaengig", {"linie": 1})
    l = a["einstellungen"]["linien"][1]
    assert status == 200 and l["baender"][3]["db"] == 6 and l["stumm"] is True     # Stumm bleibt!
    assert a["einstellungen"]["linien"][2]["eingang_db"] == 4                      # Kanal 3 unberührt
    status, a = anfrage("/api/rueckgaengig", {"linie": 1})
    assert a["einstellungen"]["linien"][1]["baender"][3]["db"] == 0
    anfrage("/api/setzen", {"linie": 1, "werte": {"stumm": False}})

    # Preset neu laden = Preset noch einmal wählen; geht auch rückgängig
    band4(9)
    status, a = anfrage("/api/preset", {"linie": 1, "name": "Neutral"})
    assert a["einstellungen"]["linien"][1]["baender"][3]["db"] == 0
    status, a = anfrage("/api/rueckgaengig", {"linie": 1})
    assert a["einstellungen"]["linien"][1]["baender"][3]["db"] == 9
    for _ in range(30):
        if anfrage("/api/rueckgaengig", {"linie": 1})[0] != 200:
            break
    status, a = anfrage("/api/rueckgaengig", {"linie": 1})
    assert status == 400 and "Nichts mehr" in a["fehler"]


def test_show_modus_sperrt_unterbrechungen_und_handys(motor):
    """Show-Modus (nur am Mac): nichts, was den Ton unterbricht; Handys nur Stumm/Clean/Effekte aus/EQ."""
    e = anfrage("/api/einstellungen")[1]
    assert anfrage("/api/setzen", {"global": {"show_modus": True}})[0] == 200
    try:
        s = anfrage("/api/stand")[1]
        assert s["show_modus"] is True
        # Am Mac: Klang ja, Ton-Unterbrechung nein
        assert anfrage("/api/setzen", {"linie": 0, "werte": {"komp_an": True}})[0] == 200
        l0 = e["linien"][0]
        for werte in ({"eingang": l0["eingang"] % 30 + 1}, {"ausgang": l0["ausgang"] % 30 + 1}, {"an": not l0["an"]}):
            status, a = anfrage("/api/setzen", {"linie": 0, "werte": werte})
            assert status == 409 and "unterbrechen" in a["fehler"], werte
        assert anfrage("/api/setzen", {"global": {"puffer": 128}})[0] == 409
        assert anfrage("/api/setzen", {"linie": 0, "werte": {"eingang": e["linien"][0]["eingang"]}})[0] == 200   # unverändert: ok
        assert anfrage("/api/datei?linie=0&name=x.wav", {"x": 1})[0] == 409                  # kein Zuhause testen
        assert anfrage("/api/einstellungen")[1]["puffer"] == e["puffer"]

        ip = lan_ip()
        if ip is not None:
            fenster = anfrage("/api/koppeln/fenster", {})[1]
            time.sleep(0.3)
            token = anfrage("/api/koppeln", {"pin": fenster["pin"], "name": "Handy Show"}, host=ip)[1]["token"]
            kopf = {"X-Gesang-Token": token}
            assert anfrage("/api/setzen", {"linie": 1, "werte": {"stumm": True}}, host=ip, kopf=kopf)[0] == 200
            assert anfrage("/api/setzen", {"linie": 1, "werte": {"stumm": False, "clean": False}}, host=ip, kopf=kopf)[0] == 200
            band = anfrage("/api/einstellungen")[1]["linien"][1]["baender"]
            band[2] = {**band[2], "db": 3}
            assert anfrage("/api/setzen", {"linie": 1, "werte": {"baender": band}}, host=ip, kopf=kopf)[0] == 200
            status, a = anfrage("/api/setzen", {"linie": 1, "werte": {"komp_schwelle_db": -40}}, host=ip, kopf=kopf)
            assert status == 403 and "Handy" in a["fehler"]
            assert anfrage("/api/preset", {"linie": 1, "name": "Neutral"}, host=ip, kopf=kopf)[0] == 403
            assert anfrage("/api/rueckgaengig", {"linie": 1}, host=ip, kopf=kopf)[0] == 403
            assert anfrage("/api/setzen", {"global": {"show_modus": False}}, host=ip, kopf=kopf)[0] == 403   # nur am Mac
            assert anfrage("/api/stand")[1]["show_modus"] is True
            anfrage("/api/koppeln/entfernen", {"alle": True})
    finally:
        assert anfrage("/api/setzen", {"global": {"show_modus": False}})[0] == 200
    assert anfrage("/api/setzen", {"global": {"puffer": e["puffer"]}})[0] == 200          # danach geht es wieder
    zeilen = anfrage("/api/protokoll?zeilen=50")[1]["zeilen"]
    assert any("Show-Modus AN" in z for z in zeilen) and any("Show-Modus aus" in z for z in zeilen)


def test_szenen_speichern_laden_nur_klang(motor):
    """Szene = Klang aller 4 Kanäle. Laden ändert An/Aus, Stumm und Kanäle nicht; pro Kanal rückgängig."""
    anfrage("/api/preset", {"linie": 0, "name": "Lead-Gesang Frau"})
    anfrage("/api/preset", {"linie": 1, "name": "Neutral"})
    time.sleep(1.6)
    status, s = anfrage("/api/szene/speichern", {"name": "Ballade"})
    assert status == 200 and "Ballade" in s["namen"]
    anfrage("/api/preset", {"linie": 0, "name": "Neutral"})
    anfrage("/api/setzen", {"linie": 1, "werte": {"komp_an": True, "stumm": True, "eingang": 6}})
    vorher = anfrage("/api/einstellungen")[1]["linien"]
    status, a = anfrage("/api/szene/laden", {"name": "Ballade"})
    l = a["einstellungen"]["linien"]
    assert status == 200 and l[0]["preset"] == "Lead-Gesang Frau" and l[1]["komp_an"] is False
    assert l[1]["stumm"] is True and l[1]["eingang"] == vorher[1]["eingang"] == 6     # Schalter und Kanäle bleiben
    status, a = anfrage("/api/rueckgaengig", {"linie": 0})
    assert a["einstellungen"]["linien"][0]["preset"] == "Neutral"
    assert anfrage("/api/szenen")[1]["namen"] == ["Ballade"]
    assert anfrage("/api/szene/laden", {"name": "Gibtsnicht"})[0] == 400
    assert anfrage("/api/szene/loeschen", {"name": "Ballade"})[1]["namen"] == []
    anfrage("/api/setzen", {"linie": 1, "werte": {"stumm": False, "eingang": 2}})
