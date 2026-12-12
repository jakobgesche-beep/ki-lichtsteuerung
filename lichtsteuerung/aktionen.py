"""Was ein gekoppeltes iPad am Pult tun darf – geprüft wie am MacBook und unter der Show-Sperre.

Jede Aktion bekommt die Show, die Angaben aus der Nachricht und die Sitzung (das verbundene Gerät).
Erlaubt ist nur, was in AKTIONEN steht. Nicht dabei, mit Absicht: Patch ändern, Profile bearbeiten,
Ton-Quelle und Rollen, Claude-Schlüssel, Sicherung, Update, Beenden. Das passiert am MacBook.

Gehaltene Tasten (Flash, Halten) merkt sich die Sitzung. Reißt die Verbindung ab, lässt der Netz-Server
sie los (`loslassen`). Die Not-Tasten werden fest gesetzt (an/aus), nicht umgeschaltet.
"""
from __future__ import annotations

import colorsys
import time
from typing import Callable, Optional

from .befehle import Befehlszeile
from .cues import index_von_nr, ist_nr
from . import matricks as mx
from .farben import farbe as lies_farbe, ist_farbe
from .pools import POOL_ARTEN
from .pult import AUTOMATIK_NUMMER, SEITEN, pruefe_effekt
from .szenen import pruefe_werte

FEINER = 0.25            # Encoder „fein“: so viel langsamer
WINKEL_PRO_SCHRITT = 1.0  # XY-Feld: Grad pro Einheit (das iPad schickt schon skaliert)


class Sitzung:
    """Ein verbundenes iPad: was es gerade festhält, seine Befehlszeile."""

    def __init__(self, show, name: str = "iPad", platz: str = "licht"):
        self.show = show
        self.name = name
        self.platz = platz                # licht (iPad-Pult), ton, monitor, funk
        self.flashes: set = set()
        self.temps: set = set()           # gehaltene Temp-Tasten (Fader-Nummern)
        self.halten: set = set()
        self.befehlszeile = Befehlszeile(show)


def _zahl(daten: dict, feld: str, unten: float, oben: float) -> float:
    try:
        wert = float(daten[feld])
    except (KeyError, TypeError, ValueError):
        raise ValueError(f"„{feld}“ fehlt oder ist keine Zahl.") from None
    if wert != wert:                     # NaN
        raise ValueError(f"„{feld}“ ist keine Zahl.")
    return max(unten, min(oben, wert))


def _nr(daten: dict) -> int:
    return int(_zahl(daten, "nr", 1, 40))


# --- Fader und Tasten -------------------------------------------------------------------

def fader(show, d, sitzung):
    with show.sperre:
        show.pult.fader_setzen(_nr(d), _zahl(d, "wert", 0, 1), time.monotonic())


def taste(show, d, sitzung):
    nummer, art = _nr(d), str(d.get("taste", ""))
    an = bool(d.get("an", True))
    erwartet = d.get("erwartet")
    erwartet = bool(erwartet) if isinstance(erwartet, bool) else None
    jetzt = time.monotonic()
    with show.sperre:
        executor = show.pult.executor(nummer)
        if art in ("go", "zurueck", "aus", "toggle") and executor.zeitcode is True:
            executor.zeitcode = False                 # „Probe ansehen“ endet, Song-Start bleibt
        if art == "aus" and show.song.laeuft_auf(nummer):
            show.song.stoppen(jetzt)
        show.pult.taste(nummer, art, jetzt, an=an, erwartet=erwartet)
    if art in ("flash", "swop"):                       # Swop endet beim Loslassen wie Flash
        (sitzung.flashes.add if an else sitzung.flashes.discard)(nummer)
    if art == "temp":
        (sitzung.temps.add if an else sitzung.temps.discard)(nummer)


def grand(show, d, sitzung):
    with show.sperre:
        show.pult.grand_setzen(_zahl(d, "wert", 0, 1), time.monotonic())


def go_haupt(show, d, sitzung):
    richtung = -1 if d.get("richtung") == "minus" else 1
    with show.sperre:
        show.pult.go(show.pult.haupt + 1, time.monotonic(), richtung)


def goto(show, d, sitzung):
    """Cue-Liste: direkt zu einem Cue springen (wie Goto am Pult)."""
    nummer, index = _nr(d), d.get("index")
    if not isinstance(index, int) or isinstance(index, bool):
        raise ValueError("Welcher Cue? (index fehlt)")
    with show.sperre:
        show.pult.goto(nummer, index, time.monotonic())


