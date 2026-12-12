"""Die Bühne aus stage.json: Maße, Publikum und wo jedes Gerät hängt.

Koordinaten in Metern. Nullpunkt: Bühnenmitte vorne auf dem Boden.
    x  nach rechts (vom Publikum aus gesehen)
    y  nach hinten in die Bühne, das Publikum hat also negatives y
    z  nach oben
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from . import daten

# Was man in Setup → Bühne einträgt (alles in Metern)
MASS_FELDER = {
    "buehne": ("breite_m", "tiefe_m", "hoehe_kante_m"),
    "publikum": ("x_von_m", "x_bis_m", "y_von_m", "y_bis_m", "kopfhoehe_m", "sicherheitsabstand_m"),
    "traverse": ("x_von_m", "x_bis_m", "y_m", "hoehe_m"),
}
MASS_NAMEN = {"buehne": "Bühne", "publikum": "Publikum", "traverse": "Traverse"}
MASS_STANDARD = {"sicherheitsabstand_m": 0.5}     # ältere stage.json ohne diesen Eintrag
RAUM_FELDER = ("breite_m", "hoehe_m", "hinten_m", "vorne_m")
KOPFHOEHE_MIN_M = 1.8          # die Sperrzone darf nie unter Kopfhöhe sinken
ABSTAND_MIN_M = 0.3
KOORDINATEN_HINWEIS = ("Nullpunkt = Bühnenmitte vorne auf dem Boden. x = nach rechts (vom Publikum aus), y = nach "
                       "hinten in die Bühne (Publikum hat negatives y), z = nach oben. Alles in Metern.")


def _ist_zahl(wert) -> bool:
    return isinstance(wert, (int, float)) and not isinstance(wert, bool) and wert == wert and abs(wert) != float("inf")


def _komma(zahl: float) -> str:
    return f"{zahl:.1f}".replace(".", ",")


class Buehne:
    def __init__(self, pfad: Path):
        self.pfad = Path(pfad)
        self.daten = daten.lese_json(self.pfad, {})

    @property
    def publikum(self) -> dict:
        return self.daten["publikum"]

    @property
    def traverse(self) -> dict:
        return self.daten["traverse"]

    @property
    def raum(self) -> dict:
        """Die Halle für die 3D-Vorschau (Wände, Decke). Ohne Angabe in stage.json passt sie um Bühne und Publikum:
        breite_m (Mitte bei x = 0), hoehe_m, hinten_m (Rückwand hinter der Bühne, y), vorne_m (Wand hinter dem
        Publikum, y negativ)."""
        eigen = self.daten.get("raum") or {}
        return {k: float(eigen[k]) if _ist_zahl(eigen.get(k)) else v for k, v in self._raum_standard().items()}

    def _raum_standard(self, b=None, p=None, t=None) -> dict:
        b, p, t = b or self.daten["buehne"], p or self.publikum, t or self.traverse
        return {
            "breite_m": round(max(b["breite_m"], 2 * max(abs(p["x_von_m"]), abs(p["x_bis_m"]))) + 4.0, 1),
            "hoehe_m": round(max(6.0, t["hoehe_m"] + 2.5), 1),
            "hinten_m": round(b["tiefe_m"] + 1.0, 1),
            "vorne_m": round(p["y_von_m"] - 3.0, 1),
        }

    # --- Maße im Setup ändern ------------------------------------------------

    def masse(self) -> dict:
        """Alles, was Setup → Bühne zeigt: die gemessenen Maße, die Halle (eigene oder automatische) und ob die Werte
        noch geschätzt sind."""
        return {**{teil: {feld: self.daten[teil].get(feld, MASS_STANDARD.get(feld)) for feld in felder}
                       for teil, felder in MASS_FELDER.items()},
                "raum": self.raum, "raum_auto": self._raum_standard(), "raum_eigen": bool(self.daten.get("raum")),
                "platzhalter": bool(self.daten.get("platzhalter"))}

    def masse_setzen(self, auftrag: dict) -> None:
        """Neue Maße übernehmen (noch nicht speichern). Erst alles prüfen, dann ändern – bei einem Fehler bleibt
        alles, wie es war. Andere Einträge (Geräte, max. Gewicht der Traverse …) bleiben unberührt."""
        if not isinstance(auftrag, dict):
            raise ValueError("Die Maße fehlen.")
        neu = {}
        for teil, felder in MASS_FELDER.items():
            werte = auftrag.get(teil)
            if not isinstance(werte, dict):
                raise ValueError(f"{MASS_NAMEN[teil]}: Die Maße fehlen.")
            if not all(_ist_zahl(werte.get(feld)) for feld in felder):
                raise ValueError(f"{MASS_NAMEN[teil]}: Bitte überall eine Zahl eintragen (in Metern).")
            neu[teil] = {feld: round(float(werte[feld]), 2) for feld in felder}
        b, p, t = neu["buehne"], neu["publikum"], neu["traverse"]
        fehler = []
        if not (1 <= b["breite_m"] <= 40 and 1 <= b["tiefe_m"] <= 30):
            fehler.append("Bühne: Breite und Tiefe zwischen 1 und 40 m.")
        if not 0 <= b["hoehe_kante_m"] <= 3:
            fehler.append("Bühne: Die Kante ist zwischen 0 und 3 m hoch.")
        if not (max(abs(p["x_von_m"]), abs(p["x_bis_m"])) <= 60 and p["x_bis_m"] - p["x_von_m"] >= 1):
            fehler.append("Publikum: Links und rechts passen nicht (mindestens 1 m breit, höchstens 60 m zur Seite).")
        if p["y_bis_m"] > 0:
            fehler.append("Publikum: Die erste Reihe steht vor der Bühne, nicht darauf.")
        if not -100 <= p["y_von_m"] <= p["y_bis_m"] - 1:
            fehler.append("Publikum: Die letzte Reihe ist weiter weg als die erste (mindestens 1 m, höchstens 100 m).")
        if not KOPFHOEHE_MIN_M <= p["kopfhoehe_m"] <= 4:
            fehler.append(f"Publikum: Kopfhöhe zwischen {_komma(KOPFHOEHE_MIN_M)} und 4 m – tiefer wäre unsicher.")
        if not ABSTAND_MIN_M <= p["sicherheitsabstand_m"] <= 5:
            fehler.append(f"Publikum: Sicherheitsabstand zwischen {_komma(ABSTAND_MIN_M)} und 5 m.")
        if not (max(abs(t["x_von_m"]), abs(t["x_bis_m"])) <= 40 and t["x_von_m"] < t["x_bis_m"]):
            fehler.append("Traverse: Das linke Ende muss links vom rechten liegen (höchstens 40 m zur Seite).")
        if not (1 <= t["hoehe_m"] <= 15 and -30 <= t["y_m"] <= 40):
            fehler.append("Traverse: Höhe zwischen 1 und 15 m.")
        raum = auftrag.get("raum")
        if raum is not None and not fehler:
            fehler += self._raum_pruefen(raum, b, p, t)
        if fehler:
            raise ValueError(" ".join(fehler))
        for teil, werte in neu.items():
            self.daten.setdefault(teil, {}).update(werte)
        self.daten["traverse"].pop("_hinweis", None)               # stimmte nur für die geschätzte Traverse
        if raum is None:
            self.daten.pop("raum", None)
        else:
            self.daten["raum"] = {k: round(float(raum[k]), 2) for k in RAUM_FELDER}
        self.daten["platzhalter"] = False
        self.daten["_hinweis"] = KOORDINATEN_HINWEIS

    @staticmethod
    def _raum_pruefen(raum, b: dict, p: dict, t: dict) -> list:
        if not isinstance(raum, dict) or not all(_ist_zahl(raum.get(k)) for k in RAUM_FELDER):
            return ["Halle: Bitte alle vier Maße eintragen oder „Automatisch“ wählen."]
        fehler = []
        if not max(b["breite_m"], 2 * max(abs(p["x_von_m"]), abs(p["x_bis_m"]))) <= raum["breite_m"] <= 200:
            fehler.append("Halle: Die Breite muss Bühne und Publikum umschließen.")
        if not max(2.5, t["hoehe_m"] + 0.3) <= raum["hoehe_m"] <= 40:
            fehler.append("Halle: Die Decke muss über der Traverse sein.")
        if not b["tiefe_m"] <= raum["hinten_m"] <= 100:
            fehler.append("Halle: Die Rückwand muss hinter der Bühne sein.")
        if not -200 <= raum["vorne_m"] <= p["y_von_m"]:
            fehler.append("Halle: Die hintere Wand muss hinter der letzten Reihe sein.")
        return fehler

    def geraet(self, geraet_id: str) -> Optional[dict]:
        return self.daten.get("geraete", {}).get(geraet_id)

    def setze_geraet(self, geraet_id: str, ort: dict) -> None:
        eintrag = self.daten.setdefault("geraete", {}).setdefault(geraet_id, {})
        eintrag.update(ort)

    def entferne_geraet(self, geraet_id: str) -> None:
        self.daten.get("geraete", {}).pop(geraet_id, None)

    def speichern(self) -> None:
        daten.schreibe_json(self.pfad, self.daten)

    def ort_vorschlag(self, ort: str, nummer: int, anzahl: int) -> dict:
        """Startposition für neue Geräte. Die genaue Stelle misst man später ein."""
        if ort == "traverse":
            grenze = self.traverse
            breite = grenze["x_bis_m"] - grenze["x_von_m"]
            x = grenze["x_von_m"] + breite * (nummer + 0.5) / anzahl
            return {"ort": ort, "x": round(x, 2), "y": grenze["y_m"], "z": grenze["hoehe_m"],
                    "montage": "haengend", "drehung_grad": 180}
        if ort == "stativ":
            x = -3.5 + 7.0 * nummer / max(anzahl - 1, 1)
            return {"ort": ort, "x": round(x, 2), "y": -1.0, "z": 2.5,
                    "montage": "stehend", "drehung_grad": 0}
        x = -2.0 + 4.0 * nummer / max(anzahl - 1, 1)
        return {"ort": "boden", "x": round(x, 2), "y": 3.0,
                "z": self.daten["buehne"]["hoehe_kante_m"],
                "montage": "stehend", "drehung_grad": 0}

    def verteilen(self, ort: str) -> None:
        """Verteilt alle Geräte an diesem Ort gleichmäßig, Moving Heads außen an die Stative."""
        ids = [i for i, g in self.daten.get("geraete", {}).items() if g.get("ort") == ort]
        for nummer, geraet_id in enumerate(ids):
            eintrag = self.daten["geraete"][geraet_id]
            eintrag.update({k: v for k, v in self.ort_vorschlag(ort, nummer, len(ids)).items()
                            if k in ("x", "y", "z")})
