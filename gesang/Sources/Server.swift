// Kleiner Web-Server (Network.framework) für Fenster, Handy/iPad und die Anzeige in der Lichtsteuerung.
//
//   GET  /                         Oberfläche (web/index.html), /static/… die übrigen Dateien
//   GET  /api/stand                Zustand, Pegel, Banner (5-mal pro Sekunde abgefragt)
//   GET  /api/einstellungen        alle Einstellungen (ohne Kopplungen)
//   POST /api/setzen               {"linie": 0, "werte": {...}} oder {"global": {...}}
//   GET  /api/presets              eingebaute und eigene Presets, Kompressor-Presets
//   POST /api/preset               {"linie": 0, "name": "Lead-Gesang Frau"}
//   POST /api/komp_preset          {"linie": 0, "name": "Gesang sanft"}
//   POST /api/preset/speichern     {"linie": 0, "name": "Mein Sänger"}      POST /api/preset/loeschen {"name": …}
//   POST /api/erneut               {"linie": 0}   ausgelassene Stationen und CLEAN wegen Fehler zurücksetzen
//   GET  /api/geraete              Ton-Geräte
//   POST /api/koppeln/fenster      (nur am Mac) PIN, Links und QR-Code für ein Handy/iPad
//   POST /api/koppeln              {"pin": "123456", "name": "Handy"} → {"token": …}
//   POST /api/koppeln/entfernen    (nur am Mac) {"alle": true} oder {"nummer": 0}
//   POST /api/datei?linie=0&name=x.m4a   Aufnahme hochladen → mit Linie 0 bearbeiten → vorher/nachher
//   GET  /api/datei/<id>/vorher|nachher
//
// Sicherheit: Vom Mac selbst (127.0.0.1) geht alles. Aus dem WLAN nur mit Schlüssel (X-Gesang-Token) eines
// gekoppelten Geräts; gespeichert ist nur sein SHA-256. Ohne „Handy-Zugriff“ hört der Server nur auf 127.0.0.1.
// Fremde Webseiten im Browser des Macs kommen nicht durch (Host- und Origin-Prüfung, kein CORS). Kaputte Anfragen
// bekommen 400, offene Verbindungen ohne Daten werden nach 15 s geschlossen, höchstens 64 gleichzeitig.
// Die Verbindung ist nicht verschlüsselt: nur im eigenen WLAN benutzen.
import CoreImage
import CryptoKit
import Foundation
import Network
import Security
import SystemConfiguration

/// Port des Web-Servers (für Tests per GESANG_PORT änderbar).
let GESANG_PORT: UInt16 = UInt16(ProcessInfo.processInfo.environment["GESANG_PORT"] ?? "") ?? 8771

struct Anfrage {
    var methode = "GET"
    var pfad = "/"
    var abfrage: [String: String] = [:]
    var kopf: [String: String] = [:]
    var inhalt = Data()
    var lokal = false
    var kaputt = false                   // ließ sich nicht lesen → 400, Verbindung zu

    var json: [String: Any] { (try? JSONSerialization.jsonObject(with: inhalt)) as? [String: Any] ?? [:] }

    static let hoechstens = 60 << 20     // größte Anfrage (Aufnahme zum Ausprobieren)

    /// Ganze Anfrage im Puffer? Dann zerlegen. nil = noch nicht vollständig. Was sich nicht lesen lässt (kaputter
    /// Kopf, negative oder riesige Länge), kommt mit `kaputt` zurück – nie ein Absturz, nie endloses Warten.
    static func lesen(_ daten: Data) -> Anfrage? {
        guard let ende = daten.range(of: Data("\r\n\r\n".utf8)) else { return nil }
        var a = Anfrage()
        guard let kopfText = String(data: daten[..<ende.lowerBound], encoding: .utf8) else { a.kaputt = true; return a }
        var zeilen = kopfText.components(separatedBy: "\r\n")
        let erste = zeilen.removeFirst().split(separator: " ")
        guard erste.count >= 2 else { a.kaputt = true; return a }
        a.methode = String(erste[0])
        let ziel = String(erste[1])
        if let frage = ziel.firstIndex(of: "?") {
            a.pfad = String(ziel[..<frage])
            for teil in ziel[ziel.index(after: frage)...].split(separator: "&") {
                let kv = teil.split(separator: "=", maxSplits: 1).map { String($0).removingPercentEncoding ?? String($0) }
                if kv.count == 2 { a.abfrage[kv[0]] = kv[1] }
            }
        } else {
            a.pfad = ziel
        }
        for z in zeilen {
            guard let doppel = z.firstIndex(of: ":") else { continue }
            a.kopf[z[..<doppel].lowercased()] = z[z.index(after: doppel)...].trimmingCharacters(in: .whitespaces)
        }
        guard let laenge = Int(a.kopf["content-length"] ?? "0"), laenge >= 0, laenge <= hoechstens else { a.kaputt = true; return a }
        let start = ende.upperBound
        guard daten.count - start >= laenge else { return nil }
        a.inhalt = daten.subdata(in: start..<(start + laenge))
        return a
    }
}

struct Antwort {
    var status = 200
    var art = "application/json; charset=utf-8"
    var inhalt = Data()