def haupt_aus(show, d, sitzung):
    with show.sperre:
        show.pult.aus(show.pult.haupt + 1, time.monotonic())


def haupt_pause(show, d, sitzung):
    """Pause für den gewählten Fader (auch den Song-Platz): Überblendung anhalten, nochmal = weiter."""
    with show.sperre:
        show.pult.pause(show.pult.haupt + 1, time.monotonic())


def haupt_waehlen(show, d, sitzung):
    nummer = _nr(d)
    with show.sperre:
        show.pult.executor(nummer)
        show.pult.haupt = nummer - 1


def override(show, d, sitzung):
    with show.sperre:
        show.overrides.setzen(str(d.get("taste", "")), bool(d.get("an")))


# --- Programmieren ----------------------------------------------------------------------

def auswahl(show, d, sitzung):
    geraete = [str(g) for g in d.get("geraete") or []]
    if d.get("gruppe"):
        geraete = [g["id"] for g in show.patch.in_gruppe(str(d["gruppe"]))]
    bekannt = {g["id"] for g in show.patch.geraete}
    if any(g not in bekannt for g in geraete):
        raise ValueError("Unbekanntes Gerät.")
    with show.sperre:
        show.pult.waehlen(geraete, str(d.get("art", "setzen")))


def werte(show, d, sitzung):
    """Werte in den Programmer: auf die genannten Geräte, sonst auf die gewählten, die gerade dran sind
    (MAtricks, Next/Prev)."""
    geraete = [str(g) for g in (d.get("geraete") or show.pult.ziel_geraete())]
    neu = d.get("werte") or {}
    if not geraete:
        raise ValueError("Zuerst Geräte auswählen.")
    if not isinstance(neu, dict) or not neu:
        raise ValueError("Keine Werte.")
    fehler = pruefe_werte([{"geraet": g, **neu} for g in geraete], None,
                          [g["id"] for g in show.patch.geraete], show.positionen)
    if fehler:
        raise ValueError(" ".join(fehler))
    with show.sperre:
        show.pult.merke_programmer()
        show.pult.programmer.setzen(geraete, neu)


ENCODER_GRENZEN = {"helligkeit": (0.0, 1.0), "pan": (-270.0, 270.0), "tilt": (-135.0, 135.0),
                   "strobo_hz": (0.0, 3.0), "farbton": (None, None), "saettigung": (0.0, 1.0),
                   "zoom": (0.0, 1.0), "fokus": (0.0, 1.0), "iris": (0.0, 1.0), "frost": (0.0, 1.0),
                   "gobo_drehung": (-1.0, 1.0)}
NUR_BEWEGLICH = ("pan", "tilt")
NUR_FARBE = ("farbton", "saettigung")
NUR_STRAHL = ("zoom", "fokus", "iris", "frost")      # nur Geräte, die den Kanal haben
ENCODER_NAMEN = {"zoom": "Zoom", "fokus": "Fokus", "iris": "Iris", "frost": "Frost"}


def _jetzige_farbe(show, geraet_id: str, eintrag: dict) -> tuple:
    """Farbe des Geräts als (r, g, b): aus dem Programmer, sonst wie sie gerade leuchtet, sonst Weiß."""
    if isinstance(eintrag.get("farbe"), str) and ist_farbe(eintrag["farbe"]):
        return lies_farbe(eintrag["farbe"])
    live = show.letzter_zustand.get(geraet_id)
    if live is not None and live.farbe is not None:
        return tuple(max(0.0, min(1.0, x)) for x in live.farbe)
    return (1.0, 1.0, 1.0)


