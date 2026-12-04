// Kurznachrichten am iPad (und auf den Platz-Seiten): Band mit OK, solange etwas an diesen Platz blinkt,
// und ein Blatt zum Senden (an wen + fertiger Knopf oder kurzer Text).
import { befehl, stand } from "./verbindung.js";
import { el, t, tippen, meldung } from "./hilfe.js";
import { blatt } from "./kontext.js";

const KNOEPFE = ["achtung", "los", "mikro", "ton", "licht", "pause", "hilfe"];

export const meinPlatz = () => stand.fest?.platz || "licht";

export function offene(n = stand.z.nachrichten, platz = meinPlatz()) {
  return (n?.liste || []).filter((x) => ["alle", platz].includes(x.an) && x.von !== platz && !x.gesehen.includes(platz));
}

export function nachrichtBand() {
  const band = el("div.nachricht-band", { hidden: true });
  let sig = "";
  function zeigen() {
    const n = stand.z.nachrichten;
    const offen = offene(n);
    const letzte = offen[offen.length - 1];
    const neu = letzte ? `${letzte.nr}/${offen.length}` : "";
    if (neu === sig) return;
    sig = neu;
    band.hidden = !letzte;
    if (!letzte) return band.replaceChildren();
    const von = n.empfaenger?.[letzte.von] ?? letzte.von;
    band.replaceChildren(
      el("div", { html: `📣 ${t(von)}${letzte.von_name ? ` (${t(letzte.von_name)})` : ""}${letzte.an === "alle" ? " an alle" : ""}: <b>${t(letzte.text)}</b>
        <small>${t(letzte.zeit)}${offen.length > 1 ? ` · noch ${offen.length - 1}` : ""}</small>` }),
      tippen(el("button.taste.gruen", {}, "OK"), () => befehl("nachricht_gesehen", { nr: letzte.nr }).catch(() => {})));
  }
  return { element: band, zeigen };
}

export function nachrichtSenden() {
  const n = stand.z.nachrichten || {};
  const platz = meinPlatz();
  let an = "alle";
  const ziele = el("div.nachricht-ziele");
  function zieleBauen() {
    ziele.replaceChildren(...Object.entries(n.empfaenger || {}).filter(([id]) => id !== platz).map(([id, name]) =>
      tippen(el(`button.taste.klein${id === an ? ".an" : ""}`, {}, name), () => { an = id; zieleBauen(); })));
  }
  zieleBauen();
  let zu = null;
  const schicken = async (daten) => {
    try {
      await befehl("nachricht", { an, ...daten });
      meldung(`Gesendet an ${n.empfaenger?.[an] ?? an}.`, "ok");
      zu?.();
    } catch {}
  };
  const knoepfe = el("div.nachricht-vorlagen", {}, KNOEPFE.filter((k) => n.vorlagen?.[k]).map((k) =>
    tippen(el("button.taste", {}, n.vorlagen[k]), () => schicken({ art: k }))));
  const text = el("input.eingabe", { maxlength: 80, placeholder: "oder kurzer Text …", enterkeyhint: "send", autocomplete: "off" });
  text.addEventListener("keydown", (e) => { if (e.key === "Enter" && text.value.trim()) schicken({ text: text.value }); });
  const eigene = (n.liste || []).filter((x) => x.von === platz).slice(-3).reverse();
  const liste = el("div.nachricht-eigene", {}, eigene.map((x) => el("div", {},
    `${x.zeit} → ${n.empfaenger?.[x.an] ?? x.an}: ${x.text} ${x.gesehen.length ? "✓ " + x.gesehen.map((p) => n.empfaenger?.[p] ?? p).join(", ") : "(noch nicht gesehen)"}`)));
  zu = blatt("Nachricht an …", el("div.nachricht-blatt", {}, ziele, knoepfe, text, liste),
    [{ text: "Schließen" }, { text: "Text senden", art: "gruen", aktion: () => { if (text.value.trim()) schicken({ text: text.value }); return false; } }]);
}
