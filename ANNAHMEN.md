# Annahmen im ersten Entwurf

Hier steht alles, was die Projektbeschreibung offen ließ, und wie es jetzt gelöst ist. Jeder Punkt lässt sich später ändern.

## Offene Fragen aus der Beschreibung

| Frage | Annahme | Ändern |
|---|---|---|
| Variante A oder B | **Variante B:** 1 Hero Spot 60 und Hazer, so wie im Aufbau-Bild. Für A im Patch den Hazer entfernen und einen zweiten Hero Spot patchen | Reiter Patch |
| DMX-Modi und Adressen | Jeweils der größte Modus, Adressen lückenlos: PARs 1–48 (8 Kanäle), MH-X25 49 und 61 (12), Hero Spot 73 (14), Hazer 87 (2) | Reiter Patch |
| Laptop | Entwickelt und getestet auf macOS. `start.bat` für Windows ist ungetestet, Raspberry Pi ebenso | |
| Open DMX oder USB Pro | Open DMX. Das Pro spricht ein anderes Protokoll und bräuchte eine eigene Klasse in `dmx_ausgabe.py` | |
| Bühne und Positionen | Platzhalter-Bühne 8 × 5 m, 0,8 m hoch, Publikum ab 2 m vor der Kante. Traverse auf der Bühne, also 3,9 m über dem Hallenboden | `stage.json`, `positions.json` |
| X32-Kanäle | Noch leer | `x32.json` |
| API-Kosten | Noch nicht nötig, die Claude-API kommt erst in Schritt 8 | |
| Strobo-Obergrenze | **3 Blitze/s, 5 s Dauer, danach 30 s Pause.** Geschätzt nach der üblichen Empfehlung zum Schutz von Menschen mit Epilepsie, muss die Lehrkraft festlegen | `sicherheit.json` |

## Geräte

- **Quad Par und Hero Spot 60** fehlen in der Open Fixture Library. Ihre Daten stammen aus der Gerätebibliothek von QLC+. Gewicht, Winkel, Modi und Pan/Tilt stimmen mit der Hardware-Tabelle überein.
- **Alle vier Geräte sind noch nicht mit dem Handbuch abgeglichen** und im Patch als „ungeprüft“ markiert. Nach dem Abgleich `handbuch_geprueft` im Katalog-Eintrag auf `true` setzen.
- **Der Quad Par hat laut Suche auch eine 45°-Version.** Wir nehmen 25° wie in der Tabelle.
- **Strobo ohne Namen:** eigener Gerätetyp mit 2 Kanälen (Tempo und Helligkeit, beide Reihenfolgen als Modus), Wert 0 heißt „blitzt nicht“. Gepatcht auf Adresse 110, Gruppe „Strobo“. Bis er eingemessen ist, bleibt er gesperrt.
- **Strobo einmessen (Setup → DMX-Test):** Nur mit bestätigtem Haken („Lehrkraft dabei, niemand reagiert empfindlich auf Blitzlicht“). Der Strobo blitzt je 3 Sekunden mit einem Wert, man zählt die Blitze (Zeitlupe vom Handy). Aus mindestens zwei Werten wird ein Tempo-Bereich berechnet. Nur der gemessene Bereich wird freigegeben, darüber und darunter bleibt gesperrt. „Strobo aus“ und Blackout gelten auch beim Einmessen. Das geht genauso für den Shutter der Moving Heads, deren übrige Bereiche (zu, offen) bleiben dabei unverändert.
- **Strobo in der Automatik:** nur beim Drop, nur wenn das Profil Strobo erlaubt, höchstens 4 Sekunden und höchstens 3 Blitze pro Sekunde.
- **Strobo-Tempo:** Für alle unsere Geräte steht in den Daten nur „langsam bis schnell“, ohne Hertz. Das Programm kann so nicht sicherstellen, dass die Grenze hält, und **sperrt ihr Strobo deshalb komplett**. Auch im Profil „Schulfest Abend“ blitzt also nichts. Zum Freischalten im Katalog-Eintrag beim Strobo-Bereich `hz_von` und `hz_bis` aus dem Handbuch eintragen.

## Aufbau und Verhalten

- **Reihenfolge der Ebenen:** Automatik, darüber Cues, darüber Fader, dann Profil-Grenzen, zuletzt Override-Tasten. Die Prüfung läuft danach über die fertigen DMX-Zahlen, egal woher sie kommen.
- **Profil-Grenzen für Cues:** Maximale Helligkeit und Strobo gelten auch für Cues. Palette und Bewegung gelten nur für die Engine, denn Cues sind von Menschen programmiert.
- **Automatik Pause** blendet aufs Grundlicht, sie friert das Bild nicht ein. Sonst könnte es mitten im Strobo stehen bleiben.
- **Warmweiß:** alle Geräte 70 %, Moving Heads ohne Ziel zeigen auf die Position „Mitte“.
- **Blackout** gilt auch für rohe Werte aus dem DMX-Test.
- **Strobo aus** bleibt an, bis man die Taste wieder drückt.
- **Beim allerersten Start** ist „Schulfest Abend“ aktiv, damit das Licht sofort auf Musik reagiert. Das Profil „Ruhe“ gilt nur, wenn gar keins geladen werden kann.
- **Passt das Grundlicht zu keinem gepatchten Gerät**, leuchten alle Geräte warmweiß mit 50 %. Die Bühne bleibt nie dunkel, weil Gruppen nicht passen.
- **Geräte ohne Gruppe** zählen nach ihren Fähigkeiten: Pan oder Tilt als Spots, Nebel als Dunst, alles andere als Farb-PARs.
- **Moving Heads hängen an der Traverse** (Vorgabe des Nutzers, abweichend von der Projektbeschreibung). Mit 6 PARs, 2 MH-X25 und Hero Spot sind das 9 Geräte, die Traverse trägt 8: Das Programm warnt dann.
- **Die Automatik arbeitet mit Looks** (Wunsch des Nutzers: ruhiger, „auf den Punkt“). Ein Look (Farbe, Gobo, Stand oder Bewegung, Art des Pulses) bleibt mindestens 16 Beats stehen und wechselt am Ende einer Phrase, wenn die Musik stärker oder ruhiger wird, sonst nach 32 Beats. Ein Drop (von ruhig/mittel direkt auf Höhepunkt) wechselt sofort, mit einem Akzent „doppelt hell“.
- **Drop-Erkennung:** Ein Drop braucht einen Aufbau (Höhen steigen 4 Sekunden stetig, deutlich hörbar, der Bass-Anteil sinkt) oder einen Break (mindestens 2 Sekunden 13 dB leiser als sonst). Dann muss der „Wumms“ (40 bis 300 Hz, so hört man ihn auch über kleine Lautsprecher) laut einschlagen, und der Klang wird so bass-lastig wie an den bass-lastigsten Stellen des Songs. Eine Snare im Wirbel erfüllt das nicht. Danach 15 Sekunden kein zweiter Drop.
- **Getestet** nur mit künstlichen Songs: voller Bass bei 100, 128 und 174 BPM auf 10 bis 70 ms genau; wie über einen Handy-Lautsprecher bis 100 ms genau, ohne Pause bis zu einem Beat zu spät; kein Fehlalarm bei Strophe zu Refrain, Becken-Crescendo, Klavier. Eine fast stille Bridge mit danach voller Band zählt absichtlich als Drop.
- **Abstimmen auf echte Songs:** In der Probe während der Aufnahme Taste D drücken, wenn der Drop kommt. Die Probe speichert Ton, erkannte Drops und markierte Stellen. Damit lässt sich die Erkennung nachträglich anpassen.
- **Stärke der Musik** misst die Automatik im Vergleich zur letzten Minute (Intensität), nicht absolut. So kommt der lauteste Teil auch über ein leises Mikrofon auf „Höhepunkt“.
- **Aufbau** wird erkannt, sobald er deutlich steigt, im Test 3 bis 4 Sekunden vor dem Drop, nicht schon ganz am Anfang.
- **Licht beim Drop:** Aufbau: Strahlen zur Mitte, heller und weißer, tieferer Puls. Pause: fast dunkel. Drop: 0,25 s weiß und voll, dann zwei kräftige Farben, jeder Beat ein harter Schlag (unter 3 Blitzen pro Sekunde, auch bei 174 BPM), große schnelle Bewegung, drehende Gobos, 32 Beats lang. Danach ein starker Look. Nur in Profilen mit `beat_reaktion` ab 0,5.
- **Schnelleres Flackern im Aufbau** gibt es bewusst nicht: Mehr als ein Puls pro Beat läge über der Epilepsie-Grenze von 3 pro Sekunde.
- **Lebendigkeit zwischen „zu viel“ und „zu wenig“:** Ruhige Looks schwenken langsam, starke bewegen sich in 4 bis 8 Beats pro Runde mit einem kleinen Schub auf dem Beat, höchstens 220° pro Sekunde. Starke Looks wechseln nach 16 Beats, ruhige nach 32, jeder bleibt mindestens 8 Beats. Gemessen am Test-Song: etwa 25 Farbwechsel pro Minute und 75 % der Zeit Bewegung (Version 1.3: 55 und 100 %, Version 1.4: 12 und 23 %).
- **Gobos und Drehung** nutzt die Engine ab `beat_reaktion` 0,3 (Drehung ab 0,5), ein Gobo pro Look. Die Bilder in der 3D-Ansicht sind Beispiele, die echten Motive stehen nicht in den Gerätedaten.
- **Sicherer Rückfall:** Keine frischen Messwerte seit 0,5 s, Fehler in der Analyse oder in den Regeln führen zum Grundlicht. Misslingt ein ganzes Bild, bleibt das letzte stehen.
- **Beim Neustart** kommen letztes Profil und letzte Cueliste zurück. Die Liste wird nur geladen, nicht gestartet, und DMX bleibt aus.
- **Aussehen wie ein Lichtpult** (Wunsch: wie grandMA3 und ChamSys), ohne deren Namen oder Logos zu übernehmen. Die Auswahl liegt im Programm, nicht im Browser: Befehlszeile, Bildschirm und später die KI sehen dieselbe Auswahl.
- **Gerätenummern** in der Befehlszeile sind die Reihenfolge im Patch (1, 2, 3 …).
- **Pult wie grandMA, aber kleiner:** Programmer, 8 Executoren mit Fader, Go+, Go− und Aus, Sequenzen mit Tracking. Die alten Cuelisten und Fader sind dadurch ersetzt.
- **Reihenfolge der Ebenen:** Automatik, darüber die Executoren (der zuletzt gestartete oben), darüber der Programmer, zuletzt die Not-Tasten. Der Executor-Fader blendet seine Sequenz über das, was darunter liegt.
- **Folgezeit im Cue (`folgen_s`):** leer heißt, der nächste Cue wartet auf Go+. Sonst geht es nach Überblenden plus Folgezeit von allein weiter. Nach dem letzten Cue fängt Go+ wieder beim ersten an.
- **Ein Cue ohne `effekte`** lässt laufende Effekte weiterlaufen (Tracking). Mit `"effekte": []` hält er sie an.
- **Programmer ist live,** wie am echten Pult. „Blind“ zeigt ihn nur in der Vorschau. Die KI soll später nur im Blind-Modus arbeiten dürfen.
- **Die maximale Helligkeit des Profils** gilt auch für Programmer und Executoren.
- **„Über das Publikum“** zielt deutlich über die Köpfe. Die Sperrzone prüft auch hier jeden Wert.
- **Wege durchs Publikum:** Springt ein Kopf so, dass er auf dem Weg durch die Kopfhöhe schwenken würde, bleibt er dunkel, bis er angekommen ist (geschätzt mit 150° pro Sekunde). Das Pult blendet solche Wechsel nicht weich über, sondern fährt direkt hin und blendet dort auf.
- **Probe:** Die Show aus der Probe folgt live nicht der Uhr, denn eine Band spielt nie genau gleich. Go+ wechselt zum nächsten Songteil, die Effekte laufen im Live-Tempo. Nur „Probe ansehen“ folgt der Aufnahme genau.
- **Show aus der Probe** (seit 1.8): nur zwei Song-Farben (die ersten zwei der Profil-Palette) plus Weiß für Akzente. Ruhige Teile stehen und atmen, mittlere stehen auf der Band und pulsieren, starke schwenken, Höhepunkte kreisen, tauschen die zwei Farben und lassen den Strobo blitzen (so weit die Prüfung es erlaubt). Der Puls geht nie ganz aus („tiefe“ 0,3 bis 0,35). Gemessen am echten Song „Boulevard of Broken Dreams“: Spots im Schnitt etwa 70 % hell statt vorher 20 %.
- **Markierungen (Taste D) und erkannte Drops** werden Akzente: ein weißer Schlag mit Strobo, nach 0,4 Sekunden geht es von selbst im Songteil weiter. Live drückt man dafür Go+.
- **Songteile** erkennt das Programm am Klang: Lautstärke, Bass, Höhen und Unruhe. Namen wie „Refrain“ sind geschätzt. Gleich klingende Teile bekommen denselben Buchstaben und dasselbe Licht. Strobo baut die Probe nie ein.
- **Songerkennung und „offizielle Lichtshows“:** Eine offizielle Lichtshow zum Herunterladen gibt es nicht, und Erkennungsdienste kennen nur Originalaufnahmen, keine Schulband. Der Songname wird deshalb eingetippt. Farben und Stil passend zum Song soll später die KI vorschlagen (braucht den API-Key).
- **Patchplan:** DIP-Schalter rechnen mit Schalter 1 = 1, 2 = 2, 3 = 4 und so weiter. Das ist bei den meisten Geräten so, bitte trotzdem im Handbuch prüfen.
- **Überschneidende Adressen** werden rot markiert, aber nicht verboten, denn zwei Geräte auf gleicher Adresse können gewollt sein. Über 512 ist gesperrt.
- **Grundlicht** steht direkt im Profil und nicht als eigene Szene. So ist der Rückfall auch da, wenn jemand eine Szene löscht.
- **Der Hazer** bekommt nur Werte, wenn das Profil ihn erlaubt. Alle vier Profile verbieten ihn. Die Automatik benutzt ihn nie, nur eine Cue mit `nebel`.
- **Ein vergessener DMX-Test** endet nach 2 Minuten von selbst.
- **Executor-Belegung** wird gespeichert, die Stellung der Fader und der laufende Cue nicht. Nach einem Neustart ist alles aus.
- **Kein Passwort** für die Oberfläche. Ohne `--netz` ist sie nur vom Laptop selbst erreichbar.

