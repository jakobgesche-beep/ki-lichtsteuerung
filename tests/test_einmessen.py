"""Positionen einmessen (Pan-/Tilt-Versatz aus 2-3 angefahrenen Punkten) und Follow-Spot."""
import math
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from lichtsteuerung import daten
from lichtsteuerung.einmessen import versatz_berechnen
from lichtsteuerung.pantilt import Montage, richtung, winkel_fuer_ziel
from lichtsteuerung.server import erstelle_app
from lichtsteuerung.show import Show

ZIELE = [(0.0, 2.0, 2.4), (-2.5, 1.0, 2.4), (1.5, 3.0, 2.4)]


def gemessen(echt: Montage):
    """So stünde der Kopf, wenn jemand ihn genau auf die Ziele geschoben hat."""
    return [(ziel, *winkel_fuer_ziel(echt, ziel, 540, 270)) for ziel in ZIELE]


def test_versatz_und_umkehren_aus_drei_punkten():
    echt = Montage(x=-0.6, y=2.0, z=3.9, haengend=True, drehung_grad=180, pan_versatz_grad=7.0,
                   tilt_versatz_grad=-4.0, pan_umkehren=True)
    geschaetzt = Montage(x=-0.6, y=2.0, z=3.9, haengend=True, drehung_grad=180)
    ergebnis = versatz_berechnen(geschaetzt, gemessen(echt))
    assert ergebnis["pan_umkehren"] is True and ergebnis["tilt_umkehren"] is False
    assert ergebnis["pan_versatz_grad"] == pytest.approx(7.0, abs=0.1)
    assert ergebnis["tilt_versatz_grad"] == pytest.approx(-4.0, abs=0.1)
    assert ergebnis["abweichung_grad"] < 0.1
    # Mit dem Ergebnis trifft die Rechnung alle Punkte
    neu = Montage(x=-0.6, y=2.0, z=3.9, haengend=True, drehung_grad=180, **{k: v for k, v in ergebnis.items() if k != "abweichung_grad"})
    for ziel, pan, tilt in gemessen(echt):
        p, t = winkel_fuer_ziel(neu, ziel, 540, 270, (pan, tilt))
        assert abs(p - pan) < 0.2 and abs(t - tilt) < 0.2


def test_ein_punkt_reicht_fuer_den_versatz():
    echt = Montage(x=0.6, y=2.0, z=3.9, haengend=True, drehung_grad=180, pan_versatz_grad=-12.0, tilt_versatz_grad=3.0)
    ergebnis = versatz_berechnen(Montage(x=0.6, y=2.0, z=3.9, haengend=True, drehung_grad=180), gemessen(echt)[:1])
    assert ergebnis["pan_versatz_grad"] == pytest.approx(-12.0, abs=0.1) and ergebnis["tilt_versatz_grad"] == pytest.approx(3.0, abs=0.1)
    with pytest.raises(ValueError):
        versatz_berechnen(Montage(0, 0, 0), [])


@pytest.fixture
def show(tmp_path):
    daten.einrichten(tmp_path / "d")
    s = Show(daten.Pfade(tmp_path / "d", daten.PROJEKT / "catalog"))
    s.automatik_an = False
    return s


def test_einmessen_in_der_show(show):
    kopf = show.follow_spot.moegliche()[0]
    e = show.einmessen
    with pytest.raises(ValueError):
        e.merken()
    e.starten(kopf["id"])
    e.hinfahren("Mitte")
    pan_gerechnet = e.pan
    e.schubsen(5, -2)
    assert e.pan == pytest.approx(pan_gerechnet + 5)
    e.merken()
    e.hinfahren("Rednerpult")
    e.schubsen(5, -2)
    e.merken()
    ergebnis = e.ausrechnen()
    assert ergebnis["abweichung_grad"] < 3.0
    e.uebernehmen()
    ort = daten.lese_json(show.pfade.stage)["geraete"][kopf["id"]]
    assert "pan_versatz_grad" in ort
    zustand = e.anwenden({})
    assert zustand[kopf["id"]].helligkeit == 1.0 and zustand[kopf["id"]].pan == e.pan
    e.beenden()
    assert e.anwenden({}) == {}


def test_follow_spot(show):
    fs = show.follow_spot
    fs.setzen(-1.0, 2.0)
    zustand = fs.anwenden({})
    koepfe = fs.geraete
    assert koepfe and all(zustand[k].helligkeit == 1.0 and zustand[k].pan is not None for k in koepfe)
    links = {k: (zustand[k].pan, zustand[k].tilt) for k in koepfe}
    fs.setzen(1.5, 2.0)
    rechts = {k: (fs.anwenden({})[k].pan, fs.anwenden({})[k].tilt) for k in koepfe}
    assert links != rechts                                        # die Köpfe folgen
    fs.setzen(0.0, -6.0)                                          # ins Publikum: bleibt an der Bühnenkante
    assert fs.punkt[1] == 0.0
    fs.aus()
    assert fs.anwenden({}) == {}


