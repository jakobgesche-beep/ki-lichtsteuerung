// Fehler-Protokoll: Starts, Abstürze, Warnungen, Gerät kommt/geht, ausgelassene Stationen – in einer Datei im
// Datenordner (protokoll.txt). So sieht man nach einem Problem (zum Beispiel am Mittwoch am X32) auch über Neustarts
// hinweg, was passiert ist. Motor und Wächter schreiben beide hinein (kurze Zeilen, angehängt).
// Nie im Ton-Faden aufrufen: Geschrieben wird in einer eigenen Warteschlange.
import Foundation

private let protokollSchlange = DispatchQueue(label: "gesang.protokoll", qos: .utility)
private let protokollZeit: DateFormatter = {
    let f = DateFormatter()
    f.locale = Locale(identifier: "de_DE")
    f.dateFormat = "yyyy-MM-dd HH:mm:ss"
    return f
}()

func protokollOrt() -> URL { datenOrdner().appendingPathComponent("protokoll.txt") }

private func zeileAnhaengen(_ zeile: String) {
    let url = protokollOrt()
    try? FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
    // Höchstens ~1 MB, dann rollieren (eine ältere Fassung bleibt)
    if let groesse = (try? FileManager.default.attributesOfItem(atPath: url.path))?[.size] as? Int, groesse > 1_000_000 {
        let alt = url.deletingLastPathComponent().appendingPathComponent("protokoll.alt.txt")
        try? FileManager.default.removeItem(at: alt)
        try? FileManager.default.moveItem(at: url, to: alt)
    }
    let fd = open(url.path, O_WRONLY | O_APPEND | O_CREAT, 0o644)
    guard fd >= 0 else { return }
    _ = zeile.withCString { write(fd, $0, strlen($0)) }
    close(fd)
}

/// Eine Zeile anhängen (im Hintergrund).
func protokollieren(_ text: String, wer: String = "Motor") {
    let zeile = "\(protokollZeit.string(from: Date())) [\(wer)] \(text)\n"
    protokollSchlange.async { zeileAnhaengen(zeile) }
}

/// Warten, bis alles geschrieben ist (vor exit()).
func protokollFertig() {
    protokollSchlange.sync {}
}

/// Die letzten Zeilen (neueste zuletzt).
func protokollLesen(zeilen: Int = 200) -> [String] {
    guard let text = try? String(contentsOf: protokollOrt(), encoding: .utf8) else { return [] }
    return text.split(separator: "\n").suffix(zeilen).map(String.init)
}
