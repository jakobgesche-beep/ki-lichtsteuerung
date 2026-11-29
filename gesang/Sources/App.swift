// Die App: Fenster mit der Oberfläche (WKWebView auf http://127.0.0.1:8771/) und Wächter für den Ton-Motor.
//
// Der Motor läuft als eigener Prozess („Gesang --motor“). Stirbt er, startet der Wächter ihn nach 0,3 s neu
// (der Ton ist dann etwa eine halbe Sekunde weg, die Oberfläche zeigt es). Stirbt das Fenster, läuft der Motor
// weiter; beim nächsten Öffnen hängt sich das Fenster an den laufenden Motor.
// Fenster schließen beendet nichts. Beenden (⌘Q) fragt nach.
import AppKit
import AVFoundation
import WebKit

final class Waechter: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate {
    var fenster: NSWindow!
    var web: WKWebView!
    var motor: Process?
    var neustarts = 0
    var beendet = false
    var pruefUhr: Timer?
    var fehlPings = 0
    var absturzZeiten: [Date] = []                      // wann der Motor zuletzt unerwartet beendet wurde
    var aktivitaet: NSObjectProtocol?
    let adresse = URL(string: "http://127.0.0.1:\(GESANG_PORT)/")!

    func applicationDidFinishLaunching(_ notification: Notification) {
        // Kein App Nap: Liegt das Fenster hinten, muss die Motor-Prüfung trotzdem pünktlich laufen
        // (sonst könnte sie einen gesunden Motor für hängend halten)
        aktivitaet = ProcessInfo.processInfo.beginActivity(options: [.userInitiatedAllowingIdleSystemSleep, .latencyCritical],
                                                           reason: "Gesang überwacht den Ton-Motor")
        menueBauen()
        let konfiguration = WKWebViewConfiguration()
        konfiguration.websiteDataStore = .nonPersistent()
        web = WKWebView(frame: .zero, configuration: konfiguration)
        web.navigationDelegate = self
        web.uiDelegate = self
        fenster = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1280, height: 860),
                           styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        fenster.title = "Gesang"
        fenster.minSize = NSSize(width: 420, height: 400)
        fenster.contentView = web
        fenster.isReleasedWhenClosed = false
        fenster.setFrameAutosaveName("GesangFenster")
        fenster.center()
        fenster.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        laedt()
        // Gleich beim Öffnen nach dem Ton-Eingang fragen (macOS nennt es „Mikrofon“), solange das Fenster vorne ist –
        // nicht irgendwann später. Ohne Erlaubnis käme vom X32 nur Stille an (der Motor zeigt das dann groß an).
        if Bundle.main.object(forInfoDictionaryKey: "NSMicrophoneUsageDescription") != nil,
           AVCaptureDevice.authorizationStatus(for: .audio) == .notDetermined {
            AVCaptureDevice.requestAccess(for: .audio) { _ in }
        }
        motorSicherstellen()
        // Jede Sekunde: Antwortet der Motor? Sonst (zum Beispiel nach einem Absturz) neu starten.
        pruefUhr = Timer.scheduledTimer(withTimeInterval: 1.0, repeats: true) { [weak self] _ in self?.pruefen() }
    }

    func laedt() {
        web.loadHTMLString("""
            <html><body style="background:#0c0c0d;color:#8d9196;font:15px -apple-system;display:grid;place-items:center;height:90vh">
            <div><b style="color:#f2c200">Gesang</b> startet …</div></body></html>
            """, baseURL: nil)
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) { [weak self] in
            guard let self = self else { return }
            self.web.load(URLRequest(url: self.adresse))
        }
    }

    // Lädt die Seite nicht (Motor noch nicht da), in einer Sekunde nochmal
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) { [weak self] in
            guard let self = self else { return }
            self.web.load(URLRequest(url: self.adresse))
        }
    }

    // MARK: Motor

    func ping(_ fertig: @escaping (Bool) -> Void) {
        var anfrage = URLRequest(url: adresse.appendingPathComponent("api/stand"))
        anfrage.timeoutInterval = 1.5
        URLSession.shared.dataTask(with: anfrage) { daten, antwort, _ in
            let gut = (antwort as? HTTPURLResponse)?.statusCode == 200 && daten != nil
            DispatchQueue.main.async { fertig(gut) }
        }.resume()
    }

    func motorSicherstellen(sicher: Bool = false) {
        ping { [weak self] laeuft in
            guard let self = self, !laeuft, self.motor == nil, !self.beendet else { return }
            self.motorStarten(sicher: sicher)
        }
    }

    func motorStarten(sicher: Bool = false) {
        guard let programm = Bundle.main.executableURL else { return }
        let p = Process()
        p.executableURL = programm
        p.arguments = ["--motor"]
        var umgebung = ProcessInfo.processInfo.environment
        umgebung["GESANG_NEUSTARTS"] = String(neustarts)
        if sicher { umgebung["GESANG_SICHER"] = "1" } else { umgebung.removeValue(forKey: "GESANG_SICHER") }
        p.environment = umgebung
        p.terminationHandler = { [weak self] beendeterProzess in
            DispatchQueue.main.async {
                guard let self = self else { return }
                if self.motor === beendeterProzess { self.motor = nil }
                let code = beendeterProzess.terminationStatus
                let signal = beendeterProzess.terminationReason == .uncaughtSignal
                protokollieren("Ton-Motor beendet (" + (signal ? "Signal \(code)" : "Code \(code)") + ")", wer: "Wächter")
                if self.beendet { return }
                if !signal && code == 5 { return }                     // es läuft schon einer (Port belegt)
                // Absturz-Schutz: 3 unerwartete Enden in 60 s → Sicherheitsmodus (alle Kanäle CLEAN); ab 5 mit
                // Pause, damit ein Fehler, der sofort wieder kommt, nicht den Mac auslastet
                if signal || code != 0 { self.absturzZeiten.append(Date()) }
                self.absturzZeiten = self.absturzZeiten.filter { Date().timeIntervalSince($0) < 60 }
                let sicher = self.absturzZeiten.count >= 3
                let pause = self.absturzZeiten.count >= 5 ? 5.0 : 0.3
                if sicher { protokollieren("\(self.absturzZeiten.count) Abstürze in 60 s: Start im Sicherheitsmodus", wer: "Wächter") }
                self.neustarts += 1
                DispatchQueue.main.asyncAfter(deadline: .now() + pause) { self.motorSicherstellen(sicher: sicher) }
            }
        }
        do { try p.run(); motor = p } catch { NSLog("Gesang: Motor startet nicht: \(error)") }
    }

    func pruefen() {
        guard !beendet else { return }
        ping { [weak self] gut in
            guard let self = self else { return }
            if gut { self.fehlPings = 0; return }
            self.fehlPings += 1
            // Kein eigener Motor und 2 s keine Antwort (zum Beispiel ein alter, hängender Motor): neu starten
            if self.fehlPings >= 2 && self.motor == nil { self.fehlPings = 0; self.neustarts += 1; self.motorStarten() }
            // Eigener Motor antwortet 5-mal nicht (~5 s): hängt → hart beenden (SIGKILL, ein hängender Motor reagiert
            // auf SIGTERM nicht), der Wächter startet ihn neu. Nicht schneller: Bei viel Last auf dem Mac kann eine
            // Antwort länger dauern, und ein Neustart wäre dann selbst eine Ton-Lücke. (Ein abgestürzter Motor wird
            // sofort neu gestartet – das meldet terminationHandler.)
            if self.fehlPings >= 5, let m = self.motor {
                self.fehlPings = 0
                protokollieren("Ton-Motor antwortet seit 5 s nicht: hart beendet, startet neu", wer: "Wächter")
                kill(m.processIdentifier, SIGKILL)
            }
        }
    }

    // MARK: Beenden

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        let frage = NSAlert()
        frage.messageText = "Gesang beenden?"
        frage.informativeText = "Dann hört die Bearbeitung auf: Auf den Rückweg-Kanälen am X32 ist kein Ton mehr. Am Pult vorher auf die Clean-Kanäle wechseln."
        frage.addButton(withTitle: "Beenden")
        frage.addButton(withTitle: "Abbrechen")
        frage.alertStyle = .warning
        guard frage.runModal() == .alertFirstButtonReturn else { return .terminateCancel }
        beendet = true
        pruefUhr?.invalidate()
        if let m = motor {
            let pid = m.processIdentifier
            m.terminate()                               // SIGTERM: Der Motor meldet kurz „beendet“ und geht dann
            // Hängt er, nach 2,5 s hart beenden (sonst bliebe auch das Fenster hängen)
            DispatchQueue.global().asyncAfter(deadline: .now() + 2.5) { if m.isRunning { kill(pid, SIGKILL) } }
            m.waitUntilExit()
        }
        else {
            // ein Motor aus einem früheren Start: höflich bitten
            var anfrage = URLRequest(url: adresse.appendingPathComponent("api/beenden"))
            anfrage.httpMethod = "POST"; anfrage.timeoutInterval = 1
            let fertig = DispatchSemaphore(value: 0)
            URLSession.shared.dataTask(with: anfrage) { _, _, _ in fertig.signal() }.resume()
            _ = fertig.wait(timeout: .now() + 1.5)
        }
        return .terminateNow
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        fenster.makeKeyAndOrderFront(nil)
        return true
    }

    // MARK: Dialoge der Seite (alert, confirm, prompt, Datei wählen)

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping () -> Void) {
        let a = NSAlert(); a.messageText = message; a.runModal(); completionHandler()
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping (Bool) -> Void) {
        let a = NSAlert(); a.messageText = message; a.addButton(withTitle: "OK"); a.addButton(withTitle: "Abbrechen")
        completionHandler(a.runModal() == .alertFirstButtonReturn)
    }

    func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String, defaultText: String?,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (String?) -> Void) {
        let a = NSAlert(); a.messageText = prompt
        a.addButton(withTitle: "OK"); a.addButton(withTitle: "Abbrechen")
        let feld = NSTextField(frame: NSRect(x: 0, y: 0, width: 280, height: 24))
        feld.stringValue = defaultText ?? ""
        a.accessoryView = feld
        a.window.initialFirstResponder = feld
        completionHandler(a.runModal() == .alertFirstButtonReturn ? feld.stringValue : nil)
    }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping ([URL]?) -> Void) {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = false
        panel.canChooseDirectories = false
        panel.begin { antwort in completionHandler(antwort == .OK ? panel.urls : nil) }
    }

    // MARK: Menü (damit ⌘C/⌘V in Eingabefeldern gehen)

    func menueBauen() {
        let haupt = NSMenu()
        let appMenue = NSMenu()
        appMenue.addItem(withTitle: "Über Gesang", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenue.addItem(.separator())
        appMenue.addItem(withTitle: "Gesang ausblenden", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenue.addItem(withTitle: "Gesang beenden", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let appEintrag = NSMenuItem(); appEintrag.submenu = appMenue; haupt.addItem(appEintrag)
        let bearbeiten = NSMenu(title: "Bearbeiten")
        bearbeiten.addItem(withTitle: "Widerrufen", action: Selector(("undo:")), keyEquivalent: "z")
        bearbeiten.addItem(withTitle: "Wiederholen", action: Selector(("redo:")), keyEquivalent: "Z")
        bearbeiten.addItem(.separator())
        bearbeiten.addItem(withTitle: "Ausschneiden", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        bearbeiten.addItem(withTitle: "Kopieren", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        bearbeiten.addItem(withTitle: "Einsetzen", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        bearbeiten.addItem(withTitle: "Alles auswählen", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        let bearbeitenEintrag = NSMenuItem(); bearbeitenEintrag.submenu = bearbeiten; haupt.addItem(bearbeitenEintrag)
        let fensterMenue = NSMenu(title: "Fenster")
        fensterMenue.addItem(withTitle: "Neu laden", action: #selector(neuLaden), keyEquivalent: "r")
        fensterMenue.addItem(withTitle: "Minimieren", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        let fensterEintrag = NSMenuItem(); fensterEintrag.submenu = fensterMenue; haupt.addItem(fensterEintrag)
        NSApp.mainMenu = haupt
    }

    @objc func neuLaden() { web.load(URLRequest(url: adresse)) }
}

func appStarten() -> Never {
    let app = NSApplication.shared
    app.setActivationPolicy(.regular)
    let waechter = Waechter()
    app.delegate = waechter
    app.run()
    exit(0)
}
