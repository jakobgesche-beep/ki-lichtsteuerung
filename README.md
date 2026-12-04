# Lichtsteuerung der Technik-AG

Unser eigenes Programm für das Bühnenlicht. Es reagiert live und ohne Internet auf die Musik, folgt der Band durch geprobte Songs, hat ein Pult im Stil großer Lichtpulte (10 Fader pro Seite) und einen Licht-Chat, der auf Zuruf Looks programmiert. Alles ist auf einer 3D-Bühne im Browser zu sehen.

Ohne Hardware läuft alles im **Simulator**. Die DMX-Ausgabe ist beim Start immer aus.

## App für Mac und Windows

Die fertige App gibt es auf der [Website](https://jakobgesche-beep.github.io/ki-lichtsteuerung/), für den Mac (Apple-Chip und Intel) und für Windows 10/11. Sie braucht kein Python und aktualisiert sich selbst (nur per Knopf, nie von allein). Die Show-Daten liegen getrennt vom Programm, ein Update fasst sie nicht an:

- Mac: `~/Library/Application Support/Lichtsteuerung`
- Windows: `%APPDATA%\Lichtsteuerung` (das Programm selbst liegt in `%LOCALAPPDATA%\Programs\Lichtsteuerung`)

**Enttec unter Windows:** Einstecken genügt meistens, Windows lädt den FTDI-Treiber selbst. Findet das Programm das Enttec nicht, den Treiber von [ftdichip.com](https://ftdichip.com/drivers/vcp-drivers/) installieren („setup executable“) und das Enttec neu einstecken. Zadig ist nicht mehr nötig (geht aber weiterhin).
**Enttec am Mac:** einstecken, fertig. Blockiert der eingebaute Apple-Treiber den direkten Weg, nimmt das Programm von selbst den seriellen Port.
Das Enttec **DMX USB Pro** wird erkannt und geht genauso.

**Von einem Rechner zum anderen:** Setup → Sicherung → „Show sichern“ schreibt eine Datei in den Downloads-Ordner. Auf dem anderen Rechner Setup → Sicherung → „Show laden“, Programm schließen und neu öffnen. Der Claude-Schlüssel und der Ton-Eingang bleiben auf jedem Rechner für sich.

## Aus dem Quellcode starten

Du brauchst Python 3.9 oder neuer und für den ersten Start einmal Internet. Hol dir den Projektordner, dann:

**Mac oder Linux:** Doppelklick auf `start.command` (oder im Terminal `./start.command`).

**Windows:** Doppelklick auf `start.bat`.

Beim ersten Mal dauert es ein paar Minuten, danach geht der Browser von selbst auf. Falls nicht: <http://localhost:8000> öffnen. Beenden mit `Strg+C` im Terminalfenster.

> Fehlt Python: auf dem Mac im Terminal `xcode-select --install`, unter Windows von [python.org](https://www.python.org/downloads/) installieren (Haken bei „Add to PATH“ setzen).

## Erste Schritte ohne Hardware

1. View **Live**: Profil wählen, zum Beispiel „Schulfest Abend“. Bei „Quelle“ das Testsignal wählen. Die PARs wechseln jetzt im Takt die Farbe.
2. Tasten ausprobieren: `B` Blackout, `W` Warmweiß, `P` Automatik-Pause, `S` Strobo aus, Leertaste oder `→` Go+, `←` Go−.
3. View **Pult**: eine Gruppe antippen, Farbe und Dimmer wählen, **Store** drücken und einen leeren Fader antippen. Fader hochschieben, fertig.

## Die Reiter

| View | Wofür |
|---|---|
| Show | **Live fahren:** Song-Start, Konzert-Check, **Generalprobe**, **Rückblick**, **Handy-Fernbedienung**, Bühne live, Look-Tasten 1–9, Farben, Halte-Tasten, Tap-Tempo |
| Pult | **Programmieren wie an einem großen Pult:** Pools, Encoder, Cue-Liste, Pult-Tasten, 10 Fader pro Seite, Licht-Chat |
| Live | **Zum Fahren der Show:** Cue-Liste des gewählten Faders (mit Zeit und Auslöser), großer GO-Block (Go−, Pause, GO+) mit **Takt-Punkten** (der große ist die Eins), Tempo, **Musik-Hinweis** (Drop kommt, Ansage, Applaus, Band hat aufgehört) und Schalter **„Go auf die Eins“ für alle Fader**; große Fader mit Seiten-Namen, Ton-Quelle, Profil; **Ablauf** (Jetzt, Notiz fürs Licht, Als Nächstes) und **Nachrichten an die Plätze** |
| Ablauf | **Der Abend für alle fünf Plätze** (ab 3.2): Punkte (Song, Rede, Ansage, Pause, Umbau) mit einer Notiz pro Platz, Fader-Seite fürs Licht, Mikro-Plan (Funk 1 = Max); Weiter/Zurück, Akkus, Nachrichten |
| Probe | Songs aufnehmen, Teile erkennen und **von Hand richtigstellen**, Lichtshow bauen, „Probe ansehen“ |
| Setup | Patch (mit Patchplan), Profile, Katalog, DMX-Test (mit **Ein Gerät testen**), **MIDI**, **Sicherung** |

### Pult (wie MA, nur kleiner)

- **Pools** oben links: Gruppen, Geräte, Sequenzen. Gelb heißt ausgewählt, Rot heißt: steht im Programmer.
- **Feature-Leiste:** Dimmer, Position (auf den Grundriss tippen oder benannte Positionen), Farbe (Farben oder mischen), Gobo, Strahl (Strobo, höchstens 3 Blitze pro Sekunde), Effekt (Kreis, Acht, Schwenk, Welle, Puls, Farbwechsel …).
- **Pult-Tasten:** erst die Taste, dann das Ziel antippen.
  - **Store** → Fader: Programmer als neuer Cue (leerer Fader bekommt eine neue Sequenz). Store → Sequenz im Pool geht auch.
  - **Update** → Fader: Programmer in den laufenden Cue einarbeiten.
  - **Assign** → Sequenz, Gruppe oder „Tempo-Fader“ → Fader.
  - **Delete** → Fader (wird frei), Sequenz im Pool oder Cue in der Liste.
  - **Label** → Fader: beschriften. **Edit** → Fader: Cue-Liste bearbeiten (Namen, Zeiten, Reihenfolge).
  - **Oops** nimmt den letzten Schritt zurück. **Clear**: erst Auswahl, dann Programmer leeren. **Highlight** und **Blind** wie gewohnt.
- **Seiten mit Namen:** Doppelklick auf „Seite 2“ (iPad: lange drücken) und zum Beispiel „Band“ eintippen. Mac, iPad und MIDI zeigen dieselbe Seite; am iPad lässt sich „Eigene“ Seite einstellen (iPad als Flügel neben dem Mac).
- **Fader:** 10 pro Seite, 4 Seiten. Ein Balken unter dem Cue zeigt, wie weit die Überblendung ist. Fader hoch startet die Sequenz, ganz runter schaltet sie aus. Go+, Go−, Flash (solange gedrückt), Aus. Fader-Arten: Sequenz, **Gruppen-Master** (Helligkeit einer Gruppe) und **Tempo** (alle Effekte langsamer oder schneller, Learn = im Takt tippen). Rechts der **Grand Master**.
- **Automatik-Fader** (ab 3.0, Fader „Auto“ neben den Seiten): Die Musik-Automatik ist ein eigener Fader und startet bei 0. Je höher, desto mehr Musik-Licht liegt unter allem anderen (Strobo nur ganz oben). Die KI-Regie arbeitet nur, wenn er über 0 steht. Der Schalter „Musik-Automatik“ fährt nur diesen Fader.
- **Go auf die Eins** (ab 3.0): GO etwas zu früh gedrückt → der Cue startet genau auf der nächsten Eins im Takt (höchstens einen Takt später, zweites GO = sofort). Pro Fader (Rechtsklick), pro Cue (♩ in der Cue-Liste) oder ab 3.1 für alle Fader (Schalter im GO-Block unter Live, iPad: Setup). Bei Ansage, Applaus, Stille oder wenn die Band aufgehört hat, wartet nichts.
- **Befehlszeile** (unten, immer da), deutsch oder englisch: `Group 2 At Full` · `Farbe Rot` · `Store Exec 5` · `Assign Sequence Intro At Exec 3` · `Exec 3 At 50` · `Go Exec 3` · `Off Exec 3` · `Delete Exec 3` · `Label Exec 3 Intro` · `Update` · `Page 2` · `Grandmaster At 80` · `Oops`.

### Claude: Licht-Chat, Lichtdesign und KI-Regie

Claude ist an drei Stellen dabei. Alle brauchen den Schlüssel aus der [Claude Console](https://console.anthropic.com) (API Keys), einmal unten im Licht-Chat eingetragen. Er liegt nur auf diesem Rechner (`lokal.json` im Datenordner) und kommt nie in eine Sicherung. In der Claude Console ein **Ausgabenlimit** setzen. Claude bekommt nie den Ton, nur Zahlen und Lichtdaten.

**1. Licht-Chat (im Pult, rechts): programmieren mit Sätzen.** Zum Beispiel:

- „Spots langsam blau kreisen, PARs warmweiß atmen, auf Fader 3“ (Look oder Ablauf)
- „Mach die Sequenz Intro röter und schneller“ (vorhandene Sequenz ändern)
- „Leg Intro auf Fader 5“ oder „Mach Fader 5 frei“
- „Profil fürs Weihnachtskonzert: warm, ruhig, bei Soli darf es kräftiger werden“
- „Bau die Show für Boböd, Refrain soll knallen“ (ganze Song-Show, siehe Punkt 2)

Jeder Vorschlag läuft erst nur in der **Vorschau** (Bühne zeigt „Vorschau Licht-Chat“), nichts geht live. Gespeichert, auf den Fader gelegt oder geladen wird erst mit **Übernehmen**, **Oops** nimmt es zurück. Oder wie am Pult weiterbauen: **„In den Programmer“** holt die Szene in den Programmer (live, außer Blind) und wählt ihre Geräte; mit den Drehreglern anpassen, dann **Store** und Fader-Taste. Ohne Schlüssel oder Internet versteht der Chat einfache Sätze selbst (Gruppen, Farben, Effekte, Stile, Tippfehler). Kosten: ein paar Cent pro Nachricht (`claude-opus-5-5`).

**2. Lichtdesign mit Claude (Probe, bei jedem Song „Lichtdesign mit Claude“).** Das Programm misst die Aufnahme Takt für Takt (Lautstärke, Bass, wie viel los ist, welcher frühere Takt genauso klingt, große Schläge, deine D-Marken). Claude erkennt daraus die Songteile – bekannte Songs auch mit seinem Wissen über den Song – und entwirft für jeden Teil einen Look: ruhige Teile ruhig, Refrain, Solo und Höhepunkt kräftig, Akzente auf den großen Schlägen. Titel und Wünsche kannst du dazuschreiben. Die Zeiten kommen immer aus den gemessenen Takten. **„Mit Aufnahme ansehen“** spielt die Aufnahme ab, das Licht läuft nur in der 3D-Ansicht; erst **Übernehmen** ersetzt die Show. Dauert etwa 30 Sekunden, kostet etwa 10 Cent. Live läuft die fertige Show ohne Internet.

**3. KI-Regie (Show-Seite, Knopf „KI-Regie“ über der Bühne).** Läuft kein Song mit Song-Start, hört Claude über die Messwerte mit und sagt alle paar Sekunden, was los ist (Strophe, Refrain, Solo, Ansage, Applaus …) und welcher Look passt. Die Engine wechselt im Takt. Unter der Bühne steht, was Claude gerade hört. Grenzen:

- Claude bleibt im Profil (Farben aus der Palette, ohne Bewegung kein bewegter Look). Strobo, Sperrzone und Override-Tasten bleiben, wie sie sind.
- Ist die Musik kräftig, wird das Licht nie schwächer, als die Automatik es fahren würde. Höchstens eine Stufe kräftiger als die Automatik. Die eigene Rede-Erkennung überstimmt Claude nie; ruhiger machen (Ansage, Applaus) darf er, wenn es nicht gerade kräftig ist.
- Kein Internet, keine Antwort, Limit erreicht: Die Automatik macht allein weiter. Eine Entscheidung gilt höchstens 20 Sekunden.
- Kosten: mit dem schnellen Modell (`claude-haiku-5-5`, denkt kurz nach, antwortet in 2 bis 6 Sekunden) etwa 35 Cent pro Stunde Musik; Limit 1 € pro Sitzung. In `lokal.json` ändern `"regie_modell"` das Modell (zum Beispiel `claude-sonnet-5-5`, etwa 3 € pro Stunde) und `"regie_limit_cent"` das Limit.

Getestet (Kunst-Konzert aus Song, Applaus, Ansage, Schlagzeug-Solo, Ballade, Song, echtes Claude): Applaus, Ansage, Ballade und die lauten Teile hat Haiku erkannt. Am Anfang der Ansage hielt er sie einmal für ein Solo; die Grenzen oben sorgen dafür, dass so etwas nicht schadet. Mit echter Band und echtem Publikum ist die Regie noch nicht ausprobiert.

### Probe und Song-Start

1. **Probe:** Name eingeben, „Aufnahme starten“, die Band spielt den Song einmal ganz (Ton-Quelle auf Live: Eingang vom X32). Taste **D** während der Aufnahme markiert Teilwechsel.
2. Das Programm erkennt Tempo, Takte und Teile und baut eine Sequenz mit einem Cue pro Teil.
3. **„Teile richtigstellen“:** jeden Teil anhören (▶ ab hier, das Licht läuft mit), umbenennen, Stärke ändern, Grenze um einen Takt verschieben, teilen, verbinden – oder mit einem Klick **deine D-Marken als Grenzen** nehmen. Danach „Show neu bauen“. Von Hand Richtiggestelltes bleibt.
4. **Show → Song-Start:** den Song antippen, wenn die Band anfängt. Etwas zu früh ist egal (die Uhr wartet auf die Band), etwas zu spät auch (sie holt auf). Fängt die Band sehr leise an: den Song **nochmal antippen** = jetzt geht es los.
5. Das Programm hört mit und vergleicht mit der Probe: Es folgt, wenn die Band schneller oder langsamer spielt, anders klingt oder das Publikum laut ist. Lässt die Band einen Teil aus oder wiederholt einen, springt es nach rund 2 Sekunden an die richtige Stelle. Fällt der Ton aus, läuft der Song im Tempo der Probe weiter. Hört die Band mitten im Song auf, wartet es.
6. Korrigieren geht immer: „Nächster Teil jetzt“ (Leertaste), „Teil zurück“ (←) oder auf einen Teil in der Zeitleiste klicken.

Song-Start und „Probe ansehen“ laufen auf einem eigenen Platz: Deine Fader im Pult bleiben, wie sie sind.

**Song-Erkennung (Show-Seite):** Das Programm hört auch zwischen den Songs zu und erkennt, welcher geprobte Song gerade gespielt wird, meistens nach 6 bis 10 Sekunden Musik. Dann springt das Licht an genau die Stelle, an der die Band ist.

- **Setlist:** „Reihenfolge ändern“ und mit den Pfeilen die Songs so ordnen, wie ihr sie spielt. Oben steht „Als Nächstes: …“.
- **Automatisch:** Der Song, der laut Setlist als Nächstes dran ist, startet von selbst, sobald er sicher erkannt ist. Spielt die Band einen anderen geprobten Song, erscheint nur ein großer Knopf „Klingt nach …, jetzt starten“ (ein falscher Song startet nie von selbst).
- **Vorschlagen:** Jeder erkannte Song erscheint nur als Knopf. **Aus:** nur von Hand.
- Von Hand starten (Song antippen) geht immer und ist sofort da.

**Akzente:** Die Probe findet die großen Schläge der Band (Crash-Becken, gemeinsame Schläge, Einsätze nach einer Pause). Dort blitzt das Licht kurz weiß auf, nicht in ruhigen Teilen. Auch die freie Musik-Automatik antwortet live auf große Schläge mit einem kurzen Aufleuchten. Ältere Proben bekommen die Schläge mit „Show neu bauen“.

### Show (live fahren)

- **Konzert-Check** (oben im Song-Start): grün = bereit, gelb = ansehen, rot = so geht es nicht. Er prüft Enttec und DMX, Ton-Signal, alle Songs, Profil und Strobo-Schild, Not-Tasten, Grand Master, Programmer, Ruhezustand und die heutige Sicherung.
- **Look-Tasten 1–9**, **Farben**, **Halten** (Weiß voll F, Strobo, Dunkel – nur solange gedrückt), **Tap** (T). Sie gehen immer, auch ganz ohne Musik-Erkennung. 0 = Look aus.
- Die großen Tasten oben (Blackout, Warmweiß, Pause, Strobo aus) gelten auf jeder Seite und haben immer Vorrang.
- **Applaus- und Pausenlicht** (Haken auf der Show-Seite): Ist ein Song zu Ende und das Publikum klatscht, wird die Bühne hell und warm. Hört das Klatschen auf, kommt ein ruhiges Pausenlicht, bis der nächste Song startet. Jede Look-Taste beendet es sofort.
- **Songs mitschneiden** (Haken auf der Show-Seite): Jeder Song, der mit Song-Start läuft, wird mitgeschnitten (bleibt auf dem Laptop). Wenn gerade kein Song läuft, ordnet das Programm den Mitschnitt der Probe zu. Danach erkennt es den Song noch sicherer. Weitere Aufnahmen gehen auch in der Probe („Weitere Aufnahme“, „Aus Datei“).

### Generalprobe, Rückblick, Handy (Show-Seite, oben)

- **Generalprobe:** spielt jeden Song der Setlist zweimal so durch, wie er live klingen könnte (etwas schneller, anderer Mix, Publikum; dann langsamer, mit Hall und lautem Publikum). Für jeden Song gibt es eine Ampel: Wurde er erkannt und wie schnell, kamen die Teilwechsel pünktlich? Dauert etwa 15 Sekunden pro Song-Minute, nicht während des Konzerts starten. Der Konzert-Check zeigt das Ergebnis.
- **Rückblick:** Logbuch des Abends: welcher Song wann lief und wie er gestartet wurde, wie sicher das Programm mitgehört hat, wo von Hand korrigiert wurde, Ton weg, DMX weg. Dazu Hinweise, was man in der Probe üben sollte.
- **Handy …:** Fernbedienung einschalten, QR-Code mit dem Handy scannen (oder Adresse und 6-stellige PIN eintippen). Das Handy kann Looks, Farben, Halte-Tasten, Tap, Blackout, Song-Teile und die Songs der Setlist. Patch und Einstellungen sind von dort nie erreichbar. Handy und Laptop müssen im selben WLAN sein. Nach jedem Start ist die Fernbedienung aus.

### MIDI (Setup → MIDI)

- **MIDI-Controller** (zum Beispiel Akai APC mini) am USB: Gerät wählen, dann pro Aufgabe „Lernen“ drücken und am Gerät den Regler bewegen oder die Taste drücken. Fertige Belegungen gibt es für APC mini, Korg nanoKONTROL2 und Behringer X-Touch Mini (ohne Gerät gebaut, darum einmal ausprobieren). Ein echter Fader übernimmt erst, wenn er am Wert der Software vorbeikommt.
- **Wie am Pult:** Aufgaben „Fader n wählen“, **Cue-Tasten** (Taste k = k-ter Cue des gewählten Faders), Go−, Pause, Aus, An/Aus, Store, Update, Clear, Oops. Fader-Aufgaben gelten für die offene Seite oder „fest“ für immer denselben Fader (beim Belegen anhaken).
- **Akai LPK25 als Pult** (fertige Belegung): schwarze Tasten = Fader 1–10 wählen, weiße = Cue 1–10, rechts Pause, Go−, Go+, Tap, Blackout. Eine fertige Belegung laden oder „Alles löschen“ merkt die Belegung von vorher: **„Belegung von vorher zurückholen“**.
- **Rückmeldung** (Lämpchen, Motorfader): Tasten leuchten, solange ihr Fader läuft, der Look an ist, der Fader gewählt oder der Cue dran ist; Motorfader fahren beim Seitenwechsel mit. Fertig für Behringer X-Touch Mini und Compact (Standard-Modus) und APC mini. Ohne Gerät gebaut: beim ersten Mal ausprobieren.
- **MIDI-Clock:** Schickt die Band einen Click über MIDI, laufen alle Effekte genau in diesem Tempo. Tap geht trotzdem vor.

### Ein Gerät testen (Setup → DMX-Test)

Für den ersten Test mit einem neuen Gerät: Startadresse und Kanal-Anzahl (aus der Anleitung) eingeben, „Test starten“. Nur dieses Gerät bekommt Werte, alle anderen Kanäle bleiben auf 0. Pro Kanal eintragen, was er macht (Pan, Tilt, Dimmer, Rot …), dann helfen die Knöpfe Licht an, Rot, Grün, Blau, Mitte, Bewegen. „Speichern und patchen“ legt das Gerät als eigenen Typ an und patcht es auf die nächste freie Adresse. Reagiert gar nichts: am Gerät die Adresse („A001“) und den DMX-Betrieb prüfen, Kabel/Adapter (5-polig auf 3-polig) prüfen, oder oben die andere **Enttec-Art** (Open DMX oder DMX USB Pro) wählen.

## Ablauf vor jeder Veranstaltung

1. Laptop ans **Netzteil**, Deckel offen lassen (das Programm verhindert den Ruhezustand, solange es läuft).
2. Laptop per USB mit X32 und Enttec verbinden. Programm starten, Profil laden, auf **Live** den X32-Eingang als Quelle wählen (wird gemerkt).
3. **Show → Konzert-Check** öffnen, bis alles grün ist (DMX einschalten geht dort mit einem Knopf). Nach der letzten Probe einmal die **Generalprobe** laufen lassen.
4. **Setup → DMX-Test**: jedes Licht kurz einzeln an. Override-Tasten einmal ausprobieren.
   **Setup → Positionen → „Alle zur Mitte zeigen“**: Treffen sich die Strahlen der Moving Heads in der Mitte? Wenn nicht: „Um 180° drehen“ (zeigt nach außen), „Um 90° drehen“ (seitlich daneben) oder „Links/rechts tauschen“. So können die Köpfe hängen, wie es bequem ist.
5. **Setup → Sicherung → Show sichern** auf einen USB-Stick. Dann geht es los.
6. Mit mehreren Leuten (ab 3.2): Reiter **Ablauf** füllen (geht schon zuhause), die Handys der Plätze koppeln
   (siehe [Fünf Plätze](#fünf-plätze-ab-320)). Der Konzert-Check zeigt, welcher Platz noch nicht verbunden ist.
7. Mit Netzwerkkabel am X32 (ab 3.3): Setup → X32 grün? Funkmikros mit Aufgabe „Funk“? Dann sieht der Funk-Platz die Mikros.

## Wie das Programm aufgebaut ist

Der beste Einstieg ist [show.py](lichtsteuerung/show.py). Dort steht, wie ein DMX-Bild entsteht, 40-mal pro Sekunde:

```
Automatik (Engine) → Fader und Song → Programmer → Gruppen-Master → Halten → Grand Master → Profil-Grenzen → Override-Tasten → DMX-Zahlen → Prüfung → Ausgabe
```

| Datei | Aufgabe |
|---|---|
| `katalog.py`, `patch.py`, `buehne.py` | Geräte, Adressen, Bühne |
| `render.py` | Eigenschaften („Rot, 80 %“) werden DMX-Zahlen. Nur hier kommen Kanäle vor |
| `pruefung.py`, `sicherheit.py`, `sperrzone.py` | Jeder Wert wird geprüft |
| `pantilt.py` | Rechnung für die Moving Heads |
| `audio/`, `engine.py` | Musik analysieren, Regeln fürs Licht; `audio/folgen.py` folgt der Band durch einen Song |
| `pult.py` | Programmer, Effekte, Sequenzen, Fader (Seiten, Arten, Flash, Oops) |
| `befehle.py` | die Befehlszeile |
| `licht_chat.py` | Licht-Chat (Claude und einfache Sätze ohne Internet) |
| `ki.py`, `ki_show.py`, `regie.py` | Claude: Schlüssel und Kosten, Lichtdesign aus der Probe, KI-Regie live |
| `probe.py`, `songspieler.py` | Probe, Teile richtigstellen, Song-Start |
| `sicherung.py`, `konzertcheck.py`, `wachhalten.py` | Show sichern und laden, Konzert-Check, kein Ruhezustand |
| `szenen.py`, `profile.py`, `overrides.py`, `vorschau.py` | Werte auflösen, Profile, feste Tasten, Entwürfe |
| `dmx_ausgabe.py`, `simulator.py` | Enttec (drei Wege, wiederverbinden) und 3D-Vorschau |
| `server.py`, `web/` | Oberfläche im Browser |

Die Show-Daten liegen als JSON-Dateien im Projekt: `fixtures.json` (Patch), `stage.json` (Bühne), `positions.json`, `x32.json`, `sicherheit.json`, `catalog/`, `profile/`, `cues/`. Was geschätzt ist, trägt den Vermerk `platzhalter` oder `_hinweis`. Wer eine Datei von Hand ändert, beendet vorher das Programm.

## Tests

```sh
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

Die Tests laufen ohne Hardware und ohne Internet.

## Katalog aktualisieren

```sh
.venv/bin/python -m lichtsteuerung.importe.ofl
```

Das braucht Internet und läuft nie während einer Show.

## iPad-Pult (ab 2.5.0)

Das iPad wird zum Pult wie ein grandMA3 Command Wing: 10 Executoren pro Seite mit Fader und Tasten, GO+/GO−,
Grand Master, Not-Tasten, Programmieren mit Kugel-Feld und Effekt-Editor, Show-Tasten, KI-Chat. Das MacBook rechnet
weiter alles (Licht, DMX, Musik); das iPad ist nur der Bildschirm. Fällt es aus, läuft das Licht weiter.

1. MacBook und iPad ins selbe WLAN (am besten der Router der Technik-AG).
2. Am MacBook: **Setup → iPad → „iPad koppeln“**. QR-Code mit der Kamera des iPads scannen (oder die Adresse in Safari
   öffnen). Die PIN gilt 5 Minuten für genau ein iPad.
3. **Erst** in Safari: Teilen → **„Zum Home-Bildschirm“**, dann das Symbol „Lichtpult“ öffnen und **dort** die PIN eingeben.
   (Safari und das Symbol merken sich die Kopplung getrennt; wer in Safari koppelt, muss im Symbol noch einmal.)
4. iPad-Einstellungen: Automatische Sperre **Nie**, Multitasking & Gesten: **Gesten aus**, am Abend **Geführter Zugriff**.

Das iPad bleibt gekoppelt (auch nach einem Neustart). Ist ein Gerät gekoppelt, startet der Netz-Server mit dem Programm
(Port 8765, Adresse `http://<Mac-Name>.local:8765/pult/`). Patch, Profile bearbeiten, Ton-Eingang, Claude-Schlüssel und
Sicherung gehen nur am MacBook. Die Verbindung ist nicht verschlüsselt: nur im eigenen WLAN benutzen.

**Am iPad fahren (ab 3.0.1):**
- Mac, iPad und MIDI zeigen **dieselbe Fader-Seite**. Wer das iPad als zweiten Flügel neben dem Mac will (z. B. Seite 2
  für die Spots), tippt neben den Seiten-Knöpfen auf „Mit Mac“ → „Eigene“.
- Seiten-Namen: auf „Seite 2“ lange drücken und einen Namen eingeben (gilt auch am Mac).
- **Setup → Fader:** „Relativ“ (wie bisher) oder **„Absolut“**: der Fader springt nicht, er muss den echten Wert erst
  „fangen“ (gelber Strich = dein Finger, die Kappe ist gestrichelt, bis sie gefangen ist). Daneben steht der Wert in %.
- Neben GO− und AUS gibt es **PAUSE** für den gewählten Fader (hält die Überblendung an, nochmal = weiter).

Die **Handy-Fernbedienung** (Show-Seite, nur Show-Tasten) gibt es weiterhin. `./start.command --netz` macht dagegen die
ganze Mac-Oberfläche ohne Passwort im Netz erreichbar: nur zum Entwickeln.

## Fünf Plätze (ab 3.2.0)

Damit beim Konzert jeder eine Aufgabe hat: **Licht** (MacBook + iPad, macht auch die Spots), **Ton FOH**, **Monitor**,
**Gesang** (Effekte pro Song) und **Funk + Ablauf** (Funkmikros, sagt an, was als Nächstes kommt).

1. **Reiter Ablauf** am MacBook: die Punkte des Abends anlegen („Songs aus der Setlist“ holt die geprobten Songs). Pro Punkt eine
   Notiz für jeden Platz (zum Beispiel Ton: „Rednerpult auf“, Gesang: „Szene Hall groß“), fürs Licht die Fader-Seite,
   und welches Funkmikro wer hat („Funk 1 = Max, Funk 2 = Lea“).
2. **Setup → iPad → „Ton FOH koppeln“** (oder Monitor, Gesang, Funk + Ablauf): Das Handy scannt den QR-Code, gibt
   einen Namen ein, fertig. Der Platz wird am MacBook festgelegt, nicht am Handy.
3. Auf dem Handy erscheint die Seite **„Show-Platz“**: groß, was jetzt dran ist, die **eigene Notiz**, was als
   Nächstes kommt und der ganze Ablauf. Oben „📣 Nachricht“: fertige Knöpfe (Achtung, Los, Mikro tauschen, Problem Ton …)
   oder kurzer Text an einen Platz oder alle. Beim Empfänger blinkt es gelb, bis er **OK** drückt; der Absender sieht ✓.

- **Funk + Ablauf** drückt **„Weiter“** (Doppeltipp zählt nur einmal), sieht „Vorbereiten: Funk 1: Frau K. → Max“ und
  hakt Akkus ab („gewechselt 19:20“). Ist am MacBook „Licht folgt der Seite“ an, blättert das Licht mit.
- **Gesang** schaltet pro Linie **Hall, Echo und Tonhöhe** und stellt ihren Anteil ein, darunter Effekte aus, Clean
  und Stumm (Stumm fragt nach). Steht der Name einer Gesang-Szene in der Gesang-Notiz des Punkts (oder heißt sie wie der
  Song), steht oben **„Jetzt (Boböd): Hall groß [Laden]“**. Das geht auch im Show-Modus des Gesang-Programms;
  Eingang, Gerät und Puffer bleiben am Mac. Dafür muss „Handy-Zugriff“ im Gesang-Programm nicht an sein.
- **Ton FOH und Monitor** lesen Ablauf und Notizen und bekommen den Musik-Hinweis („Ansage“, „Applaus“).
- Das Licht kann von den Handys niemand anfassen; das prüft das MacBook bei jedem Befehl.
- Am MacBook bei den Nachrichten: **grüner Punkt** = an diesem Platz ist ein Gerät verbunden, grau = niemand sieht es.
- Tipp: „Bildschirm bleibt an“ unten auf der Seite (geht in Safari ab iOS 16.4) – sonst geht das Handy aus.

## X32 übers Netzwerk mitlesen (ab 3.3.0)

Zusätzlich zum USB-Ton kann die Lichtsteuerung am X32 **mitlesen**: Kanalnamen, an/stumm, Fader und Pegel. Sie ändert
am Mischpult **nie** etwas (sie schickt nur Fragen, Port 10023).

1. Netzwerkkabel hinten am X32 („Remote“/Ethernet) zum selben Router wie das MacBook.
2. **Setup → X32**: die IP-Adresse eintragen (steht am X32 unter Setup → Network) oder **„X32 im Netz suchen“**.
   Grüner Punkt = verbunden. Darunter stehen alle 32 Kanäle mit Namen, Fader und Pegel.
3. Pro Kanal eine **Aufgabe** wählen:
   - **Funk:** Der Platz „Funk + Ablauf“ sieht auf dem Handy jedes Funkmikro mit OFFEN/STUMM/Fader unten, Signal-Punkt,
     Pegel und wer es laut Ablauf gerade hat („Funk 1 · Frau K., danach: Max“).
   - **Rednerpult:** Ist der Kanal an und der Fader über −30 dB, steht beim Licht oben **„Rednerpult offen“**. Nur ein
     Hinweis, das Licht macht weiter der Mensch.
   - **Band:** nur zum Ansehen.
4. Der **Konzert-Check** hat dann einen Punkt „X32“.

Beim ersten Mal fragt macOS nach **„Lokales Netzwerk“**: erlauben. Sagt Setup → X32 trotzdem, dass macOS sperrt:
Systemeinstellungen → Datenschutz & Sicherheit → Lokales Netzwerk → „Lichtsteuerung“ einschalten und die App neu
starten. Ohne Netzwerkkabel läuft alles andere wie vorher. Zum Ausprobieren ohne Pult:
`python -m werkzeuge.x32_attrappe --port 18023` und `python -m werkzeuge.testserver --x32-port 18023`, als IP 127.0.0.1.

## Bewegungen wie an der grandMA (ab 3.4.0)

Moving Heads können jetzt **über das Publikum schweifen**, nicht nur auf den Bühnenboden zeigen. Pult → Effekt:

- **Wo:** *Bühnenboden* (wie bisher), *über das Publikum* (die Strahlen fliegen knapp über die Köpfe an die hintere
  Wand) oder *hoch in den Raum* (an die Decke). *Automatisch*: Kreis, Acht, Schwenk, Nicken bleiben auf der Bühne,
  Publikum, Ballyhoo, Fächer und Kreuzen gehen über die Köpfe.
- **Fächer:** wie weit die Köpfe über die Breite verteilt sind. Jeder Kopf hat seinen eigenen Weg (wie Phase und
  Spread an der grandMA). Zusammen mit **Versatz** laufen die Köpfe nacheinander.
- **Neue Bewegungen:** *Ballyhoo* (wild durch den Raum), *Fächer auf und zu*, *Kreuzen* (Schere: die Strahlen kreuzen
  sich in der Mitte).
- **Chat:** z. B. „Spots blau, schweifen über das Publikum“, „Party durchs Publikum“, „Strahlen an die Decke“,
  „Spots rot kreuzen“ (geht auch ohne Claude-Schlüssel).

Die **Sperrzone Publikum** bleibt: Die Höhe über den Köpfen wird für jeden Kopf aus seinem Ort, dem Abstrahlwinkel und
Setup → Bühne (Publikum, Kopfhöhe, Sicherheitsabstand) berechnet, sodass kein Lichtkegel in Kopfhöhe kommt. Damit man
die Strahlen in der Luft sieht, braucht es **Nebel (Hazer)**.

## Ton vom X32 (ab 2.5.1)

Am besten hört die Musik-Erkennung den Ton direkt vom X32 über USB (sauberer als ein Mikrofon im Saal).

1. X32 per USB-Kabel mit dem MacBook verbinden. Auf **Live** als Quelle **Eingang: X-USB** wählen.
2. **„Kanäle vom X32 …“** öffnet den Kanal-Finder: alle USB-Kanäle mit Pegel. Die Band kurz spielen lassen und jedem
   wichtigen Kanal seine Rolle geben:
   - **Summe (Main L/R):** was die Musik-Erkennung hört. Am X32 z. B. Routing → Out 15/16 = Main L/R und
     Card Out 9–16 = „Out 9–16“, dann liegt die Summe auf USB 15 und 16.
   - **Bassdrum, Snare:** machen das Schlagzeug-Solo sicher (dann knallt das Licht).
   - **Gesang, Rednerpult:** machen Rede sicher (Mikro an, Band still = Ansage, ruhiges Licht).
   - **Band (weitere):** z. B. Bass oder Keys; spielen sie, ist es keine Rede.
3. **Vorlauf:** leer lassen (automatisch 60 ms bei X32-USB). Nur ändern, wenn das Licht sichtbar zu spät oder zu früh kommt.

Die Einzelkanäle kommen vor dem Fader. Jede Rolle misst ihren eigenen Grundpegel, feste Pegel muss niemand einstellen.
Fehlt eine Rolle, arbeitet die Erkennung wie vorher nur mit der Summe. Die Wahl wird gemerkt.

**Soundcheck nicht vergessen (ab 2.5.2):** Nach einer Minute Musik merkt sich das Programm, wie laut die Band an
den lauten Stellen ist. Dann weiß es schon beim ersten Song des Abends, was leise und was laut ist. Also beim
Soundcheck die Band über den gewählten Ton-Eingang mindestens eine Minute laut spielen lassen.

## Gesang: eigener Kanal-Prozessor fürs X32 (ab 2.5.5, nur Mac)

**Gesang** ist ein eigenes kleines Programm. Es holt bis zu 4 Kanäle vom X32 über USB, bearbeitet sie und schickt sie
über USB zurück ins Pult. Pro Kanal gibt es Low-Cut, 6 EQ-Bänder, High-Cut, Kompressor, De-Esser, Tonhöhen-Korrektur
und einen Limiter. Dazu kommen fertige Einstellungen für Gesang und Instrumente. Gesang kommt mit der Lichtsteuerung
(Download und Updates), läuft aber getrennt: Stürzt die Lichtsteuerung ab, läuft Gesang weiter, und umgekehrt.

**Öffnen:** Lichtsteuerung → Reiter **Gesang** → „Gesang-Programm öffnen“. Gesang hat ein eigenes Fenster.
Beim ersten Start fragt macOS nach dem Mikrofon, das ist der Zugriff auf die USB-Kanäle: erlauben. Sagt macOS,
Gesang lasse sich nicht öffnen: Systemeinstellungen → Datenschutz & Sicherheit → „Trotzdem öffnen“.

**Am X32 einrichten** (Beispiel: Kanal 1 ist der Lead-Gesang):
1. Routing → Card Out 1–8 = „Local 1–8“. Die Mikros 1–8 gehen dann auf USB 1–8 zum Mac.
2. Routing → Inputs 25–32 = „Card 9–16“. Was Gesang auf USB 9 zurückschickt, kommt auf Kanal 25 an (USB 10 auf 26 …).
3. Kanal 25 ist jetzt der bearbeitete Gesang: Fader hoch, EQ und Kompressor am X32 dort neutral lassen.
   Den Original-Kanal 1 stumm direkt daneben legen (gleiche Fader-Ebene). Das ist der **Clean-Kanal** für den Notfall.
4. Im Gesang-Fenster → Setup → Kanäle: Linie 1 an, Eingang USB 1, Rückweg USB 9, „Clean am Pult“ = „Kanal 1“.
   In der Übersicht ein Preset wählen, zum Beispiel „Lead-Gesang Frau“.

**Wenn etwas schiefgeht:**
- Rechnet ein Teil Unsinn (zum Beispiel der Kompressor), lässt Gesang nur diesen Teil weg (gelbe Meldung mit Grund).
  „Erneut versuchen“ schaltet ihn wieder ein.
- Kommt auf einem Kanal vom X32 gar nichts an (ganz still), steht dort „Am X32 Routing → Card Out prüfen“.
  Übersteuert ein Eingang schon am X32, steht dort „Gain zurückdrehen“.
- Fehlt die Mikrofon-Erlaubnis, zeigt Gesang ein rotes Banner mit dem Weg in die Systemeinstellungen.
- Geht eine ganze Linie kaputt, läuft sie **CLEAN** weiter: unbearbeitet, nur mit Schutz-Limiter (rote Meldung).
- Antwortet Gesang nicht mehr oder fehlt das X32, zeigen das Gesang-Fenster und die Lichtsteuerung (Mac und iPad)
  ein großes rotes Banner. Dann am Pult die Rückweg-Kanäle stumm und die Clean-Kanäle an.
- Stürzt der Ton-Teil von Gesang ab, startet er von selbst neu (etwa eine halbe Sekunde ohne Ton).

**Am Handy oder iPad einstellen:** Im Gesang-Fenster → Setup → „Handy koppeln“, den QR-Code mit der Kamera scannen
(gleiches WLAN). Dann geht zum Beispiel der EQ mit dem Finger. Die Lichtsteuerung zeigt Gesang nur an: oben die
Ampel „Gesang ✓“, am Mac der Reiter Gesang, am iPad die Ampel antippen. Einstellen geht nur im Gesang-Programm.

**Zuhause ausprobieren:** Eine Aufnahme (zum Beispiel ein Sprachmemo) ins Gesang-Fenster ziehen und vorher/nachher
anhören.

**Vor dem Konzert:** Gesang-Fenster → Setup → „Check vor dem Konzert“. Dort steht mit Häkchen, ob das Gerät läuft,
die Erlaubnis da ist, auf jeder Linie Ton ankommt und der Clean-Kanal eingetragen ist. Der Konzert-Check der
Lichtsteuerung zeigt dieselben Probleme.

**Gut zu wissen:**
- **Verzögerung:** Gesang selbst 4,2 ms bei Puffer 64 (gemessen mit einem virtuellen 16-Kanal-Gerät), dazu der Weg
  über USB zum X32 und zurück – zusammen etwa wie 2 m weiter weg von der Box. Mit Tonhöhen-Korrektur kommen bis zu
  20 ms dazu.
- **Was den Ton kurz unterbricht:** Eingang, Rückweg, Gerät oder Puffer ändern (alle Gesang-Kanäle einen Moment
  still). Kanal an/aus, Stumm, Clean, Effekte aus, EQ und Presets unterbrechen nichts und knacken nicht.
- **Updates:** Solange Gesang läuft, installiert die Lichtsteuerung kein Update. Gesang wird mit aktualisiert.
  Nach einem Update fragt macOS vielleicht noch einmal nach dem Mikrofon.
- **Windows:** Gesang gibt es nur auf dem Mac.
- **Aus dem Quellcode:** `gesang/bauen.sh` baut `gesang/build/Gesang.app` (braucht nur die Command Line Tools).

## Neue Version veröffentlichen

1. In `lichtsteuerung/version.py` die Nummer erhöhen, zum Beispiel auf `1.1.0`, und committen.
2. `git tag v1.1.0` und `git push origin main v1.1.0`.

GitHub testet und baut dann alles selbst (Mac auf macOS, Windows auf einem Windows-Rechner samt stiller Installation und Selbsttest) und legt das Release an. Jede installierte App findet es beim nächsten Start. Nur ausprobieren, ohne Release: den Stand auf den Zweig `win-probe` (nur Windows) oder `mac-probe` (Mac mit Gesang und Windows) pushen. Die Website im Ordner `site/` geht bei jedem Push auf `main` von selbst online.

## Website auf Cloudflare

Die `wrangler.toml` liegt bereit. Einmal im Cloudflare-Konto unter Workers & Pages → Create → Import a repository das Repo `ki-lichtsteuerung` wählen. Danach baut Cloudflare bei jedem Push von selbst.

## Quellen und Lizenzen

- Gerätedaten: [Open Fixture Library](https://github.com/OpenLightingProject/open-fixture-library) (MIT) und [QLC+](https://github.com/mcallegari/qlcplus) (Apache-2.0). Die Lizenztexte liegen in `catalog/`.
- 3D: [three.js](https://threejs.org) (MIT), liegt in `web/vendor/`, damit alles offline läuft.
- Beat-Erkennung: Seit 2.3.0 nimmt das Programm den eigenen Takt-Folger (genauer gemessen als aubio). [aubio](https://aubio.org) (GPL) ist nicht mehr nötig; wer vergleichen will, installiert es selbst in die `.venv`. Die fertige App enthält es nicht.

Annahmen und offene Punkte stehen in [ANNAHMEN.md](ANNAHMEN.md), die vollständige Vorgabe in [CLAUDE.md](CLAUDE.md).
