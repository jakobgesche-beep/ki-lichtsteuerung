// Simulation (nur für Tests: „Gesang --motor --sim“): ein Ton-Gerät ohne Hardware mit 32 Ein- und Ausgängen.
//
// Ein Faden mit Echtzeit-Vorrang (wie der Ton-Faden von Core Audio) ruft alle `puffer` Proben genau die Funktionen
// auf, die live der AUHAL-Rückruf aufruft: Motor.uebernehmen() und Motor.bearbeiten(). So lassen sich ohne X32 prüfen:
// Übergabe der Einstellungen unter Last, Rechenzeit pro Block, verpasste Termine, Wachhund, Anzeige – und mit
// tests/zaehler.c (DYLD_INSERT_LIBRARIES), ob im Ton-Faden Speicher angefordert oder freigegeben wird.
// Eingang: USB-Kanal k (1–16) bekommt eine künstliche Stimme (Grundton mit Obertönen, pro Kanal ein anderer Ton, im
// Sekundentakt lauter und leiser, damit Kompressor und Anzeige arbeiten). Kanäle 17–32 sind exakt still (wie ein
// Kanal, der am X32 nicht geroutet ist).
import CoreAudio
import Foundation

final class Simulation {
    unowned let motor: Motor
    let n: Int
    let rate: Double
    private var laeuft = false
    private let fertig = DispatchSemaphore(value: 0)
    private var faden: Thread?
    private let ausPuffer: [UnsafeMutablePointer<Float>]
    private let ausgabe: UnsafeMutableAudioBufferListPointer
    private var phase = [Double](repeating: 0, count: LINIEN)
    private var probe: UInt64 = 0
    // Zahlen (vom Ton-Faden geschrieben, vom Steuer-Faden nur gelesen)
    var bloecke: UInt64 = 0
    var verpasst: UInt64 = 0
    var langsamsterBlock = 0.0                          // Anteil der Block-Zeit (1 = gerade noch rechtzeitig)
    var haengenSekunden = 0.0                           // Test: Ton-Faden hängt so lange (Wachhund prüfen)
    var lesefehlerSimulieren = false                    // Test: Eingang lässt sich nicht lesen (wie AudioUnitRender-Fehler)
    let ausPegel: UnsafeMutablePointer<Float>           // Test: Effektivwert des letzten Blocks pro Rückweg (was rausgeht)
    let ausHz: UnsafeMutablePointer<Float>              // Test: Grundfrequenz grob aus Nulldurchgängen
    private var zaehlen: (@convention(c) (Int32) -> Void)?
    private var allokationen: (@convention(c) () -> Int)?

    init(motor: Motor, puffer: Int, rate: Double) {
        self.motor = motor
        self.n = puffer
        self.rate = rate
        ausPuffer = (0..<LINIEN).map { _ in
            let p = UnsafeMutablePointer<Float>.allocate(capacity: 4096); p.initialize(repeating: 0, count: 4096); return p
        }
        ausgabe = AudioBufferList.allocate(maximumBuffers: LINIEN)
        ausPegel = .allocate(capacity: LINIEN); ausPegel.initialize(repeating: 0, count: LINIEN)
        ausHz = .allocate(capacity: LINIEN); ausHz.initialize(repeating: 0, count: LINIEN)
        for i in 0..<LINIEN {
            ausgabe[i] = AudioBuffer(mNumberChannels: 1, mDataByteSize: UInt32(n * 4), mData: UnsafeMutableRawPointer(ausPuffer[i]))
        }
        // Zähler aus tests/zaehler.c, falls geladen (sonst bleibt er weg)
        let ueberall = UnsafeMutableRawPointer(bitPattern: -2)            // RTLD_DEFAULT
        if let f = dlsym(ueberall, "gesang_zaehlen") { zaehlen = unsafeBitCast(f, to: (@convention(c) (Int32) -> Void).self) }
        if let f = dlsym(ueberall, "gesang_allokationen") { allokationen = unsafeBitCast(f, to: (@convention(c) () -> Int).self) }
    }

    deinit {
        for p in ausPuffer { p.deallocate() }
        ausPegel.deallocate(); ausHz.deallocate()
        ausgabe.unsafeMutablePointer.deallocate()
    }

    func starten() {
        laeuft = true
        let t = Thread { [unowned self] in self.schleife() }
        t.name = "Gesang-Simulation"
        t.qualityOfService = .userInteractive
        faden = t
        t.start()
    }

    /// Wie AudioOutputUnitStop: kehrt erst zurück, wenn der Faden nicht mehr rechnet.
    func stoppen() {
        guard laeuft else { return }
        laeuft = false
        _ = fertig.wait(timeout: .now() + 10)
    }

