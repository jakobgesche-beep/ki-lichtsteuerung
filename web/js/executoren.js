// Die Fader-Leiste wie an einem großen Pult: 10 Fader pro Seite, rechts Seiten und Grand Master.
//   Sequenz          Go+, Go−, Flash (solange gedrückt), Aus. Fader hoch startet, ganz runter schaltet aus.
//                    Die Tasten oben, Mitte, unten sind frei belegbar (Rechtsklick): auch Swop, Select, Learn, Rate 1.
//   Gruppen-Master   Fader = Helligkeit der Gruppe. Flash: voll. Aus: dunkel (nochmal: wieder an).
//   Tempo            Fader = Tempo aller Effekte (Mitte normal). Learn: im Takt tippen. 1×: zurück.
//   Automatik        Fader = wie viel vom Musik-Licht zu sehen ist (startet bei 0). Auch rechts neben Grand als „Auto“.
// Die Fader sind selbst gebaut (kein Browser-Schieberegler): So sehen sie auf Mac und Windows gleich aus.
import { api, senden, t, meldung } from "./api.js";

const ART_KURZ = { sequenz: "SEQ", gruppe: "GRP", tempo: "SPEED", automatik: "AUTO" };
const GEHALTEN = ["flash", "temp", "swop"];      // wirken nur, solange gedrückt
const NUR_SEQUENZ = ["zurueck", "pause", "anfang"];

// Was auf einer Taste steht (je nach Art des Faders)
function tastenText(taste, e) {
  if (e.art === "tempo" && ["go", "toggle", "learn"].includes(taste)) return "Learn";
  if (e.art === "tempo" && ["aus", "rate1"].includes(taste)) return "1×";
  if (taste === "go") return e.art === "gruppe" || e.art === "automatik" ? "An" : "Go+";
  if (taste === "aus") return e.art === "gruppe" && e.stumm ? "An" : "Aus";
  return { zurueck: "Go−", toggle: "An/Aus", flash: "Flash", temp: "Temp", pause: "Pause", anfang: "Top", swop: "Swop",
    select: "Select", learn: "Learn", rate1: "Rate 1" }[taste] ?? "";
}

function tasteVersteckt(taste, e) {
  if (NUR_SEQUENZ.includes(taste)) return e.art !== "sequenz";
  if (e.art === "tempo") return taste === "flash" || taste === "select";
  if (["learn", "rate1"].includes(taste)) return e.art !== "sequenz";
  return e.art === "gruppe" && taste === "toggle" && e.tasten?.unten === "aus";     // „Aus“ unten schaltet schon
}

function tasteAn(taste, e) {
  return (taste === "flash" && e.flash && !e.swop) || (taste === "swop" && e.swop) || (taste === "temp" && e.temp)
    || (taste === "pause" && e.pausiert) || (taste === "toggle" && e.laeuft && e.art !== "tempo")
    || (taste === "rate1" && e.art === "sequenz" && Math.abs((e.rate ?? 1) - 1) > 0.01);
}

function prozent(wert) {
  return Math.round(wert * 100);
}

function faktorText(faktor) {
  if (!faktor) return "";
  if (Math.abs(faktor - 1) < 0.01) return "1×";
  if (faktor < 1) return `1/${Math.round(1 / faktor * 10) / 10}×`;
  return `${Math.round(faktor * 10) / 10}×`;
}

