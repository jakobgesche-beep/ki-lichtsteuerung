// Ansicht „Gesang“: zeigt nur an, was das Gesang-Programm am MacBook tut (4 Kanäle, Pegel, Zustand).
// Einstellen geht hier nicht. „Gesang bedienen“ öffnet die eigene Seite des Gesang-Programms (eigene Kopplung).
import { stand, abonnieren } from "./verbindung.js";
import { el } from "./hilfe.js";

const ZUSTAND = {
  ok: ["läuft", "an"], bypass: ["Effekte aus", "warn"], stumm: ["stumm", "warn"], clean: ["CLEAN (von Hand)", "warn"],
  ausgelassen: ["Station ausgelassen", "warn"], clean_fehler: ["CLEAN wegen Fehler", "rot"], kanal_fehlt: ["Kanal fehlt", "rot"],
  aus: ["aus", ""],
};

const MOTOR = { laeuft: "läuft", startet: "startet …", geraet_fehlt: "Ton-Gerät fehlt!", fehler: "Fehler!", ohne_geraet: "Test ohne Ton-Gerät" };

// Für die Kopfleiste: Ampel-Text und Farbe, oder null (Gesang wird nicht benutzt)
export function gesangAmpel(g) {
  if (!g) return null;
  if (!g.laeuft) return ["Gesang weg!", "rot"];
  const an = (g.linien || []).filter((l) => l.an);
  // Stiller Kanal (vom X32 kommt nichts) ist so schlimm wie CLEAN wegen Fehler: Auf dem Rückweg ist nichts zu hören
  if (["geraet_fehlt", "fehler"].includes(g.zustand) || an.some((l) => ["clean_fehler", "kanal_fehlt"].includes(l.zustand) || l.still)) return ["Gesang !", "rot"];
  if (an.some((l) => ["ausgelassen", "clean", "bypass", "stumm"].includes(l.zustand))) return ["Gesang ~", "warn"];
  return ["Gesang ✓", "an"];
}

function balken(db, reduktion = false) {
  const anteil = reduktion ? Math.min(1, -db / 20) : Math.max(0, Math.min(1, (db + 60) / 60));
  return el(`span.g-balken${reduktion ? ".g-reduktion" : ""}`, {}, el("i", { stil: { width: `${Math.round(anteil * 100)}%` } }));
}

function pegelZeile(name, db, reduktion = false) {
  const zahl = reduktion ? `${db} dB` : db > -119 ? `${db} dB` : "–";
  return el("div.g-pegel", {}, el("span", {}, name), balken(db, reduktion), el("span.leise", {}, zahl));
}

export function gesangAnsicht(wurzel) {
  const oben = el("div.g-oben");
  const linien = el("div.g-linien");
  wurzel.replaceChildren(el("div.gesangseite", {}, oben, linien));
  let vorher = "";

  function zeigen() {
    const g = stand.z.gesang;
    const schluessel = JSON.stringify(g);
    if (schluessel === vorher) return;
    vorher = schluessel;
    if (!g) {
      oben.replaceChildren(el("section.fenster", {}, el("header", {}, "Gesang"), el("div.g-text", {},
        "Das Gesang-Programm läuft gerade nicht. Am MacBook: Lichtsteuerung → Reiter „Gesang“ → „Gesang-Programm öffnen“.")));
      linien.replaceChildren();
      return;
    }
    const bedienen = !g.laeuft ? null : g.handy_an
      ? el("a.taste", { href: `http://${location.hostname}:8771/`, target: "_blank", rel: "noopener" }, "Gesang bedienen")
      : el("span.leise", {}, "Bedienen am iPad: am MacBook im Gesang-Programm „Handy koppeln“ drücken, dann den QR-Code mit der Kamera scannen.");
    oben.replaceChildren(el("section.fenster", {}, el("header", {}, "Gesang", el("span.leise.klein", {}, " · nur Anzeige, eingestellt wird im Gesang-Programm")),
      el("div.g-text", {}, g.laeuft ? `${MOTOR[g.zustand] || g.zustand || "läuft"}${g.geraet ? ` (${g.geraet})` : ""}`
        : "antwortet nicht mehr – am Pult auf die Clean-Kanäle wechseln!", " ", bedienen)));
    linien.replaceChildren(...(g.linien || []).map((l) => {
      const [text, art] = ZUSTAND[l.zustand] || [l.zustand, ""];
      return el(`section.fenster${l.an ? "" : ".g-aus"}`, {},
        el("header", {}, l.name, el(`span.chip${art ? "." + art : ""}`, {}, l.an ? text : "aus")),
        el("div.g-inhalt", {},
          el("div.leise", {}, [l.preset, l.clean_kanal ? `Clean am Pult: ${l.clean_kanal}` : ""].filter(Boolean).join(" · ")),
          pegelZeile("Eingang", l.ein), pegelZeile("Ausgang", l.aus), pegelZeile("Kompressor", l.komp, true),
          (l.ausgelassen || []).length ? el("div.g-hinweis", {}, `${l.ausgelassen.map((n) => (l.gruende?.[n] ? `${n} (${l.gruende[n]})` : n)).join(", ")} ausgelassen`) : null,
          l.an && l.still ? el("div.g-hinweis", {}, `Vom X32 kommt auf USB ${l.eingang} nichts an (ganz still)`) : null));
    }));
  }

  zeigen();
  const weg = abonnieren((s, teile) => { if (teile.includes("gesang")) zeigen(); });
  return () => weg();
}
