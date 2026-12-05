// Die Not-Tasten: immer oben, auch auf der Tastatur. Sie haben immer Vorrang.
import { senden, t } from "./api.js";
import { abonnieren } from "./verbindung.js";

const TASTEN = [
  { id: "blackout", text: "Blackout", taste: "b" },
  { id: "warmweiss", text: "Warmweiß", taste: "w" },
  { id: "pause", text: "Pause", taste: "p" },
  { id: "strobo_aus", text: "Strobo aus", taste: "s" },
];
const WEITER = () => senden("/go/plus");
const ZURUECK = () => senden("/go/minus");

// Ein Update startet nie von selbst: Es könnte gerade eine Show laufen.
function updateHinweis(live) {
  const update = live.update;
  if (update.zustand === "bereit") {
    const knopf = update.gesperrt
      ? `<span class="leise">${update.gesperrt}</span>`
      : `<button data-update>Jetzt aktualisieren und neu starten</button>`;
    return `<div class="meldung gelb zeile">Version ${update.neu} ist bereit. ${knopf}</div>`;
  }
  return "";
}

document.addEventListener("click", (ereignis) => {
  if (ereignis.target.matches("[data-update]")) senden("/update/installieren");
});

export function tastenLeiste(leiste) {
  for (const { id, text, taste } of TASTEN) {
    const knopf = document.createElement("button");
    knopf.id = "taste-" + id;
    knopf.innerHTML = `${text}<kbd>${taste.toUpperCase()}</kbd>`;
    knopf.title = `Taste ${taste.toUpperCase()}`;
    knopf.onclick = () => senden("/override/" + id);
    leiste.append(knopf);
  }
  const hinweis = document.getElementById("hinweise");
  // Gelbe Hinweise lassen sich wegklicken – bis zum nächsten Start. Rote (Blackout, Verbindung) bleiben immer.
  const WEG = "hinweise-weg";
  const weg = new Set(JSON.parse(sessionStorage.getItem(WEG) || "[]"));
  hinweis.addEventListener("click", (ereignis) => {
    const knopf = ereignis.target.closest("[data-weg]");
    if (!knopf) return;
    weg.add(knopf.dataset.weg);
    sessionStorage.setItem(WEG, JSON.stringify([...weg]));
    knopf.closest(".meldung").remove();
    hinweis.dataset.inhalt = "";
  });

  abonnieren((live) => {
    leiste.classList.toggle("getrennt", !live);
    if (!live) {
      hinweis.innerHTML = `<div class="meldung rot">Verbindung zum Programm unterbrochen. Das Licht läuft weiter.</div>`;
      hinweis.dataset.inhalt = "";
      return;
    }
    for (const { id } of TASTEN) {
      document.getElementById("taste-" + id).classList.toggle("an", live.overrides[id]);
    }
    const texte = [];
    if (live.overrides.blackout) texte.push(["rot", "Blackout ist an."]);
    if (live.blitzt) texte.push(["rot", "Strobo läuft"]);
    if (live.test_laeuft) texte.push(["gelb", "DMX-Test läuft: Die Automatik ruht, solange der Test läuft."]);
    if (live.strobo_erlaubt) texte.push(["gelb", "Dieses Profil erlaubt Strobo: Hinweisschild am Eingang aufhängen."]);
    if (live.hazer_erlaubt) texte.push(["gelb", "Hazer erlaubt: vorher mit dem Hausmeister klären (Brandmelder)."]);
    for (const text of live.start_meldungen ?? []) texte.push(["gelb", text]);
    const inhalt = texte.filter(([art, text]) => art !== "gelb" || !weg.has(text)).map(([art, text]) => `<div class="meldung ${art}">${text}${
      art === "gelb" ? `<button class="meldung-weg" data-weg="${t(text)}" title="Ausblenden bis zum nächsten Start">×</button>` : ""}</div>`).join("")
      + updateHinweis(live);
    if (hinweis.dataset.inhalt !== inhalt) {
      hinweis.innerHTML = inhalt;
      hinweis.dataset.inhalt = inhalt;
    }
  });

  document.addEventListener("keydown", (ereignis) => {
    if (ereignis.target.closest("input, textarea, select") || ereignis.metaKey || ereignis.ctrlKey || ereignis.repeat) return;
    if (ereignis.key === " " || ereignis.key === "ArrowRight") {
      ereignis.preventDefault();
      if (!ereignis.target.closest("button")) WEITER();
      return;
    }
    if (ereignis.key === "ArrowLeft") {
      ereignis.preventDefault();
      ZURUECK();
      return;
    }
    // Wie am Pult: Tippen springt in die Befehlszeile.
    if (/^[0-9]$/.test(ereignis.key) || ereignis.key === "Enter") {
      document.getElementById("befehl").focus();
      return;
    }
    if (ereignis.key.toLowerCase() === "d") {
      // Drop markieren: Nur während einer Aufnahme in der Probe.
      senden("/proben/markieren");
      return;
    }
    const treffer = TASTEN.find(({ taste }) => taste === ereignis.key.toLowerCase());
    if (treffer) {
      ereignis.preventDefault();
      senden("/override/" + treffer.id);
    }
  });
}
