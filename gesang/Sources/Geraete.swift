// Ton-Geräte des Macs (Core Audio): Name, Ein- und Ausgänge, Abtastrate.
import CoreAudio
import Foundation

struct Geraet {
    let id: AudioDeviceID
    let name: String
    let eingaenge: Int
    let ausgaenge: Int
    let rate: Double
}

private func adresse(_ selektor: AudioObjectPropertySelector, _ bereich: AudioObjectPropertyScope = kAudioObjectPropertyScopeGlobal)
    -> AudioObjectPropertyAddress {
    AudioObjectPropertyAddress(mSelector: selektor, mScope: bereich, mElement: kAudioObjectPropertyElementMain)
}

private func geraeteName(_ id: AudioDeviceID) -> String {
    var a = adresse(kAudioObjectPropertyName)
    var name: Unmanaged<CFString>?
    var groesse = UInt32(MemoryLayout<Unmanaged<CFString>?>.size)
    guard AudioObjectGetPropertyData(id, &a, 0, nil, &groesse, &name) == noErr, let n = name else { return "?" }
    return n.takeRetainedValue() as String
}

private func kanalzahl(_ id: AudioDeviceID, eingang: Bool) -> Int {
    var a = adresse(kAudioDevicePropertyStreamConfiguration,
                    eingang ? kAudioObjectPropertyScopeInput : kAudioObjectPropertyScopeOutput)
    var groesse: UInt32 = 0
    guard AudioObjectGetPropertyDataSize(id, &a, 0, nil, &groesse) == noErr, groesse > 0 else { return 0 }
    let speicher = UnsafeMutableRawPointer.allocate(byteCount: Int(groesse), alignment: 16)
    defer { speicher.deallocate() }
    guard AudioObjectGetPropertyData(id, &a, 0, nil, &groesse, speicher) == noErr else { return 0 }
    let liste = UnsafeMutableAudioBufferListPointer(speicher.assumingMemoryBound(to: AudioBufferList.self))
    return liste.reduce(0) { $0 + Int($1.mNumberChannels) }
}

func abtastrate(_ id: AudioDeviceID) -> Double {
    var a = adresse(kAudioDevicePropertyNominalSampleRate)
    var rate: Float64 = 0
    var groesse = UInt32(MemoryLayout<Float64>.size)
    guard AudioObjectGetPropertyData(id, &a, 0, nil, &groesse, &rate) == noErr else { return 0 }
    return rate
}

func alleGeraete() -> [Geraet] {
    var a = adresse(kAudioHardwarePropertyDevices)
    var groesse: UInt32 = 0
    guard AudioObjectGetPropertyDataSize(AudioObjectID(kAudioObjectSystemObject), &a, 0, nil, &groesse) == noErr else { return [] }
    var ids = [AudioDeviceID](repeating: 0, count: Int(groesse) / MemoryLayout<AudioDeviceID>.size)
    guard AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &a, 0, nil, &groesse, &ids) == noErr else { return [] }
    return ids.map { Geraet(id: $0, name: geraeteName($0), eingaenge: kanalzahl($0, eingang: true),
                            ausgaenge: kanalzahl($0, eingang: false), rate: abtastrate($0)) }
}

/// Das Gerät, dessen Name den gesuchten Text enthält und Ein- und Ausgänge hat (X32: „X-USB“).
func findeGeraet(_ suche: String) -> Geraet? {
    let s = suche.lowercased()
    let alle = alleGeraete().filter { $0.eingaenge > 0 && $0.ausgaenge > 0 }
    return alle.first { $0.name.lowercased() == s } ?? alle.first { $0.name.lowercased().contains(s) }
}

func geraeteAusgeben() {
    let liste = alleGeraete().map { ["name": $0.name, "eingaenge": $0.eingaenge, "ausgaenge": $0.ausgaenge, "rate": $0.rate] as [String: Any] }
    if let daten = try? JSONSerialization.data(withJSONObject: liste, options: [.sortedKeys]) {
        print(String(data: daten, encoding: .utf8)!)
    }
}