def encoder(show, d, sitzung):
    """Drehregler wie am Pult: ändert einen Wert jedes gewählten Geräts um `delta`, jedes relativ zu seinem
    jetzigen Wert. Helligkeit (0–1), Pan/Tilt (Grad), Strobo (Blitze pro Sekunde), Farbton (Grad im Farbkreis),
    Sättigung (0–1), Zoom/Fokus/Iris/Frost (0–1), Gobo-Drehung (−1 bis 1). Ein Dreh (Bewegungen kurz hintereinander) ist ein Oops-Schritt."""
    attribut = str(d.get("attribut", ""))
    delta = _zahl(d, "delta", -1000, 1000) * (FEINER if d.get("fein") else 1.0)
    if attribut not in ENCODER_GRENZEN:
        raise ValueError(f"Encoder für {attribut!r} gibt es nicht.")
    unten, oben = ENCODER_GRENZEN[attribut]
    with show.sperre:
        geraete = list(show.pult.auswahl)
        if not geraete:
            raise ValueError("Zuerst Geräte auswählen.")
        if attribut in NUR_BEWEGLICH:
            geraete = [g for g in geraete if show.faehigkeiten(show.patch.geraet(g))["beweglich"]]
            if not geraete:
                raise ValueError("In der Auswahl ist kein Moving Head.")
        if attribut in NUR_FARBE:
            geraete = [g for g in geraete if show.faehigkeiten(show.patch.geraet(g))["farbe"]]
            if not geraete:
                raise ValueError("In der Auswahl ist kein Gerät mit Farbe.")
        if attribut in NUR_STRAHL:
            geraete = [g for g in geraete if attribut in show.faehigkeiten(show.patch.geraet(g)).get("strahl", [])]
            if not geraete:
                raise ValueError(f"In der Auswahl hat kein Gerät {ENCODER_NAMEN[attribut]}.")
        if attribut == "gobo_drehung":
            geraete = [g for g in geraete if show.faehigkeiten(show.patch.geraet(g)).get("drehung")]
            if not geraete:
                raise ValueError("In der Auswahl dreht kein Gobo.")
        # Next/Prev und MAtricks: nur wer dran ist. Align verteilt die Drehung nach der Stelle im Fächer.
        stelle = dict(show.pult.ziel(set(geraete)))
        if not stelle:
            raise ValueError("Gerade ist kein passendes Gerät dran (Next/Prev, MAtricks).")
        show.pult.merke_programmer_gleitend(time.monotonic())
        for geraet_id in stelle:
            eintrag = show.pult.programmer.werte.get(geraet_id, {})
            schritt = delta * mx.align_faktor(show.pult.align, stelle[geraet_id])
            if attribut in NUR_FARBE:
                h, sat, v = colorsys.rgb_to_hsv(*_jetzige_farbe(show, geraet_id, eintrag))
                if attribut == "farbton":
                    h = (h + schritt / 360.0) % 1.0
                else:
                    sat = max(0.0, min(1.0, sat + schritt))
                r, g, b = colorsys.hsv_to_rgb(h, sat, v or 1.0)
                show.pult.programmer.setzen([geraet_id], {"farbe": "#%02x%02x%02x" % (round(r * 255), round(g * 255),
                                                                                       round(b * 255))})
                continue
            jetzt = eintrag.get(attribut)
            if jetzt is None:
                live = show.letzter_zustand.get(geraet_id)
                jetzt = getattr(live, attribut, None) if live is not None else None
            if jetzt is None:
                jetzt = 0.0
            neu = max(unten, min(oben, float(jetzt) + schritt))
            werte_neu = {attribut: round(neu, 4)}
            if attribut in ("pan", "tilt"):
                anderer = "tilt" if attribut == "pan" else "pan"
                if anderer not in eintrag:
                    live = show.letzter_zustand.get(geraet_id)
                    wert = getattr(live, anderer, None) if live is not None else None
                    werte_neu[anderer] = round(float(wert or 0.0), 4)
            show.pult.programmer.setzen([geraet_id], werte_neu)


def xy(show, d, sitzung):
    """XY-Feld wie die Kugel am Pult: relativ ziehen (dx = Pan, dy = Tilt, in Grad)."""
    dx, dy = _zahl(d, "dx", -90, 90), _zahl(d, "dy", -90, 90)
    if dx:
        encoder(show, {"attribut": "pan", "delta": dx, "fein": d.get("fein")}, sitzung)
    if dy:
        encoder(show, {"attribut": "tilt", "delta": dy, "fein": d.get("fein")}, sitzung)


def punkt(show, d, sitzung):
    """Punkt auf der Bühne antippen: Die gewählten Köpfe zeigen dorthin (x, y in Metern, Kopfhöhe)."""
    ziel = {"x": _zahl(d, "x", -50, 50), "y": _zahl(d, "y", -50, 50), "z": _zahl({"z": d.get("z", 1.6)}, "z", 0, 10)}
    werte(show, {"werte": {"punkt": ziel}}, sitzung)


