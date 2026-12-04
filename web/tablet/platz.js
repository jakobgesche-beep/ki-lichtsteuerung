// Die Seite für die anderen Plätze: Ton FOH, Monitor, Gesang, Funk + Ablauf – meist auf einem Handy.
// Jeder sieht, was jetzt dran ist, was als Nächstes kommt, und groß die Notiz für genau seinen Platz.
// Funk + Ablauf drückt „Weiter“, sieht den Mikro-Tausch und hakt Akkus ab. Alle können Kurznachrichten schicken.
// Das Licht fasst hier niemand an: Das prüft auch das MacBook (aktionen.PLATZ_DARF).
import { verbinden, koppeln, token, stand, abonnieren, befehl } from "./verbindung.js";
import { el, t, erinnern, merken, meldung } from "./hilfe.js";
import { nachrichtBand, nachrichtSenden, meinPlatz } from "./nachrichten.js";
import { gesangPlatz } from "./platz_gesang.js";

const ZEICHEN = { song: "♪", rede: "🎤", ansage: "📣", pause: "☕", umbau: "🔧", sonst: "•" };

// Auf dem Handy wird gescrollt: Knöpfe erst beim Loslassen auslösen (click), nicht schon beim Berühren
function knopf(art, text, aktion) {
  const k = el(`button.${art}`, {}, text);
  k.addEventListener("click", (e) => { e.preventDefault(); aktion(k); });
  return k;
}

function koppelBildschirm(neu = false) {
  const pin = new URLSearchParams(location.search).get("pin") || "";
  const pinFeld = el("input.eingabe.pin", { inputmode: "numeric", maxlength: 6, placeholder: "123456", value: pin, autocomplete: "one-time-code" });
  const name = el("input.eingabe", { value: erinnern("name", ""), maxlength: 40, placeholder: "zum Beispiel: Lea (Funk)" });
  const text = el("p.leise");
  const los = knopf("taste.gruen.gross", "Koppeln", async () => {
    try {
      merken("name", name.value);
      const antwort = await koppeln(pinFeld.value.trim(), name.value.trim() || "Handy");
      location.replace(antwort.platz === "licht" ? "/pult/" : "/platz/");
    } catch (e) { text.textContent = e.message; }
  });
  document.body.replaceChildren(el("main.koppeln", {},
    el("h1", {}, neu ? "Neu koppeln" : "Show-Platz koppeln"),
    el("p", {}, "Am MacBook in der Lichtsteuerung: Setup → iPad → Platz wählen (Ton, Monitor, Gesang, Funk) → „Koppeln“. Dort steht die 6-stellige PIN (5 Minuten gültig)."),
    el("div.koppel-formular", {}, el("label", {}, "PIN vom MacBook", pinFeld), el("label", {}, "Dein Name", name), los, text),
    el("p.leise", {}, "Tipp: Danach in Safari Teilen → „Zum Home-Bildschirm“. Das Symbol muss dann aber noch einmal gekoppelt werden.")));
  if (pin) setTimeout(() => pinFeld.focus(), 100);
}

function seitText(seit) {
  if (!seit) return "";
  const min = Math.max(0, Math.round((Date.now() / 1000 - seit) / 60));
  return min < 1 ? "gerade eben" : `seit ${min} min`;
}

function notiz(p, platz) {
  const text = p?.notizen?.[platz];
  return text ? el("div.platz-notiz", {}, text) : el("div.platz-notiz.leer", {}, "Keine Notiz für dich.");
}

function mikroZeile(p) {
  const m = Object.entries(p?.mikros || {});
  return m.length ? el("div.platz-mikros", {}, m.map(([mikro, person]) => el("span", {}, el("b", {}, mikro), " ", person))) : null;
}

function karte(ueberschrift, p, platz, a, extra = []) {
  if (!p) return [el("h3", {}, ueberschrift), el("p.leise", {}, ueberschrift === "Jetzt" ? "Noch nicht angefangen." : "Danach kommt nichts mehr.")];
  return [el("h3", {}, ueberschrift, ueberschrift === "Jetzt" && a.seit ? el("span.leise", {}, ` · ${seitText(a.seit)}`) : null),
    el("div.platz-titel", {}, `${ZEICHEN[p.art] || ""} ${p.titel}`, el("small", {}, a.arten?.[p.art] || "")),
    notiz(p, platz), platz === "funk" ? mikroZeile(p) : null, ...extra].filter(Boolean);
}

