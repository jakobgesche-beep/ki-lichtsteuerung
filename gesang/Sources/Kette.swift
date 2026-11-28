// Die Bearbeitung eines Kanals (Linie), Block für Block, Station für Station:
//
//   Eingang → Low-Cut → EQ (6 Bänder) → High-Cut → Kompressor → De-Esser → Tonhöhe → Ausgang → [Limiter]
//
// Wachen (Fallback):
//   Station   Nach jeder Station wird der Block geprüft: Unsinn (NaN/unendlich), absurder Pegel (über +24 dBFS),
//             Gleichspannung, zu viel Rechenzeit. Fällt eine Station auf, wird sie ausgelassen (der Block von vorher
//             gilt), ihr Zustand zurückgesetzt und gemeldet. Wieder an nur von Hand („Erneut versuchen“).
//   Linie     3 Stations-Fehler in 10 s oder ein kaputter Ausgang: Die Linie läuft CLEAN (unbearbeitet, nur
//             gegen Übersteuern gesichert), mit großer Meldung.
// Im Ton-Thread: keine Speicher-Anforderung, keine Sperren, keine Ausgaben.
import Foundation

let ln10durch20 = log(10.0) / 20.0
@inline(__always) func dbZuFaktor(_ db: Double) -> Double { exp(db * ln10durch20) }
@inline(__always) func faktorZuDb(_ x: Double) -> Double { 20.0 * log10(max(x, 1e-9)) }

/// Filter zweiter Ordnung nach dem „Audio EQ Cookbook“ (Robert Bristow-Johnson). Zustand in Double.
struct Biquad {
    var b0 = 1.0, b1 = 0.0, b2 = 0.0, a1 = 0.0, a2 = 0.0
    var z1 = 0.0, z2 = 0.0

    enum Art: String { case hochpass, tiefpass, glocke, tief, hoch }

    mutating func setze(_ art: Art, hz: Double, db: Double, q: Double, rate: Double) {
        let f = min(max(hz, 10.0), rate * 0.45)
        let w0 = 2.0 * Double.pi * f / rate
        let cw = cos(w0), sw = sin(w0)
        let qq = max(q, 0.1)
        let A = pow(10.0, db / 40.0)
        var n0 = 1.0, n1 = 0.0, n2 = 0.0, d0 = 1.0, d1 = 0.0, d2 = 0.0
        switch art {
        case .hochpass:
            let alpha = sw / (2.0 * qq)
            n0 = (1 + cw) / 2; n1 = -(1 + cw); n2 = (1 + cw) / 2
            d0 = 1 + alpha; d1 = -2 * cw; d2 = 1 - alpha
        case .tiefpass:
            let alpha = sw / (2.0 * qq)
            n0 = (1 - cw) / 2; n1 = 1 - cw; n2 = (1 - cw) / 2
            d0 = 1 + alpha; d1 = -2 * cw; d2 = 1 - alpha
        case .glocke:
            let alpha = sw / (2.0 * qq)
            n0 = 1 + alpha * A; n1 = -2 * cw; n2 = 1 - alpha * A
            d0 = 1 + alpha / A; d1 = -2 * cw; d2 = 1 - alpha / A
        case .tief:
            let alpha = sw / 2.0 * sqrt((A + 1 / A) * (1 / max(qq, 0.3) - 1) + 2)   // q = Steilheit S
            let s = 2 * sqrt(A) * alpha
            n0 = A * ((A + 1) - (A - 1) * cw + s); n1 = 2 * A * ((A - 1) - (A + 1) * cw); n2 = A * ((A + 1) - (A - 1) * cw - s)
            d0 = (A + 1) + (A - 1) * cw + s; d1 = -2 * ((A - 1) + (A + 1) * cw); d2 = (A + 1) + (A - 1) * cw - s
        case .hoch:
            let alpha = sw / 2.0 * sqrt((A + 1 / A) * (1 / max(qq, 0.3) - 1) + 2)
            let s = 2 * sqrt(A) * alpha
            n0 = A * ((A + 1) + (A - 1) * cw + s); n1 = -2 * A * ((A - 1) + (A + 1) * cw); n2 = A * ((A + 1) + (A - 1) * cw - s)
            d0 = (A + 1) - (A - 1) * cw + s; d1 = 2 * ((A - 1) - (A + 1) * cw); d2 = (A + 1) - (A - 1) * cw - s
        }
        b0 = n0 / d0; b1 = n1 / d0; b2 = n2 / d0; a1 = d1 / d0; a2 = d2 / d0
    }

