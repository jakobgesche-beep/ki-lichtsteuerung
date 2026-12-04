"""Kurznachrichten zwischen den fünf Plätzen (Ersatz für ein Intercom).

Fertige Knöpfe („Achtung“, „Los“, „Mikro tauschen“, „Problem Ton“, „Hilfe“) oder ein kurzer Text, an einen Platz
oder an alle. Beim Empfänger blinkt es groß, bis jemand an diesem Platz „OK“ drückt; der Absender sieht das ✓.
Die Nachrichten liegen nur im Speicher (die letzten 30) und stehen zusätzlich im Rückblick des Abends.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime
from typing import Callable, Optional

from .ablauf import PLAETZE

VORLAGEN = {"achtung": "Achtung!", "los": "Los!", "mikro": "Mikro tauschen", "ton": "Problem Ton",
            "licht": "Problem Licht", "hilfe": "Hilfe, bitte kommen", "pause": "Kurz warten"}
EMPFAENGER = {"alle": "Alle", **PLAETZE}
MAX_NACHRICHTEN = 30
TEXT_MAX = 80


class Nachrichten:
    def __init__(self, uhr: Callable[[], float] = time.time, beim_senden: Optional[Callable[[dict], None]] = None):
        self.uhr = uhr
        self.beim_senden = beim_senden
        self.liste: list = []
        self.nummer = 0
        self.sperre = threading.Lock()

    def senden(self, von: str, an: str, art: Optional[str] = None, text: Optional[str] = None, name: str = "") -> dict:
        if von not in PLAETZE:
            raise ValueError("Unbekannter Absender.")
        if an not in EMPFAENGER:
            raise ValueError("An wen? Einen Platz oder alle.")
        inhalt = VORLAGEN.get(art or "") or " ".join(str(text or "").split())[:TEXT_MAX]
        if not inhalt:
            raise ValueError("Leere Nachricht.")
        with self.sperre:
            self.nummer += 1
            jetzt = self.uhr()
            nachricht = {"nr": self.nummer, "von": von, "von_name": " ".join(str(name).split())[:40], "an": an,
                         "art": art if art in VORLAGEN else "text", "text": inhalt,
                         "zeit": datetime.fromtimestamp(jetzt).strftime("%H:%M"), "gesehen": []}
            self.liste.append(nachricht)
            del self.liste[:-MAX_NACHRICHTEN]
        if self.beim_senden is not None:
            self.beim_senden(nachricht)
        return nachricht

    def gesehen(self, nr: int, platz: str) -> None:
        """„OK“ an einem Platz: Die Nachricht hört dort auf zu blinken (für alle Geräte dieses Platzes)."""
        if platz not in PLAETZE:
            raise ValueError("Unbekannter Platz.")
        with self.sperre:
            for nachricht in self.liste:
                if nachricht["nr"] == nr and platz not in nachricht["gesehen"]:
                    nachricht["gesehen"].append(platz)

    def offen_fuer(self, platz: str) -> list:
        """Was an diesem Platz noch blinkt: an ihn oder an alle, nicht von ihm selbst, noch nicht mit OK bestätigt."""
        with self.sperre:
            return [dict(n) for n in self.liste if n["an"] in ("alle", platz) and n["von"] != platz
                    and platz not in n["gesehen"]]

    def stand(self) -> dict:
        """Für alle Plätze gleich (jeder filtert selbst): die letzten Nachrichten und die Knöpfe."""
        with self.sperre:
            return {"liste": [dict(n, gesehen=list(n["gesehen"])) for n in self.liste[-15:]], "nummer": self.nummer,
                    "vorlagen": VORLAGEN, "empfaenger": EMPFAENGER}