## Zusätzliche Sicherheit, die nicht in der Beschreibung stand

- **Blitz-Wächter:** Auch schnelles Hell-Dunkel und Farbsprünge im Takt können Anfälle auslösen. Die Strobo-Grenze gilt deshalb auch für Helligkeits-Sprünge und Farbschritte der Engine.
- **Unbekanntes Strobo ist verboten.** Das gilt auch für Strobo in Effekt-Kanälen.
- **Programm- und Reset-Kanäle** bleiben immer auf ihrem Standardwert.
- **Ein Moving Head ohne Ort in `stage.json`** bleibt dunkel, weil die Sperrzone für ihn nicht prüfbar ist.

## Rechnung und Sperrzone

- **Nullstellung:** Die Mitte des DMX-Bereichs gilt als Pan 0°, Tilt 0°: stehend nach oben, hängend nach unten. Das muss am echten Gerät geprüft werden. Falls Pan oder Tilt falsch herum läuft, gibt es in `stage.json` pro Gerät `pan_umkehren` und `tilt_umkehren`. Am Gerät umgedrehtes Pan/Tilt wird dort genauso eingetragen.
- **Sperrzone:** ein Kasten über dem Publikum bis 2 m Höhe, 0,5 m Sicherheitsabstand. Geprüft werden die Strahlmitte und vier Punkte am Kegelrand. Zielt ein Kopf hinein, bleibt er auf der letzten sicheren Stellung. Gibt es keine, bleibt er dunkel.
- **Grenze der Sperrzone:** Geprüft wird die Zielstellung. Springt ein Kopf zwischen zwei erlaubten Zielen, kann er auf dem Weg kurz durch die Zone schwenken. Die Bewegungen der Engine bleiben auf der Bühne, in Cues muss man darauf achten.

## Technik

- **Takt-Folger (ab 2.3.0):** Beat, Tempo und die Eins im Takt kommen live aus `audio/takt.py`. Er rechnet wie die Probe-Analyse, nur laufend über die letzten 8 bis 16 Sekunden, und zählt mit wie ein Musiker: Der Beat kommt zur vorhergesagten Zeit, ein neues Tempo gilt erst nach einigen Sekunden, halbes oder doppeltes Tempo entscheidet die Snare. Nach 2 s Applaus oder Stille zählt er neu ein (neuer Song).
- **Gemessen** (`werkzeuge/taktmessung.py`, Beats auf 70 ms genau): 16 künstliche Songs (Rock, Pop, Punk bis 190 BPM, Shuffle, Ballade, EDM, Akustik, 12/8) sauber und „im Saal“ (anderer Mix, Hall, Publikum): im Mittel 97 % der Beats, vorher 56 % (eigene Erkennung) und 88 % (aubio). Die echte Aufnahme „Hh“: 99 % (vorher 80 %), dieselbe mit viel Hall und lautem Publikum 81 % (vorher 48 %). Die Eins trifft er bei den künstlichen Songs zu 89 %, bei „Hh“ zu 65 % (dort liegt die Snare nur auf jedem vierten Schlag). Rechenzeit gut 3 % eines Kerns.
- **Grenzen:** Er braucht nach dem Einsatz der Band 4 bis 8 Sekunden, bei sehr viel Hall und Publikum bis 20 s. Rede und Klatschen hält er nicht sicher für „kein Takt“; dafür gibt es eigene Erkennungen (Applaus seit 2.2, Rede seit 2.3.0). aubio und die alte eigene Erkennung gibt es noch zum Vergleichen, das Programm nutzt sie nicht mehr (die Startskripte installieren aubio nicht mehr).
- **Rede-Erkennung** aus dem Ton ist eine grobe Schätzung. Zuverlässig wird das erst mit dem X32 in Schritt 10.
- **Enttec:** Der Code folgt pyopendmx und ist nur gegen ein nachgebautes Gerät getestet. pyftdi braucht `libusb` (Mac) oder einen WinUSB-Treiber (Windows). Solange der fehlt, meldet das Programm „Kein Enttec gefunden“.
- **Die Enttec-Suche** erkennt jeden FTDI-Chip mit dieser Kennung, also auch ein USB Pro oder andere USB-Kabel.
- **Open Fixture Library:** 645 Geräte sind importiert, 8 Sonderfälle mit ungewöhnlichem Aufbau fehlen. Schaltbare Kanäle gelten in ihrer ersten Stellung.
- **GDTF:** nur gegen eine selbst gebaute Beispieldatei getestet. QLC+-Import gegen die echte Datei des Hero Spot 60.
- **Die genaue Lage** eines Geräts (x, y, z, Drehung, Neigung) trägt man in `stage.json` ein, solange es die Klick-Oberfläche aus Schritt 11 nicht gibt.

## Song-Erkennung, Song-Start und Show-Tasten (ab 1.9.0)

