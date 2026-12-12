// Phaser-Editor wie am Profi-Pult. Zeigt einen Effekt aus dem Programmer:
//   Reiter      jeder laufende Effekt (Form, eigener Phaser, Verweis auf den Pool), × hält ihn an
//   Bild        „Form“: die Schritte (Pan/Tilt) mit ziehbaren Punkten · „Geräte“: der Weg jedes Geräts (vom Programm
//               gerechnet, genau wie das Licht läuft) mit seiner Phase
//   Zeitleiste  Helligkeit und Farbe jedes Geräts über eine Runde: so sieht man Chases und Phasen
//   Encoder     Size, Speed (Beats + Speed-Master), Phase von–bis, Width, Wings, Richtung, Übergang
//   Schritte    Schritt wählen, Werte ändern, Schritt dazu oder weg
// Jede Änderung geht sofort ins Licht (Programmer). Store Phaser legt ihn in den Phaser-Pool.
import { api, t, meldung } from "../api.js";
import { farbName } from "./pools.js";

const RICHTUNGEN = { vor: "→ Vor", zurueck: "← Zurück", pendel: "↔ Pendel" };
const UEBERGAENGE = { weich: "Weich", linear: "Linear", sprung: "Sprung" };
const BEATS = [0.5, 1, 2, 4, 8, 16, 32];
const FARBEN = {
  rot: "#ff0000", gruen: "#00ff00", blau: "#0000ff", weiss: "#ffffff", warmweiss: "#ffd9a0", gold: "#ffb030",
  orange: "#ff8000", gelb: "#ffff00", pink: "#ff00a0", lila: "#8000ff", cyan: "#00ffff", hellblau: "#80c0ff",
};
const STARTER = {
  dimmer: { name: "Dimmer-Chase", effekt: { schritte: [{ helligkeit: 1 }, { helligkeit: 0 }], relativ: [], phase: [0, 360] } },
  position: { name: "Quadrat (Pan/Tilt)", effekt: { schritte: [{ pan: -15, tilt: -10 }, { pan: 15, tilt: -10 }, { pan: 15, tilt: 10 }, { pan: -15, tilt: 10 }],
    uebergang: "linear", phase: [0, 360] } },
  farbe: { name: "Farb-Wechsel", effekt: { schritte: [{ farbe: "rot" }, { farbe: "blau" }], relativ: [], phase: [0, 0] } },
};
const weich = (u) => 0.5 - 0.5 * Math.cos(Math.PI * u);
const uebergang = (art, u) => (art === "sprung" ? 0 : art === "linear" ? u : weich(u));

function effektName(ctx, e) {
  if (e.aufnahme) return `● Aufnahme · ${e.schritte?.length ?? 0} Steps`;
  if (e.art) return ctx.pools?.form_namen?.[e.art] ?? e.art;
  if (e.phaser !== undefined) {
    const eintrag = ctx.pools?.pools?.phaser?.find((p) => String(p.nr) === String(e.phaser));
    return `Phaser ${e.phaser}${eintrag?.name ? " " + eintrag.name : ""}`;
  }
  return `Phaser · ${e.schritte?.length ?? 0} Schritte`;
}

// Der Effekt mit allem, was der Pool-Eintrag mitbringt (Verweis aufgelöst) – zum Anzeigen
function aufgeloest(ctx, e) {
  if (e.phaser === undefined) return e;
  const vorlage = ctx.pools?.pools?.phaser?.find((p) => String(p.nr) === String(e.phaser)) ?? {};
  const { nr: _nr, name: _name, ...rest } = vorlage;
  const { phaser: _p, ...eigen } = e;
  return { ...rest, ...eigen };
}

