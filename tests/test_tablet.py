"""iPad-Pult übers WLAN: Koppeln (bleibt nach Neustart), Live-Verbindung, erlaubte Befehle, Sicherheit."""
import time

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from lichtsteuerung import aktionen, daten, tablet
from lichtsteuerung.kopplung import Kopplung, fingerabdruck
from lichtsteuerung.show import Show

WILD = {"name": "Wild", "cues": [{"name": "Wild", "zeit_s": 0, "werte": [{"gruppe": "Spots", "helligkeit": 1}]}]}


@pytest.fixture
def show(tmp_path):
    daten.einrichten(tmp_path / "d")
    s = Show(daten.Pfade(tmp_path / "d", daten.PROJEKT / "catalog"))
    s.pult.sequenz_speichern(WILD)
    return s


# --- Kopplung ---------------------------------------------------------------------------------------

def test_koppeln_nur_mit_offenem_fenster_und_richtiger_pin(tmp_path):
    k = Kopplung(tmp_path / "netz_geraete.json")
    with pytest.raises(PermissionError, match="Kopplungsfenster"):
        k.koppeln("123456", "iPad", "1.2.3.4")
    pin = k.fenster_oeffnen()["pin"]
    with pytest.raises(PermissionError, match="Falsche PIN"):
        k.koppeln("000000" if pin != "000000" else "111111", "iPad", "1.2.3.4")
    token = k.koppeln(pin, "iPad Technik", "1.2.3.4")
    assert k.pruefen(token)["name"] == "iPad Technik" and k.pruefen("geraten") is None
    datei = (tmp_path / "netz_geraete.json").read_text()
    assert token not in datei and fingerabdruck(token) in datei          # nur der Fingerabdruck liegt auf der Platte
    assert not k.fenster()["offen"]                                      # ein Fenster koppelt genau ein Gerät
    neu = Kopplung(tmp_path / "netz_geraete.json")                       # nach einem Neustart
    assert neu.pruefen(token) is not None and neu.hat_ipad()
    neu.entfernen(0)
    assert neu.pruefen(token) is None


def test_zu_viele_falsche_pins_sperren(tmp_path):
    k = Kopplung(tmp_path / "netz_geraete.json")
    pin = k.fenster_oeffnen()["pin"]
    falsch = "999999" if pin != "999999" else "888888"
    for _ in range(5):
        with pytest.raises(PermissionError):
            k.koppeln(falsch, "x", "5.5.5.5")
    with pytest.raises(PermissionError, match="warten"):
        k.koppeln(pin, "x", "5.5.5.5")                                   # auch die richtige PIN muss warten
    assert k.koppeln(pin, "anderes iPad", "6.6.6.6")                       # andere Geräte nicht


def test_gleiches_geraet_ersetzt_alten_eintrag(tmp_path, caplog):
    """3.12.: Vier gleiche „iPad Licht“-Einträge – am Abend wurde der falsche entfernt. Jetzt ersetzt eine neue
    Kopplung desselben Geräts (gleicher Name, gleiche Adresse) den alten Eintrag; ein anderes iPad heißt „… 2“."""
    k = Kopplung(tmp_path / "netz_geraete.json")
    alt = k.koppeln(k.fenster_oeffnen()["pin"], "iPad Licht", "10.0.0.5", art="safari")
    neu = k.koppeln(k.fenster_oeffnen()["pin"], "iPad Licht", "10.0.0.5", art="symbol")
    assert [g["name"] for g in k.liste()] == ["iPad Licht"] and k.liste()[0]["art"] == "Symbol"
    assert k.pruefen(alt) is None and k.pruefen(neu) is not None
    k.koppeln(k.fenster_oeffnen()["pin"], "iPad Licht", "10.0.0.9", art="symbol")
    assert [g["name"] for g in k.liste()] == ["iPad Licht", "iPad Licht 2"]
    assert k.liste()[1]["ip"] == "10.0.0.9"
    with caplog.at_level("WARNING"):
        k.entfernen(1)
    assert "„iPad Licht 2“ (10.0.0.9) am MacBook entfernt" in caplog.text
    with caplog.at_level("WARNING"):
        k.alle_entfernen()
    assert "alle 1 Geräte" in caplog.text


