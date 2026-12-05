// Sheets wie am Pult: Sequence Sheet (Cue-Liste des gewählten Faders oder einer Sequenz aus dem Pool) und
// Fixture Sheet (jedes Gerät mit seinen Werten und woher sie kommen; Werte direkt in der Zelle ändern).
import { api, senden, t, meldung } from "../api.js";
import { zeichner, prozent } from "./kontext.js";
import { farbName, FEATURE_NR } from "./pools.js";

const AUSLOESER = { go: "Go", folgen: "Follow", zeit: "Wait" };
const ZEIT_FEATURES = [["dimmer", "Dimmer"], ["position", "Position"], ["gobo", "Gobo"], ["farbe", "Color"], ["strahl", "Beam"]];
const FEATURE_KURZ = { dimmer: "Dim", position: "Pos", gobo: "Gobo", farbe: "Col", strahl: "Beam" };

// Kurz, was an eigenen Zeiten im Cue steckt: je Feature („Pos 4+1s“) und je Gerät („Einzeln 0–3s“).
function teileText(c) {
  const teile = Object.entries(c.zeiten ?? {}).map(([f, z]) =>
    `${FEATURE_KURZ[f] ?? f} ${z.zeit_s ?? c.zeit_s ?? 0}${z.verzoegerung_s ? "+" + z.verzoegerung_s : ""}s`);
  const einzeln = (c.werte ?? []).filter((w) => w.zeit_s != null || w.verzoegerung_s != null);
  if (einzeln.length) {
    const zeiten = einzeln.map((w) => w.zeit_s).filter((x) => x != null);
    teile.push(`Einzeln${zeiten.length ? ` ${Math.min(...zeiten)}–${Math.max(...zeiten)}s` : ""}`);
  }
  return teile.join(" · ");
}

// Auslöser wie am Pult am ausgelösten Cue. Ältere Cues: „folgen_s“ am Cue davor.
function ausloeserVon(cues, i) {
  const c = cues[i];
  if (c.ausloeser === "folgen" || c.ausloeser === "zeit") return [c.ausloeser, c.warten_s ?? 0];
  const davor = cues[(i - 1 + cues.length) % cues.length];
  if (!c.ausloeser && cues.length > 1 && davor?.folgen_s != null) return ["folgen", davor.folgen_s];
  return ["go", 0];
}