- **Gemessen statt geraten:** 12 künstliche Songs (Pop, Rock, Ballade, EDM, Punk, Swing, Weihnachtslied ohne Schlagzeug), jeweils als „Probe“ und als „Live“-Fassung (4 % schneller, zum Ende 3 % schneller, ungenaues Timing, Handy-Lautsprecher, Raum, Publikum). Tempo: 24 von 24 richtig, Beats: 97 % getroffen, Takt-Eins: 24 von 24. Die alte Erkennung hatte auf den ersten 16 dieser Aufnahmen 3 Tempi richtig und 67 % der Beats.
- **Nachgemessen in 2.3.0** mit `werkzeuge/testmusik.py` (32 Aufnahmen, dazu Punk mit 160 bis 190 BPM und 12/8-Balladen): Punk wurde vorher für zwei Drittel so schnell gehalten (176 → 118 BPM), sauber aufgenommene Songs bekamen die Eins oft auf Schlag 3 (das Rauschen von Snare und Becken überdeckte die Akkorde). Beides ist behoben, jetzt stimmen Tempo und Eins in allen 32 Aufnahmen, die Beats zu 94 bis 99 % (Punk 190 im Saal 89 %). „Hh“ bleibt genau wie vorher.
- **Songteile sind schwerer:** Die Grenzen kommen aus Lautstärke und Klang, die Buchstaben aus dem Vergleich der Akkordfolgen. Auf den künstlichen Songs werden gut ein Drittel der Teil-Wechsel exakt gefunden, die gefundenen stimmen zu 84 %. Kurze Überleitungen (4 Takte) gehen oft im Nachbarteil auf. Beim echten Song „Hh“ lagen die gefundenen Wechsel bei 69, 119, 144 und 181 s, die D-Markierungen bei 69, 120, 144 und 181 s.
- **Halbes oder doppeltes Tempo** ist bei schnellen Songs Geschmackssache (Boulevard of Broken Dreams: 83 oder 167 BPM). Das Programm entscheidet nach der Snare. Fürs Licht ist beides brauchbar.
- **Song-Folger:** in 2.0.0 neu gebaut, siehe „Song-Folger 2.0“ unten.
- **Leise Intros:** Der Musikanfang wird gegen das Rauschen der ersten Sekunde der Aufnahme gemessen. Darum vor dem Song kurz Stille aufnehmen.
- **Show-Tasten** bauen ihre Looks aus den Gruppen Spots, Farb-PARs und Strobo. Der Strobo blitzt nur, wenn er eingemessen ist und die Prüfung es erlaubt. Halte-Tasten gehen nach 20 s von selbst aus, falls das Loslassen nicht ankommt.
- **Effekte rasten auf den Beat ein:** Jeder gehörte Schlag zieht die Effekt-Uhr ein Stück nach, so liegt der Puls auf dem Beat. Welcher der Schläge die Takt-Eins ist, weiß live nur der Song-Start (in der Automatik schätzt sie ab 2.3.0 der Takt-Folger).

## Strobo ohne Einmessen (ab 1.10.0)

- **Ein reiner Strobo ohne bekanntes Tempo blitzt trotzdem:** Das Programm lässt sein eigenes Tempo auf 0 und schaltet die Helligkeit selbst kurz an (50 ms), auf dem Beat, höchstens 3-mal pro Sekunde, nach 5 s Pause. Das Tempo bestimmt so das Programm. Ohne Blitz-Wunsch bleibt er dunkel, ein weißes Dauerlicht gibt es nicht.
- **Annahme:** Der Strobo leuchtet bei Tempo 0 mit der eingestellten Helligkeit (so machen es LED-Strobos). Ein alter Xenon-Strobo blitzt bei Tempo 0 gar nicht. Dann bleibt er dunkel, und nur Einmessen hilft.
- **Einmessen** zeigt jetzt den echten Strobo zuerst, und groß, welches Gerät gerade blitzt. Am 07.11. war aus Versehen Front 1 (MH-X25) eingemessen worden. Das lässt sich mit „Einmessung zurücknehmen“ rückgängig machen.

## Windows-Version (ab 1.10.0)

- **Getestet nur automatisch** auf einem Windows-Server bei GitHub: alle Tests, Bau, stille Installation, Selbsttest der installierten App, das Update-Skript. Nicht getestet: ein echter Windows-Laptop, das Fenster selbst (Edge WebView2), Mikrofon, Enttec.
- **Das Fenster** nutzt Edge WebView2 (in Windows 10/11 meist schon drin). Fehlt es, öffnet sich die Oberfläche im Browser.
- **Nicht signiert:** Windows warnt beim ersten Start („Weitere Informationen“, „Trotzdem ausführen“).
- **Enttec:** Ab 2.0.0 geht es über den normalen FTDI-Treiber (ftd2xx.dll), Zadig ist nicht mehr nötig. Siehe „Konzert-Sicherheit“.
- **Updates** laden den neuen Installer, prüfen die Prüfsumme und installieren ihn still, sobald die App geschlossen ist.

## Pult im Stil großer Lichtpulte (ab 2.0.0)

- **Kleiner als grandMA3, gleiche Arbeitsweise:** Pools, Feature-Leiste mit Encodern, Programmer (live oder Blind), Store/Update/Assign/Delete/Label/Edit, Oops, Clear, Highlight, Befehlszeile. Nicht nachgebaut: eigene Gruppen speichern (die Gruppen kommen aus dem Patch), Preset-Pools zum Speichern (Farben, Positionen und Gobos gibt es als feste Pools), Makros, Timecode-Fenster, mehrere Bildschirme.
- **40 Fader auf 4 Seiten** (je 10). Fader-Arten: Sequenz, Gruppen-Master, Tempo. Wechselt man die Seite, laufen die Fader der anderen Seite weiter.
- **Fader hoch startet, ganz runter schaltet aus** (wie AutoStart/AutoStop). Flash schaltet ohne Überblendzeit ein und beim Loslassen wieder aus; eine hängende Flash-Taste geht nach 20 s von selbst aus.
- **Grand Master** wirkt auf alles außer den Not-Tasten (Warmweiß bei einer Rede bleibt hell). Er wird gespeichert, damit er nach einem Neustart gleich steht; der Konzert-Check warnt, wenn er nicht auf 100 % steht.
- **Tempo-Fader:** Mitte normal, unten ein Viertel, oben das Vierfache. Es gibt nur einen. Er wirkt auf alle Effekte (auch die der Show-Tasten), nicht auf den Software-Strobo.
- **Oops** merkt sich die letzten 50 Schritte (Speichern, Löschen, Zuweisen, Programmer). Speichern auf einen leeren Fader ist ein Schritt.
- **Song-Sequenzen** (aus der Probe) lassen im Pult keine Cues löschen oder verschieben, weil sonst die Zeiten nicht mehr zu den Cues passen. Namen und Zeiten ändern geht, die Teile stellt man in der Probe richtig.

## Licht-Chat (ab 2.0.0, Schritt 8)

- **Modell:** `claude-opus-5-5`, Denken adaptiv mit `effort: medium`, Werkzeuge mit festem Schema (`strict`), Zwischenspeicher für den gleichbleibenden Anfang, und der Rückfall `fallbacks: "default"`: Lehnt das Modell eine Anfrage ab, beantwortet sie die Schnittstelle mit einem anderen Claude-Modell. In `lokal.json` lässt sich mit `"modell"` ein anderes Modell eintragen.
- **Nur zwei Werkzeuge** statt der sechs aus der Beschreibung: `vorschlag_machen` (Sequenz mit Cues und gewünschtem Fader, deckt Szene, Cue, Cue ändern und Fader belegen ab) und `sequenz_lesen`. Die Vorschau zeigt das Programm selbst. Keins der Werkzeuge kann etwas live schalten oder speichern.
- **Prüfung:** Jeder Vorschlag geht durch `pruefe_sequenz` und zusätzlich durch Strobo-Grenze, Gobo-Namen, Positionen und Bewegung nur für bewegliche Gruppen. Fehler gehen an Claude zurück, höchstens 4 Anfragen pro Nachricht.
- **Sparsam:** Nach einem gültigen Vorschlag wird keine weitere Anfrage gestellt. Ein Gespräch beginnt nach 40 Nachrichten neu (der Verlauf wird nie gekürzt oder verändert). Die Kosten-Anzeige rechnet mit den Preisen von Claude Opus 5.5 und ist nur ungefähr.
- **Ohne Internet** versteht ein eingebauter, einfacher Leser kurze Sätze (Gruppen, Farben, Helligkeit, Positionen, Effekte, langsam/schnell, Zeit, Fader). Er ist bewusst einfach und sagt, wenn er etwas nicht versteht.
- **Nicht getestet:** eine echte Anfrage an Claude (es gab beim Bau keinen Schlüssel). Geprüft ist der ganze Ablauf mit nachgebauten Antworten, auch Fehler, Ablehnung und kein Internet.

## Song-Folger 2.0 (ab 2.0.0)

