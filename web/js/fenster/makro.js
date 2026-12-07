// Fenster „Macro Editor“: die Zeilen eines Macros – Befehl, danach warten (Sekunden) oder auf Go warten.
// Welches Macro: Auswahl oben, oder im Macro Pool mit Edit antippen.
import { t, meldung } from "../api.js";

function leereZeile() {
  return { befehl: "", warten: null };
}

export const makroEditor = {
  kategorie: "Pools", titel: () => "Macro Editor", hilfe: "Zeilen eines Macros: Befehl, danach warten oder auf Go warten",
  standard: { w: 8, h: 4 },
  baue(koerper, ctx) {
    koerper.classList.add("fx-makro");
    let nr = ctx.makroNr ?? null;
    let entwurf = null;            // {name, zeilen} – solange etwas geändert und nicht gespeichert ist
    let geaendert = false;

    const pool = () => ctx.pools?.pools?.macro ?? [];
    const naechsteNr = () => Math.max(0, ...pool().map((m) => m.nr)) + 1;

    function laden() {
      const eintrag = pool().find((m) => m.nr === nr);
      entwurf = eintrag ? { name: eintrag.name, zeilen: eintrag.zeilen.map((z) => ({ warten: null, ...z })) }
        : { name: "", zeilen: [leereZeile()] };
      geaendert = false;
    }

    function zeigen() {
      if (!ctx.pools) return;
      if (nr === null && pool().length) nr = pool()[0].nr;
      if (nr === null) nr = 1;
      if (!geaendert) laden();
      const laeuft = ctx.pult?.makro?.nr === nr ? ctx.pult.makro : null;
      koerper.innerHTML = `<div class="makro-kopf">
          <select data-makro-wahl>${pool().map((m) => `<option value="${m.nr}" ${m.nr === nr ? "selected" : ""}>Macro ${m.nr} · ${t(m.name)}</option>`).join("")}
            ${pool().some((m) => m.nr === nr) ? "" : `<option value="${nr}" selected>Macro ${nr} (neu)</option>`}
            <option value="neu">+ Neues Macro</option></select>
          <input data-makro-name placeholder="Name" value="${t(entwurf.name)}">
          <button class="klein ${geaendert ? "haupt" : ""}" data-makro-speichern>Speichern</button>
          <button class="klein" data-makro-start>${laeuft?.wartet_go ? "Go ▸" : "▶ Abspielen"}</button>
        </div>
        <table class="makro-zeilen"><thead><tr><th>#</th><th>Befehl</th><th>danach</th><th></th></tr></thead><tbody>
        ${entwurf.zeilen.map((z, i) => `<tr class="${laeuft && laeuft.zeile - 1 === i ? "dran" : ""}">
          <td>${i + 1}</td>
          <td><input data-zeile="${i}" data-feld="befehl" value="${t(z.befehl)}" placeholder="zum Beispiel: Group 1 At 100"></td>
          <td class="makro-warten"><input type="number" min="0" max="600" step="0.5" data-zeile="${i}" data-feld="warten"
              value="${typeof z.warten === "number" ? z.warten : ""}" placeholder="0" ${z.warten === "go" ? "disabled" : ""}> s
            <label title="Hier hält das Macro an, bis es nochmal gedrückt wird"><input type="checkbox" data-zeile="${i}" data-feld="go"
              ${z.warten === "go" ? "checked" : ""}> Go</label></td>
          <td><button class="klein" data-zeile-weg="${i}" title="Zeile löschen">×</button></td></tr>`).join("")}
        </tbody></table>
        <button class="klein" data-zeile-dazu>+ Zeile</button>
        <p class="leise">Tipp: Im Macro Pool „● Aufnehmen“ – dann kommt jeder Befehl aus der Befehlszeile hier hinein.</p>`;
    }

    koerper.addEventListener("input", (e) => {
      const d = e.target.dataset;
      if (d.makroName !== undefined) { entwurf.name = e.target.value; geaendert = true; return; }
      if (d.zeile === undefined) return;
      const z = entwurf.zeilen[Number(d.zeile)];
      if (d.feld === "befehl") z.befehl = e.target.value;
      if (d.feld === "warten") z.warten = e.target.value === "" ? null : Number(e.target.value);
      geaendert = true;
      koerper.querySelector("[data-makro-speichern]")?.classList.add("haupt");
    });
    koerper.addEventListener("change", (e) => {
      const d = e.target.dataset;
      if (d.makroWahl !== undefined) {
        if (geaendert && !confirm("Änderungen am Macro verwerfen?")) { zeigen(); return; }
        nr = e.target.value === "neu" ? naechsteNr() : Number(e.target.value);
        geaendert = false;
        zeigen();
      } else if (d.feld === "go") {
        entwurf.zeilen[Number(d.zeile)].warten = e.target.checked ? "go" : null;
        geaendert = true;
        zeigen();
      }
    });
    koerper.addEventListener("click", async (e) => {
      const k = e.target.closest("button");
      if (!k) return;
      const d = k.dataset;
      if (d.zeileDazu !== undefined) { entwurf.zeilen.push(leereZeile()); geaendert = true; zeigen(); return; }
      if (d.zeileWeg !== undefined) {
        entwurf.zeilen.splice(Number(d.zeileWeg), 1);
        if (!entwurf.zeilen.length) entwurf.zeilen.push(leereZeile());
        geaendert = true; zeigen(); return;
      }
      if (d.makroSpeichern !== undefined) {
        const zeilen = entwurf.zeilen.filter((z) => z.befehl.trim())
          .map((z) => (z.warten === "go" || z.warten > 0 ? { befehl: z.befehl.trim(), warten: z.warten } : { befehl: z.befehl.trim() }));
        if (!zeilen.length) return meldung("Das Macro braucht mindestens eine Zeile mit Befehl.");
        try {
          await ctx.aktion("pool", { art: "macro", aktion: "speichern", nr, name: entwurf.name.trim() || undefined, inhalt: { zeilen } });
          geaendert = false;
          meldung(`Macro ${nr} gespeichert.`, "ok");
          zeigen();
        } catch { /* Meldung kam schon */ }
        return;
      }
      if (d.makroStart !== undefined) {
        if (geaendert) return meldung("Erst speichern, dann abspielen.");
        ctx.aktion("pool", { art: "macro", aktion: "abrufen", nr }).catch(() => {});
      }
    });

    zeigen();
    return {
      aktualisieren(art) {
        if (art === "makro") { if (ctx.makroNr !== nr) { nr = ctx.makroNr; geaendert = false; } zeigen(); return; }
        if (art === "pools") { zeigen(); return; }
        // Live: nur die laufende Zeile markieren (nicht neu zeichnen, solange jemand tippt)
        if (art === "live" && !koerper.contains(document.activeElement)) {
          const m = ctx.pult?.makro?.nr === nr ? ctx.pult.makro : null;
          koerper.querySelectorAll(".makro-zeilen tbody tr").forEach((tr, i) => tr.classList.toggle("dran", Boolean(m) && m.zeile - 1 === i));
        }
      },
    };
  },
};
