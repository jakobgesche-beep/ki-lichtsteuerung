// Der Ton-Motor: ein Gerät (X32 „X-USB“), bis zu 4 Kanäle rein, je eine Kette, 4 Rückwege raus.
//
// Apples AUHAL im Vollduplex auf demselben Gerät: Im Ausgabe-Rückruf wird der Eingang abgeholt, bearbeitet und
// sofort ausgegeben. Kein Zwischenpuffer, also wenig Verzögerung (2 × Puffer + Kette).
// Ton-Thread: keine Speicher-Anforderung, keine wartende Sperre, keine Ausgaben.
// Steuer-Thread (eine serielle Warteschlange): Einstellungen, Web-Server, Wachhund.
import AudioToolbox
import AVFoundation
import CoreAudio
import Foundation

final class Motor {
    /// Steuer-Faden: Web-Server, Wachhund, Einstellungen. Hoher Vorrang, damit Wächter und Lichtsteuerung auch dann
    /// rechtzeitig Antwort bekommen, wenn der Mac viel zu tun hat (sonst „Gesang weg!“, obwohl der Ton läuft).
    let warteschlange = DispatchQueue(label: "gesang.steuerung", qos: .userInteractive)
    /// Einstellungen auf die Festplatte schreiben – nie im Steuer-Faden: Arbeitet die Festplatte schwer (Aufnahme,
    /// Time Machine), dauerte ein Schreiben gemessen bis 3 s, und so lange bekamen Wächter und Lichtsteuerung keine Antwort.
    let speicherSchlange = DispatchQueue(label: "gesang.speichern", qos: .utility)
    var speichernGeplant = false
    var unit: AudioUnit?
    var geraet: Geraet?
    var rate = 48000.0
    var linien: [LinienKette] = []
    let maxProben = 4096
    let puffer: [UnsafeMutablePointer<Float>]
    let eingabe: UnsafeMutableAudioBufferListPointer
    /// Hat Linie i ihren festen Platz im Ton-Weg (Kanal-Zuordnung beim Start)? Eingeschaltete immer, ausgeschaltete,
    /// wenn ihr Rückweg frei ist. Dann geht An/Aus ohne Neustart (ein Neustart macht alle Rückwege ~0,7 s still).
    /// Wird nur geschrieben, solange kein Ton-Faden läuft; der Ton-Faden liest es nur.
    var geplant = [Bool](repeating: false, count: LINIEN)

    // Einstellungen: gehören dem Steuer-Thread; an den Ton-Thread per Übergabe-Fach
    var e = Einstellungen()
    var sperre = os_unfair_lock()
    var wartend: Einstellungen?
    var nochmal: UnsafeMutablePointer<Bool>            // „Erneut versuchen“ pro Linie
    // Rückweg-Testton (Setup): 2 s 1 kHz −30 dBFS statt Gesang auf dem Rückweg einer Linie. Feste Zeiger statt Swift-
    // Listen: Der Steuer-Faden liest mit, und eine Liste würde beim Schreiben im Ton-Faden kopiert (= Speicher anfordern).
    var tonWartend: UnsafeMutablePointer<Int>          // Steuer-Faden legt hier unter `sperre` die Länge ab
    var tonRest: UnsafeMutablePointer<Int>             // gehört dem Ton-Faden (Steuer-Faden liest nur)
    var tonLaenge: UnsafeMutablePointer<Int>
    var tonPhase: UnsafeMutablePointer<Double>
    var uebergeben: [Einstellungen] = []               // die letzten Fassungen leben hier weiter (kein Freigeben im Ton-Thread)

    // Zustand und Zahlen
    var zustand = "startet"                             // startet, laeuft, geraet_fehlt, fehler, ohne_geraet, beendet
    var meldung = ""
    var rueckrufe: UInt64 = 0
    var rueckrufeVorher: UInt64 = 0
    var stillSeit = 0.0
    var knapp: UInt64 = 0
    // Ton-Aussetzer, wie Core Audio sie meldet (kAudioDeviceProcessorOverload: ein Ton-Block kam zu spät). Nur gezählt
    // und angezeigt – damit man am Pult eine Zahl hat statt nur Hinhören. Läuft in der Steuer-Warteschlange.
    var aussetzer = 0
    var aussetzerZeiten: [Date] = []
    var aussetzerGemeldet = 0
    var aussetzerMeldungZeit = Date.distantPast
    var aussetzerHorcher: AudioObjectPropertyListenerBlock?
    var aussetzerGeraet = AudioDeviceID(0)
    var knappVorher: UInt64 = 0
    var lesefehler: UInt64 = 0
    var rechenzeitMax = 0.0
    var anlauf = 0                                      // so viele Blöcke nach einem Start zählen nicht (kalter Anfang)
    var lesefehlerVorher: UInt64 = 0
    var lesefehlerSeit = 0.0
    var letzterLesefehler: OSStatus = 0
    var mikrofon = "unbekannt"                          // Erlaubnis für den Ton-Eingang: erlaubt, verweigert, offen
    var mikrofonTakt = 0
    var tick = 0.0
    var neustarts = 0
    var tonStarts = 0                                   // wie oft der Ton-Weg gestartet wurde (auch wegen Einstellungen)
    var geraetWarDa = false                             // lief der Ton seit dem Start schon einmal? (sonst: X32 nie angesteckt)
    var warnungen: [String] = []
    var ohneGeraet = false
    var simulieren = false                              // nur für Tests: Gerät ohne Hardware (Simulation.swift)
    var sim: Simulation?
    var wachhund: DispatchSourceTimer?
    let startZeit = Date()
    /// So oft hat der Wächter den Motor schon neu gestartet (kommt beim Start mit)
    let waechterNeustarts = Int(ProcessInfo.processInfo.environment["GESANG_NEUSTARTS"] ?? "") ?? 0
    /// Sicherheitsmodus: Der Wächter hat den Motor 3× in einer Minute abstürzen sehen. Dann laufen alle Linien CLEAN
    /// (unbearbeitet), bis jemand „Normal weiterarbeiten“ drückt. Die Einstellungen bleiben unverändert gespeichert.
    var sicher = ProcessInfo.processInfo.environment["GESANG_SICHER"] == "1"
    // Für das Protokoll: was zuletzt gemeldet wurde (nur Änderungen kommen hinein)
    var protokollZustand = ""
    var protokollMikrofon = ""
    var protokollFehler = [Int](repeating: 0, count: LINIEN)
    var protokollClean = [Bool](repeating: false, count: LINIEN)

