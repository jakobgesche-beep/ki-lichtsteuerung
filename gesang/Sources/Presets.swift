// Voreinstellungen: ganze Kanäle (EQ, Kompressor, De-Esser, Low-Cut) und Kompressoren einzeln.
// Startwerte aus der Live-Praxis; am Abend nach Gehör nachstellen. Eigene Presets liegen im Datenordner
// (presets/*.json) und können die eingebauten nicht überschreiben.
import Foundation

struct KompPreset {
    let name: String
    let schwelle: Double, verhaeltnis: Double, attack: Double, release: Double, aufholen: Double
}

let kompPresets: [KompPreset] = [
    KompPreset(name: "Gesang sanft", schwelle: -18, verhaeltnis: 2, attack: 8, release: 150, aufholen: 3),
    KompPreset(name: "Gesang kräftig", schwelle: -22, verhaeltnis: 4, attack: 3, release: 100, aufholen: 6),
    KompPreset(name: "Sprache gleichmäßig", schwelle: -26, verhaeltnis: 3, attack: 10, release: 250, aufholen: 7),
    KompPreset(name: "Akustik natürlich", schwelle: -20, verhaeltnis: 2.5, attack: 15, release: 150, aufholen: 3),
    KompPreset(name: "Bass gleichmäßig", schwelle: -22, verhaeltnis: 4, attack: 10, release: 150, aufholen: 5),
    KompPreset(name: "Drums Punch", schwelle: -18, verhaeltnis: 4, attack: 20, release: 80, aufholen: 3),
    KompPreset(name: "Starker Limiter", schwelle: -12, verhaeltnis: 8, attack: 1, release: 60, aufholen: 2),
]

func kompAnwenden(_ name: String, _ l: inout Linie) -> Bool {
    guard let k = kompPresets.first(where: { $0.name == name }) else { return false }
    l.komp_an = true; l.komp_preset = k.name
    l.komp_schwelle_db = k.schwelle; l.komp_verhaeltnis = k.verhaeltnis
    l.komp_attack_ms = k.attack; l.komp_release_ms = k.release; l.komp_aufholen_db = k.aufholen
    return true
}

/// Bänder: (Art, Hz, dB, Q) – sechs Stück, von tief nach hoch.
private func baender(_ b: [(String, Double, Double, Double)]) -> [Band] {
    b.map { Band($0.0, $0.1, $0.2, $0.3) }
}

