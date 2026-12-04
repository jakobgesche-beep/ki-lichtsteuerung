// Setup → X32: Das Programm liest am X32 übers Netzwerk mit (Namen, an/stumm, Fader, Pegel) und ändert dort nie etwas.
// Pro Kanal eine Aufgabe: Funk (der Funk-Platz sieht ihn live), Rednerpult (Hinweis „Rednerpult offen“ fürs Licht), Band.
import { api, senden, t, meldung } from "./api.js";

const STUFEN = 12;

function pegelBalken(db) {
  const an = db === null || db === undefined ? 0 : Math.max(0, Math.min(STUFEN, Math.round((db + 60) / 60 * STUFEN)));
  return Array.from({ length: STUFEN }, (_, i) => `<i class="${i < an ? "an" : ""}"></i>`).join("");
}

export function x32Seite(wurzel) {
  wurzel.innerHTML = `
    <div class="spalten">
      <div>
        <div class="kasten"><h2>X32 übers Netzwerk</h2>
          <p class="leise">X32 und MacBook hängen am selben Netzwerk (Netzwerkkabel hinten am X32 in „Remote/Ethernet“, zum Router der
            Technik-AG). Das Programm <b>liest nur mit</b> und ändert am Mischpult nie etwas. Der Ton kommt weiter über USB.</p>
          <form class="zeile" id="x-form"><label>IP-Adresse des X32 <input id="x-ip" placeholder="zum Beispiel 192.168.1.20" autocomplete="off"></label>
            <button class="haupt">Speichern</button></form>
          <p class="leise">Die IP steht am X32 unter Setup → Network. Oder:</p>
          <p class="zeile"><button id="x-suchen">X32 im Netz suchen</button> <span id="x-gefunden" class="leise"></span></p>
          <p id="x-status"></p>
          <p id="x-sperre" class="x32-sperre" hidden></p>
        </div>
        <div class="kasten"><h2>Wofür</h2>
          <ul class="leise">
            <li><b>Funk:</b> Der Platz „Funk + Ablauf“ sieht auf dem Handy, welches Funkmikro offen ist, ob Signal kommt
              und wer es laut Ablauf hat.</li>
            <li><b>Rednerpult:</b> Ist der Kanal offen (an und Fader über −30 dB), steht beim Licht oben „Rednerpult offen“.
              Es ist nur ein Hinweis – das Licht schaltet nichts von selbst.</li>
            <li><b>Band:</b> zum Mitlesen (Anzeige hier).</li>
          </ul>
        </div>
      </div>
      <div>
        <div class="kasten"><h2>Kanäle am X32</h2>
          <div class="tabelle-huelle"><table class="gt-tabelle x32-tabelle" id="x-kanaele"></table></div>
          <p class="leise">Pegel = vor dem Fader (kommt am Kanal etwas an). „offen“ = Kanal an und Fader mindestens −30 dB.</p>
        </div>
      </div>
    </div>`;
  const feld = (id) => wurzel.querySelector("#" + id);
  let ipGesetzt = false, gebaut = false, rollenNamen = {};

  function tabelleBauen(z) {
    rollenNamen = z.rollen_namen;
    feld("x-kanaele").innerHTML = `<tr><th>Kanal</th><th>Name am X32</th><th>Aufgabe</th><th>an</th><th>Fader</th><th>Pegel</th></tr>` +
      z.kanaele.map((k) => `<tr data-kanal="${k.nummer}"><td>${k.nummer}</td><td data-teil="name"></td>
        <td><select data-rolle="${k.nummer}"><option value="">–</option>${Object.entries(rollenNamen).map(([id, name]) =>
          `<option value="${id}">${t(name)}</option>`).join("")}</select></td>
        <td data-teil="an"></td><td data-teil="fader"></td><td><span class="x32-pegel" data-teil="pegel"></span></td></tr>`).join("");
    gebaut = true;
  }

  function zeigen(z) {
    if (!ipGesetzt) { feld("x-ip").value = z.ip; ipGesetzt = true; }
    const name = z.info?.name ? ` (${t(z.info.name)}, ${t(z.info.modell || "")}${z.info.firmware ? " " + t(z.info.firmware) : ""})` : "";
    feld("x-status").innerHTML = !z.ip ? "Noch keine IP-Adresse eingetragen."
      : z.verbunden ? `<span class="ipad-punkt an"></span> Verbunden mit ${t(z.ip)}${name}${z.pegel ? " · Pegel kommen" : ""}`
      : `<span class="ipad-punkt"></span> ${t(z.ip)} antwortet nicht. ${t(z.fehler || "Netzwerkkabel am X32, gleiches Netz, IP-Adresse prüfen.")}`;
    feld("x-sperre").hidden = !z.gesperrt;
    feld("x-sperre").textContent = z.sperre_text || "";
    if (!gebaut) tabelleBauen(z);
    for (const k of z.kanaele) {
      const zeile = feld("x-kanaele").querySelector(`[data-kanal="${k.nummer}"]`);
      if (!zeile) continue;
      const teil = (n) => zeile.querySelector(`[data-teil="${n}"]`);
      teil("name").textContent = z.verbunden ? k.name : "–";
      teil("an").textContent = !z.verbunden || k.an === null ? "" : k.an ? (k.offen ? "offen" : "an") : "stumm";
      teil("an").className = k.an === false ? "x32-stumm" : k.offen ? "x32-offen" : "";
      teil("fader").textContent = z.verbunden && k.db !== null ? `${k.db <= -89 ? "−∞" : k.db.toFixed(1).replace("-", "−")} dB` : "";
      teil("pegel").innerHTML = pegelBalken(z.verbunden ? k.pegel_db : null);
      const wahl = zeile.querySelector("select");
      if (document.activeElement !== wahl) wahl.value = k.rolle || "";
      zeile.classList.toggle("x32-hat-rolle", !!k.rolle);
    }
  }

  async function laden() { try { zeigen(await api("/x32")); } catch { /* Meldung kommt von api() */ } }

  feld("x-form").addEventListener("submit", async (ereignis) => {
    ereignis.preventDefault();
    try {
      zeigen(await senden("/x32", { ip: feld("x-ip").value.trim() }));
      meldung("X32-Adresse gespeichert.", "ok");
    } catch { /* Meldung kommt von senden() */ }
  });
  feld("x-kanaele").addEventListener("change", async (ereignis) => {
    const wahl = ereignis.target.closest("[data-rolle]");
    if (!wahl) return;
    const rollen = Object.fromEntries(Object.keys(rollenNamen).map((r) => [r, []]));
    feld("x-kanaele").querySelectorAll("[data-rolle]").forEach((s) => { if (s.value) rollen[s.value].push(Number(s.dataset.rolle)); });
    try { zeigen(await senden("/x32", { rollen })); } catch { laden(); }
    wahl.blur();
  });
  feld("x-suchen").onclick = async () => {
    feld("x-gefunden").textContent = "sucht …";
    try {
      const { gefunden, sperre_text } = await senden("/x32/suchen");
      feld("x-gefunden").innerHTML = gefunden.length
        ? gefunden.map((g) => `<button class="klein" data-ip="${t(g.ip)}">${t(g.name)} (${t(g.modell)}, ${t(g.ip)}) übernehmen</button>`).join(" ")
        : t(sperre_text || "Kein X32 gefunden. Netzwerkkabel prüfen oder die IP-Adresse von Hand eintragen (am X32: Setup → Network).");
    } catch { feld("x-gefunden").textContent = ""; }
  };
  feld("x-gefunden").addEventListener("click", async (ereignis) => {
    const knopf = ereignis.target.closest("[data-ip]");
    if (!knopf) return;
    feld("x-ip").value = knopf.dataset.ip;
    try { zeigen(await senden("/x32", { ip: knopf.dataset.ip })); meldung("X32-Adresse übernommen.", "ok"); } catch {}
  });

  laden();
  const uhr = setInterval(laden, 500);
  return () => clearInterval(uhr);
}
