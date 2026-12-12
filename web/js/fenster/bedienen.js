// Fenster zum Bedienen: Executor (Fader), Speed-Master, MAtricks, Musik/Takt und Befehlsverlauf.
import { t, meldung } from "../api.js";
import { executorLeiste } from "../executoren.js";
import { zeichner } from "./kontext.js";

// --- Executor ---------------------------------------------------------------------------------------------

export const executorFenster = {
  kategorie: "Bedienen", titel: (e) => (e.seite && e.seite !== "folgen" ? `Executor · Seite ${e.seite}` : "Executor"),
  hilfe: "Fader mit Go, Flash, Aus – Seiten, Automatik, Grand Master", standard: { w: 24, h: 3 },
  einstellungen: [{
    name: "seite", titel: "Seite", standard: "folgen",
    werte: (ctx) => ({ folgen: "Die gewählte Seite", ...Object.fromEntries(Array.from({ length: ctx.pult?.seiten ?? 4 },
      (_, i) => [String(i + 1), `Immer Seite ${i + 1}`])) }),
  }],
  baue(koerper, ctx, einst) {
    const fest = einst.seite && einst.seite !== "folgen" ? Number(einst.seite) : null;
    const leiste = executorLeiste(koerper, { zielWahl: (nummer) => ctx.faderZiel(nummer), seiteFest: fest });
    leiste.zeigen(ctx.pult);
    return {
      aktualisieren: (art) => { if (art === "live" || art === "pult") leiste.zeigen(ctx.pult); },
      abbauen: () => leiste.abbauen(),
    };
  },
};

// --- Speed-Master ----------------------------------------------------------------------------------------

const QUELLEN = { musik: "Musik", fest: "Fest" };

export const speedFenster = {
  kategorie: "Bedienen", titel: () => "Speed Master", hilfe: "5 Tempi für Phaser: Learn (Tap), ½×, 2×, Stop, Musik oder feste BPM",
  standard: { w: 10, h: 3 },
  baue(koerper, ctx) {
    const malen = zeichner(koerper);
    function zeigen() {
      const liste = ctx.pult?.speed;
      if (!liste) return;
      if (koerper.contains(document.activeElement) && document.activeElement.matches("input")) return;
      const fader = new Map((ctx.pult.executoren ?? []).filter((e) => e.art === "tempo").map((e) => [e.speed ?? 1, e.nummer]));
      const quelle = ctx.modus === "assign" && ctx.modusQuelle?.art === "tempo" ? ctx.modusQuelle.speed : null;
      malen(`<div class="speed-reihe">${liste.map((s) => `
        <div class="speed ${s.stopp ? "steht" : ""} ${quelle === s.nr ? "quelle" : ""}" data-speed="${s.nr}">
          <div class="speed-kopf" data-speed-kopf="${s.nr}" title="Assign: diesen Speed-Master auf einen Fader legen">
            <span class="nr">${s.nr}</span><span class="speed-name">${t(s.name)}</span>${fader.has(s.nr) ? `<small>Exec ${fader.get(s.nr)}</small>` : ""}</div>
          <div class="speed-bpm"><b>${s.stopp ? "Stop" : Math.round(s.tempo)}</b><small>BPM</small></div>
          <div class="speed-schlag">${[1, 2, 3, 4].map((n) => `<i class="${!s.stopp && n === s.schlag ? "an" : ""}"></i>`).join("")}</div>
          <div class="speed-zeile">
            <select data-speed-quelle="${s.nr}" title="Musik: folgt dem Takt aus dem Ton. Fest: eigene BPM (Learn/Tap oder eintippen)">${Object.entries(QUELLEN)
              .map(([k, v]) => `<option value="${k}" ${s.quelle === k ? "selected" : ""}>${v}</option>`).join("")}</select>
            ${s.quelle === "fest" ? `<input type="number" min="10" max="300" step="1" data-speed-bpm="${s.nr}" value="${Math.round(s.bpm)}" title="Feste BPM">` : ""}
          </div>
          <div class="speed-tasten">
            <button data-speed-tap="${s.nr}" title="Learn: im Takt tippen">Learn</button>
            <button data-speed-halb="${s.nr}" title="halb so schnell">½×</button>
            <button data-speed-doppelt="${s.nr}" title="doppelt so schnell">2×</button>
            <button data-speed-stopp="${s.nr}" class="${s.stopp ? "an" : ""}" title="Anhalten (die Phaser bleiben stehen)">Stop</button>
          </div>
          <div class="speed-faktor leise">${s.faktor !== 1 ? `${s.faktor < 1 ? "1/" + Math.round(1 / s.faktor) : Math.round(s.faktor)}×` : ""}${s.wirkt !== s.faktor && !s.stopp ? ` · Fader ${s.wirkt}×` : ""}</div>
        </div>`).join("")}</div>`);
    }
    koerper.addEventListener("pointerdown", (e) => {
      const k = e.target.closest("[data-speed-tap]");
      if (!k) return;
      e.preventDefault();                       // Tippen soll sofort zählen (nicht erst beim Loslassen)
      ctx.aktion("speed", { nr: Number(k.dataset.speedTap), tap: true }).catch(() => {});
    });
    koerper.addEventListener("click", (e) => {
      const k = e.target.closest("button, [data-speed-kopf]");
      if (!k) return;
      const d = k.dataset;
      if (d.speedKopf) {
        if (ctx.modus === "assign") { ctx.modusQuelle = { art: "tempo", speed: Number(d.speedKopf) }; return ctx.melden("modus"); }
        if (ctx.modus === "label") {
          ctx.modusSetzen(null);
          const name = prompt("Name des Speed-Masters:", ctx.pult.speed.find((s) => s.nr === Number(d.speedKopf))?.name ?? "");
          if (name !== null) ctx.aktion("speed", { nr: Number(d.speedKopf), name: name.trim() }).catch(() => {});
          return;
        }
        if (ctx.modus) { ctx.modusSetzen(null); return meldung("Assign oder Label gehen auf einen Speed-Master."); }
        return;
      }
      const nr = Number(d.speedHalb ?? d.speedDoppelt ?? d.speedStopp ?? 0);
      if (!nr) return;
      const s = ctx.pult.speed.find((x) => x.nr === nr);
      const daten = d.speedHalb ? { halb: true } : d.speedDoppelt ? { doppelt: true } : { stopp: !s?.stopp };
      ctx.aktion("speed", { nr, ...daten }).catch(() => {});
    });
    koerper.addEventListener("change", (e) => {
      const d = e.target.dataset;
      if (d.speedQuelle) ctx.aktion("speed", { nr: Number(d.speedQuelle), quelle: e.target.value }).catch(() => {});
      if (d.speedBpm) ctx.aktion("speed", { nr: Number(d.speedBpm), bpm: Number(e.target.value) }).catch(() => {});
    });
    koerper.addEventListener("keydown", (e) => { if (e.key === "Enter") e.target.blur(); e.stopPropagation(); });
    zeigen();
    return { aktualisieren: (art) => { if (art === "live" || art === "pult" || art === "modus") zeigen(); } };
  },
};