export const sequenceSheet = {
  kategorie: "Sheets", titel: () => "Sequence Sheet", hilfe: "Cue-Liste: Goto, bearbeiten, Store in einen Cue",
  standard: { w: 9, h: 4 },
  baue(koerper, ctx, _einst, rahmen) {
    koerper.innerHTML = `<div class="sheet-kopf"><span class="sheet-titel"></span><span class="sheet-knoepfe"></span></div>
      <div class="sheet-inhalt"></div>`;
    const kopfTitel = koerper.querySelector(".sheet-titel");
    const knoepfe = koerper.querySelector(".sheet-knoepfe");
    const inhalt = koerper.querySelector(".sheet-inhalt");
    let daten = null, stand = "";
    const offen = new Set();          // Cues mit aufgeklappten Zeiten je Feature

    async function zeigen(neu = false) {
      const pult = ctx.pult;
      if (!pult) return;
      const haupt = pult.haupt_info;
      const name = ctx.sheetSequenz ?? haupt?.sequenz;
      const index = !ctx.sheetSequenz || ctx.sheetSequenz === haupt?.sequenz ? haupt?.index ?? -1 : -1;
      const b = Boolean(ctx.sheetBearbeiten);
      const sig = JSON.stringify([name, index, b, pult.haupt_cues, pult.haupt_nrs, haupt?.wartet_nr, ctx.modus === "store", ctx.sheetStand]);
      if (sig === stand && !neu) return;
      stand = sig;
      if (!name) {
        daten = null;
        kopfTitel.textContent = "Sequence Sheet";
        knoepfe.innerHTML = "";
        rahmen.titel("Sequence Sheet");
        inhalt.innerHTML = `<p class="leise">Noch nichts gewählt. Fader antippen oder eine Sequenz im Pool.
          Neu: Gruppe wählen, Werte setzen, <b>Store</b>, dann einen leeren Fader antippen.</p>`;
        return;
      }
      try { daten = await api("/sequenzen/" + encodeURIComponent(name)); } catch { daten = null; return; }
      const platz = !ctx.sheetSequenz && haupt ? (haupt.song ? "Song" : `Exec ${haupt.nummer}`) : "Pool";
      rahmen.titel(`Sequence Sheet · ${platz}: ${name}`);
      kopfTitel.textContent = "";
      const mib = `<label class="sheet-mib" title="MIB (Move in Black): Ein dunkles Gerät fährt schon vor seinem nächsten Auftritt an die neue Position, Farbe und Gobo">
        <input type="checkbox" data-mib ${daten.mib ? "checked" : ""}> MIB</label>`;
      knoepfe.innerHTML = b ? `${mib} <button class="klein an" data-fertig>Fertig</button>`
        : `${daten.mib ? `<span class="sheet-mib an">MIB</span>` : ""}<span class="leise">Klick = Goto</span> <button class="klein" data-bearbeiten>Bearbeiten</button>`;
      const song = Boolean(daten.zeitcode);
      const cues = daten.cues;
      const wartet = haupt?.wartet && (!ctx.sheetSequenz || ctx.sheetSequenz === haupt?.sequenz) ? haupt.wartet_nr : null;
      inhalt.innerHTML = `<table class="sheet">
        <tr><th>Nr</th><th>Name</th><th>Fade</th><th title="Delay: so lange wartet der Cue, bevor er blendet">Delay</th>
          <th title="Trigger: Go (von Hand), Follow (wenn der davor fertig ist), Wait (nach dem Start des davor)">Trigger</th>
          <th title="Go wartet auf die nächste Eins im Takt">Eins</th>
          <th title="Parts: eigene Zeiten je Feature (Dimmer, Position …) und je Gerät (Store … Fade 0 Thru 3)">Parts</th>${b ? "<th></th>" : ""}</tr>
        ${cues.map((c, i) => {
          const [art, warten] = ausloeserVon(cues, i);
          const nr = String(c.nr ?? i + 1);
          return `<tr data-cue="${i}" class="${i === index ? "aktiv" : ""} ${i === index + 1 ? "naechster" : ""} ${wartet === nr ? "wartet" : ""}">
          <td class="zahl">${b && !song ? `<input type="number" min="0.001" step="any" data-cue-nr="${i + 1}" value="${nr}" title="Neue Nummer = Cue verschieben">` : nr}</td>
          <td>${b ? `<input data-cue-name="${i + 1}" value="${t(c.name)}">` : t(c.name)}</td>
          <td class="zahl">${b ? `<input type="number" min="0" step="0.5" data-cue-zeit="${i + 1}" value="${c.zeit_s ?? 0}">` : `${c.zeit_s ?? 0}`}</td>
          <td class="zahl">${b ? `<input type="number" min="0" step="0.1" data-cue-verz="${i + 1}" value="${c.verzoegerung_s ?? ""}" placeholder="0">` : c.verzoegerung_s ? `${c.verzoegerung_s}` : ""}</td>
          <td>${b && !song ? `<select data-cue-ausloeser="${i + 1}">${Object.entries(AUSLOESER).map(([k, v]) =>
              `<option value="${k}" ${k === art ? "selected" : ""}>${v}</option>`).join("")}</select>
              <input type="number" min="0" step="0.1" data-cue-warten="${i + 1}" value="${art === "go" ? "" : warten}" placeholder="s" ${art === "go" ? "disabled" : ""}>`
            : art === "go" ? "Go" : `${AUSLOESER[art]} ${warten} s`}</td>
          <td>${b ? `<input type="checkbox" data-cue-eins="${i + 1}" ${c.eins ? "checked" : ""}>` : c.eins ? "♩" : ""}</td>
          <td class="teile">${t(teileText(c))}${b ? ` <button class="klein ${offen.has(i) ? "an" : ""}" data-cue-zeiten="${i}" title="Zeiten je Feature">⏱</button>` : ""}</td>
          ${b ? `<td class="cue-aktionen">${song ? "" : `<button class="klein" data-cue-hoch="${i + 1}" title="nach oben">↑</button><button class="klein" data-cue-runter="${i + 1}" title="nach unten">↓</button><button class="klein" data-cue-kopie="${nr}" title="Kopie ans Ende">⧉</button>`}<button class="klein" data-cue-laden="${i + 1}" title="In den Programmer holen">Laden</button>${song ? "" : `<button class="klein gefahr" data-cue-weg="${i + 1}" title="Cue löschen">×</button>`}</td>` : ""}
        </tr>${b && offen.has(i) ? `<tr class="zeiten-zeile"><td></td><td colspan="7"><div class="zeiten-raster">
          ${ZEIT_FEATURES.map(([f, text]) => `<label><b>${text}</b>
            <input type="number" min="0" step="0.5" data-zeit-feature="${f}" data-zeit-cue="${i + 1}" data-zeit-feld="zeit_s" value="${c.zeiten?.[f]?.zeit_s ?? ""}" placeholder="${c.zeit_s ?? 0}" title="Fade in Sekunden (leer = wie der Cue)">
            <input type="number" min="0" step="0.1" data-zeit-feature="${f}" data-zeit-cue="${i + 1}" data-zeit-feld="verzoegerung_s" value="${c.zeiten?.[f]?.verzoegerung_s ?? ""}" placeholder="${c.verzoegerung_s ?? 0}" title="Delay in Sekunden (leer = wie der Cue)"></label>`).join("")}
          <span class="leise">Fade · Delay je Feature, leer = wie der Cue</span></div></td></tr>` : ""}`; }).join("")}
        ${song ? "" : `<tr data-cue="${cues.length}" class="neu-zeile"><td>+</td><td colspan="${b ? 7 : 6}" class="leise">${ctx.modus === "store" ? "hier speichern (neuer Cue am Ende)" : "Store, dann hier: neuer Cue"}</td></tr>`}
      </table>`;
    }

    async function feldAendern(element) {
      const name = daten?.name;
      if (!name) return;
      const d = element.dataset;
      const pfad = `/sequenzen/${encodeURIComponent(name)}`;
      if (d.cueNr) {
        const alt = daten.cues[Number(d.cueNr) - 1].nr;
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
      zeigen(true);
    }

    koerper.addEventListener("click", async (e) => {
      const k = e.target.closest("button");
      const name = daten?.name;
      try {
        if (k) {
          const d = k.dataset;
          if (d.bearbeiten !== undefined) { ctx.sheetBearbeiten = true; return zeigen(true); }
          if (d.fertig !== undefined) { ctx.sheetBearbeiten = false; return zeigen(true); }
          if (d.cueZeiten !== undefined) {
            const i = Number(d.cueZeiten);
            if (offen.has(i)) offen.delete(i); else offen.add(i);
            return zeigen(true);
          }
          if (!name) return;
          const pfad = `/sequenzen/${encodeURIComponent(name)}`;
          if (d.cueHoch || d.cueRunter) await senden(`${pfad}/cue/${d.cueHoch ?? d.cueRunter}/verschieben`, { richtung: d.cueHoch ? -1 : 1 });
          else if (d.cueWeg) { await api(`${pfad}/cue/${d.cueWeg}`, { method: "DELETE" }); await ctx.sequenzenLaden(); }
          else if (d.cueKopie) await senden(`${pfad}/cue_nr/${d.cueKopie}/kopieren`, { nach: Math.floor(daten.cues[daten.cues.length - 1].nr) + 1 });
          else if (d.cueLaden) {
            ctx.pultAnnehmen(await senden(`${pfad}/cue/${d.cueLaden}/laden`));
            return meldung(`Cue ${d.cueLaden} ist im Programmer. Ändern, dann Store oder Update.`, "ok");
          }
          return zeigen(true);
        }
        const zeile = e.target.closest("tr[data-cue]");
        if (!zeile || e.target.closest("input, select") || !daten) return;
        const index = Number(zeile.dataset.cue);
        if (ctx.modus === "store") {
          ctx.modusSetzen(null);
          const nr = index < daten.cues.length ? daten.cues[index].nr : null;
          await ctx.store(nr === null ? { sequenz: daten.name } : { sequenz: daten.name, nr }, "Cue-Liste");
          return zeigen(true);
        }
        if (index >= daten.cues.length) return;
        if (ctx.modus === "delete") {
          ctx.modusSetzen(null);
          await api(`/sequenzen/${encodeURIComponent(daten.name)}/cue/${index + 1}`, { method: "DELETE" });
          return zeigen(true);
        }
        if (ctx.modus) { ctx.modusSetzen(null); return meldung("Das geht im Sequence Sheet nicht."); }
        if (ctx.sheetBearbeiten) return;
        const haupt = ctx.pult.haupt_info;
        if (!ctx.sheetSequenz || ctx.sheetSequenz === haupt?.sequenz) {
          ctx.pultAnnehmen(await senden(`/executor/${haupt.nummer}/goto`, { index }));
        } else {
          meldung("Diese Sequenz liegt auf keinem gewählten Fader. Erst mit Assign auf einen Fader legen.");
        }
      } catch { /* Meldung kam schon */ }
    });
    koerper.addEventListener("change", (e) => {
      const name = daten?.name;
      if (name && e.target.matches("[data-mib]")) {
        senden(`/sequenzen/${encodeURIComponent(name)}/mib`, { an: e.target.checked }).then(() => zeigen(true)).catch(() => zeigen(true));
        return;
      }
      if (name && e.target.matches("[data-zeit-feature]")) {
        const zeile = e.target.closest(".zeiten-raster");
        const f = e.target.dataset.zeitFeature;
        const wert = (feld) => { const x = zeile.querySelector(`[data-zeit-feature="${f}"][data-zeit-feld="${feld}"]`).value; return x === "" ? null : Number(x); };
        const zeit = { zeit_s: wert("zeit_s"), verzoegerung_s: wert("verzoegerung_s") };
        const leer = zeit.zeit_s === null && zeit.verzoegerung_s === null;
        senden(`/sequenzen/${encodeURIComponent(name)}/cue/${e.target.dataset.zeitCue}/aendern`, { zeiten: { [f]: leer ? null : zeit } })
          .then(() => zeigen(true)).catch(() => zeigen(true));
        return;
      }
      if (e.target.matches("[data-cue-name], [data-cue-zeit], [data-cue-verz], [data-cue-ausloeser], [data-cue-warten], [data-cue-eins], [data-cue-nr]")) {
        feldAendern(e.target).catch(() => zeigen(true));
      }
    });
    zeigen(true);
    return {
      aktualisieren: (art) => {
        if (art === "sheet" || art === "sequenzen") return zeigen(true);
        if (art === "pult" || art === "live" || art === "modus") zeigen();
      },
    };
  },
};

// --- Fixture Sheet -------------------------------------------------------------------------------------

const QUELL_KLASSE = (q) => q === "Programmer" ? "q-prog" : q === "Automatik" ? "q-auto"
  : q.startsWith("Not-Taste") ? "q-not" : q.startsWith("Fader") || q.startsWith("Song") ? "q-fader" : "q-sonst";
const quelle = (q) => q ? `<small class="quelle ${QUELL_KLASSE(q)}">${t(q)}</small>` : "";

export const fixtureSheet = {
  kategorie: "Sheets", titel: () => "Fixture Sheet", hilfe: "Alle Geräte: Werte, Herkunft, direkt ändern",
  standard: { w: 10, h: 4 },
  baue(koerper, ctx) {
    const malen = zeichner(koerper);
    let holen = 0, unterwegs = false, bearbeitet = null;

    async function zeigen() {
      if (unterwegs || performance.now() - holen < 450 || bearbeitet) return;
      unterwegs = true;
      let daten;
      try { daten = await api("/werte"); } catch { return; } finally { unterwegs = false; holen = performance.now(); }
      if (bearbeitet) return;
      const faehig = new Map((ctx.info?.geraete ?? []).map((g) => [g.id, g]));
      const reihe = new Map((ctx.pult?.auswahl ?? []).map((id, i) => [id, i + 1]));
      const dran = new Set(ctx.pult?.ziel ?? []);
      const zeilen = daten.geraete.map((g) => {
        const f = faehig.get(g.id) ?? {};
        const q = g.quelle;
        const prog = (attr) => (q[attr] === "Programmer" ? "prog" : "");
        const verweise = ctx.pult?.programmer?.werte?.[g.id]?.presets ?? {};
        const preset = (feature) => (verweise[feature] ? `<small class="quelle q-preset" title="Wert aus Preset ${FEATURE_NR[feature]}.${verweise[feature]}">P${FEATURE_NR[feature]}.${verweise[feature]}</small>` : "");
        const dimmer = f.dimmer === false ? `<td class="leise">–</td>`
          : `<td class="zelle ${prog("helligkeit")}" data-bearbeiten="helligkeit" data-geraet="${t(g.id)}"><span class="wert-balken"><i style="width:${Math.round(g.helligkeit * 100)}%"></i></span>${prozent(g.helligkeit)}
              ${quelle(q.helligkeit)}${preset("dimmer")}${g.gedimmt.map((x) => `<small class="quelle q-dimm">↓ ${t(x)}</small>`).join("")}</td>`;
        const farbe = !f.farbe ? `<td class="leise">–</td>`
          : `<td class="zelle ${prog("farbe")}">${g.farbe ? `<span class="wert-farbe" style="background:${g.farbe}"></span>${t(g.farbname ? farbName(g.farbname) : g.farbe)}` : `<span class="leise">–</span>`}
              ${quelle(q.farbe)}${preset("farbe")}</td>`;
        const position = !f.beweglich ? `<td class="leise">–</td>`
          : `<td class="zelle ${prog("position")}" data-bearbeiten="pan" data-geraet="${t(g.id)}">${g.pan === null ? `<span class="leise">–</span>` : `${g.pan}° / ${g.tilt}°`}${quelle(q.position)}${preset("position")}</td>`;
        const extra = [g.gobo && g.gobo !== "Offen" ? `Gobo ${t(g.gobo)}` : "", g.strobo_hz > 0 ? `Strobo ${g.strobo_hz} Hz` : ""].filter(Boolean);
        return `<tr data-werte-geraet="${t(g.id)}" class="${g.gewaehlt ? "gewaehlt" : ""} ${g.gewaehlt && !dran.has(g.id) ? "ruht" : ""}">
          <td class="zahl">${f.nummer ?? ""}</td><td class="${g.programmer ? "prog" : ""}">${t(g.name)}${reihe.has(g.id) ? ` <small class="leise">#${reihe.get(g.id)}</small>` : ""}</td>
          ${dimmer}${farbe}${position}
          <td>${extra.length ? extra.join(" · ") : `<span class="leise">–</span>`}${extra.length ? quelle(q.gobo ?? q.strobo) : ""}</td></tr>`;
      }).join("");
      malen(`${daten.hinweise.map((h) => `<p class="werte-hinweis">${t(h)}</p>`).join("")}
        <table class="sheet"><tr><th>Nr</th><th>Fixture</th><th style="color:var(--d-dimmer)">Dimmer</th><th style="color:var(--d-farbe)">Color</th>
        <th style="color:var(--d-position)">Pan / Tilt</th><th style="color:var(--d-gobo)">Gobo / Beam</th></tr>${zeilen}</table>`);
    }

    koerper.addEventListener("click", async (e) => {
      const zelle = e.target.closest("[data-bearbeiten]");
      if (zelle && (e.detail === 2 || e.altKey)) return bearbeiten(zelle);           // Doppelklick: Wert eintippen
      const zeile = e.target.closest("tr[data-werte-geraet]");
      if (!zeile || e.target.closest("input")) return;
      try {
        await ctx.waehlen({ geraete: [zeile.dataset.werteGeraet], art: e.shiftKey ? "umschalten" : "setzen" });
      } catch { /* Meldung kam schon */ }
      holen = 0;
    });

    function bearbeiten(zelle) {
      const geraet = zelle.dataset.geraet, art = zelle.dataset.bearbeiten;
      bearbeitet = geraet;
      zelle.innerHTML = art === "helligkeit"
        ? `<input type="number" min="0" max="100" step="1" class="zelle-eingabe" placeholder="%" value="">`
        : `<input class="zelle-eingabe" placeholder="Pan / Tilt, z. B. 20 / -40" value="">`;
      const feld = zelle.querySelector("input");
      feld.focus();
      const fertig = async (ok) => {
        if (bearbeitet === null) return;
        bearbeitet = null;
        if (ok && feld.value.trim()) {
          try {
            if (art === "helligkeit") await ctx.aktion("werte", { geraete: [geraet], werte: { helligkeit: Math.max(0, Math.min(100, Number(feld.value))) / 100 } });
            else {
              const [pan, tilt] = feld.value.split("/").map((x) => Number(x.trim()));
              if (Number.isFinite(pan) && Number.isFinite(tilt)) await ctx.aktion("werte", { geraete: [geraet], werte: { pan, tilt } });
              else meldung("Pan und Tilt mit Schrägstrich, zum Beispiel 20 / -40.");
            }
          } catch { /* Meldung kam schon */ }
        }
        holen = 0;
        zeigen();
      };
      feld.addEventListener("keydown", (e) => { if (e.key === "Enter") fertig(true); if (e.key === "Escape") { e.stopPropagation(); fertig(false); } });
      feld.addEventListener("blur", () => fertig(true));
    }

    zeigen();
    return { aktualisieren: (art) => { if (art === "live" || art === "pult") zeigen(); } };
  },
};
