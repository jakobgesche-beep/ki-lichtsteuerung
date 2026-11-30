// Hall und Echo: zwei Stationen am Ende der Kette (vor „Ausgang“ und Limiter). Beide laufen PARALLEL zum trockenen
// Gesang (Ausgang = Gesang + Mischung × Effekt) – der Gesang selbst wird dadurch nicht verzögert.
// Alle Puffer werden beim Anlegen reserviert (Steuer-Faden). Im Ton-Faden wird nur gerechnet, nichts angefordert.
// Ganz leise Werte in den Rückkopplungen werden auf 0 gesetzt (sonst rechnen Intel-Macs mit „Subnormalen“ sehr langsam).
import Foundation

/// Hall nach dem bewährten Freeverb-Aufbau (Jezar, gemeinfrei): 8 Kammfilter parallel mit gedämpfter Rückkopplung,
/// danach 4 Allpässe hintereinander. Nachhallzeit über die Rückkopplung jedes Kamms (RT60), Vorverzögerung davor,
/// Tiefen unter ~150 Hz gehen nicht in den Hall (sonst wird der Klang matschig).
final class Hall {
    private static let kammBasis = [1116, 1188, 1277, 1356, 1422, 1491, 1557, 1617]   // Proben bei 44,1 kHz
    private static let passBasis = [556, 441, 341, 225]
    let rate: Double
    private let kammAnzahl = 8, passAnzahl = 4
    private let kammPuffer: UnsafeMutablePointer<Float>
    private let kammStart: UnsafeMutablePointer<Int>, kammLaenge: UnsafeMutablePointer<Int>, kammPos: UnsafeMutablePointer<Int>
    private let kammFilter: UnsafeMutablePointer<Float>, kammG: UnsafeMutablePointer<Float>
    private let passPuffer: UnsafeMutablePointer<Float>
    private let passStart: UnsafeMutablePointer<Int>, passLaenge: UnsafeMutablePointer<Int>, passPos: UnsafeMutablePointer<Int>
    private let kammGesamt: Int, passGesamt: Int
    private let vorPuffer: UnsafeMutablePointer<Float>
    private let vorGroesse: Int
    private var vorPos = 0, vorLaenge = 0
    private var daempf: Float = 0.25
    private var mix: Float = 0.25
    private var tief: Float = 0                         // Zustand des Tiefpasses (Eingang − Tiefpass = Hochpass)
    private let tiefA: Float

    init(rate: Double) {
        self.rate = rate
        let faktor = rate / 44100
        kammStart = .allocate(capacity: 8); kammLaenge = .allocate(capacity: 8); kammPos = .allocate(capacity: 8)
        kammFilter = .allocate(capacity: 8); kammG = .allocate(capacity: 8)
        var summe = 0
        for k in 0..<8 {
            kammStart[k] = summe; kammLaenge[k] = max(1, Int(Double(Hall.kammBasis[k]) * faktor)); summe += kammLaenge[k]
        }
        kammGesamt = summe
        kammPuffer = .allocate(capacity: kammGesamt)
        passStart = .allocate(capacity: 4); passLaenge = .allocate(capacity: 4); passPos = .allocate(capacity: 4)
        summe = 0
        for k in 0..<4 {
            passStart[k] = summe; passLaenge[k] = max(1, Int(Double(Hall.passBasis[k]) * faktor)); summe += passLaenge[k]
        }
        passGesamt = summe
        passPuffer = .allocate(capacity: passGesamt)
        vorGroesse = Int(0.101 * rate) + 2
        vorPuffer = .allocate(capacity: vorGroesse)
        tiefA = Float(1 - exp(-2 * Double.pi * 150 / rate))
        kammPos.initialize(repeating: 0, count: 8); passPos.initialize(repeating: 0, count: 4)
        kammFilter.initialize(repeating: 0, count: 8); kammG.initialize(repeating: 0.8, count: 8)
        kammPuffer.initialize(repeating: 0, count: kammGesamt); passPuffer.initialize(repeating: 0, count: passGesamt)
        vorPuffer.initialize(repeating: 0, count: vorGroesse)
    }

    deinit {
        kammPuffer.deallocate(); kammStart.deallocate(); kammLaenge.deallocate(); kammPos.deallocate()
        kammFilter.deallocate(); kammG.deallocate()
        passPuffer.deallocate(); passStart.deallocate(); passLaenge.deallocate(); passPos.deallocate()
        vorPuffer.deallocate()
    }

    /// Im Ton-Faden aufrufbar (rechnet nur Zahlen).
    func setze(zeitS: Double, vorMs: Double, daempfung: Double, mix: Double) {
        // ×1,19: Die Höhen-Dämpfung nimmt zusätzlich Energie weg (gemessen: sonst klingt es 16 % kürzer als eingestellt)
        let t = max(zeitS, 0.1) * 1.19
        for k in 0..<kammAnzahl { kammG[k] = Float(pow(10, -3 * Double(kammLaenge[k]) / (t * rate))) }   // −60 dB nach t
        vorLaenge = min(max(Int(vorMs / 1000 * rate), 0), vorGroesse - 1)
        daempf = Float(0.05 + 0.5 * min(max(daempfung, 0), 0.9))
        self.mix = Float(min(max(mix, 0), 1))
    }

