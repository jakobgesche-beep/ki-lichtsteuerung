"""Licht-Chat: Vorschlag nur in der Vorschau, Prüfung, Übernehmen auf einen Fader, Claude-Anbindung (ohne echtes Netz)."""
import os
import sys
from types import SimpleNamespace

import anthropic
import httpx
import pytest
from fastapi.testclient import TestClient

from lichtsteuerung import daten
from lichtsteuerung.licht_chat import MAX_UNIONEN, MODELL, aus_vorschlag, einfach_verstehen, pruefen, unionen, werkzeuge
from lichtsteuerung.server import erstelle_app
from lichtsteuerung.show import Show

SCHLUESSEL = "sk-ant-test-" + "x" * 40


@pytest.fixture
def show(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    daten.einrichten(tmp_path / "d")
    s = Show(daten.Pfade(tmp_path / "d", daten.PROJEKT / "catalog"))
    s.automatik_an = False
    return s


def look(name="Blaue Spots", **cue_felder):
    """So sieht ein Werkzeug-Aufruf von Claude aus (alle Felder da, leere als None)."""
    wert = {"gruppe": "Spots", "geraet": None, "helligkeit": 0.8, "farbe": "blau", "position": "Mitte",
            "gobo": None, "gobo_drehung": None, "strobo_hz": None}
    effekt = {"art": "kreis", "gruppe": "Spots", "groesse": 0.4, "beats": 8.0, "verteilung": 0.5, "tempo": None,
              "tiefe": None, "farben": None, "mitte": None}
    cue = {"name": "Blau", "zeit_s": 2.0, "folgen_s": None, "werte": [wert], "effekte": [effekt]}
    cue.update(cue_felder)
    return {"name": name, "erklaerung": "Spots blau, langsamer Kreis.", "fader": 3, "ersetzt": False, "cues": [cue]}


def antwort(*bloecke, stop="tool_use"):
    nutzung = SimpleNamespace(input_tokens=1200, output_tokens=300, cache_read_input_tokens=0,
                              cache_creation_input_tokens=0)
    return SimpleNamespace(stop_reason=stop, content=list(bloecke), usage=nutzung)


def aufruf(name, eingabe, nummer="1"):
    return SimpleNamespace(type="tool_use", name=name, input=eingabe, id="toolu_" + nummer)


def text(inhalt):
    return SimpleNamespace(type="text", text=inhalt)


class FalscherClaude:
    """Spielt vorher festgelegte Antworten ab und merkt sich jede Anfrage."""

    def __init__(self, antworten):
        self.antworten = list(antworten)
        self.anfragen = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **anfrage):
        self.anfragen.append({**anfrage, "messages": list(anfrage["messages"])})
        naechste = self.antworten.pop(0)
        if isinstance(naechste, Exception):
            raise naechste
        return naechste


def mit_claude(show, monkeypatch, antworten):
    show.chat.schluessel.speichern(SCHLUESSEL)
    falsch = FalscherClaude(antworten)
    monkeypatch.setattr(show.chat, "_client", lambda: falsch)
    return falsch


def test_ohne_schluessel_versteht_der_chat_einfache_saetze_und_nichts_geht_live(show):
    vorher = show.baue_bild(0.0)
    status = show.chat.senden("Spots blau, langsamer Kreis, auf Fader 4")
    assert status["entwurf"]["name"] == "Blau Kreis" and status["entwurf"]["fader"] == 4
    assert status["entwurf"]["quelle"] == "einfach"
    bild = show.baue_bild(0.1)
    assert bild == vorher                                       # nichts geht live
    vorschau = show.live_daten()["chat_vorschau"]["geraete"]
    assert any(g["hell"] > 0 and g["farbe"][2] > 0.9 for g in vorschau)   # aber in der Vorschau blau


def test_uebernehmen_speichert_legt_auf_den_fader_und_oops_nimmt_beides_zurueck(show):
    show.chat.senden("PARs rot, pulsieren im Beat")
    ergebnis = show.chat.uebernehmen(fader=5)
    assert show.pult.executor(5).sequenz["name"] == ergebnis["name"]
    assert show.chat.entwurf is None
    show.pult.rueckgaengig()
    assert show.pult.executor(5).art is None and show.pult.sequenzen.lesen(ergebnis["name"]) is None


def test_unverstaendliches_ohne_internet(show):
    status = show.chat.senden("Wie spät ist es?")
    assert status["entwurf"] is None and "nicht verstanden" in status["anzeige"][-1]["text"]