// --- MAtricks ---------------------------------------------------------------------------------------------

const MX_FELDER = [
  ["interleave", "Interleave", "Jedes n-te Gerät – Spalten. Mit „Teil“ nur eine Spalte."],
  ["teil", "Teil", "Welche Spalte bei Interleave (0 = alle)"],
  ["blocks", "Blocks", "So viele Geräte nebeneinander bekommen denselben Wert"],
  ["groups", "Groups", "Wiederholt den Verlauf alle n Geräte"],
  ["wings", "Wings", "Spiegelt den Verlauf: 2 = von außen nach innen"],
  ["shuffle", "Shuffle", "Mischt die Reihenfolge (eine Zahl = eine Mischung)"],
];

export const matricksFenster = {
  kategorie: "Bedienen", titel: () => "MAtricks", hilfe: "Interleave, Blocks, Groups, Wings, Shuffle – wirkt auf Phaser und Fächer",
  standard: { w: 8, h: 4 },
  baue(koerper, ctx) {
    const malen = zeichner(koerper);
    function zeigen() {
      const m = ctx.pult?.matricks;
      if (!m) return;
      if (koerper.contains(document.activeElement) && document.activeElement.matches("input")) return;
      const anzahl = ctx.pult.auswahl.length;
      malen(`<div class="mx-kopf"><b>${t(ctx.pult.matricks_kurz || "keine")}</b>
          <span class="leise">${anzahl ? `${anzahl} ${anzahl === 1 ? "Gerät" : "Geräte"} gewählt` : "keine Auswahl"}</span>
          <span class="mx-knoepfe"><button class="klein" data-mx-weiter="-1" title="Prev: vorige Spalte">◀ Prev</button>
          <button class="klein" data-mx-weiter="1" title="Next: nächste Spalte (Interleave)">Next ▶</button>
          <button class="klein" data-mx-leeren title="Alles zurück">Reset</button>
          <button class="klein" data-mx-store title="In den MAtricks-Pool speichern">Store</button></span></div>
        <div class="mx-raster">${MX_FELDER.map(([feld, name, hilfe]) => `
          <label class="mx-feld" title="${t(hilfe)}">${name}
            <span class="mx-stepper"><button class="klein" data-mx-minus="${feld}">−</button>
            <input type="number" min="0" max="${feld === "shuffle" ? 9999 : 64}" step="1" data-mx-feld="${feld}" value="${m[feld] ?? 0}">
            <button class="klein" data-mx-plus="${feld}">+</button></span></label>`).join("")}</div>
        <div class="mx-bild">${mxBild(anzahl, m)}</div>`);
    }
    async function setzen(feld, wert) {
      const werte = { ...ctx.pult.matricks, [feld]: Math.max(0, Math.round(wert)) || null };
      if (feld === "interleave" && !werte.interleave) werte.teil = null;
      for (const k of Object.keys(werte)) if (werte[k] === null) delete werte[k];
      try { await ctx.aktion("matricks", { werte }); } catch { zeigen(); }
    }
    koerper.addEventListener("click", async (e) => {
      const k = e.target.closest("button");
      if (!k) return;
      const d = k.dataset;
      try {
        if (d.mxWeiter) return await ctx.aktion("matricks", { weiter: Number(d.mxWeiter) });
        if (d.mxLeeren !== undefined) return await ctx.aktion("matricks", { leeren: true });
        if (d.mxStore !== undefined) {
          const frei = ctx.pools?.pools?.matricks ?? [];
          const nr = Math.max(0, ...frei.map((x) => x.nr)) + 1;
          await ctx.aktion("pool", { art: "matricks", aktion: "speichern", nr });
          return meldung(`MAtricks ${nr} gespeichert.`, "ok");
        }
        if (d.mxPlus || d.mxMinus) {
          const feld = d.mxPlus ?? d.mxMinus;
          return setzen(feld, (ctx.pult.matricks[feld] ?? 0) + (d.mxPlus ? 1 : -1));
        }
      } catch { /* Meldung kam schon */ }
    });
    koerper.addEventListener("change", (e) => {
      if (e.target.dataset.mxFeld) setzen(e.target.dataset.mxFeld, Number(e.target.value));
    });
    koerper.addEventListener("keydown", (e) => { if (e.key === "Enter") e.target.blur(); e.stopPropagation(); });
    zeigen();
    return { aktualisieren: (art) => { if (art === "pult" || art === "live") zeigen(); } };
  },
};

