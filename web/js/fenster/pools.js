// Pool-Fenster: Gruppen, Geräte, Presets, Sequenzen, Phaser, MAtricks und Views.
// Antippen ruft auf. Wartet eine Pult-Taste (Store, Delete, Label, Copy, Move, Assign, Edit), geht sie auf die Kachel.
import { api, senden, t, meldung } from "../api.js";
import { kachel, kachelEinstellung, kachelKlasse } from "./kachel.js";
import { zeichner, rgb } from "./kontext.js";

const FARBEN = {
  rot: "#ff0000", gruen: "#00ff00", blau: "#0000ff", weiss: "#ffffff", warmweiss: "#ffd9a0", gold: "#ffb030",
  orange: "#ff8000", gelb: "#ffff00", pink: "#ff00a0", lila: "#8000ff", cyan: "#00ffff", hellblau: "#80c0ff",
};
const FARB_NAMEN = { gruen: "Grün", weiss: "Weiß", warmweiss: "Warmweiß", hellblau: "Hellblau" };
export const farbName = (f) => FARB_NAMEN[f] ?? (f.charAt(0).toUpperCase() + f.slice(1));
export const FEATURE_NAMEN = { dimmer: "Dimmer", position: "Position", gobo: "Gobo", farbe: "Color", strahl: "Beam", alle: "All" };
export const FEATURE_NR = { dimmer: 1, position: 2, gobo: 3, farbe: 4, strahl: 5, alle: 0 };
const FEATURE_FARBE = { dimmer: "var(--d-dimmer)", position: "var(--d-position)", gobo: "var(--d-gobo)", farbe: "var(--d-farbe)",
  strahl: "var(--d-strahl)", bewegung: "var(--d-position)", helligkeit: "var(--d-dimmer)" };
const FORM_FEATURE = { Bewegung: "bewegung", Helligkeit: "helligkeit", Farbe: "farbe", Strahl: "strahl" };

function name(frage, vorschlag = "") {
  const text = prompt(frage, vorschlag);
  return text?.trim() || null;
}

// Copy/Move/Store/Delete/Label/Edit auf einen Pool-Platz (Phaser, MAtricks, View …). true: Klick verbraucht.
export async function poolModus(ctx, art, nr, eintrag, { abrufen }) {
  const modus = ctx.modus;
  if (!modus) {
    if (!eintrag) return false;
    await abrufen();
    return true;
  }
  if (modus === "copy" || modus === "move") {
    if (!ctx.modusQuelle) {
      if (!eintrag) { meldung("Erst einen belegten Platz antippen, dann den freien Platz."); return true; }
      ctx.modusQuelle = { art, nr };
      ctx.melden("modus");
      return true;
    }
    const quelle = ctx.modusQuelle;
    ctx.modusSetzen(null);
    if (quelle.art !== art) { meldung("Kopieren geht nur im selben Pool."); return true; }
    await ctx.aktion("pool", { art, aktion: modus === "copy" ? "kopieren" : "verschieben", nr: quelle.nr, nach: nr });
    return true;
  }
  ctx.modusSetzen(null);
  if (modus === "store" || modus === "update") {
    await ctx.poolSpeichern(art, nr, eintrag);
  } else if (modus === "delete") {
    if (eintrag) await ctx.aktion("pool", { art, aktion: "loeschen", nr });
  } else if (modus === "label") {
    if (!eintrag) { meldung("Der Platz ist leer."); return true; }
    const neu = name(`Name für ${eintrag.name}:`, eintrag.name);
    if (neu) await ctx.aktion("pool", { art, aktion: "benennen", nr, name: neu });
  } else if (modus === "edit") {
    if (art === "phaser") { ctx.phaserNr = eintrag ? nr : null; ctx.melden("phaser"); }
    else if (art === "macro") {
      ctx.makroNr = nr;
      ctx.melden("makro");
      if (!document.querySelector(".fx-makro")) meldung("Macro bearbeiten: Fenster „Macro Editor“ öffnen (+ Fenster).");
    } else if (art === "timecode") {
      ctx.timecodeNr = nr;
      ctx.melden("timecode");
      if (!document.querySelector(".fx-timecode")) meldung("Timecode bearbeiten: Fenster „Timecode“ öffnen (+ Fenster).");
    } else meldung("Edit geht hier auf Phaser, Macros, Timecodes und Fader.");
  } else if (modus === "assign") {
    meldung("Assign: erst eine Sequenz, Gruppe oder einen Speed-Master antippen, dann den Fader.");
  }
  return true;
}