def test_netz_server_startet_auch_ohne_ipad_wenn_er_zuletzt_lief(show, monkeypatch):
    """3.12.: Alle iPads entfernt → beim nächsten Start lief der Netz-Server nicht → das neue iPad kam nicht rein."""
    fern = show.fernbedienung
    gestartet = []
    monkeypatch.setattr(fern, "einschalten", lambda *a, **k: gestartet.append(1))
    fern.automatisch_starten()
    assert gestartet == []                                   # nie benutzt: bleibt aus
    fern._einstellung_setzen(war_an=True)
    fern.automatisch_starten()
    assert gestartet == [1]
    fern.beim_start_setzen(False)                            # „beim Start einschalten“ aus: bleibt aus
    assert fern.war_an() is True
    fern.automatisch_starten()
    assert gestartet == [1]
    fern.beim_start_setzen(True)
    fern.ausschalten()                                       # Beenden der App: Merker bleibt
    assert fern.war_an() is True
    fern.ausschalten(merken=True)                            # von Hand aus: nächstes Mal nicht von selbst
    assert fern.war_an() is False


# --- Seite und Dateien -------------------------------------------------------------------------------

def test_seite_dateien_und_kein_ausbruch(show):
    client = TestClient(show.fernbedienung.app)
    seite = client.get("/pult/")
    assert seite.status_code == 200 and "{{VERSION}}" not in seite.text
    assert client.get("/pult/static/app.js").status_code == 200
    assert client.get("/gemeinsam/dip.js").status_code == 200
    assert client.get("/pult/static/../../lichtsteuerung/ki.py").status_code == 404
    assert client.get("/pult/static/%2e%2e/%2e%2e/lokal.json").status_code == 404
    assert client.get("/pult/manifest.webmanifest").json()["display"] == "standalone"
    # 3D am iPad: three.js und die Bühne vom Mac, nichts darüber hinaus
    assert client.get("/pult/vendor/three.module.min.js").headers["content-type"].startswith("text/javascript")
    assert client.get("/pult/vendor/postprocessing/UnrealBloomPass.js").status_code == 200
    assert "class Buehne3D" in client.get("/pult/3d/buehne3d.js").text
    assert client.get("/pult/vendor/../js/api.js").status_code == 404
    assert client.get("/pult/vendor/%2e%2e/%2e%2e/lokal.json").status_code == 404
    assert '"three": "/pult/vendor/three.module.min.js"' in seite.text


# --- Live-Verbindung ---------------------------------------------------------------------------------

def _koppeln(show):
    pin = show.fernbedienung.kopplung.fenster_oeffnen()["pin"]
    return TestClient(show.fernbedienung.app).post("/pult/koppeln", json={"pin": pin, "name": "Test-iPad"}).json()["token"]


def _bis(ws, bedingung, hoechstens=300):
    for _ in range(hoechstens):
        nachricht = ws.receive_json()
        if bedingung(nachricht):
            return nachricht
    raise AssertionError("Nachricht kam nicht")


def _befehl(ws, seq, was, **felder):
    ws.send_json({"typ": "befehl", "seq": seq, "was": was, **felder})
    return _bis(ws, lambda n: n.get("typ") == "antwort" and n.get("seq") == seq)


def test_falscher_schluessel_und_fremde_seite_kommen_nicht_rein(show):
    _koppeln(show)
    client = TestClient(show.fernbedienung.app)
    with client.websocket_connect("/pult/ws") as ws:
        ws.send_json({"typ": "hallo", "token": "geraten"})
        with pytest.raises(WebSocketDisconnect) as fehler:
            ws.receive_json()
        assert fehler.value.code == 4401
    with client.websocket_connect("/pult/ws", headers={"origin": "http://boese.example"}) as ws:
        with pytest.raises(WebSocketDisconnect) as fehler:
            ws.receive_json()
        assert fehler.value.code == 4403


def test_ablehnung_steht_im_logbuch(show, caplog):
    client = TestClient(show.fernbedienung.app)
    with caplog.at_level("WARNING"):
        with client.websocket_connect("/pult/ws") as ws:
            ws.send_json({"typ": "hallo", "token": "entfernt"})
            with pytest.raises(WebSocketDisconnect):
                ws.receive_json()
    assert "abgelehnt (nicht oder nicht mehr gekoppelt)" in caplog.text


