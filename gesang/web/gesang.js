// Gesang: eine Oberfläche für Mac-Fenster, Handy und iPad. Spricht mit dem Motor über /api/… (siehe Server.swift).
// Vom Mac selbst ohne PIN; aus dem WLAN mit dem Schlüssel aus der Kopplung (QR-Code + PIN am Mac).

const istLokal = ["127.0.0.1", "localhost", "::1", "[::1]"].includes(location.hostname);
let token = null;
try { token = localStorage.getItem("gesang-token"); } catch {}

const $ = (sel, wurzel = document) => wurzel.querySelector(sel);
function el(tag, attrs = {}, ...kinder) {
  const [name, ...klassen] = tag.split(".");
  const e = document.createElement(name);
  if (klassen.length) e.className = klassen.join(" ");
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "stil") Object.assign(e.style, v);
    else if (k === "text") e.textContent = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kinder.flat()) if (k !== null && k !== undefined && k !== false) e.append(k.nodeType ? k : document.createTextNode(String(k)));
  return e;
}
const runden = (x, n = 1) => Math.round(x * 10 ** n) / 10 ** n;
const zahl = (x, n = 1) => (Number.isFinite(x) ? runden(x, n).toLocaleString("de-DE") : "–");

async function api(pfad, daten, roh) {
  const kopf = {};
  if (!roh) kopf["Content-Type"] = "application/json";
  if (!istLokal && token) kopf["X-Gesang-Token"] = token;
  const a = await fetch(pfad, { method: daten === undefined ? "GET" : "POST", headers: kopf,
                                body: daten === undefined ? undefined : (roh ? daten : JSON.stringify(daten)) });
  const j = await a.json().catch(() => ({}));
  if (a.status === 401 && !istLokal) { koppelnZeigen(); throw new Error("nicht gekoppelt"); }
  if (!a.ok) throw new Error(j.fehler || a.statusText);
  return j;
}

// --- Zustand -------------------------------------------------------------------------------------------------
let einst = null;          // Einstellungen (von /api/einstellungen)
let stand = null;          // Stand (von /api/stand, 5-mal pro Sekunde)
let presets = { linien: [], eigene: [], komp: [] };
let ansicht = "uebersicht";
let fehlschlaege = 0;
let zeichnen = () => {};   // aktualisiert die gerade sichtbare Ansicht mit neuem Stand

