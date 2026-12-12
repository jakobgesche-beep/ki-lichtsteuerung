# MA3-Probe: Checkliste zum Ausprobieren (ab 4.0)

Für alle, die grandMA3 kennen. Geh die Aufgaben der Reihe nach durch, ohne vorher die Anleitung zu lesen.
Schreib bei jeder Aufgabe dazu: **klappt** oder **hakt**, und was du anders erwartet hättest.
Alles geht ohne Hardware im Simulator: Programm starten, Reiter **Pult**. Die DMX-Ausgabe bleibt aus.

## 1. Auswahl und Werte

| # | Aufgabe | klappt / hakt | Bemerkung |
|---|---|---|---|
| 1 | Alle Spots über den Group-Pool wählen, Dimmer auf 70 % | | |
| 2 | `Fixture 1 Thru 4 At 50` in der Befehlszeile | | |
| 3 | `At 0 Thru 100` als Fächer über die Auswahl, dann mit `Next`/`Prev` durchsteppen | | |
| 4 | Pan als Fächer (`Pan At -90 Thru 90`), dann am Encoder mit Align | | |
| 5 | `Clear` einmal (Auswahl weg), zweimal (Programmer leer), `Oops` holt es zurück | | |

## 2. Presets

| # | Aufgabe | klappt / hakt | Bemerkung |
|---|---|---|---|
| 6 | Farbe mischen, `Store Preset 4.20 Tiefblau` | | |
| 7 | Preset 4.20 in einen Cue speichern, dann `Update Preset 4.20` mit anderer Farbe: ändert sich der Cue mit? | | |
| 8 | Position-Preset 2.x anlegen und abrufen | | |
| 9 | Im Fixture Sheet sehen, welche Werte aus einem Preset kommen | | |

## 3. Cues und Executoren

| # | Aufgabe | klappt / hakt | Bemerkung |
|---|---|---|---|
| 10 | Drei Cues auf einen leeren Executor speichern (`Store Exec 5`, dann `Store` für die nächsten) | | |
| 11 | `Store Cue 2.5` (zwischen 2 und 3), Merge/Overwrite bei vorhandenem Cue | | |
| 12 | Fade und Delay pro Cue, `Store Fade 0 Thru 3` (jedes Gerät seine eigene Zeit) | | |
| 13 | Zeiten nur für Position (Sequence Sheet, Parts) | | |
| 14 | Go+, Go−, Flash, Temp, Toggle, Swop, Pause am Executor | | |
| 15 | `Assign Sequence … At Exec 3`, `Exec 3 At 50`, `Rate Exec 3 At 2` | | |
| 16 | MIB: Kopf ist in Cue 2 dunkel, fährt er schon an die Position von Cue 3? | | |

## 4. Effekte

| # | Aufgabe | klappt / hakt | Bemerkung |
|---|---|---|---|
| 17 | Eingebaute Form aus dem Phaser-Pool auf die Spots (Kreis, Fächer, Ballyhoo …) | | |
| 18 | Eigenen Phaser bauen: Schritt setzen, `Store Step`, nächster Schritt, `Store Phaser 7` | | |
| 19 | Im Phaser-Editor Schrittpunkte ziehen, Breite, Phase von–bis, Richtung (vor/zurück/Pendel) | | |
| 20 | MAtricks: Wings 2, Blocks, Groups, Interleave – sieht man es in 3D? | | |
| 21 | `Speed 1 At 120`, Learn/Tap, ½×, 2×, Stopp; Speed-Master auf einen Fader legen | | |

## 5. Pools, Worlds, Macros, Timecode

| # | Aufgabe | klappt / hakt | Bemerkung |
|---|---|---|---|
| 22 | `Copy Phaser 7 At 8`, `Label Phaser 8 Name`, `Delete Phaser 8` | | |
| 23 | World anlegen und aktivieren: sind nur diese Geräte wählbar? | | |
| 24 | Filter „nur Position“, dann Store: landet nur die Position im Cue? | | |
| 25 | `Record Macro 3` … `Record Off`, Macro abspielen | | |
| 26 | Timecode: Cues zur Musik live aufnehmen und abspielen | | |

## 6. Oberfläche und 3D

| # | Aufgabe | klappt / hakt | Bemerkung |
|---|---|---|---|
| 27 | Fenster mit **+** hinzufügen, verschieben, größer/kleiner, schließen | | |
| 28 | Eigene View speichern (**+ View**), Programm neu starten: ist sie noch da? | | |
| 29 | 3D: Kamera FOH/Draufsicht/Seite, Gerät in 3D anklicken = gewählt | | |
| 30 | Strahl über das Publikum: trifft er die Rückwand, bleibt er über Kopfhöhe? | | |

**Was hat am meisten gefehlt oder genervt?** (frei)

&nbsp;

&nbsp;

---

# Beim nächsten Aufbau: mit echter Hardware prüfen

Das ging zuhause nicht, weil Lampen und Nebel fehlten.

1. **Setup → Bühne:** Bühne, Publikum, Traverse und Halle ausmessen und eintragen (bisher Platzhalter).
2. **Setup → DMX-Test:** jedes Gerät einzeln an. Bei den Moving Heads die neuen Strahl-Werte probieren:
   Fokus, Prisma, Frost, Gobo-Drehung (je nach Gerät). Stimmen Richtung und Bereich?
3. **Setup → Positionen → „Alle zur Mitte zeigen“**: Treffen sich die Strahlen? Sonst drehen/tauschen.
4. **3D und echt vergleichen:** dieselbe Szene auf der Bühne und in 3D. Passen Richtung, Farbe, Strahlbreite?
5. **Mit Nebel:** Bewegung „über das Publikum“ und Ballyhoo. Kommt kein Strahl in Kopfhöhe? (Sperrzone)
6. **Phaser mit Wings 2** auf den Spots: laufen die Köpfe gespiegelt?
7. **iPad und zweiter Laptop** koppeln, gleichzeitig programmieren, eines davon entkoppeln.
8. Danach: **Setup → Sicherung → Show sichern** auf den USB-Stick.
