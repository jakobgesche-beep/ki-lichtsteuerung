"""Arbeitsplätze: Beim Koppeln legt das MacBook den Platz fest (Ton, Monitor, Funk). Ein Platz-Gerät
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


# --- Gesang-Platz von früher (bis 3.4) ---------------------------------------------------------------

def test_gesang_platz_von_frueher_sieht_nur_noch_zu(tmp_path):
    """Seit 4.0 gibt es den Gesang-Platz nicht mehr. Ein so gekoppeltes Handy sieht nur noch zu (wie Ton FOH) und wird
    nie zum Lichtpult – auch eine ganz unbekannte Rolle nicht."""
    from lichtsteuerung.kopplung import fingerabdruck, platz_von
    pfad = tmp_path / "netz_geraete.json"
    daten.schreibe_json(pfad, {"geraete": [{"name": "Gesang-Laptop", "rolle": "gesang", "hash": fingerabdruck("geheim")}]})
    eintrag = Kopplung(pfad).liste()[0]
    assert eintrag["rolle"] == "ton" and eintrag["platz"] == "ton"
    assert platz_von("gesang") == "ton" and platz_von("gibt-es-nicht") == "ton"
    assert platz_von(None) == "licht" and platz_von("ipad") == "licht"        # alte Einträge ohne Rolle: iPad-Pult
    assert "gesang_schalten" not in aktionen.AKTIONEN and "gesang" not in aktionen.PLATZ_DARF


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