- **Warum neu:** Gemessen an der echten Aufnahme „Hh“ (Probe vom 07.11.) mit daraus gebauten Live-Fassungen lag der alte Folger schon bei 5 % schnellerer Band 3 bis 4 s daneben (Teilwechsel im Mittel 3,9 s), bei 4 % langsamer 3 s. Ursache: Sein Vergleich mittelte über den ganzen bisherigen Weg und konnte einen frühen Fehler nicht mehr loswerden; außerdem kam jede Messung 0,1 s zu spät.
- **Wie er jetzt hört:** Die letzten 4 s der Band werden mit allen Stellen der Probe in der Nähe verglichen, in sieben Tempi (±6 % um das zuletzt gemessene). Alle 0,5 s wird zusätzlich im ganzen Song gesucht; gesprungen wird nur, wenn die jetzige Stelle deutlich schlechter passt als sonst und eine andere so gut wie beim normalen Mithören, 2 s lang.
- **Gemessen** (Teilwechsel, Mittel der Abweichung, Start pünktlich / 1,5 s zu spät / 3 s zu früh): gleiches Spiel 0,03 / 0,08 / 0,01 s; 5 % schneller 0,03 / 0,12 / 0,02 s; 4 % langsamer 0,05 / 0,06 / 0,03 s; Tempo steigt ab der Mitte um 7 % 0,03 / 0,08 / 0,01 s; anderer Klang (Bass, Hall, Publikum 10 dB unter der Band, 3 % schneller) 0,16 / 0,20 / 0,54 s; sehr lautes Publikum (nur 3 dB unter der Band) 0,45 / 0,41 / 2,1 s; Teil ausgelassen: alle Wechsel genau, nur der Wechsel am ausgelassenen Teil rund 5 s spät; Refrain wiederholt: rund 2 s Bridge-Licht, dann zurück im Refrain. Über alles: 85 % der Teilwechsel auf 0,5 s genau, 94 % auf 1 s. Das Werkzeug dafür (Live-Fassungen mit bekannter Zeitzuordnung) lag im Arbeitsordner und ist nicht Teil des Programms.
- **Grenzen:** Sehr lautes Publikum (nur 3 dB leiser als die Band) und Start, bevor die Band spielt, kann den Anfang verfehlen; dann „Nächster Teil“ oder auf den Teil klicken. Mit einer echten Band live ist das weiter nicht ausprobiert. Die künstlichen Live-Fassungen ändern die Akkorde nicht; spielt die Band ein Solo, das es in der Probe nicht gab, läuft die Uhr weiter.
- **Start:** Ein klarer Einsatz (10 dB lauter als vorher) startet die Uhr genau dort. Ist es beim Drücken schon laut, läuft die Uhr ab 0,7 s vor dem Drücken, und in den ersten 15 s wird am Inhalt nachgeprüft (springt, wenn eine andere Stelle am Song-Anfang 1,5 s lang eindeutig passt). Song nochmal drücken heißt „jetzt los“. Kommt gar kein Ton an, läuft die Uhr ab dem Drücken.
- **Rechenzeit:** im Mittel unter 1 ms pro Tonblock, Spitzen (Suche im ganzen Song) um 20 ms; der Puffer des Eingangs fängt das auf.

## Song-Erkennung und Akzente (ab 2.1.0)

- **Erkennung:** Die letzten 10 s werden mit allen Probe-Aufnahmen verglichen (gleiche Merkmale wie der Song-Folger, jeder zweite Messpunkt, Tempi ±6 %). Erkannt ist ein Song erst, wenn er um 0,04 besser passt als der zweitbeste Song, seine Stelle um 0,12 besser als der Durchschnitt des restlichen Songs, und das 3 s lang gleichmäßig weiterläuft. Bei Stille, Reden oder Klatschen (unter 75 % Musik im Fenster) wird nicht verglichen.
- **Gemessen** an 10 Kunstsongs und „Hh“ (je gleich und 4 % schneller, Start nach 1 s oder mitten im Song): 86 % richtig, im Mittel nach 9 s, nie ein falscher Song. 4 fremde Kunstsongs, die mit ähnlichen Akkorden in derselben Tonart und im selben Tempo gebaut waren: kein Fehlalarm. Mit 6 s Fenster und 2 s Bestätigung gab es dagegen 3 Fehlalarme in 8 Versuchen.
- **Grenzen:** Sehr viel Hall und Publikum (Raum-Mikrofon statt X32-Summe) verhindern das Erkennen oft (dann einfach von Hand starten; ab 2.2.0 deutlich seltener, siehe unten). Zwei Songs mit denselben Akkorden in derselben Tonart und im selben Tempo kann die Erkennung verwechseln. Darum startet „Automatisch“ nur den Song, der laut Setlist als Nächstes dran ist; jeder andere erscheint nur als Knopf.
- **Setlist** liegt in `cues/setlist.json` (kommt in jede Sicherung). Songs, die nicht drinstehen, kommen hinten dran. Nach einem Song ist der nächste in der Liste „erwartet“.
- **Rechenzeit:** Die Erkennung läuft in einem eigenen Thread alle 0,5 s, rund 5 ms pro Song; bei Stille fast nichts.
- **Schläge in der Probe:** ein Einsatz mindestens doppelt so stark wie die üblichen in den 4 s drumherum, dabei 4 dB lauter oder oben ein Scheppern (Becken). Höchstens einer pro 6 s und einer pro 15 s Song, auf den nächsten Beat gelegt. In „Hh“ lagen 7 von 16 gefundenen Schlägen auf deinen D-Marken (Teilwechsel).
- **Schläge live:** Mitten und Höhen 2,5-mal stärker als die normalen Schläge der letzten 4 s, höchstens einer pro 2 s. Gleichmäßiger Takt allein gibt keinen Schlag.
- **Fehler bis 2.0.0:** Ein Akzent im Song-Modus konnte „nächster Teil“ auslösen, wenn die Band langsamer als in der Probe spielte. Behoben, mit Test.

## Tonhöhen-Messung und Generalprobe (ab 2.2.0)

- **Fehler bis 2.1:** Die Harmonie-Merkmale (12 Tonklassen) zählten jede FFT-Zeile einzeln. Oben gibt es viel mehr Zeilen pro Halbton als unten, und der Bereich endete knapp über H. Rauschen (Publikum, Becken, verzerrte Gitarren) sah darum immer aus wie die Töne G bis H. Folge: Jede verrauschte Musik passte am besten zu „Hh“ (Rock, viel Rauschen), und „Hh“ selbst wurde vom Anfang aus nie erkannt.
- **Jetzt:** ein Mittelwert je Halbton über 5 ganze Oktaven (C3 bis H7), und nur was über die Nachbar-Halbtöne hinausragt, zählt als Ton. Rauschen verteilt sich so gleichmäßig auf alle Tonklassen.
- **Gemessen, Song-Erkennung** (10 Kunstsongs und „Hh“; gleich, 4 % schneller, anderer Klang mit Hall und Publikum 10 dB; Start nach 1 s, 30 s, mitten im Song): vorher 60 von 99 richtig, jetzt 98 von 99, nie ein falscher Song, im Mittel nach 9 s. Fremde Songs und Publikum allein: 1 Fehlalarm von 17 (fremder Song in derselben Tonart, im selben Tempo, fast dieselben Akkorde). Neu: Erkannt wird nur, wenn es im Mittel gut genug passt (Kosten bis 0,33, richtige lagen bis 0,28), und die Stelle muss von der ersten Prüfung an gleichmäßig weiterlaufen (höchstens 0,5 s plus 8 % daneben).
- **Gemessen, Song-Folger** („Hh“, 8 Live-Fassungen, je 3 Startzeiten): vorher 85 % der Teilwechsel auf 0,5 s genau und 94 % auf 1 s, jetzt 92 % und 96 %. Sehr lautes Publikum (3 dB unter der Band): im Mittel 0,08 s statt 0,45 s daneben; anderer Klang: 0,08 statt 0,16 s.
- **Ausprobiert und verworfen:** Nach einem Start „schon laut“ in den nächsten 3 s auf einen klaren Einsatz warten und dann neu beginnen. Half bei Gemurmel vor dem Song nicht (leises Intro) und machte den Fall „Band spielt schon, wird gleich lauter“ schlechter (bis 3 s daneben).
- **Generalprobe:** spielt jeden Song der Setlist zweimal als Live-Fassung durch: „wie live“ (3 % schneller, anderer Mix, Publikum 14 dB leiser) und „schwierig“ (4 % langsamer, anderer Mix, 1,6 s Hall, Publikum nur 6 dB leiser). Gemessen wird wie im echten Betrieb: Song-Erkennung mit allen Songs, alle 0,5 s; Song-Knopf 1 s vor der Band. Grün: beide Male nach höchstens 15 s erkannt und alle Teilwechsel höchstens 1 s daneben. Gelb: langsam oder nur einmal erkannt, oder Teilwechsel bis 3 s daneben. Rot: mit einem anderen Song verwechselt, oder ein Teilwechsel mehr als 3 s daneben oder gar nicht. „Hh“: grün (erkannt nach 5,5 und 9 s, alle 9 Teilwechsel auf 0,1 s genau).
- **Grenzen der Generalprobe:** Sie verändert die Probe-Aufnahme, sie ersetzt keine echte Band (andere Akkorde, Soli, Fehler kommen nicht vor). Sie braucht etwa 15 s Rechenzeit pro Song-Minute, läuft nebenher, startet nicht während eines Songs und bricht ab, sobald einer startet. Das Ergebnis liegt in `daten/generalprobe.json` (nur auf diesem Rechner); ändert sich eine Aufnahme oder Show, sagt der Konzert-Check „nochmal laufen lassen“.
- **Gefunden beim Bauen:** Kunstsongs, deren Aufnahme mit völliger Stille beginnt, hatten in der Analyse den Musikanfang 0 s. Die Generalprobe nimmt darum denselben Anfang wie der Song-Folger. Ist beim Drücken schon Gemurmel zu hören, das so laut ist wie ein leises Intro, beginnt der Song bis 2 s zu früh (die Generalprobe zeigt das als Gelb).

## Applaus, Rückblick, Mitschnitt, MIDI, Handy, Gerät testen (ab 2.2.0)

