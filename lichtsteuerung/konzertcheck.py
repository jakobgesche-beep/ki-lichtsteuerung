"""Konzert-Check: Ist alles bereit? Grün = gut, Gelb = besser ansehen, Rot = so geht es nicht.

Läuft auf der Show-Seite mit. Er schaltet nie etwas selbst, er sagt nur, was fehlt (und bietet
für einfache Dinge einen Knopf an, zum Beispiel DMX einschalten).
"""
from __future__ import annotations

import datetime
import time
from pathlib import Path

from . import generalprobe, sicherung, wachhalten
from .audio.rollen import ROLLEN, ist_x32_usb
from .dmx_ausgabe import kein_enttec_text
from .x32 import SPERRE_TEXT


def pruefen(show) -> list:
    punkte = []

    def punkt(thema: str, stufe: str, text: str, aktion: str = None) -> None:
        punkte.append({"thema": thema, "stufe": stufe, "text": text, "aktion": aktion})

    # Licht raus: Enttec und DMX
    dmx = show.ausgabe.status()
    if dmx["eingeschaltet"] and dmx["verbunden"]:
        punkt("DMX", "ok", f"DMX ist an und sendet ({dmx['weg']}).")
    elif dmx["eingeschaltet"]:
        punkt("DMX", "problem", "DMX ist an, aber das Enttec antwortet nicht. USB-Kabel prüfen, es verbindet sich von selbst neu.")
    elif show.ausgabe.enttec_gefunden():
        punkt("DMX", "hinweis", "Enttec gefunden, DMX ist noch aus.", "dmx_ein")
    else:
        punkt("DMX", "problem", kein_enttec_text())

    # Ton rein
    werte = show.audio.frisch()
    if show.audio.name == "aus":
        punkt("Ton", "problem", "Kein Ton-Eingang gewählt. Seite Live → Quelle: Eingang vom X32 (oder Mikrofon).")
    elif werte is None:
        punkt("Ton", "problem", show.audio.fehler or f"Von „{show.audio.name}“ kommt nichts an. Kabel und Card Out am X32 prüfen.")
    elif show.audio.name.startswith("Eingang"):
        punkt("Ton", "ok", f"Ton kommt an ({show.audio.name}).")
    else:
        punkt("Ton", "hinweis", f"Der Ton kommt aus „{show.audio.name}“, nicht aus einem Eingang. Für das Konzert den X32-Eingang wählen.")
    if werte is not None and show.audio.name.startswith("Eingang"):
        _ton_rollen(show, punkt)
        if show.audio._bezug_name(show.audio.quelle) in show.audio.bezuege:
            punkt("Ton", "ok", "Die Lautstärke der Band ist gemerkt (Soundcheck): Schon der erste Song wird richtig "
                               "als leise oder laut erkannt.")
        else:
            punkt("Ton", "hinweis", "Noch kein Soundcheck gemerkt: Die Band einmal mindestens 1 Minute über diesen Eingang "
                                    "spielen lassen. Dann weiß das Programm schon beim ersten Song, was leise und was laut ist.")
    gesund = show.audio.gesundheit()
    if gesund["abrisse"]:
        punkt("Ton", "hinweis", f"Der Ton war seit dem Start {gesund['abrisse']}-mal weg (steht mit Uhrzeit im Logbuch). "
                                "Kabel prüfen und den Mac nicht zuklappen.")

    # Songs
    songs = show.song.songs()
    if not songs:
        punkt("Songs", "hinweis", "Noch keine Songs mit Probe-Aufnahme. Ohne geht nur Licht von Hand (Show-Tasten, Pult).")
    for song in songs:
        analyse = show.proben.lesen(song["name"]) or {}
        if song.get("alte_analyse"):
            punkt("Songs", "hinweis", f"„{song['name']}“: alte Erkennung. In der Probe „Show neu bauen“ drücken.")
        elif song.get("altes_licht"):
            punkt("Songs", "hinweis", f"„{song['name']}“: Das neue Song-Licht (ab 2.3.0) kommt mit „Show neu bauen“ in der Probe.")
        elif not analyse.get("von_hand"):
            punkt("Songs", "hinweis", f"„{song['name']}“: Teile noch nicht von Hand geprüft (Probe → Teile richtigstellen).")
        else:
            punkt("Songs", "ok", f"„{song['name']}“: bereit, {len(song['teile'])} Teile, von Hand geprüft.")

    # Generalprobe: Wo war das Programm unsicher?
    gp = generalprobe.check_punkt(show.generalprobe)
    if gp:
        punkt("Generalprobe", *gp)

    # Fernbedienung (Handy)
    fern = show.fernbedienung
    if fern.an:
        if time.monotonic() < fern.gesperrt_bis:
            punkt("Handy", "problem", "Jemand hat viele falsche PINs probiert. Die Fernbedienung nimmt 5 Minuten keine PIN an. "
                                      "Lieber ausschalten und eine neue PIN nehmen.")
        else:
            handys = fern.handys_aktiv()
            punkt("Handy", "ok", f"Fernbedienung ist an ({handys} Handy{'s' if handys != 1 else ''} verbunden).")

    # Gesang-Programm (nur wenn es benutzt wird)
    gp_gesang = show.gesang.check_punkt()
    if gp_gesang:
        punkt("Gesang", *gp_gesang)

    # iPad-Pult (nur wenn eins gekoppelt ist; ohne iPad geht alles am MacBook)
    if fern.kopplung.hat_ipad():
        if not fern.an:
            punkt("iPad", "hinweis", "Ein iPad ist gekoppelt, aber das iPad-Pult ist aus. "
                                     "Setup → iPad → „Netz-Server einschalten“.")
        elif fern.hub.anzahl():
            anzahl = fern.hub.anzahl()
            punkt("iPad", "ok", f"iPad-Pult verbunden ({anzahl} Gerät{'e' if anzahl != 1 else ''}). "
                                "Fällt es aus, läuft das Licht weiter, und das MacBook kann alles.")
        else:
            punkt("iPad", "hinweis", "Das iPad-Pult läuft, aber kein iPad ist verbunden. iPad entsperren und das Symbol "
                                     "„Lichtpult“ öffnen (gleiches WLAN wie das MacBook).")

    # X32 übers Netzwerk (nur wenn eine IP eingetragen ist)
    x32 = show.x32
    if x32.ip:
        if x32.verbunden:
            funk = len(x32.rollen["funk"])
            punkt("X32", "ok", f"X32 übers Netzwerk verbunden ({x32.ip}). " + (("1 Funk-Kanal" if funk == 1 else f"{funk} Funk-Kanäle") + " für den Funk-Platz."
                  if funk else "Noch kein Kanal mit der Aufgabe „Funk“ (Setup → X32)."))
        elif x32.gesperrt:
            punkt("X32", "problem", SPERRE_TEXT)
        else:
            punkt("X32", "hinweis", f"X32 ({x32.ip}) antwortet nicht übers Netzwerk: Netzwerkkabel am X32, gleiches Netz, "
                                    "IP-Adresse prüfen. Der Ton über USB geht trotzdem; nur Funk-Anzeige und Rednerpult-Hinweis fehlen.")

    # Die anderen Plätze (Handys für Ton, Monitor, Gesang, Funk) – nur, wenn welche gekoppelt sind
    gekoppelt = {g["platz"]: g["rolle_name"] for g in fern.kopplung.liste() if g["platz"] != "licht"}
    if gekoppelt:
        da = fern.hub.plaetze() if fern.an else {}
        fehlen = [name for platz, name in gekoppelt.items() if platz not in da]
        if fehlen:
            punkt("Plätze", "hinweis", f"Nicht verbunden: {', '.join(fehlen)}. Handy entsperren und die Seite „Show-Platz“ "
                                       "öffnen (gleiches WLAN). Ohne sie gehen Nachrichten und Ablauf dort nicht an.")
        else:
            punkt("Plätze", "ok", f"Alle Plätze verbunden: {', '.join(gekoppelt.values())}.")

    # Profil und Strobo
    punkt("Profil", "ok", f"Profil: {show.profil['name']}.")
    if show.profil.get("strobo") not in (None, "aus"):
        punkt("Profil", "hinweis", "Dieses Profil erlaubt Strobo: Hinweisschild am Eingang aufhängen.")

    # Pult
    if show.overrides.blackout:
        punkt("Pult", "problem", "Blackout ist an (Taste B).")
    if show.overrides.warmweiss:
        punkt("Pult", "hinweis", "Warmweiß ist an (Taste W).")
    if show.overrides.pause:
        punkt("Pult", "hinweis", "Die Automatik ist pausiert (Taste P).")
    if show.pult.grand < 0.999:
        punkt("Pult", "hinweis", f"Grand Master steht auf {round(show.pult.grand * 100)} %.")
    if not show.pult.programmer.ist_leer():
        punkt("Pult", "hinweis", "Im Programmer stehen noch Werte. Sie liegen über allem (Pult → Clear, zweimal).")
    if show._test_laeuft():
        punkt("Pult", "problem", "Der DMX-Test läuft noch (Setup → DMX-Test beenden).")

    # Rechner
    mac = wachhalten.mac_stand()
    if mac["deckel_zu"]:
        punkt("Rechner", "problem", "Der MacBook-Deckel ist zu: Der Mac schläft gleich ein und das eingebaute Mikrofon "
                                    "ist aus. Deckel offen lassen (Bildschirm darf dunkel sein).")
    if mac["netzteil"] is False:
        punkt("Rechner", "problem", "Der Mac läuft auf Akku. Netzteil direkt in den Mac stecken (nicht über den Hub "
                                    "mit dem Enttec), sonst kann er einschlafen.")
    if wachhalten.aktiv:
        punkt("Rechner", "ok", "Der Laptop schläft nicht ein, solange das Programm läuft. Netzteil direkt in den Mac, "
                               "Enttec und X-USB an einen eigenen Hub, Deckel offen lassen.")
    else:
        punkt("Rechner", "hinweis", "Ruhezustand und Bildschirmschoner selbst ausschalten, Netzteil anstecken.")
    zuletzt = sicherung.von_hand_zuletzt(show.pfade.wurzel)
    if zuletzt and zuletzt["zeit"].date() == datetime.date.today():
        punkt("Rechner", "ok", f"Show heute um {zuletzt['zeit']:%H:%M} gesichert ({Path(zuletzt['pfad']).name}). "
                               "Die Datei auf einen USB-Stick kopieren.")
    else:
        seit = f" Letzte Sicherung: {zuletzt['zeit']:%d.%m. %H:%M}." if zuletzt else ""
        punkt("Rechner", "hinweis", "Heute noch keine Sicherung. Setup → Sicherung → Show sichern, die Datei auf "
                                    f"einen USB-Stick kopieren.{seit}")
    return punkte


