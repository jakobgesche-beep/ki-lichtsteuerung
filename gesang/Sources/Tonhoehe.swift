// Tonhöhen-Korrektur („wie Autotune“) mit wenig Verzögerung.
//
// Erkennen:   YIN (de Cheveigné & Kawahara 2002) alle 256 Proben über die letzten ~21 ms. Gibt Grundton und
//             Sicherheit. Unsicher (Atmer, Konsonant, Rauschen, Schlagzeug) → keine Korrektur.
// Ziel:       nächster Ton der gewählten Skala (chromatisch, Dur, Moll) mit Hysterese, damit Vibrato zwischen zwei
//             Tönen nicht hin und her springt. „Stärke“ = wie weit, „Tempo“ = wie schnell zum Ton gezogen wird.
// Verschieben: Verzögerungsleitung, die mit dem Faktor r gelesen wird. Kommt der Lesekopf zu nah an den Schreibkopf
//             (höher) oder fällt zu weit zurück (tiefer), springt er um ganze Schwingungen (Perioden), weich überblendet
//             und auf die beste Stelle ausgerichtet. Weil die Stimme periodisch ist, hört man den Sprung kaum.
//             Verzögerung: etwa 1,3 ms + 1 bis 2 Perioden (bei 200 Hz etwa 7 ms, bei 100 Hz etwa 13 ms).
import Accelerate
import Foundation

final class Tonhoehe {
    let rate: Double
    // Einstellungen
    var an = false
    let erlaubt: UnsafeMutablePointer<Bool>            // welche Töne (Tonklassen) die Skala erlaubt (fest, 12)
    static let dur = [0, 2, 4, 5, 7, 9, 11]
    static let moll = [0, 2, 3, 5, 7, 8, 10]
    var staerke = 0.8
    var tempoKoeff = 0.0                                // Glättung pro Erkennungs-Schritt

    // Ringpuffer (Zweierpotenz)
    let groesse = 8192
    let maske = 8191
    var ring: UnsafeMutablePointer<Float>
    var w = 0                                           // Schreibposition (fortlaufend)

    // Erkennung
    let fenster: Int                                    // W
    let tauMax: Int, tauMin: Int
    let schrittweite = 256
    var bisErkennen = 256
    var analyse: UnsafeMutablePointer<Float>
    var differenz: UnsafeMutablePointer<Float>
    var grundtonHz = 0.0                                // 0 = keiner erkannt
    var sicherheit = 0.0
    var zielTon = -1.0                                  // MIDI-Nummer des Zieltons (Hysterese)
    var korrektur = 0.0                                 // geglättete Korrektur in Halbtönen
    var periode = 240.0                                 // Proben pro Schwingung (für die Sprünge)

    // Lesen
    var p = 0.0                                         // Lesekopf (fortlaufend, mit Nachkomma)
    var p2 = 0.0                                        // neuer Lesekopf während der Überblendung
    var ueberblenden = 0                                // verbleibende Proben der Überblendung
    var blendLaenge = 1
    var r = 1.0
    let dMin: Double
    var mischung = 0.0                                  // 0 = unbearbeitet, 1 = korrigiert (weich an/aus)
    let mischSchritt: Double
    var spruenge = 0

    init(rate: Double) {
        self.rate = rate
        fenster = Int((0.021 * rate).rounded())         // 1008 bei 48 kHz
        tauMax = Int((rate / 75.0).rounded())           // tiefster Ton 75 Hz
        tauMin = Int((rate / 1100.0).rounded())         // höchster 1100 Hz
        dMin = (0.0013 * rate).rounded()
        mischSchritt = 1.0 / (0.02 * rate)
        ring = .allocate(capacity: groesse); ring.initialize(repeating: 0, count: groesse)
        erlaubt = .allocate(capacity: 12); erlaubt.initialize(repeating: true, count: 12)
        analyse = .allocate(capacity: 4096); analyse.initialize(repeating: 0, count: 4096)
        differenz = .allocate(capacity: 4096); differenz.initialize(repeating: 0, count: 4096)
    }
    deinit { ring.deallocate(); analyse.deallocate(); differenz.deallocate(); erlaubt.deallocate() }