// Leere Plätze hinter dem letzten belegten (zum Hineinspeichern), mindestens bis `mindestens`
function plaetze(eintraege, mindestens = 8) {
  const groesste = Math.max(0, ...eintraege.map((e) => e.nr));
  const bis = Math.max(mindestens, groesste + 4);
  const nachNr = new Map(eintraege.map((e) => [e.nr, e]));
  return Array.from({ length: bis }, (_, i) => [i + 1, nachNr.get(i + 1) ?? null]);
}

// --- Gruppen ------------------------------------------------------------------------------------------

export const gruppenPool = {
  kategorie: "Pools", titel: () => "Group Pool", hilfe: "Gruppen wählen (⇧ = dazu), Store = neue Gruppe",
  standard: { w: 6, h: 3 }, einstellungen: [kachelEinstellung],
  baue(koerper, ctx, einst) {
    const malen = zeichner(koerper);
    function zeigen() {
      const info = ctx.info, pult = ctx.pult;
      if (!info || !pult) return;
      const auswahl = new Set(pult.auswahl);
      malen(`<div class="${kachelKlasse(einst)}">${info.gruppen.map((g, i) => {
        const ids = info.geraete.filter((x) => x.gruppen.includes(g)).map((x) => x.id);
        const an = ids.length && ids.every((id) => auswahl.has(id));
        const quelle = ctx.modus === "assign" && ctx.modusQuelle?.gruppe === g;
        return kachel({ nr: i + 1, text: g, daten: { gruppe: g }, klasse: `${an ? "gewaehlt" : ""} ${quelle ? "quelle" : ""}`,
          unten: `${ids.length} Geräte${(info.eigene_gruppen ?? []).includes(g) ? " · eigen" : ""}` });
      }).join("")}${kachel({ text: "Alle", daten: { alle: 1 }, klasse: info.geraete.length && info.geraete.every((g) => auswahl.has(g.id)) ? "gewaehlt" : "" })}
      ${kachel({ text: "+ Gruppe", daten: { neu: 1 }, klasse: "leer", unten: "Auswahl speichern" })}</div>`);
    }
    koerper.addEventListener("click", async (e) => {
      const k = e.target.closest("button");
      if (!k) return;
      const d = k.dataset;
      try {
        if (d.neu || (ctx.modus === "store" && d.gruppe)) {
          ctx.modusSetzen(null);
          if (!ctx.pult.auswahl.length) return meldung("Erst Geräte auswählen, dann als Gruppe speichern.");
          const neu = name("Name der Gruppe, zum Beispiel „Front links“:");
          if (!neu) return;
          Object.assign(ctx.info, await senden("/gruppen", { name: neu }));
          await ctx.infoLaden();
          return;
        }
        if (d.alle) {
          const alle = ctx.info.geraete.every((g) => ctx.pult.auswahl.includes(g.id));
          return ctx.waehlen({ geraete: alle ? [] : ctx.info.geraete.map((g) => g.id), art: "setzen" });
        }
        if (!d.gruppe) return;
        if (ctx.modus === "assign") { ctx.modusQuelle = { gruppe: d.gruppe }; ctx.melden("modus"); return; }
        if (ctx.modus === "delete") {
          ctx.modusSetzen(null);
          if (!(ctx.info.eigene_gruppen ?? []).includes(d.gruppe)) return meldung("Gruppen aus dem Patch ändert man im Patch.");
          if (!confirm(`Eigene Gruppe „${d.gruppe}“ löschen? Die Geräte bleiben im Patch.`)) return;
          await api(`/gruppen/${encodeURIComponent(d.gruppe)}`, { method: "DELETE" });
          return ctx.infoLaden();
        }
        if (ctx.modus) { ctx.modusSetzen(null); return meldung("Das geht bei Gruppen nicht."); }
        return ctx.waehlen({ gruppe: d.gruppe, art: e.shiftKey ? "umschalten" : "setzen" });
      } catch { /* Meldung kam schon */ }
    });
    zeigen();
    return { aktualisieren: (art) => { if (art !== "verlauf") zeigen(); } };
  },
};

// --- Geräte -------------------------------------------------------------------------------------------

