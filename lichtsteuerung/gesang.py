"""Gesang (eigenes Programm, siehe gesang/): Die Lichtsteuerung zeigt an, was es tut.

Einstellen geht im Gesang-Programm selbst (Fenster am Mac, Handy oder iPad über dessen eigene Kopplung). Dazu kommen
nur ein paar Schalter über MIDI-Tasten (stumm, Clean, Effekte aus, Hall, Echo, Szene laden): Die gehen als Auftrag an
einen eigenen Faden, der Gesang über 127.0.0.1:8771 fragt – eine MIDI-Taste wartet also nie auf Gesang. Beide Programme
bleiben unabhängig: Stürzt die Lichtsteuerung ab, läuft der Gesang weiter, und umgekehrt.

Ein Hintergrund-Faden fragt zweimal pro Sekunde http://127.0.0.1:8771/api/stand. Wer den Stand braucht (Mac-Seite,
iPad, Konzert-Check), liest nur den zuletzt geholten Wert und wartet nie. Lief Gesang in dieser Sitzung schon und
antwortet dann nicht mehr, heißt das „weg“: großes Rot, am Pult auf die Clean-Kanäle wechseln. Wurde Gesang
absichtlich beendet, meldet es vorher 1,2 s lang „beendet“; dann gibt es keinen Alarm.
"""
from __future__ import annotations

import json
import logging
import queue
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional

from . import daten

ADRESSE = "http://127.0.0.1:8771"
ABSTAND_S = 0.5
ANTWORT_S = 1.0      # so lange darf eine Antwort dauern (bei viel Last auf dem Mac)
WEG_NACH_S = 3.0     # so lange ohne Antwort = „Gesang weg“ (2 s gaben unter Volllast schon Fehlalarme)
BEFEHL_S = 1.5       # so lange darf ein Schalt-Befehl (MIDI-Taste) dauern
SZENEN_S = 10.0      # so oft wird die Liste der Gesang-Szenen geholt (für die MIDI-Belegung)
LINIEN = 4
# MIDI-Schalter: (Feld in den Gesang-Einstellungen, Name für Menschen)
SCHALTER = {"stumm": ("stumm", "Stumm"), "clean": ("clean", "Clean"), "bypass": ("bypass", "Effekte aus"),
            "hall": ("hall_an", "Hall"), "echo": ("echo_an", "Echo"), "tonhoehe": ("tonhoehe_an", "Tonhöhe")}
