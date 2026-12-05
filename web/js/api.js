// Kleine Helfer, die alle Seiten benutzen.

export async function api(pfad, optionen = {}) {
  const anfrage = { ...optionen };
  if (optionen.daten !== undefined) {
    anfrage.body = JSON.stringify(optionen.daten);
    anfrage.headers = { "Content-Type": "application/json" };
  }
  const antwort = await fetch("/api" + pfad, anfrage);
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