const sendeplan = new Map();
/** Änderungen an einer Linie senden, beim Ziehen höchstens alle 80 ms. */
function setzen(i, werte, sofort = false) {
  Object.assign(einst.linien[i], werte);
  const offen = sendeplan.get(i) || { werte: {}, uhr: null };
  Object.assign(offen.werte, werte);
  sendeplan.set(i, offen);
  const los = () => {
    const w = offen.werte; offen.werte = {}; offen.uhr = null;
    api("/api/setzen", { linie: i, werte: w }).then((a) => { if (a.einstellungen) einstUebernehmen(a.einstellungen, i); }).catch(meldenFehler);
  };
  if (sofort) { clearTimeout(offen.uhr); los(); } else if (!offen.uhr) offen.uhr = setTimeout(los, 80);
}
function einstUebernehmen(neu, gerade) {
  // Während an einer Linie gezogen wird, nicht deren lokale Werte überschreiben
  for (let i = 0; i < neu.linien.length; i++) if (i !== gerade || !sendeplan.get(i)?.uhr) einst.linien[i] = neu.linien[i];
  Object.assign(einst, { geraet: neu.geraet, puffer: neu.puffer, handy_an: neu.handy_an });
}
// Rückgängig (nur Klang, pro Kanal). Noch nicht gesendete Änderungen zuerst schicken, sonst kämen sie danach an.
async function rueckgaengig(i) {
  const offen = sendeplan.get(i);
  if (offen?.uhr) {
    clearTimeout(offen.uhr); offen.uhr = null;
    const w = offen.werte; offen.werte = {};
    await api("/api/setzen", { linie: i, werte: w }).catch(() => {});
  }
  try {
    const a = await api("/api/rueckgaengig", { linie: i });
    einst = a.einstellungen;
    if (stand) stand.rueckgaengig = a.rueckgaengig;
    zeige(`linie${i}`);
    meldenOk("Rückgängig gemacht");
  } catch (f) { meldenFehler(f); }
}
document.addEventListener("keydown", (ev) => {
  // ⌘Z / Strg+Z in einem Kanal – aber nicht, während in einem Eingabefeld getippt wird (dort macht es der Browser)
  if (!(ev.metaKey || ev.ctrlKey) || ev.shiftKey || ev.key.toLowerCase() !== "z" || !ansicht.startsWith("linie")) return;
  if (["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement?.tagName) && document.activeElement.type !== "range"
      && document.activeElement.type !== "checkbox") return;
  ev.preventDefault();
  rueckgaengig(Number(ansicht.slice(5)));
});
// Meldungen bleiben ein paar Sekunden stehen (früher überschrieb die Anzeige sie nach 0,2 s – man sah nie, warum
// etwas nicht ging, zum Beispiel im Show-Modus am Handy)
let meldungBis = 0;
function meldenFehler(f) { const z = $("#zustand"); if (z) { z.textContent = f.message; z.className = "chip rot"; meldungBis = Date.now() + 6000; } }
function meldenOk(text) { const z = $("#zustand"); if (z) { z.textContent = text; z.className = "chip gruen"; meldungBis = Date.now() + 2500; } }

// --- Kopf, Banner, Reiter --------------------------------------------------------------------------------
function reiterBauen() {
  const r = $("#reiter");
  const eintraege = [["uebersicht", "Übersicht"], ...einst.linien.map((l, i) => [`linie${i}`, l.name || `Kanal ${i + 1}`]), ["setup", "Setup"]];
  r.replaceChildren(...eintraege.map(([id, name]) => el(`button${ansicht === id ? ".aktiv" : ""}`, { onclick: () => zeige(id) }, name)));
}

function kopfZeigen() {
  const z = $("#zustand"), banner = $("#banner");
  if (fehlschlaege >= 3) {
    z.textContent = "keine Verbindung"; z.className = "chip rot";
    banner.hidden = false; banner.className = "banner rot";
    banner.textContent = "GESANG ANTWORTET NICHT – AM PULT AUF DIE CLEAN-KANÄLE WECHSELN";
    return;
  }
  if (!stand) return;
  const texte = { laeuft: ["läuft", "gruen"], geraet_fehlt: ["Gerät fehlt", "rot"], fehler: ["Fehler", "rot"],
                  startet: ["startet …", "gelb"], ohne_geraet: ["ohne Ton-Gerät (Test)", "gelb"], beendet: ["beendet", "gelb"] };
  const [text, farbe] = texte[stand.zustand] || [stand.zustand, ""];
  if (Date.now() >= meldungBis) { z.textContent = text; z.className = `chip ${farbe}`; }
  $("#info").textContent = `${stand.geraet} · ${stand.rate ? runden(stand.rate / 1000, 1) + " kHz" : ""} · Puffer ${stand.puffer} · v${stand.version}`;
  const show = !!(stand.show_modus ?? einst?.show_modus);
  if (einst) einst.show_modus = show;
  $("#showchip").hidden = !show;
  document.body.classList.toggle("show", show);
  document.body.classList.toggle("handy", !istLokal);
  banner.hidden = !stand.banner;
  if (stand.banner) { banner.className = `banner ${stand.banner_art || "rot"}`; banner.textContent = stand.banner; }
}

function zeige(id) {
  ansicht = id;
  reiterBauen();
  const inhalt = $("#inhalt");
  if (id === "uebersicht") zeichnen = uebersicht(inhalt);
  else if (id === "setup") zeichnen = setup(inhalt);
  else zeichnen = detail(inhalt, Number(id.slice(5)));
  zeichnen();
}

// --- Pegel -----------------------------------------------------------------------------------------------
function pegelZeile(name) {
  const balken = el("div.balken", {}, el("i")), wert = el("span.leise", {}, "–");
  const zeile = el("div.pegel", {}, el("span", {}, name), balken, wert);
  zeile.setzen = (db) => {
    balken.firstChild.style.width = `${Math.max(0, Math.min(100, (db + 60) / 60 * 100))}%`;
    wert.textContent = db <= -119 ? "–" : `${zahl(db)} dB`;
  };
  return zeile;
}
function reduktionZeile(name) {
  const balken = el("div.balken.reduktion", {}, el("i")), wert = el("span.leise", {}, "0 dB");
  const zeile = el("div.pegel", {}, el("span", {}, name), balken, wert);
  zeile.setzen = (db) => {
    balken.firstChild.style.width = `${Math.max(0, Math.min(100, -db / 20 * 100))}%`;
    wert.textContent = `${zahl(db)} dB`;
  };
  return zeile;
}
function ampelArt(z) {
  return { ok: "ok", bypass: "gelb", stumm: "gelb", clean: "gelb", ausgelassen: "gelb", clean_fehler: "rot", kanal_fehlt: "rot" }[z] || "";
}
function zustandText(l) {
  const z = l.zustand;
  if (z === "ok") {
    if (l.eingang_still) return [`Vom X32 kommt auf USB ${l.eingang} nichts an (ganz still)`, "gelb"];
    if (l.uebersteuert) return ["Eingang übersteuert – am X32 den Gain dieses Kanals etwas zurückdrehen", "gelb"];
    return ["", ""];
  }
  if (z === "aus") return ["aus", ""];
  if (z === "bypass") return ["Effekte aus", "gelb"];
  if (z === "stumm") return ["stumm", "gelb"];
  if (z === "clean") return ["CLEAN (von Hand)", "gelb"];
  if (z === "ausgelassen") return [`${(l.ausgelassen || []).map((n) => (l.gruende?.[n] ? `${n} (${l.gruende[n]})` : n)).join(", ")} ausgelassen`, "gelb"];
  if (z === "clean_fehler") return [`CLEAN wegen Fehler${l.letzter_fehler ? " in " + l.letzter_fehler : ""}`, "rot"];
  if (z === "kanal_fehlt") return ["Kanal gibt es am Gerät nicht", "rot"];
  return [z, ""];
}

// --- Übersicht ---------------------------------------------------------------------------------------------
function uebersicht(wurzel) {
  const karten = einst.linien.map((l, i) => {
    const ampel = el("span.ampel");
    const ein = pegelZeile("Eingang"), aus = pegelZeile("Ausgang"), komp = reduktionZeile("Kompressor");
    const status = el("div.status-text");
    const knopf = (text, feld, extra = "") => el(`button${extra}`, { onclick: () => { setzen(i, { [feld]: !einst.linien[i][feld] }, true); zeichnen(); } }, text);
    const bypass = knopf("Effekte aus", "bypass"), clean = knopf("Clean", "clean"), stumm = knopf("Stumm", "stumm", ".rot");
    const erneut = el("button", { hidden: true, onclick: () => api("/api/erneut", { linie: i }).catch(meldenFehler) }, "Erneut versuchen");
    const preset = el("span.leise.klein");
    const kopf = el("header", {}, ampel, el("span", {}, l.name), el("span.rechts.klein", {}, `USB ${l.eingang} → ${l.ausgang}`));
    const karte = el("section.fenster", {}, kopf,
      el("div.inhalt", {}, preset, ein, aus, komp, status, el("div.knoepfe", {}, bypass, clean, stumm), erneut,
        el("p.klein", {}, el("a", { href: "#", onclick: (ev) => { ev.preventDefault(); zeige(`linie${i}`); } }, "Einstellen …"))));
    return { karte, ampel, ein, aus, komp, status, bypass, clean, stumm, erneut, preset, i };
  });
  // Szenen: der Klang aller 4 Kanäle unter einem Namen (nur Klang – An/Aus, Stumm und Kanäle bleiben)
  const szenenWahl = el("select", { onchange: () => { letzteSzene = szenenWahl.value; } });
  async function szenenFuellen(namen) {
    if (!namen) { try { namen = (await api("/api/szenen")).namen; } catch { namen = []; } }
    szenenWahl.replaceChildren(el("option", { value: "" }, namen.length ? "Szene wählen …" : "noch keine Szene"),
      ...namen.map((n) => el("option", { value: n, selected: n === letzteSzene }, n)));
  }
  szenenFuellen();
  const szeneLaden = el("button.haupt", { onclick: async () => {
    const name = szenenWahl.value;
    if (!name) return;
    try { einst = (await api("/api/szene/laden", { name })).einstellungen; letzteSzene = name; zeige("uebersicht"); meldenOk(`Szene „${name}“ geladen`); }
    catch (f) { meldenFehler(f); }
  } }, "Laden");
  const szeneSpeichern = el("button", { onclick: async () => {
    const name = (prompt("Name der Szene (zum Beispiel „Ballade“ oder „Rocksong“):", szenenWahl.value || "") || "").trim();
    if (!name) return;
    try { letzteSzene = name; await szenenFuellen((await api("/api/szene/speichern", { name })).namen); meldenOk(`Szene „${name}“ gespeichert`); }
    catch (f) { meldenFehler(f); }
  } }, "Jetzigen Klang als Szene speichern");
  const szeneLoeschen = el("button.rot", { onclick: async () => {
    const name = szenenWahl.value;
    if (!name || !confirm(`Szene „${name}“ löschen?`)) return;
    try { await szenenFuellen((await api("/api/szene/loeschen", { name })).namen); } catch (f) { meldenFehler(f); }
  } }, "Löschen");
  for (const k of [szeneLaden, szeneSpeichern, szeneLoeschen, szenenWahl]) k.classList.add("im-show-gesperrt");
  const szenenFenster = el("section.fenster", {}, el("header", {}, "Szenen (alle 4 Kanäle)"), el("div.inhalt", {},
    el("div.zeile", {}, szenenWahl, szeneLaden, szeneSpeichern, szeneLoeschen),
    el("p.leise.klein", {}, "Speichert den Klang aller Kanäle (EQ, Kompressor, De-Esser, Tonhöhe, Pegel). Laden blendet weich über; An/Aus, Stumm, Clean und die Kanal-Zuordnung bleiben. Pro Kanal geht es mit „Rückgängig“ zurück.")));
  wurzel.replaceChildren(el("div.streifen", {}, karten.map((k) => k.karte)), szenenFenster);
  return () => {
    for (const k of karten) {
      const l = einst.linien[k.i], s = stand?.linien?.[k.i] || {};
      k.karte.classList.toggle("aus", !l.an);
      k.ampel.className = `ampel ${l.an ? ampelArt(s.zustand) : ""}`;
      k.preset.textContent = l.an ? `${l.preset}${l.clean_kanal ? " · Clean am Pult: " + l.clean_kanal : ""}` : "aus (Setup → Kanal an)";
      k.ein.setzen(s.ein_db ?? -120); k.aus.setzen(s.aus_db ?? -120); k.komp.setzen(s.komp_db ?? 0);
      const [text, farbe] = zustandText(s);
      k.status.textContent = text; k.status.className = `status-text ${farbe}`;
      k.bypass.classList.toggle("an", !!l.bypass); k.clean.classList.toggle("an", !!l.clean); k.stumm.classList.toggle("an", !!l.stumm);
      k.erneut.hidden = !["ausgelassen", "clean_fehler"].includes(s.zustand);
    }
  };
}

// --- EQ: Formeln wie in Kette.swift (Audio EQ Cookbook) ---------------------------------------------------------
const RATE = 48000;
function koeffizienten(art, hz, db, q) {
  const f = Math.min(Math.max(hz, 10), RATE * 0.45), w0 = 2 * Math.PI * f / RATE;
  const cw = Math.cos(w0), sw = Math.sin(w0), qq = Math.max(q, 0.1), A = 10 ** (db / 40);
  let n0 = 1, n1 = 0, n2 = 0, d0 = 1, d1 = 0, d2 = 0;
  if (art === "hochpass" || art === "tiefpass") {
    const alpha = sw / (2 * qq);
    if (art === "hochpass") { n0 = (1 + cw) / 2; n1 = -(1 + cw); n2 = (1 + cw) / 2; }
    else { n0 = (1 - cw) / 2; n1 = 1 - cw; n2 = (1 - cw) / 2; }
    d0 = 1 + alpha; d1 = -2 * cw; d2 = 1 - alpha;
  } else if (art === "glocke") {
    const alpha = sw / (2 * qq);
    n0 = 1 + alpha * A; n1 = -2 * cw; n2 = 1 - alpha * A; d0 = 1 + alpha / A; d1 = -2 * cw; d2 = 1 - alpha / A;
  } else {
    // Kuhschwanz: q = Steilheit, 0,3…1 wie im Motor (darüber wird die Wurzel negativ)
    const alpha = sw / 2 * Math.sqrt((A + 1 / A) * (1 / Math.min(Math.max(qq, 0.3), 1) - 1) + 2), s = 2 * Math.sqrt(A) * alpha;
    if (art === "tief") {
      n0 = A * ((A + 1) - (A - 1) * cw + s); n1 = 2 * A * ((A - 1) - (A + 1) * cw); n2 = A * ((A + 1) - (A - 1) * cw - s);
      d0 = (A + 1) + (A - 1) * cw + s; d1 = -2 * ((A - 1) + (A + 1) * cw); d2 = (A + 1) + (A - 1) * cw - s;
    } else {
      n0 = A * ((A + 1) + (A - 1) * cw + s); n1 = -2 * A * ((A - 1) + (A + 1) * cw); n2 = A * ((A + 1) + (A - 1) * cw - s);
      d0 = (A + 1) - (A - 1) * cw + s; d1 = 2 * ((A - 1) - (A + 1) * cw); d2 = (A + 1) - (A - 1) * cw - s;
    }
  }
  return [n0 / d0, n1 / d0, n2 / d0, d1 / d0, d2 / d0];
}
function betragDb([b0, b1, b2, a1, a2], f) {
  const w = 2 * Math.PI * f / RATE, c1 = Math.cos(w), s1 = Math.sin(w), c2 = Math.cos(2 * w), s2 = Math.sin(2 * w);
  const zr = b0 + b1 * c1 + b2 * c2, zi = -(b1 * s1 + b2 * s2), nr = 1 + a1 * c1 + a2 * c2, ni = -(a1 * s1 + a2 * s2);
  return 10 * Math.log10((zr * zr + zi * zi) / Math.max(nr * nr + ni * ni, 1e-30));
}
function filterListe(l) {
  const liste = [];
  if (l.lowcut_an) {
    if (l.lowcut_steil >= 24) liste.push(koeffizienten("hochpass", l.lowcut_hz, 0, 0.541), koeffizienten("hochpass", l.lowcut_hz, 0, 1.307));
    else liste.push(koeffizienten("hochpass", l.lowcut_hz, 0, 0.707));
  }
  for (const b of l.baender) if (b.an && b.db !== 0) liste.push(koeffizienten(b.art, b.hz, b.db, b.q));
  if (l.highcut_an) liste.push(koeffizienten("tiefpass", l.highcut_hz, 0, 0.541), koeffizienten("tiefpass", l.highcut_hz, 0, 1.307));
  return liste;
}
const BAND_FARBEN = ["#f2c200", "#41c7e8", "#4fd16b", "#ff9f40", "#ff6fae", "#a98bff"];

function eqFeld(i, beiWahl) {
  const canvas = el("canvas.eq");
  let gewaehlt = -1, ziehen = null, letzterTipp = { punkt: -1, zeit: 0 };
  const fx = (f, w) => Math.log10(f / 20) / Math.log10(1000) * w;
  const xf = (x, w) => 20 * 10 ** (x / w * Math.log10(1000));
  const DB = 20;
  const fy = (db, h) => h / 2 - db / DB * (h / 2 - 12);
  const yd = (y, h) => (h / 2 - y) / (h / 2 - 12) * DB;

  function punkte(w, h) {
    const l = einst.linien[i];
    const p = l.baender.map((b, k) => ({ k, x: fx(b.hz, w), y: fy(b.art === "glocke" || b.art === "tief" || b.art === "hoch" ? b.db : 0, h),
                                         farbe: BAND_FARBEN[k], an: b.an, text: String(k + 1) }));
    p.push({ k: "lc", x: fx(l.lowcut_hz, w), y: h - 22, farbe: "#bbb", an: l.lowcut_an, text: "L" });
    p.push({ k: "hc", x: fx(l.highcut_hz, w), y: h - 22, farbe: "#bbb", an: l.highcut_an, text: "H" });
    return p;
  }

  function malen() {
    const r = canvas.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
    if (!r.width) return;
    if (canvas.width !== Math.round(r.width * dpr)) { canvas.width = Math.round(r.width * dpr); canvas.height = Math.round(r.height * dpr); }
    const g = canvas.getContext("2d"), w = r.width, h = r.height;
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, w, h);
    g.font = "11px -apple-system, sans-serif"; g.fillStyle = "#6b7075"; g.strokeStyle = "#24272b"; g.lineWidth = 1;
    for (const f of [50, 100, 200, 500, 1000, 2000, 5000, 10000]) {
      const x = fx(f, w); g.beginPath(); g.moveTo(x, 0); g.lineTo(x, h); g.stroke();
      g.fillText(f >= 1000 ? `${f / 1000}k` : String(f), x + 3, h - 4);
    }
    for (const d of [-18, -12, -6, 0, 6, 12, 18]) {
      const y = fy(d, h); g.strokeStyle = d === 0 ? "#3a3e43" : "#202326"; g.beginPath(); g.moveTo(0, y); g.lineTo(w, y); g.stroke();
      if (d) g.fillText(`${d > 0 ? "+" : ""}${d}`, 4, y - 3);
    }
    const liste = filterListe(einst.linien[i]);
    g.beginPath();
    for (let x = 0; x <= w; x += 2) {
      const f = xf(x, w);
      const db = liste.reduce((s, k) => s + betragDb(k, f), 0);
      const y = fy(Math.max(-DB - 6, Math.min(DB + 6, db)), h);
      x === 0 ? g.moveTo(x, y) : g.lineTo(x, y);
    }
    g.strokeStyle = einst.linien[i].bypass ? "#6b7075" : "#f2c200"; g.lineWidth = 2.5; g.stroke();
    g.lineTo(w, fy(0, h)); g.lineTo(0, fy(0, h)); g.closePath(); g.fillStyle = "rgba(242,194,0,0.08)"; g.fill();
    for (const p of punkte(w, h)) {
      g.beginPath(); g.arc(p.x, p.y, p.k === gewaehlt ? 13 : 10, 0, 2 * Math.PI);
      g.fillStyle = p.an ? p.farbe : "#3a3e43"; g.globalAlpha = p.an ? 0.95 : 0.6; g.fill(); g.globalAlpha = 1;
      if (p.k === gewaehlt) { g.strokeStyle = "#fff"; g.lineWidth = 2; g.stroke(); }
      g.fillStyle = "#111"; g.font = "bold 12px -apple-system, sans-serif"; g.textAlign = "center"; g.fillText(p.text, p.x, p.y + 4); g.textAlign = "start";
    }
  }

  function treffer(x, y) {
    const r = canvas.getBoundingClientRect();
    let best = null, abst = 26;
    for (const p of punkte(r.width, r.height)) {
      const d = Math.hypot(p.x - x, p.y - y);
      if (d < abst) { abst = d; best = p; }
    }
    return best;
  }

  canvas.addEventListener("pointerdown", (ev) => {
    const r = canvas.getBoundingClientRect(), x = ev.clientX - r.left, y = ev.clientY - r.top;
    const p = treffer(x, y);
    if (!p) return;
    ev.preventDefault();
    const jetzt = performance.now();
    if (letzterTipp.punkt === p.k && jetzt - letzterTipp.zeit < 320) {      // Doppeltipp: an/aus
      if (p.k === "lc") setzen(i, { lowcut_an: !einst.linien[i].lowcut_an }, true);
      else if (p.k === "hc") setzen(i, { highcut_an: !einst.linien[i].highcut_an }, true);
      else { const b = einst.linien[i].baender.map((x) => ({ ...x })); b[p.k].an = !b[p.k].an; setzen(i, { baender: b }, true); }
      letzterTipp = { punkt: -1, zeit: 0 }; malen(); beiWahl(gewaehlt); return;
    }
    letzterTipp = { punkt: p.k, zeit: jetzt };
    gewaehlt = p.k; beiWahl(gewaehlt);
    ziehen = { id: ev.pointerId };
    canvas.setPointerCapture(ev.pointerId);
    malen();
  });
  canvas.addEventListener("pointermove", (ev) => {
    if (!ziehen || ev.pointerId !== ziehen.id) return;
    const r = canvas.getBoundingClientRect(), x = Math.max(0, Math.min(r.width, ev.clientX - r.left)), y = ev.clientY - r.top;
    const hz = Math.round(Math.max(20, Math.min(20000, xf(x, r.width))));
    if (gewaehlt === "lc") setzen(i, { lowcut_hz: Math.max(20, Math.min(400, hz)) });
    else if (gewaehlt === "hc") setzen(i, { highcut_hz: Math.max(2000, Math.min(20000, hz)) });
    else {
      const b = einst.linien[i].baender.map((x) => ({ ...x }));
      b[gewaehlt].hz = hz;
      b[gewaehlt].db = runden(Math.max(-18, Math.min(18, yd(y, r.height))), 1);
      setzen(i, { baender: b });
    }
    malen(); beiWahl(gewaehlt);
  });
  const loslassen = (ev) => { if (ziehen && ev.pointerId === ziehen.id) { ziehen = null; } };
  canvas.addEventListener("pointerup", loslassen);
  canvas.addEventListener("pointercancel", loslassen);
  canvas.addEventListener("wheel", (ev) => {                               // Mausrad: Güte (Q) des gewählten Bandes
    if (typeof gewaehlt !== "number" || gewaehlt < 0) return;
    ev.preventDefault();
    const b = einst.linien[i].baender.map((x) => ({ ...x }));
    b[gewaehlt].q = runden(Math.max(0.3, Math.min(b[gewaehlt].art === "glocke" ? 10 : 1, b[gewaehlt].q * (ev.deltaY > 0 ? 0.9 : 1.1))), 2);
    setzen(i, { baender: b }); malen(); beiWahl(gewaehlt);
  }, { passive: false });
  new ResizeObserver(malen).observe(canvas);
  return { canvas, malen, waehlen: (k) => { gewaehlt = k; malen(); } };
}

