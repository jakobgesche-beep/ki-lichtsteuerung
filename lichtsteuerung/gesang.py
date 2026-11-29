"""Gesang (eigenes Programm, siehe gesang/): Die Lichtsteuerung zeigt nur an, was es tut.

Einstellen geht nur im Gesang-Programm selbst (Fenster am Mac, Handy oder iPad über dessen eigene Kopplung). So
bleiben beide unabhängig: Stürzt die Lichtsteuerung ab, läuft der Gesang weiter, und umgekehrt.

Ein Hintergrund-Faden fragt zweimal pro Sekunde http://127.0.0.1:8771/api/stand. Wer den Stand braucht (Mac-Seite,
iPad, Konzert-Check), liest nur den zuletzt geholten Wert und wartet nie. Lief Gesang in dieser Sitzung schon und
antwortet dann nicht mehr, heißt das „weg“: großes Rot, am Pult auf die Clean-Kanäle wechseln. Wurde Gesang
absichtlich beendet, meldet es vorher 1,2 s lang „beendet“; dann gibt es keinen Alarm.
"""
from __future__ import annotations

import json
import logging
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Optional

from . import daten

ADRESSE = "http://127.0.0.1:8771"
ABSTAND_S = 0.5
ANTWORT_S = 1.0      # so lange darf eine Antwort dauern (bei viel Last auf dem Mac)
WEG_NACH_S = 3.0     # so lange ohne Antwort = „Gesang weg“ (2 s gaben unter Volllast schon Fehlalarme)


def app_pfad() -> Optional[Path]:
    """Wo Gesang.app liegt: in der fertigen App unter Contents/Resources, beim Entwickeln in gesang/build."""
    if sys.platform != "darwin":
        return None
    kandidaten = []
    if daten.ALS_APP:
        kandidaten.append(Path(sys.executable).resolve().parent.parent / "Resources" / "Gesang.app")
    kandidaten.append(daten.PROJEKT / "gesang" / "build" / "Gesang.app")
    for k in kandidaten:
        if (k / "Contents" / "MacOS" / "Gesang").exists():
            return k
    return None