    /// Die Fassung der Einstellungen, mit der der Ton wirklich rechnet (im Sicherheitsmodus alles CLEAN).
    func tonFassung(_ x: Einstellungen) -> Einstellungen {
        guard sicher else { return x }
        var y = x
        for i in 0..<LINIEN { y.linien[i].clean = true }
        return y
    }

    init() {
        puffer = (0..<LINIEN).map { _ in
            let p = UnsafeMutablePointer<Float>.allocate(capacity: 4096); p.initialize(repeating: 0, count: 4096); return p
        }
        eingabe = AudioBufferList.allocate(maximumBuffers: LINIEN)
        nochmal = .allocate(capacity: LINIEN); nochmal.initialize(repeating: false, count: LINIEN)
        tonWartend = .allocate(capacity: LINIEN); tonWartend.initialize(repeating: 0, count: LINIEN)
        tonRest = .allocate(capacity: LINIEN); tonRest.initialize(repeating: 0, count: LINIEN)
        tonLaenge = .allocate(capacity: LINIEN); tonLaenge.initialize(repeating: 0, count: LINIEN)
        tonPhase = .allocate(capacity: LINIEN); tonPhase.initialize(repeating: 0, count: LINIEN)
        var info = mach_timebase_info_data_t()
        mach_timebase_info(&info)
        tick = Double(info.numer) / Double(info.denom) * 1e-9
    }

    enum Fehler: Error, CustomStringConvertible {
        case geraetFehlt(String), coreAudio(String, OSStatus)
        var description: String {
            switch self {
            case .geraetFehlt(let n): return "Ton-Gerät „\(n)“ nicht gefunden (USB-Kabel vom X32 eingesteckt?)"
            case .coreAudio(let t, let s): return "\(t) (Core Audio \(s))"
            }
        }
    }

    // MARK: Start und Stopp (Steuer-Thread)

    /// Startet mit den gespeicherten Einstellungen und hält den Wachhund am Laufen.
    func loslegen(ohneGeraet: Bool = false, simulieren: Bool = false) {
        self.ohneGeraet = ohneGeraet
        self.simulieren = simulieren
        e = Einstellungen.laden(einstellungenOrt())
        // Die 4 Ketten gibt es immer – auch wenn das X32 (noch) fehlt. Sonst stürzte jede Einstellung ohne X32 ab
        // (gefunden 29.11. beim Nutzer zuhause: 25 Abstürze, keine Einstellung wurde gespeichert).
        linienAnlegen(rate: 48000)
        protokollieren("Start v\(GESANG_VERSION)" + (waechterNeustarts > 0 ? " (Neustart Nr. \(waechterNeustarts) seit dem Öffnen)" : "")
                       + (sicher ? " im SICHERHEITSMODUS (alle Kanäle CLEAN)" : "") + (ohneGeraet ? " ohne Gerät" : "")
                       + (simulieren ? " mit Simulation" : ""))
        if sicher { warnen("Sicherheitsmodus: Der Ton-Motor ist mehrmals abgestürzt. Alle Kanäle laufen unbearbeitet (CLEAN).") }
        if waechterNeustarts > 0 { warnen("Ton-Motor wurde neu gestartet (\(waechterNeustarts). Mal seit dem Öffnen)") }
        warteschlange.async {
            self.versuchen()
            let t = DispatchSource.makeTimerSource(queue: self.warteschlange)
            t.schedule(deadline: .now() + 0.5, repeating: 0.5)
            t.setEventHandler { self.wachen() }
            t.resume()
            self.wachhund = t
        }
    }

    func versuchen() {
        if zustand == "beendet" { return }
        if ohneGeraet {
            zustand = "ohne_geraet"; meldung = "Ohne Ton-Gerät (Test)"
            linienAnlegen(rate: 48000)
            return
        }
        if simulieren {
            stoppen()
            let g = Geraet(id: 0, name: "Simulation", eingaenge: 32, ausgaenge: 32, rate: 48000)
            geraet = g
            rate = g.rate
            linienAnlegen(rate: rate)
            _ = planen(g)
            anlauf = Int(0.5 * rate) / max(1, e.puffer); rechenzeitMax = 0
            let s = Simulation(motor: self, puffer: e.puffer, rate: rate)
            sim = s
            s.starten()
            tonStarts += 1
            zustand = "laeuft"; meldung = ""; geraetWarDa = true
            stillSeit = 0
            rueckrufeVorher = rueckrufe
            lesefehlerVorher = lesefehler
            return
        }
        do {
            try starten()
            tonStarts += 1
            zustand = "laeuft"; meldung = ""; geraetWarDa = true
            stillSeit = 0
            rueckrufeVorher = rueckrufe
            lesefehlerVorher = lesefehler
            lesefehlerSeit = 0
        } catch Fehler.geraetFehlt(let n) {
            stoppen()
            zustand = "geraet_fehlt"; meldung = "Ton-Gerät „\(n)“ fehlt. USB-Kabel vom X32 prüfen."
        } catch {
            stoppen()
            zustand = "fehler"; meldung = "\(error)"
        }
    }

