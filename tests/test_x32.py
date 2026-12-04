"""X32 übers Netzwerk, nur lesen: gegen eine X32-Attrappe auf 127.0.0.1 (kein echtes Pult nötig).

Wichtigste Regel: Das Programm schickt dem X32 nie etwas, das am Pult etwas ändert."""
import struct
import time

import pytest
from fastapi.testclient import TestClient

from lichtsteuerung import daten, konzertcheck, tablet
from lichtsteuerung.server import erstelle_app
from lichtsteuerung.show import Show
from lichtsteuerung.x32 import (KANAELE, SPERRE_TEXT, X32Netz, fader_db, meter_blob, meter_lesen, osc_lesen,
                                osc_nachricht)
from werkzeuge.x32_attrappe import X32Attrappe


def _warten(bedingung, sekunden=8.0):                 # langsame CI-Rechner: lieber länger (endet sofort bei Erfolg)
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        if bedingung():
            return True
        time.sleep(0.02)
    return False


def _bis(ws, bedingung, hoechstens=400):
    for _ in range(hoechstens):
        nachricht = ws.receive_json()
        if bedingung(nachricht):
            return nachricht
    raise AssertionError("Nachricht kam nicht")


@pytest.fixture
def pult():
    p = X32Attrappe().starten()
    p.kanal(5, name="Funk 1", an=1, fader=0.75, pegel=0.3)
    p.kanal(6, name="Funk 2", an=0, fader=0.75, pegel=0.0)
    p.kanal(17, name="Rednerpult", an=1, fader=0.1)
    yield p
    p.stoppen()


@pytest.fixture
def x32(tmp_path, pult):
    x = X32Netz(tmp_path / "x32.json", port=pult.port)
    x.einstellen("127.0.0.1", {"funk": [5, 6], "rednerpult": [17]})
    x.starten()
    yield x
    x.stoppen()


# --- OSC und Umrechnungen ------------------------------------------------------------------

def test_osc_hin_und_zurueck_auch_mit_blob():
    roh = osc_nachricht("/xinfo", "192.168.1.20", "X32", 1, 0.5, b"\x01\x02\x03")
    assert len(roh) % 4 == 0
    adresse, werte = osc_lesen(roh)
    assert adresse == "/xinfo" and werte[:4] == ["192.168.1.20", "X32", 1, 0.5] and werte[4] == b"\x01\x02\x03"
    assert osc_lesen(osc_nachricht("/xremote")) == ("/xremote", [])


@pytest.mark.parametrize("roh", [b"", b"/ch", b"/ch/01/mix/on\x00\x00\x00,i\x00\x00\x00\x01",
                                 osc_nachricht("/meters/0", b"abcd")[:-6], b"\xff" * 40,
                                 b"/a\x00\x00,b\x00\x00" + struct.pack(">i", 9999)])
def test_kaputte_pakete_stuerzen_nicht_ab(roh):
    adresse, werte = osc_lesen(roh)
    assert isinstance(adresse, str) and isinstance(werte, list)


def test_pegel_blob_und_fader_in_db():
    assert meter_lesen(meter_blob([0.5, 1.0])) == [0.5, 1.0]
    assert meter_lesen(b"\x01") == [] and meter_lesen(struct.pack("<i", 50) + b"\x00" * 8) == [0.0, 0.0]
    assert fader_db(0.75) == 0 and fader_db(0.25) == -30 and fader_db(0.5) == -10 and fader_db(0) == -90
    assert fader_db(1.0) == 10


# --- Einstellungen ---------------------------------------------------------------------------

def test_einstellen_prueft_ip_und_doppelte_kanaele(tmp_path):
    datei = tmp_path / "x32.json"
    daten.schreibe_json(datei, {"platzhalter": True, "ip": "", "zuspieler_kanaele": [9]})
    x = X32Netz(datei)
    with pytest.raises(ValueError, match="IP-Adresse"):
        x.einstellen("192.168.1")
    with pytest.raises(ValueError, match="Kanal 3"):
        x.einstellen(rollen={"funk": [3, 4], "rednerpult": [3]})
    x.einstellen("192.168.1.20", {"funk": [6, 5, 5, "7", 40, "x"], "band": [1]})
    assert x.rollen == {"funk": [5, 6, 7], "rednerpult": [], "band": [1]}
    neu = X32Netz(datei)                                              # nach einem Neustart
    assert neu.ip == "192.168.1.20" and neu.rollen["funk"] == [5, 6, 7]
    roh = daten.lese_json_sicher(datei, {})
    assert roh["platzhalter"] is False and roh["zuspieler_kanaele"] == [9]   # Unbekanntes bleibt erhalten
    z = neu.zustand()
    assert len(z["kanaele"]) == KANAELE and not z["verbunden"] and neu.rolle("funk") == []