def effekt(show, d, sitzung):
    """Form, Phaser (Schritte) oder Verweis auf den Phaser-Pool auf die Auswahl legen (mit den MAtricks des
    Programmers, wenn der Effekt keine eigenen hat)."""
    neu = dict(d.get("effekt") or {})
    if not neu.get("ziel"):
        neu["ziel"] = {"geraete": list(show.pult.auswahl)}
        if show.pult.matricks and "matricks" not in neu:
            neu["matricks"] = dict(show.pult.matricks)
    fehler = pruefe_effekt(neu, show.patch.gruppen(), [g["id"] for g in show.patch.geraete])
    if fehler:
        raise ValueError(" ".join(fehler))
    with show.sperre:
        show.pult.merke_programmer()
        show.pult.programmer.effekt_dazu(neu)


def effekt_weg(show, d, sitzung):
    with show.sperre:
        nummer = int(_zahl(d, "nummer", 0, 99))
        if not 0 <= nummer < len(show.pult.programmer.effekte):
            raise ValueError("Diesen Effekt gibt es nicht.")
        show.pult.merke_programmer()
        del show.pult.programmer.effekte[nummer]


def effekt_aendern(show, d, sitzung):
    """Encoder am laufenden Effekt (Size, Speed, Phase, Width, Wings …). gleitend: ein Dreh = ein Oops-Schritt."""
    felder = d.get("felder")
    if not isinstance(felder, dict) or not felder:
        raise ValueError("Was soll sich am Effekt ändern?")
    with show.sperre:
        neu = show.pult.effekt_aendern(int(_zahl(d, "nummer", 0, 99)), felder,
                                       time.monotonic() if d.get("gleitend") else None)
    return {"effekt": neu}


def pool(show, d, sitzung):
    """Pools wie am Pult: {"art": "phaser"|"matricks"|"macro"|"world"|"filter"|"view", "aktion": "speichern"|
    "abrufen"|"loeschen"|"benennen"|"kopieren"|"verschieben", "nr", "name", "nach", "inhalt"}."""
    art, aktion = str(d.get("art", "")), str(d.get("aktion", ""))
    if art not in POOL_ARTEN:
        raise ValueError(f"Einen Pool {art!r} gibt es nicht.")
    inhalt = d.get("inhalt")
    if inhalt is not None and not isinstance(inhalt, dict):
        raise ValueError("Der Inhalt ist ein Objekt.")
    with show.sperre:
        pult = show.pult
        if aktion == "speichern":
            effekt = d.get("effekt")
            if effekt is not None and not (isinstance(effekt, int) and not isinstance(effekt, bool)):
                raise ValueError("effekt ist die Nummer des Effekts im Programmer.")
            return {"eintrag": pult.pool_speichern(art, d.get("nr"), d.get("name"), inhalt, effekt)}
        if aktion == "abrufen":
            return {"eintrag": pult.pool_abrufen(art, d.get("nr"))}
        if aktion == "loeschen":
            pult.pool_loeschen(art, d.get("nr"))
            return {}
        if aktion == "benennen":
            return {"eintrag": pult.pool_benennen(art, d.get("nr"), str(d.get("name") or ""))}
        if aktion in ("kopieren", "verschieben"):
            return {"eintrag": pult.pool_kopieren(art, d.get("nr"), d.get("nach"), aktion == "verschieben")}
        if aktion == "liste":
            return {"eintraege": pult.pools.liste(art)}
    raise ValueError(f"Unbekannte Pool-Aktion {aktion!r}.")


def makro(show, d, sitzung):
    """Macros: {"nr"} abspielen (wartet es auf Go: weiter), {"stopp": true}, {"aufnahme": nr, "name"} (Record),
    {"aufnahme_ende": true} (speichern), {"aufnahme_verwerfen": true}."""
    with show.sperre:
        pult = show.pult
        if d.get("stopp"):
            pult.makro_stoppen()
            return {}
        if d.get("aufnahme_ende"):
            return {"eintrag": pult.aufnahme_beenden()}
        if d.get("aufnahme_verwerfen"):
            pult.aufnahme_verwerfen()
            return {}
        if d.get("aufnahme") is not None:
            return {"aufnahme": pult.aufnahme_starten(int(_zahl(d, "aufnahme", 1, 999)), d.get("name"))}
        return {"makro": pult.makro_starten(int(_zahl(d, "nr", 1, 999)), time.monotonic())}