    private func linienAnlegen(rate: Double) {
        if linien.isEmpty || linien[0].rate != rate {
            linien = (0..<LINIEN).map { LinienKette(rate: rate, nummer: $0) }
        }
        let t = tonFassung(e)
        for i in 0..<LINIEN { linien[i].anwenden(t.linien[i]) }
        uebergeben = [t]
    }

    /// Kanal-Zuordnung für den Start: setzt `geplant` und gibt die Ausgangs-Karte zurück (Gerätekanal → Linie).
    func planen(_ g: Geraet) -> [Int32] {
        func rueckwege(_ l: Linie) -> [Int] { l.ausgang_stereo && l.ausgang < g.ausgaenge ? [l.ausgang, l.ausgang + 1] : [l.ausgang] }
        var karte = [Int32](repeating: -1, count: max(1, g.ausgaenge))
        for i in 0..<LINIEN {
            let l = e.linien[i]
            geplant[i] = l.an && l.eingang <= g.eingaenge && l.ausgang <= g.ausgaenge
        }
        var belegt = Set<Int>()
        for i in 0..<LINIEN where geplant[i] { for k in rueckwege(e.linien[i]) { belegt.insert(k) } }
        // Ausgeschaltete nur auf freie Rückwege (nie einem eingeschalteten etwas wegnehmen)
        for i in 0..<LINIEN where !geplant[i] {
            let l = e.linien[i]
            guard l.eingang <= g.eingaenge && l.ausgang <= g.ausgaenge else { continue }
            let r = rueckwege(l)
            if r.allSatisfy({ !belegt.contains($0) }) { geplant[i] = true; for k in r { belegt.insert(k) } }
        }
        // Erst die ausgeschalteten, dann die eingeschalteten (bei zwei eingeschalteten auf demselben Rückweg gewinnt
        // wie bisher die spätere; dafür gibt es einen Hinweis)
        for an in [false, true] {
            for i in 0..<LINIEN where geplant[i] && e.linien[i].an == an {
                for k in rueckwege(e.linien[i]) { karte[k - 1] = Int32(i) }
            }
        }
        return karte
    }

    func starten() throws {
        stoppen()
        guard let g = findeGeraet(e.geraet) else { throw Fehler.geraetFehlt(e.geraet) }
        geraet = g
        rate = g.rate > 0 ? g.rate : 48000
        linienAnlegen(rate: rate)
        var ausKarte = planen(g)

        var beschreibung = AudioComponentDescription(componentType: kAudioUnitType_Output, componentSubType: kAudioUnitSubType_HALOutput,
                                                     componentManufacturer: kAudioUnitManufacturer_Apple, componentFlags: 0, componentFlagsMask: 0)
        guard let komponente = AudioComponentFindNext(nil, &beschreibung) else { throw Fehler.coreAudio("AUHAL fehlt", -1) }
        var neu: AudioUnit?
        try pruefe(AudioComponentInstanceNew(komponente, &neu), "AUHAL anlegen")
        guard let u = neu else { throw Fehler.coreAudio("AUHAL anlegen", -1) }
        unit = u
        var eins: UInt32 = 1
        try pruefe(AudioUnitSetProperty(u, kAudioOutputUnitProperty_EnableIO, kAudioUnitScope_Input, 1, &eins, 4), "Eingang an")
        try pruefe(AudioUnitSetProperty(u, kAudioOutputUnitProperty_EnableIO, kAudioUnitScope_Output, 0, &eins, 4), "Ausgang an")
        var id = g.id
        try pruefe(AudioUnitSetProperty(u, kAudioOutputUnitProperty_CurrentDevice, kAudioUnitScope_Global, 0, &id,
                                        UInt32(MemoryLayout<AudioDeviceID>.size)), "Gerät wählen")
        var format = AudioStreamBasicDescription(mSampleRate: rate, mFormatID: kAudioFormatLinearPCM,
                                                 mFormatFlags: kAudioFormatFlagIsFloat | kAudioFormatFlagIsPacked | kAudioFormatFlagIsNonInterleaved,
                                                 mBytesPerPacket: 4, mFramesPerPacket: 1, mBytesPerFrame: 4,
                                                 mChannelsPerFrame: UInt32(LINIEN), mBitsPerChannel: 32, mReserved: 0)
        let formatGroesse = UInt32(MemoryLayout<AudioStreamBasicDescription>.size)
        try pruefe(AudioUnitSetProperty(u, kAudioUnitProperty_StreamFormat, kAudioUnitScope_Output, 1, &format, formatGroesse), "Format Eingang")
        try pruefe(AudioUnitSetProperty(u, kAudioUnitProperty_StreamFormat, kAudioUnitScope_Input, 0, &format, formatGroesse), "Format Ausgang")
        // Eingänge: Linie i holt ihren USB-Kanal; Ausgänge: jeder Rückweg bekommt seine Linie
        var einKarte = (0..<LINIEN).map { i -> Int32 in geplant[i] ? Int32(e.linien[i].eingang - 1) : 0 }
        try pruefe(AudioUnitSetProperty(u, kAudioOutputUnitProperty_ChannelMap, kAudioUnitScope_Output, 1, &einKarte,
                                        UInt32(4 * einKarte.count)), "Eingangskanäle")
        try pruefe(AudioUnitSetProperty(u, kAudioOutputUnitProperty_ChannelMap, kAudioUnitScope_Input, 0, &ausKarte,
                                        UInt32(4 * ausKarte.count)), "Ausgangskanäle")
        var maxRahmen = UInt32(maxProben)
        AudioUnitSetProperty(u, kAudioUnitProperty_MaximumFramesPerSlice, kAudioUnitScope_Global, 0, &maxRahmen, 4)
        var rahmen = UInt32(e.puffer)
        var a = AudioObjectPropertyAddress(mSelector: kAudioDevicePropertyBufferFrameSize, mScope: kAudioObjectPropertyScopeGlobal,
                                           mElement: kAudioObjectPropertyElementMain)
        AudioObjectSetPropertyData(g.id, &a, 0, nil, 4, &rahmen)
        var rueckruf = AURenderCallbackStruct(inputProc: motorRueckruf, inputProcRefCon: Unmanaged.passUnretained(self).toOpaque())
        try pruefe(AudioUnitSetProperty(u, kAudioUnitProperty_SetRenderCallback, kAudioUnitScope_Input, 0, &rueckruf,
                                        UInt32(MemoryLayout<AURenderCallbackStruct>.size)), "Rückruf")
        anlauf = Int(0.5 * rate) / max(1, e.puffer); rechenzeitMax = 0
        try pruefe(AudioUnitInitialize(u), "Starten vorbereiten")
        try pruefe(AudioOutputUnitStart(u), "Starten")
        var ueber = AudioObjectPropertyAddress(mSelector: kAudioDeviceProcessorOverload, mScope: kAudioObjectPropertyScopeGlobal,
                                              mElement: kAudioObjectPropertyElementMain)
        let horcher: AudioObjectPropertyListenerBlock = { [weak self] _, _ in
            guard let self = self else { return }
            self.aussetzer += 1
            self.aussetzerZeiten.append(Date())
        }
        if AudioObjectAddPropertyListenerBlock(g.id, &ueber, warteschlange, horcher) == noErr {
            aussetzerHorcher = horcher; aussetzerGeraet = g.id
        }
    }

