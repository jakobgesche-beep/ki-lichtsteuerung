"""Arbeitsplätze: Beim Koppeln legt das MacBook den Platz fest (Ton, Monitor, Gesang, Funk). Ein Platz-Gerät
sieht Ablauf und Nachrichten, fasst aber das Licht nicht an; Funk + Ablauf schaltet den Ablauf weiter."""
import pytest
from fastapi.testclient import TestClient

from lichtsteuerung import aktionen, daten, tablet
from lichtsteuerung.kopplung import Kopplung
from lichtsteuerung.show import Show



def _bis(ws, bedingung, hoechstens=300):
    for _ in range(hoechstens):
        nachricht = ws.receive_json()
        if bedingung(nachricht):
            return nachricht
    raise AssertionError("Nachricht kam nicht")


def _befehl(ws, seq, was, **felder):
    ws.send_json({"typ": "befehl", "seq": seq, "was": was, **felder})
    return _bis(ws, lambda n: n.get("typ") == "antwort" and n.get("seq") == seq)

PUNKTE = [{"art": "ansage", "titel": "Begrüßung", "notizen": {"ton": "Rednerpult auf", "funk": "Funk 1 an Frau K."},
           "mikros": {"Funk 1": "Frau K."}},
          {"art": "song", "titel": "Boböd", "notizen": {"ton": "Band", "monitor": "Keys lauter"},
           "mikros": {"Funk 1": "Max"}}]


@pytest.fixture
def show(tmp_path):
    daten.einrichten(tmp_path / "d")
    s = Show(daten.Pfade(tmp_path / "d", daten.PROJEKT / "catalog"))
    s.ablauf.punkte_setzen(PUNKTE)
    return s


def _koppeln(show, rolle, name="Handy"):
    show.fernbedienung.kopplung.fenster_oeffnen(rolle)
    pin = show.fernbedienung.kopplung.fenster()["pin"]
    antwort = TestClient(show.fernbedienung.app).post("/pult/koppeln", json={"pin": pin, "name": name}).json()
    return antwort["token"], antwort["platz"]


def test_rolle_kommt_vom_fenster_am_mac_nicht_vom_geraet(tmp_path):
    k = Kopplung(tmp_path / "netz_geraete.json")
    assert k.fenster_oeffnen("funk")["rolle"] == "funk"
    token = k.koppeln(k.fenster()["pin"], "Funk-Handy", "10.0.0.7")
    assert k.pruefen(token)["rolle"] == "funk"
    eintrag = k.liste()[0]
    assert eintrag["platz"] == "funk" and eintrag["rolle_name"] == "Funk + Ablauf"
    assert k.hat_geraet() and not k.hat_ipad()
    with pytest.raises(ValueError):
        k.fenster_oeffnen("chef")
    neu = Kopplung(tmp_path / "netz_geraete.json")                       # nach einem Neustart
    assert neu.pruefen(token)["rolle"] == "funk"


def test_netz_server_startet_auch_mit_nur_einem_handy(show, monkeypatch):
    fern = show.fernbedienung
    gestartet = []
    monkeypatch.setattr(fern, "einschalten", lambda *a, **k: gestartet.append(1))
    fern.kopplung.fenster_oeffnen("ton")
    fern.kopplung.koppeln(fern.kopplung.fenster()["pin"], "Ton", "10.0.0.8")
    fern.automatisch_starten()
    assert gestartet == [1]


def test_platz_darf_kein_licht():
    s = aktionen.Sitzung(None, "Ton-Handy", "ton")
    for was in ("fader", "override", "chat", "ablauf_weiter", "akku"):
        with pytest.raises(PermissionError, match="Lichtpult"):
            aktionen.ausfuehren(None, was, {}, s)
    with pytest.raises(ValueError):
        aktionen.ausfuehren(None, "beenden", {}, s)


def test_platz_geraet_sieht_ablauf_und_nachrichten_aber_kein_licht(show):
    token, platz = _koppeln(show, "ton", "Ton-Handy")
    assert platz == "ton"
    client = TestClient(show.fernbedienung.app)
    with client.websocket_connect("/pult/ws") as ws:
        ws.send_json({"typ": "hallo", "token": token})
        fest = _bis(ws, lambda n: n.get("typ") == "fest")
        assert fest["platz"] == "ton" and fest["platz_name"] == "Ton FOH" and "geraete" not in fest
        voll = _bis(ws, lambda n: n.get("typ") == "zustand" and n.get("voll"))
        assert set(voll) - {"typ", "voll"} <= set(tablet.PLATZ_TEILE)
        assert voll["ablauf_voll"]["punkte"][0]["notizen"]["ton"] == "Rednerpult auf"
        assert "exec" not in voll and "prog" not in voll
        vorher = show.pult.executor(1).fader
        verboten = _befehl(ws, 1, "fader", nr=1, wert=0.37)
        assert verboten["ok"] is False and "Lichtpult" in verboten["fehler"]
        assert show.pult.executor(1).fader == vorher
        assert _befehl(ws, 2, "nachricht", an="licht", art="mikro")["ok"]
        nachricht = show.nachrichten.liste[-1]
        assert nachricht["von"] == "ton" and nachricht["von_name"] == "Ton-Handy"
        assert _befehl(ws, 3, "ablauf_weiter")["ok"] is False                 # weiterschalten darf nur Funk