def timecode(show, d, sitzung):
    """Timecode: {"nr", "ab_s"} abspielen, {"aufnahme": nr, "name", "ab_s"} aufnehmen, {"aufnahme_ende": true}
    (Record Off: speichern, läuft weiter), {"pause": true}, {"setzen": Sekunden} (springen),
    {"stopp": true} (nimmt er auf: speichern), {"stopp": true, "verwerfen": true}."""
    jetzt = time.monotonic()
    with show.sperre:
        pult = show.pult
        if d.get("stopp"):
            eintrag = pult.timecode_stoppen(jetzt, speichern=not d.get("verwerfen"))
            return {"eintrag": eintrag} if eintrag else {}
        if d.get("pause"):
            return {"pause": pult.timecode_pause(jetzt)}
        if d.get("setzen") is not None:
            pult.timecode_setzen(_zahl(d, "setzen", 0, 3 * 3600), jetzt)
            return {"timecode": pult.timecode.info()}
        if d.get("aufnahme_ende"):
            return {"eintrag": pult.timecode_aufnahme_beenden(jetzt)}
        ab = _zahl(d, "ab_s", 0, 3 * 3600) if d.get("ab_s") is not None else 0.0
        if d.get("aufnahme") is not None:
            return {"timecode": pult.timecode_aufnahme(int(_zahl(d, "aufnahme", 1, 999)), jetzt, d.get("name"), ab)}
        return {"timecode": pult.timecode_starten(int(_zahl(d, "nr", 1, 999)), jetzt, ab)}

def speed(show, d, sitzung):
    """Speed-Master: {"nr", "bpm"|"quelle"|"faktor"|"stopp"|"name"} oder {"nr", "tap": true} oder halb/doppelt."""
    nr = int(_zahl(d, "nr", 1, 5))
    with show.sperre:
        pult = show.pult
        if d.get("tap"):
            pult.speed_tap(nr, time.monotonic())
            return {"speed": pult.speed_info()}
        faktor = d.get("faktor")
        if d.get("halb") or d.get("doppelt"):
            faktor = max(1 / 16, min(16.0, pult.speed[nr].grund * (0.5 if d.get("halb") else 2.0)))
        stopp = d.get("stopp")
        pult.speed_setzen(nr, bpm=d.get("bpm"), quelle=d.get("quelle"), faktor=faktor,
                          stopp=stopp if isinstance(stopp, bool) else None, name=d.get("name"))
        return {"speed": pult.speed_info()}


def matricks(show, d, sitzung):
    """MAtricks im Programmer: {"werte": {...}} setzt, {"weiter": 1|-1} = Next/Prev, {"alle": true} = All,
    {"leeren": true}."""
    with show.sperre:
        if d.get("leeren"):
            return {"matricks": show.pult.matricks_setzen({})}
        if d.get("alle"):
            return {"matricks": show.pult.auswahl_alle()}
        if d.get("weiter"):
            return {"matricks": show.pult.matricks_weiter(1 if float(d["weiter"]) > 0 else -1)}
        werte = d.get("werte")
        if not isinstance(werte, dict):
            raise ValueError("MAtricks: werte fehlen.")
        return {"matricks": show.pult.matricks_setzen(werte, zusammen=bool(d.get("gleitend")))}


def align(show, d, sitzung):
    """Align am Encoder: {"art": "<"|">"|"><"|"<>"|null}."""
    art = d.get("art") or None
    with show.sperre:
        return {"align": show.pult.align_setzen(art if art is None else str(art))}


def leeren(show, d, sitzung):
    """Clear-Taste wie am Pult: 1× Auswahl weg, 2× Programmer leer. {"alles": true}: beides auf einmal."""
    with show.sperre:
        if d.get("alles"):
            return {"stufe": "alles" if show.pult.clear() else ""}
        return {"stufe": show.pult.clear_stufe()}


def blind(show, d, sitzung):
    with show.sperre:
        show.pult.programmer.blind = bool(d.get("an"))


def highlight(show, d, sitzung):
    with show.sperre:
        show.pult.highlight = bool(d.get("an"))


def oops(show, d, sitzung):
    """Oops: {} nimmt den letzten Schritt zurück, {"schritte": 3} die letzten drei (Oops-Liste)."""
    with show.sperre:
        if d.get("schritte") is not None:
            return {"text": show.pult.rueckgaengig_bis(int(_zahl(d, "schritte", 1, 50)))}
        return {"text": show.pult.rueckgaengig()}


def preset(show, d, sitzung):
    with show.sperre:
        show.pult.preset_anwenden(int(_zahl(d, "nummer", 0, 999)))


def preset_speichern(show, d, sitzung):
    nr = d.get("nr")
    if nr is not None and not (isinstance(nr, int) and not isinstance(nr, bool)):
        raise ValueError("nr ist die Nummer im Preset-Pool.")
    with show.sperre:
        show.pult.preset_speichern(str(d.get("name", "")), str(d.get("art", "")), nr)