    /// Absichtlich beenden (⌘Q im Fenster, /api/beenden oder SIGTERM): 1,2 s lang „beendet“ melden. Die Lichtsteuerung
    /// fragt zweimal pro Sekunde und hält das dann nicht für einen Absturz (kein rotes Banner). Danach Ton aus, Ende.
    func absichtlichBeenden() {
        warteschlange.async {
            guard self.zustand != "beendet" else { return }
            self.zustand = "beendet"
            self.meldung = "Gesang wurde beendet."
            self.warteschlange.asyncAfter(deadline: .now() + 1.2) {
                let fassung = self.e
                self.speicherSchlange.sync { fassung.speichern(einstellungenOrt()) }   // nichts Ungespeichertes verlieren
                protokollieren("Beendet (absichtlich)")
                protokollFertig()
                self.stoppen(); exit(0)
            }
        }
    }

    /// Läuft gerade ein Ton-Faden (echtes Gerät oder Simulation)? Dann gehören die Ketten ihm.
    var tonLaeuft: Bool { unit != nil || sim != nil }

    func stoppen() {
        sim?.stoppen()                                  // wartet, bis der Simulations-Faden fertig ist
        sim = nil
        if let h = aussetzerHorcher {
            var ueber = AudioObjectPropertyAddress(mSelector: kAudioDeviceProcessorOverload, mScope: kAudioObjectPropertyScopeGlobal,
                                                  mElement: kAudioObjectPropertyElementMain)
            AudioObjectRemovePropertyListenerBlock(aussetzerGeraet, &ueber, warteschlange, h)
            aussetzerHorcher = nil
        }
        if let u = unit {
            AudioOutputUnitStop(u)
            AudioUnitUninitialize(u)
            AudioComponentInstanceDispose(u)
        }
        unit = nil
    }

    private func pruefe(_ status: OSStatus, _ was: String) throws {
        if status != noErr { throw Fehler.coreAudio(was, status) }
    }

    // MARK: Einstellungen ändern (Steuer-Thread)

    /// Neue Einstellungen: Kanal-Wechsel brauchen einen Neustart, alles andere geht ohne Unterbrechung.
    func setzen(_ neu: Einstellungen, speichern: Bool = true) {
        var n = neu
        n.pruefen()
        // Neustart (alle Rückwege kurz still) nur, wenn sich die Kanal-Zuordnung ändern muss. Ein- und Ausschalten
        // einer Linie mit festem Platz geht ohne: Sie blendet in 10 ms ein oder aus.
        let wegNeu = e.geraet != n.geraet || e.puffer != n.puffer || (0..<LINIEN).contains { i in
            e.linien[i].eingang != n.linien[i].eingang || e.linien[i].ausgang != n.linien[i].ausgang
                || e.linien[i].ausgang_stereo != n.linien[i].ausgang_stereo
                || (n.linien[i].an && !e.linien[i].an && !geplant[i])
        }
        e = n
        if speichern { spaeterSpeichern() }
        if wegNeu && !ohneGeraet {
            versuchen()
            return
        }
        os_unfair_lock_lock(&sperre)
        let t = tonFassung(n)
        wartend = t
        uebergeben.append(t)
        if uebergeben.count > 4 { uebergeben.removeFirst() }
        os_unfair_lock_unlock(&sperre)
        if !tonLaeuft && linien.count == LINIEN { for i in 0..<LINIEN { linien[i].anwenden(t.linien[i]) } }   // ohne Ton-Faden: direkt
    }

    /// Die neueste Fassung nach 0,5 s im Hintergrund schreiben (EQ ziehen = ein Schreiben statt vieler).
    func spaeterSpeichern() {
        guard !speichernGeplant else { return }
        speichernGeplant = true
        warteschlange.asyncAfter(deadline: .now() + 0.5) {
            self.speichernGeplant = false
            let fassung = self.e
            self.speicherSchlange.async { fassung.speichern(einstellungenOrt()) }
        }
    }

    /// „Normal weiterarbeiten“: Sicherheitsmodus aus, die gespeicherten Einstellungen gelten wieder (ohne Neustart).
    func sicherheitsmodusBeenden() {
        guard sicher else { return }
        sicher = false
        protokollieren("Sicherheitsmodus von Hand beendet")
        setzen(e, speichern: false)
    }