- **Applaus erkennen:** Klatschen ist gleichmäßiges Rauschen. Gemessen wird die spektrale Flachheit zwischen 400 und 8000 Hz (über 1,5 s geglättet): Klatschen lag bei 0,62, die Rock-Aufnahme „Hh“ höchstens bei 0,35. Grenze 0,45, und es muss lauter als Stille sein.
- **Song zu Ende:** wenn der Song-Folger am Ende ist, wenn die Band nach dem letzten Teil 3 s aufhört, oder wenn das Publikum im Schluss (letzter Teil oder letztes Viertel) 3 s lang klatscht. Klatschen mitten im Song beendet ihn nicht. Applaus-Licht mindestens 6 s, solange geklatscht wird länger, höchstens 25 s; dann Pausenlicht, bis ein Song startet oder 3 s lang wieder Musik kommt. Die Analyse merkt sich jetzt, wo die Musik in der Aufnahme aufhört (ältere Proben: beim nächsten „Show neu bauen“).
- **Rückblick:** eine Datei pro Tag in `daten/rueckblick/` (eine Zeile pro Ereignis, übersteht Abstürze; nicht in der Show-Sicherung). Wie sicher das Programm mitgehört hat, wird einmal pro Sekunde nachgesehen. Hinweise: unter 60 % sicher, mindestens 20 % ohne Ton, oder im selben Teil mindestens 2-mal korrigiert.
- **Mitschnitt:** Ton vom Song-Start bis Song-Ende (höchstens 12 Minuten), als FLAC in `daten/proben/weitere/<Song>/`. Die neuesten 2 Mitschnitte pro Song bleiben, höchstens 4 weitere Aufnahmen. Zugeordnet wird mit dem Song-Folger (alle 0,5 s ein Paar „Stelle im Mitschnitt → Stelle in der Probe“, nur wo er sicher war), erst 20 s nach dem letzten Song und nie, solange ein Song oder die Generalprobe läuft. Unter 60 % sicher: verworfen. Die Erkennung nimmt pro Song die Aufnahme, die am besten passt. Getestet mit Kunstsongs und veränderten Aufnahmen, nicht mit einem echten Konzert-Mitschnitt.
- **MIDI:** python-rtmidi (CoreMIDI, Windows MME). Belegung in `cues/midi.json` (kommt in die Sicherung). Vorlagen gelten auf jedem MIDI-Kanal. Fader fangen, wenn sie höchstens 4 % neben dem Wert stehen oder ihn überqueren; schiebt jemand mit der Maus, muss der echte Fader neu fangen. MIDI-Clock: 24 Takte pro Viertel, Tempo aus den letzten 48 Takten, nach 2 s ohne Clock wieder das gehörte Tempo. Getestet mit einem virtuellen MIDI-Gerät auf dem Mac (Verbinden, Lernen, Tasten, Clock), nicht mit einem echten Controller; die Vorlagen stammen aus den Anleitungen und sind ungeprüft.
- **Handy-Fernbedienung:** eigener Server auf Port 8765 (oder dem nächsten freien) für alle Geräte im Netz, nur solange sie eingeschaltet ist. 6-stellige PIN (im QR-Code), danach ein zufälliger Schlüssel pro Handy. 5 falsche PINs: 30 s warten; 30 falsche insgesamt: 5 Minuten keine PIN. Höchstens 10 Handys. Unverschlüsselt (http), darum nur im eigenen Netz. Beim ersten Einschalten fragen Mac und Windows, ob das Programm Verbindungen annehmen darf. Getestet im Browser mit Handy-Größe, nicht mit einem echten Handy im Schul-WLAN.
- **Ein Gerät testen (2.2.1):** „Bewegen“ nimmt ohne Eintrag Kanal 1 und 2, „Kanal-Lauf“ zieht jeden Kanal 2 s auf 255, die Seite zeigt die gesendeten Werte. Enttec-Art „Open DMX, andere Sende-Art“: Break als eine 0 bei 57600 Baud (156 µs unten, 35 µs oben), dann das Paket bei 250000 Baud, falls ein Treiber das Break-Signal nicht richtig weitergibt (mit echtem Gerät noch nicht geprüft).
- **Ein Gerät testen:** Alle Kanäle außer denen des Testgeräts sind 0 (gilt auch für die Lichter im Patch). Blackout und Warmweiß machen es dunkel. Ohne Bedienung endet der Test nach 15 Minuten. Rohe Werte gehen ungeprüft hinaus wie beim bisherigen Kanal-Test: Strobo-, Programm- und Reset-Kanäle unten lassen. Beim Speichern: Pan 540°, Tilt 270° angenommen; der Shutter-Wert, bei dem beim Testen Licht kam, gilt als „offen“, Blitzen bleibt gesperrt. Enttec-Art von Hand (Open DMX / DMX USB Pro) liegt in `daten/dmx.json` (nur dieser Rechner).

## Schlagzeug-Solo (ab 2.3.3)

- **Fehler bis 2.3.2:** Bei einem lauten Schlagzeug-Solo zeigte die Automatik ruhiges Licht. Becken und Snare rauschen wie Klatschen (Applaus-Erkennung schlug an, der Takt wurde ständig neu gezählt), zwischen den Schlägen ist es kurz still wie zwischen Silben (Rede-Erkennung schlug an), und die Stärke wurde nur im Vergleich zur letzten Minute gemessen: Minutenlang volle Kanne wurde "normal".
- **Jetzt:** Applaus nur ohne Bass (Klatschen 3 % Bass, Schlagzeug 17 bis 70 %), Rede nur bei tonalem Klang (Flachheit unter 0,33, Schlagzeug liegt bei 0,36 bis 0,55). Laut zählt auch absolut (Energie ab 0,3 hebt die Stärke). Die Stärke hält 3 s nach (ein Break macht das Licht nicht ruhig), ein klarer Rhythmus mit mindestens 2 Treffern pro Sekunde ist nie "Ruhe", und der erste Look eines Songs kommt erst kurz nach dem ersten Schlag.
- **Treffer:** In starken Looks springt das Licht auf jedem kräftigen Einsatz hoch (höchstens alle 90 ms, die Lampen abwechselnd), große Schläge geben kurz Weiß, im Höhepunkt bewegen sich die Köpfe doppelt so schnell. Die Treffer starten bei 62 % Helligkeit: So bleibt jeder Sprung unter 0,4 und zählt nicht als Blitz (der Blitz-Wächter würde das Licht bei einem Wirbel sonst dunkel halten).
- **Gemessen** (künstliches Solo mit Raumhall durch die ganze Show, Profil „Schulfest Abend“): starke Looks 73 % der Zeit (vorher 27 %), Rede und Applaus nie (vorher immer wieder). „Hh“ bleibt ruhig: 6 Look-Wechsel pro Minute, 99 % der Beats.

## Rede-Erkennung (ab 2.3.0)

- **Woran:** Zwischen den Silben ist es immer wieder kurz fast still (mindestens 23 % der Momente in den letzten 3 s), und der Takt ist unklar. Gemessen mit einer Ansage (macOS-Stimme): sauber 100 %, mit Hall und Publikum 93 %, mit viel Hall 85 % erkannt. Die Band in „Hh“ (auch „im Saal“), alle Test-Songs und Applaus: nie. Vorher erkannte das Programm Rede praktisch nie (die Beat-Erkennung hörte Silben als Beats).
- **Folge:** Bei Rede geht das Licht nach 2 s weich aufs Grundlicht („Rede erkannt“), danach zählt die nächste Musik als neuer Song.
- **Grenzen:** Ein Song mit Stopps (Band schweigt mehrere Takte, nur Gesang) könnte kurz als Rede gelten. Singen ohne Band (a cappella) gilt oft als Rede.

## Song-Licht wie von einem Lichtdesigner (ab 2.3.0)

- **Dramaturgie:** Strophe und Intro ruhig in einer Farbe (A), jeder Refrain „stark“ (Spots in B über den PARs in A, langsamer Schwenk, Puls auf 1 und 3), das Größte erst im letzten Refrain und im Finale (Kreise, Puls auf jedem Schlag, Strobo falls vorhanden). Vorher waren oft schon der erste Refrain und lange Strecken „Höhepunkt“, und dort wechselten Rot und Blau alle 4 Beats.
- **Alle 8 Takte auf der Eins** eine kleine Änderung (anderes Gobo, im Refrain tauschen Spots und PARs die Farben), oder dort, wo die Analyse einen Wechsel gehört hat, ihn aber im selben Teil ließ (Strophe 1 und 2). Ruhige Teile bleiben stehen.
- **Zwei Farben pro Song:** aus guten Paaren, die auch Köpfe mit Farbrad zeigen können (Blau/Rot, Grün/Pink, Blau/Pink …), schnelle Songs kräftiger, langsame kühler, nur Farben aus dem Profil. Jeder Song bekommt möglichst ein anderes Paar. Gold und Orange stehen hinten, weil das Farbrad der MH-X25 dafür nur ein blasses Lachsrosa hat.
- **Effekte zählen im Takt der Probe:** Der Song-Folger kennt die Stelle auf etwa 20 bis 70 ms genau (gemessen an „Hh“ mit Hall, Publikum und 3 % schneller), also immer genauer als ein halber Beat. Daraus weiß die Effekt-Uhr, welcher Schlag die Eins ist; der Takt-Folger liefert die genaue Lage der Schläge. Ohne Song nimmt die Effekt-Uhr die Eins vom Takt-Folger.
- **Alte Song-Shows** bleiben, wie sie sind. Das neue Licht bekommt ein Song erst mit „Show neu bauen“ in der Probe.
- **Prüfstand** (`werkzeuge/pruefstand.py`, „Hh“ im Song-Modus): Beats 99 % (vorher 52 %), Lichtwechsel an allen D-Markierungen innerhalb einer Sekunde (vorher 67 %), Farbwechsel nur noch etwa alle 6 Sekunden statt Dauer-Wechsel.

## Musik-Automatik wie ein Operator (ab 2.3.0)

