// Fenster „Timecode“: Cues auf einer Zeitleiste – eine Spur pro Fader, dazu eine Spur für Befehle.
// Ereignis ziehen = verschieben, Doppelklick in eine Spur = neues Ereignis, Klick auf das Lineal = dorthin springen.
// Uhr: ▶ startet die eigene Uhr (gehört ein Song dazu, spielt hier dessen Aufnahme mit). Beim Song-Start
// (oder „Probe ansehen“) läuft der Timecode von selbst mit dem Song.
import { api, t, meldung, BASIS } from "../api.js";

const ZOOM = [4, 8, 15, 30, 60, 120];           // Pixel pro Sekunde
const ZEILE_H = 22;                             // eine Zeile in der Spur (nahe Ereignisse kommen untereinander)
const NAME_H = 14;                              // oben in jeder Spur: ihr Name (verdeckt so nie ein Ereignis)
const zeit = (s) => {
  s = Math.max(0, s);
  const m = Math.floor(s / 60);
  return `${m}:${(s - 60 * m).toFixed(1).padStart(4, "0")}`;
};
const rund = (s) => Math.round(s * 100) / 100;
const nachZeit = (liste) => [...liste].sort((a, b) => a.t - b.t);
const TAKT_TEXT = { intern: "eigene Uhr", song: "folgt dem Song", probe: "folgt „Probe ansehen“" };

function etikett(e) {
  if (e.aktion === "cue") return `Cue ${e.cue}`;
  if (e.aktion === "aus") return "Off";
  return e.befehl;
}

// Liegen Ereignisse so nah, dass sich die Beschriftungen überdecken würden, kommt das spätere eine Zeile tiefer.
function zeilen(ereignisse, px) {
  const ende = [];
  return ereignisse.map((x) => {
    const links = x.t * px;
    let z = ende.findIndex((e) => e <= links);
    if (z < 0) { z = ende.length; ende.push(0); }
    ende[z] = links + Math.min(160, 16 + etikett(x).length * 6.5) + 2;
    return z;
  });
}

