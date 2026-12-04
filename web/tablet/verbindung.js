// Die Live-Verbindung zum MacBook (WebSocket). Hält den Stand aktuell, schickt Befehle, verbindet sich selbst neu.
// Ohne Verbindung ändert das iPad nie das Licht: Tasten sind dann grau, das Licht läuft am MacBook weiter.
import { erinnern, merken, meldung } from "./hilfe.js";

const zuhoerer = new Set();
export const stand = { fest: null, z: { exec: {} }, verbunden: false, rtt: null, version: null, abgelehnt: false };
let ws = null;
let seq = 0;
const offen = new Map();          // seq -> {fertig, fehler, uhr}
let warten = 250;
let pingUhr = null;
let neuUhr = null;
// Halbtotes WLAN: Die Verbindung ist nicht zu, aber nichts kommt mehr durch. Safari merkt das oft erst nach Minuten.
// Das MacBook antwortet jede Sekunde auf „ping“ – kommt 2,5 s lang gar nichts, verbinden wir selbst neu.
const STILL_MS = 2500;
const AUFBAU_MS = 4000;           // so lange darf der Verbindungsaufbau dauern
let zuletzt = 0;                  // wann zuletzt etwas vom MacBook kam (oder der Aufbau begann)

export function abonnieren(f) { zuhoerer.add(f); return () => zuhoerer.delete(f); }
function melden(teile) { for (const f of zuhoerer) { try { f(stand, teile); } catch (e) { console.error(e); } } }

export function token() { return erinnern("token"); }
export function abmelden() { merken("token", null); location.reload(); }

// Wo gekoppelt wird: Safari und das Symbol auf dem Home-Bildschirm merken sich die Kopplung getrennt.
export const IST_IOS = /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
export const IM_SYMBOL = window.navigator.standalone === true || matchMedia("(display-mode: standalone)").matches;
export const KOPPEL_ART = IM_SYMBOL ? "symbol" : IST_IOS ? "safari" : "browser";

export async function koppeln(pin, name) {
  const antwort = await fetch("/pult/koppeln", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ pin, name, art: KOPPEL_ART }) });
  const daten = await antwort.json().catch(() => ({}));
  if (!antwort.ok) throw new Error(daten.fehler || "Koppeln ging nicht.");
  merken("token", daten.token);
  return daten;                     // {token, platz}: „licht“ = Lichtpult, sonst ein anderer Platz (/platz/)
}

export function verbinden() {
  clearTimeout(neuUhr);
  if (stand.abgelehnt) { stand.abgelehnt = false; melden(["abgelehnt"]); }
  if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) return;
  const adresse = `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/pult/ws`;
  const dieser = new WebSocket(adresse);
  ws = dieser;
  zuletzt = performance.now();
  dieser.onopen = () => { zuletzt = performance.now(); dieser.send(JSON.stringify({ typ: "hallo", token: token(), protokoll: 1, version: window.PULT_VERSION })); };
  dieser.onmessage = (e) => {
    zuletzt = performance.now();
    let n;
    try { n = JSON.parse(e.data); } catch { return; }
    if (n.typ === "fest") {
      if (window.PULT_VERSION && n.version && n.version !== window.PULT_VERSION) { location.reload(); return; }
      stand.fest = n;
      stand.version = n.version;
      if (!stand.verbunden) { stand.verbunden = true; warten = 250; }
      melden(["fest", "verbunden"]);
    } else if (n.typ === "zustand") {
      const teile = Object.keys(n).filter((k) => k !== "typ" && k !== "voll");
      for (const k of teile) {
        if (k === "exec") Object.assign(stand.z.exec, n.exec);
        else stand.z[k] = n[k];
      }
      melden(teile);
    } else if (n.typ === "antwort") {
      const warte = offen.get(n.seq);
      if (!warte) return;
      offen.delete(n.seq);
      clearTimeout(warte.uhr);
      if (n.ok) warte.fertig(n.ergebnis); else warte.fehler(new Error(n.fehler || "Ging nicht."));
    } else if (n.typ === "pong") {
      stand.rtt = Math.round(performance.now() - n.t);
    }
  };
  dieser.onclose = (e) => getrennt(dieser, e.code);
  dieser.onerror = () => {};
  clearInterval(pingUhr);
  pingUhr = setInterval(() => { if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ typ: "ping", t: performance.now() })); }, 1000);
}