export const phaserEditor = {
  kategorie: "Bedienen", titel: () => "Phaser Editor", hilfe: "Schritte, Kurven, Phase pro Gerät, Size/Speed/Width/Wings",
  standard: { w: 12, h: 6 },
  baue(koerper, ctx) {
    koerper.innerHTML = `<div class="pe">
      <div class="pe-kopf"><span class="pe-reiter"></span><span class="pe-knoepfe">
        <select class="pe-neu" title="Neuen Phaser auf die Auswahl legen"><option value="">+ Neu …</option>
          ${Object.entries(STARTER).map(([k, v]) => `<option value="${k}">${v.name}</option>`).join("")}</select>
        <button class="klein" data-pe-step title="Store Step: die Werte im Programmer werden der nächste Schritt (eigener Phaser wie am Pult)">Store Step</button>
        <button class="klein" data-pe-store title="Store Phaser: in den Phaser-Pool">Store Phaser</button></span></div>
      <div class="pe-mitte">
        <div class="pe-bild"><span class="pe-bild-wahl"><button class="klein" data-pe-bild="form">Form</button><button class="klein" data-pe-bild="geraete">Geräte</button></span>
          <canvas class="pe-leinwand"></canvas><div class="pe-leer leise"></div></div>
        <div class="pe-enc"></div>
      </div>
      <div class="pe-zeit"></div>
      <div class="pe-schritte"></div>
    </div>`;
    const $ = (s) => koerper.querySelector(s);
    const leinwand = $(".pe-leinwand");
    let nummer = null;            // welcher Effekt im Programmer
    let aufnahmeLaenge = 0;       // Schritte der Store-Step-Aufnahme beim letzten Zeigen
    let bildArt = null;           // "form" | "geraete" (null: passend zum Effekt)
    let schritt = 0;              // gewählter Schritt
    let vorschau = null;          // vom Programm: Kurven je Gerät
    let vorschauFuer = "";
    let ziehen = null;            // Schritt-Punkt wird gezogen
    let entwurf = null;           // Schritte während des Ziehens (vor dem Senden)
    let sig = "";

    const effekte = () => ctx.pult?.programmer?.effekte ?? [];
    const effekt = () => (nummer !== null ? effekte()[nummer] : null);

    function nummerWaehlen() {
      const liste = effekte();
      if (ctx.phaserNr !== null && ctx.phaserNr !== undefined) {
        const i = liste.findIndex((e) => String(e.phaser) === String(ctx.phaserNr));
        if (i >= 0) { nummer = i; return; }
      }
      if (nummer === null || nummer >= liste.length) nummer = liste.length ? liste.length - 1 : null;
    }

    // --- Änderungen senden (Encoder: gesammelt, ein Dreh = ein Oops-Schritt) ---------------------------

    let offen = {}, uhr = null;
    function aendern(felder, sofort = false) {
      if (nummer === null) return;
      Object.assign(offen, felder);
      clearTimeout(uhr);
      uhr = setTimeout(senden, sofort ? 0 : 120);
    }
    async function senden() {
      const felder = offen;
      offen = {};
      if (!Object.keys(felder).length || nummer === null) return;
      try {
        await ctx.aktion("effekt_aendern", { nummer, felder, gleitend: true });
        vorschauFuer = "";
        zeigen(true);
      } catch { entwurf = null; zeigen(true); }
    }

    async function vorschauHolen() {
      const e = effekt();
      const schluessel = JSON.stringify([nummer, e, ctx.pult?.auswahl?.length]);
      if (!e || schluessel === vorschauFuer) return;
      vorschauFuer = schluessel;
      try { vorschau = await api(`/phaser/vorschau/${nummer}`); } catch { vorschau = null; }
      zeichnen();
      zeitZeigen();
    }

    // --- Anzeige -----------------------------------------------------------------------------------------

    function zeigen(neu = false) {
      nummerWaehlen();
      const liste = effekte();
      const e = effekt();
      const laenge = e?.aufnahme ? e.schritte?.length ?? 0 : 0;     // Store Step: der neue Schritt ist gewählt
      if (laenge && laenge !== aufnahmeLaenge) schritt = laenge - 1;
      aufnahmeLaenge = laenge;
      const neueSig = JSON.stringify([liste, nummer, ctx.pools?.pools?.phaser, ctx.phaserNr, schritt, bildArt]);
      if (!neu && neueSig === sig) return;
      if (koerper.contains(document.activeElement) && document.activeElement.matches("input, select") && !neu) return;
      sig = neueSig;
      $(".pe-reiter").innerHTML = liste.length ? liste.map((x, i) => `<button class="pe-tab ${i === nummer ? "an" : ""}" data-pe-tab="${i}"
          title="${t(x.ziel?.gruppe ?? (x.ziel?.geraete?.length ?? 0) + " Geräte")}">${t(effektName(ctx, x))}<i data-pe-weg="${i}" title="Effekt anhalten">×</i></button>`).join("")
        : `<span class="leise">Kein Effekt im Programmer. Geräte wählen, dann eine Form im Phaser-Pool antippen oder „+ Neu“.</span>`;
      if (!e) {
        $(".pe-enc").innerHTML = "";
        $(".pe-schritte").innerHTML = ctx.phaserNr ? `<span class="leise">Phaser ${ctx.phaserNr} läuft gerade nicht.</span>
          <button class="klein" data-pe-abrufen="${ctx.phaserNr}">Auf die Auswahl legen</button>` : "";
        $(".pe-zeit").innerHTML = "";
        $(".pe-leer").textContent = "Hier erscheint der Weg der Geräte.";
        vorschau = null;
        zeichnen();
        return;
      }
      $(".pe-leer").textContent = "";
      const a = aufgeloest(ctx, e);
      const hatSchritte = Array.isArray(a.schritte);
      const art = bildArt ?? (hatSchritte && a.schritte.some((s) => "pan" in s || "tilt" in s) ? "form" : "geraete");
      koerper.querySelectorAll("[data-pe-bild]").forEach((k) => k.classList.toggle("an", k.dataset.peBild === art));
      encoderZeigen(a);
      schritteZeigen(a);
      zeichnen();
      vorschauHolen();
    }

    function encoderZeigen(a) {
      const m = a.matricks ?? {};
      const phase = a.phase;
      const tempo = a.speed ? `sm${a.speed}` : a.tempo === undefined || a.tempo === "musik" ? "sm1" : "bpm";
      const beats = a.beats ?? (a.art === "strobo_chase" ? 1 : 4);
      $(".pe-enc").innerHTML = `
        <label title="Size: wie groß der Weg ist (Bewegung) oder wie tief es dunkel wird (Dimmer)">Size
          <span class="pe-wert"><input type="range" min="0" max="100" step="1" data-pe-groesse value="${Math.round((a.groesse ?? (a.schritte ? 1 : 0.5)) * 100)}"><b>${Math.round((a.groesse ?? (a.schritte ? 1 : 0.5)) * 100)} %</b></span></label>
        <label title="Speed: so viele Beats dauert eine Runde">Speed
          <span class="pe-wert"><select data-pe-beats>${BEATS.map((b) => `<option value="${b}" ${b === beats ? "selected" : ""}>${b} Beats</option>`).join("")}
            ${BEATS.includes(beats) ? "" : `<option selected value="${beats}">${beats} Beats</option>`}</select>
          <select data-pe-tempo title="Welcher Speed-Master den Takt gibt">${[1, 2, 3, 4, 5].map((n) => `<option value="sm${n}" ${tempo === `sm${n}` ? "selected" : ""}>${t(ctx.pult?.speed?.[n - 1]?.name ?? "Speed " + n)}</option>`).join("")}
            <option value="bpm" ${tempo === "bpm" ? "selected" : ""}>Feste BPM</option></select>
          ${tempo === "bpm" ? `<input type="number" min="10" max="300" data-pe-bpm value="${Number(a.tempo) || 120}">` : ""}</span></label>
        <label title="Phase: Versatz vom ersten bis zum letzten Gerät in Grad. 0 bis 360 = gleichmäßig verteilt, 0 bis 0 = alle gleich">Phase
          <span class="pe-wert"><input type="number" step="15" data-pe-phase="0" value="${phase ? phase[0] : ""}" placeholder="auto"> bis
          <input type="number" step="15" data-pe-phase="1" value="${phase ? phase[1] : ""}" placeholder="auto">
          <span class="pe-mini">${[[0, 0], [0, 180], [0, 360], [0, 720]].map(([v, b]) => `<button class="klein" data-pe-phasen="${v},${b}">${v}–${b}</button>`).join("")}</span></span></label>
        <label title="Width: wie lange jedes Gerät in der Runde mitmacht (100 % = immer)">Width
          <span class="pe-wert"><input type="range" min="2" max="100" step="1" data-pe-breite value="${Math.round((a.breite ?? 1) * 100)}"><b>${Math.round((a.breite ?? 1) * 100)} %</b></span></label>
        <label title="Wings: der Verlauf wird gespiegelt (2 = von außen nach innen)">Wings
          <span class="pe-wert"><span class="mx-stepper"><button class="klein" data-pe-wings="-1">−</button><b>${m.wings ?? 0}</b><button class="klein" data-pe-wings="1">+</button></span>
          <span class="leise">Blocks</span><span class="mx-stepper"><button class="klein" data-pe-blocks="-1">−</button><b>${m.blocks ?? 0}</b><button class="klein" data-pe-blocks="1">+</button></span></span></label>
        <div class="pe-wahl" title="Richtung">${Object.entries(RICHTUNGEN).map(([k, v]) => `<button class="klein ${(a.richtung ?? "vor") === k ? "an" : ""}" data-pe-richtung="${k}">${v}</button>`).join("")}</div>
        ${a.schritte ? `<div class="pe-wahl" title="Übergang zwischen den Schritten">${Object.entries(UEBERGAENGE).map(([k, v]) =>
          `<button class="klein ${(a.uebergang ?? "weich") === k ? "an" : ""}" data-pe-uebergang="${k}">${v}</button>`).join("")}</div>` : ""}`;
    }

    function schritteZeigen(a) {
      const hier = $(".pe-schritte");
      if (!Array.isArray(a.schritte)) {
        const bewegung = ctx.pools?.formen?.Bewegung?.includes(a.art);
        hier.innerHTML = `<span class="leise">Form „${t(effektName(ctx, a))}“.</span>
          ${bewegung ? `<button class="klein" data-pe-umwandeln title="Den Weg als 8 Schritte übernehmen und dann Punkte verschieben">In Schritte umwandeln</button>` : ""}`;
        return;
      }
      const schritte = a.schritte;
      schritt = Math.min(schritt, schritte.length - 1);
      const s = schritte[schritt] ?? {};
      const relativ = new Set(a.relativ ?? ["pan", "tilt"]);
      const felder = [];
      if (s.je_geraet) felder.push(`<span class="leise" title="Aus Store Step mit verschiedenen Werten (zum Beispiel einem Fächer)">+ eigene Werte für ${Object.keys(s.je_geraet).length} Geräte</span>`);
      const feld = (name, titel, wert, extra = "") => felder.push(`<label>${titel}<input type="number" data-pe-feld="${name}" value="${wert ?? ""}" ${extra}></label>`);
      if ("pan" in s || "tilt" in s || !Object.keys(s).length) {
        feld("pan", `Pan${relativ.has("pan") ? " ±" : ""}`, s.pan, `step="1" min="-270" max="270"`);
        feld("tilt", `Tilt${relativ.has("tilt") ? " ±" : ""}`, s.tilt, `step="1" min="-135" max="135"`);
      }
      if ("helligkeit" in s) feld("helligkeit", "Dimmer %", s.helligkeit === undefined ? "" : Math.round(s.helligkeit * 100), `step="5" min="0" max="100"`);
      if ("zoom" in s) feld("zoom", "Zoom %", Math.round((s.zoom ?? 0) * 100), `step="5" min="0" max="100"`);
      if ("farbe" in s) {
        felders(felder, s);
      }
      if ("position" in s) felder.push(`<label>Position<select data-pe-feld="position">${(ctx.info?.positionen ?? []).map((p) =>
        `<option ${p === s.position ? "selected" : ""}>${t(p)}</option>`).join("")}</select></label>`);
      if ("gobo" in s) felder.push(`<label>Gobo<input data-pe-feld="gobo" value="${t(s.gobo)}"></label>`);
      hier.innerHTML = `<span class="pe-chips">${schritte.map((_, i) => `<button class="klein ${i === schritt ? "an" : ""}" data-pe-schritt="${i}">${i + 1}</button>`).join("")}
          <button class="klein" data-pe-dazu title="Schritt dazu (Kopie des gewählten)">+</button>
          <button class="klein" data-pe-weg-schritt ${schritte.length < 2 ? "disabled" : ""} title="Gewählten Schritt löschen">−</button></span>
        <span class="pe-felder">${felder.join("")}
          <label>Übergang<select data-pe-feld="uebergang"><option value="">wie Phaser</option>${Object.entries(UEBERGAENGE).map(([k, v]) =>
            `<option value="${k}" ${s.uebergang === k ? "selected" : ""}>${v}</option>`).join("")}</select></label>
          <select data-pe-attr title="Attribut zum Schritt dazu"><option value="">+ Attribut …</option>
            ${[["helligkeit", "Dimmer"], ["farbe", "Farbe"], ["pan", "Pan/Tilt"], ["zoom", "Zoom"], ["position", "Position"], ["gobo", "Gobo"]]
              .filter(([k]) => !(k in s)).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select></span>`;
    }
    function felders(felder, s) {
      const wert = typeof s.farbe === "string" && s.farbe.startsWith("#") ? s.farbe : FARBEN[s.farbe] ?? "#ffffff";
      felder.push(`<label>Farbe<span class="pe-farbe"><select data-pe-feld="farbe">${Object.keys(FARBEN).map((f) =>
        `<option value="${f}" ${s.farbe === f ? "selected" : ""}>${farbName(f)}</option>`).join("")}
        ${s.farbe?.startsWith?.("#") ? `<option selected value="${s.farbe}">eigene</option>` : ""}</select>
        <input type="color" data-pe-feld="farbe" value="${wert}"></span></label>`);
    }

    // --- Bild: Form (Schritte) oder Geräte ----------------------------------------------------------

    let rahmen = null;            // Umrechnung für das Ziehen
    function zeichnen() {
      const huelle = leinwand.parentElement;
      const b = huelle.clientWidth, h = huelle.clientHeight;
      if (!b || !h) return;
      const pr = window.devicePixelRatio || 1;
      if (leinwand.width !== Math.round(b * pr) || leinwand.height !== Math.round(h * pr)) {
        leinwand.width = Math.round(b * pr); leinwand.height = Math.round(h * pr);
      }
      const c = leinwand.getContext("2d");
      c.setTransform(pr, 0, 0, pr, 0, 0);
      c.clearRect(0, 0, b, h);
      rahmen = null;
      const e = effekt();
      if (!e) return;
      const a = aufgeloest(ctx, e);
      const art = bildArt ?? (Array.isArray(a.schritte) && a.schritte.some((s) => "pan" in s || "tilt" in s) ? "form" : "geraete");
      if (art === "form") formZeichnen(c, b, h, a);
      else geraeteZeichnen(c, b, h);
    }

    function achsen(c, b, h, zu, text) {
      c.strokeStyle = "#2d3137"; c.lineWidth = 1;
      const [x0, y0] = zu(0, 0);
      c.beginPath(); c.moveTo(0, y0 + 0.5); c.lineTo(b, y0 + 0.5); c.moveTo(x0 + 0.5, 0); c.lineTo(x0 + 0.5, h); c.stroke();
      c.fillStyle = "#5c636c"; c.font = "10px -apple-system, sans-serif";
      c.fillText(text[0], b - 32, y0 - 4); c.fillText(text[1], x0 + 4, 12);
    }

    function formZeichnen(c, b, h, a) {
      const schritte = entwurf ?? a.schritte ?? [];
      const punkte = schritte.map((s) => [Number(s.pan ?? 0), Number(s.tilt ?? 0)]);
      const groesste = Math.max(10, ...punkte.flat().map(Math.abs)) * 1.25;
      const s = Math.min(b, h) / 2 / groesste;
      const zu = (pan, tilt) => [b / 2 + pan * s, h / 2 - tilt * s];
      rahmen = { aus: (px, py) => [(px - b / 2) / s, (h / 2 - py) / s] };
      achsen(c, b, h, zu, ["Pan", "Tilt"]);
      const n = punkte.length;
      if (!n) return;
      const pendel = a.richtung === "pendel";
      // Weg: Punkte in gleichen Zeitabständen (dicht = langsam, wie der Übergang)
      c.fillStyle = "#42cdbf";
      const strecken = pendel ? n - 1 : n;
      for (let k = 0; k < strecken; k++) {
        const von = punkte[k], nach = punkte[(k + 1) % n];
        const ue = schritte[k].uebergang ?? a.uebergang ?? "weich";
        for (let i = 0; i < 16; i++) {
          const u = uebergang(ue, i / 16);
          const [x, y] = zu(von[0] + (nach[0] - von[0]) * u, von[1] + (nach[1] - von[1]) * u);
          c.globalAlpha = 0.65; c.beginPath(); c.arc(x, y, 1.6, 0, 7); c.fill();
        }
      }
      c.globalAlpha = 1;
      c.strokeStyle = "rgba(66,205,191,.35)"; c.lineWidth = 1;
      c.beginPath();
      punkte.forEach(([pan, tilt], i) => { const [x, y] = zu(pan, tilt); if (i) c.lineTo(x, y); else c.moveTo(x, y); });
      if (!pendel) c.closePath();
      c.stroke();
      punkte.forEach(([pan, tilt], i) => {
        const [x, y] = zu(pan, tilt);
        c.fillStyle = i === schritt ? "#ffcf3a" : "#212429"; c.strokeStyle = i === schritt ? "#ffcf3a" : "#42cdbf"; c.lineWidth = 2;
        c.beginPath(); c.arc(x, y, 9, 0, 7); c.fill(); c.stroke();
        c.fillStyle = i === schritt ? "#111" : "#e4e6e9"; c.font = "bold 10px -apple-system, sans-serif"; c.textAlign = "center";
        c.fillText(String(i + 1), x, y + 3.5); c.textAlign = "left";
      });
      rahmen.punkte = punkte.map(([pan, tilt]) => zu(pan, tilt));
    }

    function geraeteZeichnen(c, b, h) {
      const liste = (vorschau?.geraete ?? []).filter((g) => g.kurve.some((p) => p && p[0] !== null));
      if (!liste.length) {
        c.fillStyle = "#5c636c"; c.font = "12px -apple-system, sans-serif";
        c.textAlign = "center";
        c.fillText(vorschau ? "Dieser Effekt bewegt nichts – siehe Zeitleiste unten." : "…", b / 2, h / 2);
        c.textAlign = "start";
        return;
      }
      // Jedes Gerät um seine eigene Mitte: So liegen die Wege übereinander und man sieht den Versatz (Phase).
      const mitte = new Map(liste.map((g) => {
        const p = g.kurve.filter((x) => x && x[0] !== null);
        return [g.id, [p.reduce((a, x) => a + x[0], 0) / p.length, p.reduce((a, x) => a + x[1], 0) / p.length]];
      }));
      const alle = liste.flatMap((g) => g.kurve.filter((p) => p && p[0] !== null).map((p) => [p[0] - mitte.get(g.id)[0], p[1] - mitte.get(g.id)[1]]));
      const minP = Math.min(...alle.map((p) => p[0])), maxP = Math.max(...alle.map((p) => p[0]));
      const minT = Math.min(...alle.map((p) => p[1])), maxT = Math.max(...alle.map((p) => p[1]));
      const breite = Math.max(10, maxP - minP) * 1.25, hoehe = Math.max(10, maxT - minT) * 1.25;
      const s = Math.min(b / breite, (h - 14) / hoehe);
      const mp = (minP + maxP) / 2, mt = (minT + maxT) / 2;
      let id = null;
      const zu = (pan, tilt) => [b / 2 + (pan - mitte.get(id)[0] - mp) * s, (h - 14) / 2 - (tilt - mitte.get(id)[1] - mt) * s];
      c.strokeStyle = "#24272c"; c.lineWidth = 1;
      c.beginPath(); c.moveTo(b / 2, 0); c.lineTo(b / 2, h - 14); c.moveTo(0, (h - 14) / 2); c.lineTo(b, (h - 14) / 2); c.stroke();
      c.fillStyle = "#5c636c"; c.font = "10px -apple-system, sans-serif";
      c.fillText(`Jedes Gerät um seine Mitte · Pan ±${Math.round((maxP - minP) / 2)}° · Tilt ±${Math.round((maxT - minT) / 2)}°`, 8, h - 4);
      const gewaehlt = new Set(ctx.pult?.auswahl ?? []);
      liste.forEach((g, i) => {
        id = g.id;
        const farbe = `hsl(${(i * 47) % 360} 70% 62%)`;
        c.strokeStyle = farbe; c.lineWidth = gewaehlt.has(g.id) ? 2 : 1.2; c.globalAlpha = 0.85;
        c.beginPath();
        g.kurve.forEach((p, k) => { if (!p || p[0] === null) return; const [x, y] = zu(p[0], p[1]); if (k) c.lineTo(x, y); else c.moveTo(x, y); });
        c.stroke();
        c.globalAlpha = 1;
        const start = g.kurve.find((p) => p && p[0] !== null);
        if (start) {
          const [x, y] = zu(start[0], start[1]);
          c.fillStyle = farbe; c.beginPath(); c.arc(x, y, 4, 0, 7); c.fill();
          c.fillStyle = "#e4e6e9"; c.fillText(String(ctx.geraet(g.id)?.nummer ?? i + 1), x + 6, y - 4);
        }
      });
    }

    function zeitZeigen() {
      const hier = $(".pe-zeit");
      const liste = vorschau?.geraete ?? [];
      if (!liste.length) { hier.innerHTML = ""; return; }
      const n = vorschau.punkte;
      hier.innerHTML = `<div class="pe-zeit-kopf leise"><span>Gerät</span><span>Phase</span><span>eine Runde →</span></div>` + liste.map((g) => {
        const stufen = g.kurve.map((p, k) => {
          if (!p) return `transparent ${(k / n) * 100}% ${((k + 1) / n) * 100}%`;
          const [r, gr, bl] = (p[3] ?? [1, 1, 1]).map((x) => Math.round(x * p[2] * 255));
          return `rgb(${r},${gr},${bl}) ${(k / n) * 100}% ${((k + 1) / n) * 100}%`;
        }).join(",");
        return `<div class="pe-zeit-zeile"><span>${t(String(ctx.geraet(g.id)?.nummer ?? ""))} ${t(g.name)}</span>
          <span class="zahl">${g.phase === null ? "–" : Math.round(g.phase) + "°"}</span>
          <i style="background:linear-gradient(90deg,${stufen})"></i></div>`;
      }).join("");
    }

    // --- Bedienung ---------------------------------------------------------------------------------

    function schritteJetzt() {
      const e = effekt();
      return e ? JSON.parse(JSON.stringify(aufgeloest(ctx, e).schritte ?? [])) : [];
    }

    leinwand.addEventListener("pointerdown", (ev) => {
      if (!rahmen?.punkte) return;
      const r = leinwand.getBoundingClientRect();
      const px = ev.clientX - r.left, py = ev.clientY - r.top;
      const i = rahmen.punkte.findIndex(([x, y]) => Math.hypot(x - px, y - py) < 13);
      if (i < 0) return;
      ev.preventDefault();
      schritt = i;
      entwurf = schritteJetzt();
      ziehen = { id: ev.pointerId };
      leinwand.setPointerCapture(ev.pointerId);
      zeichnen();
    });
    leinwand.addEventListener("pointermove", (ev) => {
      if (!ziehen || ev.pointerId !== ziehen.id || !rahmen) return;
      const r = leinwand.getBoundingClientRect();
      const [pan, tilt] = rahmen.aus(ev.clientX - r.left, ev.clientY - r.top);
      const fein = ev.shiftKey ? 0.5 : 1;
      entwurf[schritt].pan = Math.max(-270, Math.min(270, Math.round(pan / fein) * fein));
      entwurf[schritt].tilt = Math.max(-135, Math.min(135, Math.round(tilt / fein) * fein));
      zeichnen();
    });
    const los = (ev) => {
      if (!ziehen || ev.pointerId !== ziehen.id) return;
      ziehen = null;
      const neu = entwurf;
      entwurf = null;
      if (neu) aendern({ schritte: neu }, true);
    };
    leinwand.addEventListener("pointerup", los);
    leinwand.addEventListener("pointercancel", los);

    koerper.addEventListener("click", async (ev) => {
      const k = ev.target.closest("button, [data-pe-weg]");
      if (!k) return;
      const d = k.dataset;
      try {
        if (d.peWeg !== undefined) {
          ev.stopPropagation();
          await ctx.aktion("effekt_weg", { nummer: Number(d.peWeg) });
          if (nummer !== null && nummer >= Number(d.peWeg)) nummer = Math.max(0, nummer - 1);
          return zeigen(true);
        }
        if (d.peTab !== undefined) { nummer = Number(d.peTab); ctx.phaserNr = null; schritt = 0; vorschauFuer = ""; return zeigen(true); }
        if (d.peBild) { bildArt = d.peBild; return zeigen(true); }
        if (d.peAbrufen) return await ctx.aktion("pool", { art: "phaser", aktion: "abrufen", nr: Number(d.peAbrufen) });
        if (d.peStore !== undefined) return store();
        if (d.peStep !== undefined) {
          try { meldung((await ctx.befehl("Store Step")).antwort, "ok"); } catch { return; /* Meldung kam schon */ }
          const i = effekte().findIndex((x) => x.aufnahme);
          nummer = i >= 0 ? i : null; ctx.phaserNr = null; schritt = Number.MAX_SAFE_INTEGER;
          return zeigen(true);
        }
        const e = effekt();
        if (!e) return;
        const a = aufgeloest(ctx, e);
        if (d.pePhasen) return aendern({ phase: d.pePhasen.split(",").map(Number) }, true);
        if (d.peRichtung) return aendern({ richtung: d.peRichtung }, true);
        if (d.peUebergang) return aendern({ uebergang: d.peUebergang }, true);
        if (d.peWings || d.peBlocks) {
          const feld = d.peWings ? "wings" : "blocks";
          const m = { ...(a.matricks ?? {}) };
          m[feld] = Math.max(0, (m[feld] ?? 0) + Number(d.peWings ?? d.peBlocks));
          if (!m[feld]) delete m[feld];
          return aendern({ matricks: Object.keys(m).length ? m : null }, true);
        }
        if (d.peSchritt !== undefined) { schritt = Number(d.peSchritt); return zeigen(true); }
        if (d.peDazu !== undefined) {
          const neu = schritteJetzt();
          neu.splice(schritt + 1, 0, { ...neu[schritt] });
          schritt += 1;
          return aendern({ schritte: neu }, true);
        }
        if (d.peWegSchritt !== undefined) {
          const neu = schritteJetzt();
          neu.splice(schritt, 1);
          schritt = Math.max(0, schritt - 1);
          return aendern({ schritte: neu }, true);
        }
        if (d.peUmwandeln !== undefined) return umwandeln();
      } catch { /* Meldung kam schon */ }
    });

    koerper.addEventListener("input", (ev) => {
      const el = ev.target, d = el.dataset;
      if (d.peGroesse !== undefined) { el.nextElementSibling.textContent = `${el.value} %`; aendern({ groesse: Number(el.value) / 100 }); }
      if (d.peBreite !== undefined) { el.nextElementSibling.textContent = `${el.value} %`; aendern({ breite: Math.max(0.02, Number(el.value) / 100) }); }
    });
    koerper.addEventListener("change", async (ev) => {
      const el = ev.target, d = el.dataset;
      if (el.matches(".pe-neu")) {
        const wahl = STARTER[el.value];
        el.value = "";
        if (!wahl) return;
        if (!ctx.pult?.auswahl?.length) return meldung("Zuerst Geräte oder eine Gruppe wählen.");
        try {
          await ctx.aktion("effekt", { effekt: JSON.parse(JSON.stringify(wahl.effekt)) });
          nummer = effekte().length - 1; schritt = 0; bildArt = null; ctx.phaserNr = null;
          zeigen(true);
        } catch { /* Meldung kam schon */ }
        return;
      }
      if (d.peBeats !== undefined) return aendern({ beats: Number(el.value) }, true);
      if (d.peTempo !== undefined) {
        if (el.value === "bpm") return aendern({ speed: null, tempo: 120 }, true);
        const nr = Number(el.value.slice(2));
        return aendern(nr === 1 ? { speed: null, tempo: "musik" } : { speed: nr, tempo: null }, true);
      }
      if (d.peBpm !== undefined) return aendern({ tempo: Math.max(10, Math.min(300, Number(el.value))) }, true);
      if (d.pePhase !== undefined) {
        const felder = [...koerper.querySelectorAll("[data-pe-phase]")].map((x) => x.value);
        if (felder.every((x) => x === "")) return aendern({ phase: null }, true);
        return aendern({ phase: felder.map((x) => Number(x) || 0) }, true);
      }
      if (d.peAttr !== undefined) {
        const neu = schritteJetzt();
        const s = neu[schritt] ?? (neu[schritt] = {});
        const standard = { helligkeit: 1, farbe: "weiss", pan: 0, zoom: 0.5, position: ctx.info?.positionen?.[0], gobo: "Offen" }[el.value];
        if (el.value === "pan") { s.pan = 0; s.tilt = 0; } else s[el.value] = standard;
        for (const andere of neu) if (!(el.value in andere)) Object.assign(andere, el.value === "pan" ? { pan: andere.pan ?? 0, tilt: andere.tilt ?? 0 } : { [el.value]: standard });
        return aendern({ schritte: neu }, true);
      }
      if (d.peFeld) {
        const neu = schritteJetzt();
        const s = neu[schritt];
        if (!s) return;
        const feld = d.peFeld;
        if (feld === "uebergang") { if (el.value) s.uebergang = el.value; else delete s.uebergang; }
        else if (feld === "farbe" || feld === "position" || feld === "gobo") s[feld] = el.value;
        else if (feld === "helligkeit" || feld === "zoom") s[feld] = Math.max(0, Math.min(1, Number(el.value) / 100));
        else s[feld] = Number(el.value) || 0;
        return aendern({ schritte: neu }, true);
      }
    });
    koerper.addEventListener("keydown", (ev) => { if (ev.key === "Enter") ev.target.blur?.(); ev.stopPropagation(); });

    // Form in Schritte: 8 Punkte vom Weg des ersten Geräts, relativ zu seiner Mitte
    async function umwandeln() {
      if (!vorschau?.geraete?.length) return meldung("Einen Moment, der Weg wird noch gerechnet.");
      const kurve = vorschau.geraete[0].kurve.filter((p) => p && p[0] !== null);
      if (kurve.length < 8) return meldung("Diese Form bewegt die Geräte nicht.");
      const mp = kurve.reduce((s, p) => s + p[0], 0) / kurve.length, mt = kurve.reduce((s, p) => s + p[1], 0) / kurve.length;
      const schritte = Array.from({ length: 8 }, (_, i) => {
        const p = kurve[Math.floor((i * kurve.length) / 8)];
        return { pan: Math.round((p[0] - mp) * 2) / 2, tilt: Math.round((p[1] - mt) * 2) / 2 };
      });
      const e = effekt();
      const phase = e.phase ?? [0, 360];
      try {
        await ctx.aktion("effekt", { effekt: { schritte, uebergang: "weich", phase, beats: e.beats ?? 4, ...(e.speed ? { speed: e.speed } : {}),
          ziel: e.ziel, ...(e.matricks ? { matricks: e.matricks } : {}) } });
        nummer = effekte().length - 1; schritt = 0; bildArt = "form";
        meldung("Die Form ist jetzt ein Phaser mit 8 Schritten. Punkte im Bild ziehen.", "ok");
        zeigen(true);
      } catch { /* Meldung kam schon */ }
    }

    async function store() {
      if (nummer === null) return meldung("Im Programmer läuft kein Effekt.");
      const liste = ctx.pools?.pools?.phaser ?? [];
      const e = effekt();
      const nr = ctx.phaserNr ?? (e.phaser !== undefined ? Number(e.phaser) : Math.max(0, ...liste.map((x) => x.nr)) + 1);
      const alt = liste.find((x) => x.nr === nr);
      const name = prompt(`Store Phaser ${nr} – Name:`, alt?.name ?? effektName(ctx, e));
      if (name === null) return;
      try {
        await ctx.aktion("pool", { art: "phaser", aktion: "speichern", nr, name: name.trim() || undefined, effekt: nummer });
        meldung(`Phaser ${nr} gespeichert.`, "ok");
      } catch { /* Meldung kam schon */ }
    }

    zeigen(true);
    return {
      aktualisieren: (art) => {
        if (art === "phaser") { vorschauFuer = ""; return zeigen(true); }
        if (art === "pult" || art === "pools" || art === "live") zeigen();
      },
      groesse: () => zeichnen(),
      abbauen: () => clearTimeout(uhr),
    };
  },
};
