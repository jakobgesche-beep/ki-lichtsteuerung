// Alle Einstellungen des Gesangs-Prozessors: das Gerät, 4 Linien (Kanäle) und die gekoppelten Handys.
// Gespeichert als JSON, damit nach einem Neustart alles gleich ist. Fehlende Felder bekommen den Standardwert,
// unsinnige Werte werden auf sichere Bereiche begrenzt (kommt etwas Kaputtes an, wird es nie laut).
import Foundation

let LINIEN = 4

struct Band: Codable, Equatable {
    var art: String = "glocke"          // "glocke", "tief" (Kuhschwanz unten), "hoch" (Kuhschwanz oben)
    var an: Bool = true
    var hz: Double = 1000
    var db: Double = 0
    var q: Double = 1.0

    init(_ art: String, _ hz: Double, _ db: Double, _ q: Double = 1.0, an: Bool = true) {
        self.art = art; self.hz = hz; self.db = db; self.q = q; self.an = an
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        art = (try? c.decode(String.self, forKey: .art)) ?? "glocke"
        an = (try? c.decode(Bool.self, forKey: .an)) ?? true
        hz = (try? c.decode(Double.self, forKey: .hz)) ?? 1000
        db = (try? c.decode(Double.self, forKey: .db)) ?? 0
        q = (try? c.decode(Double.self, forKey: .q)) ?? 1
    }

    mutating func pruefen() {
        if !["glocke", "tief", "hoch"].contains(art) { art = "glocke" }
        hz = min(max(hz.isFinite ? hz : 1000, 20), 20000)
        db = min(max(db.isFinite ? db : 0, -18), 18)
        q = min(max(q.isFinite ? q : 1, 0.3), art == "glocke" ? 10 : 1)     // Kuhschwanz: Steilheit höchstens 1
    }
}

/// Eine Linie = ein Kanal vom X32 mit seiner ganzen Kette.
struct Linie: Codable, Equatable {
    var name: String = "Kanal"
    var an: Bool = false
    var preset: String = "Neutral"
    var eingang: Int = 1                 // USB-Kanal vom X32 (ab 1)
    var ausgang: Int = 9                 // USB-Kanal zurück zum X32 (ab 1)
    var ausgang_stereo: Bool = false     // zusätzlich auf den Kanal danach
    var clean_kanal: String = ""         // für die große Fehlermeldung: „Am Pult auf … wechseln“
    var eingang_db: Double = 0
    var lowcut_an: Bool = true
    var lowcut_hz: Double = 80
    var lowcut_steil: Int = 24           // 12 oder 24 dB pro Oktave
    var baender: [Band] = Linie.flacheBaender
    var highcut_an: Bool = false
    var highcut_hz: Double = 18000
    var komp_an: Bool = false
    var komp_preset: String = ""
    var komp_schwelle_db: Double = -20
    var komp_verhaeltnis: Double = 3
    var komp_attack_ms: Double = 5
    var komp_release_ms: Double = 120
    var komp_aufholen_db: Double = 3
    var deesser_an: Bool = false
    var deesser_hz: Double = 6000
    var deesser_schwelle_db: Double = -30
    var deesser_max_db: Double = 6
    var tonhoehe_an: Bool = false
    var tonhoehe_tonart: String = "C"
    var tonhoehe_skala: String = "chromatisch"
    var tonhoehe_staerke: Double = 0.8
    var tonhoehe_tempo_ms: Double = 40
    var echo_an: Bool = false            // Echo (Delay): Wiederholungen, parallel zum trockenen Gesang
    var echo_ms: Double = 350
    var echo_rueckkopplung: Double = 0.3  // 0 = eine Wiederholung, 0,7 = viele
    var echo_mix: Double = 0.2
    var hall_an: Bool = false            // Hall (Reverb), parallel zum trockenen Gesang – ohne Verzögerung des Gesangs
    var hall_zeit_s: Double = 1.6        // Nachhallzeit
    var hall_vor_ms: Double = 20         // Vorverzögerung (der Gesang bleibt vorne, der Hall kommt kurz danach)
    var hall_daempfung: Double = 0.4     // 0 = hell, 1 = dunkel
    var hall_mix: Double = 0.25
    var limiter_db: Double = -1
    var ausgang_db: Double = 0
    var bypass: Bool = false             // „Effekte aus“: unbearbeitet, aber mit Limiter, weich überblendet
    var clean: Bool = false              // „Clean“ von Hand: ganz unbearbeitet
    var stumm: Bool = false