def test_ohne_ip_startet_nichts(tmp_path):
    daten.einrichten(tmp_path / "d")
    show = Show(daten.Pfade(tmp_path / "d", daten.PROJEKT / "catalog"))
    assert show.x32.ip == "" and show.x32.kurz() == {"eingerichtet": False, "verbunden": False, "rednerpult": False}
    assert tablet.x32_funk(show) == {"eingerichtet": False}
    assert not [p for p in konzertcheck.pruefen(show) if p["thema"] == "X32"]


# --- Mitlesen ---------------------------------------------------------------------------------

def test_liest_namen_schalter_fader_und_pegel_und_aendert_nichts(x32, pult):
    assert _warten(lambda: x32.verbunden and x32.kanal(5)["pegel_db"] is not None and x32.kanal(17)["name"] == "Rednerpult")
    funk1 = x32.kanal(5)
    assert funk1["name"] == "Funk 1" and funk1["an"] is True and funk1["db"] == 0 and funk1["offen"]
    assert funk1["rolle"] == "funk" and funk1["signal"] and -11 < funk1["pegel_db"] < -10
    funk2 = x32.kanal(6)
    assert funk2["an"] is False and not funk2["offen"] and not funk2["signal"]
    assert x32.info["name"] == "X32-Attrappe" and x32.info["modell"] == "X32C"
    assert not x32.rednerpult_offen()                                 # Fader unten (−60 dB)
    pult.kanal(17, fader=0.6)                                         # jemand schiebt am X32 den Fader hoch
    assert _warten(x32.rednerpult_offen)
    pult.kanal(17, an=0)
    assert _warten(lambda: not x32.rednerpult_offen())
    assert pult.fragen > 10
    assert pult.aenderungen == []                                     # nie etwas am Pult geändert


def test_merkt_wenn_das_x32_weg_ist(x32, pult, monkeypatch):
    import lichtsteuerung.x32 as modul
    assert _warten(lambda: x32.verbunden)
    monkeypatch.setattr(modul, "lokales_netz_gesperrt", lambda: True)
    x32.zuletzt -= 10                                                 # wie: seit 10 s nichts mehr gehört
    pult.stumm = True
    assert _warten(lambda: not x32.verbunden and x32.gesperrt)
    assert x32.rolle("funk") == [] and x32.zustand()["sperre_text"] == SPERRE_TEXT
    pult.stumm = False
    assert _warten(lambda: x32.verbunden and not x32.gesperrt, 12)    # spätestens beim nächsten /xinfo wieder da


def test_suchen_findet_die_attrappe(tmp_path, pult):
    x = X32Netz(tmp_path / "x32.json", port=pult.port)
    x.ip = "127.0.0.1"                                                # Broadcast erreicht 127.0.0.1 nicht immer
    try:
        gefunden = x.suchen(0.5)
    finally:
        x.stoppen()
    assert {"ip": "127.0.0.1", "name": "X32-Attrappe", "modell": "X32C", "firmware": "4.06"} in gefunden


def test_fremde_absender_zaehlen_nicht(tmp_path):
    x = X32Netz(tmp_path / "x32.json")
    x.einstellen("10.0.0.9")
    x.empfangen(osc_nachricht("/ch/05/mix/on", 1), ("10.0.0.8", 10023))
    assert not x.verbunden and x.kanaele == {}
    x.empfangen(osc_nachricht("/ch/05/mix/on", 1), ("10.0.0.9", 10023))
    x.empfangen(osc_nachricht("/ch/99/mix/on", 1), ("10.0.0.9", 10023))
    x.empfangen(osc_nachricht("/meters/0", b"\x01\x00"), ("10.0.0.9", 10023))
    assert x.verbunden and list(x.kanaele) == [5] and x.pegel == []


# --- In der Show: Funk-Platz, Hinweis fürs Licht, Konzert-Check, Setup-Seite --------------------------

PUNKTE = [{"art": "ansage", "titel": "Begrüßung", "mikros": {"Funk 1": "Frau K."}},
          {"art": "song", "titel": "Boböd", "mikros": {"funk 1": "Max", "Funk 2": "Lea"}}]


@pytest.fixture
def show(tmp_path, pult):
    daten.einrichten(tmp_path / "d")
    s = Show(daten.Pfade(tmp_path / "d", daten.PROJEKT / "catalog"))
    s.ablauf.punkte_setzen(PUNKTE)
    s.x32.port = pult.port
    yield s
    s.x32.stoppen()


def test_setup_seite_speichert_und_startet(show, pult):
    client = TestClient(erstelle_app(show))
    assert client.get("/api/x32").json()["ip"] == ""
    falsch = client.post("/api/x32", json={"ip": "300.1"})
    assert falsch.status_code == 400 and "IP-Adresse" in falsch.json()["fehler"]
    z = client.post("/api/x32", json={"ip": "127.0.0.1", "rollen": {"funk": [5, 6], "rednerpult": [17]}}).json()
    assert z["ip"] == "127.0.0.1" and z["rollen"]["funk"] == [5, 6] and z["rollen_namen"]["funk"] == "Funk"
    assert _warten(lambda: client.get("/api/x32").json()["verbunden"])
    assert _warten(lambda: client.get("/api/x32").json()["kanaele"][4]["name"] == "Funk 1")
    assert client.post("/api/x32", json={"rollen": {"funk": [5], "band": [5]}}).status_code == 400
    gefunden = client.post("/api/x32/suchen").json()["gefunden"]
    assert any(g["name"] == "X32-Attrappe" for g in gefunden)
    assert show.live_daten()["x32"]["verbunden"]
    assert pult.aenderungen == []