    static func json(_ objekt: Any, status: Int = 200) -> Antwort {
        let daten = (try? JSONSerialization.data(withJSONObject: objekt, options: [.sortedKeys])) ?? Data("{}".utf8)
        return Antwort(status: status, inhalt: daten)
    }
    static func fehler(_ text: String, status: Int = 400) -> Antwort { json(["fehler": text], status: status) }

    var daten: Data {
        let texte = [200: "OK", 400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found", 413: "Too Large", 500: "Error"]
        var kopf = "HTTP/1.1 \(status) \(texte[status] ?? "OK")\r\nContent-Type: \(art)\r\nContent-Length: \(inhalt.count)\r\n"
        kopf += "Cache-Control: no-store\r\nConnection: close\r\n\r\n"
        return Data(kopf.utf8) + inhalt
    }
}

final class Server {
    let motor: Motor
    var listener: NWListener?
    var nurLokal = true
    var webOrdner: URL
    // Kopplung
    var pin: String?
    var pinBis = Date.distantPast
    var fehlversuche: [String: (Int, Date)] = [:]
    var fehlversucheGesamt = 0
    // Hochgeladene Proben (zuhause testen). Bearbeitet wird in einer eigenen Warteschlange: Eine lange Aufnahme
    // braucht Sekunden, und in der Zeit muss der Motor weiter antworten (sonst hielten Wächter und Lichtsteuerung
    // ihn für abgestürzt).
    // Rückgängig pro Kanal, nur der Klang (EQ, Kompressor, De-Esser, Tonhöhe, Pegel, Preset). Kanal-Zuordnung, An/Aus,
    // Stumm, Clean und „Effekte aus“ bleiben, wie sie sind: Rückgängig startet nie den Ton-Weg neu und schaltet nichts
    // laut. Die letzten 20 Stände; Änderungen mit weniger als 1,5 s Abstand (einen EQ-Punkt ziehen) sind ein Schritt.
    var verlauf = [[Linie]](repeating: [], count: LINIEN)
    var verlaufZuletzt = [Date](repeating: .distantPast, count: LINIEN)

    static func nurKlang(_ klang: Linie, sonst jetzt: Linie) -> Linie {
        var l = klang
        l.name = jetzt.name; l.an = jetzt.an; l.eingang = jetzt.eingang; l.ausgang = jetzt.ausgang
        l.ausgang_stereo = jetzt.ausgang_stereo; l.clean_kanal = jetzt.clean_kanal
        l.bypass = jetzt.bypass; l.clean = jetzt.clean; l.stumm = jetzt.stumm
        return l
    }

    /// Vor einer Änderung an Kanal i aufrufen (Steuer-Faden).
    func klangMerken(_ i: Int, vorher: Linie, nachher: Linie) {
        guard Server.nurKlang(vorher, sonst: Linie()) != Server.nurKlang(nachher, sonst: Linie()) else { return }
        let jetzt = Date()
        if jetzt.timeIntervalSince(verlaufZuletzt[i]) > 1.5 && verlauf[i].last != vorher {
            verlauf[i].append(vorher)
            if verlauf[i].count > 20 { verlauf[i].removeFirst() }
        }
        verlaufZuletzt[i] = jetzt
    }

    struct Probe { var original: URL; var vorher: URL; var nachher: URL; var angleichen: Bool; var aufnahme: [String: Any] }
    var proben: [String: Probe] = [:]
    var probenFassung = 0
    let probenSchlange = DispatchQueue(label: "gesang.proben", qos: .utility)
    var offeneVerbindungen = 0

    init(motor: Motor) {
        self.motor = motor
        webOrdner = Server.findeWebOrdner()
    }

    static func findeWebOrdner() -> URL {
        if let eigen = ProcessInfo.processInfo.environment["GESANG_WEB"], !eigen.isEmpty { return URL(fileURLWithPath: eigen) }
        if let res = Bundle.main.resourceURL?.appendingPathComponent("web"),
           FileManager.default.fileExists(atPath: res.appendingPathComponent("index.html").path) { return res }
        // Entwicklung: gesang/build/Gesang → gesang/web
        let programm = URL(fileURLWithPath: CommandLine.arguments[0]).resolvingSymlinksInPath()
        return programm.deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("web")
    }

    /// Starten oder neu starten (wenn sich „Handy-Zugriff“ geändert hat). Auf dem Steuer-Thread aufrufen.
    func starten() {
        let lokal = !motor.e.handy_an
        if listener != nil && lokal == nurLokal { return }
        listener?.cancel()
        nurLokal = lokal
        do {
            let parameter = NWParameters.tcp
            parameter.allowLocalEndpointReuse = true
            let port = NWEndpoint.Port(rawValue: GESANG_PORT)!
            let l: NWListener
            if lokal {
                parameter.requiredLocalEndpoint = NWEndpoint.hostPort(host: .ipv4(.loopback), port: port)
                l = try NWListener(using: parameter)
            } else {
                l = try NWListener(using: parameter, on: port)
            }
            l.newConnectionHandler = { [weak self] verbindung in self?.annehmen(verbindung) }
            l.stateUpdateHandler = { zustand in
                if case .failed(let fehler) = zustand {
                    FileHandle.standardError.write("Web-Server: \(fehler)\n".data(using: .utf8)!)
                    if case .posix(let code) = fehler, code == .EADDRINUSE { exit(5) }    // läuft schon (zweiter Motor)
                }
            }
            l.start(queue: motor.warteschlange)
            listener = l
        } catch {
            FileHandle.standardError.write("Web-Server startet nicht: \(error)\n".data(using: .utf8)!)
        }
    }