def test_einfach_versteht_gruppen_farben_positionen(show):
    vorschlag = einfach_verstehen(show, "PARs grün und Köpfe weiß auf Sänger links, in 4 Sekunden")
    cue = vorschlag["sequenz"]["cues"][0]
    assert cue["zeit_s"] == 4.0
    werte = {w["gruppe"]: w for w in cue["werte"]}
    assert werte["Farb-PARs"]["farbe"] == "gruen" and werte["Spots"]["position"] == "Sänger links"
    assert pruefen(show, vorschlag["sequenz"]) == []


def test_pruefung_haelt_strobo_grenze_gobos_und_bewegung_ein(show):
    sequenz = aus_vorschlag(look())
    assert pruefen(show, sequenz) == []
    zu_schnell = aus_vorschlag(look(werte=[{"gruppe": "Spots", "strobo_hz": 10.0}]))
    assert any("strobo_hz" in f for f in pruefen(show, zu_schnell))
    falsches_gobo = aus_vorschlag(look(werte=[{"gruppe": "Spots", "gobo": "Sterne"}]))
    assert any("Gobo" in f for f in pruefen(show, falsches_gobo))
    pars_kreisen = aus_vorschlag(look(effekte=[{"art": "kreis", "gruppe": "Farb-PARs"}]))
    assert any("beweglich" in f for f in pruefen(show, pars_kreisen))
    assert any("Fader 99" in f for f in pruefen(show, sequenz, 99))


def test_claude_korrigiert_sich_nach_pruef_fehler(show, monkeypatch):
    falsch = mit_claude(show, monkeypatch, [
        antwort(aufruf("vorschlag_machen", look(werte=[{"gruppe": "Spots", "geraet": None, "helligkeit": 1.0,
                                                        "farbe": "blau", "position": None, "gobo": "Sterne",
                                                        "gobo_drehung": None, "strobo_hz": None}]))),
        antwort(text("Ich habe das Gobo korrigiert."), aufruf("vorschlag_machen", look(), "2")),
    ])
    status = show.chat.senden("Blaue Spots mit Sternen, langsamer Kreis auf Fader 3")
    assert len(falsch.anfragen) == 2
    zweite = falsch.anfragen[1]
    fehler_ergebnis = zweite["messages"][-1]["content"][0]
    assert fehler_ergebnis["is_error"] and "Gobo" in fehler_ergebnis["content"]
    assert status["entwurf"]["name"] == "Blaue Spots" and status["entwurf"]["quelle"] == "claude"
    # So geht die Anfrage raus: richtiges Modell, feste Werkzeuge, Rückfall bei Ablehnung, Zwischenspeicher
    erste = falsch.anfragen[0]
    assert erste["model"] == MODELL == "claude-opus-5-5"
    assert all(w["strict"] for w in erste["tools"]) and {w["name"] for w in erste["tools"]} == {
        "vorschlag_machen", "sequenz_lesen", "fader_belegen", "profil_vorschlagen", "song_show_entwerfen"}
    assert unionen(erste["tools"]) <= MAX_UNIONEN           # sonst lehnt Claude jede Anfrage ab (400)
    assert erste["fallbacks"] == "default" and erste["betas"] == ["server-side-fallback-2026-07-01"]
    assert erste["cache_control"] == {"type": "ephemeral"} and erste["output_config"] == {"effort": "medium"}
    assert "Spots" in erste["system"] and "[Stand jetzt]" in erste["messages"][0]["content"]
    assert SCHLUESSEL not in str(erste)                         # der Schlüssel steht nie in der Anfrage selbst
    # Nichts live, Vorschau läuft
    show.baue_bild(0.0)
    assert show.live_daten()["chat_vorschau"] is not None
    show.chat.uebernehmen(fader=status["entwurf"]["fader"])
    assert show.pult.executor(3).sequenz["name"] == "Blaue Spots"


def test_claude_liest_eine_sequenz_und_ersetzt_sie(show, monkeypatch):
    show.pult.sequenz_speichern(dict(aus_vorschlag(look(name="Intro")), zeitcode=[0.0]))
    neu = look(name="Intro")
    neu["ersetzt"] = True
    neu["cues"][0]["werte"][0]["farbe"] = "rot"
    falsch = mit_claude(show, monkeypatch, [
        antwort(aufruf("sequenz_lesen", {"name": "Intro"})),
        antwort(aufruf("vorschlag_machen", neu, "2")),
    ])
    show.chat.senden("Mach Intro rot statt blau")
    assert '"name": "Intro"' in falsch.anfragen[1]["messages"][-1]["content"][0]["content"]
    show.chat.uebernehmen()
    gespeichert = show.pult.sequenzen.lesen("Intro")
    assert gespeichert["cues"][0]["werte"][0]["farbe"] == "rot" and gespeichert["zeitcode"] == [0.0]


