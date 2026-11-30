// Reiter „Gesang“: zeigt nur an, was das eigene Gesang-Programm tut (eingestellt wird dort, nicht hier).
import { senden, t, meldung } from "./api.js";
import { abonnieren } from "./verbindung.js";

const ZUSTAND = {
  ok: ["läuft", "an"], bypass: ["Effekte aus", "gelb"], stumm: ["stumm", "gelb"], clean: ["CLEAN (von Hand)", "gelb"],
  ausgelassen: ["Station ausgelassen", "gelb"], clean_fehler: ["CLEAN wegen Fehler", "warn"], kanal_fehlt: ["Kanal fehlt", "warn"],
  aus: ["aus", ""],
};

const MOTOR = { laeuft: "läuft", startet: "startet …", geraet_fehlt: "Ton-Gerät fehlt!", fehler: "Fehler!", ohne_geraet: "Test ohne Ton-Gerät" };

function balken(db, umgekehrt = false) {
  const anteil = umgekehrt ? Math.min(1, -db / 20) : Math.max(0, Math.min(1, (db + 60) / 60));
  return `<span class="g-balken${umgekehrt ? " g-reduktion" : ""}"><i style="width:${Math.round(anteil * 100)}%"></i></span>`;
}

export function gesangSeite(wurzel) {
  wurzel.innerHTML = `
    <div class="gesang-seite">
      <section class="fenster"><header>Gesang-Programm <span class="leise" id="g-info"></span></header>
        <div class="inhalt">
          <p class="leise">Das Gesang-Programm bearbeitet bis zu 4 Kanäle vom X32 (EQ, Kompressor, De-Esser, Tonhöhe, Hall, Echo) und schickt sie
            zurück. Es läuft unabhängig von der Lichtsteuerung. Hier siehst du nur, was es tut; eingestellt wird im Gesang-Programm
            (Fenster am Mac oder am Handy).</p>
          <p class="zeile"><button id="g-oeffnen" class="haupt">Gesang-Programm öffnen</button> <span id="g-text" class="leise"></span></p>
        </div></section>
      <div id="g-linien" class="g-linien"></div>
    </div>`;
  const feld = (id) => wurzel.querySelector("#" + id);
  feld("g-oeffnen").onclick = () => senden("/gesang/oeffnen").then(() => meldung("Gesang-Programm startet (eigenes Fenster) …", "ok")).catch(() => {});
  let vorher = "";
  const abmelden = abonnieren((live) => {
    const g = live?.gesang;
    if (!g) return;
    if (!g.verfuegbar && !g.laeuft) {
      feld("g-text").textContent = "Das Gesang-Programm gibt es nur auf dem Mac.";
      feld("g-oeffnen").disabled = true;
    } else {
      feld("g-text").textContent = g.laeuft ? `${MOTOR[g.zustand] || g.zustand || "läuft"} (${g.geraet || "kein Gerät"}, v${g.version || "?"})`
        : g.weg ? "antwortet nicht mehr! Am Pult auf die Clean-Kanäle wechseln, dann hier neu öffnen." : "läuft nicht";
    }
    feld("g-info").textContent = g.laeuft ? (g.meldung || "") : "";
    const html = (g.linien || []).map((l) => {
      const [text, art] = ZUSTAND[l.zustand] || [l.zustand, ""];
      return `<section class="fenster ${l.an ? "" : "g-aus"}"><header>${t(l.name)} <span class="chip ${art}">${l.an ? t(text) : "aus"}</span>
          <span class="leise">USB ${l.eingang} → ${l.ausgang}</span></header>
        <div class="inhalt">
          <div class="leise">${t(l.preset || "")}${l.clean_kanal ? " · Clean am Pult: " + t(l.clean_kanal) : ""}</div>
          <div class="g-pegel"><span>Eingang</span>${balken(l.ein_db ?? -120)}<span class="leise">${l.ein_db > -119 ? Math.round(l.ein_db) + " dB" : "–"}</span></div>
          <div class="g-pegel"><span>Ausgang</span>${balken(l.aus_db ?? -120)}<span class="leise">${l.aus_db > -119 ? Math.round(l.aus_db) + " dB" : "–"}</span></div>
          <div class="g-pegel"><span>Kompressor</span>${balken(l.komp_db ?? 0, true)}<span class="leise">${Math.round(l.komp_db ?? 0)} dB</span></div>
          ${(l.ausgelassen || []).length ? `<div class="meldung gelb">${t(l.ausgelassen.map((n) => (l.gruende?.[n] ? `${n} (${l.gruende[n]})` : n)).join(", "))} ausgelassen</div>` : ""}
          ${l.an && l.eingang_still ? `<div class="meldung gelb">Vom X32 kommt auf USB ${t(String(l.eingang))} nichts an (ganz still). Am X32: Routing → Card Out prüfen.</div>` : ""}
        </div></section>`;
    }).join("");
    if (html !== vorher) { feld("g-linien").innerHTML = html; vorher = html; }
  });
  return () => abmelden();
}