    @inline(__always) mutating func schritt(_ x: Double) -> Double {
        let y = b0 * x + z1                    // Transposed Direct Form II
        z1 = b1 * x - a1 * y + z2
        z2 = b2 * x - a2 * y
        return y
    }

    mutating func block(_ p: UnsafeMutablePointer<Float>, _ n: Int) {
        for i in 0..<n { p[i] = Float(schritt(Double(p[i]))) }
    }

    mutating func leeren() { z1 = 0; z2 = 0 }
}

/// Kompressor mit weichem Knie (6 dB), Spitzen-Erkennung, Attack/Release im dB-Bereich.
struct Kompressor {
    var schwelleDb = -20.0, verhaeltnis = 3.0, aufholenDb = 3.0
    var attack = 0.0, release = 0.0
    var reduktion = 0.0                        // dB, ≤ 0
    var tiefste = 0.0                          // Anzeige: stärkste Reduktion, klingt mit 20 dB/s ab
    var anzeigeFall = 0.0
    let knie = 6.0

    mutating func setze(schwelleDb: Double, verhaeltnis: Double, attackMs: Double, releaseMs: Double, aufholenDb: Double, rate: Double) {
        self.schwelleDb = schwelleDb; self.verhaeltnis = max(1.0, verhaeltnis); self.aufholenDb = aufholenDb
        attack = exp(-1.0 / (max(attackMs, 0.1) * 0.001 * rate))
        release = exp(-1.0 / (max(releaseMs, 1.0) * 0.001 * rate))
        anzeigeFall = 20.0 / rate
    }

    @inline(__always) mutating func schritt(_ x: Double) -> Double {
        let pegel = faktorZuDb(abs(x))
        let ueber = pegel - schwelleDb
        var ziel = 0.0
        if 2 * ueber >= knie {
            ziel = (schwelleDb + ueber / verhaeltnis) - pegel
        } else if 2 * ueber > -knie {
            let t = ueber + knie / 2
            ziel = (1.0 / verhaeltnis - 1.0) * t * t / (2 * knie)
        }
        let k = ziel < reduktion ? attack : release
        reduktion = k * reduktion + (1 - k) * ziel
        tiefste = min(reduktion, tiefste + anzeigeFall)
        return x * dbZuFaktor(reduktion + aufholenDb)
    }

    mutating func block(_ p: UnsafeMutablePointer<Float>, _ n: Int) {
        for i in 0..<n { p[i] = Float(schritt(Double(p[i]))) }
    }

    mutating func leeren() { reduktion = 0; tiefste = 0 }
}

/// De-Esser: nur die Höhen (ab etwa 6 kHz) werden leiser, wenn dort ein scharfes S ist (geteiltes Band).
struct DeEsser {
    var band = Biquad()
    var huelle = 0.0
    var schwelleDb = -30.0, maxDb = 6.0
    var attack = 0.0, release = 0.0
    var reduktion = 0.0, tiefste = 0.0
    var anzeigeFall = 0.0

    mutating func setze(hz: Double, schwelleDb: Double, maxDb: Double, rate: Double) {
        band.setze(.hochpass, hz: hz, db: 0, q: 0.707, rate: rate)
        self.schwelleDb = schwelleDb; self.maxDb = max(0, maxDb)
        attack = exp(-1.0 / (0.0005 * rate))
        release = exp(-1.0 / (0.06 * rate))
        anzeigeFall = 20.0 / rate
    }

    @inline(__always) mutating func schritt(_ x: Double) -> Double {
        let hoch = band.schritt(x)
        let betrag = abs(hoch)
        huelle = betrag > huelle ? attack * huelle + (1 - attack) * betrag : release * huelle + (1 - release) * betrag
        let ueber = faktorZuDb(huelle) - schwelleDb
        reduktion = ueber > 0 ? -min(maxDb, ueber * 0.75) : 0          // 4:1, höchstens maxDb
        tiefste = min(reduktion, tiefste + anzeigeFall)
        return x + (dbZuFaktor(reduktion) - 1.0) * hoch
    }

    mutating func block(_ p: UnsafeMutablePointer<Float>, _ n: Int) {
        for i in 0..<n { p[i] = Float(schritt(Double(p[i]))) }
    }