    func leeren() {
        kammPuffer.update(repeating: 0, count: kammGesamt); passPuffer.update(repeating: 0, count: passGesamt)
        vorPuffer.update(repeating: 0, count: vorGroesse)
        for k in 0..<kammAnzahl { kammPos[k] = 0; kammFilter[k] = 0 }
        for k in 0..<passAnzahl { passPos[k] = 0 }
        vorPos = 0; tief = 0
    }

    @inline(__always) func block(_ p: UnsafeMutablePointer<Float>, _ n: Int) {
        let d1 = daempf, d2 = 1 - daempf
        for i in 0..<n {
            let x = p[i]
            var ein = x
            if vorLaenge > 0 {
                vorPuffer[vorPos] = x
                var lese = vorPos - vorLaenge
                if lese < 0 { lese += vorGroesse }
                ein = vorPuffer[lese]
                vorPos = vorPos + 1 == vorGroesse ? 0 : vorPos + 1
            }
            tief += tiefA * (ein - tief)
            ein = (ein - tief) * 0.015
            var summe: Float = 0
            for k in 0..<kammAnzahl {
                let platz = kammStart[k] + kammPos[k]
                let y = kammPuffer[platz]
                var f = y * d2 + kammFilter[k] * d1
                if abs(f) < 1e-20 { f = 0 }
                kammFilter[k] = f
                kammPuffer[platz] = ein + f * kammG[k]
                kammPos[k] = kammPos[k] + 1 == kammLaenge[k] ? 0 : kammPos[k] + 1
                summe += y
            }
            for k in 0..<passAnzahl {
                let platz = passStart[k] + passPos[k]
                let gepuffert = passPuffer[platz]
                var neu = summe + gepuffert * 0.5
                if abs(neu) < 1e-20 { neu = 0 }
                passPuffer[platz] = neu
                passPos[k] = passPos[k] + 1 == passLaenge[k] ? 0 : passPos[k] + 1
                summe = gepuffert - summe
            }
            p[i] = x + mix * summe * 3
        }
    }
}

/// Echo (Delay): Wiederholungen mit Rückkopplung, jede etwas dunkler (wie ein Band-Echo). Wird die Zeit verstellt,
/// gleitet sie in ~70 ms zum neuen Wert (kein Knacken, nur kurz ein Tonhöhen-Rutscher wie bei echten Geräten).
final class Echo {
    let rate: Double
    private let puffer: UnsafeMutablePointer<Float>
    private let groesse: Int
    private var pos = 0
    private var ist = 0.0, ziel = 0.0
    private var angelegt = false
    private var rueck: Float = 0.3, mix: Float = 0.2
    private var tp: Float = 0
    private let tpA: Float

    init(rate: Double) {
        self.rate = rate
        groesse = Int(1.25 * rate) + 2
        puffer = .allocate(capacity: groesse)
        puffer.initialize(repeating: 0, count: groesse)
        tpA = Float(1 - exp(-2 * Double.pi * 4000 / rate))
    }

    deinit { puffer.deallocate() }

    /// Im Ton-Faden aufrufbar (rechnet nur Zahlen).
    func setze(ms: Double, rueckkopplung: Double, mix: Double) {
        ziel = min(max(ms / 1000 * rate, 1), Double(groesse - 2))
        if !angelegt { ist = ziel; angelegt = true }
        rueck = Float(min(max(rueckkopplung, 0), 0.75))
        self.mix = Float(min(max(mix, 0), 1))
    }

    func leeren() {
        puffer.update(repeating: 0, count: groesse)
        pos = 0; tp = 0; ist = ziel
    }

    @inline(__always) func block(_ p: UnsafeMutablePointer<Float>, _ n: Int) {
        for i in 0..<n {
            ist += (ziel - ist) * 0.0003
            var lesen = Double(pos) - ist
            if lesen < 0 { lesen += Double(groesse) }
            let a = min(Int(lesen), groesse - 1)
            let b = a + 1 == groesse ? 0 : a + 1
            let anteil = Float(lesen - Double(a))
            let y = puffer[a] * (1 - anteil) + puffer[b] * anteil
            tp += tpA * (y - tp)
            if abs(tp) < 1e-20 { tp = 0 }
            var schreiben = p[i] + tp * rueck
            if abs(schreiben) < 1e-20 { schreiben = 0 }
            puffer[pos] = schreiben
            pos = pos + 1 == groesse ? 0 : pos + 1
            p[i] += mix * tp
        }
    }
}