def test_funk_platz_sieht_mikros_mit_personen_aus_dem_ablauf(show, pult):
    show.x32.einstellen("127.0.0.1", {"funk": [5, 6], "rednerpult": [17]})
    show.x32.starten()
    assert _warten(lambda: show.x32.kanal(6)["name"] == "Funk 2" and show.x32.kanal(5)["pegel_db"] is not None)
    show.ablauf.weiter()                                              # Begrüßung
    f = tablet.x32_funk(show)
    assert f["eingerichtet"] and f["verbunden"] and f["anzahl"] == 2
    eins, zwei = f["kanaele"]
    assert eins["name"] == "Funk 1" and eins["offen"] and eins["signal"] and eins["person"] == "Frau K."
    assert eins["danach"] == "Max" and 7 <= eins["stufe"] <= 9                        # „funk 1“ = „Funk 1“
    assert zwei["an"] is False and zwei["person"] == "" and zwei["danach"] == "Lea" and zwei["stufe"] == 0


def _koppeln(show, rolle, name):
    show.fernbedienung.kopplung.fenster_oeffnen(rolle)
    pin = show.fernbedienung.kopplung.fenster()["pin"]
    return TestClient(show.fernbedienung.app).post("/pult/koppeln", json={"pin": pin, "name": name}).json()["token"]


def test_nur_der_funk_platz_bekommt_die_x32_mikros(show, pult):
    show.x32.einstellen("127.0.0.1", {"funk": [5]})
    show.x32.starten()
    assert _warten(lambda: show.x32.verbunden)
    funk, ton = _koppeln(show, "funk", "Funk-Handy"), _koppeln(show, "ton", "Ton-Handy")
    client = TestClient(show.fernbedienung.app)
    with client.websocket_connect("/pult/ws") as ws_funk, client.websocket_connect("/pult/ws") as ws_ton:
        ws_funk.send_json({"typ": "hallo", "token": funk})
        ws_ton.send_json({"typ": "hallo", "token": ton})
        voll = _bis(ws_funk, lambda n: n.get("typ") == "zustand" and n.get("voll"))
        assert voll["x32_funk"]["kanaele"][0]["name"] == "Funk 1"
        voll_ton = _bis(ws_ton, lambda n: n.get("typ") == "zustand" and n.get("voll"))
        assert "x32_funk" not in voll_ton
        pult.kanal(5, an=0)                                           # Funk 1 am X32 stumm geschaltet
        neu = _bis(ws_funk, lambda n: n.get("typ") == "zustand" and "x32_funk" in n
                   and n["x32_funk"]["kanaele"][0]["an"] is False)
        assert neu["x32_funk"]["kanaele"][0]["offen"] is False
    assert pult.aenderungen == []


def test_rednerpult_offen_ist_nur_ein_hinweis_fuers_licht(show, pult):
    show.x32.einstellen("127.0.0.1", {"rednerpult": [17]})
    show.x32.starten()
    assert _warten(lambda: show.x32.verbunden)
    assert (show.takt_stand()["hinweis"] or {}).get("art") != "rednerpult"
    vorher = show.pult.status()
    pult.kanal(17, fader=0.75)
    assert _warten(lambda: (show.takt_stand()["hinweis"] or {}).get("text") == "Rednerpult offen")
    assert show.live_daten()["x32"]["rednerpult"] is True
    assert show._hinweis_mit_x32({"art": "drop", "text": "Drop!"})["art"] == "drop"          # Drop ist wichtiger
    assert show.pult.status() == vorher                                                      # Licht schaltet nichts


def test_konzertcheck_zeigt_den_x32_stand(show, pult, monkeypatch):
    import lichtsteuerung.x32 as modul
    show.x32.einstellen("127.0.0.1", {"funk": [5, 6]})
    show.x32.starten()
    assert _warten(lambda: show.x32.verbunden)
    punkt = next(p for p in konzertcheck.pruefen(show) if p["thema"] == "X32")
    assert punkt["stufe"] == "ok" and "2 Funk-Kanäle" in punkt["text"]
    show.x32.stoppen()
    pult.stumm = True
    show.x32.zuletzt -= 30
    punkt = next(p for p in konzertcheck.pruefen(show) if p["thema"] == "X32")
    assert punkt["stufe"] == "hinweis" and "antwortet nicht" in punkt["text"]
    monkeypatch.setattr(modul, "lokales_netz_gesperrt", lambda: True)
    show.x32.gesperrt = True
    punkt = next(p for p in konzertcheck.pruefen(show) if p["thema"] == "X32")
    assert punkt["stufe"] == "problem" and "Lokales Netzwerk" in punkt["text"]