    mutating func leeren() { band.leeren(); huelle = 0; reduktion = 0; tiefste = 0 }
}

/// Limiter mit 1,5 ms Vorausschau: kein Ausschlag über die Decke.
final class Limiter {
    var decke = 0.89
    let vorausMax = 256
    var voraus = 72
    let verzoegerung: UnsafeMutablePointer<Double>
    let noetig: UnsafeMutablePointer<Double>
    var pos = 0
    var verstaerkung = 1.0
    var attack = 0.0, release = 0.0
    var reduktion = 0.0, tiefste = 0.0
    var anzeigeFall = 0.0

    init() {
        verzoegerung = .allocate(capacity: vorausMax); verzoegerung.initialize(repeating: 0, count: vorausMax)
        noetig = .allocate(capacity: vorausMax); noetig.initialize(repeating: 1, count: vorausMax)
    }
    deinit { verzoegerung.deallocate(); noetig.deallocate() }

    func setze(deckeDb: Double, rate: Double) {
        decke = dbZuFaktor(min(deckeDb, 0))
        let neu = min(vorausMax, max(8, Int(0.0015 * rate)))
        if neu != voraus { voraus = neu; pos = 0 }
        attack = exp(-4.0 / Double(voraus))
        release = exp(-1.0 / (0.08 * rate))
        anzeigeFall = 20.0 / rate
    }

    @inline(__always) func schritt(_ x: Double) -> Double {
        verzoegerung[pos] = x
        noetig[pos] = abs(x) > decke ? decke / abs(x) : 1.0
        pos = (pos + 1) % voraus
        var minimum = 1.0
        for i in 0..<voraus where noetig[i] < minimum { minimum = noetig[i] }
        let k = minimum < verstaerkung ? attack : release
        verstaerkung = k * verstaerkung + (1 - k) * minimum
        let y = verzoegerung[pos] * verstaerkung
        reduktion = faktorZuDb(verstaerkung)
        tiefste = min(reduktion, tiefste + anzeigeFall)
        return max(-decke, min(decke, y))
    }

    func block(_ p: UnsafeMutablePointer<Float>, _ n: Int) {
        for i in 0..<n { p[i] = Float(schritt(Double(p[i]))) }
    }

    /// Verzögerung in Proben (die Leitung ist `voraus` lang, gelesen wird die älteste Probe)
    var latenz: Int { voraus - 1 }

    func leeren() {
        for i in 0..<vorausMax { verzoegerung[i] = 0; noetig[i] = 1 }
        verstaerkung = 1; reduktion = 0; tiefste = 0
    }
}

/// Pegel für die Anzeige: Spitze in dB, fällt 20 dB pro Sekunde.
struct Pegel {
    var spitzeDb = -120.0
    var fall = 0.0
    mutating func setzeRate(_ rate: Double) { fall = 20.0 / rate }
    mutating func block(_ p: UnsafeMutablePointer<Float>, _ n: Int) {
        var m: Float = 0
        for i in 0..<n { m = max(m, abs(p[i])) }
        let db = faktorZuDb(Double(m))
        spitzeDb = db > spitzeDb ? db : max(-120.0, spitzeDb - fall * Double(n))
    }
}

enum Station: Int, CaseIterable {
    case eingang, lowcut, eq, highcut, komp, deesser, tonhoehe, ausgang
    var name: String {
        ["Eingang", "Low-Cut", "EQ", "High-Cut", "Kompressor", "De-Esser", "Tonhöhe", "Ausgang"][rawValue]
    }
    var schluessel: String {
        ["eingang", "lowcut", "eq", "highcut", "komp", "deesser", "tonhoehe", "ausgang"][rawValue]
    }
    static let alle: [Station] = Station.allCases          // einmal angelegt (allCases legt jedes Mal neu an)
}

/// Eine Linie: ein Kanal mit Kette, Wachen und Anzeige-Werten.
final class LinienKette {
    let rate: Double
    var e = Linie()
    var lowcut = (Biquad(), Biquad())
    var baender = [Biquad](repeating: Biquad(), count: 6)
    var highcut = (Biquad(), Biquad())
    var komp = Kompressor()
    var deesser = DeEsser()
    let limiter = Limiter()
    let tonhoehe: Tonhoehe
    var ein = Pegel(), aus = Pegel()
    var eingangsFaktor = 1.0, ausgangsFaktor = 1.0
    var nass = 1.0, laut = 1.0
    var rampe = 0.0

