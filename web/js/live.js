// View "Live" zum Fahren der Show: 3D-Bühne, Cue-Liste des gewählten Faders mit großem GO (Go−, Pause, GO+),
// Ton und Profil, unten die Fader-Leiste (Seiten mit Namen, Fortschritt der Überblendung, Grand).
import { api, senden, t, BASIS } from "./api.js";
import { Buehne3D } from "./buehne3d.js";
import { abonnieren } from "./verbindung.js";
import { executorLeiste } from "./executoren.js";
import { nachrichtenKasten } from "./nachrichten.js";

export function liveSeite(wurzel) {
  wurzel.innerHTML = `
    <div class="live fahren">
      <section class="fenster fahren-buehne"><header>Bühne <span class="leise" id="engine"></span></header>
        <div class="drei-d" id="drei"></div></section>
      <section class="fenster fahren-cues"><header><span id="cue-titel">Cue-Liste</span><span class="leise">Klick = Goto</span></header>
        <div class="inhalt tabelle-huelle"><table class="cueliste" id="cues"></table></div>
        <div class="go-block">
          <div class="takt-leiste" id="takt" title="Takt der Musik. Der große Punkt ist die Eins: Darauf wartet „Go auf die Eins“.">
            <span class="takt-punkte"><i></i><i></i><i></i><i></i></span>
            <span class="takt-bpm" id="takt-bpm">–</span>
            <span class="takt-hinweis" id="takt-hinweis" hidden></span>
            <label class="schalter klein takt-eins" title="Für alle Fader: GO etwas zu früh gedrückt → der Cue startet genau auf der nächsten Eins (höchstens einen Takt später). Zweites GO = sofort. Bei Ansage, Applaus oder Stille wartet nichts.">
              <input type="checkbox" id="go-eins-alle"> ♩ Go auf die Eins</label>
          </div>
          <div class="go-info" id="go-info"></div>
          <div class="go-tasten">
            <button id="go-zurueck" title="Go− (Pfeil links)">Go−</button>
            <button id="go-pause" title="Überblendung anhalten / weiter">Pause</button>
            <button id="go-vor" class="go-gross" title="Leertaste oder Pfeil rechts">GO+</button>
          </div>
        </div></section>
      <div class="fahren-rechts">
        <section class="fenster" id="ablauf-kasten" hidden><header>Ablauf <span class="leise" id="ablauf-nr"></span></header>
          <div class="inhalt" id="ablauf-inhalt"></div></section>
        <section class="fenster"><header>Nachricht an die Plätze</header><div class="inhalt" id="nachrichten"></div></section>
        <section class="fenster"><header>Ton <span id="beat" class="beat"></span></header>
          <div class="inhalt">
            <label>Quelle <select id="quelle"></select></label>
            <p class="zeile"><button id="neu-suchen" title="Zum Beispiel X-USB erst nach dem Start angesteckt">Geräte neu suchen</button>
              <span class="leise" id="neu-suchen-text"></span></p>
            <div class="meldung gelb" id="ton-wunsch" hidden></div>
            <p class="zeile"><button id="kanaele-oeffnen">Kanäle vom X32 …</button>
              <span class="leise" id="kanaele-text"></span></p>
            <input id="datei" type="file" accept="audio/*" hidden>
            <div class="leise" id="ton"></div>
            <div class="pegel"><span>Bass</span><i id="m-bass"></i></div>
            <div class="pegel"><span>Energie</span><i id="m-energie"></i></div>
          </div></section>
        <section class="fenster"><header>Profil
          <label class="schalter"><input type="checkbox" id="automatik"> Musik-Automatik</label></header>
          <div class="inhalt">
            <select id="profil" style="width:100%"></select>
            <div id="ton-hinweis"></div>
            <p class="leise" id="version" style="margin:8px 0 0"></p>
          </div></section>
        <div id="meldungen"></div>
      </div>
    </div>
    <section class="fenster live-fader"><header>Fader <span class="leise">Kopf anklicken = für GO wählen · Rechtsklick = Einstellungen · Doppelklick auf Seite = benennen</span></header>
      <div class="inhalt"><div id="executoren"></div></div></section>`;
  const feld = (id) => wurzel.querySelector("#" + id);
  const leiste = executorLeiste(feld("executoren"));
  const nachrichten = nachrichtenKasten(feld("nachrichten"));
  let buehne = null;
  let beendet = false;
  let letzterBeat = 0;
  let cueStand = "";

  async function quellenLaden() {
    const { eingaenge, dateien } = await api("/audio");
    feld("quelle").innerHTML = `
      <option value="aus">Aus</option>
      <option value="test">Testsignal (120 BPM)</option>
      <option value="test_drop">Testsong mit Aufbau und Drop</option>
      ${eingaenge.map((e) => `<option value="eingang:${e.nummer}" data-name="${t(e.name).replace(/"/g, "&quot;")}">Eingang: ${t(e.name)}</option>`).join("")}
      ${dateien.map((d) => `<option value="datei:${t(d)}">Datei: ${t(d)}</option>`).join("")}
      <option value="neu">Audiodatei wählen …</option>`;
  }

  async function quelleWaehlen() {
    const [art, wert] = feld("quelle").value.split(/:(.*)/s);
    if (art === "neu") return feld("datei").click();
    const auftrag = { art };
    if (art === "datei") auftrag.name = wert;
    // Mit Namen: Die Nummern können sich ändern, wenn die Geräteliste neu eingelesen wird
    if (art === "eingang") { auftrag.geraet = Number(wert); auftrag.name = feld("quelle").selectedOptions[0]?.dataset.name || undefined; }
    try { await senden("/audio/quelle", auftrag); } catch { feld("quelle").value = "aus"; }
  }

  async function dateiHochladen() {
    const datei = feld("datei").files[0];
    if (!datei) return;
    await fetch(BASIS + "/api/audio/hochladen?name=" + encodeURIComponent(datei.name), { method: "POST", body: datei });
    await quellenLaden();
    feld("quelle").value = "datei:" + datei.name;
    quelleWaehlen();
  }

  let cueDaten = null;            // die Sequenz des gewählten Faders (Zeiten, Auslöser), nur bei Änderung neu geholt
  let cueHolt = "";

  function ausloeserText(cues, i) {
    const c = cues[i];
    if (c.ausloeser === "folgen" || c.ausloeser === "zeit") return `${c.ausloeser === "folgen" ? "Folgen" : "Zeit"} ${c.warten_s ?? 0} s`;
    const davor = cues[(i - 1 + cues.length) % cues.length];
    if (!c.ausloeser && cues.length > 1 && davor?.folgen_s != null) return `Folgen ${davor.folgen_s} s`;
    return c.eins ? "Go ♩" : "Go";
  }

  function cuesZeigen(pult) {
    const executor = pult.haupt_info;
    const cues = pult.haupt_cues;
    const stand = JSON.stringify([executor.nummer, executor.sequenz, cues, pult.haupt_nrs, executor.index, executor.wartet_nr, cueDaten?.name]);
    goZeigen(executor);
    if (stand === cueStand) return;
    cueStand = stand;
    const platz = executor.song ? "Song" : `Fader ${executor.nummer}`;
    feld("cue-titel").textContent = executor.sequenz ? `${platz}: ${executor.sequenz}` : `${platz}: frei`;
    const daten = cueDaten?.name === executor.sequenz && cueDaten.cues.length === cues.length ? cueDaten.cues : null;
    const holen = JSON.stringify([executor.sequenz, cues, pult.haupt_nrs]);
    if (executor.sequenz && !daten && cueHolt !== holen) {
      cueHolt = holen;
      api("/sequenzen/" + encodeURIComponent(executor.sequenz)).then((d) => { cueDaten = d; cueStand = ""; }).catch(() => {});
    }
    feld("cues").innerHTML = cues.map((name, i) => `
      <tr data-goto="${i}" class="${i === executor.index ? "aktiv" : ""} ${i === executor.index + 1 ? "naechster" : ""} ${executor.wartet && executor.wartet_nr === pult.haupt_nrs?.[i] ? "wartet" : ""}">
        <td style="width:34px">${pult.haupt_nrs?.[i] ?? i + 1}</td><td>${t(name)}</td>
        <td class="leise cue-zeit">${daten ? `${daten[i].zeit_s ?? 0} s${daten[i].verzoegerung_s ? ` +${daten[i].verzoegerung_s}` : ""}` : ""}</td>
        <td class="leise cue-ausloeser">${daten ? ausloeserText(daten, i) : ""}</td></tr>`).join("")
      || `<tr><td class="leise">Fader-Kopf anklicken (unten) – oder im Pult eine Sequenz bauen und mit Store auf einen Fader legen.</td></tr>`;
    feld("cues").dataset.executor = executor.nummer;
    // Den laufenden Cue sichtbar halten (nur in der Liste scrollen, nie die ganze Seite)
    const zeile = feld("cues").querySelector("tr.aktiv"), huelle = feld("cues").parentElement;
    if (zeile && (zeile.offsetTop < huelle.scrollTop || zeile.offsetTop + zeile.offsetHeight > huelle.scrollTop + huelle.clientHeight)) {
      huelle.scrollTop = Math.max(0, zeile.offsetTop - huelle.clientHeight / 3);
    }
  }

  // Großer GO-Block: was jetzt läuft und was als Nächstes kommt
  let goStand = "";
  function goZeigen(e) {
    const sig = JSON.stringify([e.nummer, e.art, e.index, e.cue, e.cue_nr, e.naechster, e.naechster_nr, e.wartet, e.wartet_nr, e.pausiert, e.anzahl]);
    if (sig === goStand) return;
    goStand = sig;
    const seq = e.art === "sequenz";
    feld("go-info").innerHTML = !seq ? `<span class="leise">Kein Fader mit Cues gewählt.</span>`
      : `<div><span class="leise">Jetzt</span> <b>${e.index >= 0 ? `${t(e.cue_nr ?? "")} ${t(e.cue ?? "")}` : "aus"}</b>${e.pausiert ? ' <span class="go-pause-text">⏸ Pause</span>' : ""}</div>
         <div class="${e.wartet ? "go-wartet" : ""}"><span class="leise">${e.wartet ? "wartet auf die Eins" : "Als nächstes"}</span> <b>${t(e.wartet ? e.wartet_nr : e.naechster_nr ?? "")} ${t(e.wartet ? "" : e.naechster ?? "")}</b></div>`;
    for (const id of ["go-zurueck", "go-pause", "go-vor"]) feld(id).disabled = !seq;
    feld("go-pause").classList.toggle("an", Boolean(e.pausiert));
  }

  // Takt-Punkte, Tempo und Musik-Hinweis: Die Musik-Erkennung hilft, statt selbst zu fahren
  function taktZeigen(takt) {
    if (!takt) return;
    feld("takt").classList.toggle("ohne-musik", !takt.musik);
    feld("takt").querySelectorAll(".takt-punkte i").forEach((punkt, n) => punkt.classList.toggle("an", takt.schlag === n + 1));
    const bpm = `${Math.round(takt.bpm)} BPM`;
    if (feld("takt-bpm").textContent !== bpm) feld("takt-bpm").textContent = bpm;
    const h = takt.hinweis, hinweis = feld("takt-hinweis");
    if (hinweis.textContent !== (h?.text ?? "")) {
      hinweis.textContent = h?.text ?? "";
      hinweis.hidden = !h;
      hinweis.className = `takt-hinweis ${h?.farbe ?? ""}`;
    }
  }

  // Show-Ablauf: Jetzt mit der Notiz fürs Licht, Als nächstes (Weiter drückt Platz 5 oder der Reiter Ablauf)
  let ablaufStand = "";
  function ablaufZeigen(a) {
    const sig = JSON.stringify(a ?? null);
    if (!a || sig === ablaufStand) return;
    ablaufStand = sig;
    feld("ablauf-kasten").hidden = !a.anzahl;
    feld("ablauf-nr").textContent = a.aktuell < 0 ? "noch nicht angefangen" : `${a.aktuell + 1}/${a.anzahl}`;
    const j = a.jetzt, n = a.naechster;
    feld("ablauf-inhalt").innerHTML = `
      ${j ? `<div class="ablauf-gross"><b>${t(j.titel)}</b>${j.seite ? ` <span class="leise">Seite ${j.seite}</span>` : ""}</div>
        ${j.notizen?.licht ? `<div class="ablauf-notiz"><span>Licht</span> ${t(j.notizen.licht)}</div>` : ""}` : ""}
      <div class="ablauf-notiz"><span>danach</span> ${t(n?.titel ?? "Ende")}${n?.notizen?.licht ? ` – ${t(n.notizen.licht)}` : ""}</div>`;
  }

  function zeigen(live) {
    if (!live) return;
    taktZeigen(live.takt);
    ablaufZeigen(live.ablauf);
    nachrichten.zeigen(live.nachrichten, live.plaetze);
    const eins = feld("go-eins-alle"), allesEins = Boolean(live.pult.einstellungen?.go_auf_eins);
    if (eins.checked !== allesEins && document.activeElement !== eins) eins.checked = allesEins;
    buehne?.setzeWerte(live.geraete);
    leiste.zeigen(live.pult);
    cuesZeigen(live.pult);
    feld("engine").textContent = live.automatik ? live.engine : "Automatik aus";
    if (!feld("automatik").matches(":focus")) feld("automatik").checked = live.automatik;
    if (feld("profil").value !== live.profil && !feld("profil").matches(":focus")) feld("profil").value = live.profil;
    const hinweis = live.audio.werte && !live.reagiert
      ? `<div class="meldung gelb" style="margin:8px 0 0">Dieses Profil reagiert nicht auf Musik.</div>` : "";
    if (feld("ton-hinweis").innerHTML !== hinweis) feld("ton-hinweis").innerHTML = hinweis;
    if (!feld("version").firstChild) {
      feld("version").innerHTML = `Version ${t(live.version)} · <button data-update-suchen class="klein">Nach Update suchen</button> <span></span>`;
    }
    const updateText = live.update.zustand === "sucht" ? "sucht …" : live.update.zustand === "laedt" ? `lädt ${live.update.neu} …` : live.update.text;
    const span = feld("version").querySelector("span");
    if (span.textContent !== updateText) span.textContent = updateText;
    const ton = live.audio;
    const werte = ton.werte;
    if (!feld("quelle").matches(":focus")) {
      // Die Auswahl zeigt, was wirklich läuft (auch nach einem Neustart, wenn der Eingang von selbst aufging)
      const laeuft = ton.quelle?.startsWith("Eingang: ")
        ? [...feld("quelle").options].find((o) => o.dataset.name === ton.quelle.slice(9))?.value
        : ton.quelle === "Testsignal" ? "test" : ton.quelle === "aus" ? "aus" : null;
      if (laeuft && feld("quelle").value !== laeuft) feld("quelle").value = laeuft;
    }
    feld("ton").textContent = ton.fehler ?? (werte ? `${Math.round(werte.tempo_bpm)} BPM · ${ton.quelle}` : "Kein Ton");
    // Wunsch-Gerät fehlt (zum Beispiel X-USB): sagen, dass es gesucht wird – und ob gerade eine Notlösung läuft
    const wunschText = !ton.wartet_auf ? ""
      : ton.notloesung ? `Notlösung läuft (${ton.quelle}). „${ton.wartet_auf}“ wird alle 3 s gesucht und kommt von selbst zurück.`
      : `„${ton.wartet_auf}“ fehlt – anstecken, es geht von selbst auf (sucht alle 3 s).`;
    if (feld("ton-wunsch").dataset.text !== wunschText) {
      feld("ton-wunsch").dataset.text = wunschText;
      feld("ton-wunsch").hidden = !wunschText;
      feld("ton-wunsch").innerHTML = wunschText ? `${t(wunschText)}${ton.notloesung ? ' <button id="wunsch-aufgeben">Nicht mehr warten</button>' : ""}` : "";
      const knopf = feld("ton-wunsch").querySelector("#wunsch-aufgeben");
      if (knopf) knopf.onclick = async () => {
        if (confirm(`Nicht mehr auf „${ton.wartet_auf}“ warten? Dann bleibt „${ton.quelle}“ der gemerkte Eingang.`)) await senden("/audio/wunsch_aufgeben");
      };
    }
    feld("m-bass").style.width = `${(werte?.bass ?? 0) * 100}%`;
    feld("m-energie").style.width = `${(werte?.energie ?? 0) * 100}%`;
    if (ton.beats !== letzterBeat) {
      letzterBeat = ton.beats;
      feld("beat").animate([{ opacity: 1 }, { opacity: 0.15 }], 180);
    }
    const meldungen = live.meldungen.map((m) => `<div class="meldung gelb">${t(m)}</div>`).join("");
    if (feld("meldungen").dataset.inhalt !== meldungen) {
      feld("meldungen").innerHTML = meldungen;
      feld("meldungen").dataset.inhalt = meldungen;
    }
  }

  feld("go-eins-alle").onchange = (ereignis) => senden("/pult/einstellungen", { go_auf_eins: ereignis.target.checked }).catch(() => {});
  feld("go-vor").onclick = () => senden("/go/plus").catch(() => {});
  feld("go-zurueck").onclick = () => senden("/go/minus").catch(() => {});
  feld("go-pause").onclick = () => senden(`/executor/${feld("cues").dataset.executor}/taste`, { taste: "pause" }).catch(() => {});
  wurzel.addEventListener("click", (ereignis) => {
    if (ereignis.target.matches("[data-update-suchen]")) senden("/update/suchen");
    const zeile = ereignis.target.closest("[data-goto]");
    if (zeile) senden(`/executor/${feld("cues").dataset.executor}/goto`, { index: Number(zeile.dataset.goto) });
  });
  feld("automatik").onchange = () => senden("/automatik", { an: feld("automatik").checked });
  feld("quelle").onchange = quelleWaehlen;
  feld("neu-suchen").onclick = async () => {
    feld("neu-suchen").disabled = true;
    feld("neu-suchen-text").textContent = "sucht …";
    try {
      const antwort = await senden("/audio/neu_suchen");
      await quellenLaden();
      feld("neu-suchen-text").textContent = `${antwort.eingaenge.length} Eingänge gefunden`;
    } catch { feld("neu-suchen-text").textContent = ""; }
    feld("neu-suchen").disabled = false;
  };
  feld("kanaele-oeffnen").onclick = kanalFinder;

  // Kanal-Finder: Pegel aller USB-Kanäle vom X32, jedem Kanal eine Rolle geben (Summe, Bassdrum, Snare, Gesang …)
  async function kanalFinder() {
    const wahl = feld("quelle").value;
    if (!wahl.startsWith("eingang:")) return alert("Zuerst oben als Quelle den Eingang vom X32 wählen (X-USB).");
    let stand;
    try { stand = await api("/audio/pegel"); } catch { return; }
    const zuRolle = {};
    for (const k of stand.summe || []) zuRolle[k] = "summe";
    for (const [rolle, kanaele] of Object.entries(stand.rollen || {})) for (const k of kanaele) zuRolle[k] = rolle;
    const dialog = document.createElement("dialog");
    dialog.className = "kanalfinder";
    const rollen = Object.entries(stand.rollen_namen || {});
    dialog.innerHTML = `<form method="dialog">
      <h2>Kanäle vom X32: ${t(stand.geraet || "")}</h2>
      <p class="leise">Jeder Kanal zeigt seinen Pegel. Lass die Band (oder jemand am Mikro) kurz spielen und sag dann,
        welcher Kanal was ist. <b>Summe</b> = was die Musik-Erkennung hört (am besten Main L/R).
        Bassdrum, Snare und Rednerpult/Gesang machen Rede und Schlagzeug-Solo sicher.</p>
      <p class="leise">Am X32: Routing → Card Out. Standard ist meist Kanal 1–16 = die Mikros (Local In).
        Für die Summe z. B. Routing → Out 15/16 = Main L/R und Card Out 9–16 = „Out 9–16“, dann ist die Summe auf 15 und 16.
        Am Pult nachsehen – der Pegel hier zeigt, ob es stimmt.</p>
      <div class="kanal-liste">${(stand.kanaele || []).map((db, i) => `
        <div class="kanal-zeile"><b>${i + 1}</b><span class="kanal-pegel"><i data-kanal="${i}"></i></span>
          <span class="leise" data-db="${i}">${db} dB</span>
          <select data-rolle="${i + 1}"><option value="">–</option>${rollen.map(([id, name]) =>
            `<option value="${id}" ${zuRolle[i + 1] === id ? "selected" : ""}>${t(name)}</option>`).join("")}</select></div>`).join("")}</div>
      <label>Vorlauf (Licht kommt so viel früher als der gehörte Beat, ms; leer = automatisch, jetzt ${stand.vorlauf_jetzt_ms} ms)
        <input id="vorlauf" type="number" min="0" max="300" step="10" value="${stand.vorlauf_ms ?? ""}" placeholder="automatisch"></label>
      <p class="zeile ende"><button value="abbrechen">Abbrechen</button><button value="ok" class="haupt" id="kanaele-ok">Übernehmen</button></p>
    </form>`;
    document.body.append(dialog);
    dialog.showModal();
    const uhr = setInterval(async () => {
      try {
        const neu = await api("/audio/pegel");
        neu.kanaele.forEach((db, i) => {
          const balken = dialog.querySelector(`[data-kanal="${i}"]`);
          if (balken) balken.style.width = `${Math.max(0, Math.min(100, (db + 70) / 70 * 100))}%`;
          const zahl = dialog.querySelector(`[data-db="${i}"]`);
          if (zahl) zahl.textContent = `${db} dB`;
        });
      } catch {}
    }, 150);
    dialog.addEventListener("close", async () => {
      clearInterval(uhr);
      if (dialog.returnValue === "ok") {
        const summe = [], rollen = {};
        dialog.querySelectorAll("[data-rolle]").forEach((auswahl) => {
          const kanal = Number(auswahl.dataset.rolle), rolle = auswahl.value;
          if (!rolle) return;
          if (rolle === "summe") summe.push(kanal); else (rollen[rolle] ||= []).push(kanal);
        });
        const vorlauf = dialog.querySelector("#vorlauf").value;
        try {
          await senden("/audio/vorlauf", { ms: vorlauf === "" ? null : Number(vorlauf) });
          await senden("/audio/quelle", { art: "eingang", geraet: Number(wahl.split(":")[1]), name: feld("quelle").selectedOptions[0]?.dataset.name || undefined,
            kanaele: summe.length ? summe : [1], rollen });
          feld("kanaele-text").textContent = `Summe: ${summe.join("+") || "1"}${Object.keys(rollen).length ? " · " + Object.entries(rollen).map(([r, k]) => `${stand.rollen_namen[r]} ${k.join("+")}`).join(", ") : ""}`;
        } catch {}
      }
      dialog.remove();
    });
  }
  feld("datei").onchange = dateiHochladen;
  feld("profil").onchange = () => senden(`/profile/${encodeURIComponent(feld("profil").value)}/laden`);
  api("/profile").then(({ namen, aktiv }) => {
    feld("profil").innerHTML = [...new Set([aktiv, ...namen])].map((n) => `<option>${t(n)}</option>`).join("");
    feld("profil").value = aktiv;
  });
  quellenLaden();
  api("/buehne").then((aufbau) => { if (!beendet) buehne = new Buehne3D(feld("drei"), aufbau); });

  const abmelden = abonnieren(zeigen);
  return () => { beendet = true; abmelden(); buehne?.beenden(); };
}
