// Seite „Pult“: aufgebaut wie ein Profi-Pult.
//
//   Mitte         das frei belegbare Feld: „+“ fügt Fenster hinzu (Pools, Sheets, Executor, 3D, Phaser-Editor …),
//                 ziehen verschiebt, die Ecke ändert die Größe. Der Stand bleibt nach dem Neustart.
//   rechts        View-Leiste (gespeicherte Ansichten, Store View) und die Pult-Tasten
//                 Store, Update, Assign, Delete, Copy, Move, Label, Edit, Oops, Clear, Highlight, Blind
//   unten         Encoder-Leiste: Feature wählen (Dimmer, Position, Gobo, Color, Beam, Focus), darunter die Encoder
//
// Wie am Pult: erst die Taste, dann das Ziel antippen (Fader, Cue, Pool-Platz, View).
import { api, senden, t, meldung, BILDSCHIRM, START_VIEW } from "./api.js";
import { kontextBauen, feldBefehl, MODI, MODUS_HILFE } from "./fenster/kontext.js";
import { befehleAbfangen, befehlBitte, befehlText, befehlTextSetzen } from "./befehl.js";
import { feldBauen } from "./fenster/rahmen.js";
import { drehreglerLeiste, FEATURE_REGLER } from "./drehregler.js";

// Jeder Bildschirm (MacBook, zweiter Laptop, iPad-Feld) merkt sich sein eigenes Fenster-Feld im Programm.
const ANSICHT = "/ansicht?bildschirm=" + BILDSCHIRM;

const TASTEN = [
  ["store", "Store", "r"], ["update", "Update", "u"], ["assign", "Assign", "a"], ["delete", "Delete", "x"],
  ["copy", "Copy", "k"], ["move", "Move", "m"], ["label", "Label", "n"], ["edit", "Edit", "e"],
  ["oops", "Oops", "z"], ["clear", "Clear", "c"], ["highlight", "Highlight", "h"], ["blind", "Blind", "v"],
  ["solo", "Solo", "o"], ["knockout", "Knockout", "q"],
];
const FEATURES = [["dimmer", "Dimmer"], ["position", "Position"], ["gobo", "Gobo"], ["farbe", "Color"], ["strahl", "Beam"],
  ["fokus", "Focus"]];

