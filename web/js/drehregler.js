// Drehregler am Mac (wie die Encoder am grandMA): Dimmer, Pan, Tilt, Farbton, Sättigung, Strobo.
//
// Ziehen (hoch/rechts = mehr) oder Scrollen. Mit ⇧ fein (ein Viertel so schnell). Relativ: Jedes gewählte
// Gerät ändert sich ausgehend von seinem eigenen Wert. Ein Dreh ist ein Oops-Schritt.
// Die Anzeige zeigt den Wert des ersten gewählten Geräts im Programmer („–“: Gerät hat dort noch keinen Wert).
import { senden, meldung } from "./api.js";

const PROZENT = (w) => `${Math.round(w * 100)} %`;
const REGLER = [
  // attribut, Titel, pro Pixel, Anzeige
  ["helligkeit", "Dimmer", 0.004, PROZENT],
  ["pan", "Pan", 0.5, (w) => `${Math.round(w)}°`],
  ["tilt", "Tilt", 0.5, (w) => `${Math.round(w)}°`],
  ["farbton", "Hue", 1.0, (w) => `${Math.round(w)}°`],
  ["saettigung", "Sat", 0.005, PROZENT],
  ["strobo_hz", "Strobe", 0.02, (w) => (w > 0 ? `${w.toFixed(1)} /s` : "aus")],
  ["zoom", "Zoom", 0.004, PROZENT],
  ["fokus", "Focus", 0.004, PROZENT],
  ["iris", "Iris", 0.004, PROZENT],
  ["frost", "Frost", 0.004, PROZENT],
  ["gobo_drehung", "Gobo ⟳", 0.006, (w) => `${Math.round(w * 100)} %`],
];
// Encoder je Feature (wie am Pult: Feature wählen, die Encoder darunter gehören dazu)
export const FEATURE_REGLER = {
  dimmer: ["helligkeit", "strobo_hz"], position: ["pan", "tilt"], gobo: ["gobo_drehung"],
  farbe: ["farbton", "saettigung"], strahl: ["strobo_hz", "iris"], fokus: ["zoom", "fokus", "frost"],
  alle: ["helligkeit", "pan", "tilt", "farbton", "saettigung", "strobo_hz"],
};
const BENANNT = {
  rot: "#ff0000", gruen: "#00ff00", blau: "#0000ff", weiss: "#ffffff", warmweiss: "#ffd9a0", gold: "#ffb030",
  orange: "#ff8000", gelb: "#ffff00", pink: "#ff00a0", lila: "#8000ff", cyan: "#00ffff", hellblau: "#80c0ff",
};

function hsv(farbe) {
  const text = BENANNT[farbe] ?? farbe;
  if (typeof text !== "string" || !/^#[0-9a-f]{6}$/i.test(text)) return null;
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(text.slice(i, i + 2), 16) / 255);
  const max = Math.max(r, g, b), min = Math.min(r, g, b), d = max - min;
  let h = 0;
  if (d) h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return { h: (h * 60 + 360) % 360, s: max ? d / max : 0, farbe: text };
}

// Wert und Füllstand (0–1) des Reglers für einen Programmer-Eintrag
function stand(attribut, eintrag) {
  if (!eintrag) return null;
  if (attribut === "farbton" || attribut === "saettigung") {
    const f = hsv(eintrag.farbe);
    if (!f) return null;
    return attribut === "farbton" ? { wert: f.h, anteil: f.h / 360, farbe: f.farbe } : { wert: f.s, anteil: f.s, farbe: f.farbe };
  }
  const wert = eintrag[attribut];
  if (wert === undefined || wert === null) return null;
  const anteil = { pan: (wert + 270) / 540, tilt: (wert + 135) / 270, strobo_hz: wert / 3, gobo_drehung: (wert + 1) / 2 }[attribut] ?? wert;
  return { wert, anteil: Math.max(0, Math.min(1, anteil)) };
}