    private func annehmen(_ v: NWConnection) {
        let lokal: Bool
        if case .hostPort(let host, _) = v.endpoint {
            let h = "\(host)"
            lokal = h == "127.0.0.1" || h == "::1" || h.hasSuffix("127.0.0.1")
        } else { lokal = false }
        // Zu viele offene Verbindungen aus dem WLAN (zum Beispiel jemand, der sie absichtlich offen hält): ablehnen.
        // Vom Mac selbst (Fenster, Wächter, Lichtsteuerung) immer annehmen.
        if !lokal {
            guard offeneVerbindungen < 64 else { v.cancel(); return }
            offeneVerbindungen += 1
            v.stateUpdateHandler = { [weak self] zustand in
                if case .cancelled = zustand { self?.offeneVerbindungen -= 1 }     // jede Verbindung endet mit cancel()
            }
        }
        v.start(queue: motor.warteschlange)
        var puffer = Data()
        // Kommt 15 s lang nichts mehr, Verbindung zu (sonst bliebe sie ewig offen)
        var wecker: DispatchWorkItem?
        func weckerStellen() {
            wecker?.cancel()
            let w = DispatchWorkItem { v.cancel() }
            wecker = w
            motor.warteschlange.asyncAfter(deadline: .now() + 15, execute: w)
        }
        weckerStellen()
        let adresse = "\(v.endpoint)"
        func weiter() {
            v.receive(minimumIncompleteLength: 1, maximumLength: 1 << 20) { [weak self] daten, _, fertig, fehler in
                guard let self = self else { v.cancel(); return }
                if let d = daten { puffer.append(d); weckerStellen() }
                if puffer.count > Anfrage.hoechstens + 65536 { wecker?.cancel(); self.senden(v, .fehler("Zu groß.", status: 413)); return }
                if var anfrage = Anfrage.lesen(puffer) {
                    wecker?.cancel()
                    if anfrage.kaputt { self.senden(v, .fehler("Kaputte Anfrage.")); return }
                    anfrage.lokal = lokal
                    if let antwort = self.beantworten(anfrage, adresse: adresse, spaeter: { self.senden(v, $0) }) {
                        self.senden(v, antwort)
                    }
                    return
                }
                if fertig || fehler != nil { wecker?.cancel(); v.cancel(); return }
                weiter()
            }
        }
        weiter()
    }

    private func senden(_ v: NWConnection, _ a: Antwort) {
        v.send(content: a.daten, completion: .contentProcessed { _ in v.cancel() })
    }

    // MARK: Antworten

    /// Kommt die Anfrage von einer fremden Webseite im Browser des Macs? (Sie dürfte sonst über 127.0.0.1 alles,
    /// zum Beispiel Gesang beenden.) Vom Mac selbst nur mit Host 127.0.0.1/localhost; schickt der Browser eine Herkunft
    /// (Origin), muss sie die eigene Adresse sein.
    func fremd(_ a: Anfrage) -> Bool {
        let host = (a.kopf["host"] ?? "").lowercased()
        if a.lokal {
            let name = host.hasPrefix("[") ? String(host.dropFirst().prefix(while: { $0 != "]" }))
                                          : String(host.split(separator: ":").first ?? "")
            if !["127.0.0.1", "localhost", "::1", ""].contains(name) { return true }
        }
        if let herkunft = a.kopf["origin"]?.lowercased(), herkunft != "http://" + host { return true }
        return false
    }

    // MARK: Show-Modus
    // Am Mac ein- und ausschalten (Setup). Dann geht nichts, was den Ton kurz unterbricht (Eingang, Rückweg, Kanal an/aus,
    // Gerät, Puffer), und kein „Zuhause testen“ (Rechenzeit). Handys und iPads dürfen nur noch Stumm, Clean, Effekte aus
    // und den EQ – damit niemand aus Versehen mitten im Lied den Kompressor-Preset wechselt.
    static let handyImShow: Set<String> = ["stumm", "clean", "bypass", "baender", "lowcut_an", "lowcut_hz", "lowcut_steil",
                                           "highcut_an", "highcut_hz"]
    static let unterbricht: Set<String> = ["eingang", "ausgang", "ausgang_stereo", "an"]

