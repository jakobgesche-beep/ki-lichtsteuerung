"""Der Webserver: Die Oberfläche im Browser spricht nur über diese Datei mit der Show.

Alle Adressen beginnen mit /api. Was geändert wird, läuft durch dieselben
Prüfungen wie alles andere. Es gibt hier keinen Weg an der Prüfung vorbei.
"""
from __future__ import annotations

import asyncio
import logging
import threading
import time
import webbrowser
import xml.etree.ElementTree as ElementTree
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from fastapi import Body, FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .audio import quellen
from .daten import PROJEKT
from .dmx_ausgabe import EnttecFehler
from .farben import FARBNAMEN
from .importe import gdtf, qxf
from .importe.gemeinsam import speichere_import
from .katalog import KatalogFehler
from . import adressierung, checkliste, daten, konzertcheck, showtasten, patchplan, sicherung
from .herkunft import ansicht as werte_mit_herkunft
from . import aktionen
from .befehle import Befehlszeile
from .patch import FUNKTIONS_GRUPPEN, PatchFehler
from .pantilt import gespiegelt
from .probe import akzente_alle
from .profile import pruefe_profil
from .pult import (AUTOMATIK_NUMMER, EFFEKT_ARTEN, EXECUTOR_FARBEN, MISCHUNGEN, SONG_NUMMER, STORE_ARTEN,
                   TASTEN_ARTEN, CueExistiert, pruefe_effekt)
from .szenen import pruefe_werte
from .show import Show

WEB_ORDNER = PROJEKT / "web"
LIVE_BILDER_PRO_SEKUNDE = 40
AUDIO_ENDUNGEN = {".wav", ".flac", ".mp3", ".ogg", ".aiff"}


class Rueckfrage(Exception):
    """Geht nur nach einer Rückfrage („Trotzdem?“). Die Seite fragt nach und schickt es mit "trotz_dmx": true."""


def patch_antwort(show: Show) -> dict:
    """Alles, was die Patch-Seite anzeigt."""
    probleme = show.patch.probleme()
    rot = {g for p in probleme for g in p["geraete"]}
    geraete = []
    for geraet in show.patch.geraete:
        typ = show.patch.typ(geraet)
        kanalzahl = show.patch.kanalzahl(geraet)
        geraete.append({
            **geraet, "kanalzahl": kanalzahl, "letzte_adresse": geraet["adresse"] + kanalzahl - 1,
            "typ_name": f"{typ.daten['hersteller']} {typ.daten['name']}",
            "handbuch_geprueft": typ.daten.get("handbuch_geprueft", False),
            "ort": show.buehne.geraet(geraet["id"]) or {}, "problem": geraet["id"] in rot,
            "adresse_einstellen": adressierung.info_fuer(typ.daten),
        })
    return {"geraete": geraete, "probleme": probleme,
            "warnungen": show.patch.traverse_warnungen(show.buehne),
            "gruppen": sorted(set(FUNKTIONS_GRUPPEN) | set(show.patch.gruppen()))}


def geraet_faehigkeiten(show: Show, geraet: dict) -> dict:
    """Was die Bedienung zu einem Gerät wissen muss, damit sie nur Passendes anbietet."""
    return show.faehigkeiten(geraet)


