"""Werte-Ansicht: Woher kommt welcher Wert? (wie das Fixture Sheet am grandMA)

Beantwortet die Frage „Warum ist das Licht so?“. Läuft nur, solange jemand hinschaut: Die Ansicht fragt etwa
alle halbe Sekunde, dann bleibt das Mitschreiben ANSEHEN_S lang an. Sonst kostet es nichts.

So geht es: Das Pult baut das Bild in Ebenen (Automatik, Fader, Programmer, Halte-Tasten, Not-Tasten …).
Nach jeder Ebene vergleicht es die Werte jedes Geräts mit vorher. Wer einen Wert geändert hat, ist seine Quelle.
Master (Grand, Gruppen-Master, Automatik-Fader) dimmen nur: Sie stehen extra in „gedimmt“.
"""
from __future__ import annotations

from typing import Optional

from .farben import FARBNAMEN, farbe as farbe_von

ANSEHEN_S = 3.0
TEILE = ("helligkeit", "farbe", "position", "gobo", "strobo")
GRENZE = {"helligkeit": 0.004, "farbe": 0.01, "position": 0.3, "strobo": 0.05}


def _wert(e, teil: str):
    if teil == "position":
        return (e.pan, e.tilt)
    if teil == "strobo":
        return e.strobo_hz
    return getattr(e, teil)


def _gesetzt(e, teil: str) -> bool:
    """Hat dieser Wert überhaupt etwas zu sagen? (0 % Helligkeit, kein Strobo, keine Farbe: nein)"""
    wert = _wert(e, teil)
    if teil == "position":
        return wert[0] is not None or wert[1] is not None
    if teil in ("helligkeit", "strobo"):
        return (wert or 0.0) > GRENZE[teil]
    return wert is not None


def _anders(a, b, teil: str) -> bool:
    if teil in ("helligkeit", "strobo"):
        return abs((a or 0.0) - (b or 0.0)) > GRENZE[teil]
    if teil in ("farbe", "position"):
        a, b = a or (None,) * len(b or ()), b or (None,) * len(a or ())
        for x, y in zip(a, b):
            if (x is None) != (y is None) or (x is not None and abs(x - y) > GRENZE[teil]):
                return True
        return False
    return a != b


class Herkunft:
    def __init__(self):
        self.bis = 0.0                 # bis wann mitschreiben (monotonic)
        self.aktiv = False
        self.quellen = {}              # Geräte-id -> {"helligkeit": "Fader 3 · Strophe", ...}
        self.gedimmt = {}              # Geräte-id -> ["Grand 80 %", ...]

    def ansehen(self, jetzt: float) -> None:
        self.bis = jetzt + ANSEHEN_S

    def beginnen(self, jetzt: float, zustand: dict, name: str = "Automatik") -> None:
        """Am Anfang jedes Bildes: alles, was schon da ist, kommt von name (die Automatik ganz unten)."""
        self.aktiv = jetzt < self.bis
        if not self.aktiv:
            return
        self.quellen, self.gedimmt = {}, {}
        for geraet_id, e in zustand.items():
            self.quellen[geraet_id] = {teil: name for teil in TEILE if _gesetzt(e, teil)}

    def schritt(self, vorher: dict, nachher: dict, name: str) -> None:
        """Nach einer Ebene: Was sie geändert hat, kommt jetzt von ihr."""
        if not self.aktiv:
            return
        for geraet_id in list(self.quellen):
            if geraet_id not in nachher:
                del self.quellen[geraet_id]
        for geraet_id, e in nachher.items():
            alt = vorher.get(geraet_id)
            quellen = self.quellen.setdefault(geraet_id, {})
            for teil in TEILE:
                if alt is None:
                    if _gesetzt(e, teil):
                        quellen[teil] = name
                elif _anders(_wert(alt, teil), _wert(e, teil), teil):
                    quellen[teil] = name          # auch „auf 0“ ist ein Wert (zum Beispiel Blackout)

    def setzen(self, geraet_id: str, teil: str, name: str) -> None:
        if self.aktiv:
            self.quellen.setdefault(geraet_id, {})[teil] = name

    def dimmen(self, geraete, text: str) -> None:
        """Ein Master dimmt diese Geräte (zum Beispiel „Grand 80 %“)."""
        if not self.aktiv:
            return
        for geraet_id in geraete:
            self.gedimmt.setdefault(geraet_id, []).append(text)

    def von(self, geraet_id: str) -> dict:
        return dict(self.quellen.get(geraet_id, {}))

    def dimmer_von(self, geraet_id: str) -> list:
        return list(self.gedimmt.get(geraet_id, []))


def prozent(wert: Optional[float]) -> str:
    return f"{round((wert or 0.0) * 100)} %"


def _farbe_text(farbe) -> tuple:
    """(#rrggbb, Name oder None): Name nur, wenn die Farbe nah an einer bekannten liegt."""
    if farbe is None:
        return None, None
    rgb = tuple(max(0.0, min(1.0, x)) for x in farbe)
    hex_text = "#" + "".join(f"{round(x * 255):02x}" for x in rgb)
    name, abstand = None, 0.2
    for kandidat in FARBNAMEN:
        ziel = farbe_von(kandidat)
        d = sum((a - b) ** 2 for a, b in zip(rgb, ziel)) ** 0.5
        if d < abstand:
            name, abstand = kandidat, d
    return hex_text, name


def ansicht(show, jetzt: float) -> dict:
    """Für die Werte-Ansicht: jedes Gerät mit seinen Werten (wie sie auf der Bühne sind) und ihrer Quelle.
    Muss unter der Show-Sperre laufen. Schaltet das Mitschreiben für ANSEHEN_S an."""
    pult = show.pult
    herkunft = pult.herkunft
    herkunft.ansehen(jetzt)
    zustand = show.letzter_zustand or {}
    geraete = []
    for g in show.patch.geraete:
        e = zustand.get(g["id"])
        farbe, farbname = _farbe_text(e.farbe if e else None)
        geraete.append({
            "id": g["id"], "name": g["name"],
            "helligkeit": round(e.helligkeit, 3) if e else 0.0,
            "farbe": farbe, "farbname": farbname,
            "pan": None if not e or e.pan is None else round(e.pan, 1),
            "tilt": None if not e or e.tilt is None else round(e.tilt, 1),
            "gobo": e.gobo if e else None,
            "strobo_hz": round(e.strobo_hz, 1) if e else 0.0,
            "quelle": herkunft.von(g["id"]), "gedimmt": herkunft.dimmer_von(g["id"]),
            "gewaehlt": g["id"] in pult.auswahl, "programmer": g["id"] in pult.programmer.werte,
        })
    hinweise = []
    if show.overrides.blackout:
        hinweise.append("Blackout ist an: Alles ist dunkel.")
    if show.overrides.warmweiss:
        hinweise.append("Warmweiß ist an: Diese Taste liegt über allem.")
    if pult.programmer.blind and not pult.programmer.ist_leer():
        hinweise.append("Blind: Der Programmer wirkt gerade nicht auf die Bühne.")
    if pult.grand < 0.999:
        hinweise.append(f"Grand Master steht auf {prozent(pult.grand)}.")
    if show._test_laeuft():
        hinweise.append("Ein DMX-Test läuft: Die Werte kommen gerade vom Test.")
    return {"geraete": geraete, "hinweise": hinweise, "mitschreiben": herkunft.aktiv}