    func imShowModus(_ a: Anfrage) -> Antwort? {
        guard a.methode == "POST" else { return nil }
        let handyText = "Show-Modus: Am Handy gehen nur Stumm, Clean, Effekte aus und EQ. Alles andere am Mac."
        let unterbrichtText = "Show-Modus: Das würde den Ton kurz unterbrechen. Erst am Mac im Setup den Show-Modus ausschalten."
        if a.pfad.hasPrefix("/api/datei") { return .fehler("Show-Modus: „Zuhause testen“ geht erst nach der Show.", status: 409) }
        if a.pfad == "/api/testton" { return .fehler("Show-Modus: Kein Testton während der Show.", status: 409) }
        if a.pfad == "/api/setzen" {
            let j = a.json
            if let i = j["linie"] as? Int, (0..<LINIEN).contains(i), let werte = j["werte"] as? [String: Any] {
                let alt = (try? JSONSerialization.jsonObject(with: JSONEncoder().encode(motor.e.linien[i]))) as? [String: Any] ?? [:]
                let geaendert = werte.keys.filter { k in
                    guard let v = werte[k] else { return false }
                    return !(alt[k].map { NSDictionary(dictionary: ["x": $0]).isEqual(to: ["x": v]) } ?? false)
                }
                if geaendert.contains(where: { Server.unterbricht.contains($0) }) { return .fehler(unterbrichtText, status: 409) }
                if !a.lokal && geaendert.contains(where: { !Server.handyImShow.contains($0) }) { return .fehler(handyText, status: 403) }
                return nil
            }
            if let werte = j["global"] as? [String: Any] {
                if !a.lokal { return .fehler(handyText, status: 403) }
                if let g = werte["geraet"] as? String, g != motor.e.geraet { return .fehler(unterbrichtText, status: 409) }
                if let p = werte["puffer"] as? Int, p != motor.e.puffer { return .fehler(unterbrichtText, status: 409) }
                return nil
            }
            return nil
        }
        if !a.lokal && a.pfad != "/api/erneut" { return .fehler(handyText, status: 403) }
        return nil
    }