- **Zwei Farben pro Song** (wie bei den Song-Shows) statt einer neuen Palettenfarbe bei jedem Look. Nach 3 s Pause (leise, Rede, Applaus) gilt die nächste Musik als neuer Song und bekommt das nächste Farbpaar.
- **Wechsel auf der Eins:** Kennt der Takt-Folger die Eins, wechselt ein Look nur zu Beginn einer 8-Takt-Phrase; bei einem großen Sprung (zwei Stufen) oder einem Becken auf der Eins mit neuer Stärke schon auf der nächsten Eins, dann zählen die Phrasen ab dort. Ohne Eins wie bisher nach Beats.
- **Ruhiger:** Farben tauschen höchstens zu Beginn einer Phrase (vorher alle 4 Beats), eine Bewegungsrunde dauert mindestens 4 s, über 140 BPM pulst das Licht auf 1 und 3, Akzente kommen auf der echten Eins.
- **Gemessen** (Prüfstand, „Hh“, Profil „Schulfest Abend“): 6 statt 11 Look-Wechsel pro Minute, 5 statt 17 bis 22 Farbwechsel pro Minute, Bewegung im 95-%-Wert 49 statt 105 °/s, 52 % der Wechsel auf der Eins (vorher 7 %).
- **Grenzen:** Ohne Probe kennt die Automatik die Songteile nicht. Ein Refrain beginnt im Licht oft erst am Ende der laufenden Phrase (bis zu 8 Takte später). Für Songs, die bei der Probe aufgenommen sind, ist der Song-Start genauer.

## Konzert-Sicherheit (ab 2.0.0)

- **Enttec, drei Wege:** FTDI-Treiber (Windows, ftd2xx.dll per ctypes), USB direkt (pyftdi/libusb, Mac oder Windows mit Zadig), serieller Port des eingebauten Treibers (Mac `/dev/cu.usbserial-…`, Windows COM). Der erste, der klappt, wird benutzt. Das Enttec DMX USB Pro wird am Namen erkannt und bekommt fertige Pakete. Alles nur gegen nachgebaute Treiber getestet, kein echtes Enttec.
- **30 DMX-Pakete pro Sekunde** (vorher 40): 512 Kanäle brauchen 23 ms auf der Leitung, und vor jedem Break muss das vorige Paket draußen sein. Die Show rechnet weiter 40 Bilder pro Sekunde.
- **Wackelkontakt:** Reißt die Verbindung ab, läuft die Show im Simulator weiter und die Ausgabe sucht jede Sekunde neu; danach sendet sie von selbst weiter. Der Knopf bleibt dabei auf „an“.
- **Ton-Eingang:** Unter Windows erscheint jedes Gerät nur einmal (WASAPI mit automatischer Umrechnung, sonst MME, nie WDM-KS). Kann ein Gerät 44,1 kHz nicht, wird umgerechnet. Reißt der Eingang ab, wird er alle 2 s neu geöffnet (Geräteliste neu einlesen, Gerät am Namen wiederfinden). Die gewählte Quelle wird gemerkt und nach einem Neustart von selbst wieder geöffnet; DMX bleibt nach einem Neustart trotzdem aus.
- **Ruhezustand:** Solange das Programm läuft, schlafen Rechner und Bildschirm nicht ein. Ein zugeklapptes MacBook schläft trotzdem.
- **Sicherung:** bei jedem Start eine kleine Sicherung (ohne Aufnahmen, die letzten 10), „Show sichern“ mit allem. Laden geht beim nächsten Start, vorher wird gesichert. Kaputte Sequenz-, Proben- oder Gerätedateien werden übersprungen und stehen im Logbuch, statt den Start zu verhindern. JSON wird mit fsync geschrieben.
- **Konzert-Check** schaltet nie etwas selbst (außer dem DMX-Knopf, wenn man ihn drückt).

## Mac-App, Website und Updates

- **Die Website** ist für GitHub Pages vorbereitet. Cloudflare muss einmal im eigenen Konto mit dem Repo verbunden werden.
- **Das Repo muss öffentlich sein,** denn Downloads aus privaten Repos gehen nicht ohne Anmeldung.
- **Keine Lizenz vergeben:** Es wurde noch keine Lizenz für den eigenen Code gewählt.
- **Die Mac-App enthält aubio nicht,** wegen der GPL. Seit 2.3.0 braucht sie es auch nicht: Der eigene Takt-Folger ist genauer.
- **Die App ist nicht von Apple beglaubigt** (kein bezahltes Konto). Beim ersten Start braucht es „Dennoch öffnen“. Nach Updates kann macOS erneut nach dem Mikrofon fragen.
- **Updates:** Beim Start wird einmal gesucht, die Datei lädt im Hintergrund. Installiert wird nur auf Klick und nie bei laufender DMX-Ausgabe. Geprüft wird die Prüfsumme aus dem Release. Eine eigene digitale Unterschrift gibt es nicht, die Sicherheit hängt also am GitHub-Konto.
- **Beispieldaten** kommen nur beim allerersten Start in den Datenordner. Neue Beispielprofile aus Updates erscheinen daher nicht von selbst. Der Gerätekatalog kommt dagegen mit jedem Update neu.
- **Tablet:** Die App selbst hat noch keinen `--netz`-Knopf, das geht nur aus dem Quellcode.

## Vorbereitet für die Schritte 8 bis 12

| Schritt | Wo es andockt |
|---|---|
| 8 Licht-Chat | **Fertig in 2.0.0** (`licht_chat.py`), siehe oben |
| 9 Profile per API | `entwurf_setzen("profil", ...)` samt Prüfung und Speichern gibt es schon und ist getestet |
| 10 X32 | Das Modul setzt `show.overrides` oder einen eigenen Rede-Eingang und liest `x32.json`. Audio vom X32 läuft schon über `audio.quellen.Eingang` mit Kanalwahl |
| 11 Klick-Positionen | `pantilt.py`, `szenen.zeige_auf` und die Versatz-Felder in `stage.json` sind fertig und getestet. Es fehlt nur die Oberfläche |
| 12 Generalprobe | Handbuch-Abgleich, Einmessen, Enttec testen |

## Claude überall (2.4.0)

Wunsch der Technik-AG: „alles über die Claude-API“ (Erkennung und Programmieren über den Chat funktionierten nicht gut).

- **Der Licht-Chat ging mit Claude nie:** Seine Werkzeug-Beschreibung hatte 17 Felder „Typ oder null“, Claude erlaubt höchstens 16 und lehnte jede Anfrage ab (400). Ohne Schlüssel fiel das nicht auf. Jetzt sind seltene Felder weglassbar statt null-bar; ein Test zählt die Felder (`unionen`).
- **Live mit Claude** weicht vom Wortlaut der Grundregel „Offline zuerst“ ab. Umgesetzt ist der in CLAUDE.md vorgesehene „Live-Regisseur (Version 2)“ mit seinen Regeln: nur Zahlen, nie der Ton; nur innerhalb der Profilgrenzen; keine Antwort = alles bleibt, wie die Automatik es fährt. Die Show läuft ohne Internet unverändert.
- **Alle 8 Sekunden statt alle 30 bis 60**, dazu sofort bei einem Wechsel (Rede, Applaus, Drop): Der Wunsch war, dass zum Beispiel ein Solo sofort kräftig wird. Mit dem schnellen Modell kostet das wenig.
- (bis 3.4, Regie ab 4.0 entfernt) **Grenzen der Regie** (nach Tests mit dem echten Claude): Er verwechselte aus den Zahlen eine Ansage mit einem Solo und ein Schlagzeug-Solo mit einer Strophe. Deshalb: bei kräftiger Musik nie schwächer als die Automatik, höchstens eine Stufe kräftiger, die eigene Rede-Erkennung wird nie überstimmt.
- **„Nichts von der KI geht direkt live“** gilt weiter für alles, was gespeichert wird (Chat, Lichtdesign, Profile: Vorschau, dann Übernehmen). Die Regie speichert nichts; sie wählt live nur unter den festen Looks der Engine.
- (bis 3.4) **KI-Regie war beim ersten Start an, wenn ein Schlüssel da ist** (Wunsch: alles über die API). Der Knopf auf der Show-Seite schaltet sie ab; gemerkt wird es in `sitzung.json`.
- **Modelle:** Chat und Lichtdesign `claude-opus-5-5`, Regie `claude-haiku-5-5` mit kurzem Nachdenken (Antwort in 2 bis 6 Sekunden). Ohne Nachdenken war Haiku schneller, verwechselte aber Applaus mit Musik und ließ ein falsches Drop-Licht in einer Ballade stehen; mit Nachdenken erkannte er beides, fast so gut wie Sonnet (das live etwa das Zehnfache kostet; einstellbar in `lokal.json`).
- **Kosten** (gemessen): Chat etwa 3 Cent pro Nachricht, Lichtdesign eines Songs etwa 7 Cent, Regie mit Haiku etwa 2 Cent pro 3 Minuten Musik (rund 35 Cent pro Stunde). Limit der Regie: 1 € pro Sitzung.
- **Wer zahlt:** offen (siehe Offene Fragen in CLAUDE.md).

## iPad-Pult, Ton-Stabilität und DIP-Schalter (ab 2.5.0)

- **iPad-Pult:** eigener Netz-Server (Erweiterung der Handy-Fernbedienung, Port 8765) mit Seite `/pult/` und WebSocket
  `/pult/ws`. Gekoppelt wird über ein 5-Minuten-Fenster mit PIN am MacBook; gespeichert wird nur der SHA-256 des
  Schlüssels (`daten/netz_geraete.json`). Der Stand geht 25-mal pro Sekunde und nur mit Änderungen ans iPad (die
  Mac-Oberfläche bekommt weiter alles 40-mal pro Sekunde). Was das iPad darf, steht in `lichtsteuerung/aktionen.py`.
  Gehaltene Tasten (Flash, Halten) lässt das MacBook los, wenn die Verbindung abreißt oder 4 s nichts kommt.
