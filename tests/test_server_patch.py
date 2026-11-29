"""Katalog und Patch über den Webserver."""
import pytest
from fastapi.testclient import TestClient

from lichtsteuerung.server import erstelle_app
from lichtsteuerung.show import Show


@pytest.fixture
def client(pfade):
    return TestClient(erstelle_app(Show(pfade)))


def test_patchen_mit_ort(client):
    antwort = client.post("/api/patch", json={"typ": "test/par", "modus": "6", "anzahl": 2,
                                              "name": "PAR 1-2", "ort": "traverse"}).json()
    assert [g["adresse"] for g in antwort["geraete"]] == [1, 7]
    assert antwort["geraete"][0]["ort"]["montage"] == "haengend"


def test_fehler_kommt_als_lesbare_meldung(client):
    antwort = client.post("/api/patch", json={"typ": "test/par", "modus": "6", "name": "A", "start": 600})
    assert antwort.status_code == 400
    assert "512" in antwort.json()["fehler"]


def test_ueberschneidung_wird_rot(client):
    client.post("/api/patch", json={"typ": "test/par", "modus": "6", "name": "A", "start": 1})
    antwort = client.post("/api/patch", json={"typ": "test/par", "modus": "6", "name": "B", "start": 3}).json()
    assert all(g["problem"] for g in antwort["geraete"])


def test_fremde_webseite_wird_abgewiesen(client):
    antwort = client.post("/api/patch", headers={"Origin": "http://boese.example"},
                          json={"typ": "test/par", "modus": "6", "name": "A"})
    assert antwort.status_code == 403


def test_ort_wechseln_haengt_geraete_an_die_traverse(client):
    client.post("/api/patch", json={"typ": "test/kopf", "modus": "7", "anzahl": 2, "name": "K 1-2", "ort": "stativ"})
    client.patch("/api/patch/k-1", json={"ort": "traverse"})
    antwort = client.patch("/api/patch/k-2", json={"ort": "traverse"}).json()
    orte = [g["ort"] for g in antwort["geraete"]]
    assert all(o["ort"] == "traverse" and o["montage"] == "haengend" and o["z"] == 3.9 for o in orte)
    assert orte[0]["x"] < orte[1]["x"]


def test_gespeichertes_aktives_profil_gilt_sofort(tmp_path):
    """Früher galt live die alte Fassung weiter, nach einem Neustart plötzlich die neue."""
    from lichtsteuerung import daten
    daten.einrichten(tmp_path / "d")
    show = Show(daten.Pfade(tmp_path / "d", daten.PROJEKT / "catalog"))
    client = TestClient(erstelle_app(show))
    aktiv = client.get("/api/profile").json()["aktiv"]
    profil = client.get(f"/api/profile/{aktiv}").json()
    alt = profil["max_helligkeit"]
    neu = 0.5 if alt != 0.5 else 0.6
    antwort = client.post("/api/profile", json={**profil, "max_helligkeit": neu}).json()
    assert antwort["neu_geladen"] is True and show.profil["max_helligkeit"] == neu
    # Ein anderes Profil speichern ändert das aktive nicht
    anderes = {**profil, "name": "Nur gespeichert", "max_helligkeit": 0.2}
    assert client.post("/api/profile", json=anderes).json()["neu_geladen"] is False
    assert show.profil["name"] == aktiv and show.profil["max_helligkeit"] == neu