// Kleines Bild: welches Gerät in welcher Spalte/Block/Gruppe – und die Phase (Helligkeit) danach
function mxBild(anzahl, m) {
  if (!anzahl) return "";
  const n = Math.min(anzahl, 32);
  const stellen = mxStellen(n, m);
  return stellen.map((s, i) => s === null ? `<i class="aus" title="Gerät ${i + 1}: nicht dabei"></i>`
    : `<i style="--s:${s.toFixed(2)}" title="Gerät ${i + 1}: Phase ${Math.round(s * 100)} %"></i>`).join("");
}

// Dieselbe Rechnung wie lichtsteuerung/matricks.py stellen() – nur für das Bild (Shuffle mischt dort zufällig
// mit fester Zahl; das Bild zeigt die Reihenfolge ungemischt).
function mxStellen(anzahl, m) {
  const zahl = (f) => Math.max(0, Math.floor(Number(m[f]) || 0));
  const folge = Array.from({ length: anzahl }, (_, i) => i);
  const interleave = zahl("interleave"), teil = zahl("teil");
  let dran = folge, index = new Map(folge.map((g) => [g, g])), laenge = anzahl;
  if (interleave > 1) {
    dran = folge.filter((g) => !teil || g % interleave === teil - 1);
    index = new Map(dran.map((g) => [g, Math.floor(g / interleave)]));
    laenge = Math.ceil(anzahl / interleave);
  }
  const blocks = Math.max(1, zahl("blocks"));
  const einheiten = Math.ceil(laenge / blocks);
  const groups = zahl("groups");
  const breite = groups > 1 ? Math.min(einheiten, groups) : einheiten;
  const wings = zahl("wings");
  const ergebnis = new Array(anzahl).fill(null);
  for (const g of dran) {
    let einheit = Math.floor(index.get(g) / blocks);
    if (groups > 1) einheit %= groups;
    ergebnis[g] = imFluegel(einheit, breite, wings);
  }
  return ergebnis;
}

function imFluegel(einheit, breite, wings) {
  if (wings > 1 && breite > 1) {
    const fb = Math.max(1, Math.ceil(breite / wings));
    const fluegel = Math.floor(einheit / fb), innen = einheit % fb;
    const letzter = Math.min(fb, breite - fluegel * fb);
    const x = letzter > 1 ? innen / (letzter - 1) : 0;
    return fluegel % 2 ? 1 - x : x;
  }
  return breite > 1 ? einheit / (breite - 1) : 0;
}

// --- Musik / Takt -----------------------------------------------------------------------------------------