    static let flacheBaender = [Band("tief", 120, 0, 0.7), Band("glocke", 250, 0), Band("glocke", 800, 0),
                                Band("glocke", 2500, 0), Band("glocke", 6000, 0), Band("hoch", 10000, 0, 0.7)]

    init() {}

    init(from decoder: Decoder) throws {
        let s = Linie()
        let c = try decoder.container(keyedBy: CodingKeys.self)
        func w<T: Decodable>(_ k: CodingKeys, _ d: T) -> T { (try? c.decodeIfPresent(T.self, forKey: k)) ?? d }
        name = w(.name, s.name); an = w(.an, s.an); preset = w(.preset, s.preset)
        eingang = w(.eingang, s.eingang); ausgang = w(.ausgang, s.ausgang); ausgang_stereo = w(.ausgang_stereo, s.ausgang_stereo)
        clean_kanal = w(.clean_kanal, s.clean_kanal); eingang_db = w(.eingang_db, s.eingang_db)
        lowcut_an = w(.lowcut_an, s.lowcut_an); lowcut_hz = w(.lowcut_hz, s.lowcut_hz); lowcut_steil = w(.lowcut_steil, s.lowcut_steil)
        baender = w(.baender, s.baender); highcut_an = w(.highcut_an, s.highcut_an); highcut_hz = w(.highcut_hz, s.highcut_hz)
        komp_an = w(.komp_an, s.komp_an); komp_preset = w(.komp_preset, s.komp_preset)
        komp_schwelle_db = w(.komp_schwelle_db, s.komp_schwelle_db); komp_verhaeltnis = w(.komp_verhaeltnis, s.komp_verhaeltnis)
        komp_attack_ms = w(.komp_attack_ms, s.komp_attack_ms); komp_release_ms = w(.komp_release_ms, s.komp_release_ms)
        komp_aufholen_db = w(.komp_aufholen_db, s.komp_aufholen_db)
        deesser_an = w(.deesser_an, s.deesser_an); deesser_hz = w(.deesser_hz, s.deesser_hz)
        deesser_schwelle_db = w(.deesser_schwelle_db, s.deesser_schwelle_db); deesser_max_db = w(.deesser_max_db, s.deesser_max_db)
        tonhoehe_an = w(.tonhoehe_an, s.tonhoehe_an); tonhoehe_tonart = w(.tonhoehe_tonart, s.tonhoehe_tonart)
        tonhoehe_skala = w(.tonhoehe_skala, s.tonhoehe_skala); tonhoehe_staerke = w(.tonhoehe_staerke, s.tonhoehe_staerke)
        tonhoehe_tempo_ms = w(.tonhoehe_tempo_ms, s.tonhoehe_tempo_ms)
        echo_an = w(.echo_an, s.echo_an); echo_ms = w(.echo_ms, s.echo_ms)
        echo_rueckkopplung = w(.echo_rueckkopplung, s.echo_rueckkopplung); echo_mix = w(.echo_mix, s.echo_mix)
        hall_an = w(.hall_an, s.hall_an); hall_zeit_s = w(.hall_zeit_s, s.hall_zeit_s); hall_vor_ms = w(.hall_vor_ms, s.hall_vor_ms)
        hall_daempfung = w(.hall_daempfung, s.hall_daempfung); hall_mix = w(.hall_mix, s.hall_mix)
        limiter_db = w(.limiter_db, s.limiter_db); ausgang_db = w(.ausgang_db, s.ausgang_db)
        bypass = w(.bypass, s.bypass); clean = w(.clean, s.clean); stumm = w(.stumm, s.stumm)
        pruefen()
    }

