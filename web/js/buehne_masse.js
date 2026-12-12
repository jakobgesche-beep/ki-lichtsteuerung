// Setup → Bühne: die echten Maße von Bühne, Publikum (= Sperrzone), Traverse und Halle eintragen.
// Alles in Metern, gemessen von der Bühnenmitte vorne an der Kante. Die Draufsicht rechts zeigt sofort, wie es aussieht.
// Gespeichert wird in stage.json; Bewegungen, Sperrzone und 3D-Vorschau rechnen danach mit den neuen Maßen.
import { api, senden, meldung } from "./api.js";

// [Feld, Beschriftung, Hilfe, Umrechnung zum Speichern (Anzeige → stage.json), Umrechnung zum Anzeigen]
const gleich = (w) => w, minus = (w) => -w;
const FELDER = {
  buehne: [
    ["breite_m", "Breite", "von links nach rechts", gleich, gleich],
    ["tiefe_m", "Tiefe", "von der Kante bis zur Rückwand der Bühne", gleich, gleich],
    ["hoehe_kante_m", "Höhe der Kante", "Bühnenboden über dem Hallenboden (0 = ebenerdig)", gleich, gleich],
  ],
  publikum: [
    ["x_von_m", "Nach links", "von der Mitte bis zum linken Rand des Publikums", minus, minus],
    ["x_bis_m", "Nach rechts", "von der Mitte bis zum rechten Rand", gleich, gleich],
    ["y_bis_m", "Erste Reihe", "so weit vor der Bühnenkante", minus, minus],
    ["y_von_m", "Letzte Reihe", "so weit vor der Bühnenkante", minus, minus],
    ["kopfhoehe_m", "Kopfhöhe", "bis hier hin darf nie ein Strahl ins Publikum (mindestens 1,8 m)", gleich, gleich],
    ["sicherheitsabstand_m", "Sicherheitsabstand", "so viel Platz bleibt zusätzlich um die Sperrzone", gleich, gleich],
  ],
  traverse: [
    ["x_von_m", "Nach links", "von der Mitte bis zum linken Ende", minus, minus],
    ["x_bis_m", "Nach rechts", "von der Mitte bis zum rechten Ende", gleich, gleich],
    ["y_m", "Hinter der Kante", "so weit hinter der Bühnenkante (vor der Bühne: minus)", gleich, gleich],
    ["hoehe_m", "Höhe", "über dem Hallenboden", gleich, gleich],
  ],
  raum: [
    ["breite_m", "Breite", "Wand zu Wand", gleich, gleich],
    ["hoehe_m", "Höhe", "bis zur Decke", gleich, gleich],
    ["hinten_m", "Rückwand", "so weit hinter der Bühnenkante", gleich, gleich],
    ["vorne_m", "Hintere Wand", "hinter dem Publikum, so weit vor der Bühnenkante", minus, minus],
  ],
};
const TITEL = { buehne: "Bühne", publikum: "Publikum (Sperrzone)", traverse: "Traverse", raum: "Halle (für die 3D-Vorschau)" };
const zahl = (w) => Math.round(Number(w) * 100) / 100;

