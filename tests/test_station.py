"""Station: zweiter Laptop (und iPad-Feld) mit der vollen Oberfläche über den Netz-Port – nur für Lichtpult-Geräte."""
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from lichtsteuerung import daten
from lichtsteuerung.server import erstelle_app
from lichtsteuerung.show import Show
from lichtsteuerung.station import NUR_AM_MAC, nur_am_mac


@pytest.fixture
def show(tmp_path):
    daten.einrichten(tmp_path / "d")
    s = Show(daten.Pfade(tmp_path / "d", daten.PROJEKT / "catalog"))
    s.automatik_an = False
    erstelle_app(s)                       # hängt die Oberfläche an den Netz-Server (wie beim echten Start)
    return s


def _koppeln(show, rolle="station", name="Laptop 2"):
    pin = show.fernbedienung.kopplung.fenster_oeffnen(rolle)["pin"]
    antwort = TestClient(show.fernbedienung.app).post("/pult/koppeln", json={"pin": pin, "name": name, "art": "browser"})
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def _angemeldet(show, rolle="station"):
    token = _koppeln(show, rolle)["token"]
    client = TestClient(show.fernbedienung.app)
    antwort = client.post("/station/anmelden", json={"token": token})
    assert antwort.status_code == 200, antwort.text
    return client, token, antwort


def test_ohne_anmeldung_nur_die_koppel_seite(show):
    client = TestClient(show.fernbedienung.app)
    seite = client.get("/station/")
    assert seite.status_code == 200 and "Station koppeln" in seite.text and "js/main.js" not in seite.text
    assert client.get("/station", follow_redirects=False).headers["location"] == "/station/"
    assert client.get("/station/api/pult").status_code == 401
    assert client.post("/station/api/befehl", json={"text": "Group 1 At 100"}).status_code == 401
    assert client.get("/station/js/main.js").status_code == 401
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/station/api/live") as ws:
            ws.receive_json()
    # Unsinnige Anmeldungen
    assert client.post("/station/anmelden", json={"token": "geraten"}).status_code == 401
    assert client.post("/station/anmelden", content=b"kein json").status_code == 401
    assert client.post("/station/anmelden", content=b"x" * 10000).status_code == 401
    client.cookies.set("station", "geraten", path="/station")
    assert client.get("/station/api/pult").status_code == 401


def test_zweiter_laptop_koppeln_und_alles_bedienen(show):
    gekoppelt = _koppeln(show)
    assert gekoppelt["platz"] == "licht" and gekoppelt["ziel"] == "/station/"
    client = TestClient(show.fernbedienung.app)
    antwort = client.post("/station/anmelden", json={"token": gekoppelt["token"]})
    assert antwort.status_code == 200 and antwort.json()["name"] == "Laptop 2"
    keks = antwort.headers["set-cookie"]
    assert "HttpOnly" in keks and "SameSite=Strict" in keks and "Path=/station" in keks
    # Dieselbe Oberfläche wie am MacBook
    seite = client.get("/station/")
    assert seite.status_code == 200 and "js/main.js" in seite.text
    assert client.get("/station/js/api.js").status_code == 200
    assert client.get("/station/vendor/three.module.min.js").status_code == 200
    assert client.get("/station/api/pult").status_code == 200
    antwort = client.post("/station/api/befehl", json={"text": "Group 1 At 50"})
    assert antwort.status_code == 200, antwort.text
    assert show.pult.programmer.werte                                   # derselbe Programmer wie am MacBook
    with client.websocket_connect("/station/api/live") as ws:
        assert "pult" in ws.receive_json()
    assert client.get("/station/patchplan").status_code == 200        # druckt der Browser der Station selbst
    # Abmelden: Cookie weg
    assert "Max-Age=0" in client.post("/station/abmelden").headers["set-cookie"]