class Gesang:
    def __init__(self, adresse: str = ADRESSE):
        self.adresse = adresse
        self.stand: Optional[dict] = None
        self.zeit = 0.0                       # wann zuletzt eine Antwort kam (monoton)
        self.gesehen = False                  # lief Gesang in dieser Sitzung schon?
        self._verfuegbar = (-99.0, False)     # (wann geprüft, gibt es Gesang.app?) – nicht bei jedem Live-Takt nachsehen
        self._faden: Optional[threading.Thread] = None
        self._halt = threading.Event()

    def starten(self) -> None:
        if self._faden is None:
            self._faden = threading.Thread(target=self._schleife, name="Gesang", daemon=True)
            self._faden.start()

    def stoppen(self) -> None:
        self._halt.set()

    def _schleife(self) -> None:
        while not self._halt.wait(ABSTAND_S):
            self.holen()

    def holen(self) -> Optional[dict]:
        try:
            with urllib.request.urlopen(self.adresse + "/api/stand", timeout=ANTWORT_S) as antwort:
                stand = json.load(antwort)
            # „beendet“ = absichtlich zugemacht (⌘Q): danach kein Alarm, wenn es nicht mehr antwortet
            self.stand, self.zeit, self.gesehen = stand, time.monotonic(), stand.get("zustand") != "beendet"
            return stand
        except (OSError, ValueError):
            return None

    @property
    def laeuft(self) -> bool:
        return (self.stand is not None and time.monotonic() - self.zeit < WEG_NACH_S
                and self.stand.get("zustand") != "beendet")

    def verfuegbar(self) -> bool:
        jetzt = time.monotonic()
        if jetzt - self._verfuegbar[0] > 10.0:
            self._verfuegbar = (jetzt, app_pfad() is not None)
        return self._verfuegbar[1]

    def zustand(self) -> dict:
        """Für Mac-Seite, iPad und Konzert-Check. Kurz und ohne Einstellungen."""
        if self.laeuft:
            s = self.stand
            linien = [{k: l.get(k) for k in ("nummer", "name", "an", "zustand", "preset", "ein_db", "aus_db", "komp_db",
                                             "ausgelassen", "gruende", "eingang_still", "uebersteuert", "clean_kanal", "eingang", "ausgang")}
                      for l in s.get("linien", [])]
            return {"laeuft": True, "zustand": s.get("zustand"), "meldung": s.get("meldung", ""), "banner": s.get("banner", ""),
                    "banner_art": s.get("banner_art", ""), "geraet": s.get("geraet"), "linien": linien,
                    "version": s.get("version"), "verfuegbar": True, "handy_an": bool(s.get("handy_an"))}
        weg = self.gesehen
        return {"laeuft": False, "weg": weg, "verfuegbar": self.verfuegbar(), "linien": [],
                "banner": "GESANG-PROGRAMM ANTWORTET NICHT – AM PULT AUF DIE CLEAN-KANÄLE WECHSELN" if weg else "",
                "banner_art": "rot" if weg else ""}

    def oeffnen(self) -> None:
        """Gesang-Programm starten (eigener Prozess, nicht an die Lichtsteuerung gebunden)."""
        pfad = app_pfad()
        if pfad is None:
            raise ValueError("Das Gesang-Programm gibt es nur auf dem Mac (und es fehlt in dieser Version).")
        subprocess.Popen(["open", "-a", str(pfad)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        logging.info("Gesang-Programm geöffnet: %s", pfad)

    def check_punkt(self) -> Optional[tuple]:
        """(Stufe, Text) für den Konzert-Check, oder None (Gesang wird nicht benutzt)."""
        z = self.zustand()
        if not z["laeuft"]:
            if z.get("weg"):
                return ("problem", "Das Gesang-Programm antwortet nicht mehr. Am Pult auf die Clean-Kanäle wechseln, "
                                   "dann Gesang neu öffnen (Reiter Gesang).")
            return None
        aktive = [l for l in z["linien"] if l.get("an")]
        if z["zustand"] in ("geraet_fehlt", "fehler"):
            return ("problem", f"Gesang: {z['meldung'] or 'Ton-Gerät fehlt'}. Am Pult die Clean-Kanäle nehmen.")
        if not aktive:
            return ("hinweis", "Gesang läuft, aber kein Kanal ist an (im Gesang-Programm: Setup → Kanäle).")
        schlecht = [l for l in aktive if l.get("zustand") in ("clean_fehler", "kanal_fehlt")]
        if schlecht:
            return ("problem", "Gesang: " + ", ".join(f"{l['name']} {'CLEAN wegen Fehler' if l['zustand'] == 'clean_fehler' else 'Kanal fehlt'}"
                                                       for l in schlecht) + ".")
        still = [l for l in aktive if l.get("eingang_still")]
        if still:
            return ("problem", "Gesang: " + ", ".join(f"{l['name']} bekommt nichts vom X32 (USB {l.get('eingang')})" for l in still)
                    + ". Am X32 Routing → Card Out prüfen.")
        teils = [l for l in aktive if l.get("zustand") in ("ausgelassen", "clean", "bypass", "stumm")]
        if teils:
            return ("hinweis", "Gesang: " + ", ".join(f"{l['name']} {l['zustand']}" for l in teils) + ".")
        ohne_clean = [l for l in aktive if not (l.get("clean_kanal") or "").strip()]
        if ohne_clean:
            return ("hinweis", "Gesang: Clean-Kanal fehlt bei " + ", ".join(l["name"] for l in ohne_clean)
                    + " (im Gesang-Setup eintragen – das steht im Notfall im roten Banner).")
        laut = [l for l in aktive if l.get("uebersteuert")]
        if laut:
            return ("hinweis", "Gesang: Eingang übersteuert bei " + ", ".join(l["name"] for l in laut)
                    + " – am X32 den Gain dieses Kanals etwas zurückdrehen.")
        anzahl = "1 Kanal" if len(aktive) == 1 else f"{len(aktive)} Kanäle"
        return ("ok", f"Gesang läuft: {anzahl} ({', '.join(l['name'] for l in aktive)}).")
