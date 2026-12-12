"""Koppeln: Welche iPads das Pult über das WLAN bedienen dürfen – auch nach einem Neustart.

So geht es:
    Am MacBook „iPad koppeln“ drücken. Dann ist 5 Minuten lang ein Kopplungsfenster offen, mit einer
    6-stelligen PIN (steht auch im QR-Code). Das iPad schickt PIN und Namen und bekommt einen langen,
    zufälligen Schlüssel. Den merkt es sich; das MacBook speichert davon nur einen Fingerabdruck (SHA-256)
    in daten/netz_geraete.json. Wer die Datei liest, kann sich damit nicht anmelden.

Sicherheit:
    Ohne offenes Fenster wird keine PIN angenommen. 5 falsche PINs von einem Gerät: 30 s warten,
    30 falsche insgesamt: Fenster zu. Höchstens 10 Geräte; jedes lässt sich am MacBook einzeln entfernen.
    Die Verbindung ist nicht verschlüsselt: nur im eigenen WLAN der Technik-AG benutzen.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import threading
import time
from pathlib import Path
from typing import Optional

from . import daten

FENSTER_S = 300.0
PIN_STELLEN = 6
FEHLVERSUCHE_PRO_GERAET = 5
SPERRE_GERAET_S = 30.0
FEHLVERSUCHE_GESAMT = 30
MAX_GERAETE = 10
ZULETZT_SPEICHERN_S = 60.0     # „zuletzt gesehen“ höchstens einmal pro Minute auf die Platte
# Wo auf dem Gerät gekoppelt wurde: Safari und das Symbol auf dem Home-Bildschirm merken sich die Kopplung getrennt
ARTEN = {"symbol": "Symbol", "safari": "Safari", "browser": "Browser"}
# Welcher Platz ein Gerät ist – das legt das MacBook beim Öffnen des Fensters fest, nicht das Gerät selbst.
# „ipad“ = Lichtpult (darf alles), die anderen sehen den Ablauf und Nachrichten (Funk schaltet den Ablauf weiter).
# „station“ = zweiter Laptop mit der vollen Oberfläche vom MacBook (station.py); er darf auch alles wie das iPad.
ROLLEN = {"ipad": "Lichtpult", "station": "Zweiter Laptop", "ton": "Ton FOH", "monitor": "Monitor", "funk": "Funk + Ablauf"}
PLATZ_VON_ROLLE = {"ipad": "licht", "handy": "licht", "station": "licht", "ton": "ton", "monitor": "monitor",
                   "funk": "funk"}
# Bis 3.4 gab es den Platz „Gesang“ (Gesang-Programm). Seit 4.0 ist er weg: Solche Geräte sehen nur noch zu (wie Ton FOH)
# und werden nie zum Lichtpult.
ALTE_ROLLEN = {"gesang": "ton"}


def platz_von(rolle: str) -> str:
    """Der Arbeitsplatz zu einer Rolle (alte Einträge ohne Rolle sind iPad-Pulte). Eine unbekannte Rolle darf nur
    zusehen – sie wird nie zum Lichtpult."""
    rolle = str(rolle or "ipad")
    return PLATZ_VON_ROLLE.get(ALTE_ROLLEN.get(rolle, rolle), "ton")


def fingerabdruck(token: str) -> str:
    return hashlib.sha256(str(token or "").encode("utf-8")).hexdigest()


class Kopplung:
    def __init__(self, pfad: Path, uhr=time.time, monoton=time.monotonic):
        self.pfad = Path(pfad)
        self.uhr, self.monoton = uhr, monoton
        self.sperre = threading.Lock()
        roh = daten.lese_json_sicher(self.pfad, {}) or {}
        self.geraete = [g for g in roh.get("geraete", []) if isinstance(g, dict) and len(str(g.get("hash", ""))) == 64]
        for g in self.geraete:
            if g.get("rolle") in ALTE_ROLLEN:
                g["rolle"] = ALTE_ROLLEN[g["rolle"]]
        self.pin: Optional[str] = None
        self.fenster_bis = 0.0
        self.fenster_rolle = "ipad"
        self.fehlversuche: dict = {}                 # Adresse -> (Anzahl, gesperrt bis)
        self.fehlversuche_gesamt = 0
        self._gespeichert = 0.0
        self.aenderung = 0                            # zählt hoch, wenn Geräte wegfallen (verbundene werden getrennt)

    # --- Fenster am MacBook -----------------------------------------------------------

    def fenster_oeffnen(self, rolle: str = "ipad") -> dict:
        if rolle not in ROLLEN:
            raise ValueError("Unbekannter Platz.")
        with self.sperre:
            self.fenster_rolle = rolle
            self.pin = "".join(str(secrets.randbelow(10)) for _ in range(PIN_STELLEN))
            self.fenster_bis = self.monoton() + FENSTER_S
            self.fehlversuche, self.fehlversuche_gesamt = {}, 0
        return self.fenster()

    def fenster_schliessen(self) -> None:
        with self.sperre:
            self.pin, self.fenster_bis = None, 0.0

    def fenster(self) -> dict:
        rest = self.fenster_bis - self.monoton()
        if self.pin is None or rest <= 0:
            return {"offen": False, "pin": None, "rest_s": 0, "rolle": self.fenster_rolle}
        return {"offen": True, "pin": self.pin, "rest_s": int(rest), "rolle": self.fenster_rolle}

    # --- iPad meldet sich ------------------------------------------------------------

    def koppeln(self, pin: str, name: str, adresse: str, rolle: Optional[str] = None, art: str = "") -> str:
        """Neues Gerät. `art`: wo auf dem Gerät gekoppelt wurde („symbol“ = Home-Bildschirm, „safari“, „browser“).
        `rolle`: ohne Angabe die Rolle, für die das Fenster am MacBook geöffnet wurde.
        Koppelt dasselbe Gerät (gleicher Name, gleiche Adresse) noch einmal, ersetzt es seinen alten Eintrag –
        so sammeln sich keine gleichnamigen Einträge, von denen man am Abend den falschen entfernt."""
        jetzt = self.monoton()
        with self.sperre:
            if self.pin is None or jetzt >= self.fenster_bis:
                raise PermissionError("Am MacBook zuerst „iPad koppeln“ drücken (das Kopplungsfenster ist zu).")
            anzahl, bis = self.fehlversuche.get(adresse, (0, 0.0))
            if jetzt < bis:
                raise PermissionError(f"Zu viele falsche PINs. Bitte {int(bis - jetzt) + 1} s warten.")
            if not hmac.compare_digest(str(pin or "").replace(" ", "").encode(), self.pin.encode()):
                anzahl += 1
                self.fehlversuche[adresse] = (0, jetzt + SPERRE_GERAET_S) if anzahl >= FEHLVERSUCHE_PRO_GERAET else (anzahl, 0.0)
                self.fehlversuche_gesamt += 1
                if self.fehlversuche_gesamt >= FEHLVERSUCHE_GESAMT:
                    self.pin, self.fenster_bis = None, 0.0
                    logging.warning("Kopplung: zu viele falsche PINs, Fenster geschlossen")
                logging.warning("Kopplung: falsche PIN von %s", adresse)
                raise PermissionError("Falsche PIN.")
            token = secrets.token_urlsafe(32)
            rolle = rolle or self.fenster_rolle
            name = " ".join(str(name or "iPad").split())[:40] or "iPad"
            art = art if art in ARTEN else ""
            ersetzt = [g for g in self.geraete if g["name"] == name and g.get("ip") == adresse]
            self.geraete = [g for g in self.geraete if g not in ersetzt]
            if not ersetzt:
                name = self._freier_name(name)
            self.geraete.append({"name": name, "rolle": rolle if rolle in PLATZ_VON_ROLLE else "ipad",
                                 "hash": fingerabdruck(token), "seit": self._datum(), "zuletzt": self._datum(),
                                 "ip": adresse, "art": art})
            del self.geraete[:-MAX_GERAETE]
            self.pin, self.fenster_bis = None, 0.0           # ein Fenster koppelt genau ein Gerät
            if ersetzt:
                self.aenderung += 1                          # alte Verbindung dieses Geräts trennen
            self._speichern()
        logging.info("Kopplung: %s „%s“ als %s (%s%s)", "Gerät neu gekoppelt, alter Eintrag ersetzt:" if ersetzt else "neues Gerät",
                     name, ROLLEN.get(rolle, "Lichtpult"), adresse, f", {ARTEN[art]}" if art else "")
        return token

    def pruefen(self, token: str, adresse: Optional[str] = None) -> Optional[dict]:
        """Das gekoppelte Gerät zu diesem Schlüssel, oder None."""
        gesucht = fingerabdruck(token)
        with self.sperre:
            for geraet in self.geraete:
                if hmac.compare_digest(gesucht, geraet["hash"]):
                    geraet["zuletzt"] = self._datum()
                    if adresse:
                        geraet["ip"] = adresse
                    if self.monoton() - self._gespeichert > ZULETZT_SPEICHERN_S:
                        self._speichern()
                    return dict(geraet)
        return None

    # --- Verwalten am MacBook --------------------------------------------------------

    def liste(self, verbunden=frozenset()) -> list:
        """Für die Anzeige am MacBook. `verbunden`: Fingerabdrücke der Geräte, die gerade verbunden sind."""
        return [{"nummer": i, "name": g["name"], "rolle": g.get("rolle", "ipad"),
                 "platz": platz_von(g.get("rolle")), "rolle_name": ROLLEN.get(g.get("rolle", "ipad"), "Lichtpult"),
                 "seit": g.get("seit", ""),
                 "zuletzt": g.get("zuletzt", ""), "ip": g.get("ip", ""), "art": ARTEN.get(g.get("art", ""), ""),
                 "verbunden": g["hash"] in verbunden} for i, g in enumerate(self.geraete)]

    def hashes(self) -> set:
        with self.sperre:
            return {g["hash"] for g in self.geraete}

    def entfernen(self, nummer: int) -> None:
        """Am MacBook entfernt: Steht im Logbuch (wer, welche Adresse) – und das Gerät wird sofort getrennt."""
        with self.sperre:
            if not 0 <= nummer < len(self.geraete):
                raise ValueError("Dieses Gerät gibt es nicht.")
            weg = self.geraete.pop(nummer)
            self.aenderung += 1
            self._speichern()
        logging.warning("Kopplung: „%s“ (%s) am MacBook entfernt – muss neu gekoppelt werden",
                        weg["name"], weg.get("ip") or "Adresse unbekannt")

    def alle_entfernen(self) -> None:
        with self.sperre:
            anzahl = len(self.geraete)
            self.geraete = []
            self.aenderung += 1
            self._speichern()
        logging.warning("Kopplung: alle %d Geräte am MacBook entfernt", anzahl)

    def hat_ipad(self) -> bool:
        return any(g.get("rolle", "ipad") == "ipad" for g in self.geraete)

    def hat_geraet(self) -> bool:
        """Irgendein Gerät gekoppelt (auch ein Handy für Funk oder Ton): Dann soll der Netz-Server beim Start laufen."""
        return bool(self.geraete)

    # --- intern -------------------------------------------------------------------

    def _freier_name(self, name: str) -> str:
        """Zwei verschiedene iPads mit demselben Namen bekommen „… 2“: Sonst weiß am MacBook niemand, welches welches ist."""
        vorhanden = {g["name"] for g in self.geraete}
        if name not in vorhanden:
            return name
        nummer = 2
        while f"{name[:36]} {nummer}" in vorhanden:
            nummer += 1
        return f"{name[:36]} {nummer}"

    def _datum(self) -> str:
        return time.strftime("%d.%m.%Y %H:%M", time.localtime(self.uhr()))

    def _speichern(self) -> None:
        self._gespeichert = self.monoton()
        daten.schreibe_json(self.pfad, {"_hinweis": "Gekoppelte iPads (nur Fingerabdrücke der Schlüssel).",
                                        "geraete": self.geraete})
