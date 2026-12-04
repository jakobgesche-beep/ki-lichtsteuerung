// Setup → MIDI: echte Fader und Tasten (zum Beispiel Akai APC mini oder ein Keyboard wie das Akai LPK25)
// und der Takt vom Schlagzeug (MIDI-Clock). Jede Taste ist frei belegbar: Aufgabe und Art (Drücken, Halten, Umschalten).
import { api, senden, t } from "./api.js";

// "cc:*:48" -> "Regler 48", "note:1:5" -> "Taste 5 (Kanal 1)", bei Keyboards mit Notenname: "Taste 48 (C)"
const NOTEN = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "H"];
function reglerText(regler) {
  const [art, kanal, nummer] = regler.split(":");
  const name = art === "cc" ? "Regler" : "Taste";
  const note = art === "note" ? ` ${NOTEN[Number(nummer) % 12]}` : "";
  return `${name} ${nummer}${note}${kanal === "*" ? "" : ` (Kanal ${kanal})`}`;
}

const FARBE = { rot: "#ff3b30", orange: "#ff8000", gelb: "#ffd60a", gruen: "#34c759", cyan: "#32d2f5", blau: "#2f6bff",
                lila: "#8e5cf7", pink: "#ff2d92", weiss: "#ffffff", warmweiss: "#ffd9a0" };
const GRUPPE_KLASSE = { "Looks": "k-look", "Halten und Not": "k-halten", "Show": "k-show", "Gesang": "k-gesang",
                        "Moving Heads": "k-spot", "Farben": "k-farbe", "Fader": "k-fader", "Fader fest": "k-fader",
                        "Cue-Tasten": "k-cue", "Programmieren": "k-pult" };
const MODUS_KURZ = { halten: "halten", umschalten: "an/aus" };
const MODUS_HILFE = { druecken: "Einmal auslösen, wenn du drückst.",
                      halten: "Gilt nur, solange die Taste unten ist. Loslassen = wieder wie vorher.",
                      umschalten: "Erster Druck an, nächster Druck aus." };

