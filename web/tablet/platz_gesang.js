// Gesang-Platz auf der Handy-Seite: Hall, Echo und Tonhöhe pro Linie schalten und mischen, Gesang-Szenen laden.
// Die Szene zum aktuellen Punkt im Ablauf wird vorgeschlagen (steht ihr Name in der Gesang-Notiz oder heißt sie wie
// der Song) und lädt mit einem Druck. Das Gesang-Programm läuft am MacBook; die Lichtsteuerung reicht nur weiter.
// Eingang, Gerät und Puffer gibt es hier nicht – die bleiben am Mac.
import { befehl, stand } from "./verbindung.js";
import { el, meldung } from "./hilfe.js";
import { frage } from "./kontext.js";

const EFFEKTE = [["hall", "Hall", "hall_mix"], ["echo", "Echo", "echo_mix"], ["tonhoehe", "Tonhöhe", "tonhoehe_staerke"]];
const SICHER = [["bypass", "Effekte aus"], ["clean", "Clean"], ["stumm", "Stumm"]];

// Welche Szene passt zu diesem Punkt? Längster Szenen-Name, der in der Gesang-Notiz steht, sonst einer, der wie der Song heißt.
export function szeneFuer(punkt, szenen) {
  if (!punkt || !szenen?.length) return null;
  const notiz = String(punkt.notizen?.gesang || "").toLowerCase();
  const titel = String(punkt.song || punkt.titel || "").toLowerCase();
  const passend = szenen.filter((n) => (notiz && notiz.includes(n.toLowerCase())) || n.toLowerCase() === titel);
  return passend.sort((a, b) => b.length - a.length)[0] || null;
}

function knopf(art, text, aktion) {
  const k = el(`button.${art}`, {}, text);
  k.addEventListener("click", (e) => { e.preventDefault(); aktion(k); });
  return k;
}

async function senden(was, felder) {
  try {
    const antwort = await befehl(was, felder);
    if (antwort?.text) meldung(antwort.text, "ok", 2000);
  } catch {}
}