    /// Antwort sofort, oder nil: dann kommt sie später über `spaeter` (Aufnahme bearbeiten).
    func beantworten(_ a: Anfrage, adresse: String, spaeter: @escaping (Antwort) -> Void) -> Antwort? {
        if fremd(a) { return .fehler("Nicht erlaubt (fremde Seite).", status: 403) }
        if a.pfad == "/" || a.pfad == "/index.html" { return datei("index.html") }
        if a.pfad.hasPrefix("/static/") { return datei(String(a.pfad.dropFirst("/static/".count))) }
        guard a.pfad.hasPrefix("/api/") else { return .fehler("Gibt es nicht.", status: 404) }
        if a.pfad == "/api/koppeln" && a.methode == "POST" { return koppeln(a, adresse: adresse) }
        if !a.lokal && !erlaubt(a) { return .fehler("Nicht gekoppelt. Am Mac im Gesang-Programm „Handy koppeln“ drücken.", status: 401) }
        if motor.e.show_modus, let nein = imShowModus(a) { return nein }
        let m = motor
        switch (a.methode, a.pfad) {
        case ("GET", "/api/stand"):
            var s = m.stand()
            s["rueckgaengig"] = verlauf.map { $0.count }
            s["show_modus"] = m.e.show_modus                  // auch Handys sehen sofort „SHOW“
            return .json(s)
        case ("POST", "/api/rueckgaengig"):
            guard let i = a.json["linie"] as? Int, (0..<LINIEN).contains(i) else { return .fehler("Linie fehlt.") }
            guard let alt = verlauf[i].popLast() else { return .fehler("Nichts mehr zum Rückgängigmachen.") }
            var neu = m.e
            neu.linien[i] = Server.nurKlang(alt, sonst: m.e.linien[i])
            verlaufZuletzt[i] = .distantPast                // die nächste Änderung ist wieder ein eigener Schritt
            m.setzen(neu)
            return .json(["einstellungen": m.e.fuerAnzeige(), "rueckgaengig": verlauf.map { $0.count }])
        case ("GET", "/api/einstellungen"):
            return .json(m.e.fuerAnzeige())
        case ("POST", "/api/setzen"):
            let j = a.json
            var neu = m.e
            if let i = j["linie"] as? Int, (0..<LINIEN).contains(i), let werte = j["werte"] as? [String: Any] {
                guard let l = zusammenfuehren(neu.linien[i], werte) else { return .fehler("Ungültige Werte.") }
                klangMerken(i, vorher: neu.linien[i], nachher: l)
                neu.linien[i] = l
            } else if let werte = j["global"] as? [String: Any] {
                var erlaubteWerte = werte
                erlaubteWerte.removeValue(forKey: "gekoppelt")
                erlaubteWerte.removeValue(forKey: "linien")
                if !a.lokal { erlaubteWerte.removeValue(forKey: "handy_an"); erlaubteWerte.removeValue(forKey: "show_modus") }   // nur am Mac
                if let s = erlaubteWerte["show_modus"] as? Bool, s != m.e.show_modus {
                    protokollieren(s ? "Show-Modus AN" : "Show-Modus aus", wer: "Bedienung")
                }
                guard let e = zusammenfuehren(neu, erlaubteWerte) else { return .fehler("Ungültige Werte.") }
                neu = e
                neu.gekoppelt = m.e.gekoppelt
            } else {
                return .fehler("Erwartet: {\"linie\": 0, \"werte\": {...}} oder {\"global\": {...}}")
            }
            m.setzen(neu)
            starten()                                   // falls sich „Handy-Zugriff“ geändert hat
            return .json(["einstellungen": m.e.fuerAnzeige()])
        case ("GET", "/api/presets"):
            return .json(["linien": linienPresets.map { ["name": $0.name, "gruppe": $0.gruppe] },
                          "eigene": eigenePresetNamen(), "komp": kompPresets.map { $0.name }])
        case ("POST", "/api/preset"):
            let j = a.json
            guard let i = j["linie"] as? Int, (0..<LINIEN).contains(i), let name = j["name"] as? String,
                  let l = presetAnwenden(name, auf: m.e.linien[i]) else { return .fehler("Preset gibt es nicht.") }
            var neu = m.e
            verlaufZuletzt[i] = .distantPast                // ein Preset ist immer ein eigener Schritt …
            klangMerken(i, vorher: neu.linien[i], nachher: l)
            verlaufZuletzt[i] = .distantPast                // … und die Änderung danach auch
            neu.linien[i] = l
            m.setzen(neu)
            return .json(["einstellungen": m.e.fuerAnzeige()])
        case ("POST", "/api/komp_preset"):
            let j = a.json
            guard let i = j["linie"] as? Int, (0..<LINIEN).contains(i), let name = j["name"] as? String else { return .fehler("Linie und Name fehlen.") }
            var neu = m.e
            guard kompAnwenden(name, &neu.linien[i]) else { return .fehler("Kompressor-Preset gibt es nicht.") }
            klangMerken(i, vorher: m.e.linien[i], nachher: neu.linien[i])
            m.setzen(neu)
            return .json(["einstellungen": m.e.fuerAnzeige()])
        case ("POST", "/api/preset/speichern"):
            let j = a.json
            guard let i = j["linie"] as? Int, (0..<LINIEN).contains(i), let name = j["name"] as? String else { return .fehler("Linie und Name fehlen.") }
            do { try eigenesPresetSpeichern(name, m.e.linien[i]) } catch { return .fehler(error.localizedDescription) }
            return .json(["eigene": eigenePresetNamen()])
        case ("POST", "/api/preset/loeschen"):
            guard let name = a.json["name"] as? String else { return .fehler("Name fehlt.") }
            eigenesPresetLoeschen(name)
            return .json(["eigene": eigenePresetNamen()])
        case ("POST", "/api/erneut"):
            guard let i = a.json["linie"] as? Int else { return .fehler("Linie fehlt.") }
            m.erneutVersuchen(i)
            return .json(m.stand())
        case ("GET", "/api/geraete"):
            return .json(alleGeraete().map { ["name": $0.name, "eingaenge": $0.eingaenge, "ausgaenge": $0.ausgaenge, "rate": $0.rate] })
        case ("POST", "/api/koppeln/fenster"):
            guard a.lokal else { return .fehler("Nur am Mac.", status: 403) }
            return .json(koppelFenster())
        case ("POST", "/api/koppeln/entfernen"):
            guard a.lokal else { return .fehler("Nur am Mac.", status: 403) }
            var neu = m.e
            if a.json["alle"] as? Bool == true { neu.gekoppelt = [] }
            else if let n = a.json["nummer"] as? Int, neu.gekoppelt.indices.contains(n) { neu.gekoppelt.remove(at: n) }
            m.setzen(neu)
            return .json(["gekoppelt": m.e.gekoppelt.map { ["name": $0.name, "seit": $0.seit] }])
        case ("GET", "/api/koppeln/liste"):
            return .json(["gekoppelt": m.e.gekoppelt.map { ["name": $0.name, "seit": $0.seit] }, "handy_an": m.e.handy_an])
        case ("POST", "/api/datei"):
            probeBearbeiten(a, fertig: spaeter)
            return nil
        case ("GET", "/api/szenen"):
            return .json(["namen": szenenLesen().keys.sorted()])
        case ("POST", "/api/szene/speichern"):
            let name = String((a.json["name"] as? String ?? "").trimmingCharacters(in: .whitespaces).prefix(40))
            guard !name.isEmpty else { return .fehler("Name fehlt.") }
            var szenen = szenenLesen()
            guard szenen[name] != nil || szenen.count < 50 else { return .fehler("Höchstens 50 Szenen.") }
            szenen[name] = m.e.linien.map { Server.nurKlang($0, sonst: Linie()) }
            do { try szenenSchreiben(szenen) } catch { return .fehler(error.localizedDescription) }
            protokollieren("Szene gespeichert: \(name)", wer: "Bedienung")
            return .json(["namen": szenen.keys.sorted()])
        case ("POST", "/api/szene/laden"):
            guard let name = a.json["name"] as? String, let szene = szenenLesen()[name] else { return .fehler("Szene gibt es nicht.") }
            var neu = m.e
            for i in 0..<LINIEN {
                let l = Server.nurKlang(szene[i], sonst: m.e.linien[i])
                verlaufZuletzt[i] = .distantPast            // eine Szene ist pro Kanal ein eigener Rückgängig-Schritt
                klangMerken(i, vorher: m.e.linien[i], nachher: l)
                verlaufZuletzt[i] = .distantPast
                neu.linien[i] = l
            }
            m.setzen(neu)
            protokollieren("Szene geladen: \(name)", wer: "Bedienung")
            return .json(["einstellungen": m.e.fuerAnzeige()])
        case ("POST", "/api/szene/loeschen"):
            guard let name = a.json["name"] as? String else { return .fehler("Name fehlt.") }
            var szenen = szenenLesen()
            szenen.removeValue(forKey: name)
            do { try szenenSchreiben(szenen) } catch { return .fehler(error.localizedDescription) }
            return .json(["namen": szenen.keys.sorted()])
        case ("POST", "/api/einpegeln"):
            // Antwortet nach der Messzeit (Standard 10 s): solange am Mikro singen oder sprechen
            guard let i = a.json["linie"] as? Int else { return .fehler("Linie fehlt.") }
            if let grund = m.einpegelnMoeglich(i) { return .fehler(grund, status: 409) }
            let sekunden = min(max(a.json["sekunden"] as? Double ?? 10, 2), 20)
            let kette = m.linien[i], start = kette.ringZahl
            m.warteschlange.asyncAfter(deadline: .now() + sekunden) {
                let ergebnis = Motor.einpegelnAuswerten(kette, ab: start, eingangDb: m.e.linien[i].eingang_db)
                protokollieren("Einpegeln \(m.e.linien[i].name): \(ergebnis["text"] ?? "")", wer: "Bedienung")
                spaeter(.json(ergebnis))
            }
            return nil
        case ("POST", "/api/testton"):
            guard let i = a.json["linie"] as? Int else { return .fehler("Linie fehlt.") }
            if let grund = m.testton(i) { return .fehler(grund, status: 409) }
            return .json(["ok": true, "sekunden": 2])
        case ("POST", "/api/sicher_aus"):
            m.sicherheitsmodusBeenden()
            return .json(m.stand())
        case ("GET", "/api/protokoll"):
            return .json(["zeilen": protokollLesen(zeilen: Int(a.abfrage["zeilen"] ?? "") ?? 200)])
        case ("POST", "/api/beenden"):
            guard a.lokal else { return .fehler("Nur am Mac.", status: 403) }
            m.absichtlichBeenden()
            return .json(["ok": true])
        case ("POST", "/api/test_haengen"):          // nur im Test mit Simulation: Ton-Faden hängt (Wachhund prüfen)
            guard ProcessInfo.processInfo.environment["GESANG_TEST"] == "1", let sim = m.sim else { return .fehler("Nur im Test.", status: 403) }
            if let s = a.json["sekunden"] as? Double { sim.haengenSekunden = s }
            if let l = a.json["lesefehler"] as? Bool { sim.lesefehlerSimulieren = l }
            return .json(["ok": true])
        case ("POST", "/api/test_fehler"):
            guard ProcessInfo.processInfo.environment["GESANG_TEST"] == "1", let i = a.json["linie"] as? Int,
                  let s = a.json["station"] as? String, let st = Station.alle.first(where: { $0.schluessel == s }),
                  m.linien.indices.contains(i) else { return .fehler("Nur im Test.", status: 403) }
            m.linien[i].testFehler |= 1 << st.rawValue
            return .json(["ok": true])
        default:
            if a.methode == "GET", a.pfad.hasPrefix("/api/datei/") { return probeLiefern(a.pfad) }
            if a.methode == "POST", a.pfad.hasPrefix("/api/datei/"), a.pfad.hasSuffix("/neu") { probeNeu(a, fertig: spaeter); return nil }
            return .fehler("Gibt es nicht.", status: 404)
        }
    }

