// Gesang: eigener Kanal-Prozessor der Technik-AG (unabhängig von der Lichtsteuerung).
//
//   Gesang                         App mit Fenster; startet und überwacht den Ton-Motor (Wächter)
//   Gesang --motor [--ohne-geraet] nur der Ton-Motor mit Web-Server auf Port 8771
//   Gesang --motor --sim           Ton-Motor mit simuliertem Gerät (nur für Tests, Simulation.swift)
//   Gesang --datei EIN AUS ...     eine Aufnahme bearbeiten (Tests, Ausprobieren zuhause)
//   Gesang --geraete               Ton-Geräte auflisten (JSON)
//   Gesang --selbsttest            für den Bau: Kette, Presets und Web-Server ohne Ton-Gerät prüfen
import Foundation

let argumente = Array(CommandLine.arguments.dropFirst())
if let i = argumente.firstIndex(of: "--datei") {
    exit(dateiModus(Array(argumente[(i + 1)...])))
}
if argumente.contains("--geraete") {
    geraeteAusgeben()
    exit(0)
}
if argumente.contains("--selbsttest") {
    exit(selbsttest())
}
if argumente.contains("--motor") {
    motorStarten(ohneGeraet: argumente.contains("--ohne-geraet"), simulieren: argumente.contains("--sim"))   // kehrt nicht zurück
}
appStarten()
