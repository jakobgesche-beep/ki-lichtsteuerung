// Der Rahmen: Seiten oben (Pult mit dem frei belegbaren Feld zuerst), unter "Setup" die Einrichtungs-Seiten.
// Unten ist immer die Befehlszeile, oben immer die Not-Tasten.
import { showSeite } from "./show.js";
import { liveSeite } from "./live.js";
import { ablaufSeite } from "./ablauf.js";
import { arbeitsplatzSeite } from "./arbeitsplatz.js";
import { probeSeite } from "./probe.js";
import { profileSeite } from "./profile.js";
import { patchSeite } from "./patch.js";
import { katalogSeite } from "./katalog.js";
import { dmxTestSeite } from "./dmxtest.js";
import { sicherungSeite } from "./sicherung.js";
import { midiSeite } from "./midi.js";
import { positionenSeite } from "./positionen.js";
import { buehneMasseSeite } from "./buehne_masse.js";
import { ipadSeite } from "./ipad.js";
import { x32Seite } from "./x32.js";
import { tastenLeiste } from "./tasten.js";
import { befehlszeile } from "./befehl.js";
import { abonnieren } from "./verbindung.js";
import { nachrichtenBand } from "./nachrichten.js";
import { t, IST_STATION, FINGER, NUR_PULT } from "./api.js";

const views = [
  ["Pult", arbeitsplatzSeite],
  ["Show", showSeite],
  ["Live", liveSeite],
  ["Ablauf", ablaufSeite],
  ["Probe", probeSeite],
  ["Setup", null, [["Patch", patchSeite], ["Bühne", buehneMasseSeite], ["Positionen", positionenSeite], ["Profile", profileSeite], ["Katalog", katalogSeite], ["DMX-Test", dmxTestSeite], ["MIDI", midiSeite], ["iPad", ipadSeite], ["X32", x32Seite], ["Sicherung", sicherungSeite]]],
];

// Station (zweiter Laptop, iPad-Feld): Was nur das MacBook selbst betrifft, gibt es dort nicht.
if (IST_STATION) {
  const setup = views.find(([name]) => name === "Setup")[2];
  for (const name of ["Sicherung", "iPad"]) setup.splice(setup.findIndex(([n]) => n === name), 1);
  document.title = "Lichtsteuerung – Station";
  document.querySelector(".kopf .marke").textContent = "Station";
}
// iPad-Feld: größere Flächen zum Tippen; nur das Pult (Kopfleiste, Not-Tasten und Master hat das iPad selbst)
document.body.classList.toggle("finger", FINGER);
document.body.classList.toggle("nur-pult", NUR_PULT);

const inhalt = document.getElementById("inhalt");
const reiter = document.getElementById("reiter");
const unterreiter = document.getElementById("unterreiter");
let aufraeumen = null;

function merken(schluessel, wert) {
  try { localStorage.setItem(schluessel, wert); } catch {}
}
function erinnern(schluessel) {
  try { return localStorage.getItem(schluessel); } catch { return null; }
}

function seiteZeigen(seite) {
  aufraeumen?.();
  inhalt.replaceChildren();
  aufraeumen = seite(inhalt);
}

function zeige(nummer, unter) {
  const [name, seite, unterseiten] = views[nummer];
  [...reiter.children].forEach((b, i) => b.classList.toggle("aktiv", i === nummer));
  merken("view", name);
  unterreiter.hidden = !unterseiten;
  if (!unterseiten) return seiteZeigen(seite);
  const start = Math.max(0, unterseiten.findIndex(([n]) => n === (unter ?? erinnern("setup"))));
  unterreiter.replaceChildren(...unterseiten.map(([n, s], i) => {
    const knopf = document.createElement("button");
    knopf.textContent = n;
    knopf.classList.toggle("aktiv", i === start);
    knopf.onclick = () => zeige(nummer, n);
    return knopf;
  }));
  merken("setup", unterseiten[start][0]);
  seiteZeigen(unterseiten[start][1]);
}

views.forEach(([name], nummer) => {
  const knopf = document.createElement("button");
  knopf.textContent = name;
  knopf.onclick = () => zeige(nummer);
  reiter.append(knopf);
});

tastenLeiste(document.getElementById("tasten"));
befehlszeile();

// Status oben rechts: DMX, Tempo, Profil
const status = document.getElementById("status");
abonnieren((live) => {
  if (!live) return (status.innerHTML = `<span class="chip warn">Keine Verbindung</span>`);
  const bpm = live.audio.werte ? Math.round(live.audio.werte.tempo_bpm) + " BPM" : "kein Ton";
  const inhalt_ = `
    ${live.dmx_ein && !live.dmx?.verbunden ? `<span class="chip warn" title="${live.dmx?.fehler ?? ""}">DMX: Enttec weg, sucht …</span>`
      : `<span class="chip ${live.dmx_ein ? "an" : ""}">DMX ${live.dmx_ein ? "an" : "aus"}</span>`}
    ${live.audio.wartet_auf ? `<span class="chip warn" title="Wird alle 3 s gesucht und geht von selbst auf">Ton: ${t(live.audio.wartet_auf)} fehlt</span>` : ""}
    <span class="chip">${bpm}</span>
    ${live.pult.speed?.[0] ? `<span class="chip" title="Speed Master 1">SM1 ${live.pult.speed[0].stopp ? "Stop" : Math.round(live.pult.speed[0].tempo)}</span>` : ""}
    ${live.takt?.hinweis ? `<span class="chip ${live.takt.hinweis.farbe}" title="Das hört die Musik-Erkennung gerade">${t(live.takt.hinweis.text)}</span>` : ""}
    <span class="chip">${live.automatik ? "Automatik" : "Automatik aus"}</span>
    <span class="chip ${live.pult.blind ? "warn" : ""}">${live.pult.blind ? "Blind" : "Programmer live"}</span>`;
  if (status.dataset.inhalt !== inhalt_) { status.innerHTML = inhalt_; status.dataset.inhalt = inhalt_; }
  // Kurznachricht von einem anderen Platz: blinkt groß, bis jemand OK drückt
  nachrichtenBand(document.getElementById("nachricht-band"), live.nachrichten);
  // Akku / Deckel zu während DMX an ist (3.12.: Hub ohne Strom → Akku → Deckel zu → Mac schlief)
  const rechner = document.getElementById("rechner-banner"), warnung = live.rechner_warnung || "";
  if (rechner.textContent !== warnung) { rechner.textContent = warnung; rechner.hidden = !warnung; }
});

zeige(NUR_PULT ? 0 : Math.max(0, views.findIndex(([n]) => n === erinnern("view"))));

// Fehler vom Programm zeigt api.js schon als Meldung an. Hier nicht noch einmal melden.
window.addEventListener("unhandledrejection", (ereignis) => ereignis.preventDefault());