    private func datei(_ name: String) -> Antwort {
        let teile = name.split(separator: "/")
        guard !teile.isEmpty, !teile.contains(where: { $0 == ".." || $0.hasPrefix(".") }) else { return .fehler("Gibt es nicht.", status: 404) }
        let url = teile.reduce(webOrdner) { $0.appendingPathComponent(String($1)) }
        guard let daten = try? Data(contentsOf: url) else { return .fehler("Gibt es nicht.", status: 404) }
        let arten = ["html": "text/html; charset=utf-8", "js": "text/javascript; charset=utf-8", "css": "text/css; charset=utf-8",
                     "png": "image/png", "svg": "image/svg+xml", "json": "application/json", "webmanifest": "application/manifest+json"]
        return Antwort(status: 200, art: arten[url.pathExtension] ?? "application/octet-stream", inhalt: daten)
    }

    // MARK: Kopplung

    static func fingerabdruck(_ token: String) -> String {
        SHA256.hash(data: Data(token.utf8)).map { String(format: "%02x", $0) }.joined()
    }

    private func erlaubt(_ a: Anfrage) -> Bool {
        guard motor.e.handy_an, let token = a.kopf["x-gesang-token"] ?? a.abfrage["token"], !token.isEmpty else { return false }
        let fp = Server.fingerabdruck(token)
        return motor.e.gekoppelt.contains { $0.hash == fp }
    }

    func koppelFenster() -> [String: Any] {
        pin = String(format: "%06d", Int.random(in: 0...999_999))
        pinBis = Date().addingTimeInterval(300)
        fehlversuche = [:]; fehlversucheGesamt = 0
        if !motor.e.handy_an {
            var neu = motor.e
            neu.handy_an = true
            motor.setzen(neu)
            starten()
        }
        var links: [String] = []
        if let name = SCDynamicStoreCopyLocalHostName(nil) as String? { links.append("http://\(name).local:\(GESANG_PORT)/?pin=\(pin!)") }
        links += lanAdressen().map { "http://\($0):\(GESANG_PORT)/?pin=\(pin!)" }
        var antwort: [String: Any] = ["pin": pin!, "rest_s": 300, "links": links]
        if let erster = links.first, let png = qrPng(erster) { antwort["qr"] = "data:image/png;base64," + png.base64EncodedString() }
        return antwort
    }