def kommando(show, d, sitzung):
    """Befehlszeile wie am Pult („Fixture 1 Thru 3 At Full“, „Store Fader 3“)."""
    text = str(d.get("text", ""))[:300]
    return {"antwort": sitzung.befehlszeile.ausfuehren(text)}


# --- Speichern auf Fader (Store, Update, Assign, Label) -----------------------------------

def speichern(show, d, sitzung):
    """Store auf Fader nr. Wahlweise cue_nr (2.5) und art (ueberschreiben/zusammenfuehren/einfuegen)."""
    cue_nr = d.get("cue_nr")
    with show.sperre:
        ergebnis = show.pult.speichern({"fader": _nr(d)}, d.get("art") or None,
                                       cue_nr if isinstance(cue_nr, (int, float)) else None,
                                       str(d.get("cue_name") or "") or None,
                                       _zahl({"z": d.get("zeit_s", 2.0)}, "z", 0, 600))
    sequenz = ergebnis["sequenz"]
    return {"sequenz": sequenz["name"], "cues": len(sequenz["cues"]), "nr": ergebnis["nr"]}


def cue_aendern(show, d, sitzung):
    """Nach Store am iPad: Name, Zeit oder Verzögerung des Cues eintragen ({sequenz, nr, felder})."""
    name, nr = str(d.get("sequenz") or ""), d.get("nr")
    felder = {k: v for k, v in (d.get("felder") or {}).items() if k in ("name", "zeit_s", "verzoegerung_s")}
    if not felder:
        raise ValueError("Nichts zu ändern.")
    if "name" in felder:
        felder["name"] = str(felder["name"])[:60]
    for feld in ("zeit_s", "verzoegerung_s"):
        if feld in felder:
            felder[feld] = _zahl(felder, feld, 0, 600)
    with show.sperre:
        sequenz = show.pult.sequenzen.lesen(name)
        stelle = index_von_nr(sequenz, nr) if sequenz is not None and ist_nr(nr) else None
        if stelle is None:
            raise ValueError("Diesen Cue gibt es nicht mehr.")
        show.pult.cue_aendern(name, stelle + 1, felder)


def update(show, d, sitzung):
    with show.sperre:
        return {"sequenz": show.pult.aktualisieren(_nr(d))["name"]}


def zuweisen(show, d, sitzung):
    nummer = _nr(d)
    with show.sperre:
        if d.get("sequenz"):
            show.pult.zuweisen(nummer, "sequenz", str(d["sequenz"]))
        elif d.get("gruppe"):
            show.pult.zuweisen(nummer, "gruppe", str(d["gruppe"]))
        elif d.get("art") in ("tempo", "automatik"):
            show.pult.zuweisen(nummer, str(d["art"]))
        elif d.get("frei"):
            show.pult.zuweisen(nummer, None)
        else:
            raise ValueError("Was soll auf den Fader? (sequenz, gruppe, art tempo/automatik oder frei)")


def label(show, d, sitzung):
    with show.sperre:
        show.pult.label_setzen(_nr(d), str(d.get("text", "")))


def seite(show, d, sitzung):
    """Fader-Seite wechseln: gilt für alle (Mac, iPad mit gemeinsamer Seite, MIDI)."""
    with show.sperre:
        show.pult.seite_setzen(int(_zahl(d, "seite", 1, SEITEN)))


def seite_name(show, d, sitzung):
    with show.sperre:
        show.pult.seite_benennen(int(_zahl(d, "seite", 1, SEITEN)), str(d.get("name", "")))


def tasten(show, d, sitzung):
    with show.sperre:
        show.pult.tasten_setzen(_nr(d), d.get("tasten") or None)


def exec_farbe(show, d, sitzung):
    with show.sperre:
        show.pult.farbe_setzen(_nr(d), d.get("farbe") or None)


def ablauf_weiter(show, d, sitzung):
    with show.sperre:
        show.ablauf_schalten("weiter", sitzung.name)


def ablauf_zurueck(show, d, sitzung):
    with show.sperre:
        show.ablauf_schalten("zurueck", sitzung.name)


def akku(show, d, sitzung):
    with show.sperre:
        show.ablauf.akku_gewechselt(str(d.get("mikro", "")))


def nachricht(show, d, sitzung):
    show.nachrichten.senden(sitzung.platz, str(d.get("an", "")), d.get("art"), d.get("text"), sitzung.name)