// Ein senkrechter Fader. Meldet Werte gedrosselt (alle 40 ms) und den letzten beim Loslassen.
export function senkrechterRegler(element, melden) {
  let ziehen = false;
  let wert = 0;
  let zuletzt = 0;
  let wartet = null;
  const fuellung = element.querySelector(".regler-fuellung");
  const griff = element.querySelector(".regler-griff");

  function zeichnen(neu) {
    wert = Math.max(0, Math.min(1, neu));
    fuellung.style.height = `${wert * 100}%`;
    griff.style.bottom = `calc(${wert * 100}% - 7px)`;
    element.setAttribute("aria-valuenow", String(prozent(wert)));
  }
  function schicken(sofort = false) {
    const jetzt = performance.now();
    clearTimeout(wartet);
    if (sofort || jetzt - zuletzt > 40) {
      zuletzt = jetzt;
      melden(wert);
    } else {
      wartet = setTimeout(() => schicken(true), 45);
    }
  }
  function ausZeiger(ereignis) {
    const rahmen = element.getBoundingClientRect();
    return 1 - (ereignis.clientY - rahmen.top - 7) / Math.max(1, rahmen.height - 14);
  }
  element.addEventListener("pointerdown", (ereignis) => {
    ziehen = true;
    element.setPointerCapture(ereignis.pointerId);
    element.classList.add("zieht");
    zeichnen(ausZeiger(ereignis));
    schicken();
    ereignis.preventDefault();
  });
  element.addEventListener("pointermove", (ereignis) => {
    if (!ziehen) return;
    zeichnen(ausZeiger(ereignis));
    schicken();
  });
  const loslassen = () => {
    if (!ziehen) return;
    ziehen = false;
    element.classList.remove("zieht");
    schicken(true);
  };
  element.addEventListener("pointerup", loslassen);
  element.addEventListener("pointercancel", loslassen);
  element.addEventListener("lostpointercapture", loslassen);
  element.addEventListener("wheel", (ereignis) => {
    ereignis.preventDefault();
    zeichnen(wert + (ereignis.deltaY < 0 ? 0.05 : -0.05));
    schicken();
  }, { passive: false });
  element.addEventListener("keydown", (ereignis) => {
    const schritte = { ArrowUp: 0.05, ArrowDown: -0.05, PageUp: 0.25, PageDown: -0.25, Home: 1, End: -1 };
    if (!(ereignis.key in schritte)) return;
    ereignis.preventDefault();
    ereignis.stopPropagation();
    zeichnen(wert + schritte[ereignis.key]);
    schicken(true);
  });
  return {
    setzen(neu) { if (!ziehen) zeichnen(neu); },
    get zieht() { return ziehen; },
  };
}

function reglerHtml(nummer) {
  return `<div class="regler" data-regler="${nummer}" tabindex="0" role="slider" aria-valuemin="0" aria-valuemax="100">
    <div class="regler-spur"></div><div class="regler-fuellung"></div><div class="regler-griff"></div></div>`;
}