    func erneutVersuchen(_ linie: Int) {
        guard (0..<LINIEN).contains(linie) else { return }
        if !tonLaeuft { if linien.count == LINIEN { linien[linie].erneutVersuchen() }; return }
        os_unfair_lock_lock(&sperre)
        nochmal[linie] = true
        os_unfair_lock_unlock(&sperre)
    }

    // MARK: Wachhund (Steuer-Thread, alle 0,5 s)

    /// Was sich seit dem letzten Mal geändert hat, ins Protokoll (Zustand, Erlaubnis, ausgelassene Stationen, CLEAN).
    func protokollNachfuehren() {
        let z = zustand + (meldung.isEmpty ? "" : " – \(meldung)")
        if z != protokollZustand { protokollieren("Zustand: \(z)"); protokollZustand = z }
        if mikrofon != protokollMikrofon && mikrofon != "unbekannt" {
            protokollieren("Mikrofon-Erlaubnis: \(mikrofon)"); protokollMikrofon = mikrofon
        }
        guard linien.count == LINIEN else { return }
        for i in 0..<LINIEN {
            let k = linien[i]
            if k.fehlerGesamt > protokollFehler[i] {
                var weg: [String] = []
                for s in Station.alle where k.ausgelassen[s.rawValue] {
                    weg.append("\(s.name) (\(LinienKette.gruende[min(Int(k.grund[s.rawValue]), LinienKette.gruende.count - 1)]))")
                }
                protokollieren("\(e.linien[i].name): Station ausgelassen – \(weg.joined(separator: ", "))")
                protokollFehler[i] = k.fehlerGesamt
            }
            if k.cleanWegenFehler != protokollClean[i] {
                protokollieren("\(e.linien[i].name): " + (k.cleanWegenFehler ? "läuft CLEAN wegen Fehlern" : "wieder bearbeitet"))
                protokollClean[i] = k.cleanWegenFehler
            }
        }
    }

    func wachen() {
        defer { protokollNachfuehren() }
        if let alt = aussetzerZeiten.first, Date().timeIntervalSince(alt) > 600 {
            aussetzerZeiten.removeAll { Date().timeIntervalSince($0) > 600 }
        }
        if aussetzer > aussetzerGemeldet && Date().timeIntervalSince(aussetzerMeldungZeit) > 10 {
            protokollieren("Ton-Aussetzer: Core Audio meldet \(aussetzer - aussetzerGemeldet)× Überlast (seit Start \(aussetzer))")
            aussetzerGemeldet = aussetzer; aussetzerMeldungZeit = Date()
        }
        switch zustand {
        case "laeuft":
            if rueckrufe == rueckrufeVorher {
                stillSeit += 0.5
                if stillSeit >= 1.5 {
                    // Der Ton hängt (oder das Gerät ist weg): neu starten
                    neustarts += 1
                    warnen("Ton hing \(String(format: "%.1f", stillSeit)) s, neu gestartet")
                    versuchen()
                }
            } else {
                stillSeit = 0
            }
            rueckrufeVorher = rueckrufe
            // Der Eingang lässt sich nicht lesen (Core Audio meldet in jedem Block einen Fehler): Dann ist auf den
            // Rückwegen nur Stille. 1 s lang so → als Fehler zeigen (rotes Banner), alle 2 s neu versuchen.
            let neueLesefehler = lesefehler &- lesefehlerVorher
            lesefehlerVorher = lesefehler
            if neueLesefehler > 10 {
                lesefehlerSeit += 0.5
                if lesefehlerSeit >= 1.0 {
                    lesefehlerSeit = 0
                    neustarts += 1
                    warnen("Eingang ließ sich nicht lesen (Core Audio \(letzterLesefehler))")
                    stoppen()
                    zustand = "fehler"
                    meldung = "Der Ton vom X32 lässt sich nicht lesen (Core Audio \(letzterLesefehler)). Neuer Versuch läuft …"
                    stillSeit = 0
                    return
                }
            } else {
                lesefehlerSeit = 0
            }
            // Abtastrate am Pult umgestellt (44,1 ↔ 48 kHz): mit der neuen neu starten
            if let g = geraet, unit != nil {
                let jetzt = abtastrate(g.id)
                if jetzt > 0 && abs(jetzt - rate) > 1 {
                    neustarts += 1
                    warnen("Abtastrate geändert (\(Int(rate)) → \(Int(jetzt)) Hz), neu gestartet")
                    versuchen()
                    return
                }
            }
            // Überlast: viele knappe Blöcke → zuerst die Tonhöhe aus
            let neuKnapp = knapp &- knappVorher
            knappVorher = knapp
            if neuKnapp > 40 {
                var n = e
                var geaendert = false
                for i in 0..<LINIEN where n.linien[i].tonhoehe_an { n.linien[i].tonhoehe_an = false; geaendert = true }
                if !geaendert { for i in 0..<LINIEN where n.linien[i].deesser_an { n.linien[i].deesser_an = false; geaendert = true } }
                if geaendert {
                    warnen("Mac überlastet: Tonhöhe/De-Esser ausgeschaltet")
                    setzen(n)
                }
            }
        case "geraet_fehlt", "fehler":
            stillSeit += 0.5
            if stillSeit >= 2 { stillSeit = 0; versuchen() }
        default:
            break
        }
        // Darf Gesang den Ton-Eingang benutzen? (macOS fragt beim ersten Start; ohne Erlaubnis kommt nur Stille an.)
        // Alle 2 s nachsehen; wird es gerade erlaubt, den Ton neu starten.
        mikrofonTakt += 1
        if !ohneGeraet && !simulieren && mikrofonTakt % 4 == 1 {
            let neu: String
            switch AVCaptureDevice.authorizationStatus(for: .audio) {
            case .authorized: neu = "erlaubt"
            case .denied, .restricted: neu = "verweigert"
            case .notDetermined: neu = "offen"
            @unknown default: neu = "unbekannt"
            }
            if neu == "erlaubt" && mikrofon != "erlaubt" && mikrofon != "unbekannt" && zustand == "laeuft" {
                warnen("Ton-Eingang erlaubt, Ton neu gestartet")
                versuchen()
            }
            mikrofon = neu
        }
    }

