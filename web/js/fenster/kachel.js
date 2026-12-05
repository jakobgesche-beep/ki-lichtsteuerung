// Pool-Kacheln wie am Pult: Nummer oben links, Name in der Mitte, kleine Zeile unten.
//   gewaehlt  gelber Rahmen (ausgewählt)
//   prog      roter Punkt (steht im Programmer)
//   aktiv     blau (läuft / gerade gezeigt)
//   quelle    gestrichelt (Copy/Move/Assign: das zuerst Angetippte)
//   leer      leerer Platz (Store hierhin)
import { t } from "../api.js";

export function kachel({ nr = "", text = "", daten = {}, klasse = "", stil = "", unten = "", titel = "", farbe = "" }) {
  const attribute = Object.entries(daten).map(([k, v]) => `data-${k}="${t(String(v))}"`).join(" ");
  return `<button class="kachel ${klasse}" style="${stil}" ${attribute} ${titel ? `title="${t(titel)}"` : ""}>
    ${farbe ? `<i class="kachel-farbe" style="background:${farbe}"></i>` : ""}
    <span class="nr">${t(String(nr))}</span><span class="kachel-text">${t(text)}</span>${unten ? `<span class="unten">${unten}</span>` : ""}</button>`;
}

// Größe der Kacheln (Einstellung jedes Pool-Fensters)
export const KACHEL_GROESSEN = { klein: "Klein", mittel: "Mittel", gross: "Groß" };
export const kachelEinstellung = { name: "kachel", titel: "Kacheln", standard: "mittel", werte: () => KACHEL_GROESSEN };
export function kachelKlasse(einst) {
  return `pool pool-${einst.kachel ?? "mittel"}`;
}