- **Seiten pro Bildschirm:** iPad und Mac blättern die Fader-Seiten unabhängig; die Executoren sind für alle dieselben.
- **Fader auf 0:** Eine neu zugewiesene Sequenz bekommt Fader 100 %, und Go auf einen Fader unter 2 % zieht ihn hoch.
  Vorher blieb der Fader auf 0, und Go zeigte nichts.
- **Not-Tasten übers Netz** werden fest gesetzt (an/aus), nicht umgeschaltet: Ein doppelt angekommener Druck schaltet
  nicht zurück.
- **Ton:** Nach einem Aussetzer gelten die letzten Messwerte noch 3 s (vorher nach 0,5 s Grundlicht). Wiederverbinden
  mit wachsender Pause, Logbuch nur „weg“ (mit Grund) und „wieder da“. Die meisten „Ton weg“ am 21.11. waren Schlaf
  des Macs (Deckel zu); der Konzert-Check warnt jetzt bei Deckel zu und Akku, das Programm erkennt Schlaf.
- **Vorlauf:** Beats gehen 60 ms (X32-USB) bzw. 100 ms (Mikrofon) vor ihrer Zeit raus, weil Ton-Weg, Puffer, Bild und
  DMX zusammen etwa so lange brauchen.
- **DIP-Schalter:** Schalter 1 zählt 1, 2 zählt 2, 3 zählt 4 … Die Schalterzahl kommt pro Gerätetyp (Feld
  `adresse_einstellen` oder `lichtsteuerung/adressierung.py`); ohne Angabe 9 Adress-Schalter plus Display-Schreibweise.
- **Profil Weihnachtszauber:** wie Weihnachten, aber beat_reaktion 0,6 und Bewegung voll. Strobo bleibt aus.
- **Nicht getestet** bis zum Aufbau: echtes iPad (nur WebKit-Nachbildung), WLAN am Ort, Bonjour-Name im Router-Netz.

## Ton vom X32: Kanal-Rollen (ab 2.5.1)

- **Rollen:** Summe, Bassdrum, Snare, Gesang, Rednerpult, Band. Der Eingang öffnet alle Kanäle des Geräts (höchstens 32)
  und gibt jeder Rolle ihren eigenen Block; jede Rolle misst Grundpegel und Spitze selbst („spielt“ = 15 dB über dem
  eigenen Grundpegel). Grund: Die USB-Kanäle kommen vor dem Fader, ihre Pegel sind an jedem Abend anders.
- **Rede sicher:** Mikro (Gesang/Rednerpult) aktiv und Schlagzeug/Band seit 1,5 s still. Hört das Gesangsmikro nur das
  Schlagzeug mit (Übersprechen), springt sein Pegel genau mit den Schlägen (Korrelation ≥ 0,5): Das zählt nicht als Stimme.
- **Schlagzeug-Solo:** mindestens 2,5 Schläge pro Sekunde auf Bassdrum/Snare, keine Stimme, Band still, 2 s lang.
  Dann mindestens Stärke 2 (das Licht knallt).
- **Applaus** zählt nicht, solange die Band spielt.
- **Rhythmus-Mischung (Bassdrum/Snare in den Takt-Folger) ist aus:** gemessen mit künstlichen Songs (6 Stile, viel Hall,
  sehr lautes Publikum) Beats 94,6 → 95,8 %, aber bei EDM rutschte die Eins um einen Schlag. Mit sauberer Summe vom X32
  sitzt der Takt ohnehin bei 97–99 %. Schalter: `RHYTHMUS_MISCHEN` in `lichtsteuerung/audio/rollen.py`.
- **Nicht getestet** bis zum Aufbau: echtes X32 (Kanal-Zuordnung, Pegel, Latenz). Geprüft nur mit nachgebildeten
  Mehrkanal-Eingängen und künstlichen Einzelspuren (`werkzeuge/testmusik.py`, `tests/test_rollen.py`).
- **Selbsttest der Mac-App:** Die Suche nach der eigenen Adresse über den Rechnernamen hing auf den Mac-Bau-Rechnern
  bei GitHub sekundenlang (Selbsttest 2.5.0 scheiterte). Sie läuft jetzt im Hintergrund mit Zwischenspeicher; eine
  Anfrage wartet höchstens 0,3 s. Das hilft auch im Saal, wenn der Router keinen DNS hat.

## Licht weniger langweilig: Stärke in dB, neue Looks, Stopp (ab 2.5.2)

- **Stärke (laut/leise) neu gemessen:** Pegel in dB über etwa 1 s gegen die lauten Stellen der letzten 5 Minuten Musik
  (`lichtsteuerung/audio/lautheit.py`). Vorher wurde der Pegel durch seine eigene Spitze geteilt; das maß eher „gleich-
  mäßig oder nicht“: Ein Intro nur mit Akkorden kam lauter heraus als die Strophe mit Schlagzeug, der Refrain kaum lauter
  als die Strophe. Umrechnung: 0 dB unter dem Bezug = 1,0, 1,5 dB = 0,8 (Höhepunkt), 4 dB = 0,6 (stark), 9 dB = 0,35
  (mittel), 15 dB = 0. Gemessen an den Test-Songs: Refrain 0 dB, Überleitung −1, Strophe −4, Bridge −6, Intro −13 dB.
- **Erster Song:** Ohne gemerkten Bezug gilt am Anfang „es wird noch 4 dB lauter“ (schrumpft in 45 s Musik auf null).
  Mit 6 dB über 90 s bekam ein lautes Schlagzeug-Solo am Anfang eine Minute lang nur mittlere Looks. **Gemerkter Bezug:**
  Nach einer Minute Musik merkt sich das Programm die lauten Stellen pro Ton-Eingang und Summen-Kanälen
  (`sitzung.json`, „ton_bezug“). Am 3.12. gilt also der Bezug vom Soundcheck am 2.12. Gemessen: Schlagzeug-Solo als
  erster Song ohne Bezug 38 % starke Looks, mit Bezug 83 %; Ballade ohne Bezug zu 81 % stark, mit Bezug ruhig am Anfang.
  Ein zu hoher gemerkter Bezug gibt 0,05 dB pro Sekunde Musik nach.
- **Wechsel:** Abwechslung weiter nur zu Beginn einer 8-Takt-Phrase. Neu: Lauter werden wartet nicht. Ein Sprung um
  0,2 auf einer Eins (oder ein Becken) gilt als neuer Songteil, und ist die Musik seit 2 Takten stärker als der Look,
  kommt der stärkere Look auf der nächsten Eins. Ruhiger werden entscheidet einen Takt nach dem Phrasen-Anfang (auf der
  Eins selbst kennt der Pegel einen neuen, lauteren Teil noch nicht; sonst ging das Licht genau beim Refrain kurz auf
  ruhig). Die Stärke hält Spitzen 6 s (vorher 3 s, sie sprang zwischen zwei Schlägen über die Höhepunkt-Grenze).
- **Looks:** 19 statt 12. Ruhige und mittlere Looks bewegen sich langsam (vorher standen die Köpfe dort still);
  „Stehen“ bleibt als Ruhepunkt. Neu: Ruhe kreist, Langsame Acht, Wippen, Acht, Gegenlauf (gespiegelte Kreise),
  Ballyhoo, Farb-Lauf (drei Farben wandern alle 4 Takte ein Gerät weiter).
- **Stopp:** Hört die Band schlagartig auf (davor mindestens 1 s dichte, kräftige Musik, dann innerhalb von 0,2 s
  mindestens 25 dB leiser als der Bezug), geht das Licht in starken Looks aus; beim Einsatz kommt ein voller Akzent.
  Lücken zwischen Tönen (Ballade, Solo), leise Teile und Ausklingen zählen nicht. Gemessen an 9 Test-Stücken: nur die
  harten Schlusspunkte (Rock, Punk, Shuffle, Akustik) und zwei Breaks im Schlagzeug-Solo.
- **Messung vorher → nachher** (Test-Songs, Rig wie am 3.12.: 2 MH-X25 + LED PAR 64, Profil Weihnachtszauber):
  Pop-Song mit Strophe/Refrain: verschiedene Looks 5 → 11, starke Looks 22 → 74 %, Bewegung im Median 0 → 28 °/s,
  Refrain jetzt Höhepunkt (vorher meist „Farbwechsel“ ohne Bewegung). Farbwechsel pro Minute 3,6 bis 6,8 (Ziel ≤ 8).
  Look-Wechsel pro Minute 3,5 bis 7. Bewegung in Ballyhoo/Höhepunkt/Kreis bis 94 bis 172 °/s (95 %).
- **Grenzen:** Gemessen nur mit künstlicher Musik (echte Probe-Aufnahmen „Hh“/„Boböd“ lagen nicht mehr vor).
  Ohne Soundcheck-Bezug wird der erste Song des Abends nach sich selbst eingeschätzt.

## Gesang: eigener Kanal-Prozessor (ab 2.5.5)

- **Wunsch:** Gesang und Instrumente am MacBook besser bearbeiten als mit dem X32 (dort 4 EQ-Bänder) und besser als
  fertige Programme. Selbst gebaut, im Stil der Lichtsteuerung. Am Mittwoch (2.12.) wird es ausprobiert; klappt es
  nicht, bleibt es aus.