    func warnen(_ text: String) {
        protokollieren(text)
        let zeit = DateFormatter.localizedString(from: Date(), dateStyle: .none, timeStyle: .medium)
        warnungen.append("\(zeit) \(text)")
        if warnungen.count > 20 { warnungen.removeFirst() }
    }

    // MARK: Ton-Thread

    /// Neue Einstellungen und „Erneut versuchen“ übernehmen – nur wenn die Sperre gerade frei ist (nie warten).
    @inline(__always) func uebernehmen() {
        if os_unfair_lock_trylock(&sperre) {
            if let neu = wartend {
                for i in 0..<LINIEN { linien[i].anwenden(neu.linien[i]) }   // die alte Fassung lebt in `uebergeben`
                wartend = nil
            }
            for i in 0..<LINIEN where nochmal[i] { linien[i].erneutVersuchen(); nochmal[i] = false }
            for i in 0..<LINIEN where tonWartend[i] > 0 { tonRest[i] = tonWartend[i]; tonLaenge[i] = tonWartend[i]; tonWartend[i] = 0 }
            os_unfair_lock_unlock(&sperre)
        }
    }

    @inline(__always) func block(_ flags: UnsafeMutablePointer<AudioUnitRenderActionFlags>, _ zeit: UnsafePointer<AudioTimeStamp>,
                                 _ anzahl: UInt32, _ ausgabe: UnsafeMutablePointer<AudioBufferList>?) -> OSStatus {
        let beginn = mach_absolute_time()
        rueckrufe &+= 1
        guard let u = unit, let aus = ausgabe, linien.count == LINIEN else { return noErr }
        let n = min(Int(anzahl), maxProben)
        uebernehmen()
        for i in 0..<LINIEN {
            eingabe[i].mNumberChannels = 1
            eingabe[i].mDataByteSize = UInt32(n * 4)
            eingabe[i].mData = UnsafeMutableRawPointer(puffer[i])
        }
        let status = AudioUnitRender(u, flags, zeit, 1, UInt32(n), eingabe.unsafeMutablePointer)
        let liste = UnsafeMutableAudioBufferListPointer(aus)
        if status != noErr {
            lesefehler &+= 1
            letzterLesefehler = status
            for k in 0..<liste.count { if let d = liste[k].mData { memset(d, 0, Int(liste[k].mDataByteSize)) } }
            return noErr
        }
        bearbeiten(n, liste, beginn)
        return noErr
    }

    /// Testton in den Rückweg mischen: 5 ms weich vom Gesang zum Ton und am Ende zurück (kein Knacks).
    @inline(__always) func testtonMischen(_ i: Int, _ n: Int) {
        let p = puffer[i]
        let schritt = 2 * Double.pi * 1000 / rate
        let rand = max(Int(rate * 0.005), 1)
        for k in 0..<n {
            let rest = tonRest[i]
            if rest <= 0 { break }
            let gespielt = tonLaenge[i] - rest
            var g = 1.0
            if gespielt < rand { g = Double(gespielt) / Double(rand) }
            if rest < rand { g = min(g, Double(rest) / Double(rand)) }
            p[k] = Float(Double(p[k]) * (1 - g) + 0.0316227766 * sin(tonPhase[i]) * g)     // −30 dBFS
            tonPhase[i] += schritt
            if tonPhase[i] > 2 * Double.pi { tonPhase[i] -= 2 * Double.pi }
            tonRest[i] = rest - 1
        }
    }

    // MARK: Einpegeln (Steuer-Faden)

    /// Kann Kanal i eingepegelt werden? nil = ja, sonst der Grund.
    func einpegelnMoeglich(_ i: Int) -> String? {
        guard (0..<LINIEN).contains(i) else { return "Diesen Kanal gibt es nicht." }
        guard zustand == "laeuft", linien.count == LINIEN else { return "Der Ton läuft gerade nicht (X32 angeschlossen?)." }
        guard geplant[i] && e.linien[i].an else { return "Der Kanal ist aus – erst im Setup einschalten." }
        return nil
    }