export function gesangPlatz(huelle) {
  let sigBau = "";
  let sigVorschlag = "";
  const teile = { vorschlag: el("div.gesang-vorschlag"), linien: el("div.gesang-linien"), szenen: el("div.gesang-szenen"),
    kopf: el("div") };
  const regler = new Map();          // "linie:feld" -> {eingabe, anzeige, ziehen}
  const schalter = new Map();        // "linie:schalter" -> Knopf
  huelle.replaceChildren(el("h3", {}, "Gesang"), teile.kopf, teile.vorschlag, teile.linien, teile.szenen);

  // Regler: höchstens alle 120 ms senden, der letzte Wert kommt immer an
  function reglerBauen(nr, feld) {
    const eingabe = el("input.gesang-regler", { type: "range", min: 0, max: 1, step: 0.05 });
    const anzeige = el("span.gesang-wert");
    const r = { eingabe, anzeige, ziehen: false, uhr: null, zuletzt: 0 };
    const los = () => { r.zuletzt = performance.now(); befehl("gesang_mix", { linie: nr, feld, wert: Number(eingabe.value) }, { still: true }).catch(() => {}); };
    eingabe.addEventListener("pointerdown", () => { r.ziehen = true; });
    const fertig = () => { r.ziehen = false; clearTimeout(r.uhr); los(); };
    eingabe.addEventListener("pointerup", fertig);
    eingabe.addEventListener("change", fertig);
    eingabe.addEventListener("input", () => {
      anzeige.textContent = `${Math.round(eingabe.value * 100)} %`;
      clearTimeout(r.uhr);
      if (performance.now() - r.zuletzt > 120) los(); else r.uhr = setTimeout(los, 130);
    });
    regler.set(`${nr}:${feld}`, r);
    return el("label.gesang-mix", {}, eingabe, anzeige);
  }

  function linieBauen(l) {
    const effekte = EFFEKTE.map(([id, name, feld]) => {
      const k = knopf("taste.gesang-effekt", name, () => senden("gesang_schalten", { linie: l.nummer, schalter: id, an: !k.classList.contains("an") }));
      schalter.set(`${l.nummer}:${id}`, k);
      return el("div.gesang-effekt-spalte", {}, k, reglerBauen(l.nummer, feld));
    });
    const sicher = SICHER.map(([id, name]) => {
      const k = knopf(`taste.klein.gesang-sicher.${id}`, name, async () => {
        const an = !k.classList.contains("an");
        if (id === "stumm" && an && !(await frage(`${l.name} stumm schalten?`, "Dann ist dieser Gesang im Saal nicht mehr zu hören.", "Stumm"))) return;
        senden("gesang_schalten", { linie: l.nummer, schalter: id, an });
      });
      schalter.set(`${l.nummer}:${id}`, k);
      return k;
    });
    return el("div.gesang-linie", { data: { nummer: l.nummer } },
      el("div.gesang-linie-kopf", {}, el("b", {}, l.name), el("span.leise.gesang-linie-zustand")),
      el("div.gesang-effekte", {}, effekte), el("div.gesang-sicher", {}, sicher));
  }

  function zeigen() {
    const g = stand.z.gesang;
    const e = stand.z.gesang_effekte;
    const a = stand.z.ablauf_voll;
    if (!g?.laeuft || !e?.laeuft) {
      sigBau = sigVorschlag = "";
      regler.clear(); schalter.clear();
      teile.kopf.replaceChildren(el("p.leise", {}, g?.weg ? "Das Gesang-Programm antwortet gerade nicht. Am Pult auf die Clean-Kanäle!"
        : "Das Gesang-Programm läuft nicht am MacBook (Lichtsteuerung → Reiter Gesang → öffnen)."));
      teile.vorschlag.replaceChildren(); teile.linien.replaceChildren(); teile.szenen.replaceChildren();
      return;
    }
    teile.kopf.replaceChildren(g.banner ? el(`div.platz-gesang-banner.${g.banner_art || ""}`, {}, g.banner) : "");

    // Vorschlag: Szene zum aktuellen Punkt (und was danach kommt)
    const jetzt = a?.jetzt, danach = a?.naechster;
    const fuerJetzt = szeneFuer(jetzt, e.szenen), fuerDanach = szeneFuer(danach, e.szenen);
    const sigV = JSON.stringify([jetzt?.titel, fuerJetzt, danach?.titel, fuerDanach, e.letzte_szene]);
    if (sigV !== sigVorschlag) {
      sigVorschlag = sigV;
      const zeilen = [];
      if (fuerJetzt) {
        const geladen = e.letzte_szene === fuerJetzt;
        zeilen.push(el("div.gesang-vorschlag-zeile", {}, el("span", {}, `Jetzt (${jetzt.titel}): `, el("b", {}, fuerJetzt)),
          geladen ? el("span.gesang-geladen", {}, "geladen ✓")
            : knopf("taste.gruen.gesang-laden", "Laden", () => senden("gesang_szene", { name: fuerJetzt }))));
      } else if (jetzt?.notizen?.gesang) {
        zeilen.push(el("div.leise", {}, `Jetzt: keine Szene passt zu „${jetzt.notizen.gesang}“.`));
      }
      if (fuerDanach) zeilen.push(el("div.leise", {}, `Danach (${danach.titel}): Szene „${fuerDanach}“`));
      teile.vorschlag.replaceChildren(...zeilen);
      teile.vorschlag.hidden = !zeilen.length;
    }

    // Linien: nur die, die im Gesang-Programm an sind. Neu bauen nur, wenn sich Namen oder an/aus ändern.
    const aktiv = e.linien.filter((l) => l.an);
    const sig = JSON.stringify([aktiv.map((l) => [l.nummer, l.name]), e.szenen]);
    if (sig !== sigBau) {
      sigBau = sig;
      regler.clear(); schalter.clear();
      teile.linien.replaceChildren(...(aktiv.length ? aktiv.map(linieBauen)
        : [el("p.leise", {}, "Im Gesang-Programm ist kein Kanal an (dort: Setup → Kanäle).")]));
      teile.szenen.replaceChildren(...(e.szenen.length ? [el("h3", {}, "Alle Szenen"), el("div.gesang-szenen-liste", {}, e.szenen.map((n) =>
        knopf(`taste.klein${n === e.letzte_szene ? ".an" : ""}`, n, () => senden("gesang_szene", { name: n }))))] : []));
    } else {
      teile.szenen.querySelectorAll("button").forEach((k) => k.classList.toggle("an", k.textContent === e.letzte_szene));
    }
    // Werte eintragen (ohne neu zu bauen: ein Regler, an dem gerade gezogen wird, bleibt in Ruhe)
    for (const l of aktiv) {
      for (const [id] of [...EFFEKTE, ...SICHER]) {
        const k = schalter.get(`${l.nummer}:${id}`);
        if (k) { k.classList.toggle("an", !!l[id]); k.disabled = !e.geholt; }
      }
      for (const [id, , feld] of EFFEKTE) {
        const r = regler.get(`${l.nummer}:${feld}`);
        if (!r) continue;
        r.eingabe.disabled = !e.geholt;
        r.eingabe.closest(".gesang-mix").hidden = !l[id];
        if (!r.ziehen && typeof l[feld] === "number" && Math.abs(Number(r.eingabe.value) - l[feld]) > 0.001) {
          r.eingabe.value = l[feld];
        }
        if (!r.ziehen) r.anzeige.textContent = typeof l[feld] === "number" ? `${Math.round(l[feld] * 100)} %` : "";
      }
      const zeile = g.linien[l.nummer - 1];
      const z = teile.linien.querySelector(`[data-nummer="${l.nummer}"] .gesang-linie-zustand`);
      if (z) z.textContent = [zeile?.preset, zeile?.still ? "kein Signal" : "", l.clean ? "CLEAN" : "", l.stumm ? "STUMM" : ""].filter(Boolean).join(" · ");
    }
  }
  return { zeigen };
}
