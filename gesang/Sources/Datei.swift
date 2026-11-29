// Datei-Modus: eine Aufnahme durch dieselbe Kette schicken wie live (Blöcke wie im Ton-Thread).
// Für Tests und zum Ausprobieren zuhause: „vorher“ und „nachher“ anhören.
//
//   Gesang --datei EIN AUS [--preset NAME] [--setze JSON] [--fehler STATION] [--protokoll CSV] [--puffer N]
//
// Am Ende eine Zeile JSON mit Messwerten (Verzögerung, Zustand, ausgelassene Stationen, Reduktionen).
import AVFoundation
import Foundation

/// Bearbeitet eine Datei mit den Einstellungen einer Linie. Gibt Messwerte zurück.
func dateiBearbeiten(ein: URL, aus: URL, linie: Linie, puffer: Int = 64, testFehler: Int = 0, testGleichspannung: Int = 0,
                     protokoll: URL? = nil, aenderungen: [(sekunde: Double, werte: [String: Any])] = []) throws -> [String: Any] {
    let datei = try AVAudioFile(forReading: ein)
    let rate = datei.processingFormat.sampleRate
    // Stückweise bis zum Ende lesen: `length` und ein einziges read() liefern bei manchen WAV-Dateien zu wenig
    var proben: [Float] = []
    proben.reserveCapacity(Int(max(datei.length, 0)) + 4096)
    let stueck: AVAudioFrameCount = 65536
    guard let pcm = AVAudioPCMBuffer(pcmFormat: datei.processingFormat, frameCapacity: stueck) else {
        throw NSError(domain: "Gesang", code: 2, userInfo: [NSLocalizedDescriptionKey: "Kein Speicher."])
    }
    while true {
        pcm.frameLength = 0
        do { try datei.read(into: pcm, frameCount: stueck) } catch { if proben.isEmpty { throw error } else { break } }
        guard pcm.frameLength > 0, let daten = pcm.floatChannelData else { break }
        proben.append(contentsOf: UnsafeBufferPointer(start: daten[0], count: Int(pcm.frameLength)))
    }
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
