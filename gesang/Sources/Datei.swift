// Datei-Modus: eine Aufnahme durch dieselbe Kette schicken wie live (Blöcke wie im Ton-Thread).
// Für Tests und zum Ausprobieren zuhause: „vorher“ und „nachher“ anhören.
//
//   Gesang --datei EIN AUS [--preset NAME] [--setze JSON] [--fehler STATION] [--protokoll CSV] [--puffer N]
//
// Am Ende eine Zeile JSON mit Messwerten (Verzögerung, Zustand, ausgelassene Stationen, Reduktionen).
import AVFoundation
import Foundation

/// Liest alle Kanäle einer Aufnahme (WAV, M4A/Sprachmemo, AIFF, MP3 …).
func aufnahmeLesen(_ url: URL) throws -> (spuren: [[Float]], rate: Double) {
    let datei = try AVAudioFile(forReading: url)
    let rate = datei.processingFormat.sampleRate
    let kanaele = Int(datei.processingFormat.channelCount)
    var spuren = [[Float]](repeating: [], count: max(kanaele, 1))
    for k in 0..<spuren.count { spuren[k].reserveCapacity(Int(max(datei.length, 0)) + 4096) }
    // Stückweise bis zum Ende lesen: `length` und ein einziges read() liefern bei manchen WAV-Dateien zu wenig
    let stueck: AVAudioFrameCount = 65536
    guard let pcm = AVAudioPCMBuffer(pcmFormat: datei.processingFormat, frameCapacity: stueck) else {
        throw NSError(domain: "Gesang", code: 2, userInfo: [NSLocalizedDescriptionKey: "Kein Speicher."])
    }
    while true {
        pcm.frameLength = 0
        do { try datei.read(into: pcm, frameCount: stueck) } catch { if spuren[0].isEmpty { throw error } else { break } }
        guard pcm.frameLength > 0, let daten = pcm.floatChannelData else { break }
        for k in 0..<kanaele { spuren[k].append(contentsOf: UnsafeBufferPointer(start: daten[k], count: Int(pcm.frameLength))) }
    }
    return (spuren, rate)
}

/// Mehrere Kanäle zur Mitte (Mittelwert). Fast stumme Kanäle (über 20 dB leiser als der lauteste) zählen nicht –
/// sonst wäre eine Aufnahme mit nur einem belegten Kanal 6 dB zu leise. Früher: nur der linke Kanal.
func zurMitte(_ spuren: [[Float]]) -> (proben: [Float], genutzt: Int) {
    guard spuren.count > 1 else { return (spuren.first ?? [], 1) }
    let n = spuren.map { $0.count }.min() ?? 0
    let rms = spuren.map { s -> Double in
        var summe = 0.0
        for i in 0..<n { summe += Double(s[i]) * Double(s[i]) }
        return (summe / Double(max(n, 1))).squareRoot()
    }
    let lautester = rms.max() ?? 0
    let genutzt = lautester > 0 ? (0..<spuren.count).filter { rms[$0] >= lautester * 0.1 } : [0]
    var mitte = [Float](repeating: 0, count: n)
    let anteil = 1 / Float(genutzt.count)
    for k in genutzt { for i in 0..<n { mitte[i] += spuren[k][i] * anteil } }
    return (mitte, genutzt.count)
}

/// So laut kommt Gesang am X32 mit richtig eingestelltem Gain an (laute Stellen, 50-ms-Mittel) – die Schwellen der
/// Kompressor-Presets (−18 … −26 dB) sind darauf abgestimmt. Spitzen bleiben unter −2 dBFS.
let BUEHNE_LAUT_DBFS = -18.0
let BUEHNE_SPITZE_DBFS = -2.0