export const timecodeFenster = {
  kategorie: "Bedienen", titel: () => "Timecode",
  hilfe: "Cues auf einer Zeitleiste: abspielen, live aufnehmen, verschieben – auch passend zum Song",
  standard: { w: 18, h: 6 },
  baue(koerper, ctx) {
    koerper.classList.add("fx-timecode");
    let nr = ctx.timecodeNr ?? null;
    let zoom = 2;
    let gewaehlt = null;            // das gewählte Ereignis (Objekt aus der Liste)
    let cursor = 0;                 // ab hier startet ▶, solange nichts läuft
    let extraSpuren = new Set();    // mit „+ Spur“ angelegt, noch ohne Ereignis
    let songs = [];
    let welle = null, welleSong = null;
    let ziehen = null;              // {e, x0, t0, bewegt}
    let mitTon = true;
    let tonSong = null;
    let live = { stelle: 0, zeit: performance.now() };
    let raf = 0;
    const ton = new Audio();
    ton.preload = "auto";

    const pool = () => ctx.pools?.pools?.timecode ?? [];
    const eintrag = () => pool().find((e) => e.nr === nr) ?? null;
    const lauf = () => (ctx.pult?.timecode && ctx.pult.timecode.nr === nr ? ctx.pult.timecode : null);
    const pxs = () => ZOOM[zoom];
    const song = () => songs.find((s) => s.name === eintrag()?.song) ?? null;

    api("/show").then((d) => { songs = d.songs ?? []; zeigen(); }).catch(() => {});

    function welleLaden() {
      const name = eintrag()?.song ?? null;
      if (name === welleSong) return;
      welleSong = name;
      welle = null;
      if (name) api(`/proben/${encodeURIComponent(name)}/welle`).then((w) => { if (welleSong === name) { welle = w; zeigen(); } }).catch(() => {});
    }

    async function speichern(aenderung = {}) {
      const alt = eintrag();
      if (!alt) return;
      const inhalt = { dauer_s: alt.dauer_s ?? 300, ende_aus: alt.ende_aus ?? true, ereignisse: alt.ereignisse ?? [],
        ...(alt.song ? { song: alt.song } : {}), ...aenderung };
      if (inhalt.song === null) delete inhalt.song;
      inhalt.ereignisse = nachZeit(inhalt.ereignisse);
      try {
        await ctx.aktion("pool", { art: "timecode", aktion: "speichern", nr, name: alt.name, inhalt });
      } catch { zeigen(); }
    }

    async function neu() {
      const naechste = Math.max(0, ...pool().map((e) => e.nr)) + 1;
      const name = prompt(`Name für Timecode ${naechste}:`, "");
      if (name === null) return;
      try {
        await ctx.aktion("pool", { art: "timecode", aktion: "speichern", nr: naechste, name: name.trim() || undefined,
          inhalt: { dauer_s: 300, ende_aus: true, ereignisse: [] } });
        nr = naechste;
        gewaehlt = null;
        extraSpuren = new Set();
        zeigen();
      } catch { /* Meldung kam schon */ }
    }

    function spuren(e) {
      const nummern = new Set([...extraSpuren].filter((x) => x !== "befehl"));
      (e.ereignisse ?? []).forEach((x) => { if (x.executor) nummern.add(x.executor); });
      const liste = [...nummern].sort((a, b) => a - b).map(String);
      if (extraSpuren.has("befehl") || (e.ereignisse ?? []).some((x) => x.aktion === "befehl")) liste.push("befehl");
      return liste;
    }

    function faderName(n) {
      const ex = ctx.pult?.executoren?.[n - 1];
      return ex?.name ? `Fader ${n} · ${ex.name}` : `Fader ${n}`;
    }

    function lineal(dauer, px) {
      const schritt = px >= 60 ? 1 : px >= 30 ? 2 : px >= 15 ? 5 : px >= 8 ? 10 : 30;
      let html = "";
      for (let s = 0; s <= dauer; s += schritt) html += `<span style="left:${s * px}px">${zeit(s).replace(/\.0$/, "")}</span>`;
      return html;
    }

    function welleSvg(breite) {
      if (!welle?.punkte?.length) return "";
      const n = welle.punkte.length;
      const oben = welle.punkte.map((w, i) => `${(i / n) * welle.dauer_s},${20 - w * 18}`).join(" ");
      const unten = welle.punkte.map((w, i) => `${((n - 1 - i) / n) * welle.dauer_s},${20 + welle.punkte[n - 1 - i] * 18}`).join(" ");
      return `<svg class="tc-welle" data-tc-klick viewBox="0 0 ${welle.dauer_s} 40" preserveAspectRatio="none"
        style="width:${welle.dauer_s * pxs()}px"><polygon points="${oben} ${unten}"/></svg>`;
    }

    function zeigen() {
      if (!ctx.pools || ziehen) return;
      if (nr === null && pool().length) nr = pool()[0].nr;
      const e = eintrag();
      if (!e) {
        koerper.innerHTML = `<div class="tc-leer"><p>${nr === null ? "Noch kein Timecode." : `Timecode ${nr} ist leer.`}
          Ein Timecode spielt Cues zur richtigen Zeit ab – mit eigener Uhr oder passend zu einem Song aus der Probe.</p>
          <button class="haupt" data-tc="neu">+ Neuer Timecode</button>
          <p class="leise">Oder live: Record Timecode 1 in der Befehlszeile, dann Go/Off auf den Fadern drücken, dann Record Off.</p></div>`;
        return;
      }
      welleLaden();
      const px = pxs();
      const dauer = Math.max(e.dauer_s ?? 300, welle?.dauer_s ?? 0);
      const breite = (dauer + 10) * px;
      const liste = nachZeit(e.ereignisse ?? []);
      if (gewaehlt && !liste.includes(gewaehlt)) {
        // nach dem Speichern sind es neue Objekte: das gleiche Ereignis wiederfinden
        gewaehlt = liste.find((x) => x.t === gewaehlt.t && x.aktion === gewaehlt.aktion && x.executor === gewaehlt.executor) ?? null;
      }
      const sp = spuren(e);
      const teile = song()?.teile ?? [];
      const scroll = koerper.querySelector(".tc-feld")?.scrollLeft ?? 0;
      koerper.innerHTML = `<div class="tc-kopf">
          <select data-tc-wahl>${pool().map((x) => `<option value="${x.nr}" ${x.nr === nr ? "selected" : ""}>Timecode ${x.nr} · ${t(x.name)}</option>`).join("")}
            <option value="neu">+ Neuer Timecode</option></select>
          <select data-tc-song title="Gehört ein Song dazu, läuft der Timecode beim Song-Start von selbst mit">
            <option value="">ohne Song</option>
            ${songs.map((s) => `<option value="${t(s.name)}" ${s.name === e.song ? "selected" : ""}>♪ ${t(s.name)}</option>`).join("")}
            ${e.song && !songs.some((s) => s.name === e.song) ? `<option selected value="${t(e.song)}">♪ ${t(e.song)} (fehlt)</option>` : ""}
          </select>
          <label>Länge <input type="number" min="1" max="10800" step="1" data-tc-dauer value="${Math.round(e.dauer_s ?? 300)}"> s</label>
          <label title="Beim Stopp (oder wenn der Song aufhört) gehen die Fader des Timecodes aus">
            <input type="checkbox" data-tc-endeaus ${e.ende_aus !== false ? "checked" : ""}> am Ende aus</label>
        </div>
        <div class="tc-transport">
          <button class="klein" data-tc="anfang" title="Zum Anfang">⏮</button>
          <button class="klein" data-tc="play" title="Abspielen / Anhalten">▶</button>
          <button class="klein" data-tc="stopp" title="Stopp">■</button>
          <button class="klein tc-rec" data-tc="aufnahme" title="Aufnehmen: Go, Go−, Goto und Off auf den Fadern kommen mit der Zeit hinein">●</button>
          <span class="tc-zeit">0:00.0</span><span class="tc-status leise"></span>
          ${e.song ? `<label title="Beim Abspielen mit eigener Uhr die Aufnahme der Probe hier mithören"><input type="checkbox" data-tc-ton ${mitTon ? "checked" : ""}> Ton</label>` : ""}
          <span class="tc-luecke"></span>
          <button class="klein" data-tc="spur" title="Spur für einen weiteren Fader">+ Spur</button>
          <button class="klein" data-tc="befehl" title="Befehl an der Abspielmarke (zum Beispiel Macro 2)">+ Befehl</button>
          <button class="klein" data-tc="zoom-" title="Kleiner">−</button><button class="klein" data-tc="zoom+" title="Größer">+</button>
        </div>
        <div class="tc-feld" tabindex="0"><div class="tc-innen" style="width:${breite}px">
          <div class="tc-lineal" data-tc-klick>${lineal(dauer, px)}</div>
          ${teile.length ? `<div class="tc-teile" data-tc-klick>${teile.map((x) => `<span class="${t(x.klasse)}" data-tc-klick
            style="left:${x.start * px}px;width:${Math.max(2, (x.ende - x.start) * px - 2)}px" title="${t(x.name)}">${t(x.name)}</span>`).join("")}</div>` : ""}
          ${welleSvg(breite)}
          ${sp.map((s) => {
            const inSpur = liste.filter((x) => (s === "befehl" ? x.aktion === "befehl" : String(x.executor) === s));
            const z = zeilen(inSpur, px);
            return `<div class="tc-spur" data-spur="${s}" style="height:${NAME_H + Math.max(1, ...z.map((n) => n + 1)) * ZEILE_H + 3}px">
              <span class="tc-spurname">${s === "befehl" ? "Befehle" : t(faderName(Number(s)))}</span>
              ${inSpur.map((x, i) => `<span class="tc-e ${x.aktion} ${x === gewaehlt ? "gewaehlt" : ""}" data-e="${liste.indexOf(x)}"
                  style="left:${x.t * px}px;top:${NAME_H + z[i] * ZEILE_H}px" title="${zeit(x.t)} · ${t(etikett(x))}">${t(etikett(x))}</span>`).join("")}
            </div>`;
          }).join("")}
          ${sp.length ? "" : `<p class="tc-tipp leise">Noch keine Spur: „+ Spur“ für einen Fader, oder ● und dann Go auf den Fadern drücken.</p>`}
          <div class="tc-ende" style="left:${(e.dauer_s ?? 300) * px}px" title="Ende"></div>
          <div class="tc-marke"></div>
        </div></div>
        <div class="tc-ereignis">${gewaehlt ? inspektor(gewaehlt) : `<span class="leise">Ereignis antippen zum Ändern · Doppelklick in eine Spur = neues Ereignis · Klick aufs Lineal = springen</span>`}</div>`;
      koerper.querySelector(".tc-feld").scrollLeft = scroll;
      transport();
    }

    function inspektor(x) {
      return `<label>Zeit <input type="number" min="0" step="0.1" data-i="t" value="${x.t}"> s</label>
        <select data-i="aktion">${[["cue", "Cue"], ["aus", "Off"], ["befehl", "Befehl"]].map(([k, n]) =>
          `<option value="${k}" ${x.aktion === k ? "selected" : ""}>${n}</option>`).join("")}</select>
        ${x.aktion === "befehl" ? `<input data-i="befehl" class="tc-befehl" value="${t(x.befehl)}" placeholder="zum Beispiel: Macro 2">`
          : `<label>Fader <input type="number" min="1" max="40" step="1" data-i="executor" value="${x.executor}"></label>`}
        ${x.aktion === "cue" ? `<label>Cue <input type="number" min="0.001" step="any" data-i="cue" value="${x.cue}"></label>` : ""}
        <button class="klein" data-tc="weg" title="Ereignis löschen (Taste Entf)">Löschen</button>`;
    }

    // Anzeige, die sich laufend ändert (ohne alles neu zu bauen)
    function transport() {
      const l = lauf();
      const e = eintrag();
      if (!e) return;
      const play = koerper.querySelector('[data-tc="play"]');
      if (!play) return;
      play.textContent = l && !l.pause && l.takt === "intern" ? "⏸" : "▶";
      play.classList.toggle("an", Boolean(l) && !l.pause);
      koerper.querySelector('[data-tc="aufnahme"]').classList.toggle("an", Boolean(l?.aufnahme));
      const status = koerper.querySelector(".tc-status");
      const text = l ? (l.aufnahme ? `● Aufnahme · ${l.neu} neu · Go/Off auf den Fadern, ● = speichern`
        : `${l.pause ? "angehalten" : "läuft"} · ${TAKT_TEXT[l.takt] ?? l.takt}`)
        : ctx.pult?.timecode ? `Timecode ${ctx.pult.timecode.nr} läuft gerade`
        : e.song ? `läuft beim Song-Start von „${e.song}“ von selbst mit` : "";
      if (status.textContent !== text) status.textContent = text;
    }

    function stelleJetzt() {
      const l = lauf();
      if (!l) return cursor;
      if (l.pause) return l.stelle;
      return live.stelle + (performance.now() - live.zeit) / 1000;
    }

    function tonSteuern(stelle) {
      const l = lauf(), e = eintrag();
      const soll = Boolean(l && !l.pause && l.takt === "intern" && e?.song && mitTon);
      if (!soll) { if (!ton.paused) ton.pause(); return; }
      if (tonSong !== e.song) {
        tonSong = e.song;
        ton.src = `${BASIS}/api/proben/${encodeURIComponent(e.song)}/ton`;
      }
      if (ton.paused) {
        if (ton.readyState >= 1) ton.currentTime = stelle;
        ton.play().catch(() => {});
      } else if (ton.readyState >= 1 && Math.abs(ton.currentTime - stelle) > 0.3) {
        ton.currentTime = stelle;
      }
    }

    function bild() {
      raf = requestAnimationFrame(bild);
      const marke = koerper.querySelector(".tc-marke");
      if (!marke) { if (!ton.paused) ton.pause(); return; }
      const stelle = stelleJetzt();
      const x = stelle * pxs();
      marke.style.transform = `translateX(${x}px)`;
      const anzeige = koerper.querySelector(".tc-zeit");
      const text = `${zeit(stelle)} / ${zeit(eintrag()?.dauer_s ?? 0)}`;
      if (anzeige && anzeige.textContent !== text) anzeige.textContent = text;
      tonSteuern(stelle);
      const feld = koerper.querySelector(".tc-feld");
      const l = lauf();
      if (feld && l && !l.pause && !ziehen && (x < feld.scrollLeft || x > feld.scrollLeft + feld.clientWidth - 30)) {
        feld.scrollLeft = Math.max(0, x - 60);          // die Marke bleibt sichtbar
      }
    }
    raf = requestAnimationFrame(bild);

    function stelleBei(ereignis) {
      const innen = koerper.querySelector(".tc-innen");
      return Math.max(0, (ereignis.clientX - innen.getBoundingClientRect().left) / pxs());
    }

    function liste() { return nachZeit(eintrag()?.ereignisse ?? []); }

    async function springen(stelle) {
      if (lauf()) {
        try { await ctx.aktion("timecode", { setzen: rund(stelle) }); } catch { /* Meldung kam schon */ }
        live = { stelle, zeit: performance.now() };
      } else {
        cursor = stelle;
      }
    }

    // --- Bedienen -----------------------------------------------------------------------------------------

    koerper.addEventListener("click", async (ereignis) => {
      const knopf = ereignis.target.closest("[data-tc]");
      if (knopf) {
        const was = knopf.dataset.tc;
        const l = lauf();
        try {
          if (was === "neu") return neu();
          if (was === "zoom-" || was === "zoom+") {
            const breite = koerper.querySelector(".tc-feld").clientWidth;
            const mitte = stelleJetzt();                        // die Abspielmarke bleibt in der Mitte
            zoom = Math.max(0, Math.min(ZOOM.length - 1, zoom + (was === "zoom+" ? 1 : -1)));
            zeigen();
            koerper.querySelector(".tc-feld").scrollLeft = Math.max(0, mitte * pxs() - breite / 2);
            return;
          }
          if (was === "anfang") return springen(0);
          if (was === "play") {
            if (!l) {
              if (ctx.pult?.timecode && !confirm(`Timecode ${ctx.pult.timecode.nr} läuft gerade. Stoppen und diesen abspielen?`)) return;
              await ctx.aktion("timecode", { nr, ab_s: rund(cursor) });
              live = { stelle: cursor, zeit: performance.now() };
            } else if (l.takt === "intern") {
              await ctx.aktion("timecode", { pause: true });
            } else {
              meldung("Er folgt gerade dem Song: Anhalten geht beim Song.");
            }
            return;
          }
          if (was === "stopp") {
            if (l) { cursor = l.stelle; await ctx.aktion("timecode", { stopp: true }); await ctx.poolsLaden(); }
            return;
          }
          if (was === "aufnahme") {
            if (l?.aufnahme) {
              await ctx.aktion("timecode", { aufnahme_ende: true });
              await ctx.poolsLaden();
              meldung("Aufnahme gespeichert.", "ok");
            } else {
              await ctx.aktion("timecode", { aufnahme: nr, ab_s: rund(l ? l.stelle : cursor) });
              meldung("Aufnahme läuft: Go, Go−, Goto und Off auf den Fadern kommen hinein.", "ok");
            }
            return;
          }
          if (was === "spur") {
            const n = Number(prompt("Spur für welchen Fader? (1 bis 40)", ""));
            if (!Number.isInteger(n) || n < 1 || n > 40) return;
            extraSpuren.add(n);
            zeigen();
            return;
          }
          if (was === "befehl") {
            const text = prompt(`Befehl bei ${zeit(stelleJetzt())} (zum Beispiel: Macro 2, Group 1 At 50):`, "");
            if (!text?.trim()) return;
            const neu = { t: rund(stelleJetzt()), aktion: "befehl", befehl: text.trim() };
            gewaehlt = neu;
            return speichern({ ereignisse: [...liste(), neu] });
          }
          if (was === "weg" && gewaehlt) {
            const rest = liste().filter((x) => x !== gewaehlt);
            gewaehlt = null;
            return speichern({ ereignisse: rest });
          }
        } catch { /* Meldung kam schon */ }
        return;
      }
      if (ereignis.target.closest(".tc-e")) return;              // Auswahl macht pointerdown
      if (ereignis.target.closest("[data-tc-klick], .tc-spur") && !ereignis.target.closest(".tc-spurname")) {
        springen(stelleBei(ereignis));
      }
    });

    koerper.addEventListener("dblclick", (ereignis) => {
      const spur = ereignis.target.closest(".tc-spur");
      if (!spur || ereignis.target.closest(".tc-e")) return;
      const stelle = rund(stelleBei(ereignis));
      let neu;
      if (spur.dataset.spur === "befehl") {
        const text = prompt(`Befehl bei ${zeit(stelle)}:`, "");
        if (!text?.trim()) return;
        neu = { t: stelle, aktion: "befehl", befehl: text.trim() };
      } else {
        const ex = Number(spur.dataset.spur);
        const davor = liste().filter((x) => x.executor === ex && x.aktion === "cue" && x.t <= stelle).pop();
        neu = { t: stelle, executor: ex, aktion: "cue", cue: davor ? Math.floor(davor.cue) + 1 : 1 };
      }
      gewaehlt = neu;
      extraSpuren.delete(Number(spur.dataset.spur));
      speichern({ ereignisse: [...liste(), neu] });
    });

    koerper.addEventListener("pointerdown", (ereignis) => {
      const block = ereignis.target.closest(".tc-e");
      if (!block) return;
      const x = liste()[Number(block.dataset.e)];
      if (!x) return;
      gewaehlt = x;
      koerper.querySelectorAll(".tc-e.gewaehlt").forEach((b) => b.classList.remove("gewaehlt"));
      block.classList.add("gewaehlt");
      koerper.querySelector(".tc-ereignis").innerHTML = inspektor(x);
      ziehen = { x, block, x0: ereignis.clientX, t0: x.t, bewegt: false };
      block.setPointerCapture(ereignis.pointerId);
    });
    koerper.addEventListener("pointermove", (ereignis) => {
      if (!ziehen) return;
      const dx = ereignis.clientX - ziehen.x0;
      if (!ziehen.bewegt && Math.abs(dx) < 3) return;
      ziehen.bewegt = true;
      let neu = Math.max(0, ziehen.t0 + dx / pxs());
      if (!ereignis.altKey) neu = Math.round(neu * 10) / 10;          // auf 0,1 s (mit ⌥ frei)
      ziehen.neu = rund(neu);
      ziehen.block.style.left = `${ziehen.neu * pxs()}px`;
      ziehen.block.title = zeit(ziehen.neu);
    });
    const loslassen = () => {
      if (!ziehen) return;
      const { x, bewegt, neu } = ziehen;
      ziehen = null;
      if (bewegt && neu !== undefined && neu !== x.t) {
        const kopie = { ...x, t: neu };
        gewaehlt = kopie;
        speichern({ ereignisse: liste().map((y) => (y === x ? kopie : y)) });
      }
    };
    koerper.addEventListener("pointerup", loslassen);
    koerper.addEventListener("pointercancel", loslassen);

    koerper.addEventListener("change", async (ereignis) => {
      const d = ereignis.target.dataset;
      const e = eintrag();
      if (d.tcWahl !== undefined) {
        if (ereignis.target.value === "neu") { await neu(); zeigen(); return; }
        nr = Number(ereignis.target.value);
        gewaehlt = null; extraSpuren = new Set(); cursor = 0;
        zeigen();
        return;
      }
      if (!e) return;
      if (d.tcSong !== undefined) {
        const name = ereignis.target.value || null;
        const s = songs.find((x) => x.name === name);
        const dauer = s && (!e.dauer_s || e.dauer_s === 300 || e.dauer_s < s.dauer_s) ? Math.ceil(s.dauer_s) : e.dauer_s;
        return speichern({ song: name, dauer_s: dauer });
      }
      if (d.tcDauer !== undefined) {
        const wert = Number(ereignis.target.value);
        if (wert >= 1) return speichern({ dauer_s: wert });
        return zeigen();
      }
      if (d.tcEndeaus !== undefined) return speichern({ ende_aus: ereignis.target.checked });
      if (d.tcTon !== undefined) { mitTon = ereignis.target.checked; return; }
      if (d.i !== undefined && gewaehlt) {
        const kopie = { ...gewaehlt };
        const wert = ereignis.target.value;
        if (d.i === "t") kopie.t = rund(Math.max(0, Number(wert) || 0));
        if (d.i === "executor") kopie.executor = Math.max(1, Math.min(40, Math.round(Number(wert) || 1)));
        if (d.i === "cue") kopie.cue = Number(wert) > 0 ? Number(wert) : kopie.cue;
        if (d.i === "befehl") kopie.befehl = wert.trim() || kopie.befehl;
        if (d.i === "aktion") {
          delete kopie.cue; delete kopie.befehl;
          if (wert === "befehl") {
            const text = prompt("Befehl:", "");
            if (!text?.trim()) return zeigen();
            delete kopie.executor;
            kopie.befehl = text.trim();
          } else {
            kopie.executor = gewaehlt.executor ?? 1;
            if (wert === "cue") kopie.cue = gewaehlt.cue ?? 1;
          }
          kopie.aktion = wert;
        }
        const alt = gewaehlt;
        gewaehlt = kopie;
        return speichern({ ereignisse: liste().map((y) => (y === alt ? kopie : y)) });
      }
    });

    koerper.addEventListener("keydown", (ereignis) => {
      if (!ereignis.target.classList?.contains("tc-feld")) return;
      if ((ereignis.key === "Delete" || ereignis.key === "Backspace") && gewaehlt) {
        ereignis.preventDefault();
        ereignis.stopPropagation();                     // nicht an die Tasten des Pults weitergeben
        const rest = liste().filter((x) => x !== gewaehlt);
        gewaehlt = null;
        speichern({ ereignisse: rest });
      }
    });

    zeigen();
    return {
      aktualisieren(art) {
        if (art === "timecode") {
          if (ctx.timecodeNr != null && ctx.timecodeNr !== nr) { nr = ctx.timecodeNr; gewaehlt = null; extraSpuren = new Set(); cursor = 0; }
          zeigen();
          return;
        }
        if (art === "pools") { zeigen(); return; }
        if (art === "live" || art === "pult") {
          const l = lauf();
          if (l) live = { stelle: l.stelle, zeit: performance.now() };
          transport();
        }
      },
      abbauen() {
        cancelAnimationFrame(raf);
        ton.pause();
        ton.removeAttribute("src");
      },
    };
  },
};
