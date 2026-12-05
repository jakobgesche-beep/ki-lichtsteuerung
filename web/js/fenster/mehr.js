// Weitere Fenster: Licht-Chat, Ablauf des Abends und X32 – dieselben Teile wie auf ihren eigenen Seiten.
import { lichtChat } from "../chat.js";
import { ablaufSeite } from "../ablauf.js";
import { x32Seite } from "../x32.js";

export const chatFenster = {
  kategorie: "Mehr", titel: () => "Licht-Chat", hilfe: "Beschreiben, was man sehen will – Vorschau, dann übernehmen",
  standard: { w: 6, h: 6 },
  baue(koerper, ctx) {
    const chat = lichtChat(koerper, { nachUebernehmen: () => { ctx.sequenzenLaden().catch(() => {}); ctx.melden("sheet"); } });
    if (ctx.live) chat.live(ctx.live);
    return {
      aktualisieren: (art) => { if (art === "live" && ctx.live) chat.live(ctx.live); },
      abbauen: () => chat.abbauen(),
    };
  },
};

function seitenFenster(seite) {
  return (koerper) => {
    const wurzel = document.createElement("div");
    wurzel.className = "fx-seite";
    koerper.append(wurzel);
    const aufraeumen = seite(wurzel);
    return { abbauen: () => aufraeumen?.() };
  };
}

export const ablaufFenster = {
  kategorie: "Mehr", titel: () => "Ablauf", hilfe: "Was jetzt dran ist, Weiter/Zurück, Nachrichten an die Plätze",
  standard: { w: 8, h: 8 }, baue: seitenFenster(ablaufSeite),
};

export const x32Fenster = {
  kategorie: "Mehr", titel: () => "X32", hilfe: "Mischpult mitlesen: Kanäle, Pegel, Rednerpult-Mikro",
  standard: { w: 8, h: 6 }, baue: seitenFenster(x32Seite),
};
