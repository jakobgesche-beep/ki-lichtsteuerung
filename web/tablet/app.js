// Das iPad-Pult: Rahmen mit Kopfleiste (Verbindung, Ansichten, Musik), Master-Spalte rechts,
// Ansichten Wing / Programmieren / Phaser / Layout / Feld / Show / Setup, KI-Chat zum Hereinschieben.
// Phaser und Feld sind das frei belegbare Fenster-Feld vom MacBook (Station, mit größeren Flächen zum Tippen).
// Ohne Kopplung zuerst der Koppel-Bildschirm (PIN vom MacBook).
import { verbinden, koppeln, token, stand, abonnieren, befehl, IST_IOS, IM_SYMBOL } from "./verbindung.js";
import { el, t, tippen, erinnern, merken, meldung } from "./hilfe.js";
import { wingAnsicht } from "./wing.js";
import { masterSpalte } from "./master.js";
import { programmierenAnsicht } from "./programmieren.js";
import { showAnsicht } from "./show.js";
import { setupAnsicht, groesseAnwenden } from "./setup.js";
import { chatLeiste } from "./chat.js";
import { buehne2d } from "./buehne2d.js";
import { nachrichtBand } from "./nachrichten.js";

const ANSICHTEN = [["wing", "Wing", wingAnsicht], ["programmieren", "Programmieren", programmierenAnsicht],
  ["phaser", "Phaser", feldAnsicht("ipad_phaser", "Phaser")], ["buehne", "Layout", buehneAnsicht],
  ["feld", "Feld", feldAnsicht("ipad", "")], ["show", "Show", showAnsicht], ["setup", "Setup", setupAnsicht]];

// Das Fenster-Feld vom MacBook (dieselbe Oberfläche wie am zweiten Laptop) – mit eigenem gespeicherten Feld fürs
// iPad. Das iPad meldet sich mit seinem Kopplungs-Schlüssel an und bekommt dafür ein Cookie (nur für /station).
function feldAnsicht(bildschirm, startView) {
  return (wurzel) => {
    const rahmen = el("iframe.feld-rahmen", { title: "Fenster-Feld vom MacBook" });
    const hinweis = el("div.feld-hinweis", {}, "Lade das Feld vom MacBook …");
    wurzel.replaceChildren(el("section.feld-huelle", {}, hinweis, rahmen));
    let weg = false;
    rahmen.addEventListener("load", () => { if (rahmen.src) hinweis.hidden = true; });
    fetch("/station/anmelden", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token: token() }) })
      .then(async (antwort) => { if (!antwort.ok) throw new Error((await antwort.json().catch(() => ({}))).fehler || "keine Verbindung"); })
      .then(() => {
        if (weg) return;
        const frage = new URLSearchParams({ bildschirm, finger: "1", nur: "pult", ...(startView ? { start: startView } : {}) });
        rahmen.src = "/station/?" + frage;
      })
      .catch((fehler) => { hinweis.textContent = `Das Feld geht gerade nicht: ${fehler.message}`; });
    return () => { weg = true; rahmen.removeAttribute("src"); };
  };
}

function buehneAnsicht(wurzel) {
  const b = buehne2d({ beiTipp: (x, y) => befehl("followspot", { x, y }).catch(() => {}) });
  wurzel.replaceChildren(el("section.fenster.buehne-gross", {}, el("header", {}, "Bühne live · antippen = Follow-Spot (Köpfe zeigen dorthin)",
    tippen(el("button.taste.klein", {}, "Follow-Spot aus"), () => { b.punktZeigen(null); befehl("followspot", { aus: true }).catch(() => {}); })), b.element));
  b.aufbauSetzen(stand.fest?.aufbau);
  b.setzen(stand.z.buehne);
  const weg = abonnieren((s, teile) => {
    if (teile.includes("fest")) b.aufbauSetzen(s.fest?.aufbau);
    if (teile.includes("buehne")) b.setzen(s.z.buehne);
  });
  return () => { weg(); b.ende(); };
}