export const taktFenster = {
  kategorie: "Bedienen", titel: () => "Musik / Takt", hilfe: "Tempo, Schlag 1–4 und was die Musik-Erkennung hört",
  standard: { w: 6, h: 3 },
  baue(koerper, ctx) {
    const malen = zeichner(koerper);
    function zeigen() {
      const live = ctx.live;
      if (!live) return malen(`<p class="leise">Keine Verbindung.</p>`);
      const takt = live.takt ?? {};
      const hinweis = takt.hinweis;
      malen(`<div class="takt">
        <div class="takt-bpm"><b>${takt.musik ? Math.round(takt.bpm) : "–"}</b><small>BPM ${takt.musik ? "" : "· keine Musik"}</small></div>
        <div class="takt-schlag">${[1, 2, 3, 4].map((n) => `<i class="${n === takt.schlag ? "an" : ""} ${n === 1 ? "eins" : ""}">${n}</i>`).join("")}</div>
        <div class="takt-hinweis ${hinweis ? hinweis.farbe : ""}">${hinweis ? t(hinweis.text) : `<span class="leise">${t(live.engine ?? "")}</span>`}</div>
        <div class="leise takt-quelle">${live.audio?.quelle ? `Ton: ${t(live.audio.quelle)}` : "Kein Ton"}${live.midi?.clock ? " · MIDI-Clock" : ""}</div>
      </div>`);
    }
    zeigen();
    return { aktualisieren: (art) => { if (art === "live") zeigen(); } };
  },
};

// --- Befehlsverlauf -------------------------------------------------------------------------------------

export const verlaufFenster = {
  kategorie: "Bedienen", titel: () => "Command Line History", hilfe: "Was in der Befehlszeile eingegeben wurde und die Antworten",
  standard: { w: 8, h: 3 },
  baue(koerper, ctx) {
    const malen = zeichner(koerper);
    function zeigen() {
      const liste = ctx.verlauf.slice(-60);
      const neu = malen(liste.length ? `<ol class="verlauf">${liste.map((e, i) => `
        <li class="${e.fehler ? "fehler" : ""}" data-verlauf="${liste.length - 1 - i}"><code>${t(e.text)}</code>
          <span>${t(e.antwort)}</span></li>`).join("")}</ol>`
        : `<p class="leise">Noch nichts eingegeben. Unten in die Befehlszeile tippen, zum Beispiel <code>Group 1 At 50</code>.</p>`);
      if (neu) koerper.scrollTop = koerper.scrollHeight;
    }
    koerper.addEventListener("click", (e) => {
      const zeile = e.target.closest("[data-verlauf]");
      if (!zeile) return;
      const eintrag = ctx.verlauf[ctx.verlauf.length - 1 - Number(zeile.dataset.verlauf)];
      if (eintrag) ctx.befehlszeileSetzen?.(eintrag.text);
    });
    zeigen();
    return { aktualisieren: (art) => { if (art === "verlauf") zeigen(); } };
  },
};

// Oops-Liste: die letzten Schritte, die Oops zurücknehmen kann (oben der neueste). „↶ bis hier“ nimmt alle bis dahin zurück.
export const oopsFenster = {
  kategorie: "Bedienen", titel: () => "Oops-Liste", hilfe: "Die letzten Schritte – bis zu einem bestimmten Schritt zurück",
  standard: { w: 5, h: 3 },
  baue(koerper, ctx) {
    const malen = zeichner(koerper);
    function zeigen() {
      const liste = ctx.pult?.oops_liste ?? [];
      malen(liste.length ? `<ol class="oops-liste">${liste.map((text, i) => `<li><span>${t(text)}</span>
          <button class="klein" data-oops="${i + 1}" title="${i ? `Diesen und die ${i} neueren Schritte zurücknehmen` : "Nur den neuesten Schritt zurücknehmen"}">↶${i ? " bis hier" : ""}</button></li>`).join("")}</ol>`
        : `<p class="leise">Noch nichts, was Oops zurücknehmen könnte.</p>`);
    }
    koerper.addEventListener("click", async (e) => {
      const knopf = e.target.closest("[data-oops]");
      if (!knopf) return;
      const schritte = Number(knopf.dataset.oops);
      if (schritte > 1 && !confirm(`${schritte} Schritte zurücknehmen?`)) return;
      try {
        const antwort = await ctx.aktion("oops", { schritte });
        meldung(antwort.text, "ok");
        await Promise.all([ctx.sequenzenLaden(), ctx.poolsLaden()]);
        ctx.sheetStand = (ctx.sheetStand ?? 0) + 1;
        ctx.melden("sheet");
      } catch { /* Meldung kam schon */ }
    });
    zeigen();
    return { aktualisieren: (art) => { if (art === "pult" || art === "live") zeigen(); } };
  },
};