function getrennt(dieser, code, text) {
  if (dieser !== ws) return;          // eine alte, schon ersetzte Verbindung
  ws = null;
  const warVerbunden = stand.verbunden;
  stand.verbunden = false;
  clearInterval(pingUhr);
  for (const [, w] of offen) { clearTimeout(w.uhr); w.fehler(new Error("Keine Verbindung zum MacBook.")); }
  offen.clear();
  melden(["verbunden"]);
  // Abgelehnt: Den Schlüssel NICHT löschen (vielleicht war es nur ein falsches MacBook oder ein Versehen) –
  // nicht endlos neu versuchen, sondern fragen: „Neu koppeln“ oder „Nochmal versuchen“.
  if (code === 4401) { stand.abgelehnt = true; melden(["abgelehnt"]); return; }
  if (warVerbunden) meldung(text || "Verbindung zum MacBook weg – das Licht läuft dort weiter. Verbinde neu …", "fehler");
  neuUhr = setTimeout(verbinden, warten);
  warten = Math.min(2000, warten * 2);
}

// Hängende Verbindung nicht abwarten: alte weg, sofort neu (das Licht läuft am MacBook ohnehin weiter)
function abreissen(text) {
  const alt = ws;
  if (!alt) return;
  alt.onopen = alt.onmessage = alt.onclose = alt.onerror = null;
  try { alt.close(); } catch {}
  warten = 250;
  getrennt(alt, 0, text);
}

setInterval(() => {
  if (!ws || document.hidden) return;
  const still = performance.now() - zuletzt;
  if (ws.readyState === WebSocket.OPEN && still > STILL_MS) {
    abreissen("Vom MacBook kommt nichts mehr (WLAN?) – das Licht läuft dort weiter. Verbinde neu …");
  } else if (ws.readyState === WebSocket.CONNECTING && still > AUFBAU_MS) {
    abreissen();
  }
}, 500);

// Befehl schicken. Gibt ein Promise zurück (Ergebnis oder Fehler mit Text vom MacBook).
export function befehl(was, felder = {}, { still = false } = {}) {
  return new Promise((fertig, fehler) => {
    if (!ws || ws.readyState !== WebSocket.OPEN || !stand.verbunden) {
      const f = new Error("Keine Verbindung zum MacBook.");
      if (!still) meldung(f.message, "fehler");
      return fehler(f);
    }
    seq += 1;
    const nummer = seq;
    const uhr = setTimeout(() => { offen.delete(nummer); fehler(new Error("Keine Antwort vom MacBook.")); }, was.startsWith("chat") ? 120000 : 8000);
    offen.set(nummer, { fertig, fehler: (e) => { if (!still) meldung(e.message, "fehler"); fehler(e); }, uhr });
    ws.send(JSON.stringify({ typ: "befehl", seq: nummer, was, ...felder }));
  });
}

// Fader: höchstens alle 30 ms senden, der letzte Wert kommt immer an (ohne Antwort abzuwarten)
const faderZeit = new Map();
const faderUhr = new Map();
export function faderSenden(nr, wert, art = "fader") {
  const jetzt = performance.now();
  clearTimeout(faderUhr.get(art + nr));
  const los = () => { faderZeit.set(art + nr, performance.now()); befehl(art, art === "grand" ? { wert } : { nr, wert }, { still: true }).catch(() => {}); };
  if (jetzt - (faderZeit.get(art + nr) || 0) > 30) los();
  else faderUhr.set(art + nr, setTimeout(los, 35));
}

document.addEventListener("visibilitychange", () => {
  if (!document.hidden) zuletzt = performance.now();         // nach dem Aufwachen: kurz Zeit für die erste Nachricht
  if (!document.hidden && (!ws || ws.readyState !== WebSocket.OPEN)) { warten = 250; verbinden(); }
});