// --- Regler ---------------------------------------------------------------------------------------------------
function regler(i, name, feld, min, max, schritt, einheit, umrechnen) {
  const l = () => einst.linien[i];
  const anzeige = umrechnen || ((x) => x);
  const range = el("input", { type: "range", min, max, step: schritt, value: l()[feld] });
  const aus = el("output", {}, `${zahl(anzeige(l()[feld]), schritt < 1 ? 1 : 0)} ${einheit}`);
  range.addEventListener("input", () => {
    const v = Number(range.value);
    aus.textContent = `${zahl(anzeige(v), schritt < 1 ? 1 : 0)} ${einheit}`;
    setzen(i, { [feld]: v });
  });
  const zeile = el("div.regler", {}, el("span", {}, name), range, aus);
  zeile.auffrischen = () => { range.value = l()[feld]; aus.textContent = `${zahl(anzeige(l()[feld]), schritt < 1 ? 1 : 0)} ${einheit}`; };
  return zeile;
}
function schalter(i, text, feld, danach) {
  const box = el("input", { type: "checkbox" });
  box.checked = !!einst.linien[i][feld];
  box.addEventListener("change", () => { setzen(i, { [feld]: box.checked }, true); danach?.(); });
  const e = el("label.schalter", {}, box, text);
  e.auffrischen = () => { box.checked = !!einst.linien[i][feld]; };
  return e;
}