def test_gleicher_name_ohne_ersetzen_bekommt_eine_nummer(show):
    show.chat.senden("Spots blau, langsamer Kreis")
    show.chat.uebernehmen()
    show.chat.senden("Spots blau, langsamer Kreis")
    assert show.chat.uebernehmen()["name"] == "Blau Kreis 2"


def test_ablehnung_und_nur_text(show, monkeypatch):
    mit_claude(show, monkeypatch, [antwort(stop="refusal"), antwort(text("Welche Farbe soll es sein?"), stop="end_turn")])
    assert "nur Licht" in show.chat.senden("Schreib mir ein Gedicht")["anzeige"][-1]["text"]
    status = show.chat.senden("Mach was Schönes")
    assert status["anzeige"][-1]["text"] == "Welche Farbe soll es sein?" and status["entwurf"] is None


def test_ohne_internet_springt_die_einfache_erkennung_ein(show, monkeypatch):
    anfrage = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    mit_claude(show, monkeypatch, [anthropic.APIConnectionError(request=anfrage)])
    status = show.chat.senden("Spots blau, langsamer Kreis")
    assert status["entwurf"]["quelle"] == "einfach" and "Kein Internet" in status["anzeige"][-1]["text"]
    assert show.chat.verlauf == []                              # kein halbes Gespräch bleibt hängen


def test_falscher_schluessel(show, monkeypatch):
    anfrage = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    fehler = anthropic.AuthenticationError("invalid x-api-key", response=httpx.Response(401, request=anfrage), body=None)
    mit_claude(show, monkeypatch, [fehler])
    assert "Schlüssel stimmt nicht" in show.chat.senden("Spots blau")["anzeige"][-1]["text"]


def test_schluessel_bleibt_geheim(show, tmp_path):
    with pytest.raises(ValueError, match="sk-ant-"):
        show.chat.schluessel.speichern("hallo")
    show.chat.schluessel.speichern(SCHLUESSEL)
    status = show.chat.status()
    assert status["ki"]["bereit"] and SCHLUESSEL not in str(status) and status["ki"]["maskiert"].startswith("sk-ant-")
    if sys.platform != "win32":
        assert os.stat(show.pfade.lokal).st_mode & 0o077 == 0     # nur der eigene Benutzer darf lesen
    show.chat.schluessel.loeschen()
    assert not show.chat.status()["ki"]["bereit"]


def test_chat_ueber_den_server(show):
    with TestClient(erstelle_app(show)) as client:
        assert client.get("/api/chat").json()["ki"]["bereit"] is False
        status = client.post("/api/chat", json={"text": "alles warmweiß 60 %"}).json()
        assert status["entwurf"]["name"] == "Warmweiss"
        assert client.post("/api/chat/vorschau", json={"cue": 0}).status_code == 200
        antwort_ = client.post("/api/chat/uebernehmen", json={"fader": 7}).json()
        assert antwort_["ergebnis"]["fader"] == 7 and antwort_["pult"]["executoren"][6]["sequenz"] == "Warmweiss"
        assert client.post("/api/chat/uebernehmen", json={}).status_code == 400
        assert client.post("/api/ki/schluessel", json={"schluessel": "falsch"}).status_code == 400
        assert client.post("/api/ki/schluessel", json={"schluessel": SCHLUESSEL}).json()["ki"]["bereit"]
        assert SCHLUESSEL not in client.get("/api/chat").text
        assert client.delete("/api/ki/schluessel").json()["ki"]["bereit"] is False


def test_einfach_versteht_tippfehler_stile_und_wirbel(show):
    # Der Satz, den der Nutzer wirklich geschrieben hat (mit Tippfehlern)
    vorschlag = einfach_verstehen(show, "baue eine rop position mit srobo und wo alle Lichter durcheinander wirbeln")
    assert vorschlag is not None and vorschlag["sequenz"]["name"].startswith("Wirbel")
    cue = vorschlag["sequenz"]["cues"][0]
    bewegung = [e for e in cue["effekte"] if e["art"] == "kreis"]
    assert bewegung and bewegung[0]["verteilung"] == 1.0                    # jeder Kopf anders
    assert any(e["art"] == "farbwechsel" for e in cue["effekte"])           # PARs bunt
    assert pruefen(show, vorschlag["sequenz"]) == []
    pop = einfach_verstehen(show, "Pop Look auf Fader 2")
    assert pop["sequenz"]["name"] == "Pop" and pop["fader"] == 2
    assert einfach_verstehen(show, "ruhige Ballade")["sequenz"]["cues"][0]["effekte"][0]["art"] == "dimmer_welle"
    assert einfach_verstehen(show, "Wie spät ist es?") is None


# --- Seit 2.4.0: Werkzeuge, die Claude wirklich annimmt, und mehr als nur Looks ----------------

