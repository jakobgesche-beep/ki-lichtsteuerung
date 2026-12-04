// Master-Spalte rechts, immer sichtbar: GO+ / GO− / PAUSE / AUS für den gewählten Executor, Grand Master,
// die Not-Tasten (Blackout, Warmweiß, Automatik Pause, Strobo aus), Tap und der KI-Knopf.
import { befehl, faderSenden, stand, abonnieren } from "./verbindung.js";
import { el, t, tippen } from "./hilfe.js";
import { fader } from "./fader.js";
import { frage } from "./kontext.js";
import { nachrichtSenden } from "./nachrichten.js";

const NOT = [["blackout", "BLACKOUT", "rot"], ["warmweiss", "WARMWEISS", "gelb"], ["pause", "AUTO PAUSE", "blau"], ["strobo_aus", "STROBO AUS", "grau"]];

export function masterSpalte(wurzel, { chatOeffnen }) {
  const hauptName = el("div.master-haupt");
  const ablauf = el("div.master-ablauf", { hidden: true });
  const go = tippen(el("button.taste.go.gross", {}, "GO+"), () => befehl("go_haupt", { richtung: "plus" }).catch(() => {}));
  const zurueck = tippen(el("button.taste.gross", {}, "GO−"), () => befehl("go_haupt", { richtung: "minus" }).catch(() => {}));
  const aus = tippen(el("button.taste.gross", {}, "AUS"), () => befehl("haupt_aus").catch(() => {}));
  // Pause: Überblendung des gewählten Faders anhalten, nochmal = weiter
  const pause = tippen(el("button.taste.gross.pause-knopf", {}, "PAUSE"), () => befehl("haupt_pause").catch(() => {}));
  const gm = fader({ art: "grand", beiAenderung: (wert) => faderSenden(0, wert, "grand") });
  const gmWert = el("div.gm-titel", {}, "GRAND");
  const notKnoepfe = Object.fromEntries(NOT.map(([art, text, farbe]) => [art, tippen(el(`button.taste.not.${farbe}`, { data: { art } }, text), async () => {
    const an = !stand.z.ov?.[art];
    if (art === "blackout" && !an && !(await frage("Blackout beenden?", "Das Licht geht wieder an.", "Licht an", "gruen"))) return;
    befehl("override", { taste: art, an }).catch(() => {});
  })]));
  const tap = tippen(el("button.taste.tap", {}, el("b", {}, "TAP"), el("span.tap-bpm", {}, "–")), () => befehl("tap").catch(() => {}));
  const ki = tippen(el("button.taste.ki", {}, "KI-Chat"), () => chatOeffnen());
  const ruf = tippen(el("button.taste.ruf", {}, el("b", {}, "📣"), el("span", {}, "Nachricht")), () => nachrichtSenden());

  wurzel.replaceChildren(el("div.master", {},
    ablauf, hauptName, el("div.master-go", {}, go, el("div.master-drei", {}, zurueck, pause, aus)),
    el("div.master-gm", {}, gmWert, gm.element),
    el("div.master-not", {}, ...Object.values(notKnoepfe)),
    el("div.master-zwei", {}, tap, ruf, ki)));

  return abonnieren((s, teile) => {
    if (teile.includes("master") || teile.includes("exec")) {
      const m = s.z.master || {};
      const h = s.z.exec[String(m.haupt)] || {};
      hauptName.innerHTML = `<span>Executor ${t(m.haupt || "")}</span><b>${t(h.label || h.name || "–")}</b>`;
      pause.classList.toggle("an", Boolean(h.pausiert));
      pause.disabled = h.art !== "sequenz";
      gm.setzen(m.grand ?? 1);
      gmWert.textContent = `GRAND ${Math.round((m.grand ?? 1) * 100)}`;
    }
    if (teile.includes("ablauf")) {
      // Show-Ablauf: was jetzt dran ist und die Notiz fürs Licht (Weiter drückt Platz 5)
      const a = s.z.ablauf || {};
      ablauf.hidden = !a.anzahl;
      const jetzt = a.jetzt, danach = a.naechster;
      ablauf.innerHTML = a.aktuell < 0 ? `<b>Ablauf: noch nicht angefangen</b><small>zuerst: ${t(danach?.titel || "–")}</small>`
        : `<b>${a.aktuell + 1}/${a.anzahl} ${t(jetzt?.titel || "")}</b>${jetzt?.notizen?.licht ? `<span>${t(jetzt.notizen.licht)}</span>` : ""}
           <small>danach: ${t(danach?.titel || "Ende")}</small>`;
    }
    if (teile.includes("ov")) for (const [art, knopf] of Object.entries(notKnoepfe)) knopf.classList.toggle("an", Boolean(s.z.ov?.[art]));
    if (teile.includes("show") || teile.includes("musik")) tap.lastChild.textContent = s.z.show?.tap ? `${Math.round(s.z.show.tap)}` : `${Math.round(s.z.musik?.bpm || 0) || "–"}`;
    if (teile.includes("chat")) ki.classList.toggle("denkt", Boolean(s.z.chat?.denkt));
  });
}