function start() {
  const punkt = el("span.punkt");
  const titel = el("b.platz-name", {}, "…");
  const ruf = knopf("taste.platz-ruf", "📣 Nachricht", () => nachrichtSenden());
  const band = nachrichtBand();
  const hinweis = el("div.platz-hinweis", { hidden: true });
  const banner = el("div.platz-banner", {}, "Keine Verbindung zum MacBook. Verbinde neu …");
  const jetzt = el("section.platz-karte.jetzt");
  const naechster = el("section.platz-karte.naechster");
  const funk = el("section.platz-funk", { hidden: true });
  const akkus = el("section.platz-karte.platz-akkus", { hidden: true });
  const funkLive = el("section.platz-karte.platz-x32", { hidden: true });               // Funkmikros am X32 (nur Funk)
  const gesang = el("section.platz-karte.platz-gesang", { hidden: true });             // nur am Gesang-Platz
  const liste = el("section.platz-karte.platz-liste");
  const wach = el("label.platz-wach", {}, el("input", { type: "checkbox" }), " Bildschirm bleibt an");
  const abgelehnt = el("div.abgelehnt", { hidden: true }, el("div.abgelehnt-kasten", {},
    el("h2", {}, "Dieses Gerät ist am MacBook nicht mehr gekoppelt"),
    el("p", {}, "Vermutlich wurde es am MacBook in Setup → iPad entfernt."),
    el("div.zeile", {}, knopf("taste.gruen.gross", "Neu koppeln", () => koppelBildschirm(true)),
      knopf("taste.gross", "Nochmal versuchen", () => verbinden()))));

  // Weiter/Zurück: kurz gesperrt nach dem Drücken, damit ein Doppeltipp nicht zwei Punkte weiterspringt
  let gesperrt = false;
  async function schalten(was) {
    if (gesperrt) return;
    gesperrt = true;
    setTimeout(() => { gesperrt = false; }, 1200);
    try { await befehl(was); } catch {}
  }
  const weiter = knopf("taste.gruen.gross.platz-weiter", "Weiter ▶", () => schalten("ablauf_weiter"));
  const zurueck = knopf("taste.gross", "◀ Zurück", () => schalten("ablauf_zurueck"));
  funk.append(el("div.platz-schalten", {}, zurueck, weiter));

  document.body.replaceChildren(el("div.platz-seite", {},
    el("header.platz-kopf", {}, punkt, titel, ruf),
    band.element, hinweis, banner, jetzt, funk, funkLive, gesang, naechster, akkus, liste, el("footer.platz-fuss", {}, wach)),
    el("div.toasts", { id: "toasts" }), abgelehnt);

  // Bildschirm an lassen (Wake Lock; geht in Safari ab iOS 16.4) – Standard: an
  let sperre = null;
  const wachBox = wach.querySelector("input");
  wachBox.checked = erinnern("wach", true);
  async function wachHalten() {
    try {
      if (wachBox.checked && !document.hidden && !sperre && navigator.wakeLock) {
        sperre = await navigator.wakeLock.request("screen");
        sperre.addEventListener("release", () => { sperre = null; });
      } else if (!wachBox.checked && sperre) { await sperre.release(); sperre = null; }
    } catch { sperre = null; }
  }
  wachBox.addEventListener("change", () => { merken("wach", wachBox.checked); wachHalten(); });
  document.addEventListener("visibilitychange", wachHalten);
  wachHalten();

  let sigAblauf = "";
  function ablaufZeigen() {
    const a = stand.z.ablauf_voll;
    const platz = meinPlatz();
    if (!a) return;
    const sig = JSON.stringify([a.aktuell, a.punkte, a.mikros, platz, Math.floor(Date.now() / 30000)]);
    if (sig === sigAblauf) return;
    sigAblauf = sig;
    const istFunk = platz === "funk";
    if (!a.punkte.length) {
      jetzt.replaceChildren(el("h3", {}, "Ablauf"), el("p.leise", {}, "Noch kein Ablauf. Am MacBook im Reiter „Ablauf“ anlegen."));
      naechster.replaceChildren();
      naechster.hidden = true;
    } else {
      naechster.hidden = false;
      const nr = a.aktuell >= 0 ? `${a.aktuell + 1} von ${a.punkte.length}` : "";
      jetzt.replaceChildren(...karte("Jetzt", a.jetzt, platz, a), nr ? el("div.platz-nr.leise", {}, nr) : "");
      const tausch = istFunk && a.tausch_naechster?.length
        ? [el("div.platz-tausch", {}, el("b", {}, "Vorbereiten:"), a.tausch_naechster.map((s) => el("div", {}, s.text)))] : [];
      naechster.replaceChildren(...karte("Als Nächstes", a.naechster, platz, a, tausch));
    }
    funk.hidden = !istFunk || !a.punkte.length;
    zurueck.disabled = a.aktuell < 0;
    weiter.disabled = a.aktuell >= a.punkte.length - 1;
    weiter.textContent = a.aktuell < 0 ? "Los: erster Punkt ▶" : "Weiter ▶";
    akkus.hidden = !istFunk || !a.mikros?.length;
    if (istFunk) {
      akkus.replaceChildren(el("h3", {}, "Akkus"), ...(a.mikros || []).map((m) => el("div.platz-akku", {},
        el("b", {}, m.name), el("span.leise", {}, m.akku ? `gewechselt ${m.akku}` : "noch nicht gewechselt"),
        knopf("taste.klein", "Gewechselt", () => befehl("akku", { mikro: m.name }).then(() => meldung(`${m.name}: Akku gewechselt.`, "ok")).catch(() => {})))));
    }
    liste.hidden = !a.punkte.length;
    liste.replaceChildren(el("h3", {}, "Ganzer Ablauf"), el("ol", {}, a.punkte.map((p, i) => {
      const eigene = p.notizen?.[platz];
      return el(`li${i === a.aktuell ? ".ist-jetzt" : i < a.aktuell ? ".ist-vorbei" : ""}`, {},
        el("span", {}, `${ZEICHEN[p.art] || ""} ${p.titel}`),
        eigene ? el("small", {}, eigene) : null,
        istFunk && Object.keys(p.mikros || {}).length ? el("small.leise", {}, Object.entries(p.mikros).map(([m, w]) => `${m} = ${w}`).join(" · ")) : null);
    })));
  }

  function hinweisZeigen() {
    const h = stand.z.hinweis;
    hinweis.hidden = !h;
    if (!h) return;
    hinweis.textContent = h.text;
    hinweis.className = `platz-hinweis ${h.farbe || ""}`;
  }

  // Funkmikros am X32 (übers Netzwerk gelesen, nur Anzeige): an/stumm, Fader, Signal, wer es gerade hat
  let sigFunk = "";
  function funkLiveZeigen() {
    const f = stand.z.x32_funk;
    funkLive.hidden = meinPlatz() !== "funk" || !f?.eingerichtet;
    if (funkLive.hidden) return;
    const sig = JSON.stringify(f);
    if (sig === sigFunk) return;
    sigFunk = sig;
    if (!f.verbunden) {
      funkLive.replaceChildren(el("h3", {}, "Funkmikros am X32"), el("p.leise", {}, "Das X32 antwortet gerade nicht (Netzwerkkabel am X32, gleiches Netz?)."));
      return;
    }
    if (!f.kanaele.length) {
      funkLive.replaceChildren(el("h3", {}, "Funkmikros am X32"), el("p.leise", {}, "Am MacBook unter Setup → X32 bei den Funkmikros die Aufgabe „Funk“ wählen."));
      return;
    }
    funkLive.replaceChildren(el("h3", {}, "Funkmikros am X32"), ...f.kanaele.map((k) => {
      const zustand = k.an === false ? ["stumm", "STUMM"] : k.offen ? ["offen", "OFFEN"] : ["zu", "Fader unten"];
      return el(`div.funk-kanal.${zustand[0]}`, {},
        el(`span.funk-signal${k.signal ? ".an" : ""}`, { title: k.signal ? "Signal kommt an" : "kein Signal" }),
        el("div.funk-name", {}, el("b", {}, k.name), k.person ? el("span", {}, ` · ${k.person}`) : null,
          k.danach && k.danach !== k.person ? el("small.leise", {}, `danach: ${k.danach}`) : null),
        el("span.funk-zustand", {}, zustand[1]),
        el("div.funk-pegel", {}, Array.from({ length: 10 }, (_, i) => el(`i${i < k.stufe ? ".an" : ""}`))));
    }));
  }

  const gesangTeil = gesangPlatz(gesang);
  function gesangZeigen() {
    gesang.hidden = meinPlatz() !== "gesang";
    if (!gesang.hidden) gesangTeil.zeigen();
  }

  abonnieren((s, teile) => {
    if (teile.includes("fest") && s.fest) {
      if (s.fest.platz === "licht") { location.replace("/pult/"); return; }      // ein Lichtpult-Schlüssel: dorthin
      titel.textContent = s.fest.platz_name || "Platz";
      document.title = s.fest.platz_name || "Show-Platz";
      sigAblauf = sigFunk = "";
    }
    if (teile.includes("verbunden")) {
      document.body.classList.toggle("getrennt", !s.verbunden);
      punkt.classList.toggle("an", s.verbunden);
    }
    if (teile.includes("abgelehnt")) abgelehnt.hidden = !s.abgelehnt;
    if (teile.includes("ablauf_voll") || teile.includes("fest")) ablaufZeigen();
    if (teile.includes("nachrichten") || teile.includes("fest")) band.zeigen();
    if (teile.includes("hinweis")) hinweisZeigen();
    if (["gesang", "gesang_effekte", "ablauf_voll", "fest"].some((x) => teile.includes(x))) gesangZeigen();
    if (teile.includes("x32_funk") || teile.includes("fest")) funkLiveZeigen();
  });
  setInterval(ablaufZeigen, 30000);                     // „seit … min“ weiterzählen
  document.body.classList.add("getrennt");
  verbinden();
}

if (token()) start(); else koppelBildschirm();