def test_am_mac_entferntes_ipad_wird_sofort_getrennt(show):
    """Vorher blieb ein entferntes iPad verbunden, bis es zufällig neu verband – und war dann plötzlich weg."""
    token = _koppeln(show)
    client = TestClient(show.fernbedienung.app)
    with client.websocket_connect("/pult/ws") as ws:
        ws.send_json({"typ": "hallo", "token": token})
        _bis(ws, lambda n: n.get("typ") == "zustand")
        liste = show.fernbedienung.ipad_zustand()["geraete"]
        assert liste[0]["verbunden"] is True and liste[0]["ip"] and "hash" not in liste[0]
        show.fernbedienung.kopplung.entfernen(0)
        with pytest.raises(WebSocketDisconnect) as fehler:
            for _ in range(500):
                ws.receive_json()
        assert fehler.value.code == 4401
    assert show.fernbedienung.ipad_zustand()["geraete"] == []


def test_stand_fader_tasten_und_verbotenes(show):
    token = _koppeln(show)
    client = TestClient(show.fernbedienung.app)
    with client.websocket_connect("/pult/ws") as ws:
        ws.send_json({"typ": "hallo", "token": token, "protokoll": 1})
        fest = _bis(ws, lambda n: n.get("typ") == "fest")
        assert fest["geraete"] and "einstellen" in fest["geraete"][0] and fest["pro_seite"] == 10
        voll = _bis(ws, lambda n: n.get("typ") == "zustand" and n.get("voll"))
        assert {"exec", "master", "ov", "prog", "musik", "show", "chat", "dmx"} <= set(voll)
        assert len(voll["exec"]) == 40
        assert _befehl(ws, 1, "zuweisen", nr=2, sequenz="Wild")["ok"]
        assert _befehl(ws, 2, "fader", nr=2, wert=0.5)["ok"]
        assert show.pult.executor(2).fader == 0.5
        assert _befehl(ws, 3, "taste", nr=2, taste="toggle")["ok"]
        assert show.pult.executor(2).index == 0
        neu = _bis(ws, lambda n: n.get("typ") == "zustand" and "2" in n.get("exec", {}))
        assert neu["exec"]["2"]["laeuft"] is True
        verboten = _befehl(ws, 4, "beenden")
        assert verboten["ok"] is False and "darf das iPad nicht" in verboten["fehler"]
        assert _befehl(ws, 5, "override", taste="blackout", an=True)["ok"]
        assert _befehl(ws, 6, "override", taste="blackout", an=True)["ok"]        # doppelt: bleibt an
        assert show.overrides.blackout is True
        falsch = _befehl(ws, 7, "fader", nr=2, wert="viel")
        assert falsch["ok"] is False
        ws.send_json({"typ": "ping", "t": 123})
        assert _bis(ws, lambda n: n.get("typ") == "pong")["t"] == 123


def test_programmer_werte_kommen_sofort_am_ipad_an(show):
    """Der Programmer ändert seine Werte an Ort und Stelle. Das iPad muss das sofort sehen, nicht erst beim
    vollen Stand nach 5 s (Fehler bis 3.0: Vergleich mit demselben Objekt)."""
    token = _koppeln(show)
    client = TestClient(show.fernbedienung.app)
    geraet = show.patch.geraete[0]["id"]
    with client.websocket_connect("/pult/ws") as ws:
        ws.send_json({"typ": "hallo", "token": token, "protokoll": 1})
        _bis(ws, lambda n: n.get("typ") == "zustand" and n.get("voll"))
        for wert in (0.3, 0.6):
            with show.sperre:
                show.pult.programmer.setzen([geraet], {"helligkeit": wert})
            beginn = time.monotonic()
            neu = _bis(ws, lambda n: n.get("typ") == "zustand"
                       and (n.get("prog") or {}).get("werte", {}).get(geraet, {}).get("helligkeit") == wert)
            assert not neu["voll"] and time.monotonic() - beginn < 2.0