def _objekte(schema):
    if isinstance(schema, dict):
        if schema.get("type") == "object":
            yield schema
        for wert in schema.values():
            yield from _objekte(wert)
    elif isinstance(schema, list):
        for wert in schema:
            yield from _objekte(wert)


def test_werkzeuge_halten_die_regeln_der_api_ein():
    """Bis 2.3.3 hatte vorschlag_machen 17 Felder "Typ oder null": Claude lehnte jede Anfrage mit 400 ab.
    Jetzt sind seltene Felder weglassbar statt null-bar."""
    alle = werkzeuge()
    assert unionen(alle) == 0
    assert all(w["strict"] for w in alle) and len(alle) <= 20
    for werkzeug in alle:
        for objekt in _objekte(werkzeug["input_schema"]):
            assert objekt.get("additionalProperties") is False
            assert set(objekt.get("required", [])) <= set(objekt["properties"])


def test_vorschlag_mit_weggelassenen_feldern(show, monkeypatch):
    """So schickt Claude es jetzt: nur die Felder, die gebraucht werden."""
    eingabe = {"name": "Rot", "erklaerung": "PARs rot.", "cues": [
        {"name": "Rot", "zeit_s": 1.0, "werte": [{"gruppe": "Farb-PARs", "farbe": "rot", "helligkeit": 0.7}],
         "effekte": [{"art": "dimmer_puls", "gruppe": "Farb-PARs", "beats": 1}]}]}
    sequenz = aus_vorschlag(eingabe)
    assert pruefen(show, sequenz) == []
    effekt = sequenz["cues"][0]["effekte"][0]
    assert effekt["tempo"] == "musik" and "groesse" not in effekt and sequenz["cues"][0]["folgen_s"] is None
    einzeln = aus_vorschlag({"name": "Front", "cues": [{"name": "A", "zeit_s": 1, "werte": [
        {"gruppe": "Spots", "geraet": "front-1", "helligkeit": 1.0}], "effekte": []}]})
    assert einzeln["cues"][0]["werte"][0] == {"geraet": "front-1", "helligkeit": 1.0}


def test_claude_legt_eine_sequenz_auf_einen_fader(show, monkeypatch):
    show.pult.sequenz_speichern(aus_vorschlag(look(name="Blau")))
    mit_claude(show, monkeypatch, [antwort(aufruf("fader_belegen", {"fader": 6, "sequenz": "Blau"}))])
    status = show.chat.senden("Leg Blau auf Fader 6")
    assert status["entwurf"]["art"] == "fader" and status["entwurf"]["sequenz"] == "Blau"
    assert show.pult.executor(6).art is None                  # erst nach Übernehmen
    show.chat.uebernehmen()
    assert show.pult.executor(6).sequenz["name"] == "Blau"
    mit_claude(show, monkeypatch, [antwort(aufruf("fader_belegen", {"fader": 6, "sequenz": ""}))])
    show.chat.senden("Mach Fader 6 frei")
    show.chat.uebernehmen()
    assert show.pult.executor(6).art is None


def test_fader_mit_unbekannter_sequenz_geht_als_fehler_an_claude(show, monkeypatch):
    falsch = mit_claude(show, monkeypatch, [antwort(aufruf("fader_belegen", {"fader": 2, "sequenz": "Gibtsnicht"})),
                                            antwort(text("Die Sequenz gibt es nicht."), stop="end_turn")])
    status = show.chat.senden("Gibtsnicht auf Fader 2")
    ergebnis = falsch.anfragen[1]["messages"][-1]["content"][0]
    assert ergebnis["is_error"] and "gibt es nicht" in ergebnis["content"] and status["entwurf"] is None


def profil_eingabe(**anders):
    eingabe = {"name": "Weihnachtskonzert", "erklaerung": "Warm und ruhig.", "palette": ["gold", "rot", "warmweiss"],
               "max_helligkeit": 0.8, "bewegung": "langsam", "beat_reaktion": 0.2, "strobo_blitze_pro_s": 0,
               "hazer": False, "grundlicht": [{"gruppe": "Farb-PARs", "farbe": "warmweiss", "helligkeit": 0.5}],
               "hinweise_ki": "Bei Soli darf es kräftiger werden."}
    eingabe.update(anders)
    return eingabe


