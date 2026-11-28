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

    var json: [String: Any] { (try? JSONSerialization.jsonObject(with: inhalt)) as? [String: Any] ?? [:] }

    /// Ganze Anfrage im Puffer? Dann zerlegen.
    static func lesen(_ daten: Data) -> Anfrage? {
        guard let ende = daten.range(of: Data("\r\n\r\n".utf8)) else { return nil }
        guard let kopfText = String(data: daten[..<ende.lowerBound], encoding: .utf8) else { return nil }
        var zeilen = kopfText.components(separatedBy: "\r\n")
        let erste = zeilen.removeFirst().split(separator: " ")
        guard erste.count >= 2 else { return nil }
        var a = Anfrage()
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
        let laenge = Int(a.kopf["content-length"] ?? "0") ?? 0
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
        kopf += "Cache-Control: no-store\r\nConnection: close\r\nAccess-Control-Allow-Origin: *\r\n\r\n"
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
    // Hochgeladene Proben (zuhause testen)
    var proben: [String: (vorher: URL, nachher: URL)] = [:]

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
        v.start(queue: motor.warteschlange)
        var puffer = Data()
        let lokal: Bool
        if case .hostPort(let host, _) = v.endpoint {
            let h = "\(host)"
            lokal = h == "127.0.0.1" || h == "::1" || h.hasSuffix("127.0.0.1")
        } else { lokal = false }
        let adresse = "\(v.endpoint)"
        func weiter() {
            v.receive(minimumIncompleteLength: 1, maximumLength: 1 << 20) { [weak self] daten, _, fertig, fehler in
                guard let self = self else { v.cancel(); return }
                if let d = daten { puffer.append(d) }
                if puffer.count > 60 << 20 { self.senden(v, .fehler("Zu groß.", status: 413)); return }
                if var anfrage = Anfrage.lesen(puffer) {
                    anfrage.lokal = lokal
                    self.senden(v, self.beantworten(anfrage, adresse: adresse))
                    return
                }
                if fertig || fehler != nil { v.cancel(); return }
                weiter()
            }
        }
        weiter()
    }

    private func senden(_ v: NWConnection, _ a: Antwort) {
        v.send(content: a.daten, completion: .contentProcessed { _ in v.cancel() })
    }

    // MARK: Antworten

    func beantworten(_ a: Anfrage, adresse: String) -> Antwort {
        if a.pfad == "/" || a.pfad == "/index.html" { return datei("index.html") }
        if a.pfad.hasPrefix("/static/") { return datei(String(a.pfad.dropFirst("/static/".count))) }
        guard a.pfad.hasPrefix("/api/") else { return .fehler("Gibt es nicht.", status: 404) }
        if a.pfad == "/api/koppeln" && a.methode == "POST" { return koppeln(a, adresse: adresse) }
        if !a.lokal && !erlaubt(a) { return .fehler("Nicht gekoppelt. Am Mac im Gesang-Programm „Handy koppeln“ drücken.", status: 401) }
        let m = motor
        switch (a.methode, a.pfad) {
        case ("GET", "/api/stand"):
            return .json(m.stand())
        case ("GET", "/api/einstellungen"):
            return .json(m.e.fuerAnzeige())
        case ("POST", "/api/setzen"):
            let j = a.json
            var neu = m.e
            if let i = j["linie"] as? Int, (0..<LINIEN).contains(i), let werte = j["werte"] as? [String: Any] {
                guard let l = zusammenfuehren(neu.linien[i], werte) else { return .fehler("Ungültige Werte.") }
                neu.linien[i] = l
            } else if let werte = j["global"] as? [String: Any] {
                var erlaubteWerte = werte
                erlaubteWerte.removeValue(forKey: "gekoppelt")
                erlaubteWerte.removeValue(forKey: "linien")
                if !a.lokal { erlaubteWerte.removeValue(forKey: "handy_an") }     // nur am Mac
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
            neu.linien[i] = l
            m.setzen(neu)
            return .json(["einstellungen": m.e.fuerAnzeige()])
        case ("POST", "/api/komp_preset"):
            let j = a.json
            guard let i = j["linie"] as? Int, (0..<LINIEN).contains(i), let name = j["name"] as? String else { return .fehler("Linie und Name fehlen.") }
            var neu = m.e
            guard kompAnwenden(name, &neu.linien[i]) else { return .fehler("Kompressor-Preset gibt es nicht.") }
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
            return probeBearbeiten(a)
        case ("POST", "/api/beenden"):
            guard a.lokal else { return .fehler("Nur am Mac.", status: 403) }
            m.warteschlange.asyncAfter(deadline: .now() + 0.2) { m.stoppen(); exit(0) }
            return .json(["ok": true])
        case ("POST", "/api/test_fehler"):
            guard ProcessInfo.processInfo.environment["GESANG_TEST"] == "1", let i = a.json["linie"] as? Int,
                  let s = a.json["station"] as? String, let st = Station.alle.first(where: { $0.schluessel == s }),
                  m.linien.indices.contains(i) else { return .fehler("Nur im Test.", status: 403) }
            m.linien[i].testFehler |= 1 << st.rawValue
            return .json(["ok": true])
        default:
            if a.methode == "GET", a.pfad.hasPrefix("/api/datei/") { return probeLiefern(a.pfad) }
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

    private func probeBearbeiten(_ a: Anfrage) -> Antwort {
        guard !a.inhalt.isEmpty else { return .fehler("Keine Datei.") }
        let i = Int(a.abfrage["linie"] ?? "0") ?? 0
        guard (0..<LINIEN).contains(i) else { return .fehler("Linie gibt es nicht.") }
        let ordner = FileManager.default.temporaryDirectory.appendingPathComponent("gesang-proben")
        try? FileManager.default.createDirectory(at: ordner, withIntermediateDirectories: true)
        let id = UUID().uuidString.prefix(8).lowercased()
        let endung = URL(fileURLWithPath: a.abfrage["name"] ?? "probe.wav").pathExtension.lowercased()
        let vorher = ordner.appendingPathComponent("\(id)-vorher.\(["wav", "m4a", "aif", "aiff", "mp3", "caf"].contains(endung) ? endung : "wav")")
        let nachher = ordner.appendingPathComponent("\(id)-nachher.wav")
        do {
            try a.inhalt.write(to: vorher)
            var linie = motor.e.linien[i]
            linie.an = true; linie.stumm = false; linie.clean = false; linie.bypass = false
            let messung = try dateiBearbeiten(ein: vorher, aus: nachher, linie: linie)
            proben[String(id)] = (vorher, nachher)
            if proben.count > 10, let alt = proben.keys.first(where: { $0 != String(id) }) {
                try? FileManager.default.removeItem(at: proben[alt]!.vorher); try? FileManager.default.removeItem(at: proben[alt]!.nachher)
                proben.removeValue(forKey: alt)
            }
            return .json(["id": String(id), "vorher": "/api/datei/\(id)/vorher", "nachher": "/api/datei/\(id)/nachher", "messung": messung])
        } catch {
            return .fehler("Die Datei ließ sich nicht lesen (\(error.localizedDescription)). Geht: WAV, M4A (Sprachmemo), AIFF, MP3.")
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