def test_flash_wird_beim_abbruch_losgelassen(show):
    token = _koppeln(show)
    show.pult.zuweisen(5, "sequenz", "Wild")
    client = TestClient(show.fernbedienung.app)
    with client.websocket_connect("/pult/ws") as ws:
        ws.send_json({"typ": "hallo", "token": token})
        _bis(ws, lambda n: n.get("typ") == "fest")
        assert _befehl(ws, 1, "taste", nr=5, taste="flash", an=True)["ok"]
        assert show.pult.executor(5).flash_seit is not None
        assert _befehl(ws, 2, "halten", art=next(iter(show.pult.halten)), an=True)["ok"]
    ende = time.monotonic() + 3
    while time.monotonic() < ende and show.pult.executor(5).flash_seit is not None:
        time.sleep(0.05)
    assert show.pult.executor(5).flash_seit is None                         # iPad weg: Flash los
    assert not any(seit is not None for seit in show.pult.halten.values())   # Halten auch


def test_flash_los_auch_wenn_die_verbindung_abgebrochen_wird(show, monkeypatch):
    """Beim Abbruch (Server fährt runter, Test-Abbau) startet der Hilfs-Faden fürs Loslassen vielleicht nie –
    so wackelte der Test oben auf Windows. Der Flash muss trotzdem los."""
    import asyncio
    from lichtsteuerung import aktionen
    echt = asyncio.to_thread

    async def spaet(funktion, *args):
        if funktion is aktionen.loslassen:
            await asyncio.sleep(5)                        # Hilfs-Faden kommt nicht rechtzeitig dran
        return await echt(funktion, *args)

    monkeypatch.setattr(asyncio, "to_thread", spaet)
    token = _koppeln(show)
    show.pult.zuweisen(5, "sequenz", "Wild")
    client = TestClient(show.fernbedienung.app)
    with client.websocket_connect("/pult/ws") as ws:
        ws.send_json({"typ": "hallo", "token": token})
        _bis(ws, lambda n: n.get("typ") == "fest")
        assert _befehl(ws, 1, "taste", nr=5, taste="flash", an=True)["ok"]
    assert show.pult.executor(5).flash_seit is None


def test_chat_vorschlag_auf_fader_und_sofort_drueckbar(show):
    """Ohne Claude-Schlüssel antwortet der einfache Satz-Leser: Szene bauen, auf Fader legen, drücken."""
    token = _koppeln(show)
    client = TestClient(show.fernbedienung.app)
    with client.websocket_connect("/pult/ws") as ws:
        ws.send_json({"typ": "hallo", "token": token})
        _bis(ws, lambda n: n.get("typ") == "fest")
        assert _befehl(ws, 1, "chat", text="Moving Heads drehen sich wild und wechseln die ganze Zeit die Farbe")["ok"]
        zustand = _bis(ws, lambda n: n.get("typ") == "zustand" and (n.get("chat") or {}).get("entwurf"))
        assert zustand["chat"]["entwurf"]["cues"]
        antwort = _befehl(ws, 2, "chat_uebernehmen", fader=7)
        assert antwort["ok"], antwort
        executor = show.pult.executor(7)
        assert executor.sequenz is not None and executor.fader == 1.0
        assert _befehl(ws, 3, "taste", nr=7, taste="toggle")["ok"]
        assert show.pult.executor(7).index == 0


def test_desktop_routen_fuer_koppeln(show):
    from lichtsteuerung.server import erstelle_app
    show.fernbedienung.host = "127.0.0.1"                     # Tests: nie fürs ganze WLAN öffnen
    with TestClient(erstelle_app(show)) as client:
        zustand = client.post("/api/netz/koppeln").json()
        try:
            assert zustand["an"] and zustand["fenster"]["offen"] and len(zustand["fenster"]["pin"]) == 6
            assert zustand["links"] and "/pult/?pin=" in zustand["links"][0]["link"] and zustand["qr"].startswith("<")
            assert client.post("/api/netz/beim_start", json={"an": False}).json()["beim_start"] is False
        finally:
            client.post("/api/netz/aus")