def test_claude_macht_ein_profil_und_es_wird_erst_beim_uebernehmen_gespeichert(show, monkeypatch):
    mit_claude(show, monkeypatch, [antwort(aufruf("profil_vorschlagen", profil_eingabe(strobo_blitze_pro_s=50)))])
    status = show.chat.senden("Profil fürs Weihnachtskonzert, ruhig und warm")
    entwurf = status["entwurf"]
    assert entwurf["art"] == "profil" and entwurf["profil"]["palette"] == ["gold", "rot", "warmweiss"]
    assert entwurf["profil"]["strobo"]["max_blitze_pro_sekunde"] <= show.grenzen.strobo_max_hz   # feste Grenze
    assert "Weihnachtskonzert" not in show.profile.namen()
    show.baue_bild(0.0)
    assert show.live_daten()["chat_vorschau"] is not None                                   # Grundlicht in der Vorschau
    show.chat.uebernehmen(laden=True)
    assert "Weihnachtskonzert" in show.profile.namen() and show.profil["name"] == "Weihnachtskonzert"
    assert show.profil["hinweise_ki"].startswith("Bei Soli")


def test_falsches_profil_geht_zur_korrektur_an_claude(show, monkeypatch):
    falsch = mit_claude(show, monkeypatch, [
        antwort(aufruf("profil_vorschlagen", profil_eingabe(palette=["glitzerblau"]))),
        antwort(aufruf("profil_vorschlagen", profil_eingabe(), "2"))])
    status = show.chat.senden("Profil fürs Weihnachtskonzert")
    fehler = falsch.anfragen[1]["messages"][-1]["content"][0]
    assert fehler["is_error"] and "glitzerblau" in fehler["content"] and status["entwurf"]["art"] == "profil"


def song_ergebnis(show, name="Song"):
    cue = aus_vorschlag(look(name="Song"))["cues"][0]
    sequenz = {"name": name, "cues": [dict(cue, name="Intro"), dict(cue, name="Refrain")], "zeitcode": [0.0, 10.0],
               "farben": ["blau", "rot"], "song": {"probe": name, "tempo_bpm": 120, "dauer_s": 20.0, "teile": [
                   {"name": "Intro", "klasse": "ruhig", "start": 0.0, "ende": 10.0, "takte": 5, "cue": 0, "idee": "ruhig"},
                   {"name": "Refrain", "klasse": "stark", "start": 10.0, "ende": 20.0, "takte": 5, "cue": 1, "idee": "laut"}]}}
    return {"probe": name, "sequenz": sequenz, "plan": {}, "erklaerung": "Ruhig anfangen, im Refrain knallen."}


def test_claude_laesst_eine_song_show_entwerfen(show, monkeypatch):
    aufrufe = []
    monkeypatch.setattr(show.proben, "namen", lambda: ["Song"])

    def entwerfen(probe, titel, wuensche):
        aufrufe.append((probe, titel, wuensche))
        return song_ergebnis(show, probe)

    monkeypatch.setattr(show.ki_design, "entwerfen", entwerfen)
    mit_claude(show, monkeypatch, [antwort(aufruf("song_show_entwerfen", {
        "probe": "Song", "songtitel": "Boulevard of Broken Dreams", "wuensche": "Refrain rot"}))])
    status = show.chat.senden("Bau die Show für Song, im Refrain rot")
    assert aufrufe == [("Song", "Boulevard of Broken Dreams", "Refrain rot")]
    entwurf = status["entwurf"]
    assert entwurf["art"] == "song" and [t["name"] for t in entwurf["teile"]] == ["Intro", "Refrain"]
    assert show.pult.sequenzen.lesen("Song") is None                     # nichts gespeichert vor Übernehmen
    show.chat.uebernehmen()
    gespeichert = show.pult.sequenzen.lesen("Song")
    assert gespeichert["zeitcode"] == [0.0, 10.0] and gespeichert["song"]["teile"][1]["name"] == "Refrain"


def test_eine_song_show_laesst_sich_nicht_mit_einem_look_ueberschreiben(show, monkeypatch):
    show.pult.sequenz_speichern(song_ergebnis(show)["sequenz"])
    neu = look(name="Song")
    neu["ersetzt"] = True
    falsch = mit_claude(show, monkeypatch, [antwort(aufruf("vorschlag_machen", neu)),
                                            antwort(text("Dafür nehme ich das Lichtdesign."), stop="end_turn")])
    show.chat.senden("Mach Song rot")
    assert "song_show_entwerfen" in falsch.anfragen[1]["messages"][-1]["content"][0]["content"]


def test_kosten_werden_mitgezaehlt(show, monkeypatch):
    mit_claude(show, monkeypatch, [antwort(aufruf("vorschlag_machen", look()))])
    show.chat.senden("Spots blau")
    assert show.ki.kosten["chat"] > 0 and show.chat.status()["kosten_cent"] > 0


