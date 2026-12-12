"""Umstellung auf 4.0: Sicherung vor dem Laden, Positionen und Farben werden Presets, alte Daten laufen weiter."""
import json
import zipfile

from lichtsteuerung import daten, sicherung, umstellung
from lichtsteuerung.pult import pruefe_sequenz
from lichtsteuerung.show import Show


ALTE_SEQUENZEN = {
    "intro.json": {"name": "Intro", "cues": [
        {"name": "Blau", "zeit_s": 2, "werte": [{"gruppe": "Spots", "helligkeit": 0.8, "farbe": "blau", "position": "Mitte"}],
         "effekte": [{"art": "kreis", "ziel": {"gruppe": "Spots"}, "tempo": "musik", "beats": 8}]},
        {"name": "Rot", "zeit_s": 1, "werte": [{"gruppe": "Spots", "helligkeit": 1.0, "farbe": "rot"}], "effekte": []}]},
    "refrain.json": {"name": "Refrain", "cues": [
        {"nr": 1, "name": "Publikum", "zeit_s": 0.5, "werte": [{"gruppe": "Spots", "helligkeit": 1.0, "farbe": "pink"}],
         "effekte": [{"art": "publikum", "ziel": {"gruppe": "Spots"}, "tempo": "musik", "beats": 8, "groesse": 0.6},
                     {"art": "farbwechsel", "ziel": {"gruppe": "Spots"}, "tempo": "musik", "beats": 2,
                      "farben": ["rot", "blau"]}]}]},
}


def alte_daten(tmp_path, mit_farb_preset=False):
    """Ein Datenordner wie aus 3.4: Presets ohne Nummer, Executor-Belegung teils nur als Name, keine pools.json."""
    wurzel = tmp_path / "d"
    daten.einrichten(wurzel)
    presets = [{"name": "Band hell", "art": "dimmer", "werte": {"spot-1": {"helligkeit": 0.8}}}]
    if mit_farb_preset:
        presets.append({"name": "Mein Blau", "art": "farbe", "werte": {"spot-1": {"farbe": "#1030ff"}}})
    (wurzel / "cues" / "presets.json").write_text(json.dumps({"presets": presets}), encoding="utf-8")
    for datei, sequenz in ALTE_SEQUENZEN.items():
        (wurzel / "cues" / "sequenzen" / datei).write_text(json.dumps(sequenz), encoding="utf-8")
    belegung = {"executoren": ["Intro", {"art": "sequenz", "sequenz": "Refrain"}]}   # Intro: altes Format, nur der Name
    (wurzel / "cues" / "executoren.json").write_text(json.dumps(belegung), encoding="utf-8")
    (wurzel / "cues" / "pools.json").unlink(missing_ok=True)
    return wurzel


def laden(wurzel):
    show = Show(daten.Pfade(wurzel, daten.PROJEKT / "catalog"))
    show.automatik_an = False
    return show


def test_sicherung_vor_dem_laden_enthaelt_den_alten_stand(tmp_path):
    wurzel = alte_daten(tmp_path)
    vorher = (wurzel / "cues" / "presets.json").read_text(encoding="utf-8")
    zip_pfad = sicherung.vor_umstellung_sichern(wurzel, "4.0")
    assert zip_pfad is not None and zip_pfad.name.startswith("vor-version-4.0-")
    show = laden(wurzel)
    umstellung.umstellen(show)
    with zipfile.ZipFile(zip_pfad) as archiv:
        namen = archiv.namelist()
        eintrag = next(n for n in namen if n.endswith("cues/presets.json"))
        assert archiv.read(eintrag).decode("utf-8") == vorher            # unverändert, ohne Nummern
    assert sicherung.vor_umstellung_sichern(wurzel, "4.0") is None       # nur einmal


def test_positionen_und_farben_werden_presets(tmp_path):
    wurzel = alte_daten(tmp_path)
    show = laden(wurzel)
    meldung = umstellung.umstellen(show)
    positionen = [p for p in show.pult.presets if p["art"] == "position"]
    farben = [p for p in show.pult.presets if p["art"] == "farbe"]
    assert [p["name"] for p in positionen] == list(show.positionen)
    assert all(w == {"position": p["name"]} for p in positionen for w in p["werte"].values())
    assert [(p["nr"], p["name"]) for p in farben][:3] == [(1, "Rot"), (2, "Orange"), (3, "Gelb")]
    assert len(farben) == len(umstellung.FARB_PRESETS)
    assert f"{len(positionen)} Positionen (Preset 2.x)" in meldung and "Farben (Preset 4.x)" in meldung
    # das alte Preset bekam seine Nummer, Executoren aus dem Namen-Format sind noch da
    assert show.pult.preset_finden("dimmer", 1)["name"] == "Band hell"
    assert show.pult.executor(1).sequenz["name"] == "Intro" and show.pult.executor(2).sequenz["name"] == "Refrain"
    # beim nächsten Start nichts mehr – auch nach dem Neuladen
    assert umstellung.umstellen(show) is None
    show2 = laden(wurzel)
    assert umstellung.umstellen(show2) is None
    assert len([p for p in show2.pult.presets if p["art"] == "farbe"]) == len(umstellung.FARB_PRESETS)


def test_eigener_farb_pool_bleibt_wie_er_ist(tmp_path):
    wurzel = alte_daten(tmp_path, mit_farb_preset=True)
    show = laden(wurzel)
    umstellung.umstellen(show)
    assert [p["name"] for p in show.pult.presets if p["art"] == "farbe"] == ["Mein Blau"]


def test_preset_aus_der_umstellung_wirkt_im_cue(tmp_path):
    wurzel = alte_daten(tmp_path)
    show = laden(wurzel)
    umstellung.umstellen(show)
    rot = next(p for p in show.pult.presets if p["art"] == "farbe" and p["name"] == "Rot")
    geraet = next(iter(rot["werte"]))
    show.pult.sequenz_speichern({"name": "Preset-Test", "cues": [{"name": "C1", "nr": 1, "zeit_s": 0, "werte": [
        {"geraet": geraet, "helligkeit": 1.0, "presets": {"farbe": rot["nr"]}}]}]})
    show.pult.zuweisen(3, "sequenz", "Preset-Test")
    show.pult.go(3, 0.0)
    zustand = show.pult.anwenden({}, 0.5, 120.0)
    assert zustand[geraet].farbe == (1.0, 0.0, 0.0)
    rot["werte"][geraet] = {"farbe": "blau"}                              # Update am Preset …
    zustand = show.pult.anwenden({}, 1.0, 120.0)
    assert zustand[geraet].farbe == (0.0, 0.0, 1.0)                       # … ändert den Cue mit


def test_alle_alten_sequenzen_laufen_nach_der_umstellung(tmp_path):
    wurzel = alte_daten(tmp_path)
    show = laden(wurzel)
    umstellung.umstellen(show)
    for nummer, name in enumerate(show.pult.sequenzen.namen()[:8], start=1):
        sequenz = show.pult.sequenzen.lesen(name)
        assert pruefe_sequenz(sequenz, show.patch, show.positionen) == [], name
        show.pult.zuweisen(nummer, "sequenz", name)
        show.pult.go(nummer, 0.0)
    for t in (0.0, 0.5, 1.0, 2.5):
        show.baue_bild(t)
    assert show.letztes_bild is not None