def test_port_bleibt_nach_schnellem_neustart_gleich(show):
    """Das iPad-Symbol merkt sich den Port. Nach einem Neustart (alte Verbindungen noch in TIME_WAIT) muss
    derselbe Port wieder gehen, sonst zeigt das Symbol ins Leere."""
    import json
    import socket
    from websockets.sync.client import connect
    from lichtsteuerung import fernbedienung
    fern = show.fernbedienung
    port = fernbedienung._freier_port("127.0.0.1", 8799)
    fern.einschalten(host="127.0.0.1", port=port)
    try:
        for _ in range(3):                         # ein paar Verbindungen, die beim Ausschalten offen sind
            with connect(f"ws://127.0.0.1:{port}/pult/ws") as ws:
                ws.send(json.dumps({"typ": "hallo", "token": "x"}))
                try:
                    ws.recv(timeout=2)
                except Exception:
                    pass
    finally:
        fern.ausschalten()
    assert fernbedienung._freier_port("127.0.0.1", port) == port


def test_dateien_hinter_symlinks_wie_in_der_mac_app(tmp_path):
    """In der Mac-App sind die Dateien Symlinks nach Contents/Resources. Sie müssen trotzdem ausgeliefert werden,
    aber ../ und absolute Pfade nie."""
    from lichtsteuerung.fernbedienung import _datei_aus
    echt = tmp_path / "Resources" / "tablet"
    echt.mkdir(parents=True)
    (echt / "app.js").write_text("x")
    ordner = tmp_path / "Frameworks" / "tablet"
    ordner.mkdir(parents=True)
    (ordner / "app.js").symlink_to(echt / "app.js")
    assert _datei_aus(ordner, "app.js").read_text() == "x"
    for boese in ("../Resources/tablet/app.js", "/etc/passwd", "..\\\\x", "a/../../b", ""):
        with pytest.raises(FileNotFoundError):
            _datei_aus(ordner, boese)


def test_adressen_auch_bei_haengender_namensaufloesung_schnell(monkeypatch):
    """Auf den Mac-Bau-Rechnern (und im Saal ohne DNS) hängt die Suche über den Rechnernamen sekundenlang.
    Die Seite fürs iPad und „Netz an“ dürfen darauf nicht warten (Selbsttest 2.5.0 lief deshalb in die Zeitgrenze)."""
    import socket
    import time
    from lichtsteuerung import fernbedienung
    echt = socket.getaddrinfo

    def haengt(host, *argumente, **schluessel):
        if host == socket.gethostname():
            time.sleep(3.0)
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.50.7", 0))]
        return echt(host, *argumente, **schluessel)

    monkeypatch.setattr(socket, "getaddrinfo", haengt)
    monkeypatch.setitem(fernbedienung._namen, "zeit", None)
    monkeypatch.setitem(fernbedienung._namen, "liste", [])
    monkeypatch.setitem(fernbedienung._namen, "faden", None)
    start = time.monotonic()
    for _ in range(5):
        fernbedienung.lan_adressen()
    assert time.monotonic() - start < 1.0
    fernbedienung._namen["faden"].join(5.0)          # kommt die Antwort später, ist sie beim nächsten Mal da
    assert "192.168.50.7" in fernbedienung.lan_adressen()


# --- Halbtote WLAN-Verbindung ------------------------------------------------------------------------

class _HaengendesWs:
    """Wie ein iPad, dessen WLAN halb weg ist: Die Verbindung ist offen, aber nichts geht mehr durch."""

    def __init__(self, haengt: bool):
        self.haengt = haengt
        self.texte = []

    async def send_text(self, text):
        import asyncio
        if self.haengt:
            await asyncio.sleep(3600)
        self.texte.append(text)

    async def send_json(self, nachricht):
        import json
        await self.send_text(json.dumps(nachricht))

    async def receive_json(self):
        import asyncio
        await asyncio.sleep(3600)


def test_haengendes_ipad_haelt_die_anderen_nicht_auf(show, monkeypatch):
    """Früher wartete der Takt ewig auf ein hängendes iPad – alle anderen bekamen nichts mehr."""
    import asyncio
    import json
    from lichtsteuerung import aktionen, tablet
    monkeypatch.setattr(tablet, "VOLL_ALLE_S", 0.1)            # damit laufend etwas an jedes iPad geht

    async def ablauf():
        hub = tablet.Hub(show, show.fernbedienung.kopplung)
        tot = tablet.Verbindung(_HaengendesWs(True), aktionen.Sitzung(show, "hängt"))
        gut = tablet.Verbindung(_HaengendesWs(False), aktionen.Sitzung(show, "gut"))
        hub.verbindungen.update([tot, gut])
        takt = asyncio.ensure_future(hub._takten())
        await asyncio.sleep(2.0)
        hub.verbindungen.clear()
        takt.cancel()
        return tot, gut

    tot, gut = asyncio.run(ablauf())
    assert tot.tot                                             # als tot erkannt …
    volle = [t for t in gut.ws.texte if json.loads(t).get("voll")]
    assert len(volle) >= 8, len(volle)                         # … und das andere iPad bekam weiter seinen Stand