def test_nur_ein_vorschlag_pro_antwort_und_claude_erfaehrt_was_damit_passiert_ist(show, monkeypatch):
    """Echter Fall: Claude rief fader_belegen und vorschlag_machen in einer Antwort auf, der zweite verdrängte den ersten."""
    show.pult.sequenz_speichern(aus_vorschlag(look(name="Drop")))
    falsch = mit_claude(show, monkeypatch, [
        antwort(aufruf("fader_belegen", {"fader": 5, "sequenz": "Drop"}), aufruf("vorschlag_machen", look(), "2")),
        antwort(text("Alles klar."), stop="end_turn")])
    status = show.chat.senden("leg die rock sache auf fader 5")
    assert status["entwurf"]["art"] == "fader"                       # der erste bleibt
    zweiter = falsch.anfragen[0] and show.chat.verlauf[-1]["content"][1]
    assert zweiter["is_error"] and "nur ein Vorschlag" in zweiter["content"]
    show.chat.uebernehmen()
    show.chat.senden("danke")
    assert "übernommen" in falsch.anfragen[1]["messages"][-1]["content"]


def test_doppelte_eintraege_einer_gruppe_werden_zusammengelegt():
    sequenz = aus_vorschlag({"name": "X", "cues": [{"name": "A", "zeit_s": 1, "effekte": [], "werte": [
        {"gruppe": "Spots", "farbe": "blau"}, {"gruppe": "Spots", "helligkeit": 0.8, "position": "Mitte"}]}]})
    assert sequenz["cues"][0]["werte"] == [{"gruppe": "Spots", "farbe": "blau", "helligkeit": 0.8, "position": "Mitte"}]


def test_diktierte_wilde_szene_offline(tmp_path):
    """Diktiert am iPad: Der einfache Satz-Leser (ohne Internet) baut trotzdem Bewegung + Farbwechsel."""
    from lichtsteuerung import daten
    from lichtsteuerung.licht_chat import einfach_verstehen
    from lichtsteuerung.show import Show
    daten.einrichten(tmp_path / "d")
    show = Show(daten.Pfade(tmp_path / "d", daten.PROJEKT / "catalog"))
    for satz in ("Die Moving Heads drehen sich wild und wechseln ständig die Farbe.",
                 "moving heads drehen sich wild und wechseln die ganze zeit die farbe"):
        vorschlag = einfach_verstehen(show, satz)
        assert vorschlag, satz
        effekte = [e for c in vorschlag["sequenz"]["cues"] for e in c.get("effekte", [])]
        arten = {e["art"] for e in effekte}
        assert arten & {"kreis", "acht"} and "farbwechsel" in arten, (satz, arten)


def test_neues_profil_kommt_einmal_in_vorhandene_daten(tmp_path):
    from lichtsteuerung import daten
    ziel = tmp_path / "d"
    daten.einrichten(ziel)
    assert (ziel / "profile" / "weihnachtszauber.json").exists()
    (ziel / "profile" / "weihnachtszauber.json").unlink()            # wer es löscht, bekommt es nicht wieder
    daten.einrichten(ziel)
    assert not (ziel / "profile" / "weihnachtszauber.json").exists()
    alt = tmp_path / "alt"                                            # Datenordner von vor 2.5: Profil fehlt noch
    daten.einrichten(alt)
    (alt / "profile" / "weihnachtszauber.json").unlink()
    (alt / "daten" / "neue_dateien.json").unlink()
    daten.einrichten(alt)
    profil = __import__("json").loads((alt / "profile" / "weihnachtszauber.json").read_text())
    assert profil["beat_reaktion"] >= 0.5 and profil["strobo"] == "aus"


def test_szene_aus_dem_chat_in_den_programmer_und_mit_store_auf_einen_fader(show):
    """KI-Chat als Programmier-Hilfe: Vorschlag → Programmer (Geräte gewählt) → anpassen → Store → Fader-Taste."""
    show.chat.senden("Spots blau, langsamer Kreis")
    ergebnis = show.chat.in_programmer()
    pult = show.pult
    spots = [g["id"] for g in show.patch.in_gruppe("Spots")]
    assert spots and set(spots) <= set(pult.auswahl) and ergebnis["geraete"] == len(pult.auswahl)
    assert all(pult.programmer.werte[g]["farbe"] == "blau" for g in spots)
    assert pult.programmer.effekte and pult.programmer.effekte[0]["art"] == "kreis"
    assert show.chat.entwurf is None                                    # eine Szene: Vorschlag erledigt
    assert "liegt im Programmer" in show.chat.status()["anzeige"][-1]["text"] and ergebnis["blind"] is False
    pult.programmer.setzen(spots, {"helligkeit": 0.5})                    # am Pult anpassen
    gespeichert = pult.speichern({"fader": 6})
    assert pult.executor(6).sequenz["name"] == gespeichert["sequenz"]["name"]
    assert {w["geraet"]: w["helligkeit"] for w in gespeichert["cue"]["werte"]} == {g: 0.5 for g in spots}
    with pytest.raises(ValueError, match="Nur eine vorgeschlagene Szene"):
        show.chat.in_programmer()