    mutating func pruefen() {
        func grenze(_ x: Double, _ lo: Double, _ hi: Double, _ d: Double) -> Double { x.isFinite ? min(max(x, lo), hi) : d }
        name = String(name.prefix(24))
        eingang = min(max(eingang, 1), 64); ausgang = min(max(ausgang, 1), 64)
        clean_kanal = String(clean_kanal.prefix(24))
        eingang_db = grenze(eingang_db, -30, 30, 0)
        lowcut_hz = grenze(lowcut_hz, 20, 400, 80); lowcut_steil = lowcut_steil <= 12 ? 12 : 24
        while baender.count < 6 { baender.append(Linie.flacheBaender[baender.count]) }
        baender = Array(baender.prefix(6))
        for i in 0..<6 { baender[i].pruefen() }
        highcut_hz = grenze(highcut_hz, 2000, 20000, 18000)
        komp_schwelle_db = grenze(komp_schwelle_db, -60, 0, -20); komp_verhaeltnis = grenze(komp_verhaeltnis, 1, 20, 3)
        komp_attack_ms = grenze(komp_attack_ms, 0.1, 200, 5); komp_release_ms = grenze(komp_release_ms, 10, 2000, 120)
        komp_aufholen_db = grenze(komp_aufholen_db, 0, 24, 3)
        deesser_hz = grenze(deesser_hz, 2000, 12000, 6000); deesser_schwelle_db = grenze(deesser_schwelle_db, -60, 0, -30)
        deesser_max_db = grenze(deesser_max_db, 0, 20, 6)
        tonhoehe_staerke = grenze(tonhoehe_staerke, 0, 1, 0.8); tonhoehe_tempo_ms = grenze(tonhoehe_tempo_ms, 0, 500, 40)
        if !["chromatisch", "dur", "moll"].contains(tonhoehe_skala) { tonhoehe_skala = "chromatisch" }
        limiter_db = grenze(limiter_db, -20, 0, -1); ausgang_db = grenze(ausgang_db, -60, 12, 0)
        echo_ms = grenze(echo_ms, 30, 1200, 350); echo_rueckkopplung = grenze(echo_rueckkopplung, 0, 0.75, 0.3)
        echo_mix = grenze(echo_mix, 0, 1, 0.2)
        hall_zeit_s = grenze(hall_zeit_s, 0.3, 6, 1.6); hall_vor_ms = grenze(hall_vor_ms, 0, 100, 20)
        hall_daempfung = grenze(hall_daempfung, 0, 0.9, 0.4); hall_mix = grenze(hall_mix, 0, 1, 0.25)
    }
}

/// Ein gekoppeltes Handy oder iPad: nur der Fingerabdruck (SHA-256) seines Schlüssels.
struct Gekoppelt: Codable, Equatable {
    var name: String
    var hash: String
    var seit: String
}

struct Einstellungen: Codable, Equatable {
    var geraet: String = "X-USB"
    var puffer: Int = 64                 // Proben pro Block (64 bei 48 kHz = 1,3 ms)
    var linien: [Linie] = Einstellungen.standardLinien
    var handy_an: Bool = false           // Bedienung im WLAN (Handy, iPad) erlaubt
    var gekoppelt: [Gekoppelt] = []
    var show_modus: Bool = false         // während der Show: nichts, was den Ton unterbricht; Handys nur das Nötigste

    static var standardLinien: [Linie] {
        (0..<LINIEN).map { i in
            var l = Linie()
            l.name = "Kanal \(i + 1)"; l.eingang = i + 1; l.ausgang = 9 + i
            return l
        }
    }