def _ton_rollen(show, punkt) -> None:
    """Ton vom X32: Sind Kanal-Rollen gewählt, und hat jede schon etwas gehört (Soundcheck)?"""
    quelle = show.audio.quelle
    geraet = getattr(quelle, "geraet_name", "") or ""
    rollen = getattr(quelle, "rollen", None) or {}
    if not ist_x32_usb(geraet):
        return
    if not rollen:
        punkt("Ton", "hinweis", "Der Ton kommt vom X32, aber ohne Kanal-Rollen. Live → „Kanäle vom X32 …“: Bassdrum, "
                                "Snare und Gesang/Rednerpult zuweisen. Dann erkennt das Programm Rede und "
                                "Schlagzeug-Solo sicher.")
        return
    pegel = show.audio.kanal_pegel().get("rollen_pegel", {})
    still = [f"{ROLLEN.get(rolle, rolle)} (Kanal {'+'.join(str(k) for k in kanaele)})"
             for rolle, kanaele in rollen.items() if not pegel.get(rolle, {}).get("gehoert")]
    if still:
        punkt("Ton", "hinweis", "Noch nichts gehört von: " + ", ".join(still) + ". Beim Soundcheck kurz spielen lassen; "
                                "bleibt es still, am X32 Routing → Card Out prüfen (Live → „Kanäle vom X32 …“ zeigt die Pegel).")
    else:
        punkt("Ton", "ok", "Alle Kanal-Rollen vom X32 haben schon etwas gehört: "
                           + ", ".join(ROLLEN.get(r, r) for r in rollen) + ".")