def test_funk_schaltet_den_ablauf_und_wechselt_akkus(show):
    token, platz = _koppeln(show, "funk", "Funk-Handy")
    assert platz == "funk"
    client = TestClient(show.fernbedienung.app)
    with client.websocket_connect("/pult/ws") as ws:
        ws.send_json({"typ": "hallo", "token": token})
        _bis(ws, lambda n: n.get("typ") == "fest")
        assert _befehl(ws, 1, "ablauf_weiter")["ok"]
        assert show.ablauf.jetzt()["titel"] == "Begrüßung"
        neu = _bis(ws, lambda n: n.get("typ") == "zustand" and (n.get("ablauf_voll") or {}).get("aktuell") == 0)
        assert neu["ablauf_voll"]["tausch_naechster"][0]["text"] == "Funk 1: Frau K. → Max"
        assert _befehl(ws, 2, "akku", mikro="Funk 1")["ok"]
        assert show.ablauf.akkus["Funk 1"]
        assert _befehl(ws, 3, "seite", seite=2)["ok"] is False


def test_lichtpult_bekommt_den_platz_im_fest_und_kein_ablauf_voll(show):
    licht, _ = _koppeln(show, "ipad", "iPad Licht")
    funk, _ = _koppeln(show, "funk", "Funk-Handy")
    client = TestClient(show.fernbedienung.app)
    with client.websocket_connect("/pult/ws") as ws_funk, client.websocket_connect("/pult/ws") as ws:
        ws_funk.send_json({"typ": "hallo", "token": funk})
        _bis(ws_funk, lambda n: n.get("typ") == "fest")
        ws.send_json({"typ": "hallo", "token": licht})
        assert _bis(ws, lambda n: n.get("typ") == "fest")["platz"] == "licht"
        voll = _bis(ws, lambda n: n.get("typ") == "zustand" and n.get("voll"))
        assert "exec" in voll and "ablauf" in voll and "ablauf_voll" not in voll and "hinweis" not in voll


def test_mac_oeffnet_fenster_fuer_einen_platz_und_link_zeigt_auf_die_platz_seite(show):
    from lichtsteuerung.server import erstelle_app
    show.fernbedienung.host = "127.0.0.1"                     # Tests: nie fürs ganze WLAN öffnen
    with TestClient(erstelle_app(show)) as client:
        try:
            zustand = client.post("/api/netz/koppeln", json={"rolle": "monitor"}).json()
            assert zustand["fenster"]["rolle"] == "monitor" and zustand["rollen"]["funk"] == "Funk + Ablauf"
            assert zustand["links"] and "/platz/?pin=" in zustand["links"][0]["link"]
            assert client.post("/api/netz/koppeln", json={"rolle": "chef"}).status_code == 400
            assert "/pult/?pin=" in client.post("/api/netz/koppeln").json()["links"][0]["link"]
        finally:
            client.post("/api/netz/aus")
    fern = TestClient(show.fernbedienung.app)
    seite = fern.get("/platz/")
    assert seite.status_code == 200 and "{{VERSION}}" not in seite.text
    assert fern.get("/platz/manifest.webmanifest").json()["start_url"] == "/platz/"
    assert fern.get("/pult/static/platz.js").status_code == 200


# --- Gesang-Platz -----------------------------------------------------------------------------------

@pytest.fixture
def gesang_server():
    """Ersatz für das Gesang-Programm: Stand, Einstellungen, Szenen; merkt sich, was gesetzt wurde."""
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    linien = [{"name": f"Gesang {i + 1}", "an": i < 2, "hall_an": False, "echo_an": i == 1, "tonhoehe_an": False,
               "bypass": False, "clean": False, "stumm": False, "hall_mix": 0.25, "echo_mix": 0.2, "tonhoehe_staerke": 0.8}
              for i in range(4)]
    gesetzt = []

    class Antwort(BaseHTTPRequestHandler):
        def _json(self, inhalt, code=200):
            text = json.dumps(inhalt).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(text)))
            self.end_headers()
            self.wfile.write(text)

        def do_GET(self):
            if self.path == "/api/stand":
                self._json({"zustand": "laeuft", "banner": "", "banner_art": "", "handy_an": False,
                            "linien": [{"nummer": i + 1, "name": l["name"], "an": l["an"], "zustand": "ok", "preset": "Lead"}
                                       for i, l in enumerate(linien)]})
            elif self.path == "/api/einstellungen":
                self._json({"linien": linien})
            elif self.path == "/api/szenen":
                self._json({"namen": ["Ballade", "Hall groß"]})
            else:
                self._json({"fehler": "Gibt es nicht."}, 404)

        def do_POST(self):
            inhalt = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            gesetzt.append((self.path, inhalt))
            if self.path == "/api/setzen":
                if "eingang" in inhalt["werte"]:
                    return self._json({"fehler": "Show-Modus: Das würde den Ton kurz unterbrechen."}, 409)
                linien[inhalt["linie"]].update(inhalt["werte"])
            self._json({"ok": True})

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Antwort)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", gesetzt, linien
    server.shutdown()
    server.server_close()