    // Wachen
    let anzahlStationen = Station.alle.count
    let ausgelassen: UnsafeMutablePointer<Bool>          // Station ausgelassen (bis „Erneut versuchen“)
    let stationsFehler: UnsafeMutablePointer<Int>
    let langsam: UnsafeMutablePointer<Int>               // Blöcke in Folge mit zu viel Rechenzeit
    let gleichspannung: UnsafeMutablePointer<Int>        // Blöcke in Folge nur auf einer Seite
    var fehlerZeiten = (-99.0, -99.0, -99.0)            // die letzten drei Stations-Fehler (Sekunden)
    var zeit = 0.0
    var cleanWegenFehler = false
    var letzterFehler = -1                               // Station (rawValue) des letzten Fehlers
    var fehlerGesamt = 0
    var testFehler = 0                                   // nur für Tests: Bit s = Station s rechnet Unsinn
    let maxBlock = 4096
    let roh: UnsafeMutablePointer<Float>                 // Eingang, unbearbeitet
    let vorher: UnsafeMutablePointer<Float>              // Block vor der Station (für das Auslassen)
    var tick = 0.0

    init(rate: Double) {
        self.rate = rate
        tonhoehe = Tonhoehe(rate: rate)
        roh = .allocate(capacity: maxBlock); roh.initialize(repeating: 0, count: maxBlock)
        vorher = .allocate(capacity: maxBlock); vorher.initialize(repeating: 0, count: maxBlock)
        ausgelassen = .allocate(capacity: anzahlStationen); ausgelassen.initialize(repeating: false, count: anzahlStationen)
        stationsFehler = .allocate(capacity: anzahlStationen); stationsFehler.initialize(repeating: 0, count: anzahlStationen)
        langsam = .allocate(capacity: anzahlStationen); langsam.initialize(repeating: 0, count: anzahlStationen)
        gleichspannung = .allocate(capacity: anzahlStationen); gleichspannung.initialize(repeating: 0, count: anzahlStationen)
        ein.setzeRate(rate); aus.setzeRate(rate)
        rampe = 1.0 / (0.01 * rate)
        var info = mach_timebase_info_data_t()
        mach_timebase_info(&info)
        tick = Double(info.numer) / Double(info.denom) * 1e-9
        anwenden(e)
    }

    deinit {
        roh.deallocate(); vorher.deallocate(); ausgelassen.deallocate(); stationsFehler.deallocate()
        langsam.deallocate(); gleichspannung.deallocate()
    }

    /// Neue Einstellungen (im Ton-Thread aufgerufen: hier wird nichts angefordert).
    func anwenden(_ neu: Linie) {
        e = neu
        eingangsFaktor = dbZuFaktor(neu.eingang_db)
        ausgangsFaktor = dbZuFaktor(neu.ausgang_db)
        if neu.lowcut_steil >= 24 {
            lowcut.0.setze(.hochpass, hz: neu.lowcut_hz, db: 0, q: 0.541, rate: rate)
            lowcut.1.setze(.hochpass, hz: neu.lowcut_hz, db: 0, q: 1.307, rate: rate)
        } else {
            lowcut.0.setze(.hochpass, hz: neu.lowcut_hz, db: 0, q: 0.707, rate: rate)
        }
        for i in 0..<min(6, neu.baender.count) {
            let b = neu.baender[i]
            baender[i].setze(Biquad.Art(rawValue: b.art) ?? .glocke, hz: b.hz, db: b.db, q: b.q, rate: rate)
        }
        highcut.0.setze(.tiefpass, hz: neu.highcut_hz, db: 0, q: 0.541, rate: rate)
        highcut.1.setze(.tiefpass, hz: neu.highcut_hz, db: 0, q: 1.307, rate: rate)
        komp.setze(schwelleDb: neu.komp_schwelle_db, verhaeltnis: neu.komp_verhaeltnis, attackMs: neu.komp_attack_ms,
                   releaseMs: neu.komp_release_ms, aufholenDb: neu.komp_aufholen_db, rate: rate)
        deesser.setze(hz: neu.deesser_hz, schwelleDb: neu.deesser_schwelle_db, maxDb: neu.deesser_max_db, rate: rate)
        limiter.setze(deckeDb: neu.limiter_db, rate: rate)
        tonhoehe.setze(an: neu.tonhoehe_an, tonart: neu.tonhoehe_tonart, skala: neu.tonhoehe_skala,
                       staerke: neu.tonhoehe_staerke, tempoMs: neu.tonhoehe_tempo_ms)
    }

