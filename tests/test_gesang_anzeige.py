"""Die Lichtsteuerung zeigt das Gesang-Programm nur an: Mac-Seite, iPad, Konzert-Check, Update-Sperre.

Ein kleiner Ersatz-Server spielt das Gesang-Programm (antwortet auf /api/stand), so geht der Test auch ohne Swift.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from lichtsteuerung import checkliste, daten, konzertcheck, tablet
from lichtsteuerung.gesang import Gesang
from lichtsteuerung.server import erstelle_app
from lichtsteuerung.show import Show


def linie(nummer, an=True, zustand="ok", **mehr):
    werte = {"nummer": nummer, "name": f"Gesang {nummer}", "an": an, "zustand": zustand if an else "aus",
             "preset": "Lead-Gesang Frau", "ein_db": -18.4, "aus_db": -12.0, "komp_db": -3.2, "deesser_db": 0.0,
             "ausgelassen": [], "clean_kanal": f"Kanal {nummer + 10}", "eingang": nummer, "ausgang": nummer, "fehler": 0}
    werte.update(mehr)
    return werte


def stand(**mehr):
    werte = {"version": "2.5.5", "zustand": "laeuft", "meldung": "", "geraet": "X-USB", "rate": 48000, "puffer": 128,
             "linien": [linie(1), linie(2), linie(3, an=False), linie(4, an=False)], "banner": "", "banner_art": "",
             "rechenzeit": 0.05, "handy_an": True, "gekoppelt": 1, "warnungen": []}
    werte.update(mehr)
    return werte


@pytest.fixture
def gesang_server():
    inhalt = {"stand": stand()}

    class Antwort(BaseHTTPRequestHandler):
        def do_GET(self):
            text = json.dumps(inhalt["stand"]).encode()
            self.send_response(200 if self.path == "/api/stand" else 404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(text)))
            self.end_headers()
            self.wfile.write(text)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Antwort)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", inhalt
    server.shutdown()
    server.server_close()


@pytest.fixture
def show(tmp_path):
    daten.einrichten(tmp_path / "d")
    return Show(daten.Pfade(tmp_path / "d", daten.PROJEKT / "catalog"))


def test_ohne_gesang_programm_ist_nichts_zu_sehen():
    g = Gesang("http://127.0.0.1:9")                   # dort hört niemand zu
    assert g.holen() is None
    z = g.zustand()
    assert not z["laeuft"] and not z["weg"] and z["banner"] == "" and z["linien"] == []
    assert g.check_punkt() is None                    # Gesang wird nicht benutzt: kein Punkt im Konzert-Check


def test_laufendes_gesang_programm_wird_angezeigt(gesang_server):
    adresse, _ = gesang_server
    g = Gesang(adresse)
    assert g.holen()["zustand"] == "laeuft"
    z = g.zustand()
    assert z["laeuft"] and z["handy_an"] and z["geraet"] == "X-USB"
    assert [l["name"] for l in z["linien"]] == ["Gesang 1", "Gesang 2", "Gesang 3", "Gesang 4"]
    assert "gekoppelt" not in z and "deesser_db" not in z["linien"][0]      # nur, was die Anzeige braucht
    stufe, text = g.check_punkt()
    assert stufe == "ok" and "2 Kanäle" in text


def test_gesang_weg_gibt_rotes_banner(gesang_server):
    adresse, _ = gesang_server
    g = Gesang(adresse)
    g.holen()
    g.zeit -= 3.0                                     # seit 3 Sekunden keine Antwort mehr
    z = g.zustand()
    assert not z["laeuft"] and z["weg"] and z["banner_art"] == "rot" and "CLEAN-KANÄLE" in z["banner"]
    assert g.check_punkt()[0] == "problem"


def test_konzert_check_stufen(gesang_server):
    adresse, inhalt = gesang_server
    g = Gesang(adresse)
    inhalt["stand"] = stand(linien=[linie(1, zustand="clean_fehler"), linie(2)])
    g.holen()
    stufe, text = g.check_punkt()
    assert stufe == "problem" and "Gesang 1 CLEAN wegen Fehler" in text
    inhalt["stand"] = stand(linien=[linie(1, zustand="ausgelassen", ausgelassen=["Kompressor"]), linie(2)])
    g.holen()
    assert g.check_punkt()[0] == "hinweis"
    inhalt["stand"] = stand(zustand="geraet_fehlt", meldung="X-USB fehlt")
    g.holen()
    stufe, text = g.check_punkt()
    assert stufe == "problem" and "X-USB fehlt" in text
    inhalt["stand"] = stand(linien=[linie(1, an=False)])
    g.holen()
    assert g.check_punkt()[0] == "hinweis"


def test_konzert_check_neue_punkte(gesang_server):
    """Stiller Kanal (nichts vom X32), fehlender Clean-Kanal, übersteuerter Eingang – mit klarer Anweisung."""
    adresse, inhalt = gesang_server
    g = Gesang(adresse)
    inhalt["stand"] = stand(linien=[linie(1, eingang_still=True), linie(2)])
    g.holen()
    stufe, text = g.check_punkt()
    assert stufe == "problem" and "Gesang 1 bekommt nichts vom X32 (USB 1)" in text and "Card Out" in text
    inhalt["stand"] = stand(linien=[linie(1, clean_kanal=""), linie(2)])
    g.holen()
    stufe, text = g.check_punkt()
    assert stufe == "hinweis" and "Clean-Kanal fehlt bei Gesang 1" in text
    inhalt["stand"] = stand(linien=[linie(1), linie(2, uebersteuert=True)])
    g.holen()
    stufe, text = g.check_punkt()
    assert stufe == "hinweis" and "übersteuert bei Gesang 2" in text and "Gain" in text
    inhalt["stand"] = stand()
    g.holen()
    assert g.check_punkt()[0] == "ok"
    # die Felder kommen auch beim iPad an
    inhalt["stand"] = stand(linien=[linie(1, eingang_still=True, gruende={"EQ": "rechnete Unsinn"}), linie(2)])
    g.holen()
    z = g.zustand()
    assert z["linien"][0]["eingang_still"] is True and z["linien"][0]["gruende"] == {"EQ": "rechnete Unsinn"}


def test_mac_seite_ipad_konzertcheck_und_update_sperre(show, gesang_server):
    adresse, inhalt = gesang_server
    show.gesang.adresse = adresse
    client = TestClient(erstelle_app(show))
    assert client.get("/api/gesang").json()["laeuft"] is False
    assert tablet._gesang(show) is None               # iPad zeigt nichts, solange Gesang nicht benutzt wird
    assert "Gesang" not in show.update.sperrgrund()
    assert not [p for p in konzertcheck.pruefen(show) if p["thema"] == "Gesang"]

    inhalt["stand"] = stand(linien=[linie(1, ein_db=0.0, komp_db=-6.4), linie(2)])
    show.gesang.holen()
    assert client.get("/api/gesang").json()["laeuft"] is True
    assert show.live_daten()["gesang"]["laeuft"] is True
    ipad = tablet._gesang(show)
    assert ipad["laeuft"] and ipad["handy_an"]
    assert ipad["linien"][0]["ein"] == 0 and ipad["linien"][0]["komp"] == -6     # 0 dB bleibt 0 dB
    assert ipad["linien"][0]["clean_kanal"] == "Kanal 11"
    assert "Gesang-Programm beenden" in show.update.sperrgrund()
    punkte = [p for p in konzertcheck.pruefen(show) if p["thema"] == "Gesang"]
    assert punkte and punkte[0]["stufe"] == "ok"

    show.gesang.zeit -= 3.0                           # Gesang antwortet nicht mehr
    ipad = tablet._gesang(show)
    assert ipad["weg"] and ipad["banner_art"] == "rot"


def test_oeffnen_ohne_gesang_app_gibt_eine_meldung(show, monkeypatch):
    from lichtsteuerung import gesang as gesang_modul
    monkeypatch.setattr(gesang_modul, "app_pfad", lambda: None)
    antwort = TestClient(erstelle_app(show)).post("/api/gesang/oeffnen")
    assert antwort.status_code == 400 and "nur auf dem Mac" in antwort.json()["fehler"]


def test_aufbau_checkliste_zeigt_die_gesang_linien(show, gesang_server):
    adresse, inhalt = gesang_server
    show.gesang.adresse = adresse
    html = checkliste.seite(show)
    assert "Gesang (nur wenn benutzt)" in html and "nicht offen" in html and "Rotes Gesang-Banner" in html
    inhalt["stand"] = stand(linien=[linie(1, name="Lead Lisa", eingang=3, ausgang=9), linie(2, an=False)])
    show.gesang.holen()
    html = checkliste.seite(show)
    assert "Lead Lisa" in html and "USB 3" in html and "USB 9" in html and "Kanal 11" in html