def test_ueber_den_server(show):
    with TestClient(erstelle_app(show)) as client:
        info = client.get("/api/positionen").json()
        assert "Mitte" in info["positionen"] and info["koepfe"]
        neu = dict(info["positionen"], **{"Schlagzeug": {"x": 0.5, "y": 4.0, "z": 2.4}})
        assert "Schlagzeug" in client.post("/api/positionen", json={"positionen": neu}).json()["positionen"]
        assert "Schlagzeug" in show.positionen and daten.lese_json(show.pfade.positions)["platzhalter"] is False
        assert client.post("/api/positionen", json={"positionen": {"Mond": {"x": 0, "y": 300, "z": 2}}}).status_code == 400
        kopf = info["koepfe"][0]["id"]
        assert client.post("/api/einmessen/start", json={"geraet": kopf}).json()["geraet"] == kopf
        assert client.post("/api/einmessen/hinfahren", json={"position": "Schlagzeug"}).json()["ziel"] == "Schlagzeug"
        client.post("/api/einmessen/schubsen", json={"pan": 2, "tilt": 0})
        assert len(client.post("/api/einmessen/merken").json()["punkte"]) == 1
        assert client.post("/api/einmessen/ausrechnen").json()["ergebnis"]["abweichung_grad"] == 0
        assert client.post("/api/einmessen/ende").json()["geraet"] is None
        assert client.post("/api/followspot", json={"x": 0, "y": 2}).json()["an"] is True
        assert client.post("/api/followspot/aus").json()["an"] is False
    # Auch vom Handy
    fern = show.fernbedienung
    fern.pin = "123456"
    handy = TestClient(fern.app)
    handy.headers["X-Fern"] = handy.post("/fern/anmelden", json={"pin": "123456"}).json()["token"]
    assert handy.post("/fern/followspot", json={"x": 1, "y": 1}).json()["an"] is True
    assert handy.post("/fern/followspot", json={"aus": True}).json()["an"] is False


# --- Ausrichtung (2.4.2): Kopf hängt andersherum als gedacht ------------------------------------

def test_andersherum_gehaengt_zeigt_nach_aussen_und_180_grad_drehen_heilt_es():
    """Veranstaltung am 21.11.2026: Beide Köpfe zeigten bei „Mitte“ nach außen statt aufeinander zu. Grund: Sie
    hingen um 180° anders als in stage.json. Mit „Um 180° drehen“ treffen sie wieder die Mitte."""
    import math
    from dataclasses import replace
    from lichtsteuerung.pantilt import richtung
    mitte = (0.0, 2.0, 0.8)
    for x in (-1.4, 1.4):
        echt = Montage(x=x, y=2.0, z=3.9, haengend=True, drehung_grad=0.0)       # so hängt er wirklich
        eingetragen = replace(echt, drehung_grad=180.0)                          # so stand es in stage.json
        zeigt = richtung(echt, *winkel_fuer_ziel(eingetragen, mitte, 540, 270))
        assert (zeigt[0] > 0) != (mitte[0] - x > 0)                              # nach außen: der Fehler
        gedreht = replace(eingetragen, drehung_grad=(eingetragen.drehung_grad + 180) % 360)
        zeigt = richtung(echt, *winkel_fuer_ziel(gedreht, mitte, 540, 270))
        soll = [m - p for m, p in zip(mitte, (x, 2.0, 3.9))]
        laenge = math.sqrt(sum(s * s for s in soll))
        winkel = math.degrees(math.acos(max(-1.0, min(1.0, sum(z * s / laenge for z, s in zip(zeigt, soll))))))
        assert winkel < 1.0                                                      # trifft wieder


def test_ausrichtung_ueber_den_server(show):
    kopf = show.follow_spot.moegliche()[0]
    vorher = round(show.buehne.geraet(kopf["id"]).get("drehung_grad", 0)) % 360
    with TestClient(erstelle_app(show)) as client:
        assert any(k["id"] == kopf["id"] for k in client.get("/api/positionen").json()["ausrichtung"])
        koepfe = client.post(f"/api/ausrichtung/{kopf['id']}", json={"aktion": "drehen180"}).json()["koepfe"]
        neu = next(k for k in koepfe if k["id"] == kopf["id"])["drehung_grad"]
        assert neu == (vorher + 180) % 360
        assert daten.lese_json(show.pfade.stage)["geraete"][kopf["id"]]["drehung_grad"] == neu   # gespeichert
        client.post(f"/api/ausrichtung/{kopf['id']}", json={"aktion": "drehen90"})
        assert show.buehne.geraet(kopf["id"])["drehung_grad"] == (neu + 90) % 360
        client.post(f"/api/ausrichtung/{kopf['id']}", json={"aktion": "pan_tauschen"})
        assert show.buehne.geraet(kopf["id"])["pan_umkehren"] is True
        assert client.post(f"/api/ausrichtung/{kopf['id']}", json={"aktion": "quatsch"}).status_code == 400
        assert client.post("/api/ausrichtung/gibtsnicht", json={"aktion": "drehen180"}).status_code == 400