// Kurze Beschriftung für das Tastenbild
function kurzName(aufgabe, name) {
  if (!aufgabe) return "";
  if (aufgabe.startsWith("look:") && aufgabe !== "look:aus") return name.replace(/^Look (\d): /, "$1\n");
  if (aufgabe.startsWith("gesang:szene:")) return "Szene\n" + aufgabe.slice(13);
  if (aufgabe === "gesang:alle_stumm") return "Gesang\nalle stumm";
  if (aufgabe.startsWith("gesang:")) return name.replace(/^Gesang /, "").replace(": ", "\n");
  if (aufgabe.startsWith("spot:") && aufgabe !== "spot:aus") return "Spot\n" + aufgabe.slice(5);
  if (/^farbe[12]:/.test(aufgabe)) return name.replace(": ", "\n");
  if (/^cue:\d+$/.test(aufgabe)) return "Cue\n" + aufgabe.slice(4);
  if (/^waehlen:\d+$/.test(aufgabe)) return "Fader " + aufgabe.slice(8) + "\nwählen";
  if (/^(go|zurueck|flash|aus|toggle|waehlen):#\d+$/.test(aufgabe)) return name.replace(" Fader ", "\nFader ").replace(" (fest, jede Seite)", " fest");
  if (/^(go|zurueck|flash|aus|toggle):\d+$/.test(aufgabe)) return name.replace(" Fader ", "\nFader ");
  return { "look:aus": "Look aus", "halten:flash": "Weiß", "halten:strobo": "Strobo", "halten:dunkel": "Dunkel",
           "tap": "Tap", "go:haupt": "Go+", "teil_zurueck": "◀ Teil", "teil_vor": "Teil ▶", "blackout": "Black­out",
           "override:warmweiss": "Warm­weiß", "override:strobo_aus": "Strobo sperren", "override:pause": "Auto­matik halt",
           "spot:aus": "Spot aus", "seite:+": "Seite ▶", "seite:-": "◀ Seite", "song:los": "Song\nlos",
           "song:vorschlag": "Song\nerkannt ▶", "song:stopp": "Song\nstopp", "zurueck:haupt": "Go−", "pause:haupt": "Pause",
           "aus:haupt": "Aus", "pult:store": "Store", "pult:update": "Update", "pult:clear": "Clear", "pult:oops": "Oops" }[aufgabe] ?? name;
}

// Das Tastenbild: weiße Tasten nebeneinander, schwarze darüber. Jede Taste zeigt, was sie tut; anklicken = belegen.
function tastenBild(tasten, gewaehlt) {
  const WEISS = new Set([0, 2, 4, 5, 7, 9, 11]);
  const anzahlWeiss = tasten.filter((k) => WEISS.has(k.nummer % 12)).length || 1;
  let weisseDavor = 0;
  const teile = tasten.map((k) => {
    const weiss = WEISS.has(k.nummer % 12);
    const klassen = [weiss ? "w" : "s", GRUPPE_KLASSE[k.gruppe] ?? "k-frei", k.regler === gewaehlt ? "gewaehlt" : "",
                     k.unten ? "unten" : ""].join(" ");
    const farbe = /^farbe[12]:/.test(k.aufgabe ?? "") ? FARBE[k.aufgabe.split(":")[1]] : null;
    const stil = [weiss ? "" : `left:calc(${weisseDavor / anzahlWeiss * 100}% - 3.3%)`,
                  farbe ? `box-shadow:inset 0 -7px 0 ${farbe}` : ""].filter(Boolean).join(";");
    if (weiss) weisseDavor += 1;
    const art = MODUS_KURZ[k.modus] ? `<small>${MODUS_KURZ[k.modus]}</small>` : "";
    return `<div class="${klassen}" data-regler="${t(k.regler)}" title="${t(reglerText(k.regler) + (k.name ? ": " + k.name : " – frei"))}"
      ${stil ? `style="${stil}"` : ""}><span>${t(kurzName(k.aufgabe, k.name ?? ""))}</span>${art}</div>`;
  });
  return `<div class="lpk25-rahmen"><div class="lpk25 tastenbild">${teile.join("")}</div></div>`;
}

export function midiSeite(wurzel) {
  wurzel.innerHTML = `
    <div class="spalten">
      <div>
        <div class="kasten"><h2>MIDI-Gerät</h2>
          <p class="leise">Ein MIDI-Controller am USB, zum Beispiel ein Akai APC mini (echte Fader und Tasten) oder ein
            kleines Keyboard wie das Akai LPK25. Im Dunkeln ist das sicherer als die Maus.</p>
          <label>Gerät <select id="midi-geraet"></select></label>
          <p id="midi-status" class="leise"></p>
          <p class="leise zeile">Zuletzt am Gerät: <b id="midi-zuletzt">–</b>
            <button class="klein" id="midi-zuletzt-belegen" hidden>Diese Taste belegen</button></p>
          <p id="midi-meldung" class="leise" hidden></p>
          <label>Rückmeldung ans Gerät (Lämpchen, Motorfader) <select id="midi-rueckmeldung"></select></label>
          <p class="leise" id="midi-ausgang">Leuchtet, was läuft: Fader an, Look an, Fader gewählt, Cue dran. Motorfader fahren beim
            Seitenwechsel mit. Für Keyboards (LPK25) aus lassen.</p>
        </div>
        <div class="kasten"><h2>Fertige Belegung</h2>
          <p class="leise">Für diese Geräte gibt es eine Belegung zum Anfangen. Sie ist ohne Gerät gebaut: einmal alles
            ausprobieren und was nicht passt neu belegen.</p>
          <p class="zeile"><select id="midi-vorlage"></select> <button id="midi-vorlage-laden">Laden</button>
            <button id="midi-alles-weg" class="gefahr">Alles löschen</button></p>
          <p class="zeile" id="midi-vorher-zeile" hidden><button id="midi-vorher">Belegung von vorher zurückholen</button>
            <span class="leise">Die Belegung vor dem letzten „Laden“ oder „Alles löschen“ ist gemerkt.</span></p>
          <p class="leise">APC mini: Fader 1–8 und rechts der Grand Master. Raster unten: Go+, darüber Flash, darüber Aus.
            Oben: Looks 1–8, darunter Look 9, Look aus, Weiß voll, Strobo, Dunkel, Blackout, Tap, Go+.</p>
          <p class="leise">Akai LPK25 (Mini-Keyboard): weiße Tasten = Looks und Show-Tasten, schwarze = halten (Weiß voll,
            Strobo, Dunkel). Passt die Belegung nicht (das Keyboard kann auf einer anderen Oktave stehen):
            <button class="klein" id="midi-tiefste">Tiefste Taste festlegen</button> und dann die Taste ganz links drücken.
            Eigene Belegungen wandern dabei mit. Am Keyboard <b>ARP aus</b> lassen und die Oktav-Tasten nicht benutzen
            (beide zusammen = zurück auf normal).</p>
          <p class="leise"><b>Behringer X-Touch Compact</b>: Fader 1–8 und der Haupt-Fader (Grand Master) mit Motor. Die Tasten
            mit „Lernen“ belegen – ihr Lämpchen leuchtet dann von selbst. Am Gerät den Standard-Modus (nicht MC) wählen.</p>
          <p class="leise"><b>Akai LPK25 als Pult</b> (wie am grandMA): schwarze Tasten = Fader 1–10 wählen, weiße Tasten =
            Cue 1–10 von diesem Fader (Taste 3 springt zum 3. Cue). Rechts: Pause, Go−, Go+, Tap, ganz rechts Blackout.
            Deine eigene Belegung bleibt, bis du eine Vorlage lädst – und lässt sich danach zurückholen.</p>
          <p id="midi-tiefste-status" class="ok-text" hidden></p>
        </div>
        <div class="kasten"><h2>Takt vom Schlagzeug (MIDI-Clock)</h2>
          <label class="schalter"><input type="checkbox" id="midi-clock"> MIDI-Clock benutzen</label>
          <p id="midi-clock-status" class="leise"></p>
          <p class="leise">Schickt die Band einen Click über MIDI (zum Beispiel aus dem Laptop am Schlagzeug), laufen alle
            Effekte genau in diesem Tempo und auf diesen Schlägen. Tap geht trotzdem immer vor.</p>
        </div>
      </div>
      <div>
        <div class="kasten" id="midi-tastatur-kasten">
          <h2>Tastatur</h2>
          <div id="midi-tastatur"></div>
          <p class="leise" id="midi-tastatur-hilfe">Taste anklicken (oder am Keyboard drücken und „Diese Taste belegen“),
            dann wählen, was sie tun soll. Die Taste, die du gerade drückst, leuchtet blau.</p>
          <p class="zeile"><button class="klein" id="midi-tastatur-an">Tastenbild zeigen (Keyboard)</button>
            <button class="klein" id="midi-tastatur-aus">Tastenbild aus</button></p>
        </div>
        <div class="kasten midi-editor" id="midi-editor" hidden>
          <h2 id="ed-titel">Taste belegen</h2>
          <label>Was soll sie tun? <select id="ed-aufgabe"></select></label>
          <p class="zeile" id="ed-fest" hidden><label class="schalter"><input type="checkbox" id="ed-fest-an"> Fester Fader, egal welche Seite:</label>
            <label>Fader <input type="number" id="ed-fest-nr" min="1" max="40" style="width:64px"></label></p>
          <div id="ed-modi" class="ed-modi"></div>
          <p id="ed-hilfe" class="leise"></p>
          <p class="zeile"><button class="klein" id="ed-leer">Leer machen</button>
            <button class="klein" id="ed-zu">Fertig</button></p>
        </div>
        <div class="kasten"><h2>Belegung</h2>
          <p class="leise">„Lernen“ drücken, dann am Gerät den Regler bewegen oder die Taste drücken. Ein echter Fader
            übernimmt erst, wenn er am Wert der Software vorbeikommt: So springt nach einem Seitenwechsel nichts.
            Auf eine belegte Taste klicken = Art ändern (Drücken, Halten, Umschalten).</p>
          <div class="tabelle-huelle"><table class="midi-tabelle" id="midi-tabelle"></table></div>
        </div>
      </div>
    </div>`;
  const feld = (id) => wurzel.querySelector("#" + id);
  let stand = "";
  let geraeteStand = "";
  let editorStand = "";
  let letzter = null;            // letzter Zustand vom Server
  let bearbeiten = null;         // Regler, der gerade belegt wird (z. B. "note:*:52")

  function zeigen(z) {
    letzter = z;
    const geraete = JSON.stringify([z.geraete, z.geraet]);
    if (geraete !== geraeteStand && !feld("midi-geraet").matches(":focus")) {
      geraeteStand = geraete;
      const namen = [...new Set([...(z.geraet ? [z.geraet] : []), ...z.geraete])];
      feld("midi-geraet").innerHTML = `<option value="">Kein MIDI-Gerät</option>` +
        namen.map((n) => `<option value="${t(n)}" ${n === z.geraet ? "selected" : ""}>${t(n)}</option>`).join("");
    }
    if (!feld("midi-rueckmeldung").options.length) {
      feld("midi-rueckmeldung").innerHTML = Object.entries(z.rueckmeldungen || {}).map(([k, v]) => `<option value="${k}">${t(v)}</option>`).join("");
    }
    if (!feld("midi-rueckmeldung").matches(":focus")) feld("midi-rueckmeldung").value = z.rueckmeldung;
    feld("midi-rueckmeldung").title = z.verbunden && z.rueckmeldung !== "aus"
      ? (z.ausgang ? "Ausgang zum Gerät ist offen ✓" : "Das Gerät hat keinen Ausgang mit demselben Namen – dann geht es nicht.") : "";
    feld("midi-vorher-zeile").hidden = !z.vorher;
    feld("midi-vorher").textContent = `Belegung von vorher zurückholen (${z.vorher} Tasten)`;
    if (!feld("midi-vorlage").options.length) {
      feld("midi-vorlage").innerHTML = z.vorlagen.map((v) => `<option value="${t(v.id)}">${t(v.name)}</option>`).join("");
    }
    const status = !z.verfuegbar ? "MIDI geht in diesem Programm nicht (Bibliothek fehlt)."
      : z.verbunden ? `Verbunden mit „${z.verbunden}“ ✓`
      : z.fehler ? z.fehler
      : z.geraete.length ? "Kein Gerät gewählt." : "Kein MIDI-Gerät gefunden. Gerät anstecken, es erscheint dann hier.";
    feld("midi-status").textContent = status;
    feld("midi-status").className = z.verbunden ? "ok-text" : "leise";
    feld("midi-zuletzt").textContent = z.zuletzt ? z.zuletzt.text : "–";
    feld("midi-zuletzt-belegen").hidden = !z.zuletzt;
    const meldung = z.meldung && z.meldung.vor_s < 10 ? z.meldung : null;
    feld("midi-meldung").hidden = !meldung;
    if (meldung) {
      feld("midi-meldung").textContent = meldung.text;
      feld("midi-meldung").className = meldung.ok ? "ok-text" : "meldung gelb";
    }
    const tiefsteLernt = z.lernen === "@tiefste";
    feld("midi-tiefste").textContent = tiefsteLernt ? "Abbrechen" : "Tiefste Taste festlegen";
    feld("midi-tiefste").classList.toggle("an", tiefsteLernt);
    feld("midi-tiefste-status").hidden = !tiefsteLernt;
    feld("midi-tiefste-status").textContent = "Jetzt am Keyboard die Taste ganz links drücken …";
    // Tastenbild
    const bild = z.tastatur ? `<p class="leise">ganz links = Taste ${z.tastatur.tiefste} (${NOTEN[z.tastatur.tiefste % 12]})</p>` +
      tastenBild(z.tastatur.tasten, bearbeiten) : `<p class="leise">Für ein Keyboard (zum Beispiel Akai LPK25): Tastenbild
      zeigen, dann jede Taste anklicken und frei belegen.</p>`;
    if (feld("midi-tastatur").dataset.stand !== bild) { feld("midi-tastatur").innerHTML = bild; feld("midi-tastatur").dataset.stand = bild; }
    feld("midi-tastatur-an").hidden = !!z.tastatur;
    feld("midi-tastatur-aus").hidden = !z.tastatur;
    feld("midi-tastatur-hilfe").hidden = !z.tastatur;
    if (!feld("midi-clock").matches(":focus")) feld("midi-clock").checked = z.clock.an;
    feld("midi-clock-status").textContent = !z.clock.an ? "Aus." : z.clock.bpm ? `Clock kommt an: ${z.clock.bpm} BPM ✓` : "Kein Clock da (dann gilt das gehörte Tempo).";
    editorZeigen(z);
    const neu = JSON.stringify([z.belegung, z.lernen, z.aufgaben.length]);
    if (neu === stand) return;
    stand = neu;
    const belegt = new Map();
    for (const b of z.belegung) belegt.set(b.aufgabe, [...(belegt.get(b.aufgabe) ?? []), b]);
    let gruppe = null;
    feld("midi-tabelle").innerHTML = `<tr><th>Aufgabe</th><th>am Gerät</th><th></th></tr>` + z.aufgaben.map((a) => {
      const kopf = a.gruppe !== gruppe ? `<tr class="gruppe"><th colspan="3">${t(a.gruppe)}</th></tr>` : "";
      gruppe = a.gruppe;
      const regler = belegt.get(a.schluessel) ?? [];
      const lernt = z.lernen === a.schluessel;
      const amGeraet = regler.map((b) => `<a href="#" data-bearbeiten="${t(b.regler)}">${t(reglerText(b.regler))}${MODUS_KURZ[b.modus] ? ` · ${MODUS_KURZ[b.modus]}` : ""}</a>`).join(", ");
      return kopf + `<tr class="${lernt ? "lernt" : ""}"><td>${t(a.name)}</td>
        <td>${lernt ? "<b>Jetzt am Gerät bewegen oder drücken …</b>" : amGeraet || `<span class="leise">–</span>`}</td>
        <td class="zeile" style="flex-wrap:nowrap"><button class="klein ${lernt ? "an" : ""}" data-lernen="${t(a.schluessel)}">${lernt ? "Abbrechen" : "Lernen"}</button>
          ${regler.length ? `<button class="klein" data-weg="${t(a.schluessel)}" title="Belegung löschen">×</button>` : ""}</td></tr>`;
    }).join("");
  }

  // --- Eine Taste belegen ------------------------------------------------------------------
  function eintragVon(z, regler) {
    return z.belegung.find((b) => b.regler === regler) ?? null;
  }

  function editorZeigen(z) {
    feld("midi-editor").hidden = !bearbeiten;
    if (!bearbeiten) { editorStand = ""; return; }
    const b = eintragVon(z, bearbeiten);
    const neu = JSON.stringify([bearbeiten, b, z.aufgaben.length]);
    if (neu === editorStand || feld("ed-aufgabe").matches(":focus")) return;
    editorStand = neu;
    feld("ed-titel").textContent = `${reglerText(bearbeiten)} belegen`;
    const istRegler = bearbeiten.startsWith("cc:");
    let gruppe = null;
    let optionen = `<option value="">– nichts –</option>`;
    for (const a of z.aufgaben) {
      if (a.gruppe !== gruppe) { optionen += `${gruppe ? "</optgroup>" : ""}<optgroup label="${t(a.gruppe)}">`; gruppe = a.gruppe; }
      optionen += `<option value="${t(a.schluessel)}" ${b && b.aufgabe === a.schluessel ? "selected" : ""}>${t(a.name)}</option>`;
    }
    if (b && !z.aufgaben.some((a) => a.schluessel === b.aufgabe)) {      // z. B. Gesang-Szene, wenn Gesang gerade nicht läuft
      optionen += `</optgroup><option value="${t(b.aufgabe)}" selected>${t(b.name)}</option>`;
    }
    feld("ed-aufgabe").innerHTML = optionen + (gruppe ? "</optgroup>" : "");
    const modi = b && !(istRegler && b.art === "regler") ? b.modi : [];      // Fader auf einem Regler folgt ihm einfach
    feld("ed-modi").innerHTML = modi.length > 1 ? `<span class="leise">Art:</span> ` + modi.map((m) =>
      `<label class="schalter"><input type="radio" name="ed-modus" value="${m}" ${b.modus === m ? "checked" : ""}> ${t(z.modi[m])}</label>`).join(" ") : "";
    const hinweise = [];
    if (b && istRegler && b.art === "regler") hinweise.push("Der Fader folgt dem Regler am Gerät (fängt erst, wenn er am Wert vorbeikommt).");
    else if (b && b.art === "regler") hinweise.push(b.modus === "halten" ? "100 %, solange die Taste unten ist – beim Loslassen zurück auf den Wert von vorher."
                                                                         : "Ein Druck 100 %, der nächste zurück auf den Wert von vorher.");
    else if (b) hinweise.push(MODUS_HILFE[b.modus]);
    if (b && b.aufgabe.startsWith("halten:")) hinweise.push("Weiß, Strobo und Dunkel gehen aus Sicherheit nach 20 s von selbst aus.");
    if (b && b.aufgabe.startsWith("gesang:")) hinweise.push("Schaltet im Gesang-Programm (es muss laufen). Was passiert ist, steht links unter „Zuletzt am Gerät“.");
    if (b && b.aufgabe.startsWith("spot:")) hinweise.push("Alle Moving Heads zeigen weiß auf diese Position (wie der Finger in der Draufsicht).");
    if (b && b.aufgabe.startsWith("look:") && b.modus !== "druecken") hinweise.push("Beim Ausschalten kommt der Look von vorher zurück.");
    // Fader-Aufgaben: wahlweise fest (immer derselbe Fader, egal welche Seite)
    const fader = b && /^(go|zurueck|flash|aus|toggle|waehlen|fader):#?\d+$/.exec(b.aufgabe);
    feld("ed-fest").hidden = !fader;
    if (fader) {
      const fest = b.aufgabe.includes("#");
      feld("ed-fest-an").checked = fest;
      feld("ed-fest-nr").value = b.aufgabe.split(":")[1].replace("#", "");
      feld("ed-fest-nr").disabled = !fest;
      hinweise.push(fest ? "Gilt immer für diesen Fader, auch wenn eine andere Seite offen ist."
        : "Gilt für den Fader an dieser Stelle der gerade offenen Seite.");
    }
    if (b && b.aufgabe.startsWith("cue:")) hinweise.push("Springt im gewählten Fader zu diesem Cue (Fader wählen: Kopf anklicken oder eine „Fader wählen“-Taste).");
    feld("ed-hilfe").textContent = hinweise.join(" ");
    feld("ed-leer").hidden = !b;
  }

  function festBelegen() {
    const b = letzter && eintragVon(letzter, bearbeiten);
    if (!b) return;
    const art = b.aufgabe.split(":")[0];
    const nr = Math.max(1, Math.min(40, Number(feld("ed-fest-nr").value) || 1));
    const aufgabe = feld("ed-fest-an").checked ? `${art}:#${nr}` : `${art}:${((nr - 1) % 10) + 1}`;
    editorStand = "";
    belegen(aufgabe, b.modus);
  }
  feld("ed-fest-an").onchange = festBelegen;
  feld("ed-fest-nr").onchange = festBelegen;

  // Welcher Regler wird belegt? Gibt es die Taste schon (fester Kanal oder alle Kanäle), genau den – sonst „alle Kanäle“.
  function reglerZumBelegen(z, regler) {
    if (z.belegung.some((b) => b.regler === regler)) return regler;
    const [art, , nummer] = regler.split(":");
    return `${art}:*:${nummer}`;
  }

  async function belegen(aufgabe, modus) {
    try { zeigen(await senden("/midi/belegen", { regler: bearbeiten, aufgabe: aufgabe || null, modus: modus || null })); }
    catch { editorStand = ""; if (letzter) editorZeigen(letzter); /* Meldung kommt von senden() */ }
  }

  feld("ed-aufgabe").onchange = () => belegen(feld("ed-aufgabe").value, null);
  feld("ed-modi").addEventListener("change", (e) => {
    if (e.target.name === "ed-modus") belegen(feld("ed-aufgabe").value, e.target.value);
  });
  feld("ed-leer").onclick = () => belegen(null, null);
  feld("ed-zu").onclick = () => { bearbeiten = null; if (letzter) zeigen(letzter); };
  feld("midi-tastatur").addEventListener("click", (e) => {
    const taste = e.target.closest("[data-regler]");
    if (!taste || !letzter) return;
    bearbeiten = taste.dataset.regler;
    zeigen(letzter);
    feld("midi-editor").scrollIntoView({ block: "nearest", behavior: "smooth" });
  });
  feld("midi-zuletzt-belegen").onclick = () => {
    if (!letzter?.zuletzt) return;
    bearbeiten = reglerZumBelegen(letzter, letzter.zuletzt.regler);
    zeigen(letzter);
    feld("midi-editor").scrollIntoView({ block: "nearest", behavior: "smooth" });
  };
  feld("midi-tastatur-an").onclick = async () => zeigen(await senden("/midi/tastatur", { tiefste: 48 }));
  feld("midi-tastatur-aus").onclick = async () => { bearbeiten = null; zeigen(await senden("/midi/tastatur", { tiefste: null })); };

  async function laden() {
    try { zeigen(await api("/midi")); } catch { /* Meldung kommt von api() */ }
  }

  feld("midi-geraet").onchange = async () => zeigen(await senden("/midi/geraet", { name: feld("midi-geraet").value }));
  feld("midi-vorlage-laden").onclick = async () => {
    if (!confirm("Die fertige Belegung ersetzt die jetzige. Weiter?")) return;
    zeigen(await senden("/midi/vorlage", { id: feld("midi-vorlage").value }));
  };
  feld("midi-vorher").onclick = async () => zeigen(await senden("/midi/vorher"));
  feld("midi-rueckmeldung").onchange = async () => zeigen(await senden("/midi/rueckmeldung", { art: feld("midi-rueckmeldung").value }));
  feld("midi-alles-weg").onclick = async () => {
    if (confirm("Die ganze MIDI-Belegung löschen?")) zeigen(await senden("/midi/loeschen", { alles: true }));
  };
  feld("midi-tiefste").onclick = async () =>
    zeigen(await senden("/midi/lernen", { aufgabe: feld("midi-tiefste").classList.contains("an") ? null : "@tiefste" }));
  feld("midi-clock").onchange = async () => zeigen(await senden("/midi/clock", { an: feld("midi-clock").checked }));
  feld("midi-tabelle").addEventListener("click", async (ereignis) => {
    const verweis = ereignis.target.closest("a[data-bearbeiten]");
    if (verweis) {
      ereignis.preventDefault();
      bearbeiten = verweis.dataset.bearbeiten;
      if (letzter) zeigen(letzter);
      feld("midi-editor").scrollIntoView({ block: "nearest", behavior: "smooth" });
      return;
    }
    const knopf = ereignis.target.closest("button");
    if (!knopf) return;
    if (knopf.dataset.lernen) {
      const abbrechen = knopf.classList.contains("an");
      zeigen(await senden("/midi/lernen", { aufgabe: abbrechen ? null : knopf.dataset.lernen }));
    }
    if (knopf.dataset.weg) zeigen(await senden("/midi/loeschen", { aufgabe: knopf.dataset.weg }));
  });

  laden();
  const uhr = setInterval(laden, 500);
  return () => {
    clearInterval(uhr);
    senden("/midi/lernen", { aufgabe: null }).catch(() => {});
  };
}
