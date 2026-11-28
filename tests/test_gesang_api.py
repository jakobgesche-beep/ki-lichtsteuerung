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
    gespeichert = json.loads((motor / "einstellungen.json").read_text())
    assert gespeichert["linien"][0]["clean_kanal"] == "Kanal 7"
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
    gespeichert = json.loads((motor / "einstellungen.json").read_text())
    assert gespeichert["gekoppelt"][0]["name"] == "Handy Test" and len(gespeichert["gekoppelt"][0]["hash"]) == 64
    assert k["token"] not in json.dumps(gespeichert)                       # nur der Fingerabdruck liegt auf der Platte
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