def test_programmer_aus_dem_chat_oops_und_mehrere_cues(show):
    pult = show.pult
    pult.programmer.setzen(["par-1"], {"farbe": "rot"})
    show.chat.senden("PARs rot, pulsieren im Beat")
    show.chat.in_programmer()
    pult.rueckgaengig()                                                  # Oops: der alte Programmer ist wieder da
    assert pult.programmer.werte == {"par-1": {"farbe": "rot"}}
    zwei = {"name": "Zwei", "cues": [{"name": "Eins", "zeit_s": 1, "werte": [{"gruppe": "Spots", "farbe": "rot"}]},
                                     {"name": "Zwei", "zeit_s": 1, "werte": [{"gruppe": "Spots", "farbe": "gruen"}]}]}
    show.chat._entwurf_setzen("sequenz", zwei, "Zwei Cues", "test")
    show.chat.vorschau_cue(1)
    show.chat.in_programmer()
    assert {w.get("farbe") for w in pult.programmer.werte.values()} == {"gruen"}   # der gezeigte Cue
    assert show.chat.entwurf is not None                                  # mehrere Cues: Vorschlag bleibt


def test_chat_in_den_programmer_ueber_server_und_ipad(show):
    from lichtsteuerung import aktionen
    with TestClient(erstelle_app(show)) as client:
        client.post("/api/chat", json={"text": "alles warmweiß 60 %"})
        antwort_ = client.post("/api/chat/programmer").json()
        assert antwort_["ergebnis"]["geraete"] > 0 and antwort_["pult"]["auswahl"] and antwort_["entwurf"] is None
        assert client.post("/api/chat/programmer").status_code == 400
    show.pult.clear()
    show.chat.senden("Spots blau")
    aktionen.ausfuehren(show, "chat_programmer", {}, aktionen.Sitzung(show))
    assert show.pult.programmer.werte


# --- Wie am Profi-Pult: Presets, Phaser-Pool, Speed-Master, Phase, MAtricks ------------------------------------

def _farb_preset(show, name="Tiefblau", farbe="#1030ff"):
    spots = [g["id"] for g in show.patch.in_gruppe("Spots")]
    show.pult.waehlen(spots)
    show.pult.programmer.setzen(spots, {"farbe": farbe})
    preset = show.pult.preset_speichern(name, "farbe")
    show.pult.programmer.leeren()
    return f"4.{preset['nr']}"


def test_chat_kennt_presets_phaser_speed_und_matricks(show):
    from lichtsteuerung.licht_chat import welt_text
    kennung = _farb_preset(show)
    show.pult.pools.speichern("matricks", 7, {"wings": 2}, "Gespiegelt")
    show.pult.pools.speichern("phaser", 3, {"art": "kreis", "groesse": 0.6}, "Kreis groß")
    text = welt_text(show)
    assert f"{kennung} Tiefblau" in text and "4 Farbe" in text
    assert "PHASER-POOL (im Effekt phaser = Nummer statt art): 3 Kreis groß" in text and "SPEED-MASTER" in text and "1 Speed 1 (Musik" in text
    assert "7 Gespiegelt (wings 2)" in text


def test_vorschlag_mit_preset_verweis_phaser_und_speed(show, monkeypatch):
    kennung = _farb_preset(show)
    phaser_nr = show.pult.pools.speichern("phaser", 3, {"art": "kreis", "groesse": 0.6}, "Kreis groß")["nr"]
    eingabe = {"name": "Blau Welle", "erklaerung": "Spots im Preset-Blau, Phaser auf Speed 2.", "cues": [
        {"name": "Blau", "zeit_s": 1.0, "werte": [{"gruppe": "Spots", "helligkeit": 1.0, "presets": [kennung]}],
         "effekte": [{"phaser": phaser_nr, "gruppe": "Spots", "beats": 8, "speed": 2, "phase": [0, 360],
                      "matricks": {"wings": 2, "blocks": 0}, "richtung": "pendel", "breite": 0.5}]}]}
    sequenz = aus_vorschlag(eingabe)
    wert, effekt = sequenz["cues"][0]["werte"][0], sequenz["cues"][0]["effekte"][0]
    assert wert["presets"] == {"farbe": int(kennung.split(".")[1])} and "farbe" not in wert
    assert effekt["phaser"] == str(phaser_nr) and "art" not in effekt and effekt["speed"] == 2
    assert effekt["matricks"] == {"wings": 2} and effekt["phase"] == [0, 360] and effekt["richtung"] == "pendel"
    assert pruefen(show, sequenz) == []
    mit_claude(show, monkeypatch, [antwort(aufruf("vorschlag_machen", eingabe)),
                                   antwort(text("Fertig."), stop="end_turn")])
    status = show.chat.senden("Spots im Tiefblau-Preset, Phaser 1 auf Speed 2, gespiegelt")
    cue = status["entwurf"]["sequenz"]["cues"][0] if "sequenz" in status["entwurf"] else show.chat.entwurf["sequenz"]["cues"][0]
    assert cue["werte"][0]["farbe"] == "#1030ff"                       # Wert steht mit im Cue, Verweis bleibt
    show.chat.in_programmer()
    spots = [g["id"] for g in show.patch.in_gruppe("Spots")]
    assert all(show.pult.programmer.werte[g]["presets"] == {"farbe": int(kennung.split(".")[1])} for g in spots)
    assert show.pult.programmer.effekte[0]["speed"] == 2