/// Zuhause testen: Aufnahme vorbereiten – zur Mitte gemischt, auf Wunsch auf Bühnenpegel angeglichen (Handy-Memos
/// sind oft 15–25 dB leiser; dann greifen Kompressor und De-Esser nicht wie live). Schreibt Mono-WAV. „Vorher“ spielt
/// genau diese Fassung, damit vorher/nachher fair verglichen werden.
func aufnahmeVorbereiten(ein: URL, aus: URL, angleichen: Bool) throws -> [String: Any] {
    let (spuren, rate) = try aufnahmeLesen(ein)
    var (proben, genutzt) = zurMitte(spuren)
    let n = proben.count
    guard n > 0 else { throw NSError(domain: "Gesang", code: 3, userInfo: [NSLocalizedDescriptionKey: "Leere Datei."]) }
    let fenster = max(Int(rate * 0.05), 1)
    var werte: [Double] = []
    var spitze: Float = 0
    var start = 0
    while start < n {
        let ende = min(start + fenster, n)
        var summe = 0.0
        for i in start..<ende { summe += Double(proben[i]) * Double(proben[i]); spitze = max(spitze, abs(proben[i])) }
        werte.append((summe / Double(ende - start)).squareRoot())
        start = ende
    }
    werte.sort()
    let laut = werte[min(werte.count - 1, Int(Double(werte.count) * 0.95))]
    func db(_ x: Double) -> Double { x > 1e-9 ? 20 * log10(x) : -180 }
    var verstaerkung = 0.0
    if angleichen && laut > 1e-6 {
        verstaerkung = min(BUEHNE_LAUT_DBFS - db(laut), BUEHNE_SPITZE_DBFS - db(Double(spitze)))
        verstaerkung = min(max(verstaerkung, -20), 40)
        let faktor = Float(pow(10, verstaerkung / 20))
        for i in 0..<n { proben[i] *= faktor }
    }
    let format = AVAudioFormat(standardFormatWithSampleRate: rate, channels: 1)!
    let ziel = try AVAudioFile(forWriting: aus, settings: format.settings, commonFormat: .pcmFormatFloat32, interleaved: false)
    guard let puffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(n)) else {
        throw NSError(domain: "Gesang", code: 4, userInfo: [NSLocalizedDescriptionKey: "Kein Speicher."])
    }
    puffer.frameLength = AVAudioFrameCount(n)
    proben.withUnsafeBufferPointer { puffer.floatChannelData![0].update(from: $0.baseAddress!, count: n) }
    try ziel.write(from: puffer)
    return ["kanaele": spuren.count, "genutzt": genutzt, "laut_dbfs": (db(laut) * 10).rounded() / 10,
            "spitze_dbfs": (db(Double(spitze)) * 10).rounded() / 10, "angleichen": angleichen,
            "angleichen_db": (verstaerkung * 10).rounded() / 10, "sekunden": Double(n) / rate]
}

/// Bearbeitet eine Datei mit den Einstellungen einer Linie. Gibt Messwerte zurück.
func dateiBearbeiten(ein: URL, aus: URL, linie: Linie, puffer: Int = 64, testFehler: Int = 0, testGleichspannung: Int = 0,
                     protokoll: URL? = nil, aenderungen: [(sekunde: Double, werte: [String: Any])] = []) throws -> [String: Any] {
    let (spuren, rate) = try aufnahmeLesen(ein)
    let proben = zurMitte(spuren).proben
    let n = proben.count
    guard n > 0 else { throw NSError(domain: "Gesang", code: 3, userInfo: [NSLocalizedDescriptionKey: "Leere Datei."]) }
    let mono = UnsafeMutablePointer<Float>.allocate(capacity: n)
    defer { mono.deallocate() }
    proben.withUnsafeBufferPointer { mono.update(from: $0.baseAddress!, count: n) }

    let kette = LinienKette(rate: rate)
    var l = linie
    l.an = true
    kette.anwenden(l)
    kette.testFehler = testFehler
    kette.testGleichspannung = testGleichspannung
    var text = "zeit_s;grundton_hz;sicherheit;zielton;korrektur_halbtoene;verzoegerung\n"
    var start = 0, maxVerzoegerung = 0
    var offen = aenderungen.sorted { $0.sekunde < $1.sekunde }      // Test: Einstellung mitten im Ton ändern (wie live)
    var kompMin = 0.0, deesserMin = 0.0, limiterMin = 0.0
    while start < n {
        let anzahl = min(puffer, n - start)
        while let a = offen.first, Double(start) >= a.sekunde * rate {
            offen.removeFirst()
            if let name = a.werte["preset"] as? String, let mitPreset = presetAnwenden(name, auf: l) { l = mitPreset; l.an = true }
            if let neu = zusammenfuehren(l, a.werte.filter { $0.key != "preset" }) { l = neu; kette.anwenden(l) }
        }
        kette.verarbeite(mono + start, anzahl: anzahl)
        maxVerzoegerung = max(maxVerzoegerung, kette.verzoegerung)
        kompMin = min(kompMin, kette.komp.reduktion); deesserMin = min(deesserMin, kette.deesser.reduktion)
        limiterMin = min(limiterMin, kette.limiter.reduktion)
        if protokoll != nil && l.tonhoehe_an && (start / puffer) % 4 == 0 {
            let t = kette.tonhoehe
            text += String(format: "%.4f;%.2f;%.3f;%.1f;%.4f;%d\n", Double(start) / rate, t.grundtonHz, t.sicherheit,
                           t.zielTon, t.korrektur, t.verzoegerung)
        }
        start += anzahl
    }
    let format = AVAudioFormat(standardFormatWithSampleRate: rate, channels: 1)!
    let ziel = try AVAudioFile(forWriting: aus, settings: format.settings, commonFormat: .pcmFormatFloat32, interleaved: false)
    guard let ausPuffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(n)) else {
        throw NSError(domain: "Gesang", code: 4, userInfo: [NSLocalizedDescriptionKey: "Kein Speicher."])
    }
    ausPuffer.frameLength = AVAudioFrameCount(n)
    ausPuffer.floatChannelData![0].update(from: mono, count: n)
    try ziel.write(from: ausPuffer)
    if let url = protokoll { try text.write(to: url, atomically: true, encoding: .utf8) }
    var messung = kette.stand(l)
    messung["rate"] = rate
    messung["proben"] = n
    messung["verzoegerung_proben"] = kette.verzoegerung
    messung["verzoegerung_max_proben"] = maxVerzoegerung
    messung["limiter_vorausschau_proben"] = kette.limiter.latenz
    messung["spruenge"] = kette.tonhoehe.spruenge
    messung["komp_min_db"] = kompMin; messung["deesser_min_db"] = deesserMin; messung["limiter_min_db"] = limiterMin
    return messung
}