function koppelBildschirm({ neu = false } = {}) {
  const pin = new URLSearchParams(location.search).get("pin") || "";
  const pinFeld = el("input.eingabe.pin", { inputmode: "numeric", maxlength: 6, placeholder: "123456", value: pin, autocomplete: "one-time-code" });
  const name = el("input.eingabe", { value: erinnern("name", "iPad Licht"), maxlength: 40 });
  const text = el("p.leise");
  const knopf = tippen(el("button.taste.gruen.gross", {}, "Koppeln"), async () => {
    try {
      merken("name", name.value);
      const antwort = await koppeln(pinFeld.value.trim(), name.value.trim());
      // Neu laden: sauberer Start mit dem neuen Schlüssel (der alte wurde erst jetzt überschrieben).
      // Am MacBook für einen anderen Platz gekoppelt (Ton, Funk …)? Dann auf die Platz-Seite.
      // Zweiter Laptop: volle Oberfläche unter /station/.
      location.replace(antwort.ziel || (antwort.platz && antwort.platz !== "licht" ? "/platz/" : "/pult/"));
    } catch (e) { text.textContent = e.message; }
  });
  const formular = el("div.koppel-formular", {}, el("label", {}, "PIN vom MacBook", pinFeld),
    el("label", {}, "Name dieses iPads", name), knopf, text);
  // Safari und das Symbol auf dem Home-Bildschirm speichern getrennt: Eine Kopplung in Safari kennt das Symbol nicht.
  // Darum auf dem iPad in Safari zuerst „Zum Home-Bildschirm“ – das Formular gibt es hier nur auf Nachfrage.
  const nurSafari = IST_IOS && !IM_SYMBOL;
  const erstSymbol = nurSafari ? el("div.erst-symbol", {},
    el("h2", {}, "Zuerst aufs iPad legen"),
    el("ol", {},
      el("li", {}, "In Safari auf Teilen (□↑) → „Zum Home-Bildschirm“ → „Hinzufügen“."),
      el("li", {}, "Das neue Symbol „Lichtpult“ öffnen und dort die PIN eingeben.")),
    el("p.leise", {}, "Safari und das Symbol merken sich die Kopplung getrennt. Wer hier in Safari koppelt, muss im Symbol noch einmal koppeln.")) : null;
  const trotzdem = nurSafari ? tippen(el("button.taste.klein", {}, "Trotzdem hier in Safari koppeln"), () => {
    formular.hidden = false; trotzdem.remove(); setTimeout(() => pinFeld.focus(), 50);
  }) : null;
  if (nurSafari) formular.hidden = true;
  document.body.replaceChildren(el("main.koppeln", {},
    el("h1", {}, neu ? "Neu koppeln" : "Lichtpult koppeln"),
    erstSymbol || "",
    el("p", {}, "Am MacBook in der Lichtsteuerung: Setup → iPad → „iPad koppeln“. Dort steht die 6-stellige PIN (5 Minuten gültig)."),
    formular, trotzdem || "",
    el("div.anleitung", {}, el("h2", {}, "Danach einmalig"),
      el("ol", {},
        el("li", {}, "Einstellungen → Anzeige & Helligkeit → Automatische Sperre → „Nie“."),
        el("li", {}, "Einstellungen → Multitasking & Gesten → Gesten aus (sonst wechseln 4 Finger auf 4 Fadern die App)."),
        el("li", {}, "Am Abend: Bedienungshilfen → Geführter Zugriff (dreimal die obere Taste), dann bleibt das Pult vorne."),
        el("li", {}, "Kein privates Surfen benutzen: Ein privater Tab vergisst die Kopplung.")))));
  if (pin && !formular.hidden) setTimeout(() => pinFeld.focus(), 100);
}

// Das MacBook kennt dieses iPad nicht (mehr) – zum Beispiel wurde es dort in Setup → iPad entfernt.
function abgelehntFenster() {
  return el("div.abgelehnt", { hidden: true }, el("div.abgelehnt-kasten", {},
    el("h2", {}, "Dieses iPad ist am MacBook nicht mehr gekoppelt"),
    el("p", {}, "Vermutlich wurde es am MacBook in Setup → iPad entfernt. Das Licht läuft am MacBook normal weiter."),
    el("div.zeile", {},
      tippen(el("button.taste.gruen.gross", {}, "Neu koppeln"), () => koppelBildschirm({ neu: true })),
      tippen(el("button.taste.gross", {}, "Nochmal versuchen"), () => verbinden()))));
}