export function drehreglerLeiste(element, { holen, annehmen, attribute = FEATURE_REGLER.alle, senden: eigenesSenden = null }) {
  let liste = attribute;
  function aufbauen() {
    element.innerHTML = REGLER.filter(([a]) => liste.includes(a)).sort(([a], [b]) => liste.indexOf(a) - liste.indexOf(b))
      .map(([attribut, titel]) => `
      <div class="knopf" data-knopf="${attribut}" title="${titel}: ziehen oder scrollen · ⇧ = fein">
        <span class="knopf-ring"><span class="knopf-mitte"></span></span>
        <span class="knopf-titel">${titel}</span><b class="knopf-wert">–</b></div>`).join("")
      + `<span class="leise knopf-hilfe">ziehen / scrollen · ⇧ fein</span>`;
  }
  aufbauen();

  const offen = new Map();        // attribut -> noch nicht gesendete Änderung
  let uhr = null, fein = false, unterwegs = false;

  async function schicken() {
    uhr = null;
    if (unterwegs) { uhr = setTimeout(schicken, 30); return; }
    const [attribut, delta] = [...offen.entries()].find(([, d]) => d) ?? [];
    offen.clear();
    if (!attribut) return;
    unterwegs = true;
    try {
      annehmen(eigenesSenden ? await eigenesSenden({ attribut, delta, fein }) : await senden("/programmer/encoder", { attribut, delta, fein }));
    } catch { /* Meldung kam schon */ }
    unterwegs = false;
  }

  function drehen(attribut, delta, mitShift) {
    const { pult } = holen();
    if (!pult?.auswahl?.length) { meldung("Zuerst Geräte oder eine Gruppe wählen."); return; }
    fein = mitShift;
    offen.set(attribut, (offen.get(attribut) ?? 0) + delta);
    if (!uhr) uhr = setTimeout(schicken, 40);
  }

  let gezogen = null;
  element.addEventListener("pointerdown", (e) => {
    const knopf = e.target.closest("[data-knopf]");
    if (!knopf || e.button > 0) return;
    e.preventDefault();
    gezogen = { knopf, id: e.pointerId, x: e.clientX, y: e.clientY };
    knopf.setPointerCapture(e.pointerId);
    knopf.classList.add("zieht");
  });
  element.addEventListener("pointermove", (e) => {
    if (!gezogen || e.pointerId !== gezogen.id) return;
    const [, , proPixel] = REGLER.find(([a]) => a === gezogen.knopf.dataset.knopf);
    const pixel = (e.clientX - gezogen.x) - (e.clientY - gezogen.y);     // hoch oder rechts = mehr
    gezogen.x = e.clientX; gezogen.y = e.clientY;
    if (pixel) drehen(gezogen.knopf.dataset.knopf, pixel * proPixel, e.shiftKey);
  });
  const los = (e) => {
    if (!gezogen || e.pointerId !== gezogen.id) return;
    gezogen.knopf.classList.remove("zieht");
    gezogen = null;
  };
  for (const art of ["pointerup", "pointercancel", "lostpointercapture"]) element.addEventListener(art, los);
  element.addEventListener("wheel", (e) => {
    const knopf = e.target.closest("[data-knopf]");
    if (!knopf) return;
    e.preventDefault();
    const [, , proPixel] = REGLER.find(([a]) => a === knopf.dataset.knopf);
    const pixel = -(e.deltaY || 0) + (e.deltaX || 0);
    // Mausrad (Zeilen) grob, Trackpad (Pixel) wie Ziehen
    const faktor = e.deltaMode === 1 ? 8 : 0.5;
    if (pixel) drehen(knopf.dataset.knopf, pixel * faktor * proPixel, e.shiftKey);
  }, { passive: false });

  return {
    attributeSetzen(neu) {
      if (JSON.stringify(neu) === JSON.stringify(liste)) return;
      liste = neu;
      aufbauen();
      this.zeigen();
    },
    zeigen() {
      const { pult, info } = holen();
      if (!pult || !info) return;
      const erster = info.geraete.find((g) => g.id === (pult.ziel?.[0] ?? pult.auswahl[0]));   // Next/Prev: das Gerät, das dran ist
      const eintrag = erster ? pult.programmer.werte[erster.id] : null;
      for (const [attribut, , , anzeige] of REGLER) {
        const knopf = element.querySelector(`[data-knopf="${attribut}"]`);
        if (!knopf) continue;
        const s = stand(attribut, eintrag);
        const passt = !erster ? true : attribut === "pan" || attribut === "tilt" ? erster.beweglich
          : attribut === "farbton" || attribut === "saettigung" ? Boolean(erster.farbe)
          : ["zoom", "fokus", "iris", "frost"].includes(attribut) ? (erster.strahl ?? []).includes(attribut)
          : attribut === "gobo_drehung" ? Boolean(erster.drehung) : true;
        knopf.classList.toggle("aus", !passt);
        knopf.querySelector(".knopf-wert").textContent = s ? anzeige(s.wert) : "–";
        const ring = knopf.querySelector(".knopf-ring");
        ring.style.setProperty("--anteil", s ? s.anteil : 0);
        ring.style.setProperty("--knopf-farbe", s?.farbe ?? "var(--blau)");
      }
    },
  };
}
