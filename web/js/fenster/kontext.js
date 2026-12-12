// Gemeinsamer Stand für alle Fenster im Feld: Geräte, Programmer, Pools, Live-Werte – und die Pult-Taste,
// die gerade auf ein Ziel wartet (Store, Update, Assign, Delete, Copy, Move, Label, Edit), wie am Pult:
// erst die Taste, dann das Ziel antippen (Pool-Kachel, Fader, Cue).
import { api, senden, meldung } from "../api.js";
import { abonnieren } from "../verbindung.js";

export const MODI = {
  store: "Store", update: "Update", assign: "Assign", delete: "Delete", copy: "Copy", move: "Move",
  label: "Label", edit: "Edit",
};
export const MODUS_HILFE = {
  store: "Store: Ziel antippen – Fader, Cue, Pool-Platz (Phaser, Preset, Gruppe, MAtricks, View …).",
  update: "Update: Fader oder Preset antippen. Der Programmer kommt hinein.",
  assign: "Assign: erst Sequenz, Gruppe oder Speed-Master antippen, dann den Fader.",
  delete: "Delete: Fader, Sequenz, Cue oder Pool-Platz antippen.",
  copy: "Copy: erst den Platz antippen, dann den freien Platz, wohin die Kopie soll.",
  move: "Move: erst den Platz antippen, dann den freien Platz, wohin er soll.",
  label: "Label: Fader oder Pool-Platz antippen, dann den Namen eintippen.",
  edit: "Edit: Fader (Cue-Liste), Phaser, Macro oder Timecode antippen.",
  clear: "Clear wie am Pult: 1× Auswahl weg (Werte bleiben), 2× Programmer leer.",
  solo: "Solo: nur die gewählten Geräte leuchten, alle anderen sind dunkel (nochmal: aus).",
  knockout: "Knockout: die gewählten Geräte aus dem Programmer nehmen.",
};

// Befehle, die nur die Oberfläche betreffen (das Feld kennt nur der Bildschirm). null: geht an den Server.
const EDIT_FENSTER = { phaser: ["phaserNr", "phaser", "pe-kopf", "Phaser-Editor"],
  macro: ["makroNr", "makro", "fx-makro", "Macro Editor"], makro: ["makroNr", "makro", "fx-makro", "Macro Editor"],
  timecode: ["timecodeNr", "timecode", "fx-timecode", "Timecode"] };

export async function feldBefehl(ctx, text) {
  let m = text.match(/^\s*(?:store|speichern)\s+view\s+(\d{1,3})\s*(.*)$/i);
  if (m && ctx.viewSpeichern) {
    await ctx.viewSpeichern(Number(m[1]), m[2].trim().replace(/^["„]|["“]$/g, "") || undefined);
    return `View ${m[1]} gespeichert`;
  }
  m = text.match(/^\s*view\s+(\d{1,3})\s*$/i);
  if (m && ctx.viewLaden) {
    const nr = Number(m[1]);
    if (!ctx.pools?.pools?.view?.some((v) => v.nr === nr)) throw new Error(`View ${nr} ist leer.`);
    await ctx.viewLaden(nr);
    return `View ${nr}`;
  }
  m = text.match(/^\s*edit\s+(phaser|macro|makro|timecode)\s+(\d{1,3})\s*$/i);
  if (m) {
    const [feld, art, klasse, titel] = EDIT_FENSTER[m[1].toLowerCase()];
    ctx[feld] = Number(m[2]);
    ctx.melden(art);
    return document.querySelector(`.${klasse}`) ? `${m[1]} ${m[2]} im Fenster „${titel}“` : `Fenster „${titel}“ öffnen (+ Fenster), dann ist ${m[1]} ${m[2]} dort.`;
  }
  return null;
}

