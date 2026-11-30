// Die Bearbeitung eines Kanals (Linie), Block für Block, Station für Station:
//
//   Eingang → Low-Cut → EQ (6 Bänder) → High-Cut → Kompressor → De-Esser → Tonhöhe → Ausgang → [Limiter]
//
// Wachen (Fallback):
//   Station   Nach jeder Station wird der Block geprüft: Unsinn (NaN/unendlich), absurder Pegel (über +24 dBFS),
//             Gleichspannung, die die Station selbst erzeugt (0,3 s lang), zu viel Rechenzeit. Fällt eine Station auf,
//             wird sie ausgelassen (der Block von vorher gilt), ihr Zustand zurückgesetzt und gemeldet. Wieder an nur
//             von Hand („Erneut versuchen“). Eingang und Ausgang sind reine Verstärkung und werden nicht geprüft.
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
            // q = Steilheit S, nur 0,3…1 (über 1 wird die Wurzel bei großer Verstärkung negativ → Unsinn; S = 1 ist die
            // steilste Kurve ohne Überhöhung)
            let alpha = sw / 2.0 * sqrt((A + 1 / A) * (1 / min(max(qq, 0.3), 1.0) - 1) + 2)
            let s = 2 * sqrt(A) * alpha
            n0 = A * ((A + 1) - (A - 1) * cw + s); n1 = 2 * A * ((A - 1) - (A + 1) * cw); n2 = A * ((A + 1) - (A - 1) * cw - s)
            d0 = (A + 1) + (A - 1) * cw + s; d1 = -2 * ((A - 1) + (A + 1) * cw); d2 = (A + 1) + (A - 1) * cw - s
        case .hoch:
            let alpha = sw / 2.0 * sqrt((A + 1 / A) * (1 / min(max(qq, 0.3), 1.0) - 1) + 2)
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
    var aufholenZiel = 3.0                     // Aufholen gleitet dorthin (Verstellen knackt nicht)
    var glatt = 0.0
    var attack = 0.0, release = 0.0
    var reduktion = 0.0                        // dB, ≤ 0
    var tiefste = 0.0                          // Anzeige: stärkste Reduktion, klingt mit 20 dB/s ab
    var anzeigeFall = 0.0
    let knie = 6.0

    mutating func setze(schwelleDb: Double, verhaeltnis: Double, attackMs: Double, releaseMs: Double, aufholenDb: Double, rate: Double) {
        self.schwelleDb = schwelleDb; self.verhaeltnis = max(1.0, verhaeltnis); self.aufholenZiel = aufholenDb
        glatt = 1.0 - exp(-1.0 / (0.005 * rate))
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
        aufholenDb += (aufholenZiel - aufholenDb) * glatt
        return x * dbZuFaktor(reduktion + aufholenDb)
    }

    mutating func block(_ p: UnsafeMutablePointer<Float>, _ n: Int) {
        for i in 0..<n { p[i] = Float(schritt(Double(p[i]))) }
    }

    mutating func leeren() { reduktion = 0; tiefste = 0; aufholenDb = aufholenZiel }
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
    case eingang, lowcut, eq, highcut, komp, deesser, tonhoehe, echo, hall, ausgang
    var name: String {
        ["Eingang", "Low-Cut", "EQ", "High-Cut", "Kompressor", "De-Esser", "Tonhöhe", "Echo", "Hall", "Ausgang"][rawValue]
    }
    var schluessel: String {
        ["eingang", "lowcut", "eq", "highcut", "komp", "deesser", "tonhoehe", "echo", "hall", "ausgang"][rawValue]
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
    let echo: Echo
    let hall: Hall
    let tonhoehe: Tonhoehe
    var ein = Pegel(), aus = Pegel()
    var eingangsFaktor = 1.0, ausgangsFaktor = 1.0      // Ziel (aus den Einstellungen)
    var eingangIst = 1.0, ausgangIst = 1.0              // gleitet zum Ziel (Verstellen knackt nicht)
    var glatt = 0.0                                     // Gleiten: 5 ms Zeitkonstante
    var nass = 1.0, laut = 1.0
    var sauber = 0.0                                    // „Clean“ von Hand, weich überblendet (1 = ganz clean)
    var rampe = 0.0
    let mischung: UnsafeMutablePointer<Double>          // pro Station: 0 = aus, 1 = an (10 ms weich ein/aus)
    // Einpegeln: Effektivwert und Spitze des ROHEN Eingangs (vor „Eingang“) je 50 ms in einem Ring. Der Ton-Faden
    // schreibt und zählt `ringZahl` hoch, der Steuer-Faden liest nur (feste Zeiger, kein Speicher im Ton-Faden).
    static let ringGroesse = 512                        // 25,6 s
    let ringEffektiv: UnsafeMutablePointer<Float>
    let ringSpitze: UnsafeMutablePointer<Float>
    var ringZahl = 0
    var fensterSumme = 0.0, fensterProben = 0, fensterSpitze: Float = 0, fensterLaenge = 2400
    // Neue Filter-Einstellungen (EQ, Low-Cut, High-Cut, auch per Preset): 20 ms lang rechnen die alten Filter mit
    // ihrem Zustand weiter, und es wird von alt nach neu überblendet. Sonst knackt ein großer Sprung hörbar.
    let baenderAlt: UnsafeMutablePointer<Biquad>
    let altBandAn: UnsafeMutablePointer<Bool>
    var lowcutAlt = (Biquad(), Biquad()), highcutAlt = (Biquad(), Biquad())
    var altSteil24 = true
    var altMix = (lowcut: 0.0, eq: 0.0, highcut: 0.0)
    var blende = 0.0                                    // 1 → 0 in 20 ms (1 = ganz alt)
    var blendeSchritt = 0.0
    let altPuffer: UnsafeMutablePointer<Float>
    let altTrocken: UnsafeMutablePointer<Float>
    var angelegt = false

    // Wachen
    let anzahlStationen = Station.alle.count
    let ausgelassen: UnsafeMutablePointer<Bool>          // Station ausgelassen (bis „Erneut versuchen“)
    let stationsFehler: UnsafeMutablePointer<Int>
    let langsam: UnsafeMutablePointer<Int>               // Blöcke in Folge mit zu viel Rechenzeit
    let gleichspannung: UnsafeMutablePointer<Int>        // Proben, die eine Station selbst einseitig gemacht hat
    var nullProben = 0                                   // so viele Proben in Folge war der Eingang exakt 0 (nichts kommt an)
    var uebersteuertZeit = -99.0                         // wann der Eingang zuletzt an 0 dBFS stieß (schon am X32 verzerrt)
    var fehlerZeiten = (-99.0, -99.0, -99.0)            // die letzten drei Stations-Fehler (Sekunden)
    var zeit = 0.0
    var cleanWegenFehler = false
    var letzterFehler = -1                               // Station (rawValue) des letzten Fehlers
    let grund: UnsafeMutablePointer<UInt8>               // warum ausgelassen: 1 Unsinn, 2 zu laut, 3 Gleichspannung, 4 zu langsam
    var pruefGrund: UInt8 = 0                            // Ergebnis der letzten Prüfung (Ton-Faden)
    static let gruende = ["", "rechnete Unsinn", "viel zu laut", "Gleichspannung", "zu langsam"]
    var fehlerGesamt = 0
    var testFehler = 0                                   // nur für Tests: Bit s = Station s rechnet Unsinn
    var testGleichspannung = 0                           // nur für Tests: Bit s = Station s gibt +0,3 aus (hängt fest)
    let maxBlock = 4096
    let roh: UnsafeMutablePointer<Float>                 // Eingang, unbearbeitet
    let vorher: UnsafeMutablePointer<Float>              // Block vor der Station (für das Auslassen)
    var tick = 0.0

    /// `nummer`: welche Linie (0–3). Die Tonhöhen-Erkennung rechnet je Linie in einem anderen Block, damit nicht alle
    /// vier im selben Block rechnen (das wären die teuersten Blöcke).
    init(rate: Double, nummer: Int = 0) {
        self.rate = rate
        tonhoehe = Tonhoehe(rate: rate)
        echo = Echo(rate: rate)
        hall = Hall(rate: rate)
        tonhoehe.bisErkennen = tonhoehe.schrittweite - (nummer % 4) * (tonhoehe.schrittweite / 4)
        roh = .allocate(capacity: maxBlock); roh.initialize(repeating: 0, count: maxBlock)
        vorher = .allocate(capacity: maxBlock); vorher.initialize(repeating: 0, count: maxBlock)
        ausgelassen = .allocate(capacity: anzahlStationen); ausgelassen.initialize(repeating: false, count: anzahlStationen)
        stationsFehler = .allocate(capacity: anzahlStationen); stationsFehler.initialize(repeating: 0, count: anzahlStationen)
        langsam = .allocate(capacity: anzahlStationen); langsam.initialize(repeating: 0, count: anzahlStationen)
        gleichspannung = .allocate(capacity: anzahlStationen); gleichspannung.initialize(repeating: 0, count: anzahlStationen)
        grund = .allocate(capacity: anzahlStationen); grund.initialize(repeating: 0, count: anzahlStationen)
        mischung = .allocate(capacity: anzahlStationen); mischung.initialize(repeating: 0, count: anzahlStationen)
        ringEffektiv = .allocate(capacity: LinienKette.ringGroesse); ringEffektiv.initialize(repeating: 0, count: LinienKette.ringGroesse)
        ringSpitze = .allocate(capacity: LinienKette.ringGroesse); ringSpitze.initialize(repeating: 0, count: LinienKette.ringGroesse)
        fensterLaenge = max(Int(rate * 0.05), 1)
        baenderAlt = .allocate(capacity: 6); baenderAlt.initialize(repeating: Biquad(), count: 6)
        altBandAn = .allocate(capacity: 6); altBandAn.initialize(repeating: false, count: 6)
        altPuffer = .allocate(capacity: maxBlock); altPuffer.initialize(repeating: 0, count: maxBlock)
        altTrocken = .allocate(capacity: maxBlock); altTrocken.initialize(repeating: 0, count: maxBlock)
        ein.setzeRate(rate); aus.setzeRate(rate)
        rampe = 1.0 / (0.01 * rate)
        glatt = 1.0 - exp(-1.0 / (0.005 * rate))
        blendeSchritt = 1.0 / (0.02 * rate)
        var info = mach_timebase_info_data_t()
        mach_timebase_info(&info)
        tick = Double(info.numer) / Double(info.denom) * 1e-9
        anwenden(e)
    }

    deinit {
        roh.deallocate(); vorher.deallocate(); ausgelassen.deallocate(); stationsFehler.deallocate()
        langsam.deallocate(); gleichspannung.deallocate(); grund.deallocate(); mischung.deallocate()
        ringEffektiv.deallocate(); ringSpitze.deallocate()
        baenderAlt.deallocate(); altBandAn.deallocate(); altPuffer.deallocate(); altTrocken.deallocate()
    }

    /// Neue Einstellungen (im Ton-Thread aufgerufen: hier wird nichts angefordert).
    func anwenden(_ neu: Linie) {
        let filterAnders = e.lowcut_an != neu.lowcut_an || e.lowcut_hz != neu.lowcut_hz || e.lowcut_steil != neu.lowcut_steil
            || e.highcut_an != neu.highcut_an || e.highcut_hz != neu.highcut_hz || e.baender != neu.baender
        if filterAnders && angelegt {
            lowcutAlt = lowcut; highcutAlt = highcut
            for b in 0..<6 { baenderAlt[b] = baender[b]; altBandAn[b] = e.baender[b].an && e.baender[b].db != 0 }
            altSteil24 = e.lowcut_steil >= 24
            altMix = (mischung[Station.lowcut.rawValue], mischung[Station.eq.rawValue], mischung[Station.highcut.rawValue])
            blende = 1
        }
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
        echo.setze(ms: neu.echo_ms, rueckkopplung: neu.echo_rueckkopplung, mix: neu.echo_mix)
        hall.setze(zeitS: neu.hall_zeit_s, vorMs: neu.hall_vor_ms, daempfung: neu.hall_daempfung, mix: neu.hall_mix)
        angelegt = true
    }

    /// Die alten Filter (Low-Cut, EQ, High-Cut, so gemischt wie zuletzt) auf eine Kopie des Blocks rechnen.
    private func altFilterRechnen(_ p: UnsafeMutablePointer<Float>, _ n: Int) {
        altPuffer.update(from: p, count: n)
        if altMix.lowcut > 0 {
            altTrocken.update(from: altPuffer, count: n)
            lowcutAlt.0.block(altPuffer, n)
            if altSteil24 { lowcutAlt.1.block(altPuffer, n) }
            altMischen(n, altMix.lowcut)
        }
        if altMix.eq > 0 {
            altTrocken.update(from: altPuffer, count: n)
            for b in 0..<6 where altBandAn[b] { baenderAlt[b].block(altPuffer, n) }
            altMischen(n, altMix.eq)
        }
        if altMix.highcut > 0 {
            altTrocken.update(from: altPuffer, count: n)
            highcutAlt.0.block(altPuffer, n); highcutAlt.1.block(altPuffer, n)
            altMischen(n, altMix.highcut)
        }
    }

    @inline(__always) private func altMischen(_ n: Int, _ m: Double) {
        if m >= 1 { return }
        let f = Float(m)
        for i in 0..<n { altPuffer[i] = altTrocken[i] + f * (altPuffer[i] - altTrocken[i]) }
    }

    /// Nach den Filtern: von alt (altPuffer) nach neu (p) überblenden.
    private func filterUeberblenden(_ p: UnsafeMutablePointer<Float>, _ n: Int) {
        var b = blende
        for i in 0..<n {
            b = max(0, b - blendeSchritt)
            p[i] = altPuffer[i] * Float(b) + p[i] * Float(1 - b)
        }
        blende = b
    }

    func stationLeeren(_ s: Station) {
        switch s {
        case .lowcut: lowcut.0.leeren(); lowcut.1.leeren()
        case .eq: for i in 0..<6 { baender[i].leeren() }
        case .highcut: highcut.0.leeren(); highcut.1.leeren()
        case .komp: komp.leeren()
        case .deesser: deesser.leeren()
        case .tonhoehe: tonhoehe.leeren()
        case .echo: echo.leeren()
        case .hall: hall.leeren()
        default: break
        }
    }

    /// „Erneut versuchen“: ausgelassene Stationen und CLEAN wegen Fehler zurücksetzen (nicht im Ton-Thread nötig).
    func erneutVersuchen() {
        for i in 0..<anzahlStationen { ausgelassen[i] = false; langsam[i] = 0; gleichspannung[i] = 0; grund[i] = 0 }
        cleanWegenFehler = false
        fehlerZeiten = (-99, -99, -99)
        letzterFehler = -1
        testFehler = 0; testGleichspannung = 0               // Test-Schalter: wie ein Fehler, der vorbei ist
        blende = 0                                           // eine Filter-Überblendung von vor dem Fehler ist vorbei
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
        case .echo: return e.echo_an && e.echo_mix > 0
        case .hall: return e.hall_an && e.hall_mix > 0
        }
    }

    private func rechne(_ s: Station, _ p: UnsafeMutablePointer<Float>, _ n: Int) {
        switch s {
        case .eingang:
            let f = Float(eingangsFaktor)
            for i in 0..<n { p[i] *= f }
        case .lowcut:
            lowcut.0.block(p, n)
            if e.lowcut_steil >= 24 { lowcut.1.block(p, n) } else { lowcut.1.leeren() }
        case .eq:
            // Bänder, die gerade nicht rechnen, fangen beim nächsten Mal frisch an (kein alter Zustand → kein Knacks)
            for b in 0..<6 {
                if e.baender[b].an && e.baender[b].db != 0 { baender[b].block(p, n) } else { baender[b].leeren() }
            }
        case .highcut:
            highcut.0.block(p, n); highcut.1.block(p, n)
        case .komp:
            komp.block(p, n)
        case .deesser:
            deesser.block(p, n)
        case .tonhoehe:
            for i in 0..<n { p[i] = Float(tonhoehe.schritt(Double(p[i]))) }
        case .echo:
            echo.block(p, n)
        case .hall:
            hall.block(p, n)
        case .ausgang:
            let f = Float(ausgangsFaktor)
            for i in 0..<n { p[i] *= f }
        }
        if (testFehler >> s.rawValue) & 1 == 1 { p[0] = .nan }
        if (testGleichspannung >> s.rawValue) & 1 == 1 { for i in 0..<n { p[i] = 0.3 } }
    }

    /// Eingangs- oder Ausgangs-Verstärkung, gleitend (springt sie, knackt es hörbar).
    @inline(__always) private func verstaerken(_ s: Station, _ p: UnsafeMutablePointer<Float>, _ n: Int) {
        let ziel = s == .eingang ? eingangsFaktor : ausgangsFaktor
        var g = s == .eingang ? eingangIst : ausgangIst
        if g == ziel {
            if g != 1 { let f = Float(g); for i in 0..<n { p[i] *= f } }
            return
        }
        for i in 0..<n { g += (ziel - g) * glatt; p[i] *= Float(g) }
        if abs(g - ziel) < 1e-7 { g = ziel }
        if s == .eingang { eingangIst = g } else { ausgangIst = g }
    }

    /// Liegt der ganze Block deutlich auf einer Seite (alle Proben über +0,05 oder alle unter −0,05)?
    @inline(__always) private func einseitig(_ p: UnsafeMutablePointer<Float>, _ n: Int) -> Bool {
        guard n > 0 else { return false }
        if p[0] > 0.05 { for i in 1..<max(1, n) where p[i] <= 0.05 { return false }; return true }
        if p[0] < -0.05 { for i in 1..<max(1, n) where p[i] >= -0.05 { return false }; return true }
        return false
    }

    /// Ist der Block nach einer Station in Ordnung? (`vorher` ist derselbe Block vor der Station.)
    private func pruefe(_ s: Station, _ p: UnsafeMutablePointer<Float>, _ n: Int) -> Bool {
        var groesste: Float = 0
        for i in 0..<n {
            let v = p[i]
            if !v.isFinite { pruefGrund = 1; return false }
            groesste = max(groesste, abs(v))
        }
        // Über +60 dBFS: Die Station läuft davon (ein Filter, der sich aufschaukelt, ist in Millisekunden dort).
        // Bis dahin ist es nur laut (zum Beispiel viel Eingangs-Verstärkung + EQ-Anhebung) – das fängt der Limiter.
        if groesste > 1000 { pruefGrund = 2; return false }
        // Gleichspannung, die die Station SELBST erzeugt: Ihr Ausgang bleibt 0,3 s lang auf einer Seite, während ihr
        // Eingang das nicht tut. Plopp-Laute, Bass, Bassdrum, Wind und tiefe Synth-Töne sind von sich aus oft länger
        // einseitig (bei 64er-Puffer viele Blöcke in Folge) – das ist Musik, kein Fehler, und wird nicht gezählt.
        if einseitig(p, n) {
            if !einseitig(vorher, n) {
                gleichspannung[s.rawValue] += n
                if gleichspannung[s.rawValue] >= Int(0.3 * rate) { gleichspannung[s.rawValue] = 0; pruefGrund = 3; return false }
            }
        } else {
            gleichspannung[s.rawValue] = 0
        }
        return true
    }

    private func stationsFehlerMelden(_ s: Station) {
        ausgelassen[s.rawValue] = true
        grund[s.rawValue] = pruefGrund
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
        // Eingang säubern (Unsinn → 0) und merken, ob überhaupt etwas ankommt (exakt 0 = nicht geroutet/kein Zugriff)
        var spitze: Float = 0
        var summe = 0.0
        for i in 0..<n {
            let v = p[i]
            if v.isFinite { spitze = max(spitze, abs(v)); summe += Double(v) * Double(v) } else { p[i] = 0 }
        }
        fensterSumme += summe; fensterProben += n; fensterSpitze = max(fensterSpitze, spitze)
        if fensterProben >= fensterLaenge {
            let platz = ringZahl % LinienKette.ringGroesse
            ringEffektiv[platz] = Float((fensterSumme / Double(fensterProben)).squareRoot())
            ringSpitze[platz] = fensterSpitze
            ringZahl &+= 1
            fensterSumme = 0; fensterProben = 0; fensterSpitze = 0
        }
        nullProben = spitze == 0 ? nullProben &+ n : 0
        if spitze >= 0.989 { uebersteuertZeit = zeit }      // −0,1 dBFS: kommt vom X32 schon verzerrt an
        roh.update(from: p, count: n)
        ein.block(p, n)
        let budget = Double(n) / rate
        let zielLaut = (e.stumm || !e.an) ? 0.0 : 1.0
        if cleanWegenFehler {
            // NOTFALL-CLEAN (Fehler): unbearbeitet, nur gegen Übersteuern gesichert (−1 dBFS). Absichtlich hart und
            // einfach – hier rechnet nichts mehr, was kaputt sein könnte.
            for i in 0..<n {
                laut += laut < zielLaut ? min(rampe, zielLaut - laut) : -min(rampe, laut - zielLaut)
                p[i] = max(-0.89, min(0.89, roh[i] * Float(laut)))
            }
            aus.block(p, n)
            return
        }
        let ueberblenden = blende > 0
        for s in Station.alle {
            let k = s.rawValue
            if ueberblenden && s == .lowcut { altFilterRechnen(p, n) }      // alte Filter auf einer Kopie
            if ueberblenden && s == .komp { filterUeberblenden(p, n) }      // nach Low-Cut, EQ, High-Cut: alt → neu
            if s == .eingang || s == .ausgang {
                // Reine Verstärkung (in sichere Grenzen geprüft): kann nicht kaputtgehen, wird nie ausgelassen.
                // Laute Stellen fängt danach der Limiter.
                verstaerken(s, p, n)
                continue
            }
            let soll = istAn(s) && !ausgelassen[k]
            if !soll && mischung[k] <= 0 {                               // ganz aus
                if s == .tonhoehe && !tonhoehe.an && tonhoehe.mischung <= 0 { tonhoehe.mitschreiben(p, n) }
                continue
            }
            vorher.update(from: p, count: n)
            let beginn = mach_absolute_time()
            rechne(s, p, n)
            let dauer = Double(mach_absolute_time() - beginn) * tick
            pruefGrund = 0
            var gut = pruefe(s, p, n)
            if dauer > 0.5 * budget {
                langsam[k] += 1
                if langsam[k] >= 5 { gut = false; pruefGrund = 4 }   // 5 Blöcke in Folge zu langsam
            } else {
                langsam[k] = 0
            }
            if !gut {
                p.update(from: vorher, count: n)                     // diese Station auslassen
                mischung[k] = 0
                stationsFehlerMelden(s)
                if cleanWegenFehler {
                    for i in 0..<n { p[i] = max(-0.89, min(0.89, roh[i] * Float(laut))) }
                    aus.block(p, n)
                    return
                }
                continue
            }
            // Ein- und Ausschalten weich (10 ms). Die Tonhöhe hat ihre eigene Überblendung.
            if s == .tonhoehe { mischung[k] = soll ? 1 : 0; continue }
            if mischung[k] < 1 || !soll {
                var m = mischung[k]
                let ziel = soll ? 1.0 : 0.0
                for i in 0..<n {
                    m += m < ziel ? min(rampe, ziel - m) : -min(rampe, m - ziel)
                    p[i] = vorher[i] + Float(m) * (p[i] - vorher[i])
                }
                mischung[k] = m
                if m <= 0 { stationLeeren(s) }                         // ganz aus: beim nächsten Mal frisch anfangen
            }
        }
        // „Effekte aus“ weich überblenden, Stumm, dann immer der Limiter. Nebenbei der Clean-Weg (für „Clean“ von Hand).
        let zielNass = e.bypass ? 0.0 : 1.0
        for i in 0..<n {
            nass += nass < zielNass ? min(rampe, zielNass - nass) : -min(rampe, nass - zielNass)
            laut += laut < zielLaut ? min(rampe, zielLaut - laut) : -min(rampe, laut - zielLaut)
            p[i] = Float((Double(p[i]) * nass + Double(roh[i]) * (1 - nass)) * laut)
            vorher[i] = max(-0.89, min(0.89, roh[i] * Float(laut)))
        }
        limiter.block(p, n)
        for i in 0..<n where !p[i].isFinite {
            // Der Ausgang selbst ist kaputt (sollte nie passieren): sofort CLEAN
            cleanWegenFehler = true
            fehlerGesamt += 1
            for j in 0..<n { p[j] = max(-0.89, min(0.89, roh[j] * Float(laut))) }
            aus.block(p, n)
            return
        }
        // „Clean“ von Hand: weich überblenden (10 ms). Die Bearbeitung rechnet weiter, damit sie beim Zurückschalten
        // gleich wieder richtig klingt.
        let zielSauber = e.clean ? 1.0 : 0.0
        if sauber > 0 || zielSauber > 0 {
            for i in 0..<n {
                sauber += sauber < zielSauber ? min(rampe, zielSauber - sauber) : -min(rampe, sauber - zielSauber)
                p[i] = p[i] * Float(1 - sauber) + vorher[i] * Float(sauber)
            }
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
            "zustand": zustand, "ausgelassen": weg, "fehler": fehlerGesamt, "uebersteuert": zeit - uebersteuertZeit < 3,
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
        var gruende: [String: String] = [:]
        for s in Station.alle where ausgelassen[s.rawValue] {
            gruende[s.name] = LinienKette.gruende[min(Int(grund[s.rawValue]), LinienKette.gruende.count - 1)]
        }
        d["gruende"] = gruende
        return d
    }
}
