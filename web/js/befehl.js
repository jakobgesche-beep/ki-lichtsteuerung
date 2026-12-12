// Die Befehlszeile unten, wie am Profi-Pult. Pfeil hoch holt frühere Befehle zurück.
import { senden, BASIS } from "./api.js";

// Eine Seite kann Befehle selbst erledigen (Pult: Store View, View 3, Edit Phaser 2 – das Feld kennt nur der Bildschirm).
// Der Abfänger gibt eine Antwort zurück, oder null: dann geht der Befehl an den Server.
let abfaenger = null;
export function befehleAbfangen(funktion) {
  abfaenger = funktion;
  return () => { if (abfaenger === funktion) abfaenger = null; };
}

// Tippen ohne Klick in die Zeile (Pult-Tastatur: F 1 T 4 @ 80 Enter).
let zeile = null;
export function befehlBitte() { return zeile ? zeile.bitte() : false; }      // Please: ausführen, was drinsteht
export function befehlText() { return zeile ? zeile.eingabe.value : ""; }
export function befehlTextSetzen(text) { if (zeile) zeile.eingabe.value = text; }

export function befehlszeile() {
  const eingabe = document.getElementById("befehl");
  const antwort = document.getElementById("antwort");
  const verlauf = [];
  let stelle = 0;

  async function ausfuehren(text) {
    if (abfaenger) {
      let hier = null, fehler = false;
      try { hier = await abfaenger(text); } catch (e) { hier = e.message || "Das hat nicht geklappt."; fehler = true; }
      if (hier !== null) {
        antwort.textContent = hier;
        antwort.classList.toggle("fehler", fehler);
        document.dispatchEvent(new CustomEvent("befehl-ausgefuehrt", { detail: { text, antwort: hier, fehler } }));
        return;
      }
    }
    const sequenz = (() => { try { return localStorage.getItem("sequenz"); } catch { return null; } })();
    const roh = await fetch(BASIS + "/api/befehl", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text, sequenz }),
    });
    const daten = await roh.json();
    antwort.textContent = daten.antwort ?? daten.fehler;
    antwort.classList.toggle("fehler", !roh.ok);
    document.dispatchEvent(new CustomEvent("pult-geaendert", { detail: daten.status }));
    document.dispatchEvent(new CustomEvent("befehl-ausgefuehrt",
      { detail: { text, antwort: daten.antwort ?? daten.fehler, fehler: !roh.ok } }));
  }

  function bitte() {
    if (!eingabe.value.trim()) return false;
    verlauf.push(eingabe.value);
    stelle = verlauf.length;
    ausfuehren(eingabe.value).catch(() => {
      antwort.textContent = "Keine Verbindung zum Programm.";
      antwort.classList.add("fehler");
    });
    eingabe.value = "";
    return true;
  }
  zeile = { bitte, eingabe };

  eingabe.addEventListener("keydown", (ereignis) => {
    if (ereignis.key === "Enter" && eingabe.value.trim()) {
      bitte();
    } else if (ereignis.key === "ArrowUp" && verlauf.length) {
      stelle = Math.max(0, stelle - 1);
      eingabe.value = verlauf[stelle];
      ereignis.preventDefault();
    } else if (ereignis.key === "ArrowDown") {
      stelle = Math.min(verlauf.length, stelle + 1);
      eingabe.value = verlauf[stelle] ?? "";
    } else if (ereignis.key === "Escape") {
      eingabe.blur();
    }
  });

  document.getElementById("go-plus").onclick = () => senden("/go/plus");
  document.getElementById("go-minus").onclick = () => senden("/go/minus");
}