func dateiModus(_ argumente: [String]) -> Int32 {
    guard argumente.count >= 2 else {
        FileHandle.standardError.write("Aufruf: Gesang --datei EIN AUS [--preset NAME] [--setze JSON] [--fehler STATION]\n".data(using: .utf8)!)
        return 2
    }
    var linie = Linie()
    var puffer = 64
    var testFehler = 0
    var testGleichspannung = 0
    var protokoll: URL?
    var aenderungen: [(sekunde: Double, werte: [String: Any])] = []
    var i = 2
    while i < argumente.count {
        let wert = i + 1 < argumente.count ? argumente[i + 1] : ""
        switch argumente[i] {
        case "--preset":
            guard let l = presetAnwenden(wert, auf: linie) else {
                FileHandle.standardError.write("Preset „\(wert)“ gibt es nicht.\n".data(using: .utf8)!); return 2
            }
            linie = l; i += 2
        case "--setze":
            guard let j = try? JSONSerialization.jsonObject(with: Data(wert.utf8)) as? [String: Any],
                  let l = zusammenfuehren(linie, j) else {
                FileHandle.standardError.write("--setze: kein gültiges JSON.\n".data(using: .utf8)!); return 2
            }
            linie = l; i += 2
        case "--fehler":                                   // eine oder mehrere Stationen: eq,komp,deesser
            for name in wert.split(separator: ",") {
                if let s = Station.alle.first(where: { $0.schluessel == name }) { testFehler |= 1 << s.rawValue }
            }
            i += 2
        case "--fehler-gleichspannung":                    // Station hängt fest (gibt +0,3 aus)
            for name in wert.split(separator: ",") {
                if let s = Station.alle.first(where: { $0.schluessel == name }) { testGleichspannung |= 1 << s.rawValue }
            }
            i += 2
        case "--aenderung":                                // SEKUNDE:JSON, z. B. 0.5:{"komp_an":true}
            if let doppel = wert.firstIndex(of: ":"), let t = Double(wert[..<doppel]),
               let j = try? JSONSerialization.jsonObject(with: Data(wert[wert.index(after: doppel)...].utf8)) as? [String: Any] {
                aenderungen.append((t, j))
            }
            i += 2
        case "--protokoll":
            protokoll = URL(fileURLWithPath: wert); i += 2
        case "--puffer":
            puffer = max(16, min(4096, Int(wert) ?? 64)); i += 2
        default:
            i += 1
        }
    }
    do {
        let messung = try dateiBearbeiten(ein: URL(fileURLWithPath: argumente[0]), aus: URL(fileURLWithPath: argumente[1]),
                                          linie: linie, puffer: puffer, testFehler: testFehler,
                                          testGleichspannung: testGleichspannung, protokoll: protokoll, aenderungen: aenderungen)
        let json = try JSONSerialization.data(withJSONObject: messung, options: [.sortedKeys])
        print(String(data: json, encoding: .utf8)!)
        return 0
    } catch {
        FileHandle.standardError.write("Fehler: \(error.localizedDescription)\n".data(using: .utf8)!)
        return 3
    }
}