- **Eigenes Programm** (`gesang/`, Swift, ohne Xcode baubar). Aufbau:
  - Das Fenster (AppKit + WKWebView) startet den Ton-Motor als eigenen Prozess (`Gesang --motor`) und startet ihn
    neu, wenn er stirbt.
  - Der Motor: AUHAL mit Ein- und Ausgang auf „X-USB“, 4 Linien, HTTP-Server auf Port 8771 für Fenster, Handy und die
    Anzeige in der Lichtsteuerung.
  - Die Lichtsteuerung liest nur `/api/stand` (zweimal pro Sekunde, `lichtsteuerung/gesang.py`). Einstellen kann sie
    nichts. So bleibt ein Absturz auf einer Seite ohne Folgen für die andere.
- **Eine Linie:** Eingang → Low-Cut (12/24 dB/Okt.) → 6 Bänder (Glocke, Low-Shelf, High-Shelf; RBJ-Formeln) → High-Cut →
  Kompressor (weiches Knie) → De-Esser (geteiltes Band) → Tonhöhe → Limiter (Decke −1 dBFS, 1,5 ms Vorausschau).
- **Wachen:** Nach jeder Station wird geprüft:
  - kein NaN oder Unendlich,
  - nicht über +60 dBFS (eine Station, die davonläuft; nur laut fängt der Limiter),
  - keine Gleichspannung, die die Station selbst erzeugt (0,3 s lang),
  - nicht zu viel Rechenzeit.
  Eingang und Ausgang (reine Verstärkung) werden nicht geprüft. Schlägt eine Prüfung an, wird nur diese Station
  ausgelassen, mit Grund („rechnete Unsinn“, „Gleichspannung“ …). Bei 3 Fehlern in 10 s läuft die Linie CLEAN
  (Eingang mit Schutz-Limiter). Gerät weg oder keine Rückrufe mehr: Der Motor versucht es alle 2 s neu, alle Anzeigen
  zeigen das rote Banner „auf die Clean-Kanäle wechseln“. Bei Überlast geht zuerst die Tonhöhe aus, dann der De-Esser.
  Dazu (ab 2.5.6): Eingang nicht lesbar (rot, neuer Versuch), Abtastrate am Pult geändert (Neustart mit der neuen),
  Mikrofon-Erlaubnis fehlt (rot, mit Weg in den Systemeinstellungen), Kanal exakt still (Hinweis „Card Out prüfen“),
  zwei Linien auf demselben Rückweg (Hinweis), Eingang übersteuert (Hinweis an der Linie).
- **Umschalten ohne Knacksen (ab 2.5.6):** Verstärkungen gleiten (5 ms), Stationen blenden 10 ms ein und aus, „Clean“
  blendet über, neue Filter-Einstellungen (EQ, Low-Cut, High-Cut, Presets) blenden 20 ms von den alten Filtern (die so
  lange mitrechnen) zu den neuen. Gemessen als Höhen-Spitze beim Umschalten im laufenden Ton: vorher bis −18 dBFS
  (Clean an), jetzt überall unter −68 dBFS. Der Notfall-CLEAN bei Fehlern schaltet absichtlich hart (einfach und sicher).
- **Was den Ton kurz unterbricht:** Eingang, Rückweg, Gerät oder Puffer ändern (Neustart, alle Rückwege kurz still).
  Linie an/aus geht ohne Neustart (seit 2.5.6; vorher ~0,7 s Stille auf allen Rückwegen, auf dem Bau-Rechner gemessen).
- **Gemessen** (Datei-Modus, `tests/test_gesang.py`):
  - EQ-Bänder ±0,5 dB zur Formel, Steilheit von Low-Cut und High-Cut geprüft.
  - Limiter nie über der Decke, alle Presets laufen sauber.
  - Tonhöhe: eine künstliche Stimme, 31 Cent zu hoch, landet innerhalb von 15 Cent auf dem Ton, ohne Knackser.
    Zusätzliche Verzögerung im Mittel etwa 10 ms, höchstens unter 20 ms.
  - 10 s Ton mit allem an rechnen in unter 1,5 s.
- **Verzögerung ohne Tonhöhe:** rechnerisch Puffer 64 (1,3 ms) rein und raus plus 1,5 ms Limiter plus USB, also etwa
  5–8 ms. Gemessen wird sie erst am X32.
- **Prüfstand ohne X32 (29.11.):**
  - `Gesang --motor --sim`: simuliertes Gerät (32 Kanäle) mit demselben Ton-Faden-Code wie live. Mit dem Zähler
    `tests/gesang_zaehler.c` (DYLD_INSERT_LIBRARIES): im Ton-Faden 0 Speicher-Anforderungen, auch bei Einstellungen im
    Dauerfeuer (90 s, ~3000 Änderungen). Langsamster Block bei Puffer 64: 40 % der Zeit, bei 32: 66 % (MacBook Air).
  - Fehlalarm-Suche mit Plopp-Lauten, Bass (31/41 Hz), Bassdrum, Wind, Synth-Rechteck, Gleichspannung am Eingang: vorher
    112 Fehlalarme (Gleichspannungs-Prüfung zählte Blöcke statt Zeit), jetzt 0.
  - Web-Server mit kaputten Anfragen: Eine negative Länge brachte den Motor zum Absturz (behoben); 300 offene
    Verbindungen, 50 gleichzeitige Abfragen ok; eine lange Aufnahme blockierte den Motor (Lichtsteuerung zeigte
    „Gesang weg“) – jetzt im Hintergrund.
  - Kuhschwanz-EQ mit großer Verstärkung und Q ≥ 3 rechnete NaN → Steilheit jetzt 0,3–1.
  - Echtes Gerät: Job `gesang-geraet` (Zweig mac-probe) mit „BlackHole 16ch“ (virtuelles Kabel), siehe
    `werkzeuge/gesang_echtgeraet.py`. Ergebnis 29.11.: Ton kommt auf den richtigen Kanälen an (1→9, 2→10,
    3→11, 4→12, alle anderen still), „Neutral“ = Kabel, −6 dB stimmt, Verzögerung durch Gesang 4,2 ms bei Puffer 64
    (gemessen, ohne die Wege zum Pult), Linie an/aus ohne Lücke für die anderen, Core Audio neu → fängt sich nach ~2 s,
    Abtastrate 48 → 44,1 kHz → läuft mit der neuen, Gerät weg → rotes Banner, wieder da → läuft, 0 Lesefehler.
    Pegel durch Gesang auf 0,02 dB genau. Ein zweites Programm liest gleichzeitig mit 44,1 kHz vom Gerät (so öffnet
    die Lichtsteuerung den Eingang): Gesang bleibt bei 48 kHz, kein Neustart, keine Lesefehler, das andere Programm
    bekommt Ton. Der Messweg selbst (PortAudio in Python auf der virtuellen Maschine) hat viele kurze Aussetzer; die
    Auswertung ordnet Aussetzer beim Abspielen und Aufnehmen dem Messweg zu.
  - Antworten unter Last: Das Speichern der Einstellungen im Steuer-Faden dauerte bei schwer arbeitender Festplatte
    bis 3,2 s – so lange bekamen Wächter und Lichtsteuerung keine Antwort (Fehlalarm „Gesang weg“, gefunden im
    40-Minuten-Dauerlauf). Jetzt im Hintergrund, gebündelt nach 0,5 s: längste Antwort 3 ms unter derselben Last.
    Unter reiner Rechen-Volllast (2× so viele Prozesse wie Kerne) antwortet Gesang in 2–4 ms, 0 verpasste Blöcke.
    Lichtsteuerung meldet „weg“ nach 3 s ohne Antwort, der Wächter startet hart neu nach 5 verpassten Antworten.
  - Dauerlauf 40 min (Simulation, Änderungen alle 2 s, Abfragen wie Fenster/Lichtsteuerung/Wächter): 1,8 Mio. Blöcke,
    0 verpasst, 0 Speicher im Ton-Faden, 0 Stations-Fehler, Speicher konstant 15 MB.
- **Nicht getestet** bis Mittwoch:
  - der echte Ton-Weg mit dem X32 (USB-Karte; der gleiche Weg mit einem virtuellen 16-Kanal-Gerät ist getestet),
  - der Mikrofon-Dialog von macOS (das Fenster fragt jetzt gleich beim Öffnen; ohne Erlaubnis kommt Stille und ein
    rotes Banner mit Anleitung).
  Den Klang beurteilt die Technik-AG: zuhause per Datei, am Mittwoch live.
- **Sicherheit:** Am Mac (127.0.0.1) geht alles. Aus dem WLAN nur, wenn „Handy-Zugriff“ an ist, und nur mit gekoppeltem
  Gerät (PIN/QR, gespeichert wird nur ein SHA-256 des Schlüssels). Ohne Handy-Zugriff hört Gesang nur auf 127.0.0.1.
  Fremde Webseiten im Browser des Macs kommen nicht durch (kein CORS, Host- und Origin-Prüfung; vor 2.5.6 hätte eine
  Webseite über 127.0.0.1 Gesang steuern oder beenden können). Kaputte Anfragen: 400; offene Verbindungen ohne Daten
  werden nach 15 s geschlossen; aus dem WLAN höchstens 64 gleichzeitig.
- **Verpackung:** `packaging/bauen.sh` baut Gesang mit (`gesang/bauen.sh`, Intel heißt dort x86_64) und legt
  `Gesang.app` nach `Lichtsteuerung.app/Contents/Resources/`. Beide Selbsttests müssen grün sein. Windows: kein Gesang,
  der Reiter sagt „nur auf dem Mac“.
- **Updates:** gesperrt, solange Gesang läuft (die App wird als Ganzes getauscht, Gesang steckt darin).
- **X32-Routing:** Ein USB-Rückweg kommt nur über einen 8er-Block auf einen Kanal (Routing → Inputs 25–32 = Card 9–16).
  Der Hinweis „Kanal 17 = Card 9“ im ersten Entwurf war zu einfach und ist korrigiert.

