// Reiter „Ablauf“: die Reihenfolge des Abends für alle fünf Plätze.
// Links: was jetzt dran ist (mit allen Notizen), Weiter/Zurück, Mikros und Akkus.
// Rechts: den Ablauf bauen (Punkte, Notiz pro Platz, Fader-Seite fürs Licht, Mikro-Plan).
import { api, senden, t, meldung } from "./api.js";
import { abonnieren } from "./verbindung.js";
import { nachrichtenKasten } from "./nachrichten.js";

const ZEIGEN = [["licht", "Licht"], ["ton", "Ton FOH"], ["monitor", "Monitor"], ["gesang", "Gesang"], ["funk", "Funk"]];

// „Funk 1 = Max, Funk 2: Lea“ ↔ {"Funk 1": "Max", "Funk 2": "Lea"}
function mikrosLesen(text) {
  const plan = {};
  for (const teil of text.split(/[,;\n]/)) {
    const [mikro, person] = teil.split(/[=:→]/).map((s) => (s || "").trim());
    if (mikro && person) plan[mikro] = person;
  }
  return plan;
}
const mikrosText = (plan) => Object.entries(plan || {}).map(([m, p]) => `${m} = ${p}`).join(", ");

export function ablaufSeite(wurzel) {
  wurzel.innerHTML = `
    <div class="spalten ablauf-seite">
      <div>
        <div class="kasten ablauf-jetzt"><h2>Während der Show</h2>
          <div id="jetzt"></div>
          <div class="zeile ablauf-tasten">
            <button id="zurueck" title="Einen Punkt zurück">◀ Zurück</button>
            <button id="weiter" class="haupt" title="Nächster Punkt (macht sonst Platz 5: Funk + Ablauf)">Weiter ▶</button>
          </div>
          <div id="naechster"></div>
        </div>
        <div class="kasten"><h2>Nachricht an die Plätze</h2><div id="nachrichten"></div></div>
        <div class="kasten"><h2>Funkmikros</h2>
          <div id="mikros" class="leise">Noch kein Mikro-Plan. Rechts beim Punkt eintragen, zum Beispiel „Funk 1 = Max, Funk 2 = Lea“.</div>
        </div>
      </div>
      <div class="kasten"><h2>Ablauf bauen</h2>
        <p class="zeile">
          <button id="dazu">+ Punkt</button>
          <button id="setlist" title="Hängt die geprobten Songs der Setlist an, die noch fehlen">Songs aus der Setlist</button>
          <label class="schalter" title="Beim Weiter blättert das Licht auf die Fader-Seite, die beim Punkt steht">
            <input type="checkbox" id="folgen"> Licht folgt der Seite</label>
          <span class="leise" id="gespeichert"></span>
        </p>
        <div id="punkte"></div>
        <p class="leise">Jeder Platz sieht „Jetzt“ und „Als nächstes“ und nur seine eigene Notiz (Handy, iPad, zweiter Laptop).
          „Weiter“ drückt am Abend Platz 5 (Funk + Ablauf) – oder hier.</p>
      </div>
    </div>`;
  const feld = (id) => wurzel.querySelector("#" + id);
  let stand = null;            // vom Server: punkte, aktuell, arten, seiten_namen …
  let punkte = [];             // was der Editor gerade zeigt (wird bei jeder Änderung gespeichert)
  let speichernUhr = null;
  let beendet = false;

  function annehmen(neu) {
    stand = neu;
    punkte = structuredClone(neu.punkte);
    feld("folgen").checked = neu.licht_seite_folgen;
    bauen();
    jetztZeigen({ aktuell: neu.aktuell, anzahl: neu.punkte.length, jetzt: neu.jetzt, naechster: neu.naechster,
                  tausch: neu.tausch, tausch_naechster: neu.tausch_naechster });
    mikrosZeigen(neu.mikros);
  }

  // --- Editor ---------------------------------------------------------------------------

  function bauen() {
    const arten = Object.entries(stand.arten);
    const seiten = stand.seiten_namen.map((n, i) => [i + 1, n ? `${i + 1} ${n}` : `Seite ${i + 1}`]);
    feld("punkte").replaceChildren(...punkte.map((p, i) => {
      const karte = document.createElement("div");
      karte.className = "ablauf-punkt";
      karte.dataset.index = i;
      karte.innerHTML = `
        <div class="ablauf-kopf">
          <b class="ablauf-nr">${i + 1}</b>
          <select data-feld="art">${arten.map(([id, name]) => `<option value="${id}">${t(name)}</option>`).join("")}</select>
          <input data-feld="titel" placeholder="Titel" maxlength="60">
          <select data-feld="seite" title="Fader-Seite fürs Licht"><option value="">Seite –</option>
            ${seiten.map(([nr, name]) => `<option value="${nr}">${t(name)}</option>`).join("")}</select>
          <button class="klein" data-tun="jetzt" title="Diesen Punkt jetzt (springt im Ablauf hierher)">Jetzt</button>
          <button class="klein" data-tun="hoch" title="nach oben">▲</button>
          <button class="klein" data-tun="runter" title="nach unten">▼</button>
          <button class="klein gefahr" data-tun="weg" title="Punkt löschen">✕</button>
        </div>
        <div class="ablauf-notizen">${ZEIGEN.map(([platz, name]) =>
          `<label><span>${name}</span><input data-notiz="${platz}" maxlength="300"></label>`).join("")}</div>
        <label class="ablauf-mikros"><span>Mikros</span><input data-feld="mikros" placeholder="zum Beispiel: Funk 1 = Max"></label>`;
      karte.querySelector('[data-feld="art"]').value = p.art;
      karte.querySelector('[data-feld="titel"]').value = p.titel;
      karte.querySelector('[data-feld="seite"]').value = p.seite ?? "";
      karte.querySelector('[data-feld="mikros"]').value = mikrosText(p.mikros);
      for (const [platz] of ZEIGEN) karte.querySelector(`[data-notiz="${platz}"]`).value = p.notizen[platz] || "";
      return karte;
    }));
    if (!punkte.length) feld("punkte").innerHTML = `<p class="leise">Noch leer. „+ Punkt“ oder „Songs aus der Setlist“.</p>`;
    markieren(stand.aktuell);
  }

  function markieren(aktuell) {
    for (const karte of feld("punkte").querySelectorAll(".ablauf-punkt")) {
      karte.classList.toggle("ist-jetzt", Number(karte.dataset.index) === aktuell);
      karte.classList.toggle("ist-vorbei", Number(karte.dataset.index) < aktuell);
    }
  }

  function speichernBald() {
    clearTimeout(speichernUhr);
    feld("gespeichert").textContent = "…";
    speichernUhr = setTimeout(speichern, 500);
  }
  async function speichern() {
    clearTimeout(speichernUhr);
    try {
      const neu = await senden("/ablauf", { punkte });
      stand = { ...stand, ...neu, punkte: neu.punkte };
      feld("gespeichert").textContent = "gespeichert";
      jetztZeigen({ aktuell: neu.aktuell, anzahl: neu.punkte.length, jetzt: neu.jetzt, naechster: neu.naechster,
                    tausch: neu.tausch, tausch_naechster: neu.tausch_naechster });
      mikrosZeigen(neu.mikros);
    } catch { feld("gespeichert").textContent = "nicht gespeichert"; }
  }

  feld("punkte").addEventListener("input", (ereignis) => {
    const karte = ereignis.target.closest(".ablauf-punkt");
    if (!karte) return;
    const p = punkte[Number(karte.dataset.index)], el = ereignis.target;
    if (el.dataset.notiz) p.notizen[el.dataset.notiz] = el.value;
    else if (el.dataset.feld === "titel") p.titel = el.value;
    else if (el.dataset.feld === "art") p.art = el.value;
    else if (el.dataset.feld === "seite") p.seite = el.value ? Number(el.value) : null;
    else if (el.dataset.feld === "mikros") p.mikros = mikrosLesen(el.value);
    speichernBald();
  });
  feld("punkte").addEventListener("click", async (ereignis) => {
    const knopf = ereignis.target.closest("[data-tun]");
    if (!knopf) return;
    const i = Number(knopf.closest(".ablauf-punkt").dataset.index);
    const tun = knopf.dataset.tun;
    if (tun === "jetzt") {
      await speichern();
      return annehmen(await senden("/ablauf/schalten", { wohin: i }).catch(() => stand));
    }
    if (tun === "weg" && !confirm(`Punkt ${i + 1} „${punkte[i].titel}“ löschen?`)) return;
    if (tun === "weg") punkte.splice(i, 1);
    if (tun === "hoch" && i > 0) [punkte[i - 1], punkte[i]] = [punkte[i], punkte[i - 1]];
    if (tun === "runter" && i < punkte.length - 1) [punkte[i + 1], punkte[i]] = [punkte[i], punkte[i + 1]];
    await speichern();
    bauen();
  });
  feld("dazu").onclick = async () => {
    punkte.push({ art: "song", titel: "", song: null, seite: null, mikros: {}, notizen: {} });
    await speichern();
    bauen();
    feld("punkte").lastElementChild?.querySelector('[data-feld="titel"]')?.focus();
  };
  feld("setlist").onclick = async () => {
    await speichern();
    const neu = await senden("/ablauf/setlist").catch(() => null);
    if (!neu) return;
    annehmen(neu);
    meldung(neu.neu ? `${neu.neu} Songs angehängt.` : "Alle Songs der Setlist stehen schon im Ablauf.", "ok");
  };
  feld("folgen").onchange = async (ereignis) => {
    const neu = await senden("/ablauf/licht_folgen", { an: ereignis.target.checked }).catch(() => null);
    if (neu) stand.licht_seite_folgen = neu.licht_seite_folgen;
  };

  // --- Während der Show ---------------------------------------------------------------

  function punktHtml(p, ueberschrift, tausch) {
    if (!p) return `<div class="ablauf-gross leise">${ueberschrift}: –</div>`;
    const notizen = ZEIGEN.filter(([platz]) => p.notizen[platz]).map(([platz, name]) =>
      `<div class="ablauf-notiz"><span>${name}</span> ${t(p.notizen[platz])}</div>`).join("");
    return `<div class="ablauf-gross"><span class="leise">${ueberschrift}</span>
        <b>${t(p.titel)}</b> <span class="leise">${t(stand?.arten?.[p.art] ?? "")}${p.seite ? ` · Seite ${p.seite}` : ""}</span></div>
      ${notizen}${tausch?.length ? `<div class="ablauf-notiz ablauf-tausch"><span>Mikros</span> ${tausch.map((s) => t(s.text)).join(" · ")}</div>` : ""}`;
  }

  let jetztSig = "";
  function jetztZeigen(a) {
    if (!a) return;
    const sig = JSON.stringify(a);
    if (sig === jetztSig) return;
    jetztSig = sig;
    feld("jetzt").innerHTML = a.aktuell < 0 ? `<div class="ablauf-gross"><b>Noch nicht angefangen</b>
      <span class="leise">(Einlass) · ${a.anzahl} Punkte</span></div>` : punktHtml(a.jetzt, `Jetzt ${a.aktuell + 1}/${a.anzahl}`, a.tausch);
    feld("naechster").innerHTML = punktHtml(a.naechster, "Als nächstes", a.tausch_naechster);
    feld("weiter").disabled = a.aktuell >= a.anzahl - 1;
    feld("zurueck").disabled = a.aktuell < 0;
    markieren(a.aktuell);
  }

  let mikroListe = [];
  function mikrosZeigen(mikros) {
    if (!mikros?.length) return;
    mikroListe = mikros;
    feld("mikros").classList.remove("leise");
    feld("mikros").innerHTML = mikros.map((m, i) => `<div class="zeile ablauf-akku"><b>${t(m.name)}</b>
      <span class="leise">${m.akku ? `Akku gewechselt um ${t(m.akku)}` : "Akku: noch nicht gewechselt"}</span>
      <button class="klein" data-akku="${i}">Akku gewechselt</button></div>`).join("");
  }
  feld("mikros").addEventListener("click", async (ereignis) => {
    const knopf = ereignis.target.closest("[data-akku]");
    if (!knopf) return;
    const neu = await senden("/ablauf/akku", { mikro: mikroListe[Number(knopf.dataset.akku)]?.name }).catch(() => null);
    if (neu) mikrosZeigen(neu.mikros);
  });

  feld("weiter").onclick = () => senden("/ablauf/schalten", { wohin: "weiter" }).catch(() => {});
  feld("zurueck").onclick = () => senden("/ablauf/schalten", { wohin: "zurueck" }).catch(() => {});

  api("/ablauf").then((neu) => { if (!beendet) annehmen(neu); }).catch(() => {});
  const nachrichten = nachrichtenKasten(feld("nachrichten"));
  const abmelden = abonnieren((live) => {
    if (live?.ablauf && stand) jetztZeigen(live.ablauf);
    nachrichten.zeigen(live?.nachrichten, live?.plaetze);
  });
  return () => {
    beendet = true;
    abmelden();
    if (speichernUhr) speichern();
  };
}