    private func koppeln(_ a: Anfrage, adresse: String) -> Antwort {
        let ip = adresse.split(separator: ":").first.map(String.init) ?? adresse
        guard let p = pin, Date() < pinBis else { return .fehler("Am Mac zuerst „Handy koppeln“ drücken (das Fenster ist zu).", status: 403) }
        if let (anzahl, bis) = fehlversuche[ip], anzahl >= 5, Date() < bis {
            return .fehler("Zu viele falsche PINs. Bitte 30 s warten.", status: 403)
        }
        let eingabe = (a.json["pin"] as? String ?? "").replacingOccurrences(of: " ", with: "")
        guard eingabe == p else {
            let alt = fehlversuche[ip] ?? (0, Date.distantPast)
            fehlversuche[ip] = (alt.0 + 1, Date().addingTimeInterval(30))
            fehlversucheGesamt += 1
            if fehlversucheGesamt >= 30 { pin = nil }
            return .fehler("Falsche PIN.", status: 403)
        }
        var bytes = [UInt8](repeating: 0, count: 32)
        _ = SecRandomCopyBytes(kSecRandomDefault, bytes.count, &bytes)
        let token = Data(bytes).base64EncodedString().replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
        let name = String((a.json["name"] as? String ?? "Handy").prefix(40))
        var neu = motor.e
        neu.gekoppelt.append(Gekoppelt(name: name, hash: Server.fingerabdruck(token),
                                       seit: DateFormatter.localizedString(from: Date(), dateStyle: .short, timeStyle: .short)))
        motor.setzen(neu)
        pin = nil                                                          // ein Fenster koppelt genau ein Gerät
        return .json(["token": token])
    }

    func lanAdressen() -> [String] {
        var liste: [String] = []
        var anfang: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&anfang) == 0, let erster = anfang else { return [] }
        defer { freeifaddrs(anfang) }
        var zeiger: UnsafeMutablePointer<ifaddrs>? = erster
        while let z = zeiger {
            let ifa = z.pointee
            if let adr = ifa.ifa_addr, adr.pointee.sa_family == UInt8(AF_INET),
               (ifa.ifa_flags & UInt32(IFF_LOOPBACK)) == 0, (ifa.ifa_flags & UInt32(IFF_UP)) != 0 {
                var text = [CChar](repeating: 0, count: Int(NI_MAXHOST))
                if getnameinfo(adr, socklen_t(adr.pointee.sa_len), &text, socklen_t(text.count), nil, 0, NI_NUMERICHOST) == 0 {
                    let s = String(cString: text)
                    if !s.hasPrefix("169.254.") && !liste.contains(s) { liste.append(s) }
                }
            }
            zeiger = ifa.ifa_next
        }
        return liste
    }

    func qrPng(_ text: String) -> Data? {
        guard let filter = CIFilter(name: "CIQRCodeGenerator") else { return nil }
        filter.setValue(Data(text.utf8), forKey: "inputMessage")
        filter.setValue("M", forKey: "inputCorrectionLevel")
        guard let bild = filter.outputImage?.transformed(by: CGAffineTransform(scaleX: 8, y: 8)) else { return nil }
        return CIContext().pngRepresentation(of: bild, format: .RGBA8, colorSpace: CGColorSpaceCreateDeviceRGB())
    }

    // MARK: Zuhause testen: Aufnahme bearbeiten

    private func probeBearbeiten(_ a: Anfrage, fertig: @escaping (Antwort) -> Void) {
        guard !a.inhalt.isEmpty else { fertig(.fehler("Keine Datei.")); return }
        let i = Int(a.abfrage["linie"] ?? "0") ?? 0
        guard (0..<LINIEN).contains(i) else { fertig(.fehler("Linie gibt es nicht.")); return }
        let ordner = FileManager.default.temporaryDirectory.appendingPathComponent("gesang-proben")
        let id = String(UUID().uuidString.prefix(8).lowercased())
        let endung = URL(fileURLWithPath: a.abfrage["name"] ?? "probe.wav").pathExtension.lowercased()
        let original = ordner.appendingPathComponent("\(id)-original.\(["wav", "m4a", "aif", "aiff", "mp3", "caf"].contains(endung) ? endung : "wav")")
        let vorher = ordner.appendingPathComponent("\(id)-vorher.wav")
        let nachher = ordner.appendingPathComponent("\(id)-nachher.wav")
        let angleichen = a.abfrage["angleichen"] != "0"
        var linie = motor.e.linien[i]                       // Fassung von jetzt (gehört dem Steuer-Faden)
        linie.an = true; linie.stumm = false; linie.clean = false; linie.bypass = false
        let inhalt = a.inhalt
        probenSchlange.async { [weak self] in
            var antwort: Antwort
            var aufnahme: [String: Any] = [:]
            do {
                try FileManager.default.createDirectory(at: ordner, withIntermediateDirectories: true)
                try inhalt.write(to: original)
                aufnahme = try aufnahmeVorbereiten(ein: original, aus: vorher, angleichen: angleichen)
                let messung = try dateiBearbeiten(ein: vorher, aus: nachher, linie: linie)
                antwort = .json(["id": id, "vorher": "/api/datei/\(id)/vorher", "nachher": "/api/datei/\(id)/nachher",
                                 "messung": messung, "aufnahme": aufnahme])
            } catch {
                for u in [original, vorher, nachher] { try? FileManager.default.removeItem(at: u) }
                antwort = .fehler("Die Datei ließ sich nicht lesen (\(error.localizedDescription)). Geht: WAV, M4A (Sprachmemo), AIFF, MP3.")
            }
            guard let self = self else { return }
            self.motor.warteschlange.async {
                if antwort.status == 200 {
                    self.proben[id] = Probe(original: original, vorher: vorher, nachher: nachher, angleichen: angleichen,
                                            aufnahme: aufnahme)
                    if self.proben.count > 10, let alt = self.proben.keys.first(where: { $0 != id }), let p = self.proben[alt] {
                        for u in [p.original, p.vorher, p.nachher] { try? FileManager.default.removeItem(at: u) }
                        self.proben.removeValue(forKey: alt)
                    }
                }
                fertig(antwort)
            }
        }
    }

