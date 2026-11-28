// Der Ton-Motor: ein Gerät (X32 „X-USB“), bis zu 4 Kanäle rein, je eine Kette, 4 Rückwege raus.
//
// Apples AUHAL im Vollduplex auf demselben Gerät: Im Ausgabe-Rückruf wird der Eingang abgeholt, bearbeitet und
// sofort ausgegeben. Kein Zwischenpuffer, also wenig Verzögerung (2 × Puffer + Kette).
// Ton-Thread: keine Speicher-Anforderung, keine wartende Sperre, keine Ausgaben.
// Steuer-Thread (eine serielle Warteschlange): Einstellungen, Web-Server, Wachhund.
import AudioToolbox
import CoreAudio
import Foundation

final class Motor {
    let warteschlange = DispatchQueue(label: "gesang.steuerung")
    var unit: AudioUnit?
    var geraet: Geraet?
    var rate = 48000.0
    var linien: [LinienKette] = []
    let maxProben = 4096
    let puffer: [UnsafeMutablePointer<Float>]
    let eingabe: UnsafeMutableAudioBufferListPointer
    var aktiv = [Bool](repeating: false, count: LINIEN)

    // Einstellungen: gehören dem Steuer-Thread; an den Ton-Thread per Übergabe-Fach
    var e = Einstellungen()
    var sperre = os_unfair_lock()
    var wartend: Einstellungen?
    var nochmal: UnsafeMutablePointer<Bool>            // „Erneut versuchen“ pro Linie
    var uebergeben: [Einstellungen] = []               // die letzten Fassungen leben hier weiter (kein Freigeben im Ton-Thread)

    // Zustand und Zahlen
    var zustand = "startet"                             // startet, laeuft, geraet_fehlt, fehler, ohne_geraet, beendet
    var meldung = ""
    var rueckrufe: UInt64 = 0
    var rueckrufeVorher: UInt64 = 0
    var stillSeit = 0.0
    var knapp: UInt64 = 0
    var knappVorher: UInt64 = 0
    var lesefehler: UInt64 = 0
    var rechenzeitMax = 0.0
    var tick = 0.0
    var neustarts = 0
    var warnungen: [String] = []
    var ohneGeraet = false
    var wachhund: DispatchSourceTimer?
    let startZeit = Date()
    /// So oft hat der Wächter den Motor schon neu gestartet (kommt beim Start mit)
    let waechterNeustarts = Int(ProcessInfo.processInfo.environment["GESANG_NEUSTARTS"] ?? "") ?? 0