    /// Auswertung der Fenster ab `start` (je 50 ms): laute Stellen (95 %), Spitze, Empfehlung für den Gain am X32.
    /// Ziel wie „Zuhause testen“: laute Stellen −18 dBFS, Spitzen höchstens −6 dBFS (Reserve für den lauten Refrain).
    static func einpegelnAuswerten(_ k: LinienKette, ab start: Int, eingangDb: Double) -> [String: Any] {
        let ende = k.ringZahl
        let anzahl = max(0, min(ende - start, LinienKette.ringGroesse))
        var effektiv: [Double] = []
        var spitze: Float = 0
        for z in (ende - anzahl)..<ende {
            let platz = z % LinienKette.ringGroesse
            effektiv.append(Double(k.ringEffektiv[platz])); spitze = max(spitze, k.ringSpitze[platz])
        }
        func db(_ x: Double) -> Double { x > 1e-9 ? 20 * log10(x) : -120 }
        let mitTon = effektiv.filter { db($0) > -60 }.sorted()
        guard anzahl >= 20, mitTon.count >= 10 else {
            return ["ok": false, "sekunden": Double(anzahl) * 0.05,
                    "text": "Es kam (fast) nichts an. Während des Einpegelns laut singen oder sprechen – und am X32 prüfen, ob der Kanal auf USB geht."]
        }
        let laut = db(mitTon[Int(Double(mitTon.count - 1) * 0.95)])
        let spitzeDb = db(Double(spitze))
        let gain = (min(BUEHNE_LAUT_DBFS - laut, -6 - spitzeDb) * 2).rounded() / 2
        let werte = String(format: "laute Stellen %.0f dBFS, Spitzen %.0f dBFS", laut, spitzeDb).replacingOccurrences(of: "-", with: "−")
        var text: String
        if spitzeDb > -1 {
            text = "Übersteuert (\(werte))! Am X32 den Gain dieses Kanals um \(Self.zahl(-gain)) dB herunterdrehen."
        } else if abs(gain) < 2 {
            text = "Passt (\(werte))."
        } else if gain > 0 {
            text = "Zu leise (\(werte)): am X32 den Gain dieses Kanals um \(Self.zahl(gain)) dB erhöhen."
        } else {
            text = "Recht laut (\(werte)): am X32 den Gain um \(Self.zahl(-gain)) dB herunterdrehen."
        }
        var antwort: [String: Any] = ["ok": true, "laut_dbfs": (laut * 10).rounded() / 10, "spitze_dbfs": (spitzeDb * 10).rounded() / 10,
                                      "x32_gain_db": gain, "sekunden": Double(anzahl) * 0.05, "text": text]
        // Ohne ans X32 zu gehen: hier im Gesang ausgleichen (nur wenn nichts übersteuert – das kann nur das X32)
        if spitzeDb <= -1 && abs(gain) >= 2 {
            // Gemessen wird VOR „Eingang“: der Vorschlag ist deshalb der Wert selbst, nicht bisher + Änderung
            antwort["eingang_vorschlag_db"] = min(max(gain, -30), 30)
            antwort["eingang_jetzt_db"] = eingangDb
            text += " Oder hier im Gesang „Eingang“ ausgleichen."
            antwort["text"] = text
        }
        return antwort
    }

    static func zahl(_ x: Double) -> String { String(format: x == x.rounded() ? "%.0f" : "%.1f", x).replacingOccurrences(of: ".", with: ",") }

    /// Rückweg-Testton anfordern (Steuer-Faden). nil = läuft, sonst der Grund, warum nicht.
    func testton(_ i: Int) -> String? {
        guard (0..<LINIEN).contains(i) else { return "Diesen Kanal gibt es nicht." }
        guard zustand == "laeuft" else { return "Der Ton läuft gerade nicht (X32 angeschlossen?)." }
        guard geplant[i] && e.linien[i].an else { return "Der Kanal ist aus – erst oben bei „an“ einschalten." }
        os_unfair_lock_lock(&sperre)
        tonWartend[i] = Int(2.0 * rate)
        os_unfair_lock_unlock(&sperre)
        protokollieren("Rückweg-Testton: \(e.linien[i].name), USB \(e.linien[i].ausgang) (2 s, 1 kHz, −30 dBFS)", wer: "Bedienung")
        return nil
    }

    /// Die Eingänge in `puffer` bearbeiten und in die Ausgänge schreiben (live und in der Simulation gleich).
    @inline(__always) func bearbeiten(_ n: Int, _ liste: UnsafeMutableAudioBufferListPointer, _ beginn: UInt64) {
        for i in 0..<LINIEN {
            // An oder noch beim Ausblenden (laut > 0): rechnen. Die Linie blendet selbst weich (10 ms).
            if geplant[i] && (linien[i].e.an || linien[i].laut > 0) { linien[i].verarbeite(puffer[i], anzahl: n) }
            else { memset(puffer[i], 0, n * 4) }
        }
        for i in 0..<LINIEN where tonRest[i] > 0 { testtonMischen(i, n) }
        // Zählschleife statt enumerated(): Die braucht beim ersten Mal eine Typ-Beschreibung von Swift (Speicher im Ton-Faden)
        for i in 0..<min(LINIEN, liste.count) {
            guard let d = liste[i].mData else { continue }
            d.assumingMemoryBound(to: Float.self).update(from: puffer[i], count: min(n, Int(liste[i].mDataByteSize) / 4))
        }
        let anteil = Double(mach_absolute_time() - beginn) * tick / (Double(n) / rate)
        if anlauf > 0 { anlauf -= 1; return }          // die ersten Blöcke nach dem Start sind oft langsam (Speicher kalt)
        rechenzeitMax = max(anteil, rechenzeitMax * 0.999)
        if anteil > 0.7 { knapp &+= 1 }
    }

    // MARK: Anzeige (Steuer-Thread)

    /// Zwei eingeschaltete Linien auf demselben Rückweg (USB-Kanal zum X32)? Dann kommt nur die letzte am Pult an.
    func doppelterRueckweg() -> String? {
        var belegt: [Int: Int] = [:]                            // USB-Kanal → Linie
        for i in 0..<LINIEN where e.linien[i].an {
            let l = e.linien[i]
            for k in (l.ausgang_stereo ? [l.ausgang, l.ausgang + 1] : [l.ausgang]) {
                if let andere = belegt[k] {
                    return "\(e.linien[andere].name) und \(l.name) haben denselben Rückweg (USB \(k)): Am Pult kommt nur "
                        + "\(l.name) an. Setup → Rückweg ändern."
                }
                belegt[k] = i
            }
        }
        return nil
    }