function kopfleiste(wechseln) {
  const verbindungPunkt = el("span.punkt", { title: "Verbindung zum MacBook" });
  const internetPunkt = el("span.punkt.klein", { title: "Internet (für den KI-Chat)" });
  const reiter = el("nav.reiter", {}, ANSICHTEN
    .map(([id, name]) => tippen(el("button", { data: { ansicht: id } }, name), () => wechseln(id))));
  const modus = el("div.modus", {}, ...[["automatik", "Automatik"], ["selbst", "Selbst"]].map(([id, name]) =>
    tippen(el("button", { data: { modus: id } }, name), () => befehl("automatik", { an: id === "automatik" }).catch(() => {}))));
  const bpm = el("span.bpm", {}, "– BPM");
  const beat = el("span.beat-led");
  const eins = el("span.beat-led.eins");
  const stufe = el("span.stufe", {}, el("i"), el("i"), el("i"));
  const lage = el("span.lage");
  const dmx = el("span.chip");
  const uhr = el("span.uhr");
  const kopf = el("header.kopf", {}, el("div.kopf-links", {}, verbindungPunkt, internetPunkt, el("b.marke", {}, "Lichtpult")), reiter,
    el("div.kopf-musik", {}, beat, eins, bpm, stufe, lage), modus, dmx, uhr);
  let letzterBeat = 0, letzteEins = 0;
  setInterval(() => { uhr.textContent = new Date().toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" }); }, 1000);
  abonnieren((s, teile) => {
    verbindungPunkt.classList.toggle("an", s.verbunden);
    verbindungPunkt.title = s.verbunden ? `Verbunden (${s.rtt ?? "?"} ms)` : "Keine Verbindung";
    const internet = s.z.netz?.internet;
    internetPunkt.classList.toggle("an", internet === true);
    internetPunkt.classList.toggle("aus", internet === false);
    if (teile.includes("musik")) {
      const m = s.z.musik || {};
      bpm.textContent = m.bpm ? `${Math.round(m.bpm)} BPM` : "– BPM";
      if (m.beats !== letzterBeat) { letzterBeat = m.beats; beat.classList.remove("blitz"); void beat.offsetWidth; beat.classList.add("blitz"); }
      if (m.eins !== letzteEins) { letzteEins = m.eins; eins.classList.remove("blitz"); void eins.offsetWidth; eins.classList.add("blitz"); }
      [...stufe.children].forEach((i, n) => i.classList.toggle("an", (m.stufe ?? 0) > n));
      // Hinweis der Musik-Erkennung (Drop kommt, Ansage, Applaus, Band hat aufgehört …) kommt fertig vom Mac
      const h = m.hinweis;
      const text = m.fehlt ? `${m.fehlt.toUpperCase()} FEHLT` : m.ton === "weg" ? "TON WEG" : m.ton === "aus" ? "kein Ton" : h ? h.text : (m.look || "");
      lage.textContent = text;
      lage.className = `lage ${m.ton === "weg" || m.fehlt ? "rot" : h?.farbe ?? ""}`;
    }
    if (teile.includes("show")) for (const b of modus.children) b.classList.toggle("an", (b.dataset.modus === "automatik") === Boolean(s.z.show?.automatik));
    if (teile.includes("dmx")) {
      const d = s.z.dmx || {};
      dmx.textContent = d.an ? (d.verbunden ? "DMX an" : "DMX: Enttec weg!") : "DMX aus";
      dmx.className = `chip ${d.an ? (d.verbunden ? "an" : "rot") : "warn"}`;
    }
  });
  return { element: kopf, aktiv: (id) => {
    for (const b of reiter.children) b.classList.toggle("an", b.dataset.ansicht === id);
  } };
}

function start() {
  groesseAnwenden(erinnern("groesse", "auto"));
  const inhalt = el("div.inhalt");
  const master = el("aside.master-huelle");
  const chat = el("aside.chat-huelle");
  const banner = el("div.banner", {}, "Keine Verbindung zum MacBook – das Licht läuft dort weiter. Verbinde neu …");
  const rechnerBanner = el("div.warn-banner.rechner-banner", { hidden: true });
  const nachrichtBandIpad = nachrichtBand();         // Kurznachricht von einem anderen Platz: blinkt bis OK
  const quer = el("div.quer-hinweis", {}, "Bitte das iPad quer halten.");
  const abgelehnt = abgelehntFenster();
  let aufraeumen = null;
  const kopf = kopfleiste(wechseln);
  function wechseln(id) {
    const eintrag = ANSICHTEN.find(([i]) => i === id) || ANSICHTEN[0];
    aufraeumen?.();
    inhalt.replaceChildren();
    merken("ansicht", eintrag[0]);
    kopf.aktiv(eintrag[0]);
    aufraeumen = eintrag[2](inhalt);
  }
  const chatSteuerung = chatLeiste(chat);
  document.body.replaceChildren(el("div.rahmen", {}, kopf.element, el("div.mitte", {}, inhalt, master), banner, rechnerBanner, nachrichtBandIpad.element),
    chat, el("div.toasts", { id: "toasts" }), quer, abgelehnt);
  masterSpalte(master, { chatOeffnen: () => chatSteuerung.oeffnen() });
  wechseln(erinnern("ansicht", "wing"));
  abonnieren((s, teile) => {
    if (teile.includes("fest") && s.fest?.platz && s.fest.platz !== "licht") { location.replace("/platz/"); return; }
    if (teile.includes("verbunden")) document.body.classList.toggle("getrennt", !s.verbunden);
    if (teile.includes("abgelehnt")) abgelehnt.hidden = !s.abgelehnt;
    if (teile.includes("nachrichten") || teile.includes("fest")) nachrichtBandIpad.zeigen();
    if (teile.includes("meld")) for (const text of s.z.meld || []) meldung(text, "hinweis");
    if (teile.includes("show")) {
      const warnung = s.z.show?.rechner_warnung || "";
      if (rechnerBanner.textContent !== warnung) rechnerBanner.textContent = warnung;
      rechnerBanner.hidden = !warnung;
    }
  });
  document.body.classList.add("getrennt");
  verbinden();
}

// Zoomen, Lupe und Kontextmenü aus: Das ist ein Pult, keine Webseite.
for (const art of ["gesturestart", "gesturechange", "contextmenu"]) document.addEventListener(art, (e) => e.preventDefault());
document.addEventListener("dblclick", (e) => e.preventDefault(), { passive: false });

if (token()) start(); else koppelBildschirm();