    func stand() -> [String: Any] {
        ["sim": ["bloecke": bloecke, "verpasst": verpasst, "langsamster_block": (langsamsterBlock * 1000).rounded() / 1000,
                 "allokationen": allokationen?() ?? -1, "puffer": n,
                 "aus_db": (0..<LINIEN).map { (20 * log10(Double(max(ausPegel[$0], 1e-9))) * 10).rounded() / 10 },
                 "aus_hz": (0..<LINIEN).map { Double(ausHz[$0]).rounded() }] as [String: Any]]
    }

    /// Echtzeit-Vorrang wie der Ton-Faden von Core Audio (Periode = ein Block).
    private func echtzeit() {
        var info = mach_timebase_info_data_t()
        mach_timebase_info(&info)
        func ticks(_ sekunden: Double) -> UInt32 { UInt32(sekunden * 1e9 * Double(info.denom) / Double(info.numer)) }
        let periode = Double(n) / rate
        var politik = thread_time_constraint_policy_data_t(period: ticks(periode), computation: ticks(periode * 0.5),
                                                            constraint: ticks(periode * 0.9), preemptible: 1)
        let anzahl = mach_msg_type_number_t(MemoryLayout<thread_time_constraint_policy_data_t>.size / MemoryLayout<integer_t>.size)
        _ = withUnsafeMutablePointer(to: &politik) { p in
            p.withMemoryRebound(to: integer_t.self, capacity: Int(anzahl)) {
                thread_policy_set(pthread_mach_thread_np(pthread_self()), thread_policy_flavor_t(THREAD_TIME_CONSTRAINT_POLICY), $0, anzahl)
            }
        }
    }

    /// Künstliche Stimme für USB-Kanal `kanal` (1–32) in `p`.
    @inline(__always) private func eingang(_ linie: Int, _ kanal: Int, _ p: UnsafeMutablePointer<Float>) {
        if kanal > 16 { memset(p, 0, n * 4); return }
        let hz = 110.0 * pow(2.0, Double(kanal - 1) / 12.0)
        let schritt = 2.0 * Double.pi * hz / rate
        var ph = phase[linie]
        for i in 0..<n {
            let t = Double(probe &+ UInt64(i)) / rate
            let huelle = 0.15 + 0.35 * (0.5 + 0.5 * sin(2.0 * Double.pi * 0.5 * t))       // −16 … −6 dBFS, 2 s Takt
            let ton = sin(ph) + 0.5 * sin(2 * ph) + 0.33 * sin(3 * ph) + 0.25 * sin(4 * ph)
            p[i] = Float(huelle * ton * 0.48)
            ph += schritt
        }
        phase[linie] = ph.truncatingRemainder(dividingBy: 2.0 * Double.pi)
    }

    private func schleife() {
        echtzeit()
        zaehlen?(1)
        var info = mach_timebase_info_data_t()
        mach_timebase_info(&info)
        let periode = UInt64(Double(n) / rate * 1e9 * Double(info.denom) / Double(info.numer))
        var naechster = mach_absolute_time() &+ periode
        while laeuft {
            mach_wait_until(naechster)
            if haengenSekunden > 0 {                                     // Test: Ton-Faden hängt
                let s = haengenSekunden
                haengenSekunden = 0
                usleep(UInt32(s * 1_000_000))
                naechster = mach_absolute_time() &+ periode
                continue
            }
            let beginn = mach_absolute_time()
            motor.rueckrufe &+= 1
            if lesefehlerSimulieren {                                    // Test: wie ein Fehler von AudioUnitRender
                motor.lesefehler &+= 1
                motor.letzterLesefehler = -10863
                for i in 0..<LINIEN { memset(ausPuffer[i], 0, n * 4) }
                naechster &+= periode
                continue
            }
            motor.uebernehmen()
            for i in 0..<LINIEN where motor.geplant[i] { eingang(i, motor.linien[i].e.eingang, motor.puffer[i]) }
            motor.bearbeiten(n, ausgabe, beginn)
            for i in 0..<LINIEN {
                var summe: Float = 0
                var durchgaenge = 0
                let a = ausPuffer[i]
                for k in 0..<n { summe += a[k] * a[k]; if k > 0 && (a[k - 1] < 0) != (a[k] < 0) { durchgaenge += 1 } }
                ausPegel[i] = (summe / Float(n)).squareRoot()
                ausHz[i] = Float(durchgaenge) / 2 / (Float(n) / Float(rate))
            }
            probe &+= UInt64(n)
            bloecke &+= 1
            let jetzt = mach_absolute_time()
            langsamsterBlock = max(langsamsterBlock, Double(jetzt &- beginn) / Double(periode))
            naechster &+= periode
            if jetzt > naechster {                                       // Termin verpasst: aufholen statt nachrennen
                verpasst &+= 1
                naechster = jetzt &+ periode
            }
        }
        zaehlen?(0)
        fertig.signal()
    }
}
