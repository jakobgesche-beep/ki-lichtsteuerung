// Bühnen-Fenster: 3D-Vorschau und Layout (2D-Plan von oben mit Auswahl per Klick und Lasso).
import { meldung } from "../api.js";
import { Buehne3D, KAMERAS, STANDARD_EINSTELLUNGEN } from "../buehne3d.js";

const QUELLEN = { auto: "Automatisch (Vorschau, wenn es eine gibt)", live: "Immer live" };

function werteVon(ctx, quelle) {
  const live = ctx.live;
  if (!live) return null;
  if (quelle === "live") return { geraete: live.geraete, vorschau: false };
  if (live.chat_vorschau?.geraete) return { geraete: live.chat_vorschau.geraete, vorschau: "Vorschau Licht-Chat" };
  if (live.pult?.blind && live.vorschau?.geraete) return { geraete: live.vorschau.geraete, vorschau: "Blind (Vorschau)" };
  return { geraete: live.geraete, vorschau: false };
}

// --- 3D ---------------------------------------------------------------------------------------------

export const dreiDFenster = {
  kategorie: "Bühne", titel: () => "3D", hilfe: "Bühne in 3D: Halle, Strahlen im Dunst, Treffer, Köpfe drehen sich",
  standard: { w: 10, h: 7 },
  einstellungen: [{ name: "quelle", titel: "Zeigt", standard: "auto", werte: () => QUELLEN }],
  baue(koerper, ctx, einst, rahmen) {
    const e = { ...STANDARD_EINSTELLUNGEN, ...einst };
    koerper.innerHTML = `<div class="drei-d"></div><span class="buehne-schild" hidden></span>
      <div class="d3-leiste">
        <span class="d3-gruppe">${Object.entries(KAMERAS).map(([k, v]) => `<button class="klein" data-d3-kamera="${k}">${v}</button>`).join("")}
          <span class="d3-eigene"></span><button class="klein" data-d3-merken title="Diese Kamera als eigenen Platz merken">＋</button></span>
        <label class="d3-dunst" title="Dunst: wie viel Nebel in der Luft ist (Strahlen sichtbar)">Dunst
          <input type="range" min="0" max="100" step="5" value="${Math.round(e.dunst * 100)}" data-d3-dunst></label>
        <span class="d3-gruppe">
          <button class="klein ${e.sperrzone ? "an" : ""}" data-d3-schalter="sperrzone" title="Sperrzone über dem Publikum zeigen">Sperrzone</button>
          <button class="klein ${e.figuren ? "an" : ""}" data-d3-schalter="figuren" title="Publikum als Figuren">Publikum</button>
          <button class="klein ${e.namen ? "an" : ""}" data-d3-schalter="namen" title="Namen über den Geräten">Namen</button>
          <button class="klein ${e.glanz ? "an" : ""}" data-d3-schalter="glanz" title="Glanz um helle Linsen (braucht mehr Rechenkraft)">Glanz</button>
          <button class="klein" data-d3-vollbild title="Vollbild (Esc beendet)">⤢</button></span>
        <span class="d3-fps leise" title="Bilder pro Sekunde"></span>
      </div>`;
    const schild = koerper.querySelector(".buehne-schild");
    let buehne = null;
    let schildText = "";
    let auswahlSig = "";
    function eigeneZeigen() {
      koerper.querySelector(".d3-eigene").innerHTML = (e.kameras ?? []).map((k, i) =>
        `<button class="klein" data-d3-eigene="${i}" title="Eigener Kamera-Platz (Rechtsklick: löschen)">${i + 1}</button>`).join("");
    }
    function starten() {
      if (buehne || !ctx.aufbau) return;
      try {
        buehne = new Buehne3D(koerper.querySelector(".drei-d"), ctx.aufbau, { nah: true, einst: e });
      } catch (fehler) {
        console.error(fehler);
        koerper.innerHTML = `<p class="leise">3D geht auf diesem Rechner nicht (WebGL fehlt).</p>`;
        return;
      }
      koerper.querySelector(".drei-d").buehne = buehne;        // für Rundgänge im Browser (Playwright)
      if (e.kamera) buehne.kameraSetzen(e.kamera, true);
      buehne.beiWahl = (id, dazu) => {
        if (!id) { if (!dazu) ctx.waehlen({ geraete: [], art: "setzen" }).catch(() => {}); return; }
        ctx.waehlen({ geraete: [id], art: dazu ? "umschalten" : "setzen" }).catch(() => {});
      };
      buehne.beiBildrate = (fps, stufe) => {
        koerper.querySelector(".d3-fps").textContent = `${fps} B/s${stufe < 3 ? " · einfacher" : ""}`;
      };
      auswahlSig = "";
    }
    function zeigen() {
      starten();
      const w = werteVon(ctx, e.quelle ?? "auto");
      if (!buehne || !w) return;
      buehne.setzeWerte(w.geraete);
      const sig = (ctx.pult?.auswahl ?? []).join(",");
      if (sig !== auswahlSig) { auswahlSig = sig; buehne.setzeAuswahl(ctx.pult?.auswahl ?? []); }
      const text = w.vorschau || "";
      if (text !== schildText) {
        schildText = text;
        schild.textContent = text;
        schild.hidden = !text;
        rahmen.titel(text ? `3D · ${text}` : "3D");
      }
    }
    // Kamera merken, wenn man sie bewegt hat (gespeichert mit der View)
    let kameraUhr = null;
    const kameraMerken = () => {
      clearTimeout(kameraUhr);
      kameraUhr = setTimeout(() => { if (buehne) { e.kamera = buehne.kameraStand(); rahmen.merken?.({ kamera: e.kamera }); } }, 800);
    };
    koerper.addEventListener("pointerup", (ev) => { if (ev.target.tagName === "CANVAS") kameraMerken(); });
    koerper.addEventListener("wheel", (ev) => { if (ev.target.tagName === "CANVAS") kameraMerken(); }, { passive: true });
    koerper.addEventListener("click", (ev) => {
      const k = ev.target.closest("button");
      if (!k || !buehne) return;
      const d = k.dataset;
      if (d.d3Kamera) { buehne.kameraSetzen(d.d3Kamera); kameraMerken(); }
      if (d.d3Eigene !== undefined) { buehne.kameraSetzen(e.kameras[Number(d.d3Eigene)]); kameraMerken(); }
      if (d.d3Merken !== undefined) {
        e.kameras = [...(e.kameras ?? []), buehne.kameraStand()].slice(-6);
        rahmen.merken?.({ kameras: e.kameras });
        eigeneZeigen();
        meldung(`Kamera-Platz ${e.kameras.length} gemerkt.`, "ok");
      }
      if (d.d3Schalter) {
        const name = d.d3Schalter;
        e[name] = !e[name];
        k.classList.toggle("an", e[name]);
        buehne.einstellen({ [name]: e[name] });
        rahmen.merken?.({ [name]: e[name] });
      }
      if (d.d3Vollbild !== undefined) buehne.vollbild();
    });
    koerper.addEventListener("contextmenu", (ev) => {
      const k = ev.target.closest("[data-d3-eigene]");
      if (!k) return;
      ev.preventDefault();
      e.kameras = e.kameras.filter((_, i) => i !== Number(k.dataset.d3Eigene));
      rahmen.merken?.({ kameras: e.kameras });
      eigeneZeigen();
    });
    koerper.querySelector("[data-d3-dunst]").addEventListener("input", (ev) => {
      e.dunst = Number(ev.target.value) / 100;
      buehne?.einstellen({ dunst: e.dunst });
      clearTimeout(kameraUhr);
      rahmen.merken?.({ dunst: e.dunst });
    });
    eigeneZeigen();
    zeigen();
    return {
      aktualisieren: (art) => {
        if (art === "info" && buehne) { buehne.beenden(); buehne = null; koerper.querySelector(".drei-d").replaceChildren(); }
        if (art === "live" || art === "info" || art === "pult") zeigen();
      },
      abbauen: () => { clearTimeout(kameraUhr); buehne?.beenden(); },
    };
  },
};