def nachricht_gesehen(show, d, sitzung):
    show.nachrichten.gesehen(int(_zahl(d, "nr", 0, 1e9)), sitzung.platz)


def go_auf_eins_alle(show, d, sitzung):
    """Schalter für alle Fader: Jedes Go wartet auf die nächste Eins im Takt (zweites Go = sofort)."""
    with show.sperre:
        show.pult.einstellung_setzen(go_auf_eins=bool(d.get("an")))


def exec_einstellungen(show, d, sitzung):
    zeit = d.get("aus_zeit_s")
    with show.sperre:
        show.pult.einstellungen_setzen(_nr(d), d.get("mischung") or None,
                                       float(zeit) if isinstance(zeit, (int, float)) else None,
                                       d.get("go_auf_eins") if isinstance(d.get("go_auf_eins"), bool) else None)


# --- Show: Looks, Farben, Halten, Tempo, Songs, Automatik ---------------------------------

def look(show, d, sitzung):
    look_id = str(d.get("id", ""))
    with show.sperre:
        if look_id == "aus":
            show.pult.look_aus(time.monotonic())
        else:
            show.pult.look_druecken(look_id, time.monotonic())


def farben(show, d, sitzung):
    with show.sperre:
        show.pult.farben_setzen(d.get("farbe_1"), d.get("farbe_2"), time.monotonic())


def halten(show, d, sitzung):
    art, an = str(d.get("art", "")), bool(d.get("an", True))
    with show.sperre:
        show.pult.halten_setzen(art, an, time.monotonic())
    (sitzung.halten.add if an else sitzung.halten.discard)(art)


def tap(show, d, sitzung):
    with show.sperre:
        return {"tempo": show.pult.tap(time.monotonic())}


def song(show, d, sitzung):
    aktion = str(d.get("aktion", ""))
    if aktion == "start":
        show.song.starten(str(d.get("name", "")))
    elif aktion == "stopp":
        show.song.stoppen()
    elif aktion == "vor":
        show.song.teil_vor()
    elif aktion == "zurueck":
        show.song.teil_zurueck()
    elif aktion == "los":
        show.song.jetzt_los()
    elif aktion == "vorschlag":
        show.song.vorschlag_starten()
    else:
        raise ValueError(f"Unbekannte Song-Aktion {aktion!r}.")


def automatik(show, d, sitzung):
    with show.sperre:
        if isinstance(d.get("fader"), (int, float)):
            show.pult.fader_setzen(AUTOMATIK_NUMMER, _zahl(d, "fader", 0, 1), time.monotonic())
        else:
            show.automatik_an = bool(d.get("an"))
    show._sitzung_speichern()


def profil(show, d, sitzung):
    show.profil_laden(str(d.get("name", "")))


def followspot(show, d, sitzung):
    with show.sperre:
        if d.get("aus"):
            show.follow_spot.aus()
        else:
            show.follow_spot.setzen(_zahl(d, "x", -50, 50), _zahl(d, "y", -50, 50), d.get("geraete"), d.get("hell"))


def dmx(show, d, sitzung):
    """DMX an/aus vom iPad nur mit ausdrücklicher Bestätigung (Rückfrage auf dem iPad)."""
    if not d.get("bestaetigt"):
        raise ValueError("DMX schalten braucht eine Bestätigung.")
    if d.get("an"):
        from .dmx_ausgabe import EnttecFehler
        try:
            show.ausgabe.einschalten()
        except EnttecFehler as fehler:
            raise ValueError(str(fehler)) from fehler
    else:
        show.ausgabe.ausschalten()


def aufblitzen(show, d, sitzung):
    """Ein Gerät kurz hell (wie Highlight für ein einzelnes Gerät): zum Finden beim Aufbau."""
    geraet_id = str(d.get("geraet", ""))
    if geraet_id not in {g["id"] for g in show.patch.geraete}:
        raise ValueError("Unbekanntes Gerät.")
    with show.sperre:
        show.pult.waehlen([geraet_id], "setzen")
        show.pult.highlight = bool(d.get("an", True))


# --- Licht-Chat (Claude) ------------------------------------------------------------------

def chat(show, d, sitzung):
    """Dauert mit Claude ein paar Sekunden: Der Netz-Server ruft das in einem eigenen Faden auf."""
    text = str(d.get("text", "")).strip()[:2000]
    if not text:
        raise ValueError("Leere Nachricht.")
    show.chat.senden(text)