export const geraetePool = {
  kategorie: "Pools", titel: () => "Fixtures", hilfe: "Jedes Gerät als Kachel mit Live-Farbe",
  standard: { w: 6, h: 3 }, einstellungen: [kachelEinstellung],
  baue(koerper, ctx, einst) {
    const malen = zeichner(koerper);
    function zeigen() {
      const info = ctx.info, pult = ctx.pult;
      if (!info || !pult) return;
      const reihe = new Map(pult.auswahl.map((id, i) => [id, i + 1]));
      malen(`<div class="${kachelKlasse(einst)}">${info.geraete.map((g) => kachel({
        nr: g.nummer, text: g.name, daten: { geraet: g.id },
        klasse: `${reihe.has(g.id) ? "gewaehlt" : ""} ${pult.programmer.werte[g.id] ? "prog" : ""}`,
        unten: reihe.has(g.id) ? `#${reihe.get(g.id)}` : "", farbe: "transparent",
      })).join("")}</div>`);
    }
    function licht() {
      for (const w of ctx.live?.geraete ?? []) {
        const k = koerper.querySelector(`[data-geraet="${CSS.escape(w.id)}"] .kachel-farbe`);
        if (k) k.style.background = rgb(w.farbe, Math.max(0.12, w.hell));
      }
    }
    koerper.addEventListener("click", (e) => {
      const k = e.target.closest("[data-geraet]");
      if (!k) return;
      if (ctx.modus) { ctx.modusSetzen(null); return meldung("Das geht bei Geräten nicht. Erst Clear oder Esc."); }
      ctx.waehlen({ geraete: [k.dataset.geraet], art: "umschalten" }).catch(() => {});
    });
    zeigen();
    return { aktualisieren: (art) => { if (art === "live") licht(); else zeigen(); licht(); } };
  },
};

// --- Presets (je Feature und All) ---------------------------------------------------------------------

const DIMMER = [[0, "Aus"], [25, "25 %"], [50, "50 %"], [75, "75 %"], [100, "Voll"]];

export const presetPool = {
  kategorie: "Pools", titel: (e) => `Preset ${FEATURE_NR[e.feature ?? "farbe"] || ""} ${FEATURE_NAMEN[e.feature ?? "farbe"]}`.replace("  ", " "),
  hilfe: "Dimmer, Position, Gobo, Color, Beam – fertige und eigene Presets", standard: { w: 6, h: 3 },
  standardEinst: { feature: "farbe" },
  einstellungen: [{ name: "feature", titel: "Feature", standard: "farbe", werte: () => FEATURE_NAMEN }, kachelEinstellung],
  baue(koerper, ctx, einst) {
    const feature = einst.feature ?? "farbe";
    const malen = zeichner(koerper);
    function eingebaut() {
      const info = ctx.info;
      const geraete = ctx.gewaehlt();
      const prog = geraete[0] ? ctx.pult.programmer.werte[geraete[0].id] ?? {} : {};
      const liste = [];
      if (feature === "dimmer" || feature === "alle") {
        for (const [w, text] of DIMMER) liste.push({ text, daten: { werte: JSON.stringify({ helligkeit: w / 100 }) },
          an: prog.helligkeit === w / 100, feature: "dimmer" });
      }
      if (feature === "position" || feature === "alle") {
        for (const p of info.positionen) liste.push({ text: p, daten: { werte: JSON.stringify({ position: p }) }, an: prog.position === p, feature: "position" });
      }
      if (feature === "gobo" || feature === "alle") {
        const gobos = [...new Set((geraete.length ? geraete : info.geraete).flatMap((x) => x.gobos))]
          .sort((a, b) => (a === "Offen" ? -1 : b === "Offen" ? 1 : a.localeCompare(b, "de", { numeric: true })));
        for (const g of gobos) liste.push({ text: g, daten: { werte: JSON.stringify({ gobo: g }) }, an: prog.gobo === g, feature: "gobo" });
      }
      if (feature === "farbe" || feature === "alle") {
        for (const f of info.farben) liste.push({ text: farbName(f), daten: { werte: JSON.stringify({ farbe: f }) }, an: prog.farbe === f,
          stil: `--kachel-hinten:${FARBEN[f] ?? "#888"}`, klasse: "farbkachel", feature: "farbe" });
      }
      if (feature === "strahl" || feature === "alle") {
        const strahl = new Set((geraete.length ? geraete : info.geraete).flatMap((x) => x.strahl ?? []));
        for (const hz of [0, 1, 2, 3]) liste.push({ text: hz ? `Strobo ${hz}/s` : "Strobo aus", daten: { werte: JSON.stringify({ strobo_hz: hz }) },
          an: prog.strobo_hz === hz, feature: "strahl" });
        if (strahl.has("zoom")) for (const [z, text] of [[0, "Zoom eng"], [0.5, "Zoom mittel"], [1, "Zoom weit"]]) {
          liste.push({ text, daten: { werte: JSON.stringify({ zoom: z }) }, an: prog.zoom === z, feature: "strahl" });
        }
        if (strahl.has("prisma")) for (const [p, text] of [[true, "Prisma rein"], [false, "Prisma raus"]]) {
          liste.push({ text, daten: { werte: JSON.stringify({ prisma: p }) }, an: prog.prisma === p, feature: "strahl" });
        }
        if (strahl.has("frost")) for (const [f, text] of [[0, "Frost aus"], [1, "Frost an"]]) {
          liste.push({ text, daten: { werte: JSON.stringify({ frost: f }) }, an: prog.frost === f, feature: "strahl" });
        }
        if (strahl.has("iris")) for (const [i, text] of [[1, "Iris offen"], [0.3, "Iris klein"]]) {
          liste.push({ text, daten: { werte: JSON.stringify({ iris: i }) }, an: prog.iris === i, feature: "strahl" });
        }
      }
      return liste;
    }
    function zeigen() {
      if (!ctx.info || !ctx.pult) return;
      const eigene = (ctx.pult.presets ?? []).filter((p) => feature === "alle" || p.art === feature);
      const fertig = eingebaut();
      // Eigene Presets mit Nummer (wie am Pult „4.2“) zuerst; Cues merken sich den Verweis. Dahinter die festen.
      const geraete = ctx.gewaehlt().map((g) => g.id);
      const nutzt = (p) => geraete.length > 0 && geraete.every((id) => ctx.pult.programmer.werte[id]?.presets?.[p.art] === p.nr);
      malen(`<div class="${kachelKlasse(einst)}">
        ${eigene.map((p) => kachel({ nr: p.kennung ?? "", text: p.name, daten: { preset: p.nummer },
          klasse: `eigen ${nutzt(p) ? "gewaehlt" : ""} ${p.farbe ? "farbkachel" : ""}`,
          stil: p.farbe ? `--kachel-hinten:${FARBEN[p.farbe] ?? (/^#[0-9a-f]{6}$/i.test(p.farbe) ? p.farbe : "#888")}` : "",
          unten: feature === "alle" ? FEATURE_NAMEN[p.art] ?? "" : "Preset", farbe: FEATURE_FARBE[p.art],
          titel: `Preset ${p.kennung}: antippen = abrufen · Update = ändern (alle Cues damit ändern sich) · Store = überschreiben` })).join("")}
        ${fertig.map((p) => kachel({ text: p.text, daten: p.daten, stil: p.stil ?? "",
          klasse: `${p.klasse ?? ""} ${p.an ? "gewaehlt" : ""}`, farbe: feature === "alle" ? FEATURE_FARBE[p.feature] : "" })).join("")}
        ${feature !== "alle" ? kachel({ text: "+ Preset", daten: { neu: feature }, klasse: "leer", unten: "Store: Programmer speichern" }) : ""}
      </div>`);
    }
    koerper.addEventListener("click", async (e) => {
      const k = e.target.closest("button");
      if (!k) return;
      const d = k.dataset;
      try {
        if (d.neu || (ctx.modus === "store" && d.werte)) {
          ctx.modusSetzen(null);
          if (feature === "alle") return meldung("Store geht in einen Feature-Pool (Dimmer, Position, Gobo, Color, Beam).");
          const neu = name("Name des Presets, zum Beispiel „Lieblingsblau“:");
          if (!neu) return;
          return ctx.pultAnnehmen(await senden("/presets", { name: neu, art: d.neu || feature }));
        }
        if (d.preset !== undefined) {
          if (ctx.modus === "delete") { ctx.modusSetzen(null); return ctx.pultAnnehmen(await api(`/presets/${d.preset}`, { method: "DELETE" })); }
          const p = ctx.pult.presets.find((x) => String(x.nummer) === d.preset);
          if (ctx.modus === "update") {
            ctx.modusSetzen(null);
            ctx.pultAnnehmen(await senden(`/presets/${d.preset}/update`));
            return meldung(`Preset ${p.kennung} geändert – alle Cues damit ändern sich mit.`, "ok");
          }
          if (ctx.modus === "store") {
            ctx.modusSetzen(null);
            return ctx.pultAnnehmen(await senden("/presets", { name: p.name, art: p.art, nr: p.nr }));
          }
          if (ctx.modus === "label") {
            ctx.modusSetzen(null);
            const neu = prompt(`Name für Preset ${p.kennung}:`, p.name);
            if (neu && neu.trim()) await ctx.befehl(`Label Preset ${p.kennung} ${neu.trim()}`);
            return;
          }
          if (ctx.modus) { ctx.modusSetzen(null); return meldung("Das geht bei Presets nicht."); }
          return ctx.pultAnnehmen(await senden(`/presets/${d.preset}/anwenden`));
        }
        if (d.werte) {
          if (ctx.modus) { ctx.modusSetzen(null); return meldung("Fertige Presets lassen sich nicht ändern. Store auf „+ Preset“."); }
          return ctx.setzen(JSON.parse(d.werte));
        }
      } catch { /* Meldung kam schon */ }
    });
    zeigen();
    return { aktualisieren: (art) => { if (art !== "live" && art !== "verlauf") zeigen(); } };
  },
};

// --- Sequenzen ------------------------------------------------------------------------------------------

export const sequenzPool = {
  kategorie: "Pools", titel: () => "Sequence Pool", hilfe: "Sequenzen: zeigen, speichern, zuweisen",
  standard: { w: 6, h: 3 }, einstellungen: [kachelEinstellung],
  baue(koerper, ctx, einst) {
    const malen = zeichner(koerper);
    function zeigen() {
      if (!ctx.pult) return;
      const haupt = ctx.pult.haupt_info?.sequenz;
      malen(`<div class="${kachelKlasse(einst)}">${ctx.sequenzen.map((s, i) => kachel({
        nr: i + 1, text: s.name, daten: { sequenz: s.name },
        klasse: `${s.name === (ctx.sheetSequenz ?? haupt) ? "aktiv" : ""} ${ctx.modus === "assign" && ctx.modusQuelle?.sequenz === s.name ? "quelle" : ""}`,
        unten: `${s.song ? "♪ " : ""}${s.cues} Cues${s.fader.length ? " · Exec " + s.fader.join(",") : ""}`,
      })).join("")}
      ${kachel({ text: "Automatik", daten: { automatik: 1 }, klasse: ctx.modus === "assign" && ctx.modusQuelle?.art === "automatik" ? "quelle" : "",
        unten: "Musik-Licht-Fader" })}
      ${kachel({ text: "+ Sequenz", daten: { neu: 1 }, klasse: "leer", unten: "Store: neue Sequenz" })}</div>`);
    }
    koerper.addEventListener("click", async (e) => {
      const k = e.target.closest("button");
      if (!k) return;
      const d = k.dataset;
      try {
        if (d.automatik) {
          if (ctx.modus === "assign") { ctx.modusQuelle = { art: "automatik" }; return ctx.melden("modus"); }
          return meldung("Assign, dann Automatik, dann einen Fader: Der Musik-Licht-Fader liegt dort.");
        }
        if (d.neu) {
          if (ctx.modus !== "store") return meldung("Erst Store drücken, dann hier: der Programmer wird eine neue Sequenz.");
          ctx.modusSetzen(null);
          const neu = name("Name der neuen Sequenz:");
          if (neu) await ctx.store({ sequenz: neu }, "Pool");
          return;
        }
        if (!d.sequenz) return;
        if (ctx.modus === "assign") { ctx.modusQuelle = { sequenz: d.sequenz }; return ctx.melden("modus"); }
        if (ctx.modus === "store") { ctx.modusSetzen(null); return ctx.store({ sequenz: d.sequenz }, "Pool"); }
        if (ctx.modus === "delete") {
          ctx.modusSetzen(null);
          if (!confirm(`Sequenz „${d.sequenz}“ ganz löschen? (Oops holt sie zurück.)`)) return;
          await api(`/sequenzen/${encodeURIComponent(d.sequenz)}`, { method: "DELETE" });
          if (ctx.sheetSequenz === d.sequenz) ctx.sheetSequenz = null;
          return ctx.sequenzenLaden();
        }
        if (ctx.modus === "edit") { ctx.modusSetzen(null); ctx.sheetSequenz = d.sequenz; ctx.sheetBearbeiten = true; return ctx.melden("sheet"); }
        if (ctx.modus) { ctx.modusSetzen(null); return meldung("Das geht bei Sequenzen nicht."); }
        ctx.sheetSequenz = ctx.sheetSequenz === d.sequenz ? null : d.sequenz;
        ctx.sheetBearbeiten = false;
        ctx.melden("sheet");
      } catch { /* Meldung kam schon */ }
    });
    zeigen();
    return { aktualisieren: (art) => { if (art !== "verlauf") zeigen(); } };
  },
};

// --- Phaser (Formen + eigene) ------------------------------------------------------------------------------

export const phaserPool = {
  kategorie: "Pools", titel: () => "Phaser Pool", hilfe: "Formen (Kreis, Chase, Regenbogen …) und eigene Phaser",
  standard: { w: 8, h: 4 }, einstellungen: [kachelEinstellung,
    { name: "zeigen", titel: "Zeigen", standard: "beide", werte: () => ({ beide: "Formen und eigene", formen: "Nur Formen", eigene: "Nur eigene" }) }],
  baue(koerper, ctx, einst) {
    const malen = zeichner(koerper);
    const zeigenArt = einst.zeigen ?? "beide";
    function zeigen() {
      if (!ctx.pools || !ctx.pult) return;
      const laufend = new Set(ctx.pult.programmer.effekte.map((e) => e.art ?? `p${e.phaser}`));
      const formen = zeigenArt !== "eigene" ? Object.entries(ctx.pools.formen).map(([gruppe, arten]) =>
        `<div class="pool-abschnitt"><span class="pool-ueber" style="color:${FEATURE_FARBE[FORM_FEATURE[gruppe]]}">${t(gruppe)}</span>
         <div class="${kachelKlasse(einst)}">${arten.map((art) => kachel({ text: ctx.pools.form_namen[art], daten: { form: art },
          klasse: `form ${laufend.has(art) ? "aktiv" : ""}`, farbe: FEATURE_FARBE[FORM_FEATURE[gruppe]] })).join("")}</div></div>`).join("") : "";
      const eigene = zeigenArt !== "formen" ? `<div class="pool-abschnitt"><span class="pool-ueber">Eigene Phaser</span>
        <div class="${kachelKlasse(einst)}">${plaetze(ctx.pools.pools.phaser).map(([nr, e]) => kachel({
          nr, text: e?.name ?? "", daten: { nr }, klasse: `${e ? "" : "leer"} ${laufend.has(`p${nr}`) ? "aktiv" : ""}
            ${ctx.modusQuelle?.art === "phaser" && ctx.modusQuelle.nr === nr ? "quelle" : ""} ${ctx.phaserNr === nr ? "gewaehlt" : ""}`,
          unten: e ? (e.art ? t(ctx.pools.form_namen[e.art] ?? e.art) : `${e.schritte?.length ?? 0} Schritte`) : "",
        })).join("")}</div></div>` : "";
      malen(formen + eigene);
    }
    koerper.addEventListener("click", async (e) => {
      const k = e.target.closest("button");
      if (!k) return;
      try {
        if (k.dataset.form) {
          if (ctx.modus) { ctx.modusSetzen(null); return meldung("Formen sind fest eingebaut. Store auf einen eigenen Platz."); }
          if (!ctx.pult.auswahl.length) return meldung("Zuerst Geräte oder eine Gruppe wählen.");
          return ctx.aktion("effekt", { effekt: { art: k.dataset.form } });
        }
        if (k.dataset.nr) {
          const nr = Number(k.dataset.nr);
          const eintrag = ctx.pools.pools.phaser.find((x) => x.nr === nr);
          await poolModus(ctx, "phaser", nr, eintrag, { abrufen: () => ctx.aktion("pool", { art: "phaser", aktion: "abrufen", nr }) });
        }
      } catch { /* Meldung kam schon */ }
    });
    zeigen();
    return { aktualisieren: (art) => { if (art !== "live" && art !== "verlauf") zeigen(); } };
  },
};

// --- MAtricks-, View-, World- und Filter-Pool ------------------------------------------------------------------

const POOL_NAMEN = { matricks: "MAtricks Pool", view: "View Pool", world: "World Pool", filter: "Filter Pool", macro: "Macro Pool",
  timecode: "Timecode Pool" };
const FILTER_FEATURES = [["dimmer", "Dimmer"], ["position", "Position"], ["gobo", "Gobo"], ["farbe", "Color"], ["strahl", "Beam"]];

const tcZeit = (s) => `${Math.floor(s / 60)}:${(s % 60).toFixed(1).padStart(4, "0")}`;

// Unter den Kacheln: Was die aktive World / der aktive Filter gerade macht (Filter: Features zum Anklicken)
function poolFuss(art, ctx) {
  if (art === "macro") {
    const a = ctx.pult?.aufnahme, m = ctx.pult?.makro;
    // eine Zeile: Sie darf in kleinen Fenstern die Kacheln nicht verdecken
    if (a) return `<div class="pool-fuss eine-zeile aufnahme"><span class="pool-fuss-text">● Aufnahme Macro ${a.nr} · ${a.zeilen} Zeilen</span>
      <button class="klein" data-makro-ende>Speichern</button><button class="klein" data-makro-verwerfen title="Aufnahme verwerfen">×</button></div>`;
    if (m) return `<div class="pool-fuss eine-zeile"><span class="pool-fuss-text" title="${t(m.name)}">${m.wartet_go
        ? `⏸ Macro ${m.nr} wartet auf Go` : `▶ Macro ${m.nr} · Zeile ${m.zeile}/${m.von}`}</span>
      ${m.wartet_go ? `<button class="klein haupt" data-makro-go="${m.nr}">Go</button>` : ""}<button class="klein" data-makro-stopp>Stopp</button></div>`;
    return `<div class="pool-fuss eine-zeile"><button class="klein" data-makro-aufnahme>● Aufnehmen</button>
      <span class="pool-fuss-text">Antippen = abspielen · Edit = bearbeiten</span></div>`;
  }
  if (art === "timecode") {
    const l = ctx.pult?.timecode;
    if (l?.aufnahme) return `<div class="pool-fuss eine-zeile aufnahme"><span class="pool-fuss-text">● Aufnahme Timecode ${l.nr} · ${l.neu} neu</span>
      <button class="klein" data-tc-ende>Speichern</button><button class="klein" data-tc-stopp title="Stopp (speichert)">■</button></div>`;
    if (l) return `<div class="pool-fuss eine-zeile"><span class="pool-fuss-text" title="${t(l.name)}">${l.pause ? "⏸" : "▶"} Timecode ${l.nr} · ${tcZeit(l.stelle)}${
      l.takt === "intern" ? "" : " · mit Song"}</span><button class="klein" data-tc-stopp>Stopp</button></div>`;
    return `<div class="pool-fuss eine-zeile"><button class="klein" data-tc-aufnahme>● Aufnehmen</button>
      <span class="pool-fuss-text">Antippen = abspielen · Edit = Zeitleiste</span></div>`;
  }
  if (art === "world") {
    const w = ctx.pult?.world;
    return `<div class="pool-fuss">${w ? `World <b>${t(w.name)}</b>: ${w.anzahl} Geräte wählbar · nochmal antippen = aus`
      : "Keine World: alle Geräte wählbar. Store World: die Auswahl wird eine World."}</div>`;
  }
  if (art === "filter") {
    const f = ctx.pult?.filter;
    if (!f) return `<div class="pool-fuss">Kein Filter: Store nimmt alles. Filter antippen = nur diese Features.</div>`;
    return `<div class="pool-fuss">Filter <b>${t(f.name)}</b>: ${FILTER_FEATURES.map(([k, n]) =>
      `<button class="klein ${f.features.includes(k) ? "an" : ""}" data-filter-feature="${k}">${n}</button>`).join("")}</div>`;
  }
  return "";
}

export const allgemeinerPool = {
  kategorie: "Pools", titel: (e) => POOL_NAMEN[e.art ?? "matricks"],
  hilfe: "MAtricks, Views, Worlds (wählbare Geräte), Filter (was Store nimmt), Macros oder Timecodes speichern und abrufen",
  standard: { w: 6, h: 2 }, standardEinst: { art: "matricks" },
  einstellungen: [{ name: "art", titel: "Pool", standard: "matricks", werte: () => POOL_NAMEN }, kachelEinstellung],
  baue(koerper, ctx, einst) {
    const art = einst.art ?? "matricks";
    const malen = zeichner(koerper);
    function zeigen() {
      if (!ctx.pools) return;
      const aktiv = (nr) => (art === "view" && ctx.viewNr === nr) || (art === "world" && ctx.pult?.world?.nr === nr)
        || (art === "filter" && ctx.pult?.filter?.nr === nr) || (art === "macro" && ctx.pult?.makro?.nr === nr)
        || (art === "timecode" && ctx.pult?.timecode?.nr === nr);
      const tcText = (nr, e) => {
        const l = ctx.pult?.timecode;
        if (l?.nr === nr) return `${l.aufnahme ? "●" : l.pause ? "⏸" : "▶"} ${tcZeit(l.stelle)}`;
        return `${e.song ? "♪ " : ""}${e.ereignisse?.length ?? 0} Ereignisse`;
      };
      const makroText = (nr, e) => {
        const m = ctx.pult?.makro;
        if (m?.nr === nr) return m.wartet_go ? "⏸ wartet auf Go" : `▶ ${m.zeile}/${m.von}`;
        return `${e.zeilen?.length ?? 0} Zeilen`;
      };
      malen(`<div class="${kachelKlasse(einst)}">${plaetze(ctx.pools.pools[art] ?? [], 6).map(([nr, e]) => kachel({
        nr, text: e?.name ?? "", daten: { nr }, unten: !e ? "" : art === "world" ? `${e.geraete?.length ?? 0} Geräte`
          : art === "filter" ? t(FILTER_FEATURES.filter(([k]) => e.features?.includes(k)).map(([, n]) => n).join(" · "))
          : art === "macro" ? makroText(nr, e) : art === "timecode" ? tcText(nr, e) : "",
        klasse: `${e ? "" : "leer"} ${aktiv(nr) ? "aktiv" : ""}
          ${ctx.modusQuelle?.art === art && ctx.modusQuelle.nr === nr ? "quelle" : ""}`,
      })).join("")}</div>${poolFuss(art, ctx)}`);
    }
    koerper.addEventListener("click", async (e) => {
      const knopf = e.target.closest("[data-makro-ende], [data-makro-verwerfen], [data-makro-stopp], [data-makro-aufnahme], [data-makro-go]");
      if (knopf) {
        const d = knopf.dataset;
        if (d.makroAufnahme !== undefined) {
          const frei = Math.max(0, ...(ctx.pools.pools.macro ?? []).map((m) => m.nr)) + 1;
          const titel = prompt(`Aufnahme in Macro ${frei}. Name:`, "");
          if (titel === null) return;
          return ctx.aktion("makro", { aufnahme: frei, name: titel.trim() || undefined })
            .then(() => meldung(`Aufnahme läuft: Jeder Befehl kommt in Macro ${frei}.`, "ok")).catch(() => {});
        }
        const daten = d.makroGo !== undefined ? { nr: Number(d.makroGo) } : d.makroEnde !== undefined ? { aufnahme_ende: true }
          : d.makroVerwerfen !== undefined ? { aufnahme_verwerfen: true } : { stopp: true };
        return ctx.aktion("makro", daten).then(() => ctx.poolsLaden()).catch(() => {});
      }
      const tcKnopf = e.target.closest("[data-tc-ende], [data-tc-stopp], [data-tc-aufnahme]");
      if (tcKnopf) {
        const d = tcKnopf.dataset;
        if (d.tcAufnahme !== undefined) {
          const frei = Math.max(0, ...(ctx.pools.pools.timecode ?? []).map((x) => x.nr)) + 1;
          const titel = prompt(`Aufnahme in Timecode ${frei}. Name:`, "");
          if (titel === null) return;
          return ctx.aktion("timecode", { aufnahme: frei, name: titel.trim() || undefined })
            .then(() => meldung(`Aufnahme läuft: Go und Off auf den Fadern kommen in Timecode ${frei}.`, "ok")).catch(() => {});
        }
        return ctx.aktion("timecode", d.tcEnde !== undefined ? { aufnahme_ende: true } : { stopp: true })
          .then(() => ctx.poolsLaden()).catch(() => {});
      }
      const feature = e.target.closest("[data-filter-feature]");
      if (feature) {
        const f = ctx.pult?.filter;
        if (!f) return;
        const k = feature.dataset.filterFeature;
        const neu = f.features.includes(k) ? f.features.filter((x) => x !== k) : [...f.features, k];
        if (!neu.length) return meldung("Ein Filter braucht mindestens ein Feature.");
        ctx.aktion("pool", { art: "filter", aktion: "speichern", nr: f.nr, name: f.name, inhalt: { features: neu } }).catch(() => {});
        return;
      }
      const k = e.target.closest("[data-nr]");
      if (!k) return;
      const nr = Number(k.dataset.nr);
      const eintrag = ctx.pools.pools[art].find((x) => x.nr === nr);
      try {
        await poolModus(ctx, art, nr, eintrag, {
          abrufen: () => (art === "view" ? ctx.viewLaden(nr) : ctx.aktion("pool", { art, aktion: "abrufen", nr })),
        });
      } catch { /* Meldung kam schon */ }
    });
    zeigen();
    return { aktualisieren: (a) => { if ((a !== "live" || art === "macro" || art === "timecode") && a !== "verlauf") zeigen(); } };
  },
};