@pytest.mark.parametrize("methode, pfad", [
    ("post", "/api/beenden"), ("post", "/api/update/installieren"), ("post", "/api/sicherung/export"),
    ("get", "/api/sicherung"), ("post", "/api/netz/koppeln"), ("post", "/api/netz/entfernen"),
    ("post", "/api/ki/schluessel"), ("delete", "/api/ki/schluessel"), ("post", "/api/fernbedienung"),
    ("post", "/api/checkliste/oeffnen"), ("post", "/api/patchplan/oeffnen"),
])
def test_was_nur_am_macbook_geht(show, methode, pfad):
    client, _token, _ = _angemeldet(show)
    antwort = getattr(client, methode)("/station" + pfad)
    assert antwort.status_code == 403 and "MacBook" in antwort.json()["fehler"]
    assert show.fernbedienung.kopplung.fenster()["offen"] is False       # nichts wurde ausgeführt


def test_sperrliste_trifft_nur_ganze_pfade():
    assert nur_am_mac("/api/netz") and nur_am_mac("/api/netz/koppeln") and not nur_am_mac("/api/netzwerk")
    assert not nur_am_mac("/api/ki") and nur_am_mac("/api/ki/schluessel")
    assert all(p.startswith("/api/") for p in NUR_AM_MAC)


def test_ipad_darf_andere_plaetze_nicht(show):
    _angemeldet(show, "ipad")                                            # das iPad-Pult darf (Reiter Feld)
    for rolle in ("ton", "monitor", "funk"):
        gekoppelt = _koppeln(show, rolle, name=f"Handy {rolle}")
        assert gekoppelt["ziel"] == "/platz/"
        client = TestClient(show.fernbedienung.app)
        assert client.post("/station/anmelden", json={"token": gekoppelt["token"]}).status_code == 403
        client.cookies.set("station", gekoppelt["token"], path="/station")   # auch nicht mit selbst gebautem Cookie
        assert client.get("/station/api/pult").status_code == 401


def test_am_macbook_entfernt_ist_sofort_draussen(show):
    client, _token, _ = _angemeldet(show)
    assert client.get("/station/api/pult").status_code == 200
    show.fernbedienung.kopplung.alle_entfernen()
    assert client.get("/station/api/pult").status_code == 401
    assert "Station koppeln" in client.get("/station/").text


def test_jeder_bildschirm_hat_sein_eigenes_feld(show):
    client, _token, _ = _angemeldet(show)
    feld = {"fenster": [{"id": "a", "typ": "pool_gruppen", "x": 0, "y": 0, "w": 6, "h": 4, "einst": {}}]}
    antwort = client.post("/station/api/ansicht?bildschirm=ipad", json=feld)
    assert antwort.status_code == 200, antwort.text
    assert client.get("/station/api/ansicht?bildschirm=ipad").json()["ansicht"]["fenster"][0]["typ"] == "pool_gruppen"
    assert client.get("/station/api/ansicht?bildschirm=station").json()["ansicht"] is None
    assert show.pult.ansicht is None                                     # das Feld am MacBook bleibt, wie es war
    assert client.get("/station/api/ansicht?bildschirm=../x").status_code == 400
    for nummer in range(8):
        client.post(f"/station/api/ansicht?bildschirm=extra_{'abcdefgh'[nummer]}", json=feld)
    assert client.post("/station/api/ansicht?bildschirm=noch_einer", json=feld).status_code == 400
    # Nach einem Neustart noch da
    neu = Show(show.pfade)
    assert neu.pult.ansicht_von("ipad")["fenster"][0]["typ"] == "pool_gruppen" and neu.pult.ansicht_von("mac") is None


def test_rahmen_nur_von_derselben_seite(show):
    client, _token, _ = _angemeldet(show)
    assert client.get("/station/").headers["x-frame-options"] == "SAMEORIGIN"
    assert client.get("/pult/").headers["x-frame-options"] == "SAMEORIGIN"


def test_link_zum_koppeln_fuer_den_zweiten_laptop(show):
    fern = show.fernbedienung
    fern._name = "macbook"
    fern.server = object()                 # „an“, ohne wirklich einen Port zu öffnen
    fern.port = 8798
    try:
        links = fern.ipad_links("123456", "station")
    finally:
        fern.server = None
    assert links and all(l["link"].endswith(":8798/station/?pin=123456") for l in links)
    assert fern.ipad_zustand()["rollen"]["station"] == "Zweiter Laptop"
