// Ein senkrechter Fader wie am Pult – für Executoren, Grand Master und Tempo.
// Zwei Arten (Setup → „Fader“):
//   Relativ (Standard)   Beim Antippen springt nichts, der Fader bewegt sich so weit wie der Finger.
//   Absolut mit Fangen   Der Fader steht dort, wo der Finger ist – aber erst, wenn der Finger am jetzigen Wert
//                        vorbeikommt (wie ein echter Fader nach dem Seitenwechsel). Bis dahin zeigt ein Strich,
//                        wo der Finger ist.
// Mehrere Finger auf mehreren Fadern gleichzeitig gehen (jeder Fader merkt sich seinen eigenen Finger).
// Bewegt jemand am MacBook denselben Fader, fährt er hier sichtbar mit (wie ein Motorfader).
import { el, erinnern } from "./hilfe.js";

const RUHE_MS = 400;     // so lange nach dem eigenen Ziehen gelten Werte vom MacBook nicht
const FANGEN = 0.04;     // so nah am Wert fängt der Finger sofort

export function fader({ wert = 0, beiAenderung = () => {}, art = "" } = {}) {
  const fuellung = el("div.fader-fuellung");
  const kappe = el("div.fader-kappe", {}, el("i"));
  const spur = el("div.fader-spur", {}, fuellung, ...[0.25, 0.5, 0.75].map((m) => el("b.fader-marke", { stil: { bottom: `${m * 100}%` } })), kappe);
  const geist = el("div.fader-geist");
  spur.append(geist);
  const anzeige = el("div.fader-wert");
  const element = el(`div.fader${art ? "." + art : ""}`, { role: "slider", "aria-valuemin": 0, "aria-valuemax": 100 }, spur, anzeige);
  let aktuell = wert, finger = null, startY = 0, startWert = 0, zuletztSelbst = -Infinity, aus = false;
  let absolut = false, gefangen = false, letzterFinger = null;

  function zeichnen(neu, sanft = false) {
    aktuell = Math.max(0, Math.min(1, neu));
    element.classList.toggle("sanft", sanft);
    kappe.style.bottom = `calc(${aktuell * 100}% - ${aktuell * 34}px)`;
    fuellung.style.height = `${aktuell * 100}%`;
    anzeige.textContent = aktuell >= 0.995 ? "FL" : `${Math.round(aktuell * 100)} %`;
    element.setAttribute("aria-valuenow", Math.round(aktuell * 100));
  }

  element.addEventListener("pointerdown", (e) => {
    if (aus || finger !== null) return;
    e.preventDefault();
    finger = e.pointerId;
    element.setPointerCapture(e.pointerId);
    startY = e.clientY;
    startWert = aktuell;
    element.classList.add("zieht");
    absolut = erinnern("fader-art", "relativ") === "absolut";
    if (absolut) {
      letzterFinger = null;
      gefangen = false;
      fangen(wertAm(e.clientY));
    }
  });
  // Wert an der Stelle des Fingers (für „absolut“): Mitte der Kappe = Wert
  function wertAm(y) {
    const r = spur.getBoundingClientRect();
    return Math.max(0, Math.min(1, (r.bottom - 17 - y) / Math.max(40, r.height - 34)));
  }
  // Fängt der Finger? Erst wenn er am jetzigen Wert vorbeikommt (oder schon dort ist). Bis dahin: Strich zeigen.
  function fangen(w) {
    if (!gefangen && (Math.abs(w - aktuell) <= FANGEN || (letzterFinger !== null && (letzterFinger - aktuell) * (w - aktuell) <= 0))) gefangen = true;
    letzterFinger = w;
    element.classList.toggle("faengt", !gefangen);
    if (!gefangen) geist.style.bottom = `calc(${w * 100}% - ${w * 34}px + 16px)`;
    return gefangen;
  }
  element.addEventListener("pointermove", (e) => {
    if (e.pointerId !== finger) return;
    if (absolut) {
      const w = wertAm(e.clientY);
      if (!fangen(w)) return;
      zeichnen(w);
    } else {
      const hoehe = Math.max(40, spur.getBoundingClientRect().height - 34);
      zeichnen(startWert + (startY - e.clientY) / hoehe);
    }
    zuletztSelbst = performance.now();
    beiAenderung(aktuell, false);
  });
  const loslassen = (e) => {
    if (e.pointerId !== finger) return;
    finger = null;
    element.classList.remove("zieht", "faengt");
    zuletztSelbst = performance.now();
    beiAenderung(aktuell, true);
  };
  for (const ereignis of ["pointerup", "pointercancel", "lostpointercapture"]) element.addEventListener(ereignis, loslassen);
  zeichnen(wert);

  return {
    element,
    // Wert vom MacBook: nur übernehmen, wenn hier gerade niemand zieht
    setzen(neu) {
      if (finger !== null || performance.now() - zuletztSelbst < RUHE_MS) return;
      if (Math.abs(neu - aktuell) > 0.001) zeichnen(neu, true);
    },
    sperren(an) { aus = an; element.classList.toggle("gesperrt", an); },
    get wert() { return aktuell; },
  };
}