    static let namen = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "H"]

    func setze(an: Bool, tonart: String, skala: String, staerke: Double, tempoMs: Double) {
        // Im Ton-Thread aufgerufen: nichts anfordern, nur in den festen Speicher schreiben
        let grund = Tonhoehe.tonklasse(tonart)
        if skala == "dur" || skala == "moll" {
            for k in 0..<12 { erlaubt[k] = false }
            for s in (skala == "dur" ? Tonhoehe.dur : Tonhoehe.moll) { erlaubt[(grund + s) % 12] = true }
        } else {
            for k in 0..<12 { erlaubt[k] = true }
        }
        self.staerke = min(max(staerke, 0), 1)
        let schritte = tempoMs * 0.001 * rate / Double(schrittweite)
        tempoKoeff = schritte <= 0.01 ? 0 : exp(-1.0 / schritte)
        if an && !self.an { p = Double(w) - dMin - periode; ueberblenden = 0; r = 1; korrektur = 0 }
        self.an = an
    }

    /// „C“, „C#“, „Cis“, „Eb“, „Es“, „H“, „B“ (deutsch: B = B♭, H = B) → Tonklasse 0–11. Ohne Speicher-Anforderung
    /// (läuft im Ton-Thread), deshalb über die einzelnen Bytes.
    static func tonklasse(_ name: String) -> Int {
        var k = -1
        var zeichen = 0
        for byte in name.utf8 {
            if byte == 32 { continue }                               // Leerzeichen
            let b = byte >= 97 && byte <= 122 ? byte - 32 : byte    // klein → groß
            if zeichen == 0 {
                switch b {
                case 67: k = 0; case 68: k = 2; case 69: k = 4; case 70: k = 5   // C D E F
                case 71: k = 7; case 65: k = 9; case 72: k = 11; case 66: k = 10   // G A H, deutsch B = B♭
                default: return 0
                }
            } else if b == 35 || (b == 73 && zeichen == 1) {            // „#“ oder „is“
                k += 1
            } else if b == 66 || (b == 83 && zeichen == 1) {            // „b“ oder „s“ (Es, As)
                k -= 1
            }
            zeichen += 1
            if zeichen > 3 { break }
        }
        return k < 0 ? 0 : (k + 12) % 12
    }

    /// Während die Tonhöhe aus ist: den Ring trotzdem weiter füllen. Sonst läse sie beim Einschalten ein paar
    /// Millisekunden alten Ton (das knackte hörbar).
    func mitschreiben(_ q: UnsafeMutablePointer<Float>, _ n: Int) {
        for i in 0..<n { ring[(w + i) & maske] = q[i] }
        w += n
    }

    func leeren() {
        for i in 0..<groesse { ring[i] = 0 }
        grundtonHz = 0; sicherheit = 0; zielTon = -1; korrektur = 0; r = 1; ueberblenden = 0
        p = Double(w) - dMin - periode
    }

    var verzoegerung: Int { mischung > 0 ? max(0, Int(Double(w) - p)) : 0 }

    /// Notenname und Abweichung (für die Anzeige)
    var anzeige: (ton: String, cent: Double, korrekturCent: Double) {
        guard grundtonHz > 0 else { return ("–", 0, 0) }
        let midi = 69 + 12 * log2(grundtonHz / 440)
        let nah = midi.rounded()
        let klasse = (Int(nah) % 12 + 12) % 12
        return ("\(Tonhoehe.namen[klasse])\(Int(nah) / 12 - 1)", (midi - nah) * 100, korrektur * 100)
    }

    @inline(__always) func lies(_ pos: Double) -> Double {
        // Hermite-Interpolation über 4 Punkte
        let i = Int(floor(pos))
        let f = pos - Double(i)
        let xm1 = Double(ring[(i - 1) & maske]), x0 = Double(ring[i & maske])
        let x1 = Double(ring[(i + 1) & maske]), x2 = Double(ring[(i + 2) & maske])
        let c1 = 0.5 * (x1 - xm1)
        let c2 = xm1 - 2.5 * x0 + 2 * x1 - 0.5 * x2
        let c3 = 0.5 * (x2 - xm1) + 1.5 * (x0 - x1)
        return ((c3 * f + c2) * f + c1) * f + x0
    }

    func schritt(_ x: Double) -> Double {
        ring[w & maske] = Float(x)
        w += 1
        let ziel = an ? 1.0 : 0.0
        if mischung == 0 && ziel == 0 { return x }
        mischung += mischung < ziel ? min(mischSchritt, ziel - mischung) : -min(mischSchritt, mischung - ziel)

        bisErkennen -= 1
        if bisErkennen <= 0 {
            bisErkennen = schrittweite
            erkennen()
        }
        // Lesen mit dem Faktor r, bei Bedarf um ganze Perioden springen
        var y: Double
        if ueberblenden > 0 {
            let a = 1.0 - Double(ueberblenden) / Double(blendLaenge)
            let weich = 0.5 - 0.5 * cos(Double.pi * a)
            y = (1 - weich) * lies(p) + weich * lies(p2)
            p += r; p2 += r
            ueberblenden -= 1
            if ueberblenden == 0 { p = p2 }
        } else {
            y = lies(p)
            p += r
            let abstand = Double(w) - p
            let mitte = dMin + Double(blendGrenze) + periode
            if abstand < dMin + Double(blendGrenze) || abstand > mitte + periode {
                springe(abstand: abstand, mitte: mitte)
            }
        }
        if mischung >= 1 { return y }
        return x * (1 - mischung) + y * mischung
    }

    var blendGrenze: Int { max(48, min(Int(periode), 512)) }

    /// Lesekopf um ganze Perioden versetzen, auf die Stelle mit der besten Übereinstimmung ausgerichtet.
    func springe(abstand: Double, mitte: Double) {
        let perioden = ((abstand - mitte) / periode).rounded()
        var versatz = perioden * periode                 // neuer Abstand ≈ mitte
        if versatz == 0 { versatz = abstand < mitte ? -periode : periode }
        let suche = max(2, Int(periode / 8))
        var bester = versatz, besteKorrelation = -Double.infinity
        for d in -suche...suche {
            let kandidat = versatz + Double(d)
            let neu = p + kandidat
            if Double(w) - neu < dMin + 4 { continue }   // nie vor den Schreibkopf
            var summe = 0.0
            var i = 0
            while i < 64 { summe += lies(p + Double(i)) * lies(neu + Double(i)); i += 2 }
            if summe > besteKorrelation { besteKorrelation = summe; bester = kandidat }
        }
        p2 = p + bester
        if Double(w) - p2 < dMin { p2 = Double(w) - dMin - periode }
        blendLaenge = blendGrenze
        ueberblenden = blendLaenge
        spruenge += 1
    }

    /// YIN über die letzten W + tauMax Proben, dann Zielton und Faktor r.
    func erkennen() {
        let n = fenster + tauMax
        let start = w - n
        for i in 0..<n { analyse[i] = ring[(start + i) & maske] }
        // Zu leise: nichts korrigieren
        var rms: Float = 0
        vDSP_rmsqv(analyse + tauMax, 1, &rms, vDSP_Length(fenster))
        var f0 = 0.0, sicher = 0.0
        if rms > 0.003 {                                   // etwa −50 dBFS
            differenz[0] = 1
            var summe: Float = 0
            for tau in 1...tauMax {
                var d: Float = 0
                vDSP_distancesq(analyse, 1, analyse + tau, 1, &d, vDSP_Length(fenster))
                summe += d
                differenz[tau] = summe > 0 ? d * Float(tau) / summe : 1
            }
            // erstes Tal unter der Schwelle, dann bis zu seinem tiefsten Punkt
            var gefunden = -1
            var tau = tauMin
            while tau < tauMax {
                if differenz[tau] < 0.15 {
                    while tau + 1 < tauMax && differenz[tau + 1] < differenz[tau] { tau += 1 }
                    gefunden = tau
                    break
                }
                tau += 1
            }
            if gefunden > tauMin && gefunden < tauMax - 1 {
                let a = Double(differenz[gefunden - 1]), b = Double(differenz[gefunden]), c = Double(differenz[gefunden + 1])
                let nenner = a - 2 * b + c
                let fein = abs(nenner) > 1e-12 ? Double(gefunden) + 0.5 * (a - c) / nenner : Double(gefunden)
                f0 = rate / fein
                sicher = 1.0 - b
            }
        }
        grundtonHz = f0
        sicherheit = sicher
        var zielKorrektur = 0.0
        if f0 > 0 && sicher >= 0.85 {
            periode = rate / f0
            let midi = 69 + 12 * log2(f0 / 440)
            if zielTon < 0 || abs(midi - zielTon) > 0.6 || !erlaubt[(Int(zielTon) % 12 + 12) % 12] {
                zielTon = naechsterTon(midi)
            }
            zielKorrektur = (zielTon - midi) * staerke
        } else {
            zielTon = -1
        }
        korrektur = tempoKoeff * korrektur + (1 - tempoKoeff) * zielKorrektur
        r = pow(2.0, korrektur / 12.0)
    }

    func naechsterTon(_ midi: Double) -> Double {
        let unten = Int(floor(midi))
        var bester = Double(unten), abstand = Double.infinity
        for k in (unten - 2)...(unten + 3) where erlaubt[(k % 12 + 12) % 12] {
            let a = abs(Double(k) - midi)
            if a < abstand { abstand = a; bester = Double(k) }
        }
        return bester
    }
}