def chat_vorschau(show, d, sitzung):
    show.chat.vorschau_cue(int(_zahl(d, "cue", 0, 999)))


def chat_programmer(show, d, sitzung):
    show.chat.in_programmer()


def chat_uebernehmen(show, d, sitzung):
    nummer = d.get("fader")
    ergebnis = show.chat.uebernehmen(int(nummer) if nummer else None, str(d.get("name") or "") or None)
    if nummer:
        with show.sperre:
            show.pult.haupt = int(nummer) - 1        # die neue Szene liegt auf den großen Go-Tasten bereit
    return ergebnis


def chat_verwerfen(show, d, sitzung):
    show.chat.verwerfen()


def chat_neu(show, d, sitzung):
    show.chat.neu()


AKTIONEN: dict = {
    # Spielen
    "fader": fader, "taste": taste, "grand": grand, "go_haupt": go_haupt, "goto": goto, "haupt_aus": haupt_aus,
    "haupt_pause": haupt_pause, "haupt_waehlen": haupt_waehlen, "override": override,
    # Programmieren
    "auswahl": auswahl, "werte": werte, "encoder": encoder, "xy": xy, "punkt": punkt, "effekt": effekt,
    "effekt_weg": effekt_weg, "effekt_aendern": effekt_aendern, "pool": pool, "makro": makro, "timecode": timecode, "speed": speed, "matricks": matricks, "align": align,
    "leeren": leeren, "blind": blind, "highlight": highlight, "oops": oops,
    "preset": preset, "preset_speichern": preset_speichern, "kommando": kommando,
    "speichern": speichern, "cue_aendern": cue_aendern, "update": update, "zuweisen": zuweisen, "label": label, "tasten": tasten,
    "seite": seite, "seite_name": seite_name,
    "exec_farbe": exec_farbe, "exec_einstellungen": exec_einstellungen, "go_auf_eins_alle": go_auf_eins_alle,
    "ablauf_weiter": ablauf_weiter, "ablauf_zurueck": ablauf_zurueck, "akku": akku,
    "nachricht": nachricht, "nachricht_gesehen": nachricht_gesehen,
    # Show
    "look": look, "farben": farben, "halten": halten, "tap": tap, "song": song, "automatik": automatik,
    "profil": profil, "followspot": followspot, "dmx": dmx, "aufblitzen": aufblitzen,
    # Chat
    "chat": chat, "chat_vorschau": chat_vorschau, "chat_uebernehmen": chat_uebernehmen, "chat_programmer": chat_programmer,
    "chat_verwerfen": chat_verwerfen, "chat_neu": chat_neu,
}
LANGSAM = {"chat", "chat_uebernehmen", "profil", "dmx", "song"}   # laufen in einem eigenen Faden
# Die anderen Plätze fassen das Licht nicht an: Nachrichten für alle, Funk + Ablauf schaltet dazu den Ablauf weiter
NACHRICHTEN = {"nachricht", "nachricht_gesehen"}
PLATZ_DARF: dict = {"ton": NACHRICHTEN, "monitor": NACHRICHTEN,
                    "funk": NACHRICHTEN | {"ablauf_weiter", "ablauf_zurueck", "akku"}}


def ausfuehren(show, was: str, daten: dict, sitzung: Sitzung) -> Optional[dict]:
    aktion: Optional[Callable] = AKTIONEN.get(was)
    if aktion is None:
        raise ValueError(f"Das darf das iPad nicht ({was!r}).")
    if sitzung.platz != "licht" and was not in PLATZ_DARF.get(sitzung.platz, ()):
        raise PermissionError("Das geht nur am Lichtpult.")
    return aktion(show, daten if isinstance(daten, dict) else {}, sitzung)


def loslassen(show, sitzung: Sitzung) -> None:
    """Verbindung weg: alle Tasten loslassen, die dieses iPad noch hielt (Flash, Weiß voll, Strobo …)."""
    jetzt = time.monotonic()
    with show.sperre:
        for nummer in list(sitzung.flashes):
            try:
                show.pult.flash(nummer, False, jetzt)
            except ValueError:
                pass
        for nummer in list(sitzung.temps):
            try:
                show.pult.temp(nummer, False, jetzt)
            except ValueError:
                pass
        for art in list(sitzung.halten):
            try:
                show.pult.halten_setzen(art, False, jetzt)
            except ValueError:
                pass
    sitzung.flashes.clear()
    sitzung.temps.clear()
    sitzung.halten.clear()