def erstelle_app(show: Optional[Show] = None) -> FastAPI:
    show = show or Show()
    befehlszeile = Befehlszeile(show)
    app = FastAPI(title="Lichtsteuerung Technik-AG")
    app.state.show = show
    show.fernbedienung.station_app = app          # zweiter Laptop / iPad-Feld: dieselbe Oberfläche über den Netz-Port
    app.router.add_event_handler("startup", show.start)
    app.router.add_event_handler("shutdown", show.stopp)

    @app.middleware("http")
    async def nur_eigene_seite(anfrage: Request, weiter):
        """Fremde Webseiten dürfen die Show nicht fernsteuern."""
        herkunft = anfrage.headers.get("origin")
        if (anfrage.method != "GET" and herkunft
                and urlparse(herkunft).netloc != anfrage.headers.get("host")):
            return JSONResponse({"fehler": "Anfrage von fremder Seite."}, status_code=403)
        return await weiter(anfrage)

    @app.exception_handler(PatchFehler)
    @app.exception_handler(KatalogFehler)
    @app.exception_handler(ValueError)
    async def fehler_als_meldung(_anfrage, fehler):
        return JSONResponse({"fehler": str(fehler)}, status_code=400)

    @app.exception_handler(CueExistiert)
    async def store_frage(_anfrage, frage):
        # Store auf einen vorhandenen Cue: Die Seite fragt, wie (Zusammenführen/Überschreiben/Davor einfügen)
        return JSONResponse({"fehler": str(frage), "store_frage": {"sequenz": frage.sequenz, "nr": frage.nr,
                                                                     "arten": STORE_ARTEN}}, status_code=409)

    @app.exception_handler(Rueckfrage)
    async def rueckfrage_stellen(_anfrage, frage):
        # Die Seite fragt nach (api.js) und schickt dasselbe mit "trotz_dmx": true noch einmal
        return JSONResponse({"fehler": str(frage), "rueckfrage": str(frage)}, status_code=409)

    def bei_dmx_an_nachfragen(auftrag: dict, was: str) -> None:
        """Proben-Wiedergabe ersetzt den Ton-Eingang durch die Aufnahme (die Automatik reagiert dann auf die
        Aufnahme). Mit DMX an wäre das mitten in der Show auf der echten Bühne – also erst nachfragen."""
        if show.ausgabe.eingeschaltet and auftrag.get("trotz_dmx") is not True:
            raise Rueckfrage(f"DMX ist an: {was} Der Ton-Eingang wird dabei durch die Aufnahme ersetzt. "
                             "Mitten in der Show nicht machen. Trotzdem starten?")

    # --- Katalog ---------------------------------------------------------

    @app.get("/api/katalog")
    def katalog_suche(suche: str = ""):
        return {"geraete": show.katalog.suche(suche), "gesamt": len(show.katalog.typen)}

    @app.get("/api/katalog/{hersteller}/{geraet}")
    def katalog_eintrag(hersteller: str, geraet: str):
        daten_typ = show.katalog.typ(f"{hersteller}/{geraet}").daten
        return {**daten_typ, "adresse_einstellen": adressierung.info_fuer(daten_typ)}

    @app.post("/api/katalog")
    def katalog_speichern(eintrag: dict = Body(...)):
        return show.katalog.speichere_eigenen(eintrag).kurzinfo()

    @app.post("/api/katalog/importieren")
    async def katalog_importieren(anfrage: Request, name: str):
        """Nimmt eine .qxf- oder .gdtf-Datei entgegen."""
        endung = Path(name).suffix.lower()
        inhalt = await anfrage.body()
        try:
            if endung == ".qxf":
                eintrag = qxf.wandle(inhalt)
            elif endung == ".gdtf":
                eintrag = gdtf.wandle(inhalt)
            else:
                raise ValueError("Bitte eine .qxf- oder .gdtf-Datei wählen.")
        except ElementTree.ParseError as fehler:
            raise ValueError(f"Die Datei lässt sich nicht lesen: {fehler}") from fehler
        typ_id = speichere_import(eintrag, show.pfade.katalog)
        show.katalog.neu_laden()
        return {"id": typ_id}

    # --- Patch -----------------------------------------------------------

    @app.get("/api/patch")
    def patch_lesen():
        return patch_antwort(show)

    @app.get("/api/patch/naechste_freie")
    def patch_naechste_freie(kanaele: int):
        return {"adresse": show.patch.naechste_freie(kanaele)}

    @app.post("/api/patch")
    def patch_hinzufuegen(auftrag: dict = Body(...)):
        neue = show.patch.hinzufuegen(
            auftrag["typ"], auftrag["modus"], int(auftrag.get("anzahl", 1)), auftrag["name"],
            start=auftrag.get("start"), gruppen=auftrag.get("gruppen", []))
        ort = auftrag.get("ort", "boden")
        for nummer, geraet in enumerate(neue):
            platz = show.buehne.ort_vorschlag(ort, nummer, len(neue))
            if auftrag.get("montage"):
                platz["montage"] = auftrag["montage"]
            show.buehne.setze_geraet(geraet["id"], platz)
        speichern(show)
        return patch_antwort(show)

    @app.patch("/api/patch/{geraet_id}")
    def patch_aendern(geraet_id: str, aenderung: dict = Body(...)):
        ort = aenderung.pop("ort", None)
        erlaubt = {k: aenderung[k] for k in ("name", "adresse", "modus", "gruppen") if k in aenderung}
        show.patch.aendern(geraet_id, **erlaubt)
        if isinstance(ort, str):
            # Nur der Ort wurde gewählt: Das Programm hängt das Gerät passend hin.
            alter_ort = (show.buehne.geraet(geraet_id) or {}).get("ort")
            show.buehne.setze_geraet(geraet_id, show.buehne.ort_vorschlag(ort, 0, 1))
            show.buehne.verteilen(ort)
            if alter_ort and alter_ort != ort:
                show.buehne.verteilen(alter_ort)
        elif ort:
            show.buehne.setze_geraet(geraet_id, ort)
        speichern(show)
        return patch_antwort(show)

    @app.post("/api/patch/{geraet_id}/tausch")
    def patch_tausch(geraet_id: str, auftrag: dict = Body(...)):
        show.patch.tauschen(geraet_id, auftrag["typ"], auftrag["modus"])
        speichern(show)
        return patch_antwort(show)

    @app.delete("/api/patch/{geraet_id}")
    def patch_entfernen(geraet_id: str):
        show.patch.entfernen(geraet_id)
        show.buehne.entferne_geraet(geraet_id)
        speichern(show)
        return patch_antwort(show)

    # --- DMX-Test ---------------------------------------------------------

    @app.post("/api/dmxtest")
    def dmx_test(auftrag: dict = Body(...)):
        """Ein Gerät einzeln an, oder rohe Kanalwerte setzen. Leer beendet den Test."""
        kanaele = {int(k): int(v) for k, v in auftrag.get("kanaele", {}).items()}
        for kanal, wert in kanaele.items():
            if not 1 <= kanal <= 512 or not 0 <= wert <= 255:
                raise ValueError("Kanal 1 bis 512, Wert 0 bis 255.")
        geraet = auftrag.get("geraet")
        if geraet is not None:
            show.patch.geraet(geraet)
        bewegen = auftrag.get("bewegen")
        if bewegen is not None:
            bewegen = tuple(int(k) if k else 0 for k in bewegen[:2])
            if not all(0 <= k <= 512 for k in bewegen):
                raise ValueError("Kanal 1 bis 512.")
        show.test_setzen(geraet, kanaele, nur=bool(auftrag.get("nur")), bewegen=bewegen)
        return {"bild": list(show.baue_bild()), "meldungen": show.meldungen, "nur": show.test_nur}

    @app.get("/api/strobos")
    def strobos():
        """Alle gepatchten Geräte mit Strobo-Kanal, und ob ihr Tempo bekannt ist."""
        ergebnis = []
        for geraet in show.patch.geraete:
            art = show.strobo_art(geraet)
            if art:
                typ = show.patch.typ(geraet)
                ergebnis.append({"id": geraet["id"], "name": geraet["name"], "adresse": geraet["adresse"],
                                 "eingemessen": art == "eingemessen", "art": art,
                                 "rein": "Strobo" in show.patch.gruppen_von(geraet) or art == "software",
                                 "zuruecknehmbar": bool(typ.daten.get("basis") or typ.id.endswith("-eingemessen")),
                                 "hinweis": typ.daten.get("_hinweis", "")})
        # Echte Strobos zuerst: Sonst ist ein Scheinwerfer mit Shutter-Strobo vorausgewählt.
        ergebnis.sort(key=lambda g: not g["rein"])
        return {"strobos": ergebnis}

    @app.post("/api/strobos/{geraet_id}/zuruecksetzen")
    def strobo_zuruecksetzen(geraet_id: str):
        return show.strobo_zuruecksetzen(geraet_id)

    @app.post("/api/strobos/{geraet_id}/blitzen")
    def strobo_blitzen(geraet_id: str, auftrag: dict = Body(...)):
        if auftrag.get("bestaetigt") is not True:
            raise ValueError("Bitte zuerst bestätigen: Lehrkraft dabei, niemand im Raum reagiert empfindlich auf Blitzlicht.")
        show.strobo_einmessen(geraet_id, int(auftrag["wert"]))
        return {"sekunden": 3}

    @app.post("/api/strobos/{geraet_id}/auswerten")
    def strobo_auswerten(geraet_id: str, auftrag: dict = Body(...)):
        return show.strobo_auswerten(geraet_id, auftrag["messungen"])

    @app.get("/api/dmx")
    def dmx_status():
        return {**show.ausgabe.status(), "enttec_gefunden": show.ausgabe.enttec_gefunden(),
                "bild": list(show.letztes_bild)}

    @app.post("/api/dmx/ein")
    def dmx_ein():
        try:
            show.ausgabe.einschalten()
        except EnttecFehler as fehler:
            raise ValueError(str(fehler)) from fehler
        return {"eingeschaltet": True}

    @app.post("/api/dmx/aus")
    def dmx_aus():
        show.ausgabe.ausschalten()
        return {"eingeschaltet": False}

    @app.post("/api/dmx/art")
    def dmx_art(auftrag: dict = Body(...)):
        """Enttec-Art von Hand: auto, open (Open DMX) oder pro (DMX USB Pro). Gilt nur auf diesem Rechner."""
        art = str(auftrag.get("art", "auto"))
        try:
            show.ausgabe.art_setzen(art)
        except EnttecFehler as fehler:
            raise ValueError(str(fehler)) from fehler
        daten.schreibe_json(show.pfade.wurzel / "daten" / "dmx.json", {"art": art})
        return {**show.ausgabe.status(), "enttec_gefunden": show.ausgabe.enttec_gefunden()}

    # --- Override-Tasten ----------------------------------------------------

    # --- iPad-Pult: Koppeln und Netz-Server (nur vom MacBook aus) ---------------------------

    # --- X32 übers Netzwerk (nur lesen) ---------------------------------------------------

    @app.get("/api/x32")
    def x32_lesen():
        return show.x32.zustand()

    @app.post("/api/x32")
    def x32_einstellen(auftrag: dict = Body(...)):
        """{"ip": "192.168.1.20", "rollen": {"funk": [5, 6], "rednerpult": [17], "band": [1, 2]}} – beides geht auch einzeln."""
        show.x32.einstellen(auftrag.get("ip"), auftrag.get("rollen"))
        if show.x32.ip:
            show.x32.starten()
        return show.x32.zustand()

    @app.post("/api/x32/suchen")
    def x32_suchen():
        """Sucht X32 im Netz (Antwort nach etwa 1 Sekunde)."""
        return {"gefunden": show.x32.suchen(), "gesperrt": show.x32.gesperrt,
                "sperre_text": show.x32.zustand()["sperre_text"]}

    @app.get("/api/netz")
    def netz_zustand():
        return show.fernbedienung.ipad_zustand()

    @app.post("/api/netz/koppeln")
    def netz_koppeln(auftrag: dict = Body(default={})):
        return show.fernbedienung.ipad_koppeln(str((auftrag or {}).get("rolle") or "ipad"))

    @app.post("/api/netz/fenster_zu")
    def netz_fenster_zu():
        show.fernbedienung.kopplung.fenster_schliessen()
        return show.fernbedienung.ipad_zustand()

    @app.post("/api/netz/entfernen")
    def netz_entfernen(auftrag: dict = Body(...)):
        if auftrag.get("alle"):
            show.fernbedienung.kopplung.alle_entfernen()
        else:
            show.fernbedienung.kopplung.entfernen(int(auftrag.get("nummer", -1)))
        return show.fernbedienung.ipad_zustand()

    @app.post("/api/netz/beim_start")
    def netz_beim_start(auftrag: dict = Body(...)):
        show.fernbedienung.beim_start_setzen(bool(auftrag.get("an")))
        return show.fernbedienung.ipad_zustand()

    @app.post("/api/netz/an")
    def netz_an():
        show.fernbedienung.einschalten()
        return show.fernbedienung.ipad_zustand()

    @app.post("/api/netz/aus")
    def netz_aus():
        show.fernbedienung.ausschalten(merken=True)
        return show.fernbedienung.ipad_zustand()

    @app.post("/api/override/{taste}")
    def override(taste: str):
        with show.sperre:
            show.overrides.umschalten(taste)
        return vars(show.overrides)

    # --- Profile -----------------------------------------------------------

    @app.get("/api/profile")
    def profile_lesen():
        return {"namen": show.profile.namen(), "aktiv": show.profil["name"]}

    @app.get("/api/profile/{name}")
    def profil_lesen(name: str):
        return show.profile.laden(name)

    @app.post("/api/profile/{name}/laden")
    def profil_laden(name: str):
        show.profil_laden(name)
        return {"aktiv": show.profil["name"]}

    @app.post("/api/profile")
    def profil_speichern(profil: dict = Body(...)):
        fehler = pruefe_profil(profil, show.patch.gruppen())
        if fehler:
            raise ValueError(" ".join(fehler))
        show.profile.speichern(profil)
        return {"name": profil["name"], "neu_geladen": show.profil_gespeichert(profil["name"])}

    # --- Profil-Entwürfe (Vorschau, dann Übernehmen) -------------------------

    @app.post("/api/vorschau")
    def vorschau_setzen(auftrag: dict = Body(...)):
        """Zeigt einen Entwurf nur in der Vorschau. Nichts wird gesendet oder gespeichert."""
        return {"meldungen": show.vorschau.entwurf_setzen(auftrag["art"], auftrag["inhalt"])}

    @app.delete("/api/vorschau")
    def vorschau_verwerfen():
        show.vorschau.verwerfen()
        return {}

    @app.post("/api/vorschau/uebernehmen")
    def vorschau_uebernehmen():
        return {"name": show.vorschau.uebernehmen()}

    # --- Pult: Programmer, Sequenzen, Executoren ----------------------------

    @app.get("/api/pult")
    def pult_lesen():
        return {"geraete": [geraet_faehigkeiten(show, g) for g in show.patch.geraete],
                "gruppen": show.patch.gruppen(), "eigene_gruppen": list(show.patch.eigene_gruppen),
                "positionen": list(show.positionen),
                "farben": list(FARBNAMEN), "effekte": EFFEKT_ARTEN,
                "sequenzen": show.pult.sequenzen.namen(), "status": show.pult.status(),
                "executor_farben": list(EXECUTOR_FARBEN), "tasten_arten": TASTEN_ARTEN, "mischungen": MISCHUNGEN}

    @app.get("/api/werte")
    def werte_ansicht():
        """Werte-Ansicht: jedes Gerät mit seinen Werten und woher sie kommen (Fader, Programmer, Automatik …)."""
        with show.sperre:
            return werte_mit_herkunft(show, time.monotonic())

    # --- Positionen einmessen und Follow-Spot ----------------------------------

    @app.get("/api/positionen")
    def positionen_lesen():
        roh = daten.lese_json_sicher(show.pfade.positions, {}) or {}
        return {"positionen": show.positionen, "platzhalter": bool(roh.get("platzhalter")),
                "buehne": show.buehne.daten.get("buehne"),
                "koepfe": [{"id": g["id"], "name": g["name"]} for g in show.follow_spot.moegliche()],
                "ausrichtung": ausrichtung(), "einmessen": show.einmessen.zustand()}

    @app.post("/api/positionen")
    def positionen_speichern(auftrag: dict = Body(...)):
        show.positionen_setzen(auftrag.get("positionen") or {})
        return positionen_lesen()

    def ausrichtung() -> list:
        """Wie jeder Moving Head hängt: Drehung (Vorderseite) und ob Pan oder Tilt am Gerät andersherum laufen."""
        koepfe = []
        for g in show.follow_spot.moegliche():
            ort = show.buehne.geraet(g["id"]) or {}
            koepfe.append({"id": g["id"], "name": g["name"], "montage": ort.get("montage", "stehend"),
                           "drehung_grad": round(float(ort.get("drehung_grad", 0.0))) % 360,
                           "pan_umkehren": bool(ort.get("pan_umkehren")), "tilt_umkehren": bool(ort.get("tilt_umkehren"))})
        return koepfe

    @app.post("/api/ausrichtung/{geraet_id}")
    def ausrichtung_aendern(geraet_id: str, auftrag: dict = Body(...)):
        """Kopf zeigt falsch herum: um 180° oder 90° drehen, links/rechts oder oben/unten tauschen.
        Gilt sofort (jedes Zielen liest den Ort neu) und wird in stage.json gespeichert."""
        if geraet_id not in {k["id"] for k in ausrichtung()}:
            raise ValueError("Diesen Moving Head gibt es nicht (oder er hat keinen Ort auf der Bühne).")
        ort = show.buehne.geraet(geraet_id)
        aktion = str(auftrag.get("aktion", ""))
        with show.sperre:
            if aktion in ("drehen180", "drehen90"):
                schritt = 180 if aktion == "drehen180" else 90
                show.buehne.setze_geraet(geraet_id, {"drehung_grad": (round(float(ort.get("drehung_grad", 0.0))) + schritt) % 360})
            elif aktion in ("pan_tauschen", "tilt_tauschen"):
                feld = "pan_umkehren" if aktion == "pan_tauschen" else "tilt_umkehren"
                show.buehne.setze_geraet(geraet_id, {feld: not bool(ort.get(feld))})
            elif aktion in ("spiegeln_x", "spiegeln_y"):
                # In echt links/rechts (oder vorne/hinten) verkehrt: nur im Programm spiegeln (Drehung + Pan umkehren)
                show.buehne.setze_geraet(geraet_id, gespiegelt(ort, aktion[-1]))
                logging.info("Ausrichtung %s: %s", geraet_id, "links/rechts gespiegelt" if aktion == "spiegeln_x"
                             else "vorne/hinten gespiegelt")
            else:
                raise ValueError("Unbekannte Änderung.")
            show.buehne.speichern()
        return {"koepfe": ausrichtung()}

    @app.post("/api/ausrichtung_test")
    def ausrichtung_test(auftrag: dict = Body(...)):
        """Ausrichtung prüfen: „links“ = jeder Kopf ein Stück nach links (vom Publikum aus), „hinten“ = ein Stück nach
        hinten, „mitte“ = alle auf die Bühnenmitte, „aus“ = Test vorbei. Weiß, volle Helligkeit (DMX muss an sein)."""
        richtung = str(auftrag.get("richtung", ""))
        with show.sperre:
            masse = show.buehne.daten.get("buehne", {"breite_m": 8.0, "tiefe_m": 5.0, "hoehe_kante_m": 0.8})
            if richtung == "aus":
                show.follow_spot.aus()
            elif richtung == "mitte":
                show.follow_spot.setzen(0.0, masse["tiefe_m"] / 2)
            elif richtung in ("links", "hinten"):
                ziele = {}
                for g in show.follow_spot.moegliche():
                    ort = show.buehne.geraet(g["id"])
                    y = max(0.5, min(masse["tiefe_m"] - 0.5, float(ort["y"])))      # nie Richtung Publikum
                    boden = masse["hoehe_kante_m"]
                    z = boden if ort.get("montage") == "haengend" else boden + 1.6
                    ziele[g["id"]] = (float(ort["x"]) - 2.0, y, z) if richtung == "links" else (float(ort["x"]), y + 2.0, z)
                show.follow_spot.einzeln_setzen(ziele)
            else:
                raise ValueError("Unbekannter Test.")
        return {"test": None if richtung == "aus" else richtung, "dmx_ein": bool(show.ausgabe.eingeschaltet)}

    @app.post("/api/einmessen/{aktion}")
    def einmessen(aktion: str, auftrag: dict = Body(default={})):
        """Einen Kopf einmessen: start, hinfahren, schubsen, merken, ausrechnen, uebernehmen, ende."""
        e = show.einmessen
        with show.sperre:
            if aktion == "start":
                e.starten(str(auftrag.get("geraet", "")))
            elif aktion == "hinfahren":
                e.hinfahren(str(auftrag.get("position", "")))
            elif aktion == "schubsen":
                e.schubsen(float(auftrag.get("pan", 0)), float(auftrag.get("tilt", 0)))
            elif aktion == "merken":
                e.merken()
            elif aktion == "ausrechnen":
                e.ausrechnen()
            elif aktion == "uebernehmen":
                e.uebernehmen()
            elif aktion == "ende":
                e.beenden()
            else:
                raise ValueError("Unbekannte Aktion.")
        return e.zustand()

    @app.post("/api/followspot")
    def follow_spot(auftrag: dict = Body(...)):
        """Follow-Spot: Köpfe zeigen auf diesen Punkt (Meter, Kopfhöhe). Ohne Geräte: alle Moving Heads."""
        with show.sperre:
            show.follow_spot.setzen(float(auftrag["x"]), float(auftrag["y"]), auftrag.get("geraete"), auftrag.get("hell"))
        return show.follow_spot.zustand()

    @app.post("/api/followspot/aus")
    def follow_spot_aus():
        with show.sperre:
            show.follow_spot.aus()
        return show.follow_spot.zustand()

    # --- Eigene Gruppen und Presets (wie bei grandMA) -------------------------

    @app.post("/api/gruppen")
    def gruppe_speichern(auftrag: dict = Body(...)):
        """Die Auswahl (oder die genannten Geräte) als eigene Gruppe speichern, zum Beispiel "Front links"."""
        with show.sperre:
            show.patch.eigene_gruppe_speichern(str(auftrag.get("name", "")),
                                               list(auftrag.get("geraete") or show.pult.auswahl))
        return {"gruppen": show.patch.gruppen(), "eigene_gruppen": list(show.patch.eigene_gruppen)}

    @app.delete("/api/gruppen/{name}")
    def gruppe_loeschen(name: str):
        with show.sperre:
            show.patch.eigene_gruppe_loeschen(name)
        return {"gruppen": show.patch.gruppen(), "eigene_gruppen": list(show.patch.eigene_gruppen)}

    @app.post("/api/presets")
    def preset_speichern(auftrag: dict = Body(...)):
        """Store Preset: Werte einer Art (Dimmer, Position, Farbe, Gobo, Strahl) aus dem Programmer.
        {"name", "art", "nr"?} – mit nr auf diesen Platz im Pool (überschreibt)."""
        nr = auftrag.get("nr")
        if nr is not None and not (isinstance(nr, int) and not isinstance(nr, bool)):
            raise ValueError("nr ist die Nummer im Preset-Pool.")
        with show.sperre:
            show.pult.preset_speichern(str(auftrag.get("name", "")), str(auftrag.get("art", "")), nr)
        return show.pult.status()

    @app.post("/api/presets/{nummer}/update")
    def preset_update(nummer: int):
        """Update Preset: die Werte im Programmer kommen ins Preset; alle Cues mit dem Preset ändern sich mit."""
        with show.sperre:
            if not 0 <= nummer < len(show.pult.presets):
                raise ValueError("Dieses Preset gibt es nicht.")
            p = show.pult.presets[nummer]
            show.pult.preset_update(p["art"], p["nr"])
        return show.pult.status()

    @app.post("/api/presets/{nummer}/anwenden")
    def preset_anwenden(nummer: int):
        with show.sperre:
            show.pult.preset_anwenden(nummer)
        return show.pult.status()

    @app.delete("/api/presets/{nummer}")
    def preset_loeschen(nummer: int):
        with show.sperre:
            show.pult.preset_loeschen(nummer)
        return show.pult.status()

    @app.post("/api/auswahl")
    def auswahl(auftrag: dict = Body(...)):
        geraete = list(auftrag.get("geraete", []))
        if "gruppe" in auftrag:
            geraete = [g["id"] for g in show.patch.in_gruppe(auftrag["gruppe"])]
        with show.sperre:
            show.pult.waehlen(geraete, auftrag.get("art", "setzen"))
        return show.pult.status()

    @app.post("/api/befehl")
    def befehl(auftrag: dict = Body(...)):
        if auftrag.get("sequenz"):
            befehlszeile.sequenz = auftrag["sequenz"]
        try:
            return {"antwort": befehlszeile.ausfuehren(str(auftrag.get("text", ""))), "status": show.pult.status()}
        except (ValueError, KatalogFehler, PatchFehler) as fehler:
            return JSONResponse({"fehler": str(fehler)}, status_code=400)

    mac_sitzung = aktionen.Sitzung(show, "Mac", "licht")

    @app.post("/api/aktion/{was}")
    def aktion(was: str, auftrag: dict = Body(default={})):
        """Dieselben Pult-Aktionen wie am iPad (Pools, Speed-Master, MAtricks, Effekt-Encoder …), vom Mac aus."""
        ergebnis = aktionen.ausfuehren(show, was, auftrag, mac_sitzung) or {}
        with show.sperre:
            return {**ergebnis, "status": show.pult.status()}

    @app.get("/api/pools")
    def pools_lesen():
        """Alle Pools (Phaser, MAtricks, Macros, Worlds, Filter, Views) und die eingebauten Formen."""
        from .phaser import FORM_GRUPPEN, RICHTUNGEN, UEBERGAENGE
        with show.sperre:
            return {"pools": show.pult.pools.zustand(), "formen": FORM_GRUPPEN, "form_namen": EFFEKT_ARTEN,
                    "richtungen": RICHTUNGEN, "uebergaenge": UEBERGAENGE, "speed": show.pult.speed_info()}

    @app.get("/api/ansicht")
    def ansicht_lesen(bildschirm: str = "mac"):
        """Das Fenster-Feld eines Bildschirms, wie es zuletzt war (None: noch nie eingerichtet). „mac“ = MacBook,
        „station“ = zweiter Laptop, „ipad“ = Reiter Feld am iPad."""
        with show.sperre:
            return {"ansicht": show.pult.ansicht_von(bildschirm)}

    @app.post("/api/ansicht")
    def ansicht_speichern(auftrag: dict = Body(...), bildschirm: str = "mac"):
        with show.sperre:
            return {"ansicht": show.pult.ansicht_setzen(auftrag, bildschirm)}

    @app.get("/api/phaser/vorschau/{nummer}")
    def phaser_vorschau(nummer: int):
        """Phaser-Editor: eine Runde des Effekts nummer im Programmer, je Gerät Pan, Tilt, Helligkeit, Farbe."""
        with show.sperre:
            return show.pult.effekt_vorschau(nummer)

    @app.post("/api/programmer/encoder")
    def programmer_encoder(auftrag: dict = Body(...)):
        """Drehregler am Mac (wie am iPad): {"attribut": "helligkeit|pan|tilt|strobo_hz|farbton|saettigung",
        "delta": Zahl, "fein": bool}. Jedes gewählte Gerät ändert sich relativ zu seinem Wert."""
        aktionen.encoder(show, auftrag, None)
        with show.sperre:
            return show.pult.status()

    @app.post("/api/programmer/werte")
    def programmer_werte(auftrag: dict = Body(...)):
        geraete, werte = auftrag.get("geraete") or show.pult.ziel_geraete(), auftrag.get("werte", {})
        if not geraete:
            raise ValueError("Zuerst Geräte auswählen.")
        fehler = pruefe_werte([{"geraet": g, **werte} for g in geraete], None,
                              [g["id"] for g in show.patch.geraete], show.positionen)
        if fehler:
            raise ValueError(" ".join(fehler))
        with show.sperre:
            show.pult.merke_programmer()
            show.pult.programmer.setzen(geraete, werte)
        return show.pult.status()

    @app.post("/api/programmer/effekt")
    def programmer_effekt(effekt: dict = Body(...)):
        if not effekt.get("ziel"):
            effekt["ziel"] = {"geraete": list(show.pult.auswahl)}
        fehler = pruefe_effekt(effekt, show.patch.gruppen(), [g["id"] for g in show.patch.geraete])
        if fehler:
            raise ValueError(" ".join(fehler))
        with show.sperre:
            show.pult.merke_programmer()
            show.pult.programmer.effekt_dazu(effekt)
        return show.pult.status()

    @app.delete("/api/programmer/effekt/{nummer}")
    def programmer_effekt_weg(nummer: int):
        with show.sperre:
            show.pult.merke_programmer()
            del show.pult.programmer.effekte[nummer]
        return show.pult.status()

    @app.post("/api/programmer/leeren")
    def programmer_leeren():
        with show.sperre:
            show.pult.clear()
        return show.pult.status()

    @app.post("/api/programmer/blind")
    def programmer_blind(auftrag: dict = Body(...)):
        with show.sperre:
            show.pult.programmer.blind = bool(auftrag.get("an"))
        return show.pult.status()

    @app.post("/api/automatik")
    def automatik(auftrag: dict = Body(...)):
        """{"an": true/false} fährt den Automatik-Fader auf 100 % / 0, {"fader": 0.4} stellt ihn genau."""
        with show.sperre:
            if isinstance(auftrag.get("fader"), (int, float)):
                show.pult.fader_setzen(AUTOMATIK_NUMMER, float(auftrag["fader"]), time.monotonic())
            else:
                show.automatik_an = bool(auftrag.get("an"))
        show._sitzung_speichern()
        return {"automatik": show.automatik_an, "fader": round(show.pult.automatik_executor().fader, 3)}

    # --- Licht-Chat: Vorschlag nur in der Vorschau, gespeichert erst bei Übernehmen ---------

    @app.get("/api/chat")
    def chat_lesen():
        return show.chat.status()

    @app.post("/api/chat")
    def chat_senden(auftrag: dict = Body(...)):
        """Dauert mit Claude ein paar Sekunden. Die Show läuft in der Zeit ganz normal weiter."""
        return show.chat.senden(str(auftrag.get("text", "")))

    @app.post("/api/chat/neu")
    def chat_neu():
        show.chat.neu()
        return show.chat.status()

    @app.post("/api/chat/vorschau")
    def chat_vorschau(auftrag: dict = Body(...)):
        show.chat.vorschau_cue(int(auftrag.get("cue", 0)))
        return show.chat.status()

    # --- Show-Ablauf (für alle Plätze) ---------------------------------------------------

    @app.get("/api/ablauf")
    def ablauf_lesen():
        return {**show.ablauf.zustand(), "setlist": show.song.setlist(), "seiten_namen": show.pult.seiten_namen}

    @app.post("/api/ablauf")
    def ablauf_speichern(auftrag: dict = Body(...)):
        with show.sperre:
            show.ablauf.punkte_setzen(auftrag.get("punkte"))
        return ablauf_lesen()

    @app.post("/api/ablauf/setlist")
    def ablauf_aus_setlist():
        with show.sperre:
            anzahl = show.ablauf.aus_setlist(show.song.setlist())
        return {**ablauf_lesen(), "neu": anzahl}

    @app.post("/api/ablauf/schalten")
    def ablauf_schalten(auftrag: dict = Body(...)):
        """{"wohin": "weiter" | "zurueck" | Nummer ab 0 (-1 = vor dem Anfang)}"""
        wohin = auftrag.get("wohin")
        if wohin not in ("weiter", "zurueck") and not (isinstance(wohin, int) and not isinstance(wohin, bool)):
            raise ValueError("Wohin im Ablauf? weiter, zurueck oder eine Nummer.")
        with show.sperre:
            show.ablauf_schalten(wohin, "MacBook")
        return ablauf_lesen()

    @app.post("/api/ablauf/licht_folgen")
    def ablauf_licht_folgen(auftrag: dict = Body(...)):
        with show.sperre:
            show.ablauf.licht_folgen_setzen(bool(auftrag.get("an")))
        return ablauf_lesen()

    @app.post("/api/ablauf/akku")
    def ablauf_akku(auftrag: dict = Body(...)):
        with show.sperre:
            show.ablauf.akku_gewechselt(str(auftrag.get("mikro", "")))
        return ablauf_lesen()

    @app.post("/api/nachricht")
    def nachricht_senden(auftrag: dict = Body(...)):
        """Kurznachricht vom MacBook (Platz Licht): {"an": "ton" | … | "alle", "art": "achtung" | … oder "text": "…"}"""
        show.nachrichten.senden("licht", str(auftrag.get("an", "")), auftrag.get("art"), auftrag.get("text"), "MacBook")
        return show.nachrichten.stand()

    @app.post("/api/nachricht/gesehen")
    def nachricht_gesehen(auftrag: dict = Body(...)):
        show.nachrichten.gesehen(int(auftrag.get("nr", 0)), "licht")
        return show.nachrichten.stand()

    @app.post("/api/chat/programmer")
    def chat_programmer():
        """Den gezeigten Cue des Vorschlags in den Programmer: anpassen, dann Store und Fader-Taste."""
        ergebnis = show.chat.in_programmer()
        return {**show.chat.status(), "ergebnis": ergebnis, "pult": show.pult.status()}

    @app.post("/api/chat/uebernehmen")
    def chat_uebernehmen(auftrag: dict = Body(default={})):
        fader = auftrag.get("fader")
        ergebnis = show.chat.uebernehmen(int(fader) if fader else None, auftrag.get("name") or None,
                                         laden=bool(auftrag.get("laden")))
        return {**show.chat.status(), "ergebnis": ergebnis, "pult": show.pult.status()}

    @app.post("/api/chat/abspielen")
    def chat_abspielen(auftrag: dict = Body(default={})):
        """Song-Vorschlag: Die Aufnahme läuft, das Licht des Vorschlags nur in der 3D-Vorschau (nie live)."""
        bei_dmx_an_nachfragen(auftrag, "Die Bühne reagiert dann auf die Aufnahme statt aufs Mikrofon.")
        show.chat.abspielen(float(auftrag.get("ab_s", 0) or 0))
        return show.chat.status()

    @app.post("/api/chat/abspielen/stopp")
    def chat_abspielen_stopp():
        show.chat.abspielen_stoppen()
        return show.chat.status()

    # --- Claude: Lichtdesign aus der Probe ---------------------------------

    @app.get("/api/ki")
    def ki_status():
        return show.ki.status()

    @app.post("/api/ki/design/{name}")
    def ki_design(name: str, auftrag: dict = Body(default={})):
        """Claude entwirft die Show für einen Song (dauert bis zu zwei Minuten). Sie landet als Vorschlag im
        Licht-Chat und läuft nur in der Vorschau, bis jemand Übernehmen drückt."""
        return show.chat.song_entwerfen(name, str(auftrag.get("titel") or ""), str(auftrag.get("wuensche") or ""))

    @app.post("/api/chat/verwerfen")
    def chat_verwerfen():
        show.chat.verwerfen()
        return show.chat.status()

    @app.post("/api/ki/schluessel")
    def ki_schluessel(auftrag: dict = Body(...)):
        """Der Schlüssel wird nur gespeichert, nie zurückgegeben (die Oberfläche sieht nur den Anfang)."""
        show.chat.schluessel.speichern(str(auftrag.get("schluessel", "")))
        return show.chat.status()

    @app.delete("/api/ki/schluessel")
    def ki_schluessel_weg():
        show.chat.schluessel.loeschen()
        return show.chat.status()

    @app.get("/api/sequenzen")
    def sequenzen_pool():
        """Der Sequenzen-Pool: Name, Anzahl Cues und auf welchen Fadern sie liegt."""
        pool = []
        for name in show.pult.sequenzen.namen():
            sequenz = show.pult.sequenzen.lesen(name) or {"cues": []}
            pool.append({"name": name, "cues": len(sequenz.get("cues", [])), "song": bool(sequenz.get("zeitcode")),
                         "fader": [e.nummer for e in show.pult.executoren
                                   if e.sequenz and e.sequenz["name"] == name]})
        return {"sequenzen": pool}

    @app.get("/api/sequenzen/{name}")
    def sequenz_lesen(name: str):
        sequenz = show.pult.sequenzen.lesen(name)
        if sequenz is None:
            raise ValueError(f"Sequenz {name!r} gibt es nicht.")
        return sequenz

    @app.post("/api/sequenzen")
    def sequenz_speichern(sequenz: dict = Body(...)):
        with show.sperre:
            show.pult.sequenz_speichern(sequenz)
        return {"name": sequenz["name"]}

    @app.delete("/api/sequenzen/{name}")
    def sequenz_loeschen(name: str):
        with show.sperre:
            show.pult.sequenz_loeschen(name)
        return {"sequenzen": show.pult.sequenzen.namen()}

    @app.post("/api/sequenzen/{name}/speichern")
    def cue_speichern(name: str, auftrag: dict = Body(...)):
        """Speichert den Programmer als Cue in die Sequenz."""
        with show.sperre:
            sequenz = show.pult.cue_speichern(name, auftrag.get("cue_name") or "Cue",
                                              float(auftrag.get("zeit_s", 2)), auftrag.get("folgen_s"),
                                              auftrag.get("nummer"))
        return sequenz

    @app.post("/api/sequenzen/{name}/mib")
    def sequenz_mib(name: str, auftrag: dict = Body(...)):
        """MIB (Move in Black) für die Sequenz an oder aus: {"an": true}."""
        with show.sperre:
            return show.pult.sequenz_mib(name, bool(auftrag.get("an")))

    @app.post("/api/sequenzen/{name}/cue/{nummer}/aendern")
    def cue_aendern(name: str, nummer: int, felder: dict = Body(...)):
        with show.sperre:
            return show.pult.cue_aendern(name, nummer, felder)

    @app.post("/api/speichern")
    def store(auftrag: dict = Body(...)):
        """Store wie am Pult: {"fader": 3} oder {"sequenz": "Song A"}, dazu wahlweise nr (2.5), art
        (ueberschreiben/zusammenfuehren/einfuegen), name, zeit_s, leeren. Vorhandener Cue ohne art: 409 mit Frage."""
        ziel = {"fader": int(auftrag["fader"])} if auftrag.get("fader") is not None else {"sequenz": auftrag.get("sequenz")}
        zeit = auftrag.get("zeit_s")
        with show.sperre:
            ergebnis = show.pult.speichern(ziel, auftrag.get("art") or None, auftrag.get("nr"),
                                           str(auftrag.get("name") or "").strip() or None,
                                           float(zeit) if isinstance(zeit, (int, float)) else None,
                                           auftrag.get("leeren") if isinstance(auftrag.get("leeren"), bool) else None)
            return {"sequenz": ergebnis["sequenz"]["name"], "nr": ergebnis["nr"], "index": ergebnis["index"],
                    "cue": ergebnis["cue"], "status": show.pult.status()}

    @app.post("/api/sequenzen/{name}/cue_nr/{nr}/kopieren")
    def cue_kopieren(name: str, nr: float, auftrag: dict = Body(...)):
        """Copy Cue 3 At 5: {"nach": 5, "ueberschreiben": false}."""
        with show.sperre:
            return show.pult.cue_kopieren(name, nr, auftrag.get("nach"), bool(auftrag.get("ueberschreiben")))

    @app.post("/api/sequenzen/{name}/cue_nr/{nr}/bewegen")
    def cue_bewegen(name: str, nr: float, auftrag: dict = Body(...)):
        """Move Cue 2 At 7: {"nach": 7}."""
        with show.sperre:
            return show.pult.cue_bewegen(name, nr, auftrag.get("nach"))

    @app.post("/api/pult/einstellungen")
    def pult_einstellungen(auftrag: dict = Body(...)):
        """Pult-Einstellungen, zum Beispiel {"store_leeren": false}."""
        with show.sperre:
            show.pult.einstellung_setzen(**auftrag)
        return show.pult.status()

    @app.post("/api/sequenzen/{name}/cue/{nummer}/verschieben")
    def cue_verschieben(name: str, nummer: int, auftrag: dict = Body(...)):
        with show.sperre:
            return show.pult.cue_verschieben(name, nummer, int(auftrag.get("richtung", 1)))

    @app.delete("/api/sequenzen/{name}/cue/{nummer}")
    def cue_loeschen(name: str, nummer: int):
        with show.sperre:
            return show.pult.cue_loeschen(name, nummer)

    @app.post("/api/sequenzen/{name}/cue/{nummer}/laden")
    def cue_laden(name: str, nummer: int):
        sequenz = show.pult.sequenzen.lesen(name)
        if sequenz is None or not 1 <= nummer <= len(sequenz["cues"]):
            raise ValueError("Diesen Cue gibt es nicht.")
        with show.sperre:
            show.pult.programmer.aus_cue(sequenz["cues"][nummer - 1], show.patch)
        return show.pult.status()

    @app.post("/api/executor/{nummer}/belegen")
    def executor_belegen(nummer: int, auftrag: dict = Body(...)):
        """Assign: {"sequenz": Name}, {"gruppe": Name}, {"art": "tempo", "speed": 1–5}, {"art": "automatik"} oder {} für frei."""
        with show.sperre:
            if auftrag.get("sequenz"):
                show.pult.zuweisen(nummer, "sequenz", auftrag["sequenz"])
            elif auftrag.get("gruppe"):
                show.pult.zuweisen(nummer, "gruppe", auftrag["gruppe"])
            elif auftrag.get("art") == "tempo":
                show.pult.zuweisen(nummer, "tempo", auftrag.get("speed") or 1)
            elif auftrag.get("art") == "automatik":
                show.pult.zuweisen(nummer, "automatik")
            else:
                show.pult.zuweisen(nummer, None)
        return show.pult.status()

    @app.post("/api/executor/{nummer}/label")
    def executor_label(nummer: int, auftrag: dict = Body(...)):
        with show.sperre:
            show.pult.label_setzen(nummer, str(auftrag.get("label", "")))
        return show.pult.status()

    @app.post("/api/executor/{nummer}/speichern")
    def executor_speichern(nummer: int, auftrag: dict = Body(default={})):
        """Store auf einen Fader: Programmer als neuer Cue (leerer Fader: neue Sequenz)."""
        with show.sperre:
            sequenz = show.pult.speichern_auf(nummer, auftrag.get("cue_name") or None, float(auftrag.get("zeit_s", 2)))
        return {"sequenz": sequenz["name"], "cues": len(sequenz["cues"]), "status": show.pult.status()}

    @app.post("/api/executor/{nummer}/update")
    def executor_update(nummer: int):
        with show.sperre:
            sequenz = show.pult.aktualisieren(nummer)
        return {"sequenz": sequenz["name"], "status": show.pult.status()}

    @app.post("/api/executor/{nummer}/tasten")
    def executor_tasten(nummer: int, auftrag: dict = Body(default={})):
        """Eigene Tastenbelegung {"tasten": {"oben": "go", …}} oder {} für Standard."""
        with show.sperre:
            show.pult.tasten_setzen(nummer, auftrag.get("tasten") or None)
        return show.pult.status()

    @app.post("/api/executor/{nummer}/farbe")
    def executor_farbe(nummer: int, auftrag: dict = Body(default={})):
        with show.sperre:
            show.pult.farbe_setzen(nummer, auftrag.get("farbe") or None)
        return show.pult.status()

    @app.post("/api/executor/{nummer}/einstellungen")
    def executor_einstellungen(nummer: int, auftrag: dict = Body(default={})):
        """Fader-Funktion {"mischung": "master"|"ueberblenden"} und {"aus_zeit_s": 2}."""
        with show.sperre:
            show.pult.einstellungen_setzen(nummer, auftrag.get("mischung"), auftrag.get("aus_zeit_s"),
                                           auftrag.get("go_auf_eins") if isinstance(auftrag.get("go_auf_eins"), bool) else None)
        return show.pult.status()

    @app.post("/api/executor/{nummer}/taste")
    def executor_taste(nummer: int, auftrag: dict = Body(...)):
        """Eine Executor-Taste wie am Pult: {"taste": "toggle", "an": true} (Flash: an beim Drücken, aus beim Loslassen)."""
        taste, jetzt = str(auftrag.get("taste", "")), time.monotonic()
        with show.sperre:
            executor = show.pult.executor(nummer)
            if taste in ("go", "zurueck", "aus", "toggle") and executor.zeitcode is True:
                executor.zeitcode = False         # Probe ansehen endet, Song-Start bleibt
            if taste == "aus" and show.song.laeuft_auf(nummer):
                show.song.stoppen(jetzt)
            show.pult.taste(nummer, taste, jetzt, an=bool(auftrag.get("an", True)))
        return show.pult.status()

    @app.post("/api/executor/{nummer}/{aktion}")
    def executor_aktion(nummer: int, aktion: str, auftrag: dict = Body(default={})):
        jetzt = time.monotonic()
        with show.sperre:
            executor = show.pult.executor(nummer)
            if aktion in ("go", "zurueck", "aus") and executor.zeitcode is True:
                executor.zeitcode = False         # Probe ansehen endet, Song-Start bleibt
            if aktion == "go":
                show.pult.go(nummer, jetzt)
            elif aktion == "zurueck":
                show.pult.go(nummer, jetzt, -1)
            elif aktion == "aus":
                if show.song.laeuft_auf(nummer):
                    show.song.stoppen(jetzt)
                show.pult.aus(nummer, jetzt)
            elif aktion == "goto":
                show.pult.goto(nummer, int(auftrag["index"]), jetzt)
            elif aktion == "fader":
                show.pult.fader_setzen(nummer, float(auftrag["wert"]), jetzt)
            elif aktion == "flash":
                show.pult.flash(nummer, bool(auftrag.get("an", True)), jetzt)
            else:
                raise ValueError(f"Unbekannte Aktion {aktion!r}.")
        return show.pult.status()

    @app.post("/api/grand")
    def grand_master(auftrag: dict = Body(...)):
        with show.sperre:
            show.pult.grand_setzen(float(auftrag["wert"]), time.monotonic())
        return show.pult.status()

    @app.post("/api/pult/seite")
    def fader_seite(auftrag: dict = Body(...)):
        with show.sperre:
            show.pult.seite_setzen(int(auftrag["seite"]))
        return show.pult.status()

    @app.post("/api/pult/seite/name")
    def fader_seite_benennen(auftrag: dict = Body(...)):
        with show.sperre:
            show.pult.seite_benennen(int(auftrag["seite"]), str(auftrag.get("name", "")))
            return show.pult.status()

    @app.post("/api/oops")
    def oops():
        with show.sperre:
            text = show.pult.rueckgaengig()
        return {"antwort": text, "status": show.pult.status()}

    @app.post("/api/highlight")
    def highlight(auftrag: dict = Body(default={})):
        with show.sperre:
            show.pult.highlight = bool(auftrag.get("an", not show.pult.highlight))
        return show.pult.status()

    @app.post("/api/go/{richtung}")
    def go_haupt(richtung: str):
        """Leertaste und Pfeiltasten: Go+ und Go- auf dem zuletzt benutzten Executor."""
        nummer = show.pult.haupt + 1
        with show.sperre:
            show.pult.go(nummer, time.monotonic(), 1 if richtung == "plus" else -1)
        return show.pult.status()

    # --- Probe: aufnehmen, analysieren, Show bauen --------------------------

    @app.get("/api/proben")
    def proben_lesen():
        proben = []
        for name in show.proben.namen():
            probe = show.proben.lesen(name)
            if probe is not None:
                probe["weitere"] = [{k: v for k, v in e.items() if k != "zuordnung"} | {"zugeordnet": bool(e.get("zuordnung"))}
                                    for e in show.proben.weitere.liste(name)]
                probe["akzente"] = akzente_alle(probe)
                proben.append(probe)
        return {"proben": proben, "aufnahme": show.aufnahme_name, "aufnahme_weitere": show.aufnahme_weitere}

    @app.post("/api/proben/aufnahme")
    def probe_aufnehmen(auftrag: dict = Body(...)):
        name = str(auftrag.get("name", "")).strip()
        if not name:
            raise ValueError("Bitte einen Namen für den Song eingeben.")
        weitere = bool(auftrag.get("weitere"))
        if weitere and show.proben.lesen(name) is None:
            raise ValueError(f"Den Song „{name}“ gibt es noch nicht. Erst die Probe aufnehmen.")
        show.audio.aufnahme_starten()
        show.aufnahme_name = name
        show.aufnahme_marken = []
        show.aufnahme_weitere = weitere
        return {"aufnahme": name, "weitere": weitere}

    @app.post("/api/proben/markieren")
    def probe_markieren():
        """Taste D: Hier war der Drop. Nur während einer Aufnahme."""
        if not show.aufnahme_name:
            raise ValueError("Zum Markieren erst in der Probe eine Aufnahme starten.")
        show.aufnahme_marken.append(sum(len(b) for b in show.audio.aufnahme or []) / 44100)
        return {"markierungen": len(show.aufnahme_marken)}

    @app.post("/api/proben/stopp")
    def probe_stoppen():
        name, show.aufnahme_name = show.aufnahme_name, None
        ton = show.audio.aufnahme_beenden()
        if not name:
            raise ValueError("Es läuft keine Aufnahme.")
        marken, show.aufnahme_marken = show.aufnahme_marken, []
        if show.aufnahme_weitere:
            show.aufnahme_weitere = False
            return {"weitere": show.proben.weitere.speichern(name, ton, "Aufnahme")}
        show.proben.speichern(name, ton, marken)
        return {"analyse": show.proben.lesen(name), "sequenz": show.show_aus_probe(name)}

    @app.post("/api/proben/datei")
    async def probe_aus_datei(anfrage: Request, name: str, datei: str):
        """Einen Song als Datei analysieren, zum Beispiel das Original zum Vorbereiten."""
        if Path(datei).suffix.lower() not in AUDIO_ENDUNGEN:
            raise ValueError("Diese Dateiart kann das Programm nicht lesen.")
        show.pfade.audio.mkdir(parents=True, exist_ok=True)
        pfad = show.pfade.audio / Path(datei).name
        pfad.write_bytes(await anfrage.body())
        try:
            show.proben.aus_datei(name, pfad)
        except quellen.AudioFehler as fehler:
            raise ValueError(str(fehler)) from fehler
        return {"analyse": show.proben.lesen(name), "sequenz": show.show_aus_probe(name)}

    @app.post("/api/proben/{name}/weitere")
    async def weitere_aus_datei(anfrage: Request, name: str, datei: str):
        """Eine weitere Aufnahme eines Songs als Datei (zum Beispiel ein Handy-Mitschnitt vom Konzert)."""
        if show.proben.lesen(name) is None:
            raise ValueError(f"Den Song „{name}“ gibt es nicht.")
        if Path(datei).suffix.lower() not in AUDIO_ENDUNGEN:
            raise ValueError("Diese Dateiart kann das Programm nicht lesen.")
        show.pfade.audio.mkdir(parents=True, exist_ok=True)
        pfad = show.pfade.audio / ("weitere-" + Path(datei).name)
        pfad.write_bytes(await anfrage.body())
        try:
            ton = quellen.lade_datei(pfad)
        except quellen.AudioFehler as fehler:
            raise ValueError(str(fehler)) from fehler
        finally:
            pfad.unlink(missing_ok=True)
        return {"weitere": show.proben.weitere.speichern(name, ton, "Datei")}

    @app.delete("/api/proben/{name}/weitere/{datei}")
    def weitere_loeschen(name: str, datei: str):
        show.proben.weitere.loeschen(name, datei)
        return {"weitere": len(show.proben.weitere.liste(name))}

    @app.get("/api/proben/{name}/ton")
    def probe_ton(name: str):
        """Die Aufnahme selbst (für das Timecode-Fenster: beim Programmieren mithören)."""
        pfad = show.proben.ton_pfad(name)
        if name not in show.proben.namen() or not pfad.exists():
            raise ValueError("Zu dieser Probe gibt es keine Aufnahme.")
        return FileResponse(pfad, media_type="audio/wav")

    @app.get("/api/proben/{name}/welle")
    def probe_welle(name: str):
        """Lautstärke über den Song für die Zeitleiste."""
        return show.proben.welle(name)

    @app.post("/api/proben/{name}/akzente")
    def probe_akzente(name: str, auftrag: dict = Body(...)):
        """Zeitleiste: Akzent aus, an, verschieben, neu oder weg. Danach "Show neu bauen"."""
        neu = show.proben.akzent_aendern(name, str(auftrag.get("aktion", "")), float(auftrag.get("zeit", 0)),
                                         auftrag.get("wert"), str(auftrag.get("art", "akzent")))
        return {**neu, "akzente": akzente_alle(neu)}

    @app.post("/api/proben/{name}/teile")
    def probe_teile(name: str, auftrag: dict = Body(...)):
        """Songteile von Hand richtigstellen (Name, Stärke, Grenzen). Danach "Show neu bauen"."""
        return show.proben.teile_aendern(name, str(auftrag.get("aktion", "")), int(auftrag.get("index", 0)),
                                         auftrag.get("wert"))

    @app.post("/api/proben/{name}/neu")
    def probe_neu_bauen(name: str):
        return show.show_aus_probe(name)

    @app.post("/api/proben/{name}/abspielen")
    def probe_abspielen(name: str, auftrag: dict = Body(default={})):
        """Spielt die Aufnahme ab, das Licht folgt genau den erkannten Stellen."""
        bei_dmx_an_nachfragen(auftrag, "Die Probe läuft dann auf der echten Bühne.")
        nummer = int(auftrag.get("executor", SONG_NUMMER))     # eigener Platz: die Fader bleiben, wie sie sind
        show.song.stoppen()
        sequenz = show.pult.sequenzen.lesen(name)
        if sequenz is None:
            raise ValueError("Zu dieser Probe gibt es noch keine Sequenz.")
        try:
            show.audio.starten(quellen.Datei(show.proben.ton_pfad(name), float(auftrag.get("ab_s", 0) or 0)),
                               f"Probe: {name}")
        except quellen.AudioFehler as fehler:
            raise ValueError(str(fehler)) from fehler
        with show.sperre:
            executor = show.pult.executor(nummer)
            executor.belegen(sequenz)
            executor.zeitcode = True
            show.pult.go(nummer, time.monotonic())
            if executor is not show.pult.song_platz:
                show.pult.belegung_speichern()
        return show.pult.status()

    @app.post("/api/proben/ansehen/stopp")
    def probe_ansehen_stopp():
        """Probe ansehen beenden: Licht aus dem Song-Platz nehmen, die eigentliche Tonquelle wieder öffnen."""
        jetzt = time.monotonic()
        with show.sperre:
            platz = show.pult.song_platz
            if platz.zeitcode is True:
                platz.zeitcode = False
                platz.aus(jetzt)
        show.audio_quelle_setzen(show.audio_auftrag or {"art": "aus"}, merken=False)
        return show.pult.status()

    @app.delete("/api/proben/{name}")
    def probe_loeschen(name: str):
        show.proben.loeschen(name)
        return {"proben": show.proben.namen()}

    # --- Show: Song-Start und Show-Tasten ------------------------------------

    @app.get("/api/check")
    def konzert_check():
        """Konzert-Check: was bereit ist und was noch fehlt."""
        with show.sperre:
            return {"punkte": konzertcheck.pruefen(show)}

    @app.get("/api/generalprobe")
    def generalprobe_lesen():
        """Generalprobe: Stand, Fortschritt und das letzte Ergebnis."""
        return show.generalprobe.zustand()

    @app.post("/api/generalprobe/start")
    def generalprobe_start():
        show.generalprobe.starten()
        return show.generalprobe.zustand()

    @app.post("/api/generalprobe/stopp")
    def generalprobe_stopp():
        show.generalprobe.abbrechen()
        return show.generalprobe.zustand()

    # --- Fernbedienung: Handy oder Tablet im Saal --------------------------

    @app.get("/api/fernbedienung")
    def fernbedienung_lesen():
        return show.fernbedienung.zustand()

    @app.post("/api/fernbedienung")
    def fernbedienung_schalten(auftrag: dict = Body(...)):
        if auftrag.get("an"):
            show.fernbedienung.einschalten()
        else:
            show.fernbedienung.ausschalten(merken=True)
        return show.fernbedienung.zustand()

    @app.post("/api/fernbedienung/neue_pin")
    def fernbedienung_neue_pin():
        """Neue PIN: Alle Handys sind abgemeldet."""
        show.fernbedienung.neue_pin()
        return show.fernbedienung.zustand()

    # --- MIDI: Controller und Takt vom Schlagzeug ---------------------------

    @app.get("/api/midi")
    def midi_lesen():
        return show.midi.zustand()

    @app.post("/api/midi/geraet")
    def midi_geraet(auftrag: dict = Body(...)):
        show.midi.geraet_waehlen(auftrag.get("name") or None)
        return show.midi.zustand()

    @app.post("/api/midi/vorlage")
    def midi_vorlage(auftrag: dict = Body(...)):
        show.midi.vorlage_laden(str(auftrag.get("id", "")))
        return show.midi.zustand()

    @app.post("/api/midi/lernen")
    def midi_lernen(auftrag: dict = Body(default={})):
        """Aufgabe anklicken, dann am Gerät bewegen oder drücken. Ohne Aufgabe: Lernen abbrechen."""
        show.midi.lernen_starten(auftrag.get("aufgabe"))
        return show.midi.zustand()

    @app.post("/api/midi/loeschen")
    def midi_loeschen(auftrag: dict = Body(default={})):
        if auftrag.get("alles"):
            show.midi.alles_loeschen()
        else:
            show.midi.aufgabe_loeschen(str(auftrag.get("aufgabe", "")))
        return show.midi.zustand()

    @app.post("/api/midi/rueckmeldung")
    def midi_rueckmeldung(auftrag: dict = Body(...)):
        """Lämpchen und Motorfader am Gerät: aus, an (Wert 127) oder behringer (Wert 1)."""
        show.midi.rueckmeldung_setzen(str(auftrag.get("art", "")))
        return show.midi.zustand()

    @app.post("/api/midi/vorher")
    def midi_vorher():
        """Die Belegung von vor der Vorlage (oder vor „Alles löschen“) zurückholen."""
        show.midi.vorher_zurueck()
        return show.midi.zustand()

    @app.post("/api/midi/clock")
    def midi_clock(auftrag: dict = Body(...)):
        show.midi.clock_setzen(bool(auftrag.get("an")))
        return show.midi.zustand()

    @app.post("/api/midi/belegen")
    def midi_belegen(auftrag: dict = Body(...)):
        """Eine Taste frei belegen: {"regler": "note:*:52", "aufgabe": "look:party" oder null, "modus": "halten"}."""
        show.midi.belegen(str(auftrag.get("regler", "")), auftrag.get("aufgabe") or None, auftrag.get("modus") or None)
        return show.midi.zustand()

    @app.post("/api/midi/tastatur")
    def midi_tastatur(auftrag: dict = Body(...)):
        """Tastenbild an ({"tiefste": 48}) oder aus ({"tiefste": null})."""
        tiefste = auftrag.get("tiefste")
        show.midi.tastatur_setzen(int(tiefste) if isinstance(tiefste, (int, float)) and not isinstance(tiefste, bool) else None)
        return show.midi.zustand()

    @app.get("/api/rueckblick")
    def rueckblick_lesen(tag: str = ""):
        """Rückblick: Logbuch eines Tages mit Zusammenfassung und Hinweisen zum Üben."""
        return show.rueckblick.zusammenfassung(tag or None)

    @app.get("/api/show")
    def show_lesen():
        return {"songs": show.song.songs(), "looks": showtasten.LOOKS, "halten": showtasten.HALTEN,
                "farben": showtasten.FARBEN}

    @app.post("/api/song/start")
    def song_start(auftrag: dict = Body(...)):
        """Einmal drücken, wenn die Band anfängt: Der ganze Song läuft von selbst durch."""
        show.song.starten(str(auftrag.get("name", "")), int(auftrag.get("executor", SONG_NUMMER)))
        return show.song.zustand()

    @app.post("/api/setlist")
    def setlist(auftrag: dict = Body(...)):
        """Reihenfolge der Songs fürs Konzert und wie die Song-Erkennung arbeitet."""
        show.song.setlist_setzen(auftrag.get("reihenfolge"), auftrag.get("modus"), auftrag.get("zwischenlicht"),
                                 auftrag.get("mitschnitt"))
        return show.song.erkennung_zustand()

    @app.post("/api/song/vorschlag")
    def song_vorschlag():
        """Knopf "Klingt nach …, starten"."""
        show.song.vorschlag_starten()
        return show.song.zustand()

    @app.post("/api/song/teil")
    def song_teil(auftrag: dict = Body(...)):
        """Klick auf einen Teil in der Zeitleiste: Der Song läuft ab dort weiter."""
        show.song.zu_teil(int(auftrag.get("index", 0)))
        return show.song.zustand()

    @app.post("/api/song/{aktion}")
    def song_aktion(aktion: str):
        if aktion == "stopp":
            show.song.stoppen()
        elif aktion == "vor":
            show.song.teil_vor()
        elif aktion == "zurueck":
            show.song.teil_zurueck()
        elif aktion == "los":
            show.song.jetzt_los()
        else:
            raise ValueError(f"Unbekannte Aktion {aktion!r}.")
        return show.song.zustand()

    @app.post("/api/look/{look_id}")
    def look(look_id: str):
        with show.sperre:
            if look_id == "aus":
                show.pult.look_aus(time.monotonic())
            else:
                show.pult.look_druecken(look_id, time.monotonic())
        return show.pult.status()

    @app.post("/api/farben")
    def farben(auftrag: dict = Body(...)):
        with show.sperre:
            show.pult.farben_setzen(auftrag.get("farbe_1"), auftrag.get("farbe_2"), time.monotonic())
        return show.pult.status()

    @app.post("/api/halten/{art}")
    def halten(art: str, auftrag: dict = Body(default={})):
        with show.sperre:
            show.pult.halten_setzen(art, bool(auftrag.get("an", True)), time.monotonic())
        return show.pult.status()

    @app.post("/api/tap")
    def tap():
        with show.sperre:
            tempo = show.pult.tap(time.monotonic())
        return {"tempo": tempo}

    @app.post("/api/tempo/quelle")
    def tempo_quelle(auftrag: dict = Body(...)):
        quelle = auftrag.get("quelle")
        if quelle not in ("ton", "tap"):
            raise ValueError('Tempo-Quelle ist "ton" oder "tap".')
        if quelle == "tap" and not show.pult.tempo_getippt:
            raise ValueError("Erst ein paar Mal auf Tap tippen.")
        show.pult.tempo_quelle = quelle
        return show.pult.status()

    # --- Audio -------------------------------------------------------------

    @app.get("/api/audio")
    def audio_lesen():
        ordner = show.pfade.audio
        dateien = sorted(p.name for p in ordner.glob("*") if p.suffix.lower() in AUDIO_ENDUNGEN)
        return {"eingaenge": quellen.eingaenge(), "dateien": dateien}

    @app.get("/api/audio/pegel")
    def audio_pegel():
        """Kanal-Finder: Pegel aller Kanäle des Eingangs (X32-USB: bis 32) und die Rollen."""
        from .audio.rollen import ROLLEN
        return {**show.audio.kanal_pegel(), "rollen_namen": ROLLEN, "vorlauf_ms": show.vorlauf_ms,
                "vorlauf_jetzt_ms": round(show.audio.vorlauf_s * 1000)}

    @app.post("/api/audio/vorlauf")
    def audio_vorlauf(auftrag: dict = Body(...)):
        """Wie viel früher das Licht den Beat zeigt. None = automatisch (X32-USB 60 ms, Mikrofon 100 ms)."""
        ms = auftrag.get("ms")
        show.vorlauf_ms = None if ms in (None, "") else max(0, min(300, int(ms)))
        from .show import vorlauf_fuer
        show.audio.vorlauf_setzen(vorlauf_fuer(getattr(show.audio.quelle, "geraet_name", ""), show.vorlauf_ms)
                                  if show.audio_auftrag and show.audio_auftrag.get("art") == "eingang" else 0.0)
        show._sitzung_speichern()
        return {"vorlauf_ms": show.vorlauf_ms, "vorlauf_jetzt_ms": round(show.audio.vorlauf_s * 1000)}

    @app.post("/api/audio/neu_suchen")
    def audio_neu_suchen():
        """Geräteliste neu einlesen (zum Beispiel X-USB erst nach dem Start angesteckt) – ohne App-Neustart."""
        eingaenge = show.audio_geraete_neu_suchen()
        return {"eingaenge": eingaenge, **show.audio_stand()}

    @app.post("/api/audio/wunsch_aufgeben")
    def audio_wunsch_aufgeben():
        """„Nicht mehr warten“: Die Notlösung wird das gemerkte Gerät."""
        show.audio_wunsch_aufgeben()
        return show.audio_stand()

    @app.post("/api/audio/quelle")
    def audio_quelle(auftrag: dict = Body(...)):
        """Tonquelle wählen. Sie wird gemerkt und nach einem Neustart von selbst wieder geöffnet."""
        return {"quelle": show.audio_quelle_setzen(auftrag)}

    @app.post("/api/audio/hochladen")
    async def audio_hochladen(anfrage: Request, name: str):
        ziel = Path(name).name
        if Path(ziel).suffix.lower() not in AUDIO_ENDUNGEN:
            raise ValueError("Diese Dateiart kann das Programm nicht lesen.")
        show.pfade.audio.mkdir(parents=True, exist_ok=True)
        (show.pfade.audio / ziel).write_bytes(await anfrage.body())
        return {"name": ziel}

    # --- Live-Daten für die 3D-Vorschau ------------------------------------

    @app.get("/api/buehne")
    def buehne_lesen():
        return show.buehnen_aufbau()

    @app.get("/api/buehne/masse")
    def buehne_masse():
        return show.buehne.masse()

    @app.post("/api/buehne/masse")
    def buehne_masse_setzen(auftrag: dict = Body(...)):
        """Setup → Bühne: echte Maße speichern. Bewegungen, Sperrzone und 3D rechnen sofort damit."""
        with show.sperre:
            show.buehne.masse_setzen(auftrag)
            show.buehne.speichern()
        logging.info("Bühnenmaße geändert: Bühne %s, Publikum %s", show.buehne.daten["buehne"], show.buehne.publikum)
        return show.buehne.masse()

    @app.websocket("/api/live")
    async def live(verbindung: WebSocket):
        await verbindung.accept()
        try:
            while True:
                # In einem Hilfs-Faden: live_daten() wartet auf die Show-Sperre. Im Event-Loop würde das Warten sonst
                # den ganzen Server anhalten (alle Seiten, iPad, Knöpfe), solange jemand anderes die Sperre hält.
                await verbindung.send_json(await asyncio.to_thread(show.live_daten))
                await asyncio.sleep(1 / LIVE_BILDER_PRO_SEKUNDE)
        except (WebSocketDisconnect, RuntimeError):
            pass

    # --- Update -------------------------------------------------------------

    @app.post("/api/update/suchen")
    def update_suchen():
        show.update.jetzt_suchen()
        return show.update.status()

    @app.post("/api/update/installieren")
    def update_installieren():
        show.update.installieren()
        return {"zustand": "installiert"}

    # --- Patchplan zum Ausdrucken ------------------------------------------

    # --- Sicherung: Show als eine Datei, zum Beispiel vom MacBook zum Windows-Laptop -------

    @app.post("/api/sicherung/export")
    def sicherung_export(auftrag: dict = Body(default={})):
        stempel = time.strftime("%Y-%m-%d_%H-%M")
        name = f"Lichtsteuerung-Show-{stempel}.zip"
        mit_proben = bool(auftrag.get("mit_proben", True))
        try:
            pfad = sicherung.exportieren(show.pfade.wurzel, sicherung.downloads_ordner() / name, mit_proben)
        except PermissionError:
            # Der Mac kann den Zugriff auf "Downloads" verweigern: dann in den Ordner der Sicherungen
            pfad = sicherung.exportieren(show.pfade.wurzel, show.pfade.wurzel / sicherung.SICHERUNGEN / name, mit_proben)
        try:
            sicherung.von_hand_merken(show.pfade.wurzel, pfad)
        except OSError:
            pass
        return {"pfad": str(pfad), "groesse_mb": round(pfad.stat().st_size / 1024 ** 2, 1)}

    @app.post("/api/sicherung/zeigen")
    def sicherung_zeigen(auftrag: dict = Body(...)):
        """Die gesicherte Datei im Finder oder Explorer zeigen (nur Dateien, die wir selbst geschrieben haben)."""
        pfad = Path(str(auftrag.get("pfad", "")))
        erlaubt = {sicherung.downloads_ordner(), show.pfade.wurzel / sicherung.SICHERUNGEN}
        if pfad.parent not in erlaubt or not pfad.name.startswith("Lichtsteuerung-Show-") or not pfad.is_file():
            raise ValueError("Diese Datei kann ich nicht zeigen.")
        import subprocess
        import sys as _sys
        if _sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(pfad)])
        elif _sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", str(pfad)])
        return {}

    @app.post("/api/sicherung/import")
    async def sicherung_import(anfrage: Request):
        """Show-Datei hochladen. Übernommen wird sie beim nächsten Start (vorher wird gesichert)."""
        zwischen = show.pfade.wurzel / "daten" / "show_hochgeladen.zip"
        zwischen.parent.mkdir(parents=True, exist_ok=True)
        groesse = 0
        try:
            with open(zwischen, "wb") as datei:
                async for stueck in anfrage.stream():
                    groesse += len(stueck)
                    if groesse > sicherung.MAX_GROESSE:
                        raise ValueError("Die Datei ist zu groß.")
                    datei.write(stueck)
            uebersicht = sicherung.vormerken(show.pfade.wurzel, zwischen)
        finally:
            zwischen.unlink(missing_ok=True)
        return {**uebersicht, "text": "Die Show wird beim nächsten Start geladen. Jetzt das Programm schließen und neu öffnen."}

    @app.get("/api/sicherung")
    def sicherung_status():
        ordner = show.pfade.wurzel / sicherung.SICHERUNGEN
        return {"vorgemerkt": sicherung.vorgemerkt(show.pfade.wurzel), "ordner": str(ordner),
                "sicherungen": sorted((p.name for p in ordner.glob("*.zip")), reverse=True)[:12] if ordner.is_dir() else []}

    @app.post("/api/beenden")
    def programm_beenden():
        """Programm schließen (zum Beispiel, damit eine geladene Show übernommen wird). Die Lichter gehen aus."""
        if show.update.beenden is None:
            raise ValueError("Beenden geht nur im laufenden Programm.")
        threading.Timer(0.5, show.update.beenden).start()
        return {}

    @app.get("/patchplan")
    def patchplan_seite():
        return HTMLResponse(patchplan.seite(show))

    @app.get("/checkliste")
    def checkliste_seite():
        return HTMLResponse(checkliste.seite(show))

    @app.post("/api/checkliste/oeffnen")
    def checkliste_oeffnen(anfrage: Request):
        """Öffnet die Aufbau-Checkliste im normalen Browser. Dort kann man sie drucken."""
        webbrowser.open(f"http://{anfrage.headers.get('host')}/checkliste")
        return {}

    @app.post("/api/patchplan/oeffnen")
    def patchplan_oeffnen(anfrage: Request):
        """Öffnet den Patchplan im normalen Browser. Dort kann man ihn drucken."""
        webbrowser.open(f"http://{anfrage.headers.get('host')}/patchplan")
        return {}

    # --- Die Oberfläche ---------------------------------------------------

    @app.get("/")
    def startseite():
        return FileResponse(Path(WEB_ORDNER) / "index.html")

    app.mount("/", StaticFiles(directory=WEB_ORDNER), name="web")
    return app


def speichern(show: Show) -> None:
    show.patch.speichern()
    show.buehne.speichern()
    show.aufbauen()
