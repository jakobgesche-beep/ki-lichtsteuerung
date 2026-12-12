// Das frei belegbare Feld: Fenster hinzufügen, verschieben, größer und kleiner ziehen – sie rasten im Raster ein
// und überlappen sich nie. Jedes Fenster hat eigene Einstellungen (Zahnrad). Der Stand wird im Programm
// gespeichert (nicht im Browser), Views kommen in den View-Pool.
import { t, meldung } from "../api.js";
import { ARTEN, KATEGORIEN } from "./arten.js";

export const SPALTEN = 24;
export const ZEILEN = 12;
const MIN_W = 2, MIN_H = 2;

let zaehler = 0;
const neueId = () => `f${Date.now().toString(36)}${(zaehler++).toString(36)}`;

function ueberlappt(a, b) {
  return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
}

export function feldBauen(huelle, ctx, { beiAenderung }) {
  huelle.classList.add("feld");
  huelle.innerHTML = `<div class="feld-raster"></div><div class="feld-geist" hidden></div>
    <div class="feld-leer" hidden><p>Das Feld ist leer.</p><button data-feld-plus class="haupt">+ Fenster hinzufügen</button></div>`;
  const geist = huelle.querySelector(".feld-geist");
  const leer = huelle.querySelector(".feld-leer");
  const fenster = new Map();          // id -> {daten, element, inhalt}

  const prozentX = (x) => `${(x / SPALTEN) * 100}%`;
  const prozentY = (y) => `${(y / ZEILEN) * 100}%`;
  function platzieren(element, d) {
    element.style.left = prozentX(d.x);
    element.style.top = prozentY(d.y);
    element.style.width = `calc(${prozentX(d.w)} - 4px)`;
    element.style.height = `calc(${prozentY(d.h)} - 4px)`;
  }

  function frei(rechteck, ausser = null) {
    if (rechteck.x < 0 || rechteck.y < 0 || rechteck.x + rechteck.w > SPALTEN || rechteck.y + rechteck.h > ZEILEN) return false;
    for (const [id, f] of fenster) if (id !== ausser && ueberlappt(rechteck, f.daten)) return false;
    return true;
  }

  function freierPlatz(w, h) {
    for (let groesse = 0; groesse < 8; groesse++) {
      const breite = Math.max(MIN_W, w - groesse), hoehe = Math.max(MIN_H, h - Math.floor(groesse / 2));
      for (let y = 0; y + hoehe <= ZEILEN; y++) {
        for (let x = 0; x + breite <= SPALTEN; x++) {
          if (frei({ x, y, w: breite, h: hoehe })) return { x, y, w: breite, h: hoehe };
        }
      }
    }
    return null;
  }

  function inhaltBauen(f) {
    f.inhalt?.abbauen?.();
    const art = ARTEN[f.daten.typ];
    const koerper = f.element.querySelector(".fx-koerper");
    koerper.replaceChildren();
    koerper.className = `fx-koerper fx-${f.daten.typ}`;
    f.element.querySelector(".fx-name").textContent = art.titel(f.daten.einst ?? {});
    try {
      f.inhalt = art.baue(koerper, ctx, f.daten.einst ?? {}, {
        einstellen: (neu) => { f.daten.einst = { ...(f.daten.einst ?? {}), ...neu }; inhaltBauen(f); beiAenderung(); },
        merken: (neu) => { f.daten.einst = { ...(f.daten.einst ?? {}), ...neu }; beiAenderung(); },   // ohne Neubau
        titel: (text) => { f.element.querySelector(".fx-name").textContent = text; },
      }) ?? {};
    } catch (fehler) {
      console.error(fehler);
      koerper.innerHTML = `<p class="leise">Dieses Fenster ließ sich nicht aufbauen.</p>`;
      f.inhalt = {};
    }
  }

  function hinzufuegen(daten, { speichern = true } = {}) {
    if (!ARTEN[daten.typ]) return null;
    const d = { id: daten.id ?? neueId(), typ: daten.typ, x: daten.x, y: daten.y, w: daten.w, h: daten.h, einst: daten.einst ?? {} };
    const element = document.createElement("section");
    element.className = "fx";
    element.dataset.id = d.id;
    element.innerHTML = `<header class="fx-titel" title="Ziehen: verschieben">
        <span class="fx-name"></span><span class="fx-knoepfe">
        ${ARTEN[d.typ].einstellungen ? `<button class="fx-knopf" data-fx-einst title="Einstellungen dieses Fensters">⚙</button>` : ""}
        <button class="fx-knopf" data-fx-zu title="Fenster schließen">×</button></span></header>
      <div class="fx-koerper"></div><div class="fx-ecke" title="Ziehen: größer oder kleiner"></div>`;
    huelle.append(element);
    const f = { daten: d, element, inhalt: null };
    fenster.set(d.id, f);
    platzieren(element, d);
    inhaltBauen(f);
    leer.hidden = fenster.size > 0;
    if (speichern) beiAenderung();
    return f;
  }

  function entfernen(id, { speichern = true } = {}) {
    const f = fenster.get(id);
    if (!f) return;
    f.inhalt?.abbauen?.();
    f.element.remove();
    fenster.delete(id);
    leer.hidden = fenster.size > 0;
    if (speichern) beiAenderung();
  }

  // --- Ziehen und Größe ändern --------------------------------------------------------------------------

  function zelle(ereignis) {
    const r = huelle.getBoundingClientRect();
    return { x: ((ereignis.clientX - r.left) / r.width) * SPALTEN, y: ((ereignis.clientY - r.top) / r.height) * ZEILEN };
  }

  huelle.addEventListener("pointerdown", (ereignis) => {
    const griff = ereignis.target.closest(".fx-titel, .fx-ecke");
    if (!griff || ereignis.target.closest("button") || ereignis.button !== 0) return;
    const element = griff.closest(".fx");
    const f = fenster.get(element.dataset.id);
    if (!f) return;
    ereignis.preventDefault();
    const groesse = griff.classList.contains("fx-ecke");
    const start = zelle(ereignis);
    const alt = { ...f.daten };
    let ziel = { ...alt };
    element.classList.add("zieht");
    griff.setPointerCapture(ereignis.pointerId);
    const bewegen = (e) => {
      const jetzt = zelle(e);
      const dx = Math.round(jetzt.x - start.x), dy = Math.round(jetzt.y - start.y);
      ziel = groesse
        ? { ...alt, w: Math.max(MIN_W, Math.min(SPALTEN - alt.x, alt.w + dx)), h: Math.max(MIN_H, Math.min(ZEILEN - alt.y, alt.h + dy)) }
        : { ...alt, x: Math.max(0, Math.min(SPALTEN - alt.w, alt.x + dx)), y: Math.max(0, Math.min(ZEILEN - alt.h, alt.y + dy)) };
      geist.hidden = false;
      platzieren(geist, ziel);
      geist.classList.toggle("besetzt", !frei(ziel, f.daten.id));
    };
    const loslassen = () => {
      griff.removeEventListener("pointermove", bewegen);
      griff.removeEventListener("pointerup", loslassen);
      griff.removeEventListener("pointercancel", loslassen);
      element.classList.remove("zieht");
      geist.hidden = true;
      if ((ziel.x !== alt.x || ziel.y !== alt.y || ziel.w !== alt.w || ziel.h !== alt.h) && frei(ziel, f.daten.id)) {
        Object.assign(f.daten, { x: ziel.x, y: ziel.y, w: ziel.w, h: ziel.h });
        platzieren(element, f.daten);
        f.inhalt?.groesse?.();
        beiAenderung();
      }
    };
    griff.addEventListener("pointermove", bewegen);
    griff.addEventListener("pointerup", loslassen);
    griff.addEventListener("pointercancel", loslassen);
  });

  huelle.addEventListener("click", (ereignis) => {
    if (ereignis.target.closest("[data-feld-plus]")) return auswahlZeigen();
    const knopf = ereignis.target.closest("[data-fx-zu], [data-fx-einst]");
    if (!knopf) return;
    const id = knopf.closest(".fx").dataset.id;
    if (knopf.dataset.fxZu !== undefined) return entfernen(id);
    einstellungenZeigen(fenster.get(id), knopf);
  });

  // --- Einstellungen eines Fensters ----------------------------------------------------------------------

  function einstellungenZeigen(f, knopf) {
    document.querySelector(".fx-einst")?.remove();
    const art = ARTEN[f.daten.typ];
    const einst = f.daten.einst ?? {};
    const karte = document.createElement("div");
    karte.className = "fx-einst";
    karte.innerHTML = `<header>${t(art.titel(einst))}</header>` + art.einstellungen.map((e) => `
      <label>${t(e.titel)}<select data-einst="${e.name}">${Object.entries(e.werte(ctx)).map(([wert, text]) =>
        `<option value="${t(wert)}" ${String(einst[e.name] ?? e.standard) === String(wert) ? "selected" : ""}>${t(text)}</option>`).join("")}</select></label>`).join("")
      + `<button class="klein" data-einst-zu>Fertig</button>`;
    document.body.append(karte);
    const r = knopf.getBoundingClientRect();
    karte.style.left = `${Math.max(8, Math.min(window.innerWidth - 260, r.right - 240))}px`;
    karte.style.top = `${Math.min(window.innerHeight - karte.offsetHeight - 8, r.bottom + 4)}px`;
    karte.addEventListener("change", (e) => {
      const feld = e.target.closest("[data-einst]");
      if (!feld) return;
      f.daten.einst = { ...(f.daten.einst ?? {}), [feld.dataset.einst]: feld.value };
      inhaltBauen(f);
      beiAenderung();
    });
    const zu = (e) => {
      if (e.type === "keydown" && e.key !== "Escape") return;
      if (e.type === "pointerdown" && karte.contains(e.target)) return;
      if (e.type === "click" && !e.target.closest("[data-einst-zu]")) return;
      karte.remove();
      document.removeEventListener("pointerdown", zu, true);
      document.removeEventListener("keydown", zu, true);
    };
    karte.addEventListener("click", zu);
    setTimeout(() => {
      document.addEventListener("pointerdown", zu, true);
      document.addEventListener("keydown", zu, true);
    });
  }

  // --- „+“: Fenster-Art wählen ---------------------------------------------------------------------------

  function auswahlZeigen() {
    document.querySelector(".fx-auswahl")?.remove();
    const karte = document.createElement("div");
    karte.className = "fx-auswahl";
    karte.innerHTML = `<div class="fx-auswahl-karte"><header><b>Fenster hinzufügen</b>
        <span class="leise">Antippen: kommt an den nächsten freien Platz. Danach ziehen und größer machen.</span>
        <button class="klein" data-auswahl-zu>Schließen</button></header>
      ${KATEGORIEN.map((kategorie) => `<section><h3>${t(kategorie)}</h3><div class="fx-auswahl-raster">
        ${Object.entries(ARTEN).filter(([, a]) => a.kategorie === kategorie).map(([typ, a]) =>
          `<button data-neu="${typ}"><b>${t(a.titel({}))}</b><span>${t(a.hilfe ?? "")}</span></button>`).join("")}
      </div></section>`).join("")}</div>`;
    document.body.append(karte);
    const zu = () => { karte.remove(); document.removeEventListener("keydown", esc, true); };
    const esc = (e) => { if (e.key === "Escape") { e.stopPropagation(); zu(); } };
    document.addEventListener("keydown", esc, true);
    karte.addEventListener("click", (e) => {
      if (e.target === karte || e.target.closest("[data-auswahl-zu]")) return zu();
      const knopf = e.target.closest("[data-neu]");
      if (!knopf) return;
      const art = ARTEN[knopf.dataset.neu];
      const platz = freierPlatz(art.standard.w, art.standard.h);
      if (!platz) return meldung("Kein Platz mehr frei: erst ein Fenster kleiner machen oder schließen.");
      zu();
      hinzufuegen({ typ: knopf.dataset.neu, ...platz, einst: { ...(art.standardEinst ?? {}) } });
    });
  }

  // --- Ganzes Feld ---------------------------------------------------------------------------------------------

  function laden(liste) {
    for (const id of [...fenster.keys()]) entfernen(id, { speichern: false });
    const belegt = [];
    for (const d of liste ?? []) {
      if (!ARTEN[d.typ]) continue;
      const r = {
        x: Math.max(0, Math.min(SPALTEN - MIN_W, Math.round(d.x))), y: Math.max(0, Math.min(ZEILEN - MIN_H, Math.round(d.y))),
        w: Math.max(MIN_W, Math.round(d.w)), h: Math.max(MIN_H, Math.round(d.h)),
      };
      r.w = Math.min(r.w, SPALTEN - r.x);
      r.h = Math.min(r.h, ZEILEN - r.y);
      if (belegt.some((b) => ueberlappt(b, r))) continue;          // kaputte Ansicht: Überlappendes weglassen
      belegt.push(r);
      hinzufuegen({ ...d, ...r }, { speichern: false });
    }
    leer.hidden = fenster.size > 0;
  }

  function stand() {
    return [...fenster.values()].map(({ daten: d }) => ({ id: d.id, typ: d.typ, x: d.x, y: d.y, w: d.w, h: d.h, einst: d.einst ?? {} }));
  }

  // Ereignisse an alle Fenster weitergeben (Pult, Live, Pools, Modus …)
  const abmelden = ctx.an((art) => {
    for (const f of fenster.values()) {
      try { f.inhalt?.aktualisieren?.(art); } catch (fehler) { console.error(fehler); }
    }
  });
  const beobachter = new ResizeObserver(() => { for (const f of fenster.values()) f.inhalt?.groesse?.(); });
  beobachter.observe(huelle);

  return {
    laden, stand, auswahlZeigen,
    abbauen() {
      abmelden();
      beobachter.disconnect();
      for (const id of [...fenster.keys()]) entfernen(id, { speichern: false });
      document.querySelector(".fx-einst")?.remove();
      document.querySelector(".fx-auswahl")?.remove();
    },
  };
}
