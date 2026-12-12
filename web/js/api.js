// Kleine Helfer, die alle Seiten benutzen.

// Station (zweiter Laptop oder iPad-Feld): dieselbe Oberfläche über den Netz-Server unter /station/.
// Alle Adressen zum Programm gehen dann über diesen Vorsatz.
export const BASIS = location.pathname.startsWith("/station/") ? "/station" : "";
export const IST_STATION = BASIS !== "";
const SUCHE = new URLSearchParams(location.search);
// Welcher Bildschirm das ist (jeder merkt sich sein eigenes Fenster-Feld): mac, station, ipad …
export const BILDSCHIRM = /^[a-z_]{1,20}$/.test(SUCHE.get("bildschirm") ?? "") ? SUCHE.get("bildschirm")
  : (IST_STATION ? "station" : "mac");
export const FINGER = SUCHE.get("finger") === "1";      // iPad: größere Flächen zum Tippen
export const NUR_PULT = SUCHE.get("nur") === "pult";     // iPad-Feld: nur das Pult, ohne Kopfleiste und Setup
export const START_VIEW = (SUCHE.get("start") ?? "").slice(0, 40);

export async function api(pfad, optionen = {}) {
  const anfrage = { ...optionen };
  if (optionen.daten !== undefined) {
    anfrage.body = JSON.stringify(optionen.daten);
    anfrage.headers = { "Content-Type": "application/json" };
  }
  const antwort = await fetch(BASIS + "/api" + pfad, anfrage);
  const inhalt = await antwort.json();
  if (antwort.status === 409 && inhalt.rueckfrage && optionen.daten !== undefined && !optionen.daten.trotz_dmx) {
    // Der Server will eine Rückfrage (zum Beispiel: DMX ist an). Ja: dasselbe noch einmal, mit Bestätigung.
    if (confirm(inhalt.rueckfrage)) return api(pfad, { ...optionen, daten: { ...optionen.daten, trotz_dmx: true } });
    throw new Error("abgebrochen");
  }
  if (!antwort.ok) {
    // Store auf einen vorhandenen Cue: Die Seite fragt selbst nach (kein roter Fehler).
    if (!inhalt.store_frage) meldung(inhalt.fehler || "Das hat nicht geklappt.");
    const fehler = new Error(inhalt.fehler);
    fehler.inhalt = inhalt;
    throw fehler;
  }
  return inhalt;
}

export const senden = (pfad, daten = {}) => api(pfad, { method: "POST", daten });

// Baut HTML-Text sicher zusammen: Werte aus Dateien werden nie als HTML gelesen.
// Text sicher in HTML einsetzen – auch in Attribute (data-…="…"), darum auch die Anführungszeichen.
export function t(text) {
  const element = document.createElement("span");
  element.textContent = text ?? "";
  return element.innerHTML.replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

export function meldung(text, art = "fehler") {
  document.getElementById("toast")?.remove();
  const element = document.createElement("div");
  element.id = "toast";
  if (art === "ok") element.className = "ok";
  element.textContent = text;
  document.body.append(element);
  setTimeout(() => element.remove(), 6000);
}