    func stationLeeren(_ s: Station) {
        switch s {
        case .lowcut: lowcut.0.leeren(); lowcut.1.leeren()
        case .eq: for i in 0..<6 { baender[i].leeren() }
        case .highcut: highcut.0.leeren(); highcut.1.leeren()
        case .komp: komp.leeren()
        case .deesser: deesser.leeren()
        case .tonhoehe: tonhoehe.leeren()
        default: break
        }
    }

    /// „Erneut versuchen“: ausgelassene Stationen und CLEAN wegen Fehler zurücksetzen (nicht im Ton-Thread nötig).
    func erneutVersuchen() {
        for i in 0..<anzahlStationen { ausgelassen[i] = false; langsam[i] = 0; gleichspannung[i] = 0 }
        cleanWegenFehler = false
        fehlerZeiten = (-99, -99, -99)
        letzterFehler = -1
    }

    func istAn(_ s: Station) -> Bool {
        switch s {
        case .eingang, .ausgang: return true
        case .lowcut: return e.lowcut_an
        case .eq: return e.baender.contains { $0.an && $0.db != 0 }
        case .highcut: return e.highcut_an
        case .komp: return e.komp_an
        case .deesser: return e.deesser_an
        case .tonhoehe: return e.tonhoehe_an || tonhoehe.mischung > 0
        }
    }

    private func rechne(_ s: Station, _ p: UnsafeMutablePointer<Float>, _ n: Int) {
        switch s {
        case .eingang:
            let f = Float(eingangsFaktor)
            for i in 0..<n { p[i] *= f }
        case .lowcut:
            lowcut.0.block(p, n)
            if e.lowcut_steil >= 24 { lowcut.1.block(p, n) }
        case .eq:
            for b in 0..<6 where e.baender[b].an && e.baender[b].db != 0 { baender[b].block(p, n) }
        case .highcut:
            highcut.0.block(p, n); highcut.1.block(p, n)
        case .komp:
            komp.block(p, n)
        case .deesser:
            deesser.block(p, n)
        case .tonhoehe:
            for i in 0..<n { p[i] = Float(tonhoehe.schritt(Double(p[i]))) }
        case .ausgang:
            let f = Float(ausgangsFaktor)
            for i in 0..<n { p[i] *= f }
        }
        if (testFehler >> s.rawValue) & 1 == 1 { p[0] = .nan }
    }

    /// Ist der Block nach einer Station in Ordnung?
    private func pruefe(_ s: Station, _ p: UnsafeMutablePointer<Float>, _ n: Int) -> Bool {
        var groesste: Float = 0
        var positiv = 0, negativ = 0
        for i in 0..<n {
            let v = p[i]
            if !v.isFinite { return false }
            groesste = max(groesste, abs(v))
            if v > 0.05 { positiv += 1 } else if v < -0.05 { negativ += 1 }
        }
        if groesste > 16 { return false }                          // über +24 dBFS: da ist etwas aus dem Ruder
        // Gleichspannung: 20 Blöcke in Folge nur auf einer Seite (kein echter Ton bleibt so lange einseitig)
        if (positiv == n || negativ == n) && n > 0 {
            gleichspannung[s.rawValue] += 1
            if gleichspannung[s.rawValue] >= 20 { gleichspannung[s.rawValue] = 0; return false }
        } else {
            gleichspannung[s.rawValue] = 0
        }
        return true
    }

    private func stationsFehlerMelden(_ s: Station) {
        ausgelassen[s.rawValue] = true
        stationsFehler[s.rawValue] += 1
        fehlerGesamt += 1
        letzterFehler = s.rawValue
        stationLeeren(s)
        fehlerZeiten = (fehlerZeiten.1, fehlerZeiten.2, zeit)
        if zeit - fehlerZeiten.0 <= 10 { cleanWegenFehler = true }  // 3 Fehler in 10 s
    }