def _gesang_verbinden(show, adresse):
    show.gesang.adresse = adresse
    show.gesang.holen()
    show.gesang.szenen_namen = ["Ballade", "Hall groß"]
    show.gesang.effekte_holen()


def test_gesang_schalter_und_anteile_fuer_den_platz(show, gesang_server):
    adresse, gesetzt, linien = gesang_server
    _gesang_verbinden(show, adresse)
    e = show.gesang.effekte_stand()
    assert e["laeuft"] and e["geholt"] and [l["name"] for l in e["linien"]] == ["Gesang 1", "Gesang 2", "Gesang 3", "Gesang 4"]
    assert e["linien"][0]["an"] and not e["linien"][2]["an"] and e["linien"][1]["echo"] and e["linien"][0]["hall_mix"] == 0.25
    assert "80 %" not in show.gesang.mischen(1, "hall_mix", 7)          # wird auf 0..1 begrenzt
    assert gesetzt[-1] == ("/api/setzen", {"linie": 0, "werte": {"hall_mix": 1.0}})
    with pytest.raises(ValueError):
        show.gesang.mischen(1, "eingang_db", 0.5)                        # nur Hall, Echo, Tonhöhe
    with pytest.raises(ValueError):
        show.gesang.mischen(9, "hall_mix", 0.5)
    show.gesang.schalten("szene", "Ballade")
    assert show.gesang.effekte_stand()["letzte_szene"] == "Ballade"


def test_gesang_platz_schaltet_effekte_aber_ton_nicht(show, gesang_server):
    adresse, gesetzt, linien = gesang_server
    _gesang_verbinden(show, adresse)
    gesang, _ = _koppeln(show, "gesang", "Gesang-Laptop")
    ton, _ = _koppeln(show, "ton", "Ton-Handy")
    client = TestClient(show.fernbedienung.app)
    with client.websocket_connect("/pult/ws") as ws:
        ws.send_json({"typ": "hallo", "token": gesang})
        _bis(ws, lambda n: n.get("typ") == "fest")
        voll = _bis(ws, lambda n: n.get("typ") == "zustand" and n.get("voll"))
        assert voll["gesang_effekte"]["szenen"] == ["Ballade", "Hall groß"] and voll["gesang"]["laeuft"]
        antwort = _befehl(ws, 1, "gesang_schalten", linie=1, schalter="hall", an=True)
        assert antwort["ok"] and "Hall an" in antwort["ergebnis"]["text"] and linien[0]["hall_an"] is True
        assert _befehl(ws, 2, "gesang_mix", linie=2, feld="echo_mix", wert=0.4)["ok"] and linien[1]["echo_mix"] == 0.4
        assert _befehl(ws, 3, "gesang_szene", name="Hall groß")["ok"]
        assert gesetzt[-1] == ("/api/szene/laden", {"name": "Hall groß"})
        assert _befehl(ws, 4, "gesang_szene", name="Gibt es nicht")["ok"] is False
        assert _befehl(ws, 5, "fader", nr=1, wert=0.3)["ok"] is False
    with client.websocket_connect("/pult/ws") as ws:
        ws.send_json({"typ": "hallo", "token": ton})
        _bis(ws, lambda n: n.get("typ") == "fest")
        voll = _bis(ws, lambda n: n.get("typ") == "zustand" and n.get("voll"))
        assert "gesang_effekte" not in voll and "gesang" not in voll
        assert _befehl(ws, 1, "gesang_schalten", linie=1, schalter="stumm", an=True)["ok"] is False
    assert linien[0]["stumm"] is False


def test_mac_sieht_welche_plaetze_verbunden_sind(show):
    from lichtsteuerung import konzertcheck
    funk, _ = _koppeln(show, "funk", "Lea (Funk)")
    _koppeln(show, "ton", "Tim")
    client = TestClient(show.fernbedienung.app)
    with client.websocket_connect("/pult/ws") as ws:
        ws.send_json({"typ": "hallo", "token": funk})
        _bis(ws, lambda n: n.get("typ") == "zustand")          # erst nach „fest“ zählt das Handy als verbunden
        assert show.live_daten()["plaetze"] == {"funk": ["Lea (Funk)"]}
    assert show.live_daten()["plaetze"] == {}
    punkte = [p for p in konzertcheck.pruefen(show) if p["thema"] == "Plätze"]       # Netz-Server aus: keiner da
    assert punkte and punkte[0]["stufe"] == "hinweis" and "Funk + Ablauf, Ton FOH" in punkte[0]["text"]