/// Die eingebauten Kanal-Presets (nur die Bearbeitung; Name, Kanäle und Schalter der Linie bleiben).
let linienPresets: [(name: String, gruppe: String, bauen: (inout Linie) -> Void)] = [
    ("Lead-Gesang Frau", "Gesang", { l in
        l.lowcut_an = true; l.lowcut_hz = 120; l.lowcut_steil = 24
        l.baender = baender([("tief", 150, 0, 0.7), ("glocke", 250, -2, 1.0), ("glocke", 900, -1, 1.5),
                             ("glocke", 3500, 2.5, 1.2), ("glocke", 6500, -1, 3.0), ("hoch", 12000, 2, 0.7)])
        _ = kompAnwenden("Gesang kräftig", &l)
        l.deesser_an = true; l.deesser_hz = 6500; l.deesser_schwelle_db = -30; l.deesser_max_db = 6
    }),
    ("Lead-Gesang Mann", "Gesang", { l in
        l.lowcut_an = true; l.lowcut_hz = 90; l.lowcut_steil = 24
        l.baender = baender([("tief", 120, 0, 0.7), ("glocke", 300, -2, 1.0), ("glocke", 900, -1, 1.5),
                             ("glocke", 3000, 2, 1.2), ("glocke", 5500, -1, 3.0), ("hoch", 10000, 1.5, 0.7)])
        _ = kompAnwenden("Gesang kräftig", &l)
        l.deesser_an = true; l.deesser_hz = 5500; l.deesser_schwelle_db = -30; l.deesser_max_db = 6
    }),
    ("Chor / Background", "Gesang", { l in
        l.lowcut_an = true; l.lowcut_hz = 150; l.lowcut_steil = 24
        l.baender = baender([("tief", 150, 0, 0.7), ("glocke", 300, -3, 0.8), ("glocke", 1000, 0, 1.0),
                             ("glocke", 4000, 1, 1.0), ("glocke", 7000, -1, 3.0), ("hoch", 10000, 1, 0.7)])
        _ = kompAnwenden("Gesang sanft", &l)
        l.deesser_an = true; l.deesser_hz = 6000; l.deesser_schwelle_db = -32; l.deesser_max_db = 6
    }),
    ("Sprache / Rednerpult", "Gesang", { l in
        l.lowcut_an = true; l.lowcut_hz = 150; l.lowcut_steil = 24
        l.baender = baender([("tief", 150, 0, 0.7), ("glocke", 250, -3, 1.0), ("glocke", 800, 0, 1.0),
                             ("glocke", 2500, 3, 1.0), ("glocke", 6000, -1, 2.0), ("hoch", 9000, -1, 0.7)])
        _ = kompAnwenden("Sprache gleichmäßig", &l)
        l.deesser_an = true; l.deesser_hz = 5500; l.deesser_schwelle_db = -32; l.deesser_max_db = 8
    }),
    ("Akustikgitarre", "Instrument", { l in
        l.lowcut_an = true; l.lowcut_hz = 90; l.lowcut_steil = 24
        l.baender = baender([("tief", 150, -2, 0.7), ("glocke", 220, -3, 1.2), ("glocke", 800, 0, 1.0),
                             ("glocke", 3000, 1.5, 1.0), ("glocke", 6000, 0, 1.5), ("hoch", 12000, 3, 0.7)])
        _ = kompAnwenden("Akustik natürlich", &l)
        l.deesser_an = false
    }),
    ("E-Gitarre (Amp-Mikro)", "Instrument", { l in
        l.lowcut_an = true; l.lowcut_hz = 90; l.lowcut_steil = 24
        l.baender = baender([("tief", 120, 0, 0.7), ("glocke", 400, -2, 1.0), ("glocke", 1000, 0, 1.0),
                             ("glocke", 2500, 2, 1.0), ("glocke", 5000, -1, 2.0), ("hoch", 10000, 0, 0.7)])
        l.highcut_an = true; l.highcut_hz = 9000
        l.komp_an = false; l.deesser_an = false
    }),
    ("Bass (DI)", "Instrument", { l in
        l.lowcut_an = true; l.lowcut_hz = 35; l.lowcut_steil = 12
        l.baender = baender([("tief", 80, 2, 0.7), ("glocke", 250, -3, 1.0), ("glocke", 800, 1.5, 1.0),
                             ("glocke", 2000, 0, 1.0), ("glocke", 4000, 0, 1.0), ("hoch", 5000, -2, 0.7)])
        _ = kompAnwenden("Bass gleichmäßig", &l)
        l.deesser_an = false
    }),
    ("Keyboard / Piano", "Instrument", { l in
        l.lowcut_an = true; l.lowcut_hz = 60; l.lowcut_steil = 12
        l.baender = baender([("tief", 120, 0, 0.7), ("glocke", 300, -1.5, 1.0), ("glocke", 1000, 0, 1.0),
                             ("glocke", 3000, 0, 1.0), ("glocke", 6000, 0, 1.0), ("hoch", 10000, 1.5, 0.7)])
        _ = kompAnwenden("Gesang sanft", &l)
        l.komp_preset = "Gesang sanft"
        l.deesser_an = false
    }),
    ("Bassdrum", "Schlagzeug", { l in
        l.lowcut_an = true; l.lowcut_hz = 30; l.lowcut_steil = 12
        l.baender = baender([("glocke", 60, 4, 1.4), ("glocke", 350, -6, 1.2), ("glocke", 1000, 0, 1.0),
                             ("glocke", 4000, 4, 1.5), ("glocke", 6000, 0, 1.0), ("hoch", 8000, -3, 0.7)])
        l.highcut_an = true; l.highcut_hz = 12000
        _ = kompAnwenden("Drums Punch", &l)
        l.deesser_an = false
    }),
    ("Snare", "Schlagzeug", { l in
        l.lowcut_an = true; l.lowcut_hz = 100; l.lowcut_steil = 24
        l.baender = baender([("glocke", 200, 2, 1.4), ("glocke", 500, -2, 2.0), ("glocke", 1000, 0, 1.0),
                             ("glocke", 5000, 3, 1.0), ("glocke", 8000, 0, 1.0), ("hoch", 12000, 1, 0.7)])
        _ = kompAnwenden("Drums Punch", &l)
        l.deesser_an = false
    }),
    ("Overheads / Becken", "Schlagzeug", { l in
        l.lowcut_an = true; l.lowcut_hz = 200; l.lowcut_steil = 24
        l.baender = baender([("tief", 300, 0, 0.7), ("glocke", 400, -2, 1.0), ("glocke", 1000, 0, 1.0),
                             ("glocke", 3500, -1, 1.5), ("glocke", 6000, 0, 1.0), ("hoch", 12000, 2, 0.7)])
        _ = kompAnwenden("Gesang sanft", &l)
        l.deesser_an = false
    }),
    ("Bläser", "Instrument", { l in
        l.lowcut_an = true; l.lowcut_hz = 100; l.lowcut_steil = 24
        l.baender = baender([("tief", 150, 0, 0.7), ("glocke", 300, -2, 1.0), ("glocke", 1000, 0, 1.0),
                             ("glocke", 2500, -1.5, 2.0), ("glocke", 5000, 0, 1.0), ("hoch", 10000, 1, 0.7)])
        _ = kompAnwenden("Akustik natürlich", &l)
        l.deesser_an = false
    }),
    ("Neutral", "Allgemein", { l in
        l.lowcut_an = true; l.lowcut_hz = 40; l.lowcut_steil = 12
        l.baender = Linie.flacheBaender
        l.highcut_an = false; l.komp_an = false; l.komp_preset = ""; l.deesser_an = false; l.tonhoehe_an = false
    }),
]

let eigenePresetsOrdner = { datenOrdner().appendingPathComponent("presets") }