export function kontextBauen() {
  const hoerer = new Set();
  const ctx = {
    info: null,             // /api/pult: Geräte, Gruppen, Positionen, Farben …
    aufbau: null,           // /api/buehne: Maße und Orte für 2D/3D
    pult: null,             // Programmer, Auswahl, Executoren, Speed-Master, MAtricks
    live: null,             // Live-Bild (alle paar Millisekunden)
    pools: null,            // /api/pools
    sequenzen: [],
    modus: null,            // wartende Pult-Taste
    modusQuelle: null,      // Copy/Move/Assign: das zuerst Angetippte
    sheetSequenz: null,     // diese Sequenz zeigt das Sequence Sheet (sonst die des gewählten Faders)
    phaserNr: null,         // diesen Phaser zeigt der Phaser-Editor (null: den Effekt im Programmer)
    feature: "dimmer",      // Encoder-Leiste: welches Feature
    verlauf: [],            // Befehlsverlauf
    beendet: false,

    an(h) { hoerer.add(h); return () => hoerer.delete(h); },
    melden(art) { for (const h of [...hoerer]) { try { h(art); } catch (fehler) { console.error(fehler); } } },

    pultAnnehmen(status) {
      if (!status) return;
      ctx.pult = status;
      ctx.melden("pult");
    },
    async aktion(was, daten = {}) {
      const antwort = await senden(`/aktion/${was}`, daten);
      ctx.pultAnnehmen(antwort.status);
      if (was === "pool" || was === "speed") await ctx.poolsLaden();
      return antwort;
    },
    async befehl(text) {
      const eintrag = { text, antwort: "", fehler: false, zeit: new Date() };
      ctx.verlauf.push(eintrag);
      ctx.verlauf.splice(0, Math.max(0, ctx.verlauf.length - 200));
      try {
        const hier = await feldBefehl(ctx, text);           // Store View, View 3, Edit Phaser 2 …: nur das Feld
        if (hier !== null) { eintrag.antwort = hier; return { antwort: hier }; }
        const antwort = await senden("/befehl", { text, sequenz: ctx.sheetSequenz });
        eintrag.antwort = antwort.antwort ?? "";
        ctx.pultAnnehmen(antwort.status);
        await Promise.all([ctx.sequenzenLaden(), ctx.poolsLaden()]);
        return antwort;
      } catch (fehler) {
        eintrag.antwort = fehler.message || "Das hat nicht geklappt.";
        eintrag.fehler = true;
        throw fehler;
      } finally {
        ctx.melden("verlauf");
      }
    },
    async setzen(werte) {
      if (!ctx.pult?.auswahl?.length) return meldung("Zuerst Geräte oder eine Gruppe wählen.");
      return ctx.aktion("werte", { werte });
    },
    async waehlen(daten) { return ctx.aktion("auswahl", daten); },
    async poolsLaden() { ctx.pools = await api("/pools"); ctx.melden("pools"); },
    async sequenzenLaden() { ctx.sequenzen = (await api("/sequenzen")).sequenzen; ctx.melden("sequenzen"); },
    async infoLaden() {
      const [daten, aufbau] = await Promise.all([api("/pult"), api("/buehne")]);
      ctx.info = daten;
      ctx.aufbau = aufbau;
      ctx.pultAnnehmen(daten.status);
      ctx.melden("info");
    },

    modusSetzen(neu) {
      ctx.modus = neu || null;
      ctx.modusQuelle = null;
      ctx.melden("modus");
    },
    gewaehlt() {
      const auswahl = ctx.pult?.auswahl ?? [];
      const nachId = new Map((ctx.info?.geraete ?? []).map((g) => [g.id, g]));
      return auswahl.map((id) => nachId.get(id)).filter(Boolean);       // in Auswahl-Reihenfolge
    },
    geraet(id) { return (ctx.info?.geraete ?? []).find((g) => g.id === id); },
  };

  ctx.abmelden = abonnieren((live) => {
    ctx.live = live;
    if (live?.pult) ctx.pult = live.pult;
    ctx.melden("live");
  });
  return ctx;
}

// Kleine Helfer für alle Fenster -------------------------------------------------------------------

// innerHTML nur, wenn sich wirklich etwas geändert hat (die Live-Daten kommen sehr oft)
export function zeichner(element) {
  let alt = null;
  return (html) => {
    if (html === alt) return false;
    alt = html;
    element.innerHTML = html;
    return true;
  };
}

export const prozent = (w) => `${Math.round((w ?? 0) * 100)}`;
export const rgb = ([r, g, b], hell = 1) => `rgb(${Math.round(r * hell * 255)},${Math.round(g * hell * 255)},${Math.round(b * hell * 255)})`;