// --- Zuhause testen: Aufnahme pro Kanal (bleibt beim Preset-Wechsel), rechnet nach jeder Änderung neu ---------------
const probeJe = {};
let letzteSzene = "";      // die zuletzt gewählte Szene bleibt gewählt (die Übersicht baut sich nach dem Laden neu)
// Leise Handy-Memos auf Bühnenpegel anheben (wie am X32 mit richtig eingestelltem Gain). Gilt für alle Kanäle.
let angleichen = true;
try { angleichen = localStorage.getItem("gesang-angleichen") !== "0"; } catch {}
function mitToken(url) { return istLokal ? url : `${url}${url.includes("?") ? "&" : "?"}token=${encodeURIComponent(token || "")}`; }

// --- Kanal-Detail --------------------------------------------------------------------------------------------------
function detail(wurzel, i) {
  const l = () => einst.linien[i];
  const presetWahl = el("select");
  function presetsFuellen() {
    const gruppen = {};
    for (const p of presets.linien) (gruppen[p.gruppe] ||= []).push(p.name);
    if (presets.eigene.length) gruppen["Eigene"] = presets.eigene;
    presetWahl.replaceChildren(el("option", { value: "" }, "Preset wählen …"),
      ...Object.entries(gruppen).map(([g, namen]) => el("optgroup", { label: g }, namen.map((n) => el("option", { value: n }, n)))));
    presetWahl.value = "";
  }
  presetsFuellen();
  presetWahl.addEventListener("change", async () => {
    if (!presetWahl.value) return;
    try { const a = await api("/api/preset", { linie: i, name: presetWahl.value }); einst = a.einstellungen; zeige(`linie${i}`); } catch (f) { meldenFehler(f); }
  });
  const speichern = el("button", { onclick: async () => {
    const name = prompt("Name für dein Preset (zum Beispiel „Tom am Mikro“):", "");
    if (!name) return;
    try { presets.eigene = (await api("/api/preset/speichern", { linie: i, name })).eigene; presetsFuellen(); } catch (f) { alert(f.message); }
  } }, "Als eigenes Preset speichern");
  const zurueck = el("button", { onclick: () => rueckgaengig(i), disabled: !(stand?.rueckgaengig?.[i] > 0),
    title: "Letzte Klang-Änderung an diesem Kanal zurücknehmen (⌘Z). Stumm, Clean und Kanal-Zuordnung bleiben." }, "↶ Rückgängig");
  const neuLaden = el("button", { title: "EQ, Kompressor, De-Esser … wieder wie im Preset. Eingang, Ausgang und Limiter bleiben. Rückgängig geht.",
    onclick: async () => {
      try { const a = await api("/api/preset", { linie: i, name: l().preset }); einst = a.einstellungen; zeige(`linie${i}`); meldenOk(`Preset „${l().preset}“ neu geladen`); }
      catch (f) { meldenFehler(f); }
    } }, "Preset neu laden");

  // EQ
  const bandKarten = el("div.baender");
  const eq = eqFeld(i, (k) => bandKartenZeigen(k));
  function bandKartenZeigen(gewaehlt) {
    bandKarten.replaceChildren(...l().baender.map((b, k) => {
      const art = el("select", { onchange: (ev) => { const n = l().baender.map((x) => ({ ...x })); n[k].art = ev.target.value; setzen(i, { baender: n }, true); eq.malen(); } },
        ...[["glocke", "Glocke"], ["tief", "Tief-Shelf"], ["hoch", "Hoch-Shelf"]].map(([v, t]) => el("option", { value: v, selected: b.art === v }, t)));
      const zahlfeld = (feld, min, max, schritt) => el("input", { type: "number", min, max, step: schritt, value: b[feld],
        onchange: (ev) => { const n = l().baender.map((x) => ({ ...x })); n[k][feld] = Number(ev.target.value); setzen(i, { baender: n }, true); eq.malen(); } });
      const an = el("input", { type: "checkbox" }); an.checked = b.an;
      an.addEventListener("change", () => { const n = l().baender.map((x) => ({ ...x })); n[k].an = an.checked; setzen(i, { baender: n }, true); eq.malen(); bandKartenZeigen(gewaehlt); });
      return el(`div.band${k === gewaehlt ? ".gewaehlt" : ""}${b.an ? "" : ".aus"}`, { onclick: () => eq.waehlen(k) },
        el("b", { stil: { color: BAND_FARBEN[k] } }, `Band ${k + 1}`, an), art,
        el("label", {}, "Hz", zahlfeld("hz", 20, 20000, 1)), el("label", {}, "dB", zahlfeld("db", -18, 18, 0.5)),
        el("label", {}, "Q", zahlfeld("q", 0.3, b.art === "glocke" ? 10 : 1, 0.1)));
    }));
  }
  bandKartenZeigen(-1);
  const lowcut = el("div.zeile", {}, schalter(i, "Low-Cut", "lowcut_an", () => eq.malen()),
    el("select", { onchange: (ev) => { setzen(i, { lowcut_steil: Number(ev.target.value) }, true); eq.malen(); } },
      el("option", { value: 12, selected: l().lowcut_steil === 12 }, "12 dB/Okt"), el("option", { value: 24, selected: l().lowcut_steil === 24 }, "24 dB/Okt")),
    schalter(i, "High-Cut", "highcut_an", () => eq.malen()),
    el("span.leise.klein", {}, "Punkte ziehen · Doppeltipp = an/aus · Mausrad = Güte (Q)"));
  const eqFenster = el("section.fenster", {}, el("header", {}, "EQ (6 Bänder + Low-Cut + High-Cut)"),
    el("div.inhalt", {}, eq.canvas, lowcut, bandKarten));

  // Kompressor
  const kompWahl = el("select", { onchange: async (ev) => {
    if (!ev.target.value) return;
    try { const a = await api("/api/komp_preset", { linie: i, name: ev.target.value }); einst = a.einstellungen; kompRegler.forEach((r) => r.auffrischen?.()); } catch (f) { meldenFehler(f); }
  } }, el("option", { value: "" }, "Kompressor-Preset …"), ...presets.komp.map((n) => el("option", { value: n, selected: n === l().komp_preset }, n)));
  const kompRegler = [schalter(i, "an", "komp_an"), regler(i, "Schwelle", "komp_schwelle_db", -60, 0, 1, "dB"),
    regler(i, "Verhältnis", "komp_verhaeltnis", 1, 20, 0.5, ": 1"), regler(i, "Attack", "komp_attack_ms", 0.1, 100, 0.1, "ms"),
    regler(i, "Release", "komp_release_ms", 10, 1000, 5, "ms"), regler(i, "Aufholen", "komp_aufholen_db", 0, 24, 0.5, "dB")];
  const kompAnzeige = reduktionZeile("Reduktion");
  const kompFenster = el("section.fenster", {}, el("header", {}, "Kompressor"),
    el("div.inhalt", {}, el("div.zeile", {}, kompWahl, kompRegler[0]), ...kompRegler.slice(1), kompAnzeige));

  // De-Esser
  const deRegler = [schalter(i, "an", "deesser_an"), regler(i, "Frequenz", "deesser_hz", 2000, 12000, 100, "Hz"),
    regler(i, "Schwelle", "deesser_schwelle_db", -60, 0, 1, "dB"), regler(i, "Höchstens", "deesser_max_db", 0, 20, 0.5, "dB")];
  const deAnzeige = reduktionZeile("Reduktion");
  const deFenster = el("section.fenster", {}, el("header", {}, "De-Esser (scharfe S)"), el("div.inhalt", {}, ...deRegler, deAnzeige));

  // Tonhöhe
  const tonart = el("select", { onchange: (ev) => setzen(i, { tonhoehe_tonart: ev.target.value }, true) },
    ...["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "H"].map((n) => el("option", { value: n, selected: l().tonhoehe_tonart === n }, n)));
  const skala = el("select", { onchange: (ev) => setzen(i, { tonhoehe_skala: ev.target.value }, true) },
    ...[["chromatisch", "alle Töne"], ["dur", "Dur"], ["moll", "Moll"]].map(([v, t]) => el("option", { value: v, selected: l().tonhoehe_skala === v }, t)));
  const tonAnzeige = el("div.ton", {}, "–"), tonText = el("div.leise.klein");
  const tonFenster = el("section.fenster", {}, el("header", {}, "Tonhöhen-Korrektur"),
    el("div.inhalt", {}, schalter(i, "an (nur für Gesang)", "tonhoehe_an"), el("div.zeile", {}, "Tonart", tonart, skala),
      regler(i, "Stärke", "tonhoehe_staerke", 0, 1, 0.05, "%", (x) => x * 100), regler(i, "Tempo", "tonhoehe_tempo_ms", 0, 200, 5, "ms"),
      el("p.leise.klein", {}, "Tempo 0 = sofort (Roboter-Effekt), 30–60 ms = natürlich. Klingt es künstlich: Stärke runter."),
      tonAnzeige, tonText));

  // Hall und Echo (parallel zum trockenen Gesang, verzögern ihn nicht)
  const hallTeile = [schalter(i, "Hall an", "hall_an"),
    regler(i, "Anteil", "hall_mix", 0, 1, 0.05, "%", (x) => x * 100), regler(i, "Nachhall", "hall_zeit_s", 0.3, 6, 0.1, "s"),
    regler(i, "Vorverzög.", "hall_vor_ms", 0, 100, 5, "ms"), regler(i, "Dunkler", "hall_daempfung", 0, 0.9, 0.05, "%", (x) => Math.round(x / 0.9 * 100))];
  const echoTeile = [schalter(i, "Echo an", "echo_an"),
    regler(i, "Anteil", "echo_mix", 0, 1, 0.05, "%", (x) => x * 100), regler(i, "Zeit", "echo_ms", 30, 1200, 10, "ms"),
    regler(i, "Wiederholungen", "echo_rueckkopplung", 0, 0.75, 0.05, "%", (x) => Math.round(x / 0.75 * 100))];
  const effektWahl = (name, werte) => el("button.klein", { onclick: () => {
    setzen(i, werte, true);
    for (const r of [...hallTeile, ...echoTeile]) r.auffrischen?.();
  } }, name);
  const effektFenster = el("section.fenster", {}, el("header", {}, "Hall & Echo"), el("div.inhalt", {},
    el("div.zeile", {}, effektWahl("Kleiner Raum", { hall_an: true, hall_zeit_s: 0.8, hall_vor_ms: 10, hall_daempfung: 0.5, hall_mix: 0.2 }),
      effektWahl("Saal", { hall_an: true, hall_zeit_s: 1.8, hall_vor_ms: 25, hall_daempfung: 0.4, hall_mix: 0.25 }),
      effektWahl("Kirche", { hall_an: true, hall_zeit_s: 3.5, hall_vor_ms: 40, hall_daempfung: 0.3, hall_mix: 0.3 }),
      effektWahl("Platte (hell)", { hall_an: true, hall_zeit_s: 1.3, hall_vor_ms: 0, hall_daempfung: 0.05, hall_mix: 0.2 })),
    ...hallTeile,
    el("div.zeile", {}, effektWahl("Slapback", { echo_an: true, echo_ms: 110, echo_rueckkopplung: 0.1, echo_mix: 0.2 }),
      effektWahl("Ballade", { echo_an: true, echo_ms: 380, echo_rueckkopplung: 0.35, echo_mix: 0.2 })),
    ...echoTeile,
    el("p.leise.klein", {}, "Beides läuft neben dem Gesang her (er wird nicht verzögert). Achtung: Hat das X32 auf diesem Kanal schon einen Hall, ist es doppelt. Am X32 kann der Tontechniker den Hall nicht getrennt leiser machen – dort hier den Anteil ändern.")));
  effektFenster.classList.add("im-show-gesperrt");

  // Pegel und Ausgang
  const ein = pegelZeile("Eingang"), aus = pegelZeile("Ausgang"), lim = reduktionZeile("Limiter");
  const pegelRegler = [regler(i, "Eingang", "eingang_db", -30, 30, 0.5, "dB"), regler(i, "Ausgang", "ausgang_db", -60, 12, 0.5, "dB"),
    regler(i, "Limiter-Decke", "limiter_db", -20, 0, 0.5, "dB")];
  for (const r of pegelRegler) r.classList.add("im-show-gesperrt");
  // Einpegeln: 10 s zuhören (rohe Eingang, vor „Eingang“), dann Empfehlung für den Gain am X32
  const pegelErgebnis = el("p.klein");
  const einpegeln = el("button.im-show-gesperrt", { title: "10 Sekunden zuhören, während jemand so laut singt wie im Konzert. Danach steht hier, wie viel Gain am X32 fehlt oder zu viel ist.",
    onclick: async () => {
      einpegeln.disabled = true;
      let rest = 10;
      einpegeln.textContent = `Jetzt laut singen … ${rest}`;
      const uhr = setInterval(() => { rest -= 1; if (rest > 0) einpegeln.textContent = `Jetzt laut singen … ${rest}`; }, 1000);
      try {
        const e = await api("/api/einpegeln", { linie: i });
        const v = e.eingang_vorschlag_db;
        pegelErgebnis.className = `klein ${e.ok && Math.abs(e.x32_gain_db) < 2 ? "gruen-text" : "gelb-text"}`;
        pegelErgebnis.replaceChildren(e.text, v !== undefined ? el("br") : null, v !== undefined ? el("button.klein", { onclick: () => {
          setzen(i, { eingang_db: v }, true);
          for (const r of pegelRegler) r.auffrischen?.();
          pegelErgebnis.textContent = `„Eingang“ steht jetzt auf ${v > 0 ? "+" : ""}${zahl(v)} dB.`;
        } }, `Hier ausgleichen: „Eingang“ auf ${v > 0 ? "+" : ""}${zahl(v)} dB`) : null);
      } catch (f) { pegelErgebnis.className = "klein gelb-text"; pegelErgebnis.textContent = f.message; }
      clearInterval(uhr);
      einpegeln.disabled = false;
      einpegeln.textContent = "Einpegeln (10 s)";
    } }, "Einpegeln (10 s)");
  const pegelFenster = el("section.fenster", {}, el("header", {}, "Pegel"),
    el("div.inhalt", {}, ein, aus, lim, ...pegelRegler,
      el("div.knoepfe", {}, ...[["Effekte aus", "bypass", ""], ["Clean", "clean", ""], ["Stumm", "stumm", ".rot"]].map(([t, f, x]) => {
        const b = el(`button${x}${l()[f] ? ".an" : ""}`, { onclick: () => { setzen(i, { [f]: !l()[f] }, true); b.classList.toggle("an", !!l()[f]); eq.malen(); } }, t);
        return b;
      })), el("div.zeile", {}, einpegeln), pegelErgebnis));

  // Zuhause testen
  const ergebnis = el("div.probe");
  const datei = el("input", { type: "file", accept: "audio/*", hidden: true });
  const ablage = el("div.ablage", {}, "Aufnahme hierher ziehen oder ", el("a", { href: "#", onclick: (ev) => { ev.preventDefault(); datei.click(); } }, "Datei wählen"),
    el("br"), el("span.klein", {}, "zum Beispiel ein Sprachmemo vom Handy. Bearbeitet mit diesem Kanal, dann vorher/nachher anhören."));
  function infoText(p) {
    const m = p.messung || {}, l = einst.linien[i], a = p.aufnahme || {};
    let text = "";
    if (a.kanaele > 1) text += a.genutzt > 1 ? "Stereo: beide Kanäle gemischt. " : "Stereo, aber nur ein Kanal belegt: der wird genommen. ";
    if (a.angleichen && Math.abs(a.angleichen_db) >= 1) text += `Aufnahme ${a.angleichen_db > 0 ? "angehoben" : "abgesenkt"} um ${zahl(Math.abs(a.angleichen_db))} dB (laute Stellen vorher ${zahl(a.laut_dbfs)} dBFS, jetzt wie am X32). `;
    else if (!a.angleichen && a.laut_dbfs < -26) text += `Die Aufnahme ist leise (laute Stellen ${zahl(a.laut_dbfs)} dBFS, am X32 etwa −18). `;
    text += `Kompressor drückt bis ${zahl(m.komp_min_db)} dB, De-Esser bis ${zahl(m.deesser_min_db)} dB, Limiter bis ${zahl(m.limiter_min_db)} dB.`;
    // Handy-Aufnahmen sind oft leise: Dann erreicht der Ton die Schwelle nie und der Kompressor tut (fast) nichts
    if (l.komp_an && (m.komp_min_db ?? 0) > -1.5) text += ` Der Kompressor greift kaum – die Aufnahme ist leiser als seine Schwelle (${zahl(l.komp_schwelle_db)} dB). ${a.angleichen ? "Schwelle runter" : "„Auf Bühnenpegel angleichen“ einschalten, Schwelle runter"} oder „Eingang“ hoch (wie am X32 der Gain).`;
    p.el.info.textContent = text;
  }
  function probeZeigen() {
    const p = probeJe[i];
    if (!p) { ergebnis.replaceChildren(); return; }
    const vor = el("audio", { controls: true, preload: "auto", src: mitToken(p.vorher) });
    const nach = el("audio", { controls: true, preload: "auto", src: mitToken(p.nachher) });
    const info = el("span.leise.klein");
    // Vorher ↔ Nachher an derselben Stelle umschalten: So hört man den Unterschied direkt
    const ab = el("button", { onclick: () => {
      const von = !vor.paused ? vor : !nach.paused ? nach : null;
      const zu = von === nach ? vor : nach;
      const t = von ? von.currentTime : Math.max(vor.currentTime, nach.currentTime);
      if (von) von.pause();
      zu.currentTime = t;
      zu.play().catch(() => {});
      ab.textContent = zu === vor ? "Spielt: VORHER – umschalten" : "Spielt: NACHHER – umschalten";
    } }, "Vorher ↔ Nachher");
    vor.addEventListener("play", () => nach.pause());
    nach.addEventListener("play", () => vor.pause());
    const gleich = el("input", { type: "checkbox" });
    gleich.checked = angleichen;
    if (p.aufnahme && p.aufnahme.angleichen !== angleichen) p.einst = null;   // in einem anderen Kanal umgeschaltet
    gleich.addEventListener("change", () => {
      angleichen = gleich.checked;
      try { localStorage.setItem("gesang-angleichen", angleichen ? "1" : "0"); } catch {}
      p.einst = null;                                  // die Schleife unten rechnet gleich neu (nie zwei gleichzeitig)
      info.textContent = "rechnet neu …";
    });
    p.el = { vor, nach, info, ab, gleich };
    ergebnis.replaceChildren(
      el("label.schalter", { title: "Handy-Aufnahmen sind oft viel leiser als Gesang am Pult. Dann arbeiten Kompressor und De-Esser nicht wie live. Vorher und Nachher hören dieselbe angeglichene Fassung." },
        gleich, "Auf Bühnenpegel angleichen"),
      el("p", {}, el("b", {}, "Vorher")), vor,
      el("p", {}, el("b", {}, "Nachher"), el("span.leise.klein", {}, " – mit den Einstellungen von jetzt (rechnet nach jeder Änderung neu)")), nach,
      el("div.zeile", {}, ab, info));
    infoText(p);
  }
  async function neuBerechnen(p, jetzt) {
    p.laeuft = true;
    p.el.info.textContent = "rechnet neu …";
    try {
      const a = await api(`/api/datei/${p.id}/neu?linie=${i}&angleichen=${angleichen ? 1 : 0}`, {});
      p.einst = jetzt; p.nachher = a.nachher; p.messung = a.messung; p.aufnahme = a.aufnahme;
      const tauschen = (spieler, url) => {
        const lief = !spieler.paused, t = spieler.currentTime;
        spieler.src = mitToken(url);
        spieler.addEventListener("loadedmetadata", () => { spieler.currentTime = Math.min(t, spieler.duration || t); if (lief) spieler.play().catch(() => {}); }, { once: true });
      };
      tauschen(p.el.nach, a.nachher);
      if (a.vorher && a.vorher !== p.vorher) { p.vorher = a.vorher; tauschen(p.el.vor, a.vorher); }
      infoText(p);
    } catch (f) {
      p.einst = jetzt;
      p.el.info.textContent = f.message;
      if (/gibt es nicht mehr/.test(f.message)) delete probeJe[i];
    }
    p.laeuft = false;
  }
  async function hochladen(f) {
    ergebnis.replaceChildren(el("p.leise", {}, "bearbeite …"));
    try {
      const jetzt = JSON.stringify(einst.linien[i]);
      const a = await api(`/api/datei?linie=${i}&name=${encodeURIComponent(f.name)}&angleichen=${angleichen ? 1 : 0}`, f, true);
      probeJe[i] = { id: a.id, vorher: a.vorher, nachher: a.nachher, messung: a.messung, aufnahme: a.aufnahme, einst: jetzt, wartet: jetzt, seit: 0, laeuft: false };
      probeZeigen();
    } catch (f) { ergebnis.replaceChildren(el("p.status-text.rot", {}, f.message)); }
  }
  datei.addEventListener("change", () => datei.files[0] && hochladen(datei.files[0]));
  ablage.addEventListener("dragover", (ev) => { ev.preventDefault(); ablage.classList.add("drueber"); });
  ablage.addEventListener("dragleave", () => ablage.classList.remove("drueber"));
  ablage.addEventListener("drop", (ev) => { ev.preventDefault(); ablage.classList.remove("drueber"); if (ev.dataTransfer.files[0]) hochladen(ev.dataTransfer.files[0]); });
  const probeFenster = el("section.fenster.im-show-weg", {}, el("header", {}, "Zuhause testen"), el("div.inhalt", {}, ablage, datei, ergebnis));
  for (const f of [kompFenster, deFenster, tonFenster, presetWahl, speichern, zurueck, neuLaden]) f.classList.add("im-show-gesperrt");

  const status = el("div.status-text");
  const kopf = el("section.fenster", {}, el("header", {}, `${l().name} · USB ${l().eingang} → ${l().ausgang}`,
    el("span.rechts", {}, l().an ? "" : "Kanal ist aus (Setup)")),
    el("div.inhalt", {}, el("div.zeile", {}, presetWahl, speichern, zurueck, neuLaden, el("span.leise", {}, `Aktuell: ${l().preset}`)), status));
  wurzel.replaceChildren(kopf, el("div.detail", {}, el("div", {}, eqFenster, kompFenster, deFenster),
    el("div", {}, pegelFenster, tonFenster, effektFenster, probeFenster)));
  requestAnimationFrame(() => eq.malen());
  probeZeigen();                                       // eine schon hochgeladene Aufnahme wieder zeigen (z. B. nach Preset-Wechsel)
  return () => {
    const schritte = stand?.rueckgaengig?.[i] ?? 0;
    zurueck.disabled = schritte === 0;
    zurueck.textContent = schritte ? `↶ Rückgängig (${schritte})` : "↶ Rückgängig";
    // Einstellung geändert? 0,6 s nach der letzten Änderung die Aufnahme neu bearbeiten
    const p = probeJe[i];
    if (p && p.el) {
      const jetzt = JSON.stringify(einst.linien[i]);
      if (jetzt !== p.wartet) { p.wartet = jetzt; p.seit = Date.now(); }
      if (jetzt !== p.einst && !p.laeuft && Date.now() - p.seit > 600) neuBerechnen(p, jetzt);
    }
    const s = stand?.linien?.[i] || {};
    ein.setzen(s.ein_db ?? -120); aus.setzen(s.aus_db ?? -120); lim.setzen(s.limiter_db ?? 0);
    kompAnzeige.setzen(s.komp_db ?? 0); deAnzeige.setzen(s.deesser_db ?? 0);
    const [text, farbe] = zustandText(s);
    status.textContent = text; status.className = `status-text ${farbe}`;
    if (l().tonhoehe_an && s.ton) {
      tonAnzeige.textContent = s.ton;
      tonText.textContent = `gesungen ${s.ton_cent > 0 ? "+" : ""}${s.ton_cent} Cent · korrigiert ${s.korrektur_cent > 0 ? "+" : ""}${s.korrektur_cent} Cent`;
    } else { tonAnzeige.textContent = "–"; tonText.textContent = l().tonhoehe_an ? "kein klarer Ton" : "aus"; }
  };
}

// --- Setup ------------------------------------------------------------------------------------------------------
function setup(wurzel) {
  const geraetWahl = el("select");
  api("/api/geraete").then((g) => {
    const namen = g.filter((x) => x.eingaenge > 0 && x.ausgaenge > 0).map((x) => x.name);
    if (!namen.includes(einst.geraet)) namen.unshift(einst.geraet);
    geraetWahl.replaceChildren(...namen.map((n) => el("option", { value: n, selected: n === einst.geraet }, n)));
  }).catch(() => {});
  geraetWahl.addEventListener("change", () => api("/api/setzen", { global: { geraet: geraetWahl.value } }).then((a) => { einst = a.einstellungen; }).catch(meldenFehler));
  const puffer = el("select", { onchange: (ev) => api("/api/setzen", { global: { puffer: Number(ev.target.value) } }).then((a) => { einst = a.einstellungen; }).catch(meldenFehler) },
    ...[32, 64, 128, 256].map((p) => el("option", { value: p, selected: einst.puffer === p }, `${p} Proben (${runden(p / 48, 1)} ms)`)));

  const zeilen = einst.linien.map((l, i) => {
    const feld = (f, typ, extra = {}) => {
      const e = el("input", { type: typ, value: l[f], ...extra });
      if (typ === "checkbox") e.checked = !!l[f];
      e.addEventListener("change", () => setzen(i, { [f]: typ === "checkbox" ? e.checked : typ === "number" ? Number(e.value) : e.value }, true));
      return e;
    };
    return el("tr", {}, el("td", {}, feld("an", "checkbox")), el("td", {}, feld("name", "text", { maxlength: 24, stil: { width: "120px" } })),
      el("td", {}, feld("eingang", "number", { min: 1, max: 32 })), el("td", {}, feld("ausgang", "number", { min: 1, max: 32 })),
      el("td", {}, feld("ausgang_stereo", "checkbox")), el("td", {}, feld("clean_kanal", "text", { maxlength: 24, placeholder: "z. B. Kanal 1", stil: { width: "120px" } })),
      el("td", {}, el("button.klein", { disabled: !!einst.show_modus, title: "2 s lang 1 kHz (leise, −30 dBFS) statt Gesang auf diesem Rückweg – so hört man am Pult, ob der Rückweg-Kanal stimmt.",
        onclick: async (ev) => {
          if (!confirm(`Testton auf dem Rückweg von „${l.name}“ (USB ${l.ausgang}): 2 Sekunden 1 kHz, leise, statt Gesang. Am Pult auf dem Rückweg-Kanal hören. Jetzt?`)) return;
          const k = ev.currentTarget;
          try { await api("/api/testton", { linie: i }); k.textContent = "♪ läuft …"; setTimeout(() => { k.textContent = "Testton"; }, 2000); }
          catch (f) { meldenFehler(f); }
        } }, "Testton")));
  });

  const kopplung = el("div");
  async function kopplungZeigen() {
    if (!istLokal) { kopplung.replaceChildren(el("p.leise", {}, "Koppeln geht nur am Mac.")); return; }
    try {
      const k = await api("/api/koppeln/liste");
      kopplung.replaceChildren(
        el("p", {}, "Gesang am Handy oder iPad bedienen (gleiches WLAN): „Handy koppeln“ drücken, QR-Code mit der Kamera scannen, PIN bestätigen."),
        el("div.zeile", {}, el("button.haupt", { onclick: koppelFenster }, "Handy koppeln"),
          k.handy_an ? el("button", { onclick: () => api("/api/setzen", { global: { handy_an: false } }).then(kopplungZeigen) }, "Handy-Zugriff aus") : null,
          el("span.leise", {}, k.handy_an ? "Handy-Zugriff ist an" : "Handy-Zugriff ist aus (nur dieser Mac)")),
        k.gekoppelt.length ? el("table.tabelle", {}, el("tr", {}, el("th", {}, "Gerät"), el("th", {}, "seit"), el("th")),
          ...k.gekoppelt.map((g, n) => el("tr", {}, el("td", {}, g.name), el("td", {}, g.seit),
            el("td", {}, el("button.rot", { onclick: () => api("/api/koppeln/entfernen", { nummer: n }).then(kopplungZeigen) }, "Entfernen"))))) : el("p.leise", {}, "Noch kein Handy gekoppelt."));
    } catch (f) { kopplung.replaceChildren(el("p.status-text.rot", {}, f.message)); }
  }
  async function koppelFenster() {
    try {
      const f = await api("/api/koppeln/fenster", {});
      kopplung.prepend(el("div.fenster", {}, el("header", {}, "Jetzt mit dem Handy scannen (5 Minuten)"),
        el("div.inhalt", {}, el("img.qr", { src: f.qr, alt: "QR-Code" }), el("p", {}, "PIN: ", el("span.pin", {}, f.pin)),
          ...f.links.map((l) => el("p.klein", {}, l)))));
    } catch (f) { alert(f.message); }
  }
  kopplungZeigen();

  const warnungen = el("ul.leise.klein.protokoll");
  // Sicherheitsmodus (nach mehreren Abstürzen): alles läuft CLEAN, bis man hier normal weiterarbeitet
  const sicherFeld = el("section.fenster", { hidden: true }, el("header", {}, "Sicherheitsmodus"), el("div.inhalt", {},
    el("p", {}, "Der Ton-Motor ist mehrmals kurz hintereinander abgestürzt. Damit der Ton sicher ankommt, laufen alle Kanäle unbearbeitet (CLEAN). Deine Einstellungen sind gespeichert."),
    el("button.haupt", { onclick: () => api("/api/sicher_aus", {}).then(() => meldenOk("Normal weiter – die Einstellungen gelten wieder.")).catch(meldenFehler) }, "Normal weiterarbeiten")));
  let protokollZeit = 0;
  async function protokollLaden() {
    try {
      const p = await api("/api/protokoll?zeilen=60");
      warnungen.replaceChildren(...(p.zeilen.length ? p.zeilen.slice().reverse().map((t) => el("li", {}, t)) : [el("li", {}, "keine")]));
    } catch {}
  }
  // Check vor dem Konzert: alles, was Gesang selbst prüfen kann, als Liste mit Häkchen (nur Anzeige)
  const check = el("ul.check");
  let checkVorher = "";
  function checkZeigen() {
    if (!stand) return;
    const punkte = [];
    const punkt = (art, text) => punkte.push([art, text]);
    if (stand.zustand === "laeuft") punkt("ok", `Ton-Gerät „${stand.geraet}“ läuft (${runden(stand.rate / 1000, 1)} kHz, Puffer ${einst.puffer})`);
    if (stand.zustand === "laeuft") {
      const n = stand.aussetzer_10min ?? 0;
      punkt(n ? "warn" : "ok", n ? `Ton-Aussetzer: ${n} in den letzten 10 Minuten (Core Audio meldet Überlast). Andere Programme schließen; knackt es hörbar, Puffer 128.`
                                  : "Keine Ton-Aussetzer in den letzten 10 Minuten");
    }
    else punkt("rot", `Ton-Gerät: ${stand.meldung || stand.zustand}`);
    if (stand.mikrofon === "erlaubt") punkt("ok", "Gesang darf den Ton vom X32 lesen");
    else if (stand.mikrofon === "verweigert") punkt("rot", "Erlaubnis fehlt: Systemeinstellungen → Datenschutz & Sicherheit → Mikrofon → „Gesang“ einschalten");
    else if (stand.mikrofon === "offen") punkt("warn", "macOS fragt noch, ob Gesang den Ton lesen darf (Fenster „Mikrofon“ → Erlauben)");
    if (einst.puffer < 64) punkt("warn", "Puffer 32 ist sehr knapp – 64 nehmen, wenn es knackt");
    const aktiv = einst.linien.map((l, i) => [l, stand.linien?.[i] || {}]).filter(([l]) => l.an);
    if (!aktiv.length) punkt("warn", "Kein Kanal an (unten bei „an“ anhaken)");
    for (const [l, s] of aktiv) {
      if (s.zustand === "kanal_fehlt") punkt("rot", `${l.name}: USB ${l.eingang} oder ${l.ausgang} gibt es am Gerät nicht`);
      else if (s.eingang_still) punkt("rot", `${l.name}: Vom X32 kommt auf USB ${l.eingang} nichts an (Routing → Card Out prüfen)`);
      else if ((s.ein_db ?? -120) > -70) punkt("ok", `${l.name}: Ton kommt an (USB ${l.eingang} → zurück auf USB ${l.ausgang})`);
      else punkt("warn", `${l.name}: noch kein Ton – einmal ins Mikro sprechen`);
      if (s.uebersteuert) punkt("warn", `${l.name}: übersteuert – am X32 den Gain etwas zurückdrehen`);
      if ((l.clean_kanal || "").trim()) punkt("ok", `${l.name}: Clean-Kanal am Pult „${l.clean_kanal}“`);
      else punkt("warn", `${l.name}: Clean-Kanal eintragen (steht im Notfall im roten Banner)`);
    }
    if ((stand.banner || "").includes("denselben Rückweg")) punkt("rot", stand.banner);
    if (stand.lesefehler) punkt("warn", `${stand.lesefehler} Lesefehler seit dem Start`);
    const last = Math.round((stand.rechenzeit ?? 0) * 100);
    punkt(last < 60 ? "ok" : "warn", `Mac schafft es (höchstens ${last} % der Zeit pro Block)`);
    const schluessel = JSON.stringify(punkte);
    if (schluessel === checkVorher) return;
    checkVorher = schluessel;
    check.replaceChildren(...punkte.map(([art, text]) => el(`li.${art}`, {}, text)));
  }
  wurzel.replaceChildren(
    el("section.fenster", {}, el("header", {}, "Check vor dem Konzert"), el("div.inhalt", {}, check,
      el("p.leise.klein", {}, "Alles grün? Dann am Pult einmal auf den Rückweg-Kanal (zum Beispiel 25) hören und mit dem Clean-Kanal vergleichen."))),
    el("section.fenster", {}, el("header", {}, "Ton-Gerät"), el("div.inhalt", {},
      el("div.zeile", {}, "Gerät", geraetWahl, "Puffer", puffer),
      el("p.leise.klein", {}, "Am Abend: X32 per USB (heißt meist „X-USB“). Kleiner Puffer = wenig Verzögerung; knackt es, 128 nehmen."))),
    el("section.fenster", {}, el("header", {}, "Kanäle (USB-Kanäle vom und zum X32)"), el("div.inhalt", {},
      // Am Handy ist die Tabelle breiter als der Bildschirm: seitlich wischen (sonst wären „Clean am Pult“ und
      // „+ Kanal danach“ abgeschnitten und nicht erreichbar)
      el("div.tabelle-rahmen", {}, el("table.tabelle", {}, el("tr", {}, el("th", {}, "an"), el("th", {}, "Name"), el("th", {}, "Eingang"),
        el("th", {}, "Rückweg"), el("th", {}, "+ Kanal danach"), el("th", {}, "Clean am Pult"), el("th", {}, "Prüfen")), ...zeilen)),
      el("p.klein.gelb-text", {}, "Achtung: Eingang, Rückweg, Gerät oder Puffer ändern startet den Ton kurz neu – alle Gesang-Kanäle sind dann einen Moment still. Kanal an/aus, „Stumm“, „Clean“, „Effekte aus“, EQ und Presets unterbrechen nichts."),
      el("p.leise.klein", {}, "Am X32: Routing → Card Out 1–8 = „Local 1–8“ legt die Mikros 1–8 auf USB 1–8. Rückweg: Routing → Inputs 25–32 = „Card 9–16“, dann kommt USB 9 auf Kanal 25 an (USB 10 auf 26 …). Den Original-Kanal stumm direkt daneben legen: Das ist der Clean-Kanal für den Notfall."))),
    el("section.fenster", {}, el("header", {}, "Handy / iPad"), el("div.inhalt", {}, kopplung)),
    el("section.fenster", {}, el("header", {}, "Meldungen (Protokoll, auch frühere Starts)"), el("div.inhalt", {}, warnungen)));
  const showKnopf = el("button.haupt", { onclick: async () => {
    const an = !einst.show_modus;
    try { einst = (await api("/api/setzen", { global: { show_modus: an } })).einstellungen; zeige("setup"); }
    catch (f) { meldenFehler(f); }
  } });
  const showFeld = el("section.fenster", {}, el("header", {}, "Show-Modus"), el("div.inhalt", {},
    el("div.zeile", {}, istLokal ? showKnopf : el("span.leise", {}, "Ein- und ausschalten nur am Mac."), el("span", {}, einst.show_modus ? "AN" : "aus")),
    el("p.leise.klein", {}, "Für den Abend: Dann geht nichts, was den Ton kurz unterbricht (Eingang, Rückweg, Kanal an/aus, Gerät, Puffer) und kein „Zuhause testen“. Handys und iPads können nur noch Stumm, Clean, Effekte aus und den EQ bedienen. Klang am Mac ändern geht weiter.")));
  showKnopf.textContent = einst.show_modus ? "Show-Modus ausschalten" : "Show-Modus einschalten";
  if (einst.show_modus) {
    for (const e of [geraetWahl, puffer]) e.disabled = true;
    for (const z of zeilen) for (const e of z.querySelectorAll("input")) if (e.type !== "text") e.disabled = true;   // Namen gehen
  }
  wurzel.prepend(sicherFeld, showFeld);
  return () => {
    checkZeigen();
    sicherFeld.hidden = !stand?.sicher;
    if (Date.now() - protokollZeit > 3000) { protokollZeit = Date.now(); protokollLaden(); }
  };
}

// --- Koppeln am Handy --------------------------------------------------------------------------------------------
function koppelnZeigen() {
  if ($(".koppeln")) return;
  const pin = el("input", { inputmode: "numeric", maxlength: 6, placeholder: "PIN", value: new URLSearchParams(location.search).get("pin") || "" });
  const name = el("input", { value: "Handy", maxlength: 40, stil: { letterSpacing: "0", fontSize: "18px" } });
  const text = el("p.status-text.rot");
  $("#reiter").replaceChildren(); $("#banner").hidden = true;
  $("#inhalt").replaceChildren(el("div.koppeln", {}, el("h2", {}, "Gesang koppeln"),
    el("p", {}, "Am Mac im Programm „Gesang“: Setup → „Handy koppeln“. Dort steht die PIN (5 Minuten gültig)."),
    pin, name, el("button.haupt", { onclick: async () => {
      try {
        const a = await fetch("/api/koppeln", { method: "POST", headers: { "Content-Type": "application/json" },
                                               body: JSON.stringify({ pin: pin.value.trim(), name: name.value.trim() }) });
        const j = await a.json();
        if (!a.ok) throw new Error(j.fehler || "Koppeln ging nicht.");
        token = j.token;
        try { localStorage.setItem("gesang-token", token); } catch {}
        location.replace("/");
      } catch (f) { text.textContent = f.message; }
    } }, "Koppeln"), text));
}

// --- Start und Takt -------------------------------------------------------------------------------------------
async function start() {
  if (!istLokal && !token) { koppelnZeigen(); return; }
  try {
    einst = await api("/api/einstellungen");
    presets = await api("/api/presets");
  } catch (f) { if (!$(".koppeln")) { meldenFehler(f); setTimeout(start, 1500); } return; }
  zeige(ansicht);
  takt();
}
async function takt() {
  try {
    stand = await api("/api/stand");
    fehlschlaege = 0;
  } catch { fehlschlaege += 1; }
  kopfZeigen();
  try { zeichnen(); } catch (f) { console.error(f); }
  setTimeout(takt, 200);
}
start();