def _trifft(echt, eingetragen, ziel, ort):
    """Wie viel Grad liegt der echte Strahl neben dem Ziel, wenn das Programm mit den eingetragenen Werten zielt?"""
    zeigt = richtung(echt, *winkel_fuer_ziel(eingetragen, ziel, 540, 270))
    soll = [z - o for z, o in zip(ziel, ort)]
    laenge = math.sqrt(sum(s * s for s in soll))
    return math.degrees(math.acos(max(-1.0, min(1.0, sum(z * s / laenge for z, s in zip(zeigt, soll))))))


def test_spiegeln_nur_im_programm_trifft_wieder():
    """Lichtprobe: Beide Köpfe sollen sich in der Mitte treffen, zeigen aber nach außen (Pan am Gerät andersherum).
    „Links/rechts falsch“ dreht nur im Programm – danach treffen sie. Auch bei seitlich gedrehtem Kopf (90°), dort
    zeigt sich derselbe Fehler als vorne/hinten verkehrt."""
    from lichtsteuerung.pantilt import gespiegelt
    mitte = (0.0, 3.0, 0.8)
    for drehung, haengend, fehler in [(180, True, "x"), (0, False, "x"), (90, True, "y"), (270, False, "y")]:
        for x in (-1.4, 1.4):
            echt = Montage(x=x, y=2.0, z=3.9 if haengend else 0.8, haengend=haengend, drehung_grad=drehung,
                           pan_umkehren=True)                                    # so läuft das Gerät wirklich
            eingetragen = replace(echt, pan_umkehren=False)                      # so steht es im Programm
            ort = (x, 2.0, echt.z)
            assert _trifft(echt, eingetragen, mitte, ort) > 10                   # daneben
            neu = replace(eingetragen, **gespiegelt({"drehung_grad": drehung}, fehler))
            assert _trifft(echt, neu, mitte, ort) < 0.5, (drehung, haengend, fehler)
    # Ganz verdreht (180°): beide Knöpfe nacheinander = um 180° drehen
    echt = Montage(x=-1.4, y=2.0, z=3.9, haengend=True, drehung_grad=0)
    eingetragen = replace(echt, drehung_grad=180)
    ort = {"drehung_grad": 180}
    ort.update(gespiegelt(ort, "x"))
    ort.update(gespiegelt(ort, "y"))
    neu = replace(eingetragen, drehung_grad=ort["drehung_grad"], pan_umkehren=ort["pan_umkehren"])
    assert _trifft(echt, neu, mitte, (-1.4, 2.0, 3.9)) < 0.5


def test_ausrichtungs_test_und_spiegeln_ueber_den_server(show):
    koepfe = show.follow_spot.moegliche()
    kopf = koepfe[0]
    vorher = dict(show.buehne.geraet(kopf["id"]))
    with TestClient(erstelle_app(show)) as client:
        antwort = client.post("/api/ausrichtung_test", json={"richtung": "links"}).json()
        assert antwort["test"] == "links" and antwort["dmx_ein"] is False
        zustand = show.follow_spot.anwenden({})
        for g in koepfe:
            ort = show.buehne.geraet(g["id"])
            m = Montage.aus_buehne(ort)
            r = richtung(m, zustand[g["id"]].pan, zustand[g["id"]].tilt)
            assert r[0] < -0.3 and r[2] < 0                                       # nach links, nach unten
        client.post("/api/ausrichtung_test", json={"richtung": "hinten"})
        zustand = show.follow_spot.anwenden({})
        for g in koepfe:
            r = richtung(Montage.aus_buehne(show.buehne.geraet(g["id"])), zustand[g["id"]].pan, zustand[g["id"]].tilt)
            assert r[1] > 0.3                                                     # weg vom Publikum
        client.post("/api/ausrichtung_test", json={"richtung": "mitte"})
        assert show.follow_spot.an and not show.follow_spot.ziele
        assert client.post("/api/ausrichtung_test", json={"richtung": "aus"}).json()["test"] is None
        assert not show.follow_spot.an
        assert client.post("/api/ausrichtung_test", json={"richtung": "quatsch"}).status_code == 400
        # Spiegeln: zweimal = wie vorher; gespeichert
        client.post(f"/api/ausrichtung/{kopf['id']}", json={"aktion": "spiegeln_x"})
        einmal = show.buehne.geraet(kopf["id"])
        assert einmal["pan_umkehren"] is not bool(vorher.get("pan_umkehren"))
        assert daten.lese_json(show.pfade.stage)["geraete"][kopf["id"]]["pan_umkehren"] == einmal["pan_umkehren"]
        client.post(f"/api/ausrichtung/{kopf['id']}", json={"aktion": "spiegeln_x"})
        zweimal = show.buehne.geraet(kopf["id"])
        assert round(zweimal["drehung_grad"]) % 360 == round(vorher.get("drehung_grad", 0)) % 360
        assert zweimal["pan_umkehren"] is bool(vorher.get("pan_umkehren"))
        client.post(f"/api/ausrichtung/{kopf['id']}", json={"aktion": "spiegeln_y"})
        assert show.buehne.geraet(kopf["id"])["drehung_grad"] == (180 - vorher.get("drehung_grad", 0)) % 360