    init() {}

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        geraet = (try? c.decodeIfPresent(String.self, forKey: .geraet)) ?? "X-USB"
        puffer = (try? c.decodeIfPresent(Int.self, forKey: .puffer)) ?? 64
        linien = (try? c.decodeIfPresent([Linie].self, forKey: .linien)) ?? Einstellungen.standardLinien
        handy_an = (try? c.decodeIfPresent(Bool.self, forKey: .handy_an)) ?? false
        gekoppelt = (try? c.decodeIfPresent([Gekoppelt].self, forKey: .gekoppelt)) ?? []
        show_modus = (try? c.decodeIfPresent(Bool.self, forKey: .show_modus)) ?? false
        pruefen()
    }

    mutating func pruefen() {
        geraet = String(geraet.prefix(80))
        puffer = [32, 64, 128, 256, 512].min(by: { abs($0 - puffer) < abs($1 - puffer) }) ?? 64
        let standard = Einstellungen.standardLinien
        while linien.count < LINIEN { linien.append(standard[linien.count]) }
        linien = Array(linien.prefix(LINIEN))
        for i in 0..<LINIEN { linien[i].pruefen() }
        gekoppelt = Array(gekoppelt.suffix(10))
    }

    static func laden(_ url: URL) -> Einstellungen {
        guard let daten = try? Data(contentsOf: url), let e = try? JSONDecoder().decode(Einstellungen.self, from: daten) else {
            return Einstellungen()
        }
        return e
    }

    func speichern(_ url: URL) {
        let kodierer = JSONEncoder()
        kodierer.outputFormatting = [.prettyPrinted, .sortedKeys]
        guard let daten = try? kodierer.encode(self) else { return }
        try? FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        try? daten.write(to: url, options: .atomic)
    }

    /// Ohne die Kopplungen (die gehen nie an eine Oberfläche).
    func fuerAnzeige() -> [String: Any] {
        var feld = (try? JSONSerialization.jsonObject(with: JSONEncoder().encode(self))) as? [String: Any] ?? [:]
        feld.removeValue(forKey: "gekoppelt")
        return feld
    }
}

/// Art eines JSON-Werts: 1 Ja/Nein, 2 Zahl, 3 Text, 4 Liste, 5 Objekt, 0 sonst (Ja/Nein ist intern auch eine Zahl).
func jsonArt(_ x: Any) -> Int {
    if let n = x as? NSNumber { return CFGetTypeID(n) == CFBooleanGetTypeID() ? 1 : 2 }
    if x is String { return 3 }
    if x is [Any] { return 4 }
    if x is [String: Any] { return 5 }
    return 0
}

/// Teil-Änderung in eine kodierbare Struktur einarbeiten (Felder, die fehlen, bleiben; Felder mit falschem Typ auch).
func zusammenfuehren<T: Codable>(_ alt: T, _ aenderung: [String: Any]) -> T? {
    guard let daten = try? JSONEncoder().encode(alt),
          var feld = (try? JSONSerialization.jsonObject(with: daten)) as? [String: Any] else { return nil }
    for (k, v) in aenderung {
        if let bisher = feld[k], jsonArt(bisher) != jsonArt(v) { continue }    // falscher Typ: alter Wert bleibt
        feld[k] = v
    }
    guard JSONSerialization.isValidJSONObject(feld), let neu = try? JSONSerialization.data(withJSONObject: feld) else { return nil }
    return try? JSONDecoder().decode(T.self, from: neu)
}

/// Datenordner: ~/Library/Application Support/Lichtsteuerung Gesang (für Tests: GESANG_DATEN)
func datenOrdner() -> URL {
    if let eigen = ProcessInfo.processInfo.environment["GESANG_DATEN"], !eigen.isEmpty {
        return URL(fileURLWithPath: eigen)
    }
    let basis = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first!
    return basis.appendingPathComponent("Lichtsteuerung Gesang")
}

func einstellungenOrt() -> URL { datenOrdner().appendingPathComponent("einstellungen.json") }