// --- Layout (2D von oben) ---------------------------------------------------------------------------

export const layoutFenster = {
  kategorie: "Bühne", titel: () => "Layout", hilfe: "Bühne von oben: Geräte antippen oder mit dem Lasso wählen, live in Farbe",
  standard: { w: 8, h: 5 },
  einstellungen: [{ name: "quelle", titel: "Zeigt", standard: "auto", werte: () => QUELLEN },
    { name: "strahlen", titel: "Lichtflecken", standard: "an", werte: () => ({ an: "Zeigen", aus: "Nicht zeigen" }) }],
  baue(koerper, ctx, einst) {
    koerper.innerHTML = `<canvas class="layout-leinwand" title="Klick: wählen · ⇧: dazu/weg · Ziehen: Lasso · ⌥-Klick: Köpfe zeigen dorthin"></canvas>`;
    const leinwand = koerper.querySelector("canvas");
    let lasso = null;
    let bereich = null;

    function masse(b, h) {
      const a = ctx.aufbau;
      if (!a) return null;
      if (!bereich) {
        const xs = a.geraete.map((g) => g.ort?.x ?? 0), ys = a.geraete.map((g) => g.ort?.y ?? 0);
        bereich = {
          x0: Math.min(-a.buehne.breite_m / 2 - 0.8, ...xs.map((x) => x - 0.8)), x1: Math.max(a.buehne.breite_m / 2 + 0.8, ...xs.map((x) => x + 0.8)),
          y0: Math.min(-2.5, ...ys.map((y) => y - 0.8)), y1: Math.max(a.buehne.tiefe_m + 0.8, ...ys.map((y) => y + 0.8)),
        };
      }
      const s = Math.min(b / (bereich.x1 - bereich.x0), h / (bereich.y1 - bereich.y0));
      const ox = (b - s * (bereich.x1 - bereich.x0)) / 2, oy = (h - s * (bereich.y1 - bereich.y0)) / 2;
      return {
        s, zu: (x, y) => [ox + (x - bereich.x0) * s, h - (oy + (y - bereich.y0) * s)],
        aus: (px, py) => [bereich.x0 + (px - ox) / s, bereich.y0 + (h - py - oy) / s],
      };
    }

    function zeichnen() {
      const b = koerper.clientWidth, h = koerper.clientHeight;
      if (!b || !h) return;
      const pr = window.devicePixelRatio || 1;
      if (leinwand.width !== Math.round(b * pr) || leinwand.height !== Math.round(h * pr)) {
        leinwand.width = Math.round(b * pr); leinwand.height = Math.round(h * pr);
        leinwand.style.width = `${b}px`; leinwand.style.height = `${h}px`;
      }
      const c = leinwand.getContext("2d");
      c.setTransform(pr, 0, 0, pr, 0, 0);
      c.clearRect(0, 0, b, h);
      const m = masse(b, h);
      if (!m) return;
      const a = ctx.aufbau;
      const pub = a.publikum;
      let [x0, y0] = m.zu(pub.x_von_m, Math.min(pub.y_bis_m, 0));
      let [x1, y1] = m.zu(pub.x_bis_m, Math.max(pub.y_von_m, bereich.y0));
      c.fillStyle = "rgba(226,71,59,.08)"; c.fillRect(x0, y0, x1 - x0, y1 - y0);
      c.fillStyle = "#5c636c"; c.font = "10px -apple-system, sans-serif"; c.fillText("Publikum", x0 + 6, y1 - 6);
      [x0, y0] = m.zu(-a.buehne.breite_m / 2, a.buehne.tiefe_m);
      [x1, y1] = m.zu(a.buehne.breite_m / 2, 0);
      c.fillStyle = "#1d2025"; c.fillRect(x0, y0, x1 - x0, y1 - y0);
      c.strokeStyle = "#3b4048"; c.lineWidth = 1; c.strokeRect(x0 + 0.5, y0 + 0.5, x1 - x0, y1 - y0);
      c.fillStyle = "#5c636c"; c.fillText("Bühne", x0 + 6, y0 + 13);
      const w = werteVon(ctx, einst.quelle ?? "auto");
      const nachId = new Map((w?.geraete ?? []).map((g) => [g.id, g]));
      const kante = a.buehne.hoehe_kante_m || 0;
      if ((einst.strahlen ?? "an") === "an") {
        c.globalCompositeOperation = "lighter";
        for (const info of a.geraete) {
          const g = nachId.get(info.id);
          if (!g || !info.leuchtet || !g.richtung || g.hell <= 0.02 || !info.ort) continue;
          const [dx, dy, dz] = g.richtung;
          if (dz >= -0.05) continue;
          const { x, y, z } = info.ort;
          let t = (z - (y > 0 ? kante : 0)) / -dz;
          let tx = x + t * dx, ty = y + t * dy;
          if (ty < 0 && kante > 0) { t = z / -dz; tx = x + t * dx; ty = y + t * dy; }
          const [px, py] = m.zu(tx, ty);
          const radius = Math.max(5, Math.tan(((info.kegel || 20) * Math.PI) / 360) * t * m.s);
          const [r, gg, bb] = g.farbe.map((f) => Math.round(f * 255));
          const verlauf = c.createRadialGradient(px, py, 0, px, py, radius);
          verlauf.addColorStop(0, `rgba(${r},${gg},${bb},${Math.min(0.9, g.hell * 0.8)})`);
          verlauf.addColorStop(1, `rgba(${r},${gg},${bb},0)`);
          c.fillStyle = verlauf; c.beginPath(); c.arc(px, py, radius, 0, 7); c.fill();
        }
        c.globalCompositeOperation = "source-over";
      }
      const auswahl = new Set(ctx.pult?.auswahl ?? []);
      const prog = ctx.pult?.programmer?.werte ?? {};
      const nummern = new Map((ctx.info?.geraete ?? []).map((g) => [g.id, g.nummer]));
      for (const info of a.geraete) {
        if (!info.ort) continue;
        const g = nachId.get(info.id);
        const [px, py] = m.zu(info.ort.x, info.ort.y);
        const hell = g ? Math.max(0.18, g.hell) : 0.18;
        c.fillStyle = g ? `rgb(${g.farbe.map((f) => Math.round(30 + f * 225 * hell)).join(",")})` : "#333";
        c.strokeStyle = auswahl.has(info.id) ? "#ffcf3a" : "#0b0c0e"; c.lineWidth = auswahl.has(info.id) ? 2.5 : 1.5;
        c.beginPath();
        if (info.beweglich) c.arc(px, py, 8, 0, 7); else c.rect(px - 7, py - 7, 14, 14);
        c.fill(); c.stroke();
        if (prog[info.id]) { c.fillStyle = "#ff5b4f"; c.beginPath(); c.arc(px + 7, py - 7, 3, 0, 7); c.fill(); }
        c.fillStyle = "#c9cdd2"; c.font = "10px -apple-system, sans-serif";
        c.fillText(String(nummern.get(info.id) ?? ""), px - 3, py + 20);
      }
      if (lasso) {
        c.strokeStyle = "#ffcf3a"; c.setLineDash([4, 3]); c.lineWidth = 1;
        c.strokeRect(Math.min(lasso.x0, lasso.x1), Math.min(lasso.y0, lasso.y1), Math.abs(lasso.x1 - lasso.x0), Math.abs(lasso.y1 - lasso.y0));
        c.setLineDash([]);
      }
    }

    function getroffen(px, py) {
      const m = masse(koerper.clientWidth, koerper.clientHeight);
      if (!m) return null;
      let best = null, abstand = 14;
      for (const info of ctx.aufbau.geraete) {
        if (!info.ort) continue;
        const [x, y] = m.zu(info.ort.x, info.ort.y);
        const d = Math.hypot(x - px, y - py);
        if (d < abstand) { abstand = d; best = info.id; }
      }
      return best;
    }

    leinwand.addEventListener("pointerdown", (ev) => {
      if (ev.button !== 0) return;
      const r = leinwand.getBoundingClientRect();
      const px = ev.clientX - r.left, py = ev.clientY - r.top;
      if (ev.altKey) {
        const m = masse(r.width, r.height);
        if (!m) return;
        const [x, y] = m.aus(px, py);
        if (!ctx.pult?.auswahl?.length) return meldung("Zuerst Köpfe wählen, dann mit ⌥ auf die Bühne tippen.");
        ctx.aktion("punkt", { x: Math.round(x * 100) / 100, y: Math.round(y * 100) / 100 }).catch(() => {});
        return;
      }
      const id = getroffen(px, py);
      if (id) {
        ctx.waehlen({ geraete: [id], art: ev.shiftKey || ev.metaKey ? "umschalten" : "setzen" }).catch(() => {});
        return;
      }
      lasso = { x0: px, y0: py, x1: px, y1: py, dazu: ev.shiftKey || ev.metaKey, id: ev.pointerId };
      leinwand.setPointerCapture(ev.pointerId);
    });
    leinwand.addEventListener("pointermove", (ev) => {
      if (!lasso || ev.pointerId !== lasso.id) return;
      const r = leinwand.getBoundingClientRect();
      lasso.x1 = ev.clientX - r.left; lasso.y1 = ev.clientY - r.top;
      zeichnen();
    });
    const los = (ev) => {
      if (!lasso || ev.pointerId !== lasso.id) return;
      const l = lasso;
      lasso = null;
      const m = masse(koerper.clientWidth, koerper.clientHeight);
      if (!m) return;
      const [xa, xb] = [Math.min(l.x0, l.x1), Math.max(l.x0, l.x1)], [ya, yb] = [Math.min(l.y0, l.y1), Math.max(l.y0, l.y1)];
      if (xb - xa < 4 && yb - ya < 4) {                          // nur getippt, ins Leere: Auswahl leer (ohne ⇧)
        if (!l.dazu) ctx.waehlen({ geraete: [], art: "setzen" }).catch(() => {});
        return zeichnen();
      }
      // In Lasso-Reihenfolge von links nach rechts (die Auswahl-Reihenfolge zählt für Phaser und Fächer)
      const drin = ctx.aufbau.geraete.filter((g) => {
        if (!g.ort) return false;
        const [x, y] = m.zu(g.ort.x, g.ort.y);
        return x >= xa && x <= xb && y >= ya && y <= yb;
      }).sort((a, b) => (l.x1 >= l.x0 ? a.ort.x - b.ort.x : b.ort.x - a.ort.x)).map((g) => g.id);
      const neu = l.dazu ? [...(ctx.pult?.auswahl ?? []), ...drin.filter((id) => !(ctx.pult?.auswahl ?? []).includes(id))] : drin;
      ctx.waehlen({ geraete: neu, art: "setzen" }).catch(() => {});
      zeichnen();
    };
    leinwand.addEventListener("pointerup", los);
    leinwand.addEventListener("pointercancel", los);

    let letzte = 0;
    zeichnen();
    return {
      aktualisieren: (art) => {
        if (art === "info") bereich = null;
        if (art === "live" && performance.now() - letzte < 60) return;      // reicht flüssig, schont den Rechner
        letzte = performance.now();
        zeichnen();
      },
      groesse: () => zeichnen(),
    };
  },
};