    init() {
        puffer = (0..<LINIEN).map { _ in
            let p = UnsafeMutablePointer<Float>.allocate(capacity: 4096); p.initialize(repeating: 0, count: 4096); return p
        }
        eingabe = AudioBufferList.allocate(maximumBuffers: LINIEN)
        nochmal = .allocate(capacity: LINIEN); nochmal.initialize(repeating: false, count: LINIEN)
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
    func loslegen(ohneGeraet: Bool = false) {
        self.ohneGeraet = ohneGeraet
        e = Einstellungen.laden(einstellungenOrt())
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
        do {
            try starten()
            zustand = "laeuft"; meldung = ""
            stillSeit = 0
            rueckrufeVorher = rueckrufe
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
            linien = (0..<LINIEN).map { _ in LinienKette(rate: rate) }
        }
        for i in 0..<LINIEN { linien[i].anwenden(e.linien[i]) }
        uebergeben = [e]
    }

    func starten() throws {
        stoppen()
        guard let g = findeGeraet(e.geraet) else { throw Fehler.geraetFehlt(e.geraet) }
        geraet = g
        rate = g.rate > 0 ? g.rate : 48000
        linienAnlegen(rate: rate)
        for i in 0..<LINIEN {
            let l = e.linien[i]
            aktiv[i] = l.an && l.eingang <= g.eingaenge && l.ausgang <= g.ausgaenge
        }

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
        var einKarte = (0..<LINIEN).map { i -> Int32 in aktiv[i] ? Int32(e.linien[i].eingang - 1) : 0 }
        try pruefe(AudioUnitSetProperty(u, kAudioOutputUnitProperty_ChannelMap, kAudioUnitScope_Output, 1, &einKarte,
                                        UInt32(4 * einKarte.count)), "Eingangskanäle")
        var ausKarte = [Int32](repeating: -1, count: max(1, g.ausgaenge))
        for i in 0..<LINIEN where aktiv[i] {
            let a = e.linien[i].ausgang - 1
            ausKarte[a] = Int32(i)
            if e.linien[i].ausgang_stereo && a + 1 < g.ausgaenge { ausKarte[a + 1] = Int32(i) }
        }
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
        try pruefe(AudioUnitInitialize(u), "Starten vorbereiten")
        try pruefe(AudioOutputUnitStart(u), "Starten")
    }

    /// Absichtlich beenden (⌘Q im Fenster, /api/beenden oder SIGTERM): 1,2 s lang „beendet“ melden. Die Lichtsteuerung
    /// fragt zweimal pro Sekunde und hält das dann nicht für einen Absturz (kein rotes Banner). Danach Ton aus, Ende.
    func absichtlichBeenden() {
        warteschlange.async {
            guard self.zustand != "beendet" else { return }
            self.zustand = "beendet"
            self.meldung = "Gesang wurde beendet."
            self.warteschlange.asyncAfter(deadline: .now() + 1.2) { self.stoppen(); exit(0) }
        }
    }

    func stoppen() {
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
        let wegNeu = e.geraet != n.geraet || e.puffer != n.puffer || (0..<LINIEN).contains { i in
            e.linien[i].an != n.linien[i].an || e.linien[i].eingang != n.linien[i].eingang
                || e.linien[i].ausgang != n.linien[i].ausgang || e.linien[i].ausgang_stereo != n.linien[i].ausgang_stereo
        }
        e = n
        if speichern { e.speichern(einstellungenOrt()) }
        if wegNeu && !ohneGeraet {
            versuchen()
            return
        }
        os_unfair_lock_lock(&sperre)
        wartend = n
        uebergeben.append(n)
        if uebergeben.count > 4 { uebergeben.removeFirst() }
        os_unfair_lock_unlock(&sperre)
        if unit == nil { for i in 0..<LINIEN { linien[i].anwenden(n.linien[i]) } }   // ohne Gerät: direkt
    }

    func erneutVersuchen(_ linie: Int) {
        guard (0..<LINIEN).contains(linie) else { return }
        if unit == nil { linien[linie].erneutVersuchen(); return }
        os_unfair_lock_lock(&sperre)
        nochmal[linie] = true
        os_unfair_lock_unlock(&sperre)
    }

    // MARK: Wachhund (Steuer-Thread, alle 0,5 s)

    func wachen() {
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
    }

    func warnen(_ text: String) {
        let zeit = DateFormatter.localizedString(from: Date(), dateStyle: .none, timeStyle: .medium)
        warnungen.append("\(zeit) \(text)")
        if warnungen.count > 20 { warnungen.removeFirst() }
    }

    // MARK: Ton-Thread

    @inline(__always) func block(_ flags: UnsafeMutablePointer<AudioUnitRenderActionFlags>, _ zeit: UnsafePointer<AudioTimeStamp>,
                                 _ anzahl: UInt32, _ ausgabe: UnsafeMutablePointer<AudioBufferList>?) -> OSStatus {
        let beginn = mach_absolute_time()
        rueckrufe &+= 1
        guard let u = unit, let aus = ausgabe, linien.count == LINIEN else { return noErr }
        let n = min(Int(anzahl), maxProben)
        if os_unfair_lock_trylock(&sperre) {
            if let neu = wartend {
                for i in 0..<LINIEN { linien[i].anwenden(neu.linien[i]) }   // die alte Fassung lebt in `uebergeben`
                wartend = nil
            }
            for i in 0..<LINIEN where nochmal[i] { linien[i].erneutVersuchen(); nochmal[i] = false }
            os_unfair_lock_unlock(&sperre)
        }
        for i in 0..<LINIEN {
            eingabe[i].mNumberChannels = 1
            eingabe[i].mDataByteSize = UInt32(n * 4)
            eingabe[i].mData = UnsafeMutableRawPointer(puffer[i])
        }
        let status = AudioUnitRender(u, flags, zeit, 1, UInt32(n), eingabe.unsafeMutablePointer)
        let liste = UnsafeMutableAudioBufferListPointer(aus)
        if status != noErr {
            lesefehler &+= 1
            for b in liste { if let d = b.mData { memset(d, 0, Int(b.mDataByteSize)) } }
            return noErr
        }
        for i in 0..<LINIEN {
            if aktiv[i] { linien[i].verarbeite(puffer[i], anzahl: n) } else { memset(puffer[i], 0, n * 4) }
        }
        for (i, b) in liste.enumerated() where i < LINIEN {
            guard let d = b.mData else { continue }
            d.assumingMemoryBound(to: Float.self).update(from: puffer[i], count: min(n, Int(b.mDataByteSize) / 4))
        }
        let anteil = Double(mach_absolute_time() - beginn) * tick / (Double(n) / rate)
        rechenzeitMax = max(anteil, rechenzeitMax * 0.999)
        if anteil > 0.7 { knapp &+= 1 }
        return noErr
    }

    // MARK: Anzeige (Steuer-Thread)

    func stand() -> [String: Any] {
        var liste: [[String: Any]] = []
        for i in 0..<LINIEN {
            let l = e.linien[i]
            var d = linien.count == LINIEN ? linien[i].stand(l) : ["zustand": "aus"]
            if !aktiv[i] && l.an && zustand == "laeuft" { d["zustand"] = "kanal_fehlt" }
            d["nummer"] = i + 1; d["name"] = l.name; d["an"] = l.an; d["preset"] = l.preset
            d["eingang"] = l.eingang; d["ausgang"] = l.ausgang; d["clean_kanal"] = l.clean_kanal
            liste.append(d)
        }
        var banner = ""
        var bannerArt = ""
        let aktiveNamen = (0..<LINIEN).filter { e.linien[$0].an }
        if ["geraet_fehlt", "fehler"].contains(zustand) && !aktiveNamen.isEmpty {
            let clean = aktiveNamen.map { e.linien[$0].clean_kanal.isEmpty ? e.linien[$0].name : "\(e.linien[$0].name) → \(e.linien[$0].clean_kanal)" }
            banner = "GESANG AUS – AM PULT AUF DIE CLEAN-KANÄLE WECHSELN (\(clean.joined(separator: ", ")))"
            bannerArt = "rot"
        } else if let kaputt = liste.first(where: { ($0["zustand"] as? String) == "clean_fehler" }) {
            let name = kaputt["name"] as? String ?? ""
            let ck = kaputt["clean_kanal"] as? String ?? ""
            banner = "\(name.uppercased()) LÄUFT CLEAN (UNBEARBEITET) wegen eines Fehlers" + (ck.isEmpty ? "" : " – oder am Pult auf \(ck) wechseln")
            bannerArt = "rot"
        } else if let teil = liste.first(where: { ($0["zustand"] as? String) == "ausgelassen" }) {
            banner = "\(teil["name"] as? String ?? ""): \((teil["ausgelassen"] as? [String] ?? []).joined(separator: ", ")) ausgelassen (Fehler)"
            bannerArt = "gelb"
        } else if waechterNeustarts > 0 && Date().timeIntervalSince(startZeit) < 30 {
            banner = "Der Ton-Motor war kurz weg und läuft wieder (Neustart). Kurz am Pult hinhören."
            bannerArt = "gelb"
        }
        return [
            "version": GESANG_VERSION, "zustand": zustand, "meldung": meldung, "geraet": geraet?.name ?? e.geraet,
            "rate": rate, "puffer": e.puffer, "linien": liste, "banner": banner, "banner_art": bannerArt,
            "rechenzeit": (rechenzeitMax * 1000).rounded() / 1000, "lesefehler": lesefehler, "neustarts": neustarts,
            "warnungen": warnungen, "handy_an": e.handy_an, "gekoppelt": e.gekoppelt.count,
        ]
    }
}

/// C-Rückruf für den AUHAL (ohne eingefangene Werte; der Motor steckt im refCon).
let motorRueckruf: AURenderCallback = { refCon, flags, zeit, _, anzahl, ausgabe in
    let motor = Unmanaged<Motor>.fromOpaque(refCon).takeUnretainedValue()
    return motor.block(flags, zeit, anzahl, ausgabe)
}