export function arbeitsplatzSeite(wurzel) {
  document.body.classList.add("mit-pult");
  wurzel.innerHTML = `
    <div class="ap">
      <div class="ap-feld-huelle"><div class="ap-feld"></div><div class="ap-leiste" hidden></div></div>
      <aside class="ap-rechts">
        <div class="ap-gruppe"><span class="ap-ueber">Views</span><div class="ap-views"></div>
          <button class="ap-knopf" data-view-neu title="Store View: das Feld, wie es jetzt ist, als neue Ansicht">+ View</button>
          <button class="ap-knopf ap-plus" data-fenster-plus title="Fenster hinzufügen">+ Fenster</button></div>
        <div class="ap-gruppe ap-tasten">${TASTEN.map(([id, text, taste]) =>
          `<button class="ap-taste" data-taste-pult="${id}" title="${t(MODUS_HILFE[id] ?? text)} (Taste ${taste.toUpperCase()}${id === "oops" ? " oder ⌘Z" : ""})">${text}<kbd>${taste.toUpperCase()}</kbd></button>`).join("")}</div>
        <label class="ap-schalter" title="Nach Store ist der Programmer wieder leer"><input type="checkbox" data-store-leeren> Clear nach Store</label>
        <button class="ap-knopf ap-hilfe-knopf" data-hilfe title="Kurze Anleitung">? Hilfe</button>
      </aside>
      <div class="ap-encoder">
        <div class="ap-features">${FEATURES.map(([id, text]) => `<button data-feature="${id}" class="feat-${id}">${text}</button>`).join("")}</div>
        <div class="ap-knoepfe"></div>
        <div class="ap-schritt">
          <button data-schritt="-1" title="Prev: das vorige Gerät der Auswahl allein (Werte nur für dieses)">◀ Prev</button>
          <button data-schritt="alle" title="All: wieder die ganze Auswahl">All</button>
          <button data-schritt="1" title="Next: das nächste Gerät der Auswahl allein">Next ▶</button>
          <button data-align title="Align: Encoder verteilen die Drehung über die Auswahl (Fächer). Antippen schaltet weiter.">Align</button>
        </div>
        <div class="ap-auswahl leise"></div>
      </div>
    </div>
    <section class="ap-hilfe" hidden>
      <header><b>So programmiert man hier (wie am Profi-Pult)</b><button class="klein" data-hilfe-zu>Schließen</button></header>
      <ol class="hilfe-schritte">
        <li><b>1 Group</b><span>im Group Pool antippen (⇧ = dazu) oder im Layout mit dem Lasso</span></li>
        <li><b>2 Werte</b><span>Preset antippen oder unten die Encoder ziehen</span></li>
        <li><b>3 Phaser</b><span>Form im Phaser Pool antippen, im Phaser Editor anpassen</span></li>
        <li><b>4 Store</b><span>Taste Store (R), dann den Fader im Executor</span></li>
        <li><b>5 Go</b><span>Go+ am Fader oder Leertaste</span></li>
      </ol>
      <div class="hilfe-spalten">
        <div><b>Feld</b><p>„+ Fenster“ fügt Pools, Sheets, 3D, Phaser Editor, Speed Master, MAtricks … hinzu.
          Titel ziehen = verschieben, Ecke ziehen = Größe. ⚙ = Einstellungen des Fensters.
          „+ View“ speichert das Feld als Ansicht.</p></div>
        <div><b>Tasten</b><p>R Store · U Update · A Assign · X Delete · K Copy · M Move · N Label · E Edit<br>
          Z Oops (⌘Z) · C Clear (1× Auswahl, 2× Programmer) · H Highlight · V Blind · O Solo · Q Knockout · Esc bricht ab<br>
          F Fixture · G Group · ⇧P Preset · T Thru · @ At · Ziffern · Enter = Please · ⌫ löscht<br>
          <span class="leise">Not-Tasten immer: B Blackout · W Warmweiß · P Pause · S Strobo aus</span></p></div>
        <div><b>Befehlszeile</b> <span class="leise">(einfach lostippen: F 1 T 4 @ 80 Enter)</span>
          <p><code>Group 2 At 80</code> · <code>Fixture 1 Thru 4 At Full</code><br>
            <code>Store Exec 5 Cue 2.5 Fade 3</code> · <code>Copy Cue 3 At 5</code><br>
            Eigener Phaser: Werte setzen, <code>Store Step</code>, nächste Werte, <code>Store Step</code> … <code>Store Phaser 7</code></p></div>
      </div>
    </section>`;

  const $ = (s) => wurzel.querySelector(s);
  const ctx = kontextBauen();
  ctx.sheetBearbeiten = false;
  ctx.viewNr = null;
  ctx.sheetStand = 0;

  // --- Ansicht speichern (im Programm) ------------------------------------------------------------------

  let speichernUhr = null;
  function ansichtMerken() {
    clearTimeout(speichernUhr);
    speichernUhr = setTimeout(() => {
      speichernUhr = null;
      senden(ANSICHT, { fenster: feld.stand(), nr: ctx.viewNr }).catch(() => {});
    }, 500);
  }
  const feld = feldBauen($(".ap-feld"), ctx, { beiAenderung: () => { ansichtMerken(); viewsZeigen(); } });

  ctx.viewLaden = async (nr) => {
    const eintrag = ctx.pools?.pools?.view?.find((v) => v.nr === nr);
    if (!eintrag) return meldung(`View ${nr} ist leer.`);
    ctx.viewNr = nr;
    feld.laden(eintrag.fenster);
    ansichtMerken();
    viewsZeigen();
  };
  ctx.viewSpeichern = async (nr, name) => {
    await ctx.aktion("pool", { art: "view", aktion: "speichern", nr, name, inhalt: { fenster: feld.stand() } });
    ctx.viewNr = nr;
    ansichtMerken();
    viewsZeigen();
    meldung(`View ${nr} gespeichert.`, "ok");
  };

  // Store/Update auf einen Pool-Platz (Phaser, MAtricks, View …)
  ctx.poolSpeichern = async (art, nr, eintrag) => {
    if (art === "view") {
      if (eintrag && !confirm(`View ${nr} „${eintrag.name}“ mit dem Feld überschreiben?`)) return;
      const name = eintrag?.name ?? prompt("Name der Ansicht:", "");
      if (name === null) return;
      return ctx.viewSpeichern(nr, name.trim() || undefined);
    }
    const POOL_TEXT = { phaser: "Phaser", matricks: "MAtricks", world: "World", filter: "Filter", timecode: "Timecode" };
    if (POOL_TEXT[art]) {
      // World: die Auswahl wird die World. Filter: die Features, die im Programmer stehen.
      const name = eintrag?.name ?? prompt(`Name für ${POOL_TEXT[art]} ${nr}:`, "");
      if (name === null) return;
      await ctx.aktion("pool", { art, aktion: "speichern", nr, name: name.trim() || undefined });
      return meldung(`${POOL_TEXT[art]} ${nr} gespeichert.`, "ok");
    }
    meldung("In diesen Pool kann man noch nicht speichern.");
  };

  // --- Leiste über dem Feld: nach Store Name/Zeit, Store-Frage, Label (blockiert nichts) --------------

  const leiste = $(".ap-leiste");
  let leisteZu = null;
  function leisteZeigen(inhalt, { lange = false } = {}) {
    leiste.innerHTML = inhalt;
    leiste.hidden = false;
    clearTimeout(leisteZu);
    if (!lange) leisteZu = setTimeout(() => { if (!leiste.contains(document.activeElement)) leisteSchliessen(); }, 15000);
  }
  function leisteSchliessen() {
    clearTimeout(leisteZu);
    leiste.hidden = true;
    leiste.innerHTML = "";
    delete leiste.dataset.ziel;
  }

  function nachStore(antwort, wo) {
    if (antwort.status) ctx.pultAnnehmen(antwort.status);
    ctx.sequenzenLaden().catch(() => {});
    ctx.sheetStand++;
    ctx.melden("sheet");
    const c = antwort.cue;
    leisteZeigen(`<b>Gespeichert:</b> ${t(wo)} · „${t(antwort.sequenz)}“ · Cue ${t(String(antwort.nr))}
      <label>Name <input data-leiste-name value="${t(c.name)}" data-sequenz="${t(antwort.sequenz)}" data-stelle="${antwort.index + 1}"></label>
      <label>Fade <input data-leiste-zeit type="number" min="0" max="600" step="0.5" value="${c.zeit_s ?? 0}"> s</label>
      <button class="klein" data-leiste-oops>Oops</button>
      <button class="klein" data-leiste-zu title="Leiste schließen">×</button>`);
    leiste.querySelector("[data-leiste-name]").select();
  }

  ctx.store = async (ziel, wo, art = null) => {
    try {
      nachStore(await senden("/speichern", art ? { ...ziel, art } : ziel), wo);
    } catch (fehler) {
      const frage = fehler.inhalt?.store_frage;
      if (!frage) return;
      leisteZeigen(`<b>Cue ${t(String(frage.nr))} gibt es schon.</b>
        <button data-store-art="zusammenfuehren">Merge</button>
        <button data-store-art="ueberschreiben">Overwrite</button>
        <button data-store-art="einfuegen">Davor einfügen</button>
        <button class="klein" data-leiste-zu>Abbrechen</button>`, { lange: true });
      leiste.dataset.ziel = JSON.stringify({ ziel: { ...ziel, nr: frage.nr }, wo });
    }
  };

  leiste.addEventListener("click", async (ereignis) => {
    const k = ereignis.target.closest("button");
    if (!k) return;
    try {
      if (k.dataset.leisteZu !== undefined) return leisteSchliessen();
      if (k.dataset.leisteOops !== undefined) { leisteSchliessen(); return taste("oops"); }
      if (k.dataset.storeArt) {
        const { ziel, wo } = JSON.parse(leiste.dataset.ziel || "{}");
        leisteSchliessen();
        return ctx.store(ziel, wo, k.dataset.storeArt);
      }
      if (k.dataset.labelOk !== undefined) {
        const eingabe = leiste.querySelector("[data-label-name]");
        ctx.pultAnnehmen(await senden(`/executor/${eingabe.dataset.nr}/label`, { label: eingabe.value }));
        return leisteSchliessen();
      }
    } catch { /* Meldung kam schon */ }
  });
  leiste.addEventListener("change", async (ereignis) => {
    const e = ereignis.target;
    const name = leiste.querySelector("[data-leiste-name]");
    if (!name || !e.matches("[data-leiste-name], [data-leiste-zeit]")) return;
    const felder = e.matches("[data-leiste-name]") ? { name: e.value } : { zeit_s: Number(e.value) };
    try {
      await senden(`/sequenzen/${encodeURIComponent(name.dataset.sequenz)}/cue/${name.dataset.stelle}/aendern`, felder);
      ctx.sheetStand++;
      ctx.melden("sheet");
    } catch { /* Meldung kam schon */ }
  });
  leiste.addEventListener("keydown", (ereignis) => {
    ereignis.stopPropagation();
    if (ereignis.key === "Enter") {
      ereignis.target.dispatchEvent(new Event("change", { bubbles: true }));
      if (ereignis.target.matches("[data-label-name]")) leiste.querySelector("[data-label-ok]")?.click();
      else if (ereignis.target.matches("[data-leiste-name]")) leiste.querySelector("[data-leiste-zeit]")?.select();
      else leisteSchliessen();
      ereignis.preventDefault();
    }
    if (ereignis.key === "Escape") leisteSchliessen();
  });

  // --- Fader als Ziel einer wartenden Taste ----------------------------------------------------------

  ctx.faderZiel = (nummer) => {
    const modus = ctx.modus;
    if (!modus) return false;
    const executor = ctx.pult?.executoren?.[nummer - 1];
    const quelle = ctx.modusQuelle;
    if (modus === "assign" && !quelle) { meldung("Assign: zuerst eine Sequenz, Gruppe oder einen Speed-Master antippen, dann den Fader."); return true; }
    ctx.modusSetzen(null);
    (async () => {
      if (modus === "store") {
        ctx.sheetSequenz = null;
        await ctx.store({ fader: nummer }, `Exec ${nummer}`);
      } else if (modus === "update") {
        const antwort = await senden(`/executor/${nummer}/update`);
        ctx.pultAnnehmen(antwort.status);
        meldung(`Update: ${antwort.sequenz}`, "ok");
        ctx.sheetStand++; ctx.melden("sheet");
      } else if (modus === "assign") {
        const daten = quelle.sequenz ? { sequenz: quelle.sequenz } : quelle.gruppe ? { gruppe: quelle.gruppe }
          : quelle.art === "tempo" ? { art: "tempo", speed: quelle.speed ?? 1 } : { art: "automatik" };
        ctx.pultAnnehmen(await senden(`/executor/${nummer}/belegen`, daten));
        meldung(`Exec ${nummer}: ${quelle.sequenz ?? quelle.gruppe ?? (quelle.art === "tempo" ? `Speed ${quelle.speed ?? 1}` : "Automatik")}`, "ok");
        ctx.sequenzenLaden().catch(() => {});
      } else if (modus === "delete") {
        if (!executor?.art) return;
        ctx.pultAnnehmen(await senden(`/executor/${nummer}/belegen`, {}));
        meldung(`Exec ${nummer} ist frei (die Sequenz bleibt im Pool). Oops holt sie zurück.`, "ok");
        ctx.sequenzenLaden().catch(() => {});
      } else if (modus === "label") {
        if (!executor?.art) return meldung("Auf diesem Fader liegt nichts.");
        leisteZeigen(`<label><b>Name für Exec ${nummer}</b> <input data-label-name data-nr="${nummer}"
          value="${t(executor.label || executor.name || "")}"></label>
          <button data-label-ok>OK</button><button class="klein" data-leiste-zu>Abbrechen</button>`, { lange: true });
        leiste.querySelector("[data-label-name]").select();
      } else if (modus === "edit") {
        if (executor?.art !== "sequenz") return meldung("Edit geht auf einen Fader mit Sequenz.");
        await ctx.befehl(`Fader ${nummer}`);
        ctx.sheetSequenz = null;
        ctx.sheetBearbeiten = true;
        ctx.melden("sheet");
      } else {
        meldung("Copy und Move gehen auf Cues und Pool-Plätze, nicht auf Fader.");
      }
    })().catch(() => {});
    return true;
  };

  // --- Pult-Tasten ------------------------------------------------------------------------------------

  async function taste(id) {
    if (MODI[id]) return ctx.modusSetzen(ctx.modus === id ? null : id);
    ctx.modusSetzen(null);
    if (id === "oops") {
      const antwort = await senden("/oops");
      ctx.pultAnnehmen(antwort.status);
      meldung(antwort.antwort, "ok");
      await Promise.all([ctx.sequenzenLaden(), ctx.poolsLaden()]);
      ctx.sheetStand++; ctx.melden("sheet");
    } else if (id === "clear") {
      const antwort = await ctx.befehl("Clear");
      if (antwort?.antwort?.startsWith("Auswahl weg")) meldung(antwort.antwort, "ok");
    } else if (id === "highlight") {
      ctx.pultAnnehmen(await senden("/highlight", { an: !ctx.pult?.highlight }));
    } else if (id === "blind") {
      ctx.pultAnnehmen(await senden("/programmer/blind", { an: !ctx.pult?.blind }));
    } else if (id === "solo" || id === "knockout") {
      const antwort = await ctx.befehl(id === "solo" ? "Solo" : "Knockout");
      if (antwort?.antwort) meldung(antwort.antwort, "ok");
    }
  }

  function tastenZeigen() {
    const pult = ctx.pult;
    wurzel.querySelectorAll("[data-taste-pult]").forEach((k) => k.classList.toggle("wartet", k.dataset.tastePult === ctx.modus));
    $(".ap").classList.toggle("zielwahl", Boolean(ctx.modus));
    if (!pult) return;
    const voll = Object.keys(pult.programmer.werte).length + pult.programmer.effekte.length > 0;
    $('[data-taste-pult="clear"]').classList.toggle("voll", voll);
    $('[data-taste-pult="highlight"]').classList.toggle("an", pult.highlight);
    $('[data-taste-pult="blind"]').classList.toggle("an", pult.blind);
    $('[data-taste-pult="solo"]').classList.toggle("an", Boolean(pult.solo));
    $('[data-taste-pult="oops"]').disabled = !pult.oops;
    const leeren = $("[data-store-leeren]");
    if (pult.einstellungen && document.activeElement !== leeren) leeren.checked = pult.einstellungen.store_leeren;
    const befehl = document.getElementById("befehl");
    const hinweis = ctx.modus ? MODUS_HILFE[ctx.modus] + (ctx.modusQuelle ? "  → jetzt das Ziel antippen" : "") + "  (Esc = abbrechen)" : "";
    const zeile = document.getElementById("modus-hinweis");
    if (zeile && zeile.textContent !== hinweis) zeile.textContent = hinweis;
    if (befehl) befehl.placeholder = ctx.modus ? MODUS_HILFE[ctx.modus] : "Befehl, zum Beispiel: Group 1 At 80";
  }

  // --- Views --------------------------------------------------------------------------------------------

  function viewsZeigen() {
    const views = ctx.pools?.pools?.view ?? [];
    const html = views.map((v) => `<button class="ap-view ${v.nr === ctx.viewNr ? "an" : ""} ${ctx.modusQuelle?.art === "view" && ctx.modusQuelle.nr === v.nr ? "quelle" : ""}"
      data-view="${v.nr}" title="View ${v.nr}"><span class="nr">${v.nr}</span>${t(v.name || "View " + v.nr)}</button>`).join("");
    const ziel = $(".ap-views");
    if (ziel.dataset.html !== html) { ziel.dataset.html = html; ziel.innerHTML = html || `<span class="leise">noch keine</span>`; }
  }

  // --- Encoder-Leiste -------------------------------------------------------------------------------

  const regler = drehreglerLeiste($(".ap-knoepfe"), {
    holen: () => ({ pult: ctx.pult, info: ctx.info }),
    annehmen: (neu) => ctx.pultAnnehmen(neu),
    attribute: FEATURE_REGLER[ctx.feature],
  });
  function featureSetzen(neu) {
    ctx.feature = neu;
    wurzel.querySelectorAll("[data-feature]").forEach((k) => k.classList.toggle("an", k.dataset.feature === neu));
    regler.attributeSetzen(FEATURE_REGLER[neu]);
  }
  featureSetzen("dimmer");

  const ALIGN = [null, "<", ">", "><", "<>"];
  const ALIGN_TEXT = { "<": "Align <", ">": "Align >", "><": "Align ><", "<>": "Align <>" };
  function auswahlZeigen() {
    const geraete = ctx.gewaehlt();
    const dran = new Set(ctx.pult?.ziel ?? []);
    const teil = geraete.length && dran.size < geraete.length;
    const nummern = (liste) => `${liste.slice(0, 6).map((g) => g.nummer).join(", ")}${liste.length > 6 ? " …" : ""}`;
    const text = !geraete.length ? "Nichts gewählt"
      : teil ? `${dran.size} von ${geraete.length} dran: ${nummern(geraete.filter((g) => dran.has(g.id)))}`
      : `${geraete.length} gewählt: ${nummern(geraete)}`;
    const ganz = text + (ctx.pult?.matricks_kurz ? ` · MAtricks ${ctx.pult.matricks_kurz}` : "");
    const ziel = $(".ap-auswahl");
    if (ziel.textContent !== ganz) ziel.textContent = ganz;
    ziel.classList.toggle("teil", Boolean(teil));
    $('[data-schritt="alle"]').classList.toggle("an", Boolean(teil));
    const align = ctx.pult?.align ?? null;
    const knopf = $("[data-align]");
    knopf.textContent = ALIGN_TEXT[align] ?? "Align";
    knopf.classList.toggle("an", Boolean(align));
  }

  // --- Klicks ----------------------------------------------------------------------------------------

  wurzel.addEventListener("click", async (ereignis) => {
    const k = ereignis.target.closest("button");
    if (!k || !wurzel.contains(k) || k.closest(".ap-feld, .ap-leiste")) return;
    const d = k.dataset;
    try {
      if (d.tastePult) return await taste(d.tastePult);
      if (d.feature) return featureSetzen(d.feature);
      if (d.schritt) {
        return await ctx.aktion("matricks", d.schritt === "alle" ? { alle: true } : { weiter: Number(d.schritt) });
      }
      if (d.align !== undefined) {
        const jetzt = ALIGN.indexOf(ctx.pult?.align ?? null);
        return await ctx.aktion("align", { art: ALIGN[(jetzt + 1) % ALIGN.length] });
      }
      if (d.fensterPlus !== undefined) return feld.auswahlZeigen();
      if (d.hilfe !== undefined) return hilfeZeigen($(".ap-hilfe").hidden);
      if (d.hilfeZu !== undefined) return hilfeZeigen(false);
      if (d.viewNeu !== undefined) {
        ctx.modusSetzen(null);
        const views = ctx.pools?.pools?.view ?? [];
        const nr = Math.max(0, ...views.map((v) => v.nr)) + 1;
        const name = prompt(`Store View ${nr} – Name der Ansicht:`, "");
        if (name === null) return;
        return await ctx.viewSpeichern(nr, name.trim() || undefined);
      }
      if (d.view) {
        const nr = Number(d.view);
        const eintrag = (ctx.pools?.pools?.view ?? []).find((v) => v.nr === nr);
        const { poolModus } = await import("./fenster/pools.js");
        return await poolModus(ctx, "view", nr, eintrag, { abrufen: () => ctx.viewLaden(nr) });
      }
    } catch { /* Meldung kam schon */ }
  });
  $("[data-store-leeren]").addEventListener("change", (ereignis) => {
    senden("/pult/einstellungen", { store_leeren: ereignis.target.checked }).then((s) => ctx.pultAnnehmen(s)).catch(() => {});
  });

  // --- Hilfe-Karte (einmal von selbst, gemerkt im Programm) ------------------------------------------

  let hilfeGeprueft = false;
  function hilfeZeigen(an) {
    $(".ap-hilfe").hidden = !an;
    if (!an && ctx.pult?.einstellungen && !ctx.pult.einstellungen.hilfe_gesehen) {
      senden("/pult/einstellungen", { hilfe_gesehen: true }).then((s) => ctx.pultAnnehmen(s)).catch(() => {});
    }
  }

  // --- Tastatur ---------------------------------------------------------------------------------------

  const KUERZEL = Object.fromEntries(TASTEN.map(([id, , taste_]) => [taste_, id]));
  const tasten = (ereignis) => {
    if (ereignis.key === "Escape") {
      if (!$(".ap-hilfe").hidden) { hilfeZeigen(false); ereignis.preventDefault(); return; }
      if (document.querySelector(".fx-auswahl, .fx-einst")) return;
      if (ctx.modus) { ctx.modusSetzen(null); ereignis.preventDefault(); return; }
      if (!leiste.hidden) { leisteSchliessen(); return; }
    }
    if (ereignis.target.closest?.("input, textarea, select, [contenteditable]") || ereignis.repeat || ereignis.altKey) return;
    const k = ereignis.key.toLowerCase();
    if (ereignis.metaKey || ereignis.ctrlKey) {
      if (k === "z" && !ereignis.shiftKey) { ereignis.preventDefault(); taste("oops").catch(() => {}); }
      return;
    }
    if (KUERZEL[k]) { ereignis.preventDefault(); taste(KUERZEL[k]).catch(() => {}); }
  };
  document.addEventListener("keydown", tasten);

  // Tippen wie am Pult, ohne in die Zeile zu klicken: F 1 T 4 @ 80 Enter = „Fixture 1 Thru 4 At 80“.
  // Läuft vor den Not-Tasten (tasten.js), damit ⇧P „Preset“ schreibt statt Pause; P allein bleibt Pause.
  const WORT_TASTEN = { f: "Fixture", g: "Group", t: "Thru", "@": "At", "+": "+", "-": "-" };
  const zeileTippen = (ereignis) => {
    if (ereignis.target.closest?.("input, textarea, select, [contenteditable]") || ereignis.metaKey || ereignis.ctrlKey) return;
    if (document.querySelector(".fx-auswahl, .fx-einst") || !$(".ap-hilfe").hidden) return;
    const k = ereignis.key;
    if (ereignis.altKey && k !== "@") return;
    let text = befehlText();
    const wort = k.toLowerCase() === "p" ? (ereignis.shiftKey ? "Preset" : undefined)        // Feststelltaste: P bleibt Pause
      : WORT_TASTEN[k] ?? (k.length === 1 ? WORT_TASTEN[k.toLowerCase()] : undefined);
    if (wort && !ereignis.repeat) {
      text = text.replace(/\s+$/, "");
      befehlTextSetzen((text ? text + " " : "") + wort + " ");
    } else if (/^[0-9.]$/.test(k)) {
      befehlTextSetzen(text + k);
    } else if (k === "Enter" && text.trim()) {
      befehlBitte();
    } else if (k === "Backspace" && text) {
      befehlTextSetzen(/\s$/.test(text) ? text.replace(/\S+\s+$/, "") : text.slice(0, -1));
    } else if (k === "Escape" && text && !ctx.modus && leiste.hidden) {
      befehlTextSetzen("");
    } else return;
    ereignis.preventDefault();
    ereignis.stopPropagation();
  };
  document.addEventListener("keydown", zeileTippen, true);

  // Befehlszeile unten (befehl.js): Verlauf und neuer Stand
  const nachBefehl = (ereignis) => {
    const { text, antwort, fehler } = ereignis.detail ?? {};
    if (!text) return;
    ctx.verlauf.push({ text, antwort: antwort ?? "", fehler: Boolean(fehler), zeit: new Date() });
    ctx.verlauf.splice(0, Math.max(0, ctx.verlauf.length - 200));
    ctx.melden("verlauf");
    Promise.all([ctx.sequenzenLaden(), ctx.poolsLaden()]).catch(() => {});
    ctx.sheetStand++;
    ctx.melden("sheet");
  };
  const pultGeaendert = (ereignis) => { if (ereignis.detail) ctx.pultAnnehmen(ereignis.detail); };
  document.addEventListener("befehl-ausgefuehrt", nachBefehl);
  document.addEventListener("pult-geaendert", pultGeaendert);
  const abfangenAus = befehleAbfangen((text) => feldBefehl(ctx, text));   // Store View, View 3, Edit Phaser 2
  ctx.befehlszeileSetzen = (text) => {
    const eingabe = document.getElementById("befehl");
    if (!eingabe) return;
    eingabe.value = text;
    eingabe.focus();
  };

  // --- Ereignisse an die Leisten -------------------------------------------------------------------

  let letzte = 0;
  const abmelden = ctx.an((art) => {
    if (art === "pools") viewsZeigen();
    if (art === "modus") { tastenZeigen(); viewsZeigen(); }
    if (art === "live" && performance.now() - letzte < 200) return;
    letzte = performance.now();
    if (art === "pult" || art === "live" || art === "info") {
      tastenZeigen();
      regler.zeigen();
      auswahlZeigen();
      if (!hilfeGeprueft && ctx.pult?.einstellungen) {
        hilfeGeprueft = true;
        if (!ctx.pult.einstellungen.hilfe_gesehen) hilfeZeigen(true);
      }
    }
  });

  // --- Start ------------------------------------------------------------------------------------------

  let beendet = false;
  (async () => {
    await Promise.all([ctx.infoLaden(), ctx.poolsLaden(), ctx.sequenzenLaden()]);
    if (beendet) return;
    const { ansicht } = await api(ANSICHT);
    if (beendet) return;
    if (ansicht?.fenster) {
      ctx.viewNr = ansicht.nr ?? null;
      feld.laden(ansicht.fenster);
    } else {
      // Neuer Bildschirm: die View aus ?start=… (zum Beispiel „Phaser“ am iPad), sonst die erste aus dem Pool
      const views = ctx.pools?.pools?.view ?? [];
      const erste = views.find((v) => START_VIEW && v.name.toLowerCase() === START_VIEW.toLowerCase()) ?? views[0];
      if (erste) await ctx.viewLaden(erste.nr);
    }
    viewsZeigen();
    tastenZeigen();
  })().catch((fehler) => console.error(fehler));

  return () => {
    beendet = true;
    if (speichernUhr) { clearTimeout(speichernUhr); senden(ANSICHT, { fenster: feld.stand(), nr: ctx.viewNr }).catch(() => {}); }
    abmelden();
    ctx.abmelden();
    feld.abbauen();
    document.removeEventListener("keydown", tasten);
    document.removeEventListener("keydown", zeileTippen, true);
    document.removeEventListener("befehl-ausgefuehrt", nachBefehl);
    document.removeEventListener("pult-geaendert", pultGeaendert);
    abfangenAus();
    document.body.classList.remove("mit-pult");
    const zeile = document.getElementById("modus-hinweis");
    if (zeile) zeile.textContent = "";
  };
}