export function buehneMasseSeite(wurzel) {
  wurzel.innerHTML = `
    <div class="spalten masse">
      <div>
        <p id="bm-platzhalter" class="meldung gelb" hidden>Die Maße sind noch geschätzt. Bitte einmal mit dem
          Maßband nachmessen und hier eintragen – dann treffen Bewegungen und Sperrzone genau.</p>
        ${["buehne", "publikum", "traverse", "raum"].map((teil) => `
          <div class="kasten"><h2>${TITEL[teil]}</h2>
            ${teil === "raum" ? `<label class="zeile"><input type="checkbox" id="bm-raum-auto"> Automatisch
              (Wände passen um Bühne und Publikum)</label>` : ""}
            <div class="masse-felder" data-teil="${teil}">
              ${FELDER[teil].map(([feld, name, hilfe]) => `
                <label><span>${name}</span>
                  <input type="number" step="0.1" data-teil="${teil}" data-feld="${feld}"> m
                  <small class="leise">${hilfe}</small></label>`).join("")}
            </div>
          </div>`).join("")}
        <p class="zeile"><button id="bm-speichern" class="haupt">Speichern</button>
          <button id="bm-zurueck">Zurücksetzen</button> <span id="bm-status" class="leise"></span></p>
      </div>
      <div>
        <div class="kasten"><h2>Draufsicht</h2>
          <svg id="bm-bild" class="masse-bild" viewBox="0 0 100 100" preserveAspectRatio="xMidYMid meet"></svg>
          <p class="leise">Oben die Bühne (grau), gelb die Traverse, rot das Publikum, außen die Hallenwände.
            Die Pfeilspitze zeigt die Bühnenmitte vorne – von dort wird gemessen.</p>
        </div>
      </div>
    </div>`;

  const feld = (teil, name) => wurzel.querySelector(`input[data-teil="${teil}"][data-feld="${name}"]`);
  const auto = wurzel.querySelector("#bm-raum-auto");
  let geladen = null;

  function eintragen(masse) {
    for (const [teil, felder] of Object.entries(FELDER)) {
      for (const [name, , , , anzeigen] of felder) feld(teil, name).value = zahl(anzeigen(masse[teil][name]) + 0);
    }
    auto.checked = !masse.raum_eigen;
    raumSperren();
    wurzel.querySelector("#bm-platzhalter").hidden = !masse.platzhalter;
    zeichnen();
  }

  function auslesen() {
    const masse = {};
    for (const [teil, felder] of Object.entries(FELDER)) {
      masse[teil] = {};
      for (const [name, , , speichern] of felder) {
        const roh = feld(teil, name).value.replace(",", ".");
        masse[teil][name] = roh === "" ? NaN : speichern(Number(roh)) + 0;
      }
    }
    if (auto.checked) masse.raum = null;
    return masse;
  }

  function raumSperren() {
    wurzel.querySelectorAll('input[data-teil="raum"]').forEach((e) => { e.disabled = auto.checked; });
  }

  // Draufsicht: Bühne oben (hinten), Publikum unten. Einfaches SVG, passt sich der Hallengröße an.
  function zeichnen() {
    const m = auslesen();
    const r = m.raum ?? geladen?.raum_auto ?? geladen?.raum;
    if (!r || Object.values(m).some((teil) => teil && Object.values(teil).some((w) => !Number.isFinite(w)))) return;
    const rand = 0.6, breite = r.breite_m + 2 * rand, tiefe = r.hinten_m - r.vorne_m + 2 * rand;
    const s = 100 / Math.max(breite, tiefe);
    const px = (x) => 50 + x * s, py = (y) => 50 - (y - (r.hinten_m + r.vorne_m) / 2) * s;
    const rechteck = (x1, y1, x2, y2, klasse) =>
      `<rect class="${klasse}" x="${px(Math.min(x1, x2))}" y="${py(Math.max(y1, y2))}"
        width="${Math.abs(x2 - x1) * s}" height="${Math.abs(y2 - y1) * s}"/>`;
    const b = m.buehne, p = m.publikum, t = m.traverse;
    const abstand = p.sicherheitsabstand_m;
    wurzel.querySelector("#bm-bild").innerHTML = `
      ${rechteck(-r.breite_m / 2, r.vorne_m, r.breite_m / 2, r.hinten_m, "halle")}
      ${rechteck(-b.breite_m / 2, 0, b.breite_m / 2, b.tiefe_m, "buehne")}
      ${rechteck(p.x_von_m - abstand, p.y_von_m - abstand, p.x_bis_m + abstand, p.y_bis_m + abstand, "abstand")}
      ${rechteck(p.x_von_m, p.y_von_m, p.x_bis_m, p.y_bis_m, "publikum")}
      <line class="traverse" x1="${px(t.x_von_m)}" y1="${py(t.y_m)}" x2="${px(t.x_bis_m)}" y2="${py(t.y_m)}"/>
      <path class="nullpunkt" d="M ${px(0)} ${py(0) - 0.2} l -1.6 2.8 l 3.2 0 z"/>
      <text x="${px(0)}" y="${py(b.tiefe_m) + 3.5}">Bühne</text>
      <text x="${px((p.x_von_m + p.x_bis_m) / 2)}" y="${py((p.y_von_m + p.y_bis_m) / 2)}">Publikum</text>
      <text x="${px(0)}" y="${py(r.vorne_m) - 1.2}">Halle ${zahl(r.breite_m)} × ${zahl(r.hinten_m - r.vorne_m)} m</text>`;
  }

  async function laden() {
    geladen = await api("/buehne/masse");
    eintragen(geladen);
  }

  wurzel.addEventListener("input", (e) => { if (e.target.matches("input[type=number]")) zeichnen(); });
  auto.addEventListener("change", () => {
    if (!auto.checked && geladen) {
      for (const [name, , , , anzeigen] of FELDER.raum) feld("raum", name).value = zahl(anzeigen(geladen.raum_auto[name]) + 0);
    }
    raumSperren();
    zeichnen();
  });
  wurzel.querySelector("#bm-zurueck").onclick = () => geladen && eintragen(geladen);
  wurzel.querySelector("#bm-speichern").onclick = async () => {
    const masse = auslesen();
    try {
      geladen = await senden("/buehne/masse", masse);
    } catch {
      return;
    }
    eintragen(geladen);
    wurzel.querySelector("#bm-status").textContent = "Gespeichert. Die 3D-Vorschau zeigt es beim nächsten Öffnen.";
    meldung("Bühnenmaße gespeichert.", "ok");
  };

  laden().catch(() => {});
  return () => {};
}