// zielWahl(nummer) darf einen Klick auf einen Fader "abfangen" (Store/Assign/... im Pult-Tab).
export function executorLeiste(huelle, { zielWahl = null, seiteFest = null } = {}) {
  huelle.classList.add("faderleiste");
  huelle.innerHTML = `<div class="fader-reihe"></div>
    <div class="fader-rechts">
      <div class="seiten"></div>
      <div class="grand auto-fader" title="Automatik: wie viel vom Musik-Licht zu sehen ist (startet bei 0)">
        <div class="ex-kopf"><span class="ex-name">Auto</span></div>
        ${reglerHtml("auto")}<div class="ex-wert" data-auto-wert>0</div></div>
      <div class="grand"><div class="ex-kopf"><span class="ex-name">Grand</span></div>
        ${reglerHtml("grand")}<div class="ex-wert" data-grand-wert>100</div></div>
    </div>`;
  const reihe = huelle.querySelector(".fader-reihe");
  const seiten = huelle.querySelector(".seiten");
  const regler = new Map();
  let seite = null;
  let stand = "";
  let pultStand = null;

  const grandRegler = senkrechterRegler(huelle.querySelector('[data-regler="grand"]'),
    (wert) => senden("/grand", { wert }).catch(() => {}));
  const autoRegler = senkrechterRegler(huelle.querySelector('[data-regler="auto"]'),
    (fader) => senden("/automatik", { fader }).catch(() => {}));

  function aufbauen(pult) {
    const von = (seite - 1) * pult.pro_seite;
    reihe.innerHTML = pult.executoren.slice(von, von + pult.pro_seite).map((e) => `
      <div class="ex" data-ex="${e.nummer}">
        <div class="ex-kopf" data-ziel="${e.nummer}" title="Klick: wählen · Rechtsklick: Einstellungen"><span class="ex-nr">${e.nummer}</span><span class="ex-name"></span><span class="ex-art"></span></div>
        <div class="ex-cue"></div>
        <div class="ex-blende" hidden><i></i></div>
        <div class="ex-next"></div>
        <div class="ex-mitte">${reglerHtml(e.nummer)}<div class="ex-wert"></div></div>
        <div class="ex-tasten">
          <button data-platz="oben" data-nr="${e.nummer}">Go+</button>
          <button data-taste="zurueck" data-nr="${e.nummer}">Go−</button>
          <button data-platz="mitte" data-nr="${e.nummer}" class="flash">Flash</button>
          <button data-platz="unten" data-nr="${e.nummer}">Aus</button>
        </div>
      </div>`).join("");
    regler.clear();
    reihe.querySelectorAll(".regler").forEach((element) => {
      const nummer = Number(element.dataset.regler);
      regler.set(nummer, senkrechterRegler(element, (wert) =>
        senden(`/executor/${nummer}/fader`, { wert }).catch(() => {})));
    });
    seitenStand = "";
    seitenZeigen(pult);
  }

  // Seiten-Knöpfe mit Namen („Band“, „Chor“). Doppelklick: umbenennen (nicht neu zeichnen, solange getippt wird).
  let seitenStand = "";
  function seitenZeigen(pult) {
    const namen = pult.seiten_namen || [];
    const sig = JSON.stringify([seite, pult.seiten, namen]);
    if (sig === seitenStand || seiten.querySelector("input")) return;
    seitenStand = sig;
    seiten.innerHTML = Array.from({ length: pult.seiten }, (_, i) =>
      `<button data-seite="${i + 1}" class="${i + 1 === seite ? "an" : ""}" title="Doppelklick: Seite benennen">Seite ${i + 1}${
        namen[i] ? `<small>${t(namen[i])}</small>` : ""}</button>`).join("");
  }
  seiten.addEventListener("dblclick", (ereignis) => {
    const knopf = ereignis.target.closest("[data-seite]");
    if (!knopf) return;
    const nummer = Number(knopf.dataset.seite);
    const feld = document.createElement("input");
    feld.className = "seiten-name";
    feld.maxLength = 16;
    feld.placeholder = `Seite ${nummer}`;
    feld.value = pultStand?.seiten_namen?.[nummer - 1] || "";
    knopf.replaceWith(feld);
    feld.focus();
    feld.select();
    let fertig = false;
    const ende = (speichern) => {
      if (fertig) return;
      fertig = true;
      feld.remove();
      seitenStand = "";
      if (speichern) senden("/pult/seite/name", { seite: nummer, name: feld.value }).then(zeigen).catch(() => {});
      else if (pultStand) seitenZeigen(pultStand);
    };
    feld.addEventListener("keydown", (e) => {
      e.stopPropagation();                       // Tastenkürzel (Store, Go …) nicht auslösen
      if (e.key === "Enter") ende(true);
      if (e.key === "Escape") ende(false);
    });
    feld.addEventListener("blur", () => ende(true));
  });

  function streifen(e, pult) {
    const element = reihe.querySelector(`[data-ex="${e.nummer}"]`);
    if (!element) return;
    const sig = JSON.stringify([e.art, e.name, e.index, e.anzahl, e.cue, e.cue_nr, e.naechster, e.naechster_nr, e.wartet, e.wartet_nr, e.flash, e.stumm, e.song,
      e.faktor, e.laeuft, pult.haupt === e.nummer, e.pausiert, e.speed, e.bpm, e.tasten, e.swop, e.temp, e.rate, e.mischung]);
    if (element.dataset.sig !== sig) {
      element.dataset.sig = sig;
      const laeuft = e.art === "automatik" ? e.laeuft : e.index >= 0;
      element.className = `ex ${e.art ? "art-" + e.art : "frei"} ${laeuft ? "laeuft" : ""} ${pult.haupt === e.nummer ? "haupt" : ""} ${e.stumm ? "stumm" : ""} ${e.wartet ? "wartet" : ""} ${e.pausiert ? "pausiert" : ""}`;
      element.querySelector(".ex-name").textContent = e.name || "frei";
      // Fader-Funktion und Rate kurz neben der Art: „XF“ (X-Fade), „RATE“, „SEQ 2×“ (Learn hat die Rate geändert)
      const rate = e.art === "sequenz" && Math.abs((e.rate ?? 1) - 1) > 0.01 && e.mischung !== "rate" ? ` ${faktorText(e.rate)}` : "";
      element.querySelector(".ex-art").textContent = (e.art === "sequenz" && e.mischung === "xfade" ? "XF"
        : e.art === "sequenz" && e.mischung === "rate" ? "RATE" : ART_KURZ[e.art] ?? "") + rate;
      let cue = "";
      let next = "";
      if (e.art === "sequenz") {
        cue = (e.pausiert ? "⏸ " : "") + (e.index >= 0 ? `${e.cue_nr ?? e.index + 1} ${e.cue ?? ""}` : `aus · ${e.anzahl} Cues`);
        next = e.wartet ? `wartet auf die Eins ▸ ${e.wartet_nr}` : e.naechster ? `▸ ${e.naechster_nr ?? ""} ${e.naechster}` : "";
      } else if (e.art === "gruppe") {
        cue = e.stumm ? "Gruppe aus" : "Helligkeit";
      } else if (e.art === "tempo") {
        cue = `Speed ${e.speed ?? 1} · ${Math.round(e.bpm ?? 0)} BPM`;
      } else if (e.art === "automatik") {
        cue = e.laeuft ? "Musik-Licht" : "Musik-Licht aus";
      } else {
        cue = "Store oder Assign";
      }
      element.querySelector(".ex-cue").textContent = cue;
      element.querySelector(".ex-next").textContent = next;
      const leer = !e.art;
      for (const knopf of element.querySelectorAll(".ex-tasten button")) {
        const taste = knopf.dataset.platz ? (e.tasten?.[knopf.dataset.platz] ?? "") : knopf.dataset.taste;
        knopf.dataset.art = taste;
        knopf.textContent = leer ? (knopf.dataset.platz === "oben" ? "Go+" : knopf.dataset.platz === "mitte" ? "Flash"
          : knopf.dataset.platz === "unten" ? "Aus" : "Go−") : tastenText(taste, e);
        knopf.hidden = !leer && tasteVersteckt(taste, e);
        knopf.disabled = leer;
        knopf.classList.toggle("flash", GEHALTEN.includes(taste));
        knopf.classList.toggle("an", !leer && tasteAn(taste, e));
      }
      // Rate und X-Fade: Der Fader regelt nicht die Helligkeit – das steht klein dabei
      element.classList.toggle("fader-rate", e.mischung === "rate");
      element.classList.toggle("fader-xfade", e.mischung === "xfade");
    }
    // Überblendung läuft: dünner Balken unter dem Cue (wie weit sie ist)
    const blende = element.querySelector(".ex-blende");
    const zeigt = e.art === "sequenz" && e.index >= 0 && (e.blende ?? 1) < 1;
    if (blende.hidden === zeigt) blende.hidden = !zeigt;
    if (zeigt) blende.firstChild.style.width = `${Math.round(e.blende * 100)}%`;
    const wert = element.querySelector(".ex-wert");
    const text = e.art === "tempo" || (e.art === "sequenz" && e.mischung === "rate") ? faktorText(e.faktor ?? e.rate)
      : e.art ? String(prozent(e.fader)) : "";
    if (wert.textContent !== text) wert.textContent = text;
    regler.get(e.nummer)?.setzen(e.fader);
  }

  function zeigen(pult) {
    if (!pult) return;
    pultStand = pult;
    const neueSeite = seiteFest ?? pult.seite;
    if (neueSeite !== seite || stand !== `${pult.seiten}/${pult.pro_seite}`) {
      seite = neueSeite;
      stand = `${pult.seiten}/${pult.pro_seite}`;
      aufbauen(pult);
    }
    seitenZeigen(pult);
    const von = (seite - 1) * pult.pro_seite;
    pult.executoren.slice(von, von + pult.pro_seite).forEach((e) => streifen(e, pult));
    grandRegler.setzen(pult.grand);
    const gw = huelle.querySelector("[data-grand-wert]");
    const gText = String(prozent(pult.grand));
    if (gw.textContent !== gText) gw.textContent = gText;
    huelle.querySelector(".grand:not(.auto-fader)").classList.toggle("warn", pult.grand < 0.999);
    if (pult.automatik) {
      autoRegler.setzen(pult.automatik.fader);
      const aw = huelle.querySelector("[data-auto-wert]");
      const aText = String(prozent(pult.automatik.flash ? 1 : pult.automatik.fader));
      if (aw.textContent !== aText) aw.textContent = aText;
      huelle.querySelector(".auto-fader").classList.toggle("laeuft", Boolean(pult.automatik.laeuft));
    }
  }

  // Tasten: Flash, Temp, Swop nur solange gedrückt. Loslassen auch, wenn der Finger abrutscht oder das Fenster wechselt.
  let gehalten = null;               // {nummer, taste}
  const flashLos = () => {
    if (gehalten === null) return;
    senden(`/executor/${gehalten.nummer}/taste`, { taste: gehalten.taste, an: false }).catch(() => {});
    gehalten = null;
  };
  huelle.addEventListener("pointerdown", (ereignis) => {
    const knopf = ereignis.target.closest(".ex-tasten button");
    if (!knopf || knopf.disabled) return;
    const nummer = Number(knopf.dataset.nr);
    if (zielWahl?.(nummer)) return;
    const taste = knopf.dataset.art || knopf.dataset.taste;
    if (!taste) return;
    if (GEHALTEN.includes(taste)) {
      knopf.setPointerCapture?.(ereignis.pointerId);
      gehalten = { nummer, taste };
      senden(`/executor/${nummer}/taste`, { taste, an: true }).then(zeigen).catch(() => (gehalten = null));
    } else {
      senden(`/executor/${nummer}/taste`, { taste }).then(zeigen).catch(() => {});
    }
  });
  huelle.addEventListener("pointerup", flashLos);
  huelle.addEventListener("pointercancel", flashLos);
  window.addEventListener("blur", flashLos);
  huelle.addEventListener("click", (ereignis) => {
    const seitenKnopf = ereignis.target.closest("[data-seite]");
    if (seitenKnopf) {
      senden("/pult/seite", { seite: Number(seitenKnopf.dataset.seite) }).then(zeigen).catch(() => {});
      return;
    }
    const ziel = ereignis.target.closest("[data-ziel], .ex-cue, .ex-next");
    const streifenElement = ereignis.target.closest("[data-ex]");
    if (ziel && streifenElement && !ereignis.target.closest(".ex-tasten button")) {
      const nummer = Number(streifenElement.dataset.ex);
      if (zielWahl?.(nummer)) return;
      if (pultStand?.executoren[nummer - 1]?.art === "sequenz") senden("/befehl", { text: `Fader ${nummer}` }).catch(() => {});
    }
  });

  // --- Rechtsklick auf einen Fader: Einstellungen wie am Pult (Name, Farbe, Fader-Funktion, Aus-Zeit, Tasten) ---

  let menue = null;
  let auswahlListen = null;          // Farben, Tastenarten, Fader-Funktionen (einmal vom Server)
  const menueZu = () => { menue?.remove(); menue = null; };
  const ausserhalb = (ereignis) => { if (menue && !menue.contains(ereignis.target)) menueZu(); };
  const esc = (ereignis) => { if (ereignis.key === "Escape") menueZu(); };
  document.addEventListener("pointerdown", ausserhalb, true);
  document.addEventListener("keydown", esc);

  function menueBauen(e) {
    const { executor_farben: farben, tasten_arten: tastenArten, mischungen } = auswahlListen;
    const tastenWahl = (platz) => `<label>${platz[0].toUpperCase() + platz.slice(1)}
      <select data-menue-taste="${platz}">${Object.entries(tastenArten).map(([k, v]) =>
        `<option value="${k}" ${e.tasten?.[platz] === k ? "selected" : ""}>${v}</option>`).join("")}</select></label>`;
    return `<div class="em-kopf"><b>Fader ${e.nummer}</b> · ${t(e.name || "")}<button class="klein" data-menue-zu>×</button></div>
      <label>Name <input data-menue-label value="${t(e.label || "")}" placeholder="${t(e.sequenz || e.gruppe || e.name || "")}"></label>
      <div class="em-farben"><span>Farbe</span><button class="em-farbe ${e.farbe ? "" : "an"}" data-menue-farbe="">–</button>${farben.map((f) =>
        `<button class="em-farbe ${e.farbe === f ? "an" : ""}" data-menue-farbe="${f}" style="background:${f}" title="${f}"></button>`).join("")}</div>
      ${e.art === "sequenz" ? `
        <div class="em-gruppe"><span>Fader-Funktion</span>${Object.entries(mischungen).map(([k, v]) =>
          `<label class="schalter"><input type="radio" name="mischung-${e.nummer}" data-menue-mischung="${k}" ${e.mischung === k ? "checked" : ""}> ${v}</label>`).join("")}
          <p class="leise">${{ master: "Fader regelt nur die Helligkeit, die hellste gewinnt. Farbe und Position kommen vom zuletzt gestarteten Fader.",
            ueberblenden: "Fader blendet alles gegen das darunter über (gut für Songs aus der Probe).",
            xfade: "Der Fader ist die Überblendung: hochschieben fährt in den nächsten Cue, so schnell wie die Hand. Wieder runter: der nächste.",
            rate: "Der Fader macht alle Cue-Zeiten schneller oder langsamer. Mitte: normal, oben 4-mal so schnell, unten ¼." }[e.mischung] ?? ""}</p>
          <p class="leise">Rate: ${faktorText(e.rate ?? 1)} ${Math.abs((e.rate ?? 1) - 1) > 0.01 ? '<button class="klein" data-menue-rate1>Rate 1</button>' : "(Learn-Taste: im Takt tippen)"}</p></div>
        <label>Aus-Zeit <input type="number" min="0" max="60" step="0.5" data-menue-aus="1" value="${e.aus_zeit_s ?? 1}"> s</label>
        <label class="schalter"><input type="checkbox" data-menue-eins ${e.go_auf_eins ? "checked" : ""}> Go auf die Eins (wartet auf den Taktanfang)</label>` : ""}
      <div class="em-gruppe"><span>Tasten (Mac, iPad)</span>${["oben", "mitte", "unten"].map(tastenWahl).join("")}
        <button class="klein" data-menue-tasten-standard>Standard</button></div>`;
  }

  async function menueOeffnen(nummer, x, y) {
    const e = pultStand?.executoren[nummer - 1];
    if (!e?.art) return meldung(`Auf Fader ${nummer} liegt nichts. Erst Store oder Assign.`);
    if (!auswahlListen) auswahlListen = await api("/pult");
    menueZu();
    menue = document.createElement("div");
    menue.className = "ex-menue";
    menue.dataset.nr = nummer;
    menue.innerHTML = menueBauen(e);
    document.body.append(menue);
    const breite = menue.offsetWidth, hoehe = menue.offsetHeight;
    menue.style.left = `${Math.max(8, Math.min(x, innerWidth - breite - 8))}px`;
    menue.style.top = `${Math.max(8, Math.min(y - hoehe, innerHeight - hoehe - 8))}px`;
    menue.addEventListener("click", menueKlick);
    menue.addEventListener("change", menueAenderung);
  }

  async function menueSenden(pfad, daten) {
    const nummer = Number(menue.dataset.nr);
    const status = await senden(`/executor/${nummer}/${pfad}`, daten);
    zeigen(status);
    const e = status.executoren[nummer - 1];
    if (menue && e) {
      const fokus = document.activeElement?.dataset?.menueLabel !== undefined;
      if (!fokus) { menue.innerHTML = menueBauen(e); }
    }
  }

  function menueKlick(ereignis) {
    const k = ereignis.target.closest("button");
    if (!k) return;
    if (k.dataset.menueZu !== undefined) return menueZu();
    if (k.dataset.menueFarbe !== undefined) return menueSenden("farbe", { farbe: k.dataset.menueFarbe || null }).catch(() => {});
    if (k.dataset.menueTastenStandard !== undefined) return menueSenden("tasten", {}).catch(() => {});
    if (k.dataset.menueRate1 !== undefined) return menueSenden("taste", { taste: "rate1" }).catch(() => {});
  }

  function menueAenderung(ereignis) {
    const el = ereignis.target;
    const d = el.dataset;
    let anfrage = null;
    if (d.menueLabel !== undefined) anfrage = menueSenden("label", { label: el.value });
    else if (d.menueMischung) anfrage = menueSenden("einstellungen", { mischung: d.menueMischung });
    else if (d.menueAus) anfrage = menueSenden("einstellungen", { aus_zeit_s: Number(el.value) });
    else if (d.menueEins !== undefined) anfrage = menueSenden("einstellungen", { go_auf_eins: el.checked });
    else if (d.menueTaste) {
      const tasten = Object.fromEntries([...menue.querySelectorAll("[data-menue-taste]")].map((s) => [s.dataset.menueTaste, s.value]));
      anfrage = menueSenden("tasten", { tasten });
    }
    anfrage?.catch(() => {});
  }

  huelle.addEventListener("contextmenu", (ereignis) => {
    const streifen = ereignis.target.closest("[data-ex]");
    if (!streifen) return;
    ereignis.preventDefault();
    menueOeffnen(Number(streifen.dataset.ex), ereignis.clientX, ereignis.clientY).catch(() => {});
  });

  return {
    zeigen,
    laden() {},              // früher: Sequenzen für die Auswahl; jetzt kommt alles über die Live-Daten
    abbauen() {
      window.removeEventListener("blur", flashLos);
      document.removeEventListener("pointerdown", ausserhalb, true);
      document.removeEventListener("keydown", esc);
      menueZu();
    },
  };
}
