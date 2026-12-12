// Alle Fenster-Arten des frei belegbaren Felds. Der Schlüssel steht in gespeicherten Views (lichtsteuerung/ansicht.py).
import { gruppenPool, geraetePool, presetPool, sequenzPool, phaserPool, allgemeinerPool } from "./pools.js";
import { sequenceSheet, fixtureSheet } from "./sheets.js";
import { executorFenster, speedFenster, matricksFenster, taktFenster, verlaufFenster, oopsFenster } from "./bedienen.js";
import { phaserEditor } from "./phaser_editor.js";
import { dreiDFenster, layoutFenster } from "./buehne.js";
import { chatFenster, ablaufFenster, x32Fenster } from "./mehr.js";
import { makroEditor } from "./makro.js";
import { timecodeFenster } from "./timecode.js";

export const KATEGORIEN = ["Pools", "Sheets", "Bedienen", "Bühne", "Mehr"];

export const ARTEN = {
  gruppen: gruppenPool,
  geraete: geraetePool,
  preset: presetPool,
  sequenzen: sequenzPool,
  phaser: phaserPool,
  pool: allgemeinerPool,
  makro_editor: makroEditor,
  timecode: timecodeFenster,
  sequence_sheet: sequenceSheet,
  fixture_sheet: fixtureSheet,
  executor: executorFenster,
  phaser_editor: phaserEditor,
  speed: speedFenster,
  matricks: matricksFenster,
  takt: taktFenster,
  verlauf: verlaufFenster,
  oops: oopsFenster,
  drei_d: dreiDFenster,
  layout: layoutFenster,
  chat: chatFenster,
  ablauf: ablaufFenster,
  x32: x32Fenster,
};