# Gesang-Platz (Handy-Seite /platz/): wie viel Hall, Echo und Tonhöhe – alles von 0 bis 1
MISCHER = {"hall_mix": "Hall", "echo_mix": "Echo", "tonhoehe_staerke": "Tonhöhe"}
EFFEKTE_S = 1.0      # so oft werden die Schalter geholt, solange ein Gesang-Platz verbunden ist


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
        self.szenen_namen: list = []          # Gesang-Szenen (für die MIDI-Belegung), alle 10 s neu geholt
        self._szenen_zeit = -99.0
        # Für den Gesang-Platz: Schalter und Anteile pro Linie (nur geholt, solange jemand zusieht)
        self.effekte: list = []
        self._effekte_zeit = -99.0
        self.effekte_gewuenscht = -99.0       # zuletzt gewünscht (monoton); der Netz-Takt setzt es
        self.letzte_szene = ""                # zuletzt über die Lichtsteuerung geladen
        self._befehle: queue.Queue = queue.Queue(maxsize=32)
        self._befehl_faden: Optional[threading.Thread] = None
        self._befehl_sperre = threading.Lock()

    def starten(self) -> None:
        if self._faden is None:
            self._faden = threading.Thread(target=self._schleife, name="Gesang", daemon=True)
            self._faden.start()

    def stoppen(self) -> None:
        self._halt.set()

    def _schleife(self) -> None:
        while not self._halt.wait(ABSTAND_S):
            self.holen()
            if self.laeuft and time.monotonic() - self._szenen_zeit > SZENEN_S:
                self._szenen_zeit = time.monotonic()
                try:
                    self.szenen_namen = list(self._anfrage("GET", "/api/szenen").get("namen") or [])
                except ValueError:
                    pass
            jetzt = time.monotonic()
            if self.laeuft and jetzt - self.effekte_gewuenscht < 5.0 and jetzt - self._effekte_zeit > EFFEKTE_S:
                self.effekte_holen()

    def effekte_holen(self) -> None:
        """Schalter und Anteile pro Linie aus den Gesang-Einstellungen (für die Knöpfe am Gesang-Platz)."""
        self._effekte_zeit = time.monotonic()
        felder = [f for f, _ in SCHALTER.values()] + list(MISCHER)
        try:
            linien = (self._anfrage("GET", "/api/einstellungen").get("linien") or [])[:LINIEN]
        except ValueError:
            return
        self.effekte = [{f: l.get(f) for f in felder} for l in linien]

    def effekte_stand(self) -> dict:
        """Für den Gesang-Platz: pro Linie Name, an, Schalter und Anteile; dazu die Szenen."""
        if not self.laeuft:
            return {"laeuft": False, "linien": [], "szenen": [], "letzte_szene": self.letzte_szene}
        namen = self.linien_namen() or []
        stand_linien = (self.stand or {}).get("linien") or []
        linien = []
        for i, name in enumerate(namen):
            werte = self.effekte[i] if i < len(self.effekte) else {}
            an = bool(stand_linien[i].get("an")) if i < len(stand_linien) else False
            linien.append({"nummer": i + 1, "name": name, "an": an,
                           **{k: bool(werte.get(f)) for k, (f, _) in SCHALTER.items()},
                           **{f: werte.get(f) for f in MISCHER}})
        return {"laeuft": True, "linien": linien, "szenen": list(self.szenen_namen), "letzte_szene": self.letzte_szene,
                "geholt": bool(self.effekte)}

    def mischen(self, linie: int, feld: str, wert: float) -> str:
        """Anteil von Hall, Echo oder Tonhöhe (0 bis 1) einer Linie. Wartet auf Gesang (bis 1,5 s)."""
        if feld not in MISCHER:
            raise ValueError("Diesen Regler gibt es nicht.")
        if not 1 <= linie <= LINIEN:
            raise ValueError("Diese Linie gibt es nicht.")
        wert = min(1.0, max(0.0, float(wert)))
        self._anfrage("POST", "/api/setzen", {"linie": linie - 1, "werte": {feld: wert}})
        if linie - 1 < len(self.effekte):
            self.effekte[linie - 1][feld] = wert
        return f"Gesang Linie {linie}: {MISCHER[feld]} {round(wert * 100)} %"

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

    # --- Schalten über MIDI-Tasten --------------------------------------------------

    def linien_namen(self) -> Optional[list]:
        """Namen der 4 Linien, wenn Gesang läuft (für die MIDI-Belegung), sonst None."""
        if not self.laeuft:
            return None
        return [l.get("name") or f"Linie {i + 1}" for i, l in enumerate((self.stand or {}).get("linien", [])[:LINIEN])]

    def _anfrage(self, methode: str, pfad: str, inhalt: Optional[dict] = None) -> dict:
        """Eine Anfrage an Gesang. Fehler kommen als ValueError mit einem Satz für Menschen."""
        daten_roh = json.dumps(inhalt).encode() if inhalt is not None else None
        anfrage = urllib.request.Request(self.adresse + pfad, data=daten_roh, method=methode,
                                         headers={"Content-Type": "application/json"} if daten_roh else {})
        try:
            with urllib.request.urlopen(anfrage, timeout=BEFEHL_S) as antwort:
                return json.load(antwort)
        except urllib.error.HTTPError as fehler:
            try:
                text = json.load(fehler).get("fehler") or ""
            except Exception:
                text = ""
            raise ValueError(text or f"Gesang sagt Nein ({fehler.code}).") from None
        except (OSError, ValueError):
            raise ValueError("Gesang antwortet nicht (läuft das Gesang-Programm?).") from None

    def schalten(self, art: str, ziel: str = "", an: Optional[bool] = None) -> str:
        """art „linie“ (ziel z. B. „stumm:1“), „alle_stumm“ oder „szene“ (ziel = Name). an: True/False, None = umschalten.
        Wartet auf Gesang (bis 1,5 s) – darum nur aus dem Befehls-Faden aufrufen, nie aus MIDI oder dem Bild-Takt."""
        if art == "szene":
            self._anfrage("POST", "/api/szene/laden", {"name": ziel})
            self.letzte_szene = ziel
            self._effekte_zeit = -99.0                       # Knöpfe am Gesang-Platz gleich neu holen
            return f"Gesang: Szene „{ziel}“ geladen"
        linien = (self._anfrage("GET", "/api/einstellungen").get("linien") or [])[:LINIEN]
        if not linien:
            raise ValueError("Gesang hat keine Linien.")
        if art == "alle_stumm":
            aktive = [i for i, l in enumerate(linien) if l.get("an")] or list(range(len(linien)))
            neu = (not all(linien[i].get("stumm") for i in aktive)) if an is None else bool(an)
            for i in range(len(linien)):
                if bool(linien[i].get("stumm")) != neu:
                    self._anfrage("POST", "/api/setzen", {"linie": i, "werte": {"stumm": neu}})
            return "Gesang: alle Linien stumm" if neu else "Gesang: alle Linien wieder an"
        schalter, _, nummer = ziel.partition(":")
        if art != "linie" or schalter not in SCHALTER or not nummer.isdigit() or not 1 <= int(nummer) <= len(linien):
            raise ValueError("Diesen Gesang-Schalter gibt es nicht.")
        i = int(nummer) - 1
        feld, name = SCHALTER[schalter]
        alt = bool(linien[i].get(feld))
        neu = (not alt) if an is None else bool(an)
        if neu != alt:
            self._anfrage("POST", "/api/setzen", {"linie": i, "werte": {feld: neu}})
            if i < len(self.effekte):
                self.effekte[i][feld] = neu
        was = ("Effekte aus" if neu else "Effekte wieder an") if schalter == "bypass" else f"{name} {'an' if neu else 'aus'}"
        return f"Gesang {linien[i].get('name') or f'Linie {i + 1}'}: {was}"

    def befehl(self, art: str, ziel: str = "", an: Optional[bool] = None, fertig=None) -> None:
        """Für MIDI-Tasten: kommt in eine Warteschlange, ein eigener Faden schickt es an Gesang. fertig(ok, text)."""
        with self._befehl_sperre:
            if self._befehl_faden is None or not self._befehl_faden.is_alive():
                self._befehl_faden = threading.Thread(target=self._befehle_abarbeiten, name="Gesang-Befehle", daemon=True)
                self._befehl_faden.start()
        try:
            self._befehle.put_nowait((art, ziel, an, fertig))
        except queue.Full:
            if fertig:
                fertig(False, "Gesang: zu viele Tastendrücke auf einmal – kurz warten.")

    def _befehle_abarbeiten(self) -> None:
        while not self._halt.is_set():
            try:
                art, ziel, an, fertig = self._befehle.get(timeout=1.0)
            except queue.Empty:
                continue
            try:
                ok, text = True, self.schalten(art, ziel, an)
                logging.info("MIDI → %s", text)
            except ValueError as fehler:
                ok, text = False, f"Gesang: {fehler}"
            except Exception as fehler:                    # nie den Faden verlieren
                logging.exception("Gesang-Befehl")
                ok, text = False, f"Gesang: {fehler}"
            if fertig:
                try:
                    fertig(ok, text)
                except Exception:
                    logging.exception("Gesang-Befehl: Rückmeldung")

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
