// Kurznachrichten zwischen den Plätzen. Das MacBook ist der Platz „Licht“.
// nachrichtenBand(): großes Band oben, solange etwas an Licht (oder alle) nicht mit OK bestätigt ist.
// nachrichtenKasten(): senden (an wen + Knopf oder kurzer Text) und die letzten Nachrichten mit ✓.
import { senden, t } from "./api.js";

const PLATZ = "licht";
const KNOEPFE = ["achtung", "los", "mikro", "ton", "pause", "hilfe"];

export function offeneNachrichten(stand) {
  return (stand?.liste || []).filter((n) => ["alle", PLATZ].includes(n.an) && n.von !== PLATZ && !n.gesehen.includes(PLATZ));
}

export function nachrichtenBand(band, stand) {
  const offen = offeneNachrichten(stand);
  const n = offen[offen.length - 1];
  const sig = n ? `${n.nr}/${offen.length}` : "";
  if (band.dataset.sig === sig) return;
  band.dataset.sig = sig;
  band.hidden = !n;
  if (!n) return band.replaceChildren();
  const von = stand.empfaenger?.[n.von] ?? n.von;
  band.innerHTML = `<span>📣 ${t(von)}${n.von_name ? ` (${t(n.von_name)})` : ""}${n.an === "alle" ? " an alle" : ""}:
      <b>${t(n.text)}</b> <small>${t(n.zeit)}${offen.length > 1 ? ` · noch ${offen.length - 1} weitere` : ""}</small></span>
    <button class="haupt" data-nachricht-ok="${n.nr}">OK</button>`;
}

// Klick auf OK (im Band, überall auf der Seite)
document.addEventListener("click", (ereignis) => {
  const knopf = ereignis.target.closest("[data-nachricht-ok]");
  if (knopf) senden("/nachricht/gesehen", { nr: Number(knopf.dataset.nachrichtOk) }).catch(() => {});
});

export function nachrichtenKasten(huelle) {
  let an = "alle", stand = null, sig = "", da = null, sigDa = "";
  huelle.innerHTML = `
    <div class="nachricht-an" data-rolle="an"></div>
    <div class="nachricht-knoepfe" data-rolle="knoepfe"></div>
    <form class="zeile nachricht-text"><input maxlength="80" placeholder="kurzer Text …"><button>Senden</button></form>
    <div class="nachricht-liste" data-rolle="liste"></div>`;
  const teil = (rolle) => huelle.querySelector(`[data-rolle="${rolle}"]`);

  function bauen() {
    // Punkt am Namen: Ist an diesem Platz gerade ein Gerät verbunden? (Sonst sieht dort niemand die Nachricht.)
    teil("an").innerHTML = Object.entries(stand.empfaenger).filter(([id]) => id !== PLATZ).map(([id, name]) => {
      const verbunden = id === "alle" || !da ? "" : da[id] ? `<span class="platz-da an" title="verbunden: ${t(da[id].join(", "))}"></span>`
        : '<span class="platz-da" title="kein Gerät verbunden"></span>';
      return `<button class="klein ${id === an ? "an" : ""}" data-an="${id}">${verbunden}${t(name)}</button>`;
    }).join("");
    teil("knoepfe").innerHTML = KNOEPFE.filter((k) => stand.vorlagen[k]).map((k) =>
      `<button data-vorlage="${k}">${t(stand.vorlagen[k])}</button>`).join("");
  }

  function zeigen(neu, plaetze) {
    if (!neu) return;
    const ersterStand = !stand;
    stand = neu;
    const neuDa = JSON.stringify(plaetze ?? null);
    if (plaetze !== undefined && neuDa !== sigDa) { sigDa = neuDa; da = plaetze; if (!ersterStand) bauen(); }
    if (ersterStand) bauen();
    const liste = neu.liste.slice(-5).reverse();
    const neuSig = JSON.stringify(liste);
    if (neuSig === sig) return;
    sig = neuSig;
    teil("liste").innerHTML = liste.map((n) => {
      const von = n.von === PLATZ ? "Du" : neu.empfaenger[n.von] ?? n.von;
      const ziel = neu.empfaenger[n.an] ?? n.an;
      const gesehen = n.von === PLATZ ? (n.gesehen.length ? ` <span class="nachricht-ok">✓ ${n.gesehen.map((p) => t(neu.empfaenger[p] ?? p)).join(", ")}</span>` : ' <span class="leise">noch nicht gesehen</span>') : "";
      return `<div class="nachricht-zeile"><small>${t(n.zeit)}</small> <span>${t(von)} → ${t(ziel)}:</span> <b>${t(n.text)}</b>${gesehen}</div>`;
    }).join("") || `<p class="leise">Noch keine Nachrichten.</p>`;
  }

  async function schicken(daten) {
    try { zeigen(await senden("/nachricht", { an, ...daten })); } catch { /* Meldung kam schon */ }
  }
  huelle.addEventListener("click", (ereignis) => {
    const ziel = ereignis.target.closest("[data-an]");
    if (ziel) { an = ziel.dataset.an; bauen(); return; }
    const vorlage = ereignis.target.closest("[data-vorlage]");
    if (vorlage) schicken({ art: vorlage.dataset.vorlage });
  });
  huelle.querySelector("form").addEventListener("submit", (ereignis) => {
    ereignis.preventDefault();
    const feld = huelle.querySelector("form input");
    if (!feld.value.trim()) return;
    schicken({ text: feld.value });
    feld.value = "";
  });
  return { zeigen };
}