/// Bearbeitung eines Presets auf eine Linie legen. Name, Kanäle und Schalter der Linie bleiben.
func presetAnwenden(_ name: String, auf alt: Linie) -> Linie? {
    var neu = Linie()
    if let eingebaut = linienPresets.first(where: { $0.name == name }) {
        eingebaut.bauen(&neu)
    } else if let eigen = eigenesPreset(name) {
        neu = eigen
    } else {
        return nil
    }
    neu.name = alt.name.hasPrefix("Kanal ") ? String(name.prefix(24)) : alt.name
    neu.an = alt.an; neu.eingang = alt.eingang; neu.ausgang = alt.ausgang; neu.ausgang_stereo = alt.ausgang_stereo
    neu.clean_kanal = alt.clean_kanal; neu.stumm = alt.stumm; neu.bypass = alt.bypass; neu.clean = alt.clean
    neu.eingang_db = alt.eingang_db; neu.ausgang_db = alt.ausgang_db; neu.limiter_db = alt.limiter_db
    // Hall und Echo bleiben beim Preset-Wechsel (wie am Pult der Effekt-Send)
    neu.echo_an = alt.echo_an; neu.echo_ms = alt.echo_ms; neu.echo_rueckkopplung = alt.echo_rueckkopplung; neu.echo_mix = alt.echo_mix
    neu.hall_an = alt.hall_an; neu.hall_zeit_s = alt.hall_zeit_s; neu.hall_vor_ms = alt.hall_vor_ms
    neu.hall_daempfung = alt.hall_daempfung; neu.hall_mix = alt.hall_mix
    neu.preset = name
    neu.pruefen()
    return neu
}

func eigenesPreset(_ name: String) -> Linie? {
    let url = eigenePresetsOrdner().appendingPathComponent(dateiName(name) + ".json")
    guard let daten = try? Data(contentsOf: url) else { return nil }
    return try? JSONDecoder().decode(Linie.self, from: daten)
}

func eigenePresetNamen() -> [String] {
    let dateien = (try? FileManager.default.contentsOfDirectory(at: eigenePresetsOrdner(), includingPropertiesForKeys: nil)) ?? []
    return dateien.filter { $0.pathExtension == "json" }.compactMap { url in
        (try? JSONDecoder().decode(Linie.self, from: Data(contentsOf: url)))?.preset
    }.sorted()
}

func eigenesPresetSpeichern(_ name: String, _ linie: Linie) throws {
    let sauber = String(name.trimmingCharacters(in: .whitespaces).prefix(40))
    guard !sauber.isEmpty, !linienPresets.contains(where: { $0.name == sauber }) else {
        throw NSError(domain: "Gesang", code: 1, userInfo: [NSLocalizedDescriptionKey: "Dieser Name ist schon ein eingebautes Preset."])
    }
    var l = linie
    l.preset = sauber
    try FileManager.default.createDirectory(at: eigenePresetsOrdner(), withIntermediateDirectories: true)
    let kodierer = JSONEncoder()
    kodierer.outputFormatting = [.prettyPrinted, .sortedKeys]
    try kodierer.encode(l).write(to: eigenePresetsOrdner().appendingPathComponent(dateiName(sauber) + ".json"), options: .atomic)
}

func eigenesPresetLoeschen(_ name: String) {
    try? FileManager.default.removeItem(at: eigenePresetsOrdner().appendingPathComponent(dateiName(name) + ".json"))
}

/// Ein Dateiname aus einem Preset-Namen (nur Buchstaben, Ziffern, Bindestrich).
func dateiName(_ name: String) -> String {
    let erlaubt = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: "-_ "))
    let sauber = String(name.unicodeScalars.filter { erlaubt.contains($0) }.map(Character.init))
    return sauber.replacingOccurrences(of: " ", with: "_").prefix(40).description.isEmpty ? "preset" : String(sauber.replacingOccurrences(of: " ", with: "_").prefix(40))
}

// MARK: Szenen: der Klang aller 4 Kanäle unter einem Namen (zum Beispiel „Ballade“, „Rocksong“)
// Nur der Klang (wie Rückgängig): Kanal-Zuordnung, An/Aus, Stumm, Clean und Effekte aus gehören nicht dazu – eine
// Szene laden startet nie den Ton-Weg neu und schaltet nichts laut. Geladen wird weich (vorhandene Überblendung).

func szenenOrt() -> URL { datenOrdner().appendingPathComponent("szenen.json") }

func szenenLesen() -> [String: [Linie]] {
    guard let daten = try? Data(contentsOf: szenenOrt()),
          let szenen = try? JSONDecoder().decode([String: [Linie]].self, from: daten) else { return [:] }
    return szenen.filter { $0.value.count == LINIEN }
}

func szenenSchreiben(_ szenen: [String: [Linie]]) throws {
    try FileManager.default.createDirectory(at: datenOrdner(), withIntermediateDirectories: true)
    let kodierer = JSONEncoder()
    kodierer.outputFormatting = [.prettyPrinted, .sortedKeys]
    try kodierer.encode(szenen).write(to: szenenOrt(), options: .atomic)
}