    /// Ein Block: `p` enthält den Eingang und bekommt den Ausgang.
    func verarbeite(_ p: UnsafeMutablePointer<Float>, anzahl: Int) {
        let n = min(anzahl, maxBlock)
        zeit += Double(n) / rate
        roh.update(from: p, count: n)
        ein.block(p, n)
        let budget = Double(n) / rate
        let zielLaut = (e.stumm || !e.an) ? 0.0 : 1.0
        if e.clean || cleanWegenFehler {
            // CLEAN: unbearbeitet, nur gegen Übersteuern gesichert (−1 dBFS)
            for i in 0..<n {
                laut += laut < zielLaut ? min(rampe, zielLaut - laut) : -min(rampe, laut - zielLaut)
                p[i] = max(-0.89, min(0.89, roh[i] * Float(laut)))
            }
            aus.block(p, n)
            return
        }
        for s in Station.alle where istAn(s) && !ausgelassen[s.rawValue] {
            vorher.update(from: p, count: n)
            let beginn = mach_absolute_time()
            rechne(s, p, n)
            let dauer = Double(mach_absolute_time() - beginn) * tick
            var gut = pruefe(s, p, n)
            if dauer > 0.5 * budget {
                langsam[s.rawValue] += 1
                if langsam[s.rawValue] >= 5 { gut = false }          // 5 Blöcke in Folge zu langsam
            } else {
                langsam[s.rawValue] = 0
            }
            if !gut {
                p.update(from: vorher, count: n)                     // diese Station auslassen
                stationsFehlerMelden(s)
                if cleanWegenFehler {
                    for i in 0..<n { p[i] = max(-0.89, min(0.89, roh[i] * Float(laut))) }
                    aus.block(p, n)
                    return
                }
            }
        }
        // „Effekte aus“ weich überblenden, Stumm, dann immer der Limiter
        let zielNass = e.bypass ? 0.0 : 1.0
        for i in 0..<n {
            nass += nass < zielNass ? min(rampe, zielNass - nass) : -min(rampe, nass - zielNass)
            laut += laut < zielLaut ? min(rampe, zielLaut - laut) : -min(rampe, laut - zielLaut)
            p[i] = Float((Double(p[i]) * nass + Double(roh[i]) * (1 - nass)) * laut)
        }
        limiter.block(p, n)
        for i in 0..<n where !p[i].isFinite {
            // Der Ausgang selbst ist kaputt (sollte nie passieren): sofort CLEAN
            cleanWegenFehler = true
            fehlerGesamt += 1
            for j in 0..<n { p[j] = max(-0.89, min(0.89, roh[j] * Float(laut))) }
            break
        }
        aus.block(p, n)
    }

    var verzoegerung: Int { (e.clean || cleanWegenFehler) ? 0 : limiter.latenz + tonhoehe.verzoegerung }

    /// Was die Anzeige über diese Linie wissen muss (vom Steuer-Thread; liest nur, `l` ist dessen Fassung).
    func stand(_ l: Linie) -> [String: Any] {
        var weg: [String] = []
        for s in Station.alle where ausgelassen[s.rawValue] { weg.append(s.name) }
        let zustand: String
        if !l.an { zustand = "aus" }
        else if cleanWegenFehler { zustand = "clean_fehler" }
        else if l.clean { zustand = "clean" }
        else if !weg.isEmpty { zustand = "ausgelassen" }
        else if l.stumm { zustand = "stumm" }
        else if l.bypass { zustand = "bypass" }
        else { zustand = "ok" }
        var d: [String: Any] = [
            "zustand": zustand, "ausgelassen": weg, "fehler": fehlerGesamt,
            "ein_db": (ein.spitzeDb * 10).rounded() / 10, "aus_db": (aus.spitzeDb * 10).rounded() / 10,
            "komp_db": (komp.tiefste * 10).rounded() / 10, "deesser_db": (deesser.tiefste * 10).rounded() / 10,
            "limiter_db": (limiter.tiefste * 10).rounded() / 10,
            "verzoegerung_ms": (Double((l.clean || cleanWegenFehler) ? 0 : limiter.latenz + tonhoehe.verzoegerung) / rate * 10000).rounded() / 10,
        ]
        if l.tonhoehe_an {
            let t = tonhoehe.anzeige
            d["ton"] = t.ton; d["ton_cent"] = (t.cent).rounded(); d["korrektur_cent"] = (t.korrekturCent).rounded()
        }
        if letzterFehler >= 0 { d["letzter_fehler"] = Station(rawValue: letzterFehler)!.name }
        return d
    }
}