    func stand() -> [String: Any] {
        var liste: [[String: Any]] = []
        for i in 0..<LINIEN {
            let l = tonFassung(e).linien[i]
            var d = linien.count == LINIEN ? linien[i].stand(l) : ["zustand": "aus"]
            if !geplant[i] && l.an && zustand == "laeuft" { d["zustand"] = "kanal_fehlt" }
            // 3 s lang exakt 0 am Eingang: Vom X32 kommt auf diesem USB-Kanal nichts an (nicht geroutet, kein Zugriff)
            d["eingang_still"] = zustand == "laeuft" && geplant[i] && l.an && linien.count == LINIEN && linien[i].nullProben > Int(3 * rate)
            d["nummer"] = i + 1; d["name"] = l.name; d["an"] = l.an; d["preset"] = l.preset
            d["eingang"] = l.eingang; d["ausgang"] = l.ausgang; d["clean_kanal"] = l.clean_kanal
            liste.append(d)
        }
        var banner = ""
        var bannerArt = ""
        let aktiveNamen = (0..<LINIEN).filter { e.linien[$0].an }
        if zustand == "geraet_fehlt" && !geraetWarDa && waechterNeustarts == 0 {
            // Seit dem Start nie ein X32 da (zuhause, oder noch nicht eingesteckt): kein Alarm, nur Hinweis
            banner = "Kein X32 angeschlossen (Ton-Gerät „\(e.geraet)“ fehlt): Live bearbeitet Gesang erst, wenn das X32 per USB "
                + "am Mac steckt. Zuhause ausprobieren: Kanal öffnen → „Zuhause testen“ → Aufnahme hineinziehen."
            bannerArt = "gelb"
        } else if ["geraet_fehlt", "fehler"].contains(zustand) && !aktiveNamen.isEmpty {
            let clean = aktiveNamen.map { e.linien[$0].clean_kanal.isEmpty ? e.linien[$0].name : "\(e.linien[$0].name) → \(e.linien[$0].clean_kanal)" }
            banner = "GESANG AUS – AM PULT AUF DIE CLEAN-KANÄLE WECHSELN (\(clean.joined(separator: ", ")))"
            bannerArt = "rot"
        } else if mikrofon == "verweigert" && !aktiveNamen.isEmpty {
            banner = "GESANG DARF DEN TON VOM X32 NICHT LESEN – Systemeinstellungen → Datenschutz & Sicherheit → Mikrofon → „Gesang“ einschalten. Bis dahin am Pult die Clean-Kanäle nehmen."
            bannerArt = "rot"
        } else if sicher {
            banner = "SICHERHEITSMODUS: Der Ton-Motor ist mehrmals abgestürzt. Alle Kanäle laufen unbearbeitet (CLEAN) – "
                + "der Ton kommt an. Setup → „Normal weiterarbeiten“, wenn alles ruhig ist."
            bannerArt = "gelb"
        } else if let kaputt = liste.first(where: { ($0["zustand"] as? String) == "clean_fehler" }) {
            let name = kaputt["name"] as? String ?? ""
            let ck = kaputt["clean_kanal"] as? String ?? ""
            banner = "\(name.uppercased()) LÄUFT CLEAN (UNBEARBEITET) wegen eines Fehlers" + (ck.isEmpty ? "" : " – oder am Pult auf \(ck) wechseln")
            bannerArt = "rot"
        } else if let teil = liste.first(where: { ($0["zustand"] as? String) == "ausgelassen" }) {
            let gruende = teil["gruende"] as? [String: String] ?? [:]
            let namen = (teil["ausgelassen"] as? [String] ?? []).map { station -> String in
                if let g = gruende[station] { return "\(station) (\(g))" }
                return station
            }
            banner = "\(teil["name"] as? String ?? ""): \(namen.joined(separator: ", ")) ausgelassen – Ton läuft ohne diese Station weiter"
            bannerArt = "gelb"
        } else if waechterNeustarts > 0 && Date().timeIntervalSince(startZeit) < 30 {
            banner = "Der Ton-Motor war kurz weg und läuft wieder (Neustart). Kurz am Pult hinhören."
            bannerArt = "gelb"
        } else if mikrofon == "offen" && !aktiveNamen.isEmpty && zustand == "laeuft" {
            banner = "macOS fragt, ob Gesang den Ton vom X32 lesen darf: im Fenster „Gesang möchte auf das Mikrofon zugreifen“ auf „Erlauben“ klicken."
            bannerArt = "gelb"
        } else if let doppelt = doppelterRueckweg() {
            banner = doppelt
            bannerArt = "gelb"
        } else if let still = liste.first(where: { ($0["eingang_still"] as? Bool) == true }) {
            banner = "\(still["name"] as? String ?? ""): Vom X32 kommt auf USB-Kanal \(still["eingang"] as? Int ?? 0) nichts an (ganz still). "
                + "Am X32 prüfen: Routing → Card Out (Local 1–8 auf USB 1–8)."
            bannerArt = "gelb"
        }
        return [
            "version": GESANG_VERSION, "zustand": zustand, "meldung": meldung, "geraet": geraet?.name ?? e.geraet,
            "rate": rate, "puffer": e.puffer, "linien": liste, "banner": banner, "banner_art": bannerArt,
            "rechenzeit": (rechenzeitMax * 1000).rounded() / 1000, "lesefehler": lesefehler, "neustarts": neustarts,
            "aussetzer": aussetzer, "aussetzer_10min": aussetzerZeiten.count,
            "testton": (0..<LINIEN).map { tonRest[$0] > 0 },
            "ton_starts": tonStarts, "sicher": sicher,
            "warnungen": warnungen, "handy_an": e.handy_an, "gekoppelt": e.gekoppelt.count, "mikrofon": mikrofon,
        ].merging(sim?.stand() ?? [:]) { a, _ in a }
    }
}

/// C-Rückruf für den AUHAL (ohne eingefangene Werte; der Motor steckt im refCon).
let motorRueckruf: AURenderCallback = { refCon, flags, zeit, _, anzahl, ausgabe in
    let motor = Unmanaged<Motor>.fromOpaque(refCon).takeUnretainedValue()
    return motor.block(flags, zeit, anzahl, ausgabe)
}