def test_haengende_verbindung_wird_beendet(show, monkeypatch):
    import asyncio
    from lichtsteuerung import aktionen, tablet
    monkeypatch.setattr(tablet, "STILL_S", 0.2)

    async def ablauf():
        hub = tablet.Hub(show, show.fernbedienung.kopplung)
        v = tablet.Verbindung(_HaengendesWs(True), aktionen.Sitzung(show, "hängt"))
        beginn = time.monotonic()
        try:
            await asyncio.wait_for(v.senden({"typ": "pong"}), 3.0)   # früher: wartete ewig
        except (ConnectionError, asyncio.TimeoutError):
            pass
        gedauert = time.monotonic() - beginn
        await asyncio.wait_for(hub._empfangen(v), 2.0)          # endet von selbst (früher: nie)
        return v, gedauert

    v, gedauert = asyncio.run(ablauf())
    assert v.tot and gedauert < 1.0


def test_ipad_name_und_zeit_nach_store(show):
    from lichtsteuerung import aktionen
    show.pult.programmer.setzen([show.patch.geraete[0]["id"]], {"helligkeit": 1.0})
    e = aktionen.speichern(show, {"nr": 3}, None)
    aktionen.cue_aendern(show, {"sequenz": e["sequenz"], "nr": e["nr"], "felder": {"name": "Intro", "zeit_s": 4, "farbe": "x"}}, None)
    cue = show.pult.sequenzen.lesen(e["sequenz"])["cues"][0]
    assert (cue["name"], cue["zeit_s"]) == ("Intro", 4.0)
    with pytest.raises(ValueError, match="gibt es nicht mehr"):
        aktionen.cue_aendern(show, {"sequenz": e["sequenz"], "nr": 9, "felder": {"name": "x"}}, None)
    with pytest.raises(ValueError, match="Nichts"):
        aktionen.cue_aendern(show, {"sequenz": e["sequenz"], "nr": 1, "felder": {"farbe": "rot"}}, None)


def test_ipad_kennt_die_gemeinsame_seite_und_blaettert_mit(show):
    """Gemeinsame Seite: Blättert jemand am Mac (oder per MIDI), sieht das iPad es; blättert das iPad, gilt es für alle."""
    with show.sperre:
        show.pult.seite_setzen(3)
        show.pult.seite_benennen(3, "Rede")
        master = tablet.stand(show, False)["master"]
    assert master["seite"] == 3 and master["seiten_namen"][2] == "Rede"
    aktionen.ausfuehren(show, "seite", {"seite": 2}, aktionen.Sitzung(show))
    assert show.pult.seite == 2


def test_ipad_pause_fuer_den_gewaehlten_fader(show):
    with show.sperre:
        show.pult.zuweisen(3, "sequenz", "Wild")
        show.pult.haupt = 2
        show.pult.go(3, time.monotonic())
    aktionen.ausfuehren(show, "haupt_pause", {}, aktionen.Sitzung(show))
    assert show.pult.executor(3).pause_seit is not None
    aktionen.ausfuehren(show, "haupt_pause", {}, aktionen.Sitzung(show))
    assert show.pult.executor(3).pause_seit is None


def test_ipad_go_auf_die_eins_fuer_alle(show):
    aktionen.ausfuehren(show, "go_auf_eins_alle", {"an": True}, aktionen.Sitzung(show))
    assert show.pult.einstellungen["go_auf_eins"] is True
    with show.sperre:
        assert tablet.stand(show, False)["master"]["go_auf_eins"] is True
    aktionen.ausfuehren(show, "go_auf_eins_alle", {"an": False}, aktionen.Sitzung(show))
    assert show.pult.einstellungen["go_auf_eins"] is False