    /// Die schon hochgeladene Aufnahme mit den Einstellungen von JETZT neu bearbeiten (die Oberfläche ruft das nach
    /// jeder Änderung auf). Früher blieb „Nachher“ auf dem Stand vom Hochladen – Drehen am EQ änderte nichts Hörbares.
    private func probeNeu(_ a: Anfrage, fertig: @escaping (Antwort) -> Void) {
        let teile = a.pfad.split(separator: "/")          // api, datei, id, neu
        guard teile.count == 4, let p = proben[String(teile[2])] else {
            fertig(.fehler("Die Aufnahme gibt es nicht mehr – bitte noch einmal hineinziehen.", status: 404)); return
        }
        let i = Int(a.abfrage["linie"] ?? "0") ?? 0
        guard (0..<LINIEN).contains(i) else { fertig(.fehler("Linie gibt es nicht.")); return }
        var linie = motor.e.linien[i]
        linie.an = true; linie.stumm = false; linie.clean = false; linie.bypass = false
        let id = String(teile[2])
        probenFassung += 1
        let fassung = probenFassung
        let ordner = p.vorher.deletingLastPathComponent()
        let neu = ordner.appendingPathComponent("\(id)-nachher-\(fassung).wav")
        // „Auf Bühnenpegel angleichen“ umgeschaltet: „Vorher“ neu vorbereiten (beide Spieler hören dieselbe Fassung)
        let angleichen = a.abfrage["angleichen"].map { $0 != "0" } ?? p.angleichen
        let neuesVorher = angleichen != p.angleichen ? ordner.appendingPathComponent("\(id)-vorher-\(fassung).wav") : nil
        probenSchlange.async { [weak self] in
            var antwort: Antwort
            var aufnahme = p.aufnahme
            do {
                if let v = neuesVorher { aufnahme = try aufnahmeVorbereiten(ein: p.original, aus: v, angleichen: angleichen) }
                let messung = try dateiBearbeiten(ein: neuesVorher ?? p.vorher, aus: neu, linie: linie)
                antwort = .json(["id": id, "nachher": "/api/datei/\(id)/nachher?f=\(fassung)",
                                 "vorher": "/api/datei/\(id)/vorher?f=\(neuesVorher == nil ? 0 : fassung)",
                                 "messung": messung, "aufnahme": aufnahme])
            } catch {
                antwort = .fehler("Neu bearbeiten ging nicht (\(error.localizedDescription)).")
            }
            guard let self = self else { return }
            self.motor.warteschlange.async {
                if antwort.status == 200, var alt = self.proben[id] {
                    if alt.nachher != neu { try? FileManager.default.removeItem(at: alt.nachher) }
                    alt.nachher = neu
                    if let v = neuesVorher {
                        if alt.vorher != v { try? FileManager.default.removeItem(at: alt.vorher) }
                        alt.vorher = v; alt.angleichen = angleichen; alt.aufnahme = aufnahme
                    }
                    self.proben[id] = alt
                } else {
                    try? FileManager.default.removeItem(at: neu)
                    if let v = neuesVorher { try? FileManager.default.removeItem(at: v) }
                }
                fertig(antwort)
            }
        }
    }

    private func probeLiefern(_ pfad: String) -> Antwort {
        let teile = pfad.split(separator: "/")          // api, datei, id, vorher|nachher
        guard teile.count == 4, let p = proben[String(teile[2])] else { return .fehler("Gibt es nicht.", status: 404) }
        let url = teile[3] == "vorher" ? p.vorher : p.nachher
        guard let daten = try? Data(contentsOf: url) else { return .fehler("Gibt es nicht.", status: 404) }
        let arten = ["wav": "audio/wav", "m4a": "audio/mp4", "aif": "audio/aiff", "aiff": "audio/aiff", "mp3": "audio/mpeg", "caf": "audio/x-caf"]
        return Antwort(status: 200, art: arten[url.pathExtension] ?? "application/octet-stream", inhalt: daten)
    }
}
