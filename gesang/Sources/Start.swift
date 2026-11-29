// Starten: Motor mit Web-Server, Selbsttest für den Bau.
import Foundation

/// Der Ton-Motor mit Web-Server. Kehrt nicht zurück.
func motorStarten(ohneGeraet: Bool, simulieren: Bool = false) -> Never {
    signal(SIGPIPE, SIG_IGN)
    // Mehr offene Dateien/Verbindungen erlauben (Standard bei Apps: 256)
    var grenze = rlimit()
    if getrlimit(RLIMIT_NOFILE, &grenze) == 0 {
        grenze.rlim_cur = min(grenze.rlim_max, 4096)
        setrlimit(RLIMIT_NOFILE, &grenze)
    }
    // Während der Motor läuft: kein Leerlauf-Schlaf, kein Ausbremsen im Hintergrund, genaue Zeitgeber
    motorAktivitaet = ProcessInfo.processInfo.beginActivity(options: [.userInitiated, .latencyCritical],
                                                             reason: "Gesang bearbeitet Ton für das X32")
    let motor = Motor()
    let server = Server(motor: motor)
    motor.loslegen(ohneGeraet: ohneGeraet, simulieren: simulieren)
    motor.warteschlange.async { server.starten() }
    gehalten = (motor, server)
    // SIGTERM (zum Beispiel vom Fenster beim Beenden): sauber beenden statt sofort weg
    signal(SIGTERM, SIG_IGN)
    let ende = DispatchSource.makeSignalSource(signal: SIGTERM, queue: motor.warteschlange)
    ende.setEventHandler { motor.absichtlichBeenden() }
    ende.resume()
    beendenSignal = ende
    dispatchMain()
}

var gehalten: (Motor, Server)?
var motorAktivitaet: NSObjectProtocol?
var beendenSignal: DispatchSourceSignal?

/// Für den Bau (CI): Kette mit allen Presets, Fallback, Web-Server ohne Ton-Gerät.
func selbsttest() -> Int32 {
    func fehler(_ text: String) -> Int32 {
        FileHandle.standardError.write("Selbsttest: \(text)\n".data(using: .utf8)!)
        return 1
    }
    // 1. Jedes Preset: 2 s Ton (Akkord + Rauschen), nichts Unsinniges, nichts über der Decke
    let rate = 48000.0
    let n = Int(rate * 2)
    let ton = UnsafeMutablePointer<Float>.allocate(capacity: n)
    defer { ton.deallocate() }
    var namen = linienPresets.map { $0.name }
    namen.append("Neutral")
    for name in namen {
        guard var l = presetAnwenden(name, auf: Linie()) else { return fehler("Preset \(name) fehlt") }
        l.an = true
        let kette = LinienKette(rate: rate)
        kette.anwenden(l)
        for i in 0..<n {
            let t = Double(i) / rate
            ton[i] = Float(0.3 * sin(2 * .pi * 220 * t) + 0.2 * sin(2 * .pi * 330 * t) + 0.05 * Double.random(in: -1...1))
        }
        var start = 0
        while start < n { kette.verarbeite(ton + start, anzahl: min(64, n - start)); start += 64 }
        for i in 0..<n where !ton[i].isFinite || abs(ton[i]) > 0.9 { return fehler("Preset \(name): Ausgang kaputt bei \(i)") }
        if kette.fehlerGesamt > 0 { return fehler("Preset \(name): \(kette.fehlerGesamt) Stations-Fehler") }
    }
    // 2. Fallback: kaputte Station wird ausgelassen, die Linie läuft weiter
    var l = presetAnwenden("Lead-Gesang Frau", auf: Linie())!
    l.an = true
    let kette = LinienKette(rate: rate)
    kette.anwenden(l)
    kette.testFehler = 1 << Station.eq.rawValue
    for i in 0..<640 { ton[i] = Float(0.3 * sin(Double(i) * 0.05)) }
    for b in 0..<10 { kette.verarbeite(ton + b * 64, anzahl: 64) }
    guard kette.ausgelassen[Station.eq.rawValue], !kette.cleanWegenFehler, (0..<640).allSatisfy({ ton[$0].isFinite }) else {
        return fehler("Fallback: EQ wurde nicht ausgelassen")
    }
    // 3. Web-Server ohne Gerät
    setenv("GESANG_PORT", "18771", 1)
    let ordner = FileManager.default.temporaryDirectory.appendingPathComponent("gesang-selbsttest-\(getpid())")
    setenv("GESANG_DATEN", ordner.path, 1)
    let motor = Motor()
    let server = Server(motor: motor)
    motor.loslegen(ohneGeraet: true)
    motor.warteschlange.async { server.starten() }
    gehalten = (motor, server)
    Thread.sleep(forTimeInterval: 0.5)
    let warte = DispatchSemaphore(value: 0)
    var zustand = ""
    URLSession.shared.dataTask(with: URL(string: "http://127.0.0.1:18771/api/stand")!) { daten, _, _ in
        if let d = daten, let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any] { zustand = j["zustand"] as? String ?? "" }
        warte.signal()
    }.resume()
    _ = warte.wait(timeout: .now() + 5)
    try? FileManager.default.removeItem(at: ordner)
    guard zustand == "ohne_geraet" else { return fehler("Web-Server antwortet nicht (\(zustand))") }
    print("Selbsttest bestanden")
    return 0
}
