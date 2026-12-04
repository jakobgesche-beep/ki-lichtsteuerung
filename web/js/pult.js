// View "Pult": alles auf einem Bildschirm, aufgebaut wie ein großes Lichtpult (grandMA-Stil, nur kleiner).
//
//   oben links    Pools: Gruppen, Geräte, Sequenzen. Klick wählt aus (gelb), rot = steht im Programmer.
//   darunter      Feature-Leiste: Dimmer, Position, Farbe, Gobo, Strahl, Effekt, jeweils mit Presets
//                 und darunter immer die Drehregler (Dimmer, Pan, Tilt, Farbton, Sättigung, Strobo: ziehen/scrollen)
//   Mitte         Bühne (live oder Vorschau) und die Cue-Liste des gewählten Faders (Sequence Sheet)
//   rechts        Licht-Chat: beschreiben, was man will, Vorschau ansehen, auf einen Fader legen
//   unten         Tasten wie am Pult und 10 Fader pro Seite, rechts Seiten und Grand Master
//
// Tasten wie am Pult: erst die Taste, dann das Ziel antippen.
//   Store → Fader            Programmer als neuen Cue speichern (leerer Fader: neue Sequenz). Danach erscheint
//                            eine Leiste: Name und Zeit direkt eintippen (blockiert nichts).
//   Store → Cue in der Liste vorhandener Cue: Zusammenführen / Überschreiben / Davor einfügen
//   Update → Fader           Programmer in den laufenden Cue einarbeiten
//   Assign → Sequenz/Gruppe/Tempo → Fader
//   Delete → Fader / Sequenz / Cue      Label → Fader      Edit → Fader (Cue-Liste bearbeiten)
//   Oops (Rückgängig), Clear (Auswahl und Programmer, ein Druck), Highlight, Blind
//
// Werte-Ansicht (Reiter „Werte“ neben der Cue-Liste, wie das Fixture Sheet am grandMA): jedes Gerät mit
// Dimmer, Farbe, Position und darunter, woher der Wert kommt (Programmer, Fader n, Automatik, Not-Taste …).
import { api, senden, t, meldung } from "./api.js";
import { Buehne3D } from "./buehne3d.js";
import { abonnieren } from "./verbindung.js";
import { executorLeiste } from "./executoren.js";
import { lichtChat } from "./chat.js";
import { drehreglerLeiste } from "./drehregler.js";

const FARBEN = {
  rot: "#ff0000", gruen: "#00ff00", blau: "#0000ff", weiss: "#ffffff", warmweiss: "#ffd9a0", gold: "#ffb030",
  orange: "#ff8000", gelb: "#ffff00", pink: "#ff00a0", lila: "#8000ff", cyan: "#00ffff", hellblau: "#80c0ff",
};
const FARB_NAMEN = { gruen: "Grün", weiss: "Weiß", warmweiss: "Warmweiß", hellblau: "Hellblau" };
const BEWEGUNG = ["kreis", "acht", "schwenk", "nicken", "publikum", "ballyhoo", "faecher", "kreuzen"];
const EBENEN = { "": "automatisch", buehne: "Bühnenboden", publikum: "über das Publikum", raum: "hoch in den Raum" };
const PRESET_ARTEN = ["dimmer", "position", "farbe", "gobo", "strahl"];
const FEATURES = [["dimmer", "Dimmer"], ["position", "Position"], ["farbe", "Farbe"], ["gobo", "Gobo"],
  ["strahl", "Strahl"], ["effekt", "Effekt"]];
const TASTEN = [
  ["store", "Store"], ["update", "Update"], ["assign", "Assign"], ["delete", "Delete"], ["label", "Label"],
  ["edit", "Edit"], ["oops", "Oops"], ["clear", "Clear"], ["highlight", "Highlight"], ["blind", "Blind"],
];
const AUSLOESER = { go: "Go", folgen: "Folgen", zeit: "Zeit" };
// Tastenkürzel im Pult (nicht B, W, P, S, D: das sind Not-Tasten und Drop; Ziffern gehen in die Befehlszeile)
const KUERZEL = { store: "r", update: "u", assign: "a", delete: "x", label: "n", edit: "e", oops: "z", clear: "c",
  highlight: "h", blind: "v" };
const HINWEIS = {
  store: "Store: Fader antippen (leerer Fader = neue Sequenz), eine Sequenz im Pool oder einen Cue in der Liste.",
  update: "Update: Fader antippen. Der Programmer kommt in den laufenden Cue.",
  assign: "Assign: erst Sequenz, Gruppe oder Tempo antippen, dann den Fader.",
  delete: "Delete: Fader (wird frei), Sequenz im Pool oder Cue in der Liste antippen.",
  label: "Label: Fader antippen, dann unten den Namen eintippen.",
  edit: "Edit: Fader antippen. Seine Cue-Liste lässt sich dann bearbeiten.",
};

const prozent = (w) => `${Math.round(w * 100)}`;
const farbName = (f) => FARB_NAMEN[f] ?? (f.charAt(0).toUpperCase() + f.slice(1));
const rgb = ([r, g, b], hell = 1) => `rgb(${r * hell * 255},${g * hell * 255},${b * hell * 255})`;
const hex = (zahl) => Math.round(zahl).toString(16).padStart(2, "0");

