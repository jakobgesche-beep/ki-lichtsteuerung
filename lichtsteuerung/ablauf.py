"""Show-Ablauf: die Reihenfolge des Abends für alle fünf Plätze.

Punkte: Song, Rede, Ansage, Pause, Umbau, Sonstiges. Jeder Punkt hat pro Platz eine kurze Notiz:
Licht (Seite / Cue), Ton FOH, Monitor, Gesang (Szene) und Funk. Dazu ein Mikro-Plan (welches Funkmikro hat wer).

Platz 5 (Funk + Ablauf) drückt „Weiter“. Jeder Platz sieht „Jetzt“ und „Als nächstes“ und seine eigene Notiz.
Auf Wunsch schaltet das Licht beim Weiter auf die Fader-Seite, die beim Punkt steht.
Die Datei liegt in cues/ablauf.json und kommt so mit in die Sicherung.
"""
from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from . import daten

ARTEN = {"song": "Song", "rede": "Rede", "ansage": "Ansage", "pause": "Pause", "umbau": "Umbau", "sonst": "Sonstiges"}
PLAETZE = {"licht": "Licht", "ton": "Ton FOH", "monitor": "Monitor", "gesang": "Gesang", "funk": "Funk + Ablauf"}
MAX_PUNKTE = 80
MAX_MIKROS = 16
TITEL_MAX = 60
NOTIZ_MAX = 300
NAME_MAX = 24


def _text(wert, laenge: int) -> str:
    return " ".join(str(wert or "").split())[:laenge]


def _punkt(roh: dict, seiten: int) -> dict:
    """Ein Punkt in sauberer Form (fehlende Felder leer, zu lange Texte gekürzt)."""
    if not isinstance(roh, dict):
        raise ValueError("Ein Punkt im Ablauf ist kaputt.")
    art = roh.get("art") if roh.get("art") in ARTEN else "sonst"
    titel = _text(roh.get("titel"), TITEL_MAX) or ARTEN[art]
    notizen_roh = roh.get("notizen") if isinstance(roh.get("notizen"), dict) else {}
    notizen = {platz: _text(notizen_roh.get(platz), NOTIZ_MAX) for platz in PLAETZE}
    seite = roh.get("seite")
    seite = int(seite) if isinstance(seite, (int, float)) and not isinstance(seite, bool) and 1 <= seite <= seiten else None
    mikros_roh = roh.get("mikros") if isinstance(roh.get("mikros"), dict) else {}
    mikros = {_text(m, NAME_MAX): _text(p, NAME_MAX) for m, p in list(mikros_roh.items())[:MAX_MIKROS]
              if _text(m, NAME_MAX) and _text(p, NAME_MAX)}
    return {"art": art, "titel": titel, "song": _text(roh.get("song"), 80) or None, "notizen": notizen,
            "seite": seite, "mikros": mikros}


def tausch(vorher: Optional[dict], jetzt: Optional[dict]) -> list:
    """Was die Funk-Person beim Wechsel tun muss, zum Beispiel „Funk 2: Max → Lea“."""
    alt = (vorher or {}).get("mikros") or {}
    neu = (jetzt or {}).get("mikros") or {}
    schritte = []
    for mikro in list(neu) + [m for m in alt if m not in neu]:
        a, b = alt.get(mikro), neu.get(mikro)
        if a == b:
            continue
        if a and b:
            schritte.append({"mikro": mikro, "von": a, "an": b, "text": f"{mikro}: {a} → {b}"})
        elif b:
            schritte.append({"mikro": mikro, "von": None, "an": b, "text": f"{mikro} an {b}"})
        else:
            schritte.append({"mikro": mikro, "von": a, "an": None, "text": f"{mikro} von {a} zurück"})
    return schritte