@pytest.mark.parametrize("wert, effekt, meldung", [
    ({"presets": ["4.99"]}, None, "Preset 4.99 gibt es nicht"),
    ({"presets": ["rot"]}, None, "kein Preset-Verweis"),
    ({"presets": ["4.1", "4.2"]}, None, "schon ein"),
    (None, {"gruppe": "Spots", "beats": 4}, "braucht art"),
    (None, {"gruppe": "Spots", "beats": 4, "phaser": 998}, "Phaser 998 gibt es im Pool nicht"),
    (None, {"gruppe": "Spots", "beats": 4, "art": "kreis", "phaser": 1}, "nicht beides"),
    (None, {"gruppe": "Spots", "beats": 4, "art": "kreis", "speed": 9}, "Speed"),
])
def test_pruefung_meldet_falsche_verweise(show, wert, effekt, meldung):
    _farb_preset(show)
    eingabe = {"name": "Test", "cues": [{"name": "A", "zeit_s": 1, "werte": [
        {"gruppe": "Spots", "helligkeit": 1.0, **(wert or {})}], "effekte": [effekt] if effekt else []}]}
    fehler = " ".join(pruefen(show, aus_vorschlag(eingabe)))
    assert meldung in fehler, fehler


def test_offline_versteht_preset_phaser_speed_und_gespiegelt(show):
    from lichtsteuerung.licht_chat import einfach_verstehen, pruefen
    kennung = _farb_preset(show)
    show.pult.pools.speichern("phaser", 3, {"art": "kreis", "groesse": 0.6}, "Kreis groß")
    vorschlag = einfach_verstehen(show, f"Spots Preset {kennung} und Phaser 3 auf Speed 2 gespiegelt")
    assert vorschlag is not None
    cue = vorschlag["sequenz"]["cues"][0]
    spots = next(w for w in cue["werte"] if w["gruppe"] == "Spots")
    assert spots["presets"] == {"farbe": int(kennung.split(".")[1])}
    assert spots["farbe"] == "#1030ff"                      # Wert aus dem Preset steht mit im Cue
    assert cue["effekte"] == [{"phaser": "3", "ziel": {"gruppe": "Spots"}, "tempo": "musik", "beats": 8,
                               "speed": 2, "matricks": {"wings": 2}}]
    assert f"Preset {kennung}" in vorschlag["erklaerung"] and "Phaser 3 Kreis groß" in vorschlag["erklaerung"]
    assert "gespiegelt" in vorschlag["erklaerung"] and "Speed 2" in vorschlag["erklaerung"]
    assert pruefen(show, vorschlag["sequenz"], vorschlag["fader"]) == []


def test_offline_meldet_unbekanntes_preset_und_phaser(show):
    from lichtsteuerung.licht_chat import einfach_verstehen
    vorschlag = einfach_verstehen(show, "Spots rot, Preset 4.9 und Phaser 7, Speed 9")
    assert vorschlag is not None                           # „rot“ versteht er trotzdem
    assert "Preset 4.9 gibt es nicht." in vorschlag["erklaerung"]
    assert "Phaser 7 gibt es im Pool nicht." in vorschlag["erklaerung"]
    assert "Speed-Master gibt es 1 bis" in vorschlag["erklaerung"]
    assert all("phaser" not in e for e in vorschlag["sequenz"]["cues"][0]["effekte"])


def test_offline_kreis_gespiegelt_bekommt_wings(show):
    from lichtsteuerung.licht_chat import einfach_verstehen
    vorschlag = einfach_verstehen(show, "Spots Kreis gespiegelt")
    effekt = vorschlag["sequenz"]["cues"][0]["effekte"][0]
    assert effekt["art"] == "kreis" and effekt["matricks"] == {"wings": 2}