export function pultSeite(wurzel) {
  wurzel.innerHTML = `
    <div class="pultplatz" id="platz">
      <div class="pp-oben">
        <div class="pp-links">
          <section class="fenster pp-pools">
            <div class="pool-zeile"><span class="pool-titel" title="Klick: nur diese Gruppe · ⇧-Klick: dazu oder weg">Gruppen <span class="leise">⇧ = dazu</span></span><div class="pool klein" id="gruppen"></div></div>
            <div class="pool-zeile"><span class="pool-titel">Geräte <span class="leise" id="auswahl-text"></span></span><div class="pool klein" id="geraete"></div></div>
            <div class="pool-zeile"><span class="pool-titel">Sequenzen</span><div class="pool klein" id="sequenzen"></div></div>
          </section>
          <section class="fenster pp-feature">
            <header><span class="feature-reiter" id="features"></span>
              <span class="leise" id="feature-hinweis"></span></header>
            <div class="inhalt" id="feature"></div>
            <div class="drehregler" id="drehregler"></div>
          </section>
        </div>
        <div class="pp-mitte">
          <section class="fenster pp-buehne"><header><span id="buehne-titel">Bühne live</span>
              <span class="zeile"><span class="leise" id="programmer-text"></span></span></header>
            <div class="drei-d pp-drei" id="drei"></div></section>
          <section class="fenster pp-sheet"><header><span class="zeile"><span class="feature-reiter sheet-reiter">
                <button data-sheet-art="cues" title="Cue-Liste des gewählten Faders">Cues</button>
                <button data-sheet-art="werte" title="Werte-Ansicht: Was macht jedes Gerät gerade, und warum?">Werte</button></span>
              <span id="sheet-titel">Cue-Liste</span></span>
              <span class="leise" id="sheet-hinweis">Klick = Goto</span></header>
            <div class="inhalt tabelle-huelle" id="sheet"></div></section>
        </div>
        <section class="fenster pp-chat" id="chat-fenster"></section>
      </div>
      <div class="pp-tasten" id="tasten"></div>
      <div class="pp-fader" id="fader"></div>
      <section class="pp-hilfe" id="hilfe" hidden>
        <header><b>So baut man einen Cue</b><button class="klein" data-hilfe-zu>Schließen</button></header>
        <ol class="hilfe-schritte">
          <li><b>1 Gruppe</b><span>oben antippen (⇧ = dazu)</span></li>
          <li><b>2 Wert</b><span>Dimmer, Farbe, Position – oder Drehregler ziehen</span></li>
          <li><b>3 Store</b><span>Taste Store oder R</span></li>
          <li><b>4 Fader</b><span>Fader-Kopf antippen (leer = neue Sequenz)</span></li>
          <li><b>5 Go</b><span>Go+ am Fader oder Leertaste</span></li>
        </ol>
        <p>Danach erscheint unten eine Leiste: Name und Zeit eintippen. Der Programmer ist wieder leer.
          Noch ein Cue? Wieder 1 bis 4 – er kommt hinten dran. Fertig? Die Cue-Liste zeigt alles, „Bearbeiten“ ändert Nummer, Zeit, Verzögerung, Auslöser.</p>
        <div class="hilfe-spalten">
          <div><b>Tasten</b>
            <p>R Store · U Update · A Assign · X Delete · N Label · E Edit<br>Z Oops (⌘Z) · C Clear · H Highlight · V Blind<br>
              Leertaste / → Go · ← Go− · Esc bricht ab<br><span class="leise">Not-Tasten immer: B Blackout · W Warmweiß · P Pause · S Strobo aus</span></p></div>
          <div><b>Befehlszeile</b> <span class="leise">(Ziffer oder Enter springt hinein)</span>
            <p><code>Gruppe Spots auf 80 Farbe Rot</code><br><code>Store Exec 5 Cue 2.5 Fade 3</code><br>
              <code>At +10</code> · <code>Copy Cue 3 At 5</code> · <code>Goto Cue 2</code></p></div>
          <div><b>Gut zu wissen</b>
            <p>Rechtsklick auf einen Fader-Kopf: Name, Farbe, Fader-Funktion, Tasten.<br>
              Reiter „Werte“: woher jeder Wert kommt.<br>Clear blinkt rot: Der Programmer liegt über allem.</p></div>
        </div>
      </section>
    </div>`;

  const feld = (id) => wurzel.querySelector("#" + id);
  const zuletzt = new Map();
  const html = (id, inhalt) => {
    if (zuletzt.get(id) === inhalt) return;
    zuletzt.set(id, inhalt);
    feld(id).innerHTML = inhalt;
  };
  let info = null;
  let pult = null;
  let live = null;
  let pool = [];
  let buehne = null;
  let beendet = false;
  let feature = "dimmer";
  let modus = null;              // gedrückte Pult-Taste, die auf ein Ziel wartet
  let assignQuelle = null;       // bei Assign: was zugewiesen wird
  let sheetSequenz = null;       // diese Sequenz zeigt die Cue-Liste (sonst die des gewählten Faders)
  let sheetBearbeiten = false;
  let sheetDaten = null;
  let sheetStand = "";
  let sheetArt = "cues";          // cues: Cue-Liste · werte: Werte-Ansicht
  try { if (localStorage.getItem("pult-sheet-art") === "werte") sheetArt = "werte"; } catch { /* egal */ }
  let werteHolen = 0;             // wann die Werte zuletzt geholt wurden
  let werteUnterwegs = false;
  wurzel.querySelectorAll("[data-sheet-art]").forEach((b) => b.classList.toggle("an", b.dataset.sheetArt === sheetArt));

  // --- Tasten wie am Pult -------------------------------------------------------

  feld("tasten").innerHTML = TASTEN.map(([id, text]) =>
    `<button data-pulttaste="${id}" title="Taste ${KUERZEL[id].toUpperCase()}${id === "oops" ? " oder ⌘Z" : ""}">${text}<kbd>${KUERZEL[id].toUpperCase()}</kbd></button>`).join("")
    + `<span class="pp-modus" id="modus-text"></span>
      <label class="schalter klein pp-schalter" title="Nach Store ist der Programmer wieder leer (wie am grandMA)">
        <input type="checkbox" id="store-leeren"> Clear nach Store</label>
      <button class="pp-hilfe-knopf" data-hilfe title="Kurze Anleitung: so baut man einen Cue">?</button>
      <div class="pp-leiste" id="leiste" hidden></div>`;

  // --- Leiste unter den Tasten: nach Store Name/Zeit, Store-Frage, Label. Blockiert nichts. ---------------

  let leisteZu = null;
  function leisteZeigen(inhalt, { lange = false } = {}) {
    const leiste = feld("leiste");
    leiste.innerHTML = inhalt;
    leiste.hidden = false;
    clearTimeout(leisteZu);
    if (!lange) leisteZu = setTimeout(() => { if (!leiste.contains(document.activeElement)) leisteSchliessen(); }, 15000);
  }
  function leisteSchliessen() {
    clearTimeout(leisteZu);
    feld("leiste").hidden = true;
    feld("leiste").innerHTML = "";
  }

  function nachStore(antwort, wo) {
    if (antwort.status) pultAnnehmen(antwort.status);
    poolLaden();
    sheetStand = "";
    const c = antwort.cue;
    leisteZeigen(`<b>Gespeichert:</b> ${t(wo)} · „${t(antwort.sequenz)}“ · Cue ${t(String(antwort.nr))}
      <label>Name <input data-leiste-name value="${t(c.name)}" data-sequenz="${t(antwort.sequenz)}" data-stelle="${antwort.index + 1}"></label>
      <label>Zeit <input data-leiste-zeit type="number" min="0" max="600" step="0.5" value="${c.zeit_s ?? 0}"> s</label>
      <button class="klein" data-leiste-oops>Rückgängig</button>
      <button class="klein" data-leiste-zu title="Leiste schließen">×</button>`);
    const name = feld("leiste").querySelector("[data-leiste-name]");
    name.select();
  }

  async function storeFrage(ziel, nr) {
    // Store auf einen vorhandenen Cue: kurz fragen, wie (ohne Fenster, das alles blockiert)
    leisteZeigen(`<b>Cue ${t(String(nr))} gibt es schon.</b>
      <button data-store-art="zusammenfuehren">Zusammenführen</button>
      <button data-store-art="ueberschreiben">Überschreiben</button>
      <button data-store-art="einfuegen">Davor einfügen</button>
      <button class="klein" data-leiste-zu>Abbrechen</button>`, { lange: true });
    feld("leiste").dataset.ziel = JSON.stringify({ ...ziel, nr });
  }

  async function store(ziel, wo, art = null) {
    try {
      const antwort = await senden("/speichern", art ? { ...ziel, art } : ziel);
      nachStore(antwort, wo);
    } catch (fehler) {
      const frage = fehler.inhalt?.store_frage;
      if (frage) return storeFrage(ziel, frage.nr);
    }
  }

  feld("leiste").addEventListener("click", async (ereignis) => {
    const k = ereignis.target.closest("button");
    if (!k) return;
    try {
      if (k.dataset.leisteZu !== undefined) return leisteSchliessen();
      if (k.dataset.leisteOops !== undefined) {
        const antwort = await senden("/oops");
        pultAnnehmen(antwort.status);
        meldungLeise(antwort.antwort);
        poolLaden();
        sheetStand = "";
        return leisteSchliessen();
      }
      if (k.dataset.storeArt) {
        const ziel = JSON.parse(feld("leiste").dataset.ziel || "{}");
        return store(ziel, ziel.fader ? `Fader ${ziel.fader}` : "Cue-Liste", k.dataset.storeArt);
      }
      if (k.dataset.labelOk !== undefined) {
        const eingabe = feld("leiste").querySelector("[data-label-name]");
        pultAnnehmen(await senden(`/executor/${eingabe.dataset.nr}/label`, { label: eingabe.value }));
        return leisteSchliessen();
      }
    } catch { /* Meldung kam schon */ }
  });
  feld("leiste").addEventListener("change", async (ereignis) => {
    const e = ereignis.target;
    const name = feld("leiste").querySelector("[data-leiste-name]");
    if (!name || !e.matches("[data-leiste-name], [data-leiste-zeit]")) return;
    const felder = e.matches("[data-leiste-name]") ? { name: e.value } : { zeit_s: Number(e.value) };
    try {
      await senden(`/sequenzen/${encodeURIComponent(name.dataset.sequenz)}/cue/${name.dataset.stelle}/aendern`, felder);
      sheetStand = "";
    } catch { /* Meldung kam schon */ }
  });
  feld("leiste").addEventListener("keydown", (ereignis) => {
    if (ereignis.key === "Enter") {
      ereignis.target.dispatchEvent(new Event("change", { bubbles: true }));
      if (ereignis.target.matches("[data-label-name]")) feld("leiste").querySelector("[data-label-ok]")?.click();
      else if (ereignis.target.matches("[data-leiste-name]")) feld("leiste").querySelector("[data-leiste-zeit]")?.select();
      else leisteSchliessen();
      ereignis.preventDefault();
    }
    if (ereignis.key === "Escape") { leisteSchliessen(); ereignis.stopPropagation(); }
  });
  feld("store-leeren").addEventListener("change", (ereignis) => {
    senden("/pult/einstellungen", { store_leeren: ereignis.target.checked }).then(pultAnnehmen).catch(() => {});
  });

  function modusSetzen(neu) {
    modus = neu;
    assignQuelle = null;
    wurzel.querySelectorAll("[data-pulttaste]").forEach((k) => k.classList.toggle("wartet", k.dataset.pulttaste === modus));
    feld("platz").classList.toggle("zielwahl", Boolean(modus));
    feld("modus-text").textContent = modus ? HINWEIS[modus] + "  (Esc = abbrechen)" : "";
    const befehl = document.getElementById("befehl");
    if (befehl) befehl.placeholder = modus ? HINWEIS[modus] : "zum Beispiel: Gruppe Spots auf 80 Farbe Rot";
  }

  async function befehl(text) {
    const antwort = await senden("/befehl", { text, sequenz: sheetSequenz });
    if (antwort.status) pultAnnehmen(antwort.status);
    const zeile = document.getElementById("antwort");
    if (zeile) { zeile.textContent = antwort.antwort; zeile.classList.remove("fehler"); }
    return antwort;
  }

  async function pultTaste(id) {
    if (["store", "update", "assign", "delete", "label", "edit"].includes(id)) {
      return modusSetzen(modus === id ? null : id);
    }
    modusSetzen(null);
    if (id === "oops") {
      const antwort = await senden("/oops");
      pultAnnehmen(antwort.status);
      meldungLeise(antwort.antwort);
      poolLaden();
      sheetStand = "";
    } else if (id === "clear") {
      await befehl("Clear");
    } else if (id === "highlight") {
      pultAnnehmen(await senden("/highlight", { an: !pult?.highlight }));
    } else if (id === "blind") {
      pultAnnehmen(await senden("/programmer/blind", { an: !pult?.blind }));
    }
  }

  function meldungLeise(text) {
    const zeile = document.getElementById("antwort");
    if (zeile) { zeile.textContent = text; zeile.classList.remove("fehler"); }
  }

  // Ein Fader wurde angetippt, während eine Taste wartet. true heißt: Klick ist verbraucht.
  function faderZiel(nummer) {
    if (!modus) return false;
    const aktion = modus;
    const executor = pult?.executoren[nummer - 1];
    modusSetzen(null);
    (async () => {
      if (aktion === "store") {
        sheetSequenz = null;
        await store({ fader: nummer }, `Fader ${nummer}`);
      } else if (aktion === "update") {
        const antwort = await senden(`/executor/${nummer}/update`);
        pultAnnehmen(antwort.status);
        meldungLeise(`Update: ${antwort.sequenz}`);
        sheetStand = "";
      } else if (aktion === "assign") {
        meldung("Assign: zuerst eine Sequenz, Gruppe oder Tempo antippen, dann den Fader.");
      } else if (aktion === "delete") {
        if (!executor?.art) return;
        pultAnnehmen(await senden(`/executor/${nummer}/belegen`, {}));
        meldungLeise(`Fader ${nummer} ist frei (die Sequenz bleibt im Pool). Oops holt ihn zurück.`);
        poolLaden();
      } else if (aktion === "label") {
        if (!executor?.art) return meldung("Auf diesem Fader liegt nichts.");
        leisteZeigen(`<label><b>Name für Fader ${nummer}</b> <input data-label-name data-nr="${nummer}"
          value="${t(executor.label || executor.name || "")}"></label>
          <button data-label-ok>OK</button><button class="klein" data-leiste-zu>Abbrechen</button>`, { lange: true });
        feld("leiste").querySelector("[data-label-name]").select();
      } else if (aktion === "edit") {
        if (executor?.art !== "sequenz") return meldung("Edit geht auf einen Fader mit Sequenz.");
        await befehl(`Fader ${nummer}`);
        sheetSequenz = null;
        sheetBearbeiten = true;
        sheetStand = "";
      }
    })().catch(() => {});
    return true;
  }

  // Assign hat zwei Schritte: Quelle, dann Fader.
  function assignFader(nummer) {
    if (modus !== "assign" || !assignQuelle) return faderZiel(nummer);
    const quelle = assignQuelle;
    modusSetzen(null);
    senden(`/executor/${nummer}/belegen`, quelle).then((status) => {
      pultAnnehmen(status);
      meldungLeise(`Fader ${nummer}: ${quelle.sequenz ?? quelle.gruppe ?? "Tempo"}`);
      poolLaden();
    }).catch(() => {});
    return true;
  }

  const fader = executorLeiste(feld("fader"), { zielWahl: assignFader });

  // --- Pools --------------------------------------------------------------------

  const kachel = (nr, text, daten, klasse = "", stil = "", extra = "") =>
    `<button class="kachel ${klasse}" style="${stil}" ${Object.entries(daten).map(([k, v]) => `data-${k}="${t(v)}"`).join(" ")}>
      <span class="nr">${nr}</span>${t(text)}${extra}</button>`;

  const gewaehlt = () => info.geraete.filter((g) => pult.auswahl.includes(g.id));

  async function poolLaden() {
    pool = (await api("/sequenzen")).sequenzen;
    zuletzt.delete("sequenzen");
    poolsZeigen();
  }

  function poolsZeigen() {
    if (!info || !pult) return;
    const prog = pult.programmer.werte;
    html("gruppen", info.gruppen.map((g, i) => {
      const ids = info.geraete.filter((x) => x.gruppen.includes(g)).map((x) => x.id);
      const an = ids.length && ids.every((id) => pult.auswahl.includes(id));
      const quelle = modus === "assign" && assignQuelle?.gruppe === g;
      const eigen = (info.eigene_gruppen ?? []).includes(g);
      return kachel(i + 1, g, { gruppe: g }, `${an ? "gewaehlt" : ""} ${quelle ? "quelle" : ""} ${eigen ? "eigen" : ""}`);
    }).join("") + kachel("", "Alle", { alle: 1 }, info.geraete.every((g) => pult.auswahl.includes(g.id)) ? "gewaehlt" : "")
      + kachel("", "+ Gruppe", { "neue-gruppe": 1 }, "neu", "", `<span class="unten">Auswahl speichern</span>`));
    html("geraete", info.geraete.map((g) => kachel(g.nummer, g.name, { geraet: g.id },
      `${pult.auswahl.includes(g.id) ? "gewaehlt" : ""} ${prog[g.id] ? "programmer" : ""}`, "",
      `<span class="licht" data-licht="${t(g.id)}"></span>`)).join(""));
    for (const wert of live?.geraete ?? []) {
      const balken = feld("geraete").querySelector(`[data-licht="${wert.id}"]`);
      if (balken) balken.style.background = rgb(wert.farbe, Math.max(0.15, wert.hell));
    }
    const anzahl = gewaehlt().length;
    feld("auswahl-text").textContent = anzahl ? `${anzahl} gewählt` : "";
    const haupt = pult.haupt_info?.sequenz;
    html("sequenzen", pool.map((s, i) => kachel(i + 1, s.name, { sequenz: s.name },
      `${s.name === (sheetSequenz ?? haupt) ? "aktiv" : ""} ${modus === "assign" && assignQuelle?.sequenz === s.name ? "quelle" : ""}`, "",
      `<span class="unten">${s.song ? "♪ " : ""}${s.cues} Cues${s.fader.length ? " · F" + s.fader.join(",") : ""}</span>`)).join("")
      + kachel("", "Tempo-Fader", { tempo: 1 }, modus === "assign" && assignQuelle?.art === "tempo" ? "quelle" : "", "", `<span class="unten">für Effekte</span>`)
      + kachel("", "Automatik-Fader", { automatik: 1 }, modus === "assign" && assignQuelle?.art === "automatik" ? "quelle" : "", "", `<span class="unten">Musik-Licht</span>`));
    const titel = pult.blind ? "Vorschau (Blind)" : live?.chat_vorschau ? "Vorschau Licht-Chat" : "Bühne live";
    if (feld("buehne-titel").textContent !== titel) feld("buehne-titel").textContent = titel;
    feld("buehne-titel").classList.toggle("vorschau-titel", titel !== "Bühne live");
    const progAnzahl = Object.keys(prog).length + pult.programmer.effekte.length;
    wurzel.querySelector('[data-pulttaste="clear"]')?.classList.toggle("voll", progAnzahl > 0);
    const leeren = feld("store-leeren");
    if (pult.einstellungen && document.activeElement !== leeren) leeren.checked = pult.einstellungen.store_leeren;
    const progText = progAnzahl ? `Programmer: ${Object.keys(prog).length} Geräte${pult.programmer.effekte.length ? `, ${pult.programmer.effekte.length} Effekte` : ""}` : "Programmer leer";
    if (feld("programmer-text").textContent !== progText) feld("programmer-text").textContent = progText;
    feld("programmer-text").classList.toggle("prog-an", progAnzahl > 0);
    wurzel.querySelector('[data-pulttaste="highlight"]').classList.toggle("an", pult.highlight);
    wurzel.querySelector('[data-pulttaste="blind"]').classList.toggle("an", pult.blind);
    wurzel.querySelector('[data-pulttaste="oops"]').disabled = !pult.oops;
  }

  // --- Feature-Leiste: Presets und Encoder für die Auswahl ---------------------------

  html("features", FEATURES.map(([id, text]) => `<button data-feature="${id}" class="${id === feature ? "an" : ""}">${text}</button>`).join(""));

  function erster() {
    return gewaehlt()[0];
  }

  function encoder(id, text, min, max, wert, schritt = 1, einheit = "") {
    return `<label class="enc">${text} <span class="wert" id="w-${id}">${wert == null ? "–" : wert + einheit}</span>
      <input type="range" id="e-${id}" min="${min}" max="${max}" step="${schritt}" value="${wert ?? (min < 0 ? 0 : max)}"></label>`;
  }

  function featureZeigen(neu = false) {
    if (!info || !pult) return;
    const g = erster();
    const prog = g ? pult.programmer.werte[g.id] ?? {} : {};
    const geraete = gewaehlt();
    const beweglich = geraete.some((x) => x.beweglich);
    let inhalt = "";
    let hinweis = geraete.length ? "" : "Erst Geräte oder eine Gruppe wählen";
    if (feature === "dimmer") {
      inhalt = `<div class="feature-zeile">
        ${[0, 25, 50, 75, 100].map((w) => `<button class="kachel mini" data-dimmer="${w}">${w === 100 ? "Voll" : w === 0 ? "Aus" : w + " %"}</button>`).join("")}
        <span class="leise">Fein: Drehregler „Dimmer“ unten</span></div>`;
    } else if (feature === "position") {
      if (geraete.length && !beweglich) hinweis = "Die gewählten Geräte bewegen sich nicht";
      inhalt = `<div class="feature-zeile">
        <canvas id="grundriss" width="300" height="150" title="Tippen: Köpfe zeigen dorthin (Kopfhöhe)"></canvas>
        <div class="feature-spalte"><div class="pool klein">${info.positionen.map((p, i) => kachel(i + 1, p, { position: p },
          prog.position === p ? "gewaehlt" : "")).join("")}</div>
        <span class="leise">Pan/Tilt: Drehregler unten</span></div></div>`;
    } else if (feature === "farbe") {
      const farbe = typeof prog.farbe === "string" ? prog.farbe : null;
      const mix = farbe?.startsWith("#") ? [1, 3, 5].map((i) => parseInt(farbe.slice(i, i + 2), 16)) : [255, 255, 255];
      inhalt = `<div class="feature-zeile"><div class="pool farben">${info.farben.map((f, i) =>
        kachel(i + 1, farbName(f), { farbe: f }, `farbe ${farbe === f ? "gewaehlt" : ""}`, `background:${FARBEN[f] ?? "#888"}`)).join("")}</div>
        <div class="feature-spalte mischer"><span class="leise">Mischen</span>
          ${["R", "G", "B"].map((k, i) => encoder("mix-" + k, k, 0, 255, mix[i])).join("")}
          <span class="mischfarbe" id="mischfarbe" style="background:rgb(${mix.join(",")})"></span></div></div>`;
    } else if (feature === "gobo") {
      const gobos = [...new Set(geraete.flatMap((x) => x.gobos))]
        .sort((a, b) => (a === "Offen" ? -1 : b === "Offen" ? 1 : a.localeCompare(b, "de", { numeric: true })));
      if (geraete.length && !gobos.length) hinweis = "Die gewählten Geräte haben kein Goborad";
      inhalt = `<div class="feature-zeile"><div class="pool klein">${gobos.map((x, i) => kachel(i + 1, x, { gobo: x },
        prog.gobo === x ? "gewaehlt" : "")).join("")}</div>
        ${encoder("drehung", "Gobo-Drehung", -100, 100, prog.gobo_drehung == null ? null : Math.round(prog.gobo_drehung * 100), 1, " %")}</div>`;
    } else if (feature === "strahl") {
      inhalt = `<div class="feature-zeile">
        ${[0, 1, 2, 3].map((w) => `<button class="kachel mini ${prog.strobo_hz === w ? "gewaehlt" : ""}" data-strobo="${w}">${w ? w + " /s" : "Strobo aus"}</button>`).join("")}
        <p class="leise">Die Strobo-Grenze aus der Sicherheit gilt immer. Strobo aus (Taste S) hat Vorrang.</p></div>`;
    } else if (feature === "effekt") {
      inhalt = `<div class="feature-zeile"><div class="pool klein">${Object.entries(info.effekte).map(([art, text], i) =>
        kachel(i + 1, text, { effekt: art }, pult.programmer.effekte.some((e) => e.art === art) ? "aktiv" : "",
          !beweglich && BEWEGUNG.includes(art) ? "opacity:.35" : "")).join("")}</div>
        <div class="feature-spalte">
          ${encoder("groesse", "Größe", 5, 100, 50, 1, " %")}${encoder("verteilung", "Versatz", 0, 100, 50, 1, " %")}
          <div class="enc-raster"><label class="enc">Beats pro Runde <select id="e-beats">${[1, 2, 4, 8, 16].map((b) => `<option ${b === 4 ? "selected" : ""}>${b}</option>`).join("")}</select></label>
          <label class="enc">Tempo <select id="e-tempo"><option value="musik">wie die Musik</option><option>60</option><option>90</option><option>120</option><option>140</option></select></label>
          <label class="enc" title="Wo die Köpfe hinzeigen. Automatisch: Kreis, Acht, Schwenk, Nicken auf der Bühne; Publikum, Ballyhoo, Fächer, Kreuzen über die Köpfe">Wo <select id="e-ebene">${Object.entries(EBENEN).map(([id, name]) => `<option value="${id}">${name}</option>`).join("")}</select></label>
          <label class="enc" title="Wie weit die Köpfe über die Breite verteilt sind – jeder Kopf mit eigenem Weg, wie an der grandMA">Fächer <select id="e-faecher"><option value="">automatisch</option>${[0, 25, 50, 75, 100].map((f) => `<option value="${f}">${f} %</option>`).join("")}</select></label></div>
        </div>
        <div class="feature-spalte" id="laufende">${pult.programmer.effekte.map((e, i) =>
          `<div class="zeile laufend">${t(info.effekte[e.art])}${e.ebene ? " · " + t(EBENEN[e.ebene] ?? e.ebene) : ""} · ${t(e.ziel.gruppe ?? e.ziel.geraete.length + " Geräte")}
           <button class="klein" data-effekt-weg="${i}">Stopp</button></div>`).join("")}</div></div>`;
    }
    if (PRESET_ARTEN.includes(feature)) {
      const eigene = (pult.presets ?? []).filter((p) => p.art === feature);
      inhalt += `<div class="feature-zeile eigene-presets"><span class="leise">Eigene Presets:</span>
        ${eigene.map((p) => kachel("", p.name, { preset: p.nummer }, "mini eigen")).join("") || `<span class="leise">noch keine</span>`}
        <button class="klein" data-preset-neu="${feature}" title="Die Werte im Programmer unter einem Namen speichern">+ Als Preset speichern</button></div>`;
    }
    const sig = JSON.stringify([feature, pult.auswahl, prog, pult.programmer.effekte.map((e) => e.art), pult.presets]);
    if (!neu && feld("feature").dataset.sig === sig) return;
    if (feld("feature").contains(document.activeElement) && document.activeElement.type === "range") return;
    feld("feature").dataset.sig = sig;
    feld("feature").innerHTML = inhalt;
    feld("feature-hinweis").textContent = hinweis;
    if (feature === "position") grundrissZeichnen();
  }

  async function setzen(werte) {
    if (!pult.auswahl.length) return meldung("Zuerst Geräte oder eine Gruppe wählen.");
    pultAnnehmen(await senden("/programmer/werte", { werte }));
  }

  // Grundriss von oben, Publikum unten. Tippen setzt die Position auf Kopfhöhe.
  function masstab() {
    const m = info.aufbau.buehne;
    return Math.min(280 / m.breite_m, 110 / m.tiefe_m);
  }
  const zuPixel = (x, y) => [150 + x * masstab(), 10 + (info.aufbau.buehne.tiefe_m - y) * masstab()];
  const ausPixel = (px, py) => ({ x: (px - 150) / masstab(), y: info.aufbau.buehne.tiefe_m - (py - 10) / masstab() });
  function grundrissZeichnen() {
    const leinwand = feld("grundriss");
    if (!leinwand || !info.aufbau) return;
    const z = leinwand.getContext("2d");
    const m = info.aufbau.buehne;
    z.fillStyle = "#070708"; z.fillRect(0, 0, leinwand.width, leinwand.height);
    const [px, py] = zuPixel(-m.breite_m / 2, m.tiefe_m);
    const [qx, qy] = zuPixel(m.breite_m / 2, 0);
    z.fillStyle = "#2a2c30"; z.fillRect(px, py, qx - px, qy - py);
    z.fillStyle = "rgba(200,55,45,.25)"; z.fillRect(0, qy + 6, leinwand.width, leinwand.height - qy - 6);
    z.fillStyle = "#8d9196"; z.font = "10px sans-serif"; z.fillText("PUBLIKUM", 6, leinwand.height - 4);
    for (const [name, p] of Object.entries(info.aufbau.positionen)) {
      const [x, y] = zuPixel(p.x, p.y);
      z.fillStyle = "#f2c200"; z.beginPath(); z.arc(x, y, 3, 0, 7); z.fill();
      z.fillStyle = "#e3e3e3"; z.fillText(name, x + 5, y - 4);
    }
  }

  // --- Cue-Liste (Sequence Sheet) ------------------------------------------------------

  // --- Werte-Ansicht: woher kommt welcher Wert? -------------------------------------------------

  const QUELL_KLASSE = (q) => q === "Programmer" ? "q-prog" : q === "Automatik" ? "q-auto"
    : q.startsWith("Not-Taste") ? "q-not" : q.startsWith("Fader") || q.startsWith("Song") ? "q-fader" : "q-sonst";
  const quelle = (q) => q ? `<small class="quelle ${QUELL_KLASSE(q)}">${t(q)}</small>` : `<small class="quelle leise">–</small>`;

  async function werteZeigen() {
    feld("sheet-titel").textContent = "Werte";
    feld("sheet-hinweis").textContent = "Klick = Gerät wählen · ⇧ = dazu";
    if (werteUnterwegs || performance.now() - werteHolen < 450) return;
    werteUnterwegs = true;
    let daten;
    try { daten = await api("/werte"); } catch { return; } finally { werteUnterwegs = false; werteHolen = performance.now(); }
    if (sheetArt !== "werte" || beendet) return;
    const faehig = new Map((info?.geraete ?? []).map((g) => [g.id, g]));
    const zeilen = daten.geraete.map((g) => {
      const f = faehig.get(g.id) ?? {};
      const q = g.quelle;
      const dimmer = f.dimmer === false ? `<td class="leise">–</td>`
        : `<td><span class="wert-balken"><i style="width:${Math.round(g.helligkeit * 100)}%"></i></span>${prozent(g.helligkeit)} %
            ${quelle(q.helligkeit)}${g.gedimmt.map((x) => `<small class="quelle q-dimm">↓ ${t(x)}</small>`).join("")}</td>`;
      const farbe = !f.farbe ? `<td class="leise">–</td>`
        : `<td>${g.farbe ? `<span class="wert-farbe" style="background:${g.farbe}"></span>${t(g.farbname ? farbName(g.farbname) : g.farbe)}` : `<span class="leise">keine</span>`}
            ${quelle(q.farbe)}</td>`;
      const position = !f.beweglich ? `<td class="leise">–</td>`
        : `<td>${g.pan === null ? `<span class="leise">frei</span>` : `${g.pan}° / ${g.tilt}°`}${quelle(q.position)}</td>`;
      const extra = [g.gobo && g.gobo !== "Offen" ? `Gobo ${t(g.gobo)}` : "", g.strobo_hz > 0 ? `Strobo ${g.strobo_hz} Hz` : ""].filter(Boolean);
      return `<tr data-werte-geraet="${t(g.id)}" class="${g.gewaehlt ? "gewaehlt" : ""}">
        <td class="${g.programmer ? "prog" : ""}">${t(g.name)}</td>${dimmer}${farbe}${position}
        <td>${extra.length ? extra.join(" · ") : `<span class="leise">–</span>`}${extra.length ? quelle(q.gobo ?? q.strobo) : ""}</td></tr>`;
    }).join("");
    html("sheet", `${daten.hinweise.map((h) => `<p class="werte-hinweis">${t(h)}</p>`).join("")}
      <table class="cueliste werte-tabelle"><tr><th>Gerät</th><th>Dimmer</th><th>Farbe</th><th>Position (Pan/Tilt)</th><th>Gobo / Strobo</th></tr>
      ${zeilen}</table>`);
  }

  function sheetArtSetzen(art) {
    sheetArt = art;
    try { localStorage.setItem("pult-sheet-art", art); } catch { /* egal */ }
    wurzel.querySelectorAll("[data-sheet-art]").forEach((b) => b.classList.toggle("an", b.dataset.sheetArt === art));
    sheetStand = "";
    zuletzt.delete("sheet");
    werteHolen = 0;
    sheetZeigen();
  }

  async function sheetZeigen() {
    if (!pult) return;
    if (sheetArt === "werte" && modus !== "store") return werteZeigen();
    const haupt = pult.haupt_info;
    const name = sheetSequenz ?? haupt?.sequenz;
    const index = !sheetSequenz || sheetSequenz === haupt?.sequenz ? haupt?.index ?? -1 : -1;
    const stand = JSON.stringify([name, index, sheetBearbeiten, pult.haupt_cues, pult.haupt_nrs, haupt?.wartet_nr, modus === "store"]);
    if (stand === sheetStand) return;
    sheetStand = stand;
    zuletzt.delete("sheet");             // die Werte-Ansicht soll danach neu zeichnen
    if (!name) {
      sheetDaten = null;
      feld("sheet-titel").textContent = "Cue-Liste";
      feld("sheet-hinweis").textContent = "";
      feld("sheet").innerHTML = `<p class="leise">Noch nichts gewählt. Fader antippen oder eine Sequenz im Pool.
        Neu programmieren: Gruppe wählen, Farbe und Dimmer setzen, dann <b>Store</b> und einen leeren Fader antippen.</p>`;
      return;
    }
    try { sheetDaten = await api("/sequenzen/" + encodeURIComponent(name)); } catch { sheetDaten = null; return; }
    const platz = !sheetSequenz && haupt ? (haupt.song ? "Song" : `Fader ${haupt.nummer}`) : "Pool";
    feld("sheet-titel").textContent = `${platz}: ${name}`;
    feld("sheet-hinweis").innerHTML = sheetBearbeiten
      ? `Bearbeiten · <button class="klein" data-sheet-fertig>Fertig</button>`
      : `Klick = Goto · <button class="klein" data-sheet-bearbeiten>Bearbeiten</button>`;
    const song = Boolean(sheetDaten.zeitcode);
    const cues = sheetDaten.cues;
    const wartet = haupt?.wartet && (!sheetSequenz || sheetSequenz === haupt?.sequenz) ? haupt.wartet_nr : null;
    const b = sheetBearbeiten;
    feld("sheet").innerHTML = `<table class="cueliste sheet-tabelle">
      <tr><th>Nr</th><th>Cue</th><th>Zeit</th><th title="Verzögerung: so lange wartet der Cue, bevor er blendet">Verz.</th>
        <th title="Wann der Cue kommt: Go (von Hand), Folgen (wenn der davor fertig ist), Zeit (nach dem Start des davor)">Auslöser</th>
        <th title="Go wartet auf die nächste Eins im Takt">Eins</th>${b ? "<th></th>" : ""}</tr>
      ${cues.map((c, i) => {
        const [art, warten] = ausloeserVon(cues, i);
        const nr = String(c.nr ?? i + 1);
        return `<tr data-cue="${i}" class="${i === index ? "aktiv" : ""} ${i === index + 1 ? "naechster" : ""} ${wartet === nr ? "wartet" : ""}">
        <td>${b && !song ? `<input type="number" min="0.001" step="any" data-cue-nr="${i + 1}" value="${nr}" title="Neue Nummer = Cue verschieben">` : nr}</td>
        <td>${b ? `<input data-cue-name="${i + 1}" value="${t(c.name)}">` : t(c.name)}</td>
        <td>${b ? `<input type="number" min="0" step="0.5" data-cue-zeit="${i + 1}" value="${c.zeit_s ?? 0}">` : `${c.zeit_s ?? 0} s`}</td>
        <td>${b ? `<input type="number" min="0" step="0.1" data-cue-verz="${i + 1}" value="${c.verzoegerung_s ?? ""}" placeholder="0">` : c.verzoegerung_s ? `${c.verzoegerung_s} s` : ""}</td>
        <td>${b && !song ? `<select data-cue-ausloeser="${i + 1}">${Object.entries(AUSLOESER).map(([k, v]) =>
            `<option value="${k}" ${k === art ? "selected" : ""}>${v}</option>`).join("")}</select>
            <input type="number" min="0" step="0.1" data-cue-warten="${i + 1}" value="${art === "go" ? "" : warten}" placeholder="s" ${art === "go" ? "disabled" : ""}>`
          : art === "go" ? "Go" : `${AUSLOESER[art]} ${warten} s`}</td>
        <td>${b ? `<input type="checkbox" data-cue-eins="${i + 1}" ${c.eins ? "checked" : ""}>` : c.eins ? "♩" : ""}</td>
        ${b ? `<td class="cue-aktionen">${song ? "" : `<button class="klein" data-cue-hoch="${i + 1}" title="nach oben">↑</button><button class="klein" data-cue-runter="${i + 1}" title="nach unten">↓</button><button class="klein" data-cue-kopie="${nr}" title="Kopie ans Ende">⧉</button>`}<button class="klein" data-cue-laden="${i + 1}" title="In den Programmer holen">Laden</button>${song ? "" : `<button class="klein gefahr" data-cue-weg="${i + 1}" title="Cue löschen">×</button>`}</td>` : ""}
      </tr>`; }).join("")}
      ${song ? "" : `<tr data-cue="${cues.length}" class="neu-zeile"><td>+</td><td colspan="${b ? 6 : 5}" class="leise">${modus === "store" ? "hier speichern (neuer Cue am Ende)" : "Store, dann hier: neuer Cue"}</td></tr>`}
      </table>`;
  }

  // Auslöser wie am grandMA am ausgelösten Cue. Ältere Cues: „folgen_s“ am Cue davor.
  function ausloeserVon(cues, i) {
    const c = cues[i];
    if (c.ausloeser === "folgen" || c.ausloeser === "zeit") return [c.ausloeser, c.warten_s ?? 0];
    const davor = cues[(i - 1 + cues.length) % cues.length];
    if (!c.ausloeser && cues.length > 1 && davor?.folgen_s != null) return ["folgen", davor.folgen_s];
    return ["go", 0];
  }

  async function cueFeld(element) {
    const name = sheetDaten?.name;
    if (!name) return;
    const d = element.dataset;
    const pfad = `/sequenzen/${encodeURIComponent(name)}`;
    if (d.cueNr) {
      const alt = sheetDaten.cues[Number(d.cueNr) - 1].nr;
      if (Number(element.value) !== alt) await senden(`${pfad}/cue_nr/${alt}/bewegen`, { nach: Number(element.value) });
    } else {
      const nummer = Number(d.cueName ?? d.cueZeit ?? d.cueVerz ?? d.cueAusloeser ?? d.cueWarten ?? d.cueEins);
      let felder;
      if (d.cueName) felder = { name: element.value };
      else if (d.cueZeit) felder = { zeit_s: Number(element.value) };
      else if (d.cueVerz) felder = { verzoegerung_s: Number(element.value) || 0 };
      else if (d.cueEins) felder = { eins: element.checked };
      else {
        const zeile = element.closest("tr");
        const art = zeile.querySelector("[data-cue-ausloeser]").value;
        felder = { ausloeser: art, warten_s: art === "go" ? 0 : Number(zeile.querySelector("[data-cue-warten]").value) || 0 };
      }
      await senden(`${pfad}/cue/${nummer}/aendern`, felder);
    }
    sheetStand = "";
    sheetZeigen();
  }

  // --- Klicks -------------------------------------------------------------------

  wurzel.addEventListener("click", async (ereignis) => {
    const k = ereignis.target.closest("button");
    if (!k || !wurzel.contains(k)) return;
    const d = k.dataset;
    try {
      if (d.pulttaste) return pultTaste(d.pulttaste);
      if (d.feature) {
        feature = d.feature;
        wurzel.querySelectorAll("[data-feature]").forEach((b) => b.classList.toggle("an", b.dataset.feature === feature));
        return featureZeigen(true);
      }
      // Assign: erst die Quelle
      if (modus === "assign" && (d.sequenz || d.gruppe || d.tempo || d.automatik)) {
        assignQuelle = d.sequenz ? { sequenz: d.sequenz } : d.gruppe ? { gruppe: d.gruppe } : { art: d.automatik ? "automatik" : "tempo" };
        feld("modus-text").textContent = `Assign ${d.sequenz ?? d.gruppe ?? (d.automatik ? "Automatik" : "Tempo")} → jetzt den Fader antippen.  (Esc = abbrechen)`;
        zuletzt.delete("sequenzen"); zuletzt.delete("gruppen");
        return poolsZeigen();
      }
      if (modus === "store" && d.sequenz) {
        modusSetzen(null);
        return store({ sequenz: d.sequenz }, "Pool");
      }
      if (modus === "delete" && d.sequenz) {
        modusSetzen(null);
        if (!confirm(`Sequenz „${d.sequenz}“ ganz löschen? (Oops holt sie zurück.)`)) return;
        await api(`/sequenzen/${encodeURIComponent(d.sequenz)}`, { method: "DELETE" });
        if (sheetSequenz === d.sequenz) sheetSequenz = null;
        poolLaden();
        sheetStand = "";
        return;
      }
      if (modus === "delete" && d.gruppe && (info.eigene_gruppen ?? []).includes(d.gruppe)) {
        modusSetzen(null);
        if (!confirm(`Eigene Gruppe „${d.gruppe}“ löschen? Die Geräte bleiben im Patch.`)) return;
        Object.assign(info, await api(`/gruppen/${encodeURIComponent(d.gruppe)}`, { method: "DELETE" }));
        zuletzt.delete("gruppen");
        return poolsZeigen();
      }
      if (d.neueGruppe) {
        if (!pult.auswahl.length) return meldung("Erst Geräte auswählen, dann als Gruppe speichern.");
        const name = prompt("Name der Gruppe, zum Beispiel „Front links“:");
        if (!name?.trim()) return;
        Object.assign(info, await senden("/gruppen", { name: name.trim() }));
        info.geraete = (await api("/pult")).geraete;
        zuletzt.delete("gruppen");
        return poolsZeigen();
      }
      if (d.preset !== undefined) {
        if (modus === "delete") {
          modusSetzen(null);
          return pultAnnehmen(await api(`/presets/${d.preset}`, { method: "DELETE" }));
        }
        return pultAnnehmen(await senden(`/presets/${d.preset}/anwenden`));
      }
      if (d.presetNeu) {
        const name = prompt("Name des Presets, zum Beispiel „Lieblingsblau“:");
        if (!name?.trim()) return;
        return pultAnnehmen(await senden("/presets", { name: name.trim(), art: d.presetNeu }));
      }
      if (d.geraet) return pultAnnehmen(await senden("/auswahl", { geraete: [d.geraet], art: "umschalten" }));
      // Gruppe: Klick ersetzt die Auswahl (wie am iPad), ⇧-Klick nimmt sie dazu oder wieder weg
      if (d.gruppe) return pultAnnehmen(await senden("/auswahl", { gruppe: d.gruppe, art: ereignis.shiftKey ? "umschalten" : "setzen" }));
      if (d.alle) {
        const alle = info.geraete.every((g) => pult.auswahl.includes(g.id));
        return pultAnnehmen(await senden("/auswahl", { geraete: alle ? [] : info.geraete.map((g) => g.id), art: "setzen" }));
      }
      if (d.sequenz) {
        sheetSequenz = sheetSequenz === d.sequenz ? null : d.sequenz;
        sheetBearbeiten = false;
        sheetStand = "";
        zuletzt.delete("sequenzen");
        poolsZeigen();
        return sheetZeigen();
      }
      if (d.tempo || d.automatik) return;
      if (d.dimmer !== undefined) return setzen({ helligkeit: Number(d.dimmer) / 100 });
      if (d.strobo !== undefined) return setzen({ strobo_hz: Number(d.strobo) });
      if (d.farbe) return setzen({ farbe: d.farbe });
      if (d.gobo) return setzen({ gobo: d.gobo });
      if (d.position) return setzen({ position: d.position });
      if (d.effekt) {
        if (!pult.auswahl.length) return meldung("Zuerst Geräte oder eine Gruppe wählen.");
        const tempo = feld("e-tempo")?.value ?? "musik";
        const effekt = {
          art: d.effekt, groesse: Number(feld("e-groesse")?.value ?? 50) / 100,
          beats: Number(feld("e-beats")?.value ?? 4), verteilung: Number(feld("e-verteilung")?.value ?? 50) / 100,
          tempo: tempo === "musik" ? "musik" : Number(tempo),
        };
        if (d.effekt === "farbwechsel") effekt.farben = ["rot", "blau", "gruen", "lila"];
        if (BEWEGUNG.includes(d.effekt)) {
          const ebene = feld("e-ebene")?.value, faecher = feld("e-faecher")?.value;
          if (ebene) effekt.ebene = ebene;
          if (faecher) effekt.faecher = Number(faecher) / 100;
        }
        return pultAnnehmen(await senden("/programmer/effekt", effekt));
      }
      if (d.effektWeg !== undefined) return pultAnnehmen(await api("/programmer/effekt/" + d.effektWeg, { method: "DELETE" }));
      if (d.sheetArt) return sheetArtSetzen(d.sheetArt);
      if (d.hilfe !== undefined) return hilfeZeigen(feld("hilfe").hidden);
      if (d.hilfeZu !== undefined) return hilfeZeigen(false);
      if (d.sheetBearbeiten !== undefined) { sheetBearbeiten = true; sheetStand = ""; return sheetZeigen(); }
      if (d.sheetFertig !== undefined) { sheetBearbeiten = false; sheetStand = ""; return sheetZeigen(); }
      const sequenzName = sheetDaten?.name;
      if (sequenzName && (d.cueHoch || d.cueRunter)) {
        await senden(`/sequenzen/${encodeURIComponent(sequenzName)}/cue/${d.cueHoch ?? d.cueRunter}/verschieben`, { richtung: d.cueHoch ? -1 : 1 });
        sheetStand = "";
        return sheetZeigen();
      }
      if (sequenzName && d.cueWeg) {
        await api(`/sequenzen/${encodeURIComponent(sequenzName)}/cue/${d.cueWeg}`, { method: "DELETE" });
        sheetStand = "";
        poolLaden();
        return sheetZeigen();
      }
      if (sequenzName && d.cueKopie) {
        const letzte = sheetDaten.cues[sheetDaten.cues.length - 1].nr;
        await senden(`/sequenzen/${encodeURIComponent(sequenzName)}/cue_nr/${d.cueKopie}/kopieren`, { nach: Math.floor(letzte) + 1 });
        sheetStand = "";
        return sheetZeigen();
      }
      if (sequenzName && d.cueLaden) {
        pultAnnehmen(await senden(`/sequenzen/${encodeURIComponent(sequenzName)}/cue/${d.cueLaden}/laden`));
        return meldungLeise(`Cue ${d.cueLaden} ist im Programmer. Ändern, dann Store oder Update.`);
      }
    } catch { /* Meldung kam schon */ }
  });

  // Zeile in der Cue-Liste: Goto (oder Delete, wenn die Taste wartet)
  feld("sheet").addEventListener("click", async (ereignis) => {
    const geraet = ereignis.target.closest("tr[data-werte-geraet]");
    if (geraet) {
      try {
        pultAnnehmen(await senden("/auswahl", { geraete: [geraet.dataset.werteGeraet], art: ereignis.shiftKey ? "umschalten" : "setzen" }));
      } catch { /* Meldung kam schon */ }
      werteHolen = 0;
      return;
    }
    const zeile = ereignis.target.closest("tr[data-cue]");
    if (!zeile || ereignis.target.closest("input, button") || !sheetDaten) return;
    const index = Number(zeile.dataset.cue);
    try {
      if (modus === "store") {
        modusSetzen(null);
        const nr = index < sheetDaten.cues.length ? sheetDaten.cues[index].nr : null;
        return store(nr === null ? { sequenz: sheetDaten.name } : { sequenz: sheetDaten.name, nr }, "Cue-Liste");
      }
      if (index >= sheetDaten.cues.length) return;
      if (modus === "delete") {
        modusSetzen(null);
        await api(`/sequenzen/${encodeURIComponent(sheetDaten.name)}/cue/${index + 1}`, { method: "DELETE" });
        sheetStand = "";
        return sheetZeigen();
      }
      if (sheetBearbeiten) return;
      const haupt = pult.haupt_info;
      if (!sheetSequenz || sheetSequenz === haupt?.sequenz) {
        pultAnnehmen(await senden(`/executor/${haupt.nummer}/goto`, { index }));
      } else {
        meldung("Diese Sequenz liegt auf keinem gewählten Fader. Erst mit Assign auf einen Fader legen.");
      }
    } catch { /* Meldung kam schon */ }
  });
  feld("sheet").addEventListener("change", (ereignis) => {
    if (ereignis.target.matches("[data-cue-name], [data-cue-zeit], [data-cue-verz], [data-cue-ausloeser], [data-cue-warten], [data-cue-eins], [data-cue-nr]")) {
      cueFeld(ereignis.target).catch(() => { sheetStand = ""; sheetZeigen(); });
    }
  });

  // Encoder: beim Ziehen nur die Zahl, beim Loslassen setzen
  feld("feature").addEventListener("input", (ereignis) => {
    const element = ereignis.target;
    if (!element.id?.startsWith("e-")) return;
    const id = element.id.slice(2);
    const anzeige = feld("w-" + id);
    const einheit = { drehung: " %", groesse: " %", verteilung: " %" }[id] ?? "";
    if (anzeige) anzeige.textContent = element.value + einheit;
    if (id.startsWith("mix-")) {
      const [r, g, b] = ["R", "G", "B"].map((k) => Number(feld("e-mix-" + k).value));
      feld("mischfarbe").style.background = `rgb(${r},${g},${b})`;
    }
  });
  feld("feature").addEventListener("change", (ereignis) => {
    const element = ereignis.target;
    const id = element.id?.slice(2);
    if (!id) return;
    const wert = Number(element.value);
    const werte = {
      drehung: { gobo_drehung: wert / 100 },
    }[id];
    if (werte) return setzen(werte).catch(() => {});
    if (id.startsWith("mix-")) {
      const farbe = "#" + ["R", "G", "B"].map((k) => hex(Number(feld("e-mix-" + k).value))).join("");
      setzen({ farbe }).catch(() => {});
    }
  });
  feld("feature").addEventListener("click", (ereignis) => {
    if (ereignis.target.id !== "grundriss") return;
    const leinwand = ereignis.target;
    const rahmen = leinwand.getBoundingClientRect();
    const p = ausPixel((ereignis.clientX - rahmen.left) * leinwand.width / rahmen.width,
      (ereignis.clientY - rahmen.top) * leinwand.height / rahmen.height);
    setzen({ punkt: { x: Math.round(p.x * 100) / 100, y: Math.round(p.y * 100) / 100, z: info.aufbau.buehne.hoehe_kante_m + 1.6 } })
      .catch(() => {});
  });

  // Tastatur: Esc bricht eine wartende Taste ab. Kürzel wie auf den Tasten (R Store, U Update, C Clear, Z Oops …)
  // Die Hilfe-Karte kommt einmal von selbst (gemerkt im Programm, nicht im Browser: Die Mac-App vergisst den
  // Browser-Speicher bei jedem Start). Danach nur über „?“.
  let hilfeGeprueft = false;
  function hilfeZeigen(an) {
    feld("hilfe").hidden = !an;
    if (!an && pult?.einstellungen && !pult.einstellungen.hilfe_gesehen) {
      senden("/pult/einstellungen", { hilfe_gesehen: true }).then(pultAnnehmen).catch(() => {});
    }
  }
  function hilfeEinmal() {
    if (hilfeGeprueft || !pult?.einstellungen) return;
    hilfeGeprueft = true;
    if (!pult.einstellungen.hilfe_gesehen) hilfeZeigen(true);
  }

  const tasten = (ereignis) => {
    if (ereignis.key === "Escape" && !feld("hilfe").hidden) { hilfeZeigen(false); ereignis.preventDefault(); return; }
    if (ereignis.key === "Escape" && modus) { modusSetzen(null); ereignis.preventDefault(); return; }
    if (ereignis.target.closest?.("input, textarea, select, [contenteditable]") || ereignis.repeat || ereignis.altKey) return;
    const taste = ereignis.key.toLowerCase();
    if (ereignis.metaKey || ereignis.ctrlKey) {
      if (taste === "z" && !ereignis.shiftKey) { ereignis.preventDefault(); pultTaste("oops").catch(() => {}); }
      return;
    }
    const id = Object.keys(KUERZEL).find((k) => KUERZEL[k] === taste);
    if (id) { ereignis.preventDefault(); pultTaste(id).catch(() => {}); }
  };
  document.addEventListener("keydown", tasten);

  // --- Live ---------------------------------------------------------------------

  const drehregler = drehreglerLeiste(feld("drehregler"), { holen: () => ({ pult, info }), annehmen: (neu) => pultAnnehmen(neu) });

  function pultAnnehmen(neu) {
    if (!neu) return;
    pult = neu;
    poolsZeigen();
    featureZeigen();
    sheetZeigen();
    drehregler.zeigen();
    hilfeEinmal();
  }

  // Platz genau so hoch wie das Fenster: nichts muss gescrollt werden
  function hoeheSetzen() {
    const oben = feld("platz").getBoundingClientRect().top;
    const fuss = document.querySelector(".befehlsleiste")?.offsetHeight ?? 54;
    feld("platz").style.height = `${Math.max(560, window.innerHeight - oben - fuss - 10)}px`;
  }
  window.addEventListener("resize", hoeheSetzen);
  const beobachter = new ResizeObserver(hoeheSetzen);
  const hinweise = document.getElementById("hinweise");
  if (hinweise) beobachter.observe(hinweise);
  hoeheSetzen();

  const chat = lichtChat(feld("chat-fenster"), {
    nachUebernehmen: () => { poolLaden(); sheetStand = ""; },
  });

  (async () => {
    const [daten, aufbau] = await Promise.all([api("/pult"), api("/buehne")]);
    if (beendet) return;
    info = { ...daten, aufbau };
    await poolLaden();
    pultAnnehmen(daten.status);
    buehne = new Buehne3D(feld("drei"), aufbau, { nah: true });
  })().catch(() => {});

  let letzteZeichnung = 0;
  const abmelden = abonnieren((neu) => {
    if (!neu) return;
    live = neu;
    buehne?.setzeWerte(neu.chat_vorschau?.geraete ?? neu.vorschau.geraete ?? neu.geraete);
    fader.zeigen(neu.pult);
    chat.live(neu);
    pult = neu.pult;
    // Pools und Listen nur ein paarmal pro Sekunde neu zeichnen: das reicht und schont den Rechner.
    if (performance.now() - letzteZeichnung > 250) {
      letzteZeichnung = performance.now();
      poolsZeigen();
      featureZeigen();
      sheetZeigen();
      drehregler.zeigen();
    }
  });

  return () => {
    beendet = true;
    abmelden();
    fader.abbauen();
    chat.abbauen();
    document.removeEventListener("keydown", tasten);
    window.removeEventListener("resize", hoeheSetzen);
    beobachter.disconnect();
    modusSetzen(null);
    buehne?.beenden();
  };
}