class Ablauf:
    def __init__(self, pfad: Path, seiten: int = 4, uhr: Callable[[], float] = time.time):
        self.pfad = Path(pfad)
        self.seiten = seiten
        self.uhr = uhr
        roh = daten.lese_json_sicher(self.pfad, {}) or {}
        self.punkte = []
        for eintrag in (roh.get("punkte") or [])[:MAX_PUNKTE]:
            try:
                self.punkte.append(_punkt(eintrag, seiten))
            except ValueError:
                continue
        aktuell = roh.get("aktuell", -1)
        self.aktuell = aktuell if isinstance(aktuell, int) and -1 <= aktuell < len(self.punkte) else -1
        self.seit: Optional[float] = roh.get("seit") if isinstance(roh.get("seit"), (int, float)) else None
        self.licht_seite_folgen = roh.get("licht_seite_folgen") is True
        self.akkus = {_text(m, NAME_MAX): str(z) for m, z in (roh.get("akkus") or {}).items()
                      if _text(m, NAME_MAX)} if isinstance(roh.get("akkus"), dict) else {}

    def _speichern(self) -> None:
        daten.schreibe_json(self.pfad, {"punkte": self.punkte, "aktuell": self.aktuell, "seit": self.seit,
                                        "licht_seite_folgen": self.licht_seite_folgen, "akkus": self.akkus})

    # --- Bearbeiten (am MacBook) ---------------------------------------------------------

    def punkte_setzen(self, punkte: list) -> None:
        """Die ganze Liste auf einmal (der Editor schickt immer alles). Die Stelle des Abends bleibt, so gut es geht."""
        if not isinstance(punkte, list):
            raise ValueError("Der Ablauf muss eine Liste sein.")
        if len(punkte) > MAX_PUNKTE:
            raise ValueError(f"Höchstens {MAX_PUNKTE} Punkte.")
        self.punkte = [_punkt(p, self.seiten) for p in punkte]
        self.aktuell = min(self.aktuell, len(self.punkte) - 1)
        self._speichern()

    def aus_setlist(self, songs: list) -> int:
        """Hängt die Songs der Setlist an, die noch nicht im Ablauf stehen. Gibt die Anzahl zurück."""
        schon = {p["song"] for p in self.punkte if p["song"]}
        neu = [s for s in songs if s and s not in schon][:MAX_PUNKTE - len(self.punkte)]
        self.punkte += [_punkt({"art": "song", "titel": s, "song": s}, self.seiten) for s in neu]
        if neu:
            self._speichern()
        return len(neu)

    def licht_folgen_setzen(self, an: bool) -> None:
        self.licht_seite_folgen = bool(an)
        self._speichern()

    # --- Während der Show ----------------------------------------------------------------

    def gehe_zu(self, index: int) -> Optional[dict]:
        """-1 = vor dem ersten Punkt (Einlass). Gibt den neuen Punkt zurück."""
        if not isinstance(index, int) or not -1 <= index < len(self.punkte):
            raise ValueError("Diesen Punkt gibt es im Ablauf nicht.")
        self.aktuell = index
        self.seit = self.uhr()
        self._speichern()
        return self.jetzt()

    def weiter(self) -> Optional[dict]:
        if self.aktuell >= len(self.punkte) - 1:
            raise ValueError("Das war der letzte Punkt im Ablauf.")
        return self.gehe_zu(self.aktuell + 1)

    def zurueck(self) -> Optional[dict]:
        if self.aktuell < 0:
            raise ValueError("Der Ablauf hat noch nicht angefangen.")
        return self.gehe_zu(self.aktuell - 1)

    def jetzt(self) -> Optional[dict]:
        return self.punkte[self.aktuell] if 0 <= self.aktuell < len(self.punkte) else None

    def naechster(self) -> Optional[dict]:
        i = self.aktuell + 1
        return self.punkte[i] if 0 <= i < len(self.punkte) else None

    def akku_gewechselt(self, mikro: str) -> None:
        name = _text(mikro, NAME_MAX)
        if not name:
            raise ValueError("Welches Mikro?")
        if name not in self.akkus and len(self.akkus) >= MAX_MIKROS:
            raise ValueError(f"Höchstens {MAX_MIKROS} Mikros.")
        self.akkus[name] = datetime.fromtimestamp(self.uhr()).strftime("%H:%M")
        self._speichern()

    def mikros(self) -> list:
        """Alle Mikros, die irgendwo im Plan stehen oder einen Akku-Eintrag haben, mit „Akku gewechselt um“."""
        namen = list(dict.fromkeys([m for p in self.punkte for m in p["mikros"]] + list(self.akkus)))
        return [{"name": m, "akku": self.akkus.get(m)} for m in sorted(namen, key=_natuerlich)]

    def kurz(self) -> dict:
        """Für die laufende Anzeige (Mac, iPad, Plätze): nur Jetzt, Als nächstes und was am Funk zu tun ist."""
        jetzt = self.jetzt()
        vorher = self.punkte[self.aktuell - 1] if self.aktuell >= 1 else None
        return {"aktuell": self.aktuell, "anzahl": len(self.punkte), "jetzt": jetzt, "naechster": self.naechster(),
                "seit": self.seit, "tausch": tausch(vorher, jetzt) if jetzt else [],
                "tausch_naechster": tausch(jetzt, self.naechster()) if self.naechster() else []}

    def zustand(self) -> dict:
        jetzt = self.jetzt()
        vorher = self.punkte[self.aktuell - 1] if self.aktuell >= 1 else None
        return {"punkte": self.punkte, "aktuell": self.aktuell, "jetzt": jetzt, "naechster": self.naechster(),
                "seit": self.seit, "licht_seite_folgen": self.licht_seite_folgen,
                "tausch": tausch(vorher, jetzt) if jetzt else [],
                "tausch_naechster": tausch(jetzt, self.naechster()) if self.naechster() else [],
                "mikros": self.mikros(), "arten": ARTEN, "plaetze": PLAETZE}


def _natuerlich(name: str) -> tuple:
    """„Funk 2“ vor „Funk 10“."""
    teile = name.rsplit(" ", 1)
    return (teile[0], int(teile[1])) if len(teile) == 2 and teile[1].isdigit() else (name, 0)
