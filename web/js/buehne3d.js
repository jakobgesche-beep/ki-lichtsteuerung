// Die 3D-Bühne. Zeigt, was der Simulator aus den DMX-Werten gelesen hat – in einer Halle mit Wänden, Decke,
// Bühne, Traverse und Publikum. Strahlen mit eigenem Licht-Shader (hell an der Lampe, weicher Rand, Dunst),
// Treffer auf allen Flächen (Boden, Bühne, Wände, Decke, Köpfe im Publikum) mit Gobo, Prisma, Zoom, Iris und
// Frost. Moving Heads drehen Bügel und Kopf mit, die Linse leuchtet in der Lichtfarbe, Glanz (Bloom) darüber.
//
// Bühnen-Koordinaten: x rechts, y nach hinten, z oben. In three.js ist y oben, deshalb rechnet punkt() um.
// Winkel rechnet hier niemand: Die Richtung kommt fertig vom Server (eine einzige Rechnung für alles).
import * as THREE from "three";
import { OrbitControls } from "../vendor/OrbitControls.js";
import { EffectComposer } from "../vendor/postprocessing/EffectComposer.js";
import { RenderPass } from "../vendor/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "../vendor/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "../vendor/postprocessing/OutputPass.js";

const punkt = (x, y, z) => new THREE.Vector3(x, z, -y);
const REICHWEITE = 40;
const KOPF_Z = 1.72;                 // Höhe der Köpfe im Publikum (dort landen Treffer, wenn Figuren an sind)
const PRISMA_WINKEL = 0.085;         // rad zwischen Strahl-Mitte und Prisma-Strahl
const STRAHLEN_JE_GERAET = 3;        // Prisma: drei Strahlen
const FIGUREN_MAX = 900;

export const KAMERAS = { foh: "FOH", oben: "Draufsicht", seite: "Seite", buehne: "Bühne" };
export const STANDARD_EINSTELLUNGEN = { dunst: 0.6, sperrzone: false, glanz: true, namen: true, figuren: true };

// --- Shader ----------------------------------------------------------------------------------------------

const STRAHL_VERTEX = /* glsl */ `
  uniform float uLaenge;
  uniform float uRadius;
  uniform float uLinse;
  varying float vV;
  varying vec3 vNormal;
  varying vec3 vSicht;
  varying float vWinkel;
  void main() {
    float v = -position.y;                       // 0 an der Lampe, 1 am Ende des Strahls
    float r = mix(uLinse, uRadius, v);
    vec3 p = vec3(position.x * r, -v * uLaenge, position.z * r);
    vV = v;
    vWinkel = atan(position.z, position.x);
    vec4 welt = modelMatrix * vec4(p, 1.0);
    vNormal = normalize(mat3(modelMatrix) * vec3(position.x, (uRadius - uLinse) / max(uLaenge, 0.01), position.z));
    vSicht = normalize(cameraPosition - welt.xyz);
    gl_Position = projectionMatrix * viewMatrix * welt;
  }`;

const STRAHL_FRAGMENT = /* glsl */ `
  uniform vec3 uFarbe;
  uniform float uHell;
  uniform float uDunst;
  uniform float uGobo;
  uniform float uSpeichen;
  uniform float uDreh;
  uniform float uWeich;
  varying float vV;
  varying vec3 vNormal;
  varying vec3 vSicht;
  varying float vWinkel;
  void main() {
    float rand = abs(dot(normalize(vNormal), normalize(vSicht)));
    float kante = pow(rand, mix(1.6, 0.8, uWeich));                      // weicher Rand, Frost noch weicher
    float laenge = 0.06 + 0.94 * pow(1.0 - vV, 1.6);                     // hell an der Lampe, weiter weg schwächer
    float finger = smoothstep(0.25, 0.75, 0.5 + 0.5 * cos(vWinkel * uSpeichen + uDreh));
    float gobo = mix(1.0, 0.35 + 0.65 * finger, uGobo * (1.0 - uWeich));  // Gobo-Muster im Dunst
    float a = uHell * uDunst * kante * laenge * gobo;
    gl_FragColor = vec4(uFarbe, a);
    #include <colorspace_fragment>
  }`;

const FLECK_VERTEX = /* glsl */ `
  varying vec2 vUv;
  void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`;

const FLECK_FRAGMENT = /* glsl */ `
  uniform vec3 uFarbe;
  uniform float uHell;
  uniform float uGobo;
  uniform sampler2D uBild;
  uniform float uDreh;
  uniform float uWeich;
  varying vec2 vUv;
  void main() {
    vec2 p = vUv * 2.0 - 1.0;
    float d = length(p);
    float rand = 1.0 - smoothstep(mix(0.78, 0.25, uWeich), 1.0, d);
    float g = 1.0;
    if (uGobo > 0.5) {
      float c = cos(uDreh), s = sin(uDreh);
      vec2 q = mat2(c, -s, s, c) * p * 0.5 + 0.5;
      g = mix(texture2D(uBild, q).r, 1.0, uWeich * 0.85);
    }
    float mitte = 0.78 + 0.22 * (1.0 - d * d);
    gl_FragColor = vec4(uFarbe, uHell * rand * g * mitte);
    #include <colorspace_fragment>
  }`;

// --- Gobo-Bilder (vier einfache Muster: das echte Motiv steht nicht in den Gerätedaten) ------------------

const GOBO_SPEICHEN = [5, 8, 3, 6];
const goboNummer = (name) => (name && name !== "Offen" ? Number(String(name).replace(/\D/g, "") || 1) % 4 : -1);
const goboBilder = [];
function goboBild(nummer) {
  if (nummer < 0) return null;
  if (goboBilder[nummer]) return goboBilder[nummer];
  const tafel = document.createElement("canvas");
  tafel.width = tafel.height = 256;
  const z = tafel.getContext("2d");
  z.fillStyle = "#000";
  z.fillRect(0, 0, 256, 256);
  z.fillStyle = "#fff";
  z.translate(128, 128);
  const speichen = GOBO_SPEICHEN[nummer];
  for (let i = 0; i < speichen; i++) {
    z.rotate((2 * Math.PI) / speichen);
    z.beginPath();
    if (nummer % 2) z.arc(0, -78, 26, 0, 2 * Math.PI);
    else { z.moveTo(0, -18); z.lineTo(-24, -122); z.lineTo(24, -122); }
    z.fill();
  }
  if (nummer % 2) { z.beginPath(); z.arc(0, 0, 22, 0, 2 * Math.PI); z.fill(); }
  return (goboBilder[nummer] = new THREE.CanvasTexture(tafel));
}

// --- Die Bühne ---------------------------------------------------------------------------------------------

export class Buehne3D {
  constructor(huelle, aufbau, { nah = false, einst = {}, anpassen = true } = {}) {
    this.anpassen = anpassen;            // Qualität bei zu wenig Bildern pro Sekunde selbst herunterschalten
    this.huelle = huelle;
    this.aufbau = aufbau;
    this.einst = { ...STANDARD_EINSTELLUNGEN, ...einst };
    this.beiWahl = null;                 // (id, dazu) => …   Gerät angeklickt
    this.beiBildrate = null;             // (bilder pro Sekunde, stufe) => …
    this.szene = new THREE.Scene();
    this.szene.background = new THREE.Color(0x07080a);
    this.kamera = new THREE.PerspectiveCamera(45, 1, 0.1, 200);
    this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    huelle.append(this.renderer.domElement);
    this.steuerung = new OrbitControls(this.kamera, this.renderer.domElement);
    this.steuerung.enableDamping = true;
    this.steuerung.dampingFactor = 0.12;
    this.flug = null;

    this.himmel = new THREE.HemisphereLight(0x8a96a8, 0x0c0c0e, 0.55);
    this.szene.add(this.himmel);
    const sonne = new THREE.DirectionalLight(0xffffff, 0.35);
    sonne.position.copy(punkt(-4, -10, 9));
    this.szene.add(sonne);

    this.lichter = new Map();
    this.pickbar = [];
    this.stufe = 3;                      // Qualität: 3 = alles, 2 = ohne Glanz, 1 = weniger Figuren, 0 = gröbere Pixel
    this.raum = aufbau.raum ?? this.raumAusBuehne(aufbau);
    this.baueRaum(aufbau);
    for (const geraet of aufbau.geraete) this.baueGeraet(geraet);
    this.namenZeigen(this.einst.namen);
    this.sperrzone.visible = Boolean(this.einst.sperrzone);
    this.figurenZeigen(this.einst.figuren);
    this.kameraSetzen(nah ? "buehne_nah" : "foh", true);

    this.bilder = 0;                     // Bildrate: sinkt sie, wird die Qualität eine Stufe einfacher
    this.dunstWeich = this.einst.dunst;
    this.nebel = 0;
    this.messStart = performance.now();
    this.fps = 0;
    this.glanzBauen();

    this.zeigerAnmelden();
    this.groesse = new ResizeObserver(() => this.passeGroesseAn());
    this.groesse.observe(huelle);
    this.passeGroesseAn();
    this.laeuft = true;
    this.zeichne();
  }

  raumAusBuehne({ buehne, publikum, traverse }) {
    return {
      breite_m: Math.max(buehne.breite_m, 2 * Math.max(Math.abs(publikum.x_von_m), Math.abs(publikum.x_bis_m))) + 4,
      hoehe_m: Math.max(6, traverse.hoehe_m + 2.5), hinten_m: buehne.tiefe_m + 1, vorne_m: publikum.y_von_m - 3,
    };
  }

  // --- Halle, Bühne, Traverse, Publikum ------------------------------------------------------------------

  netz(geometrie, material, ort) {
    const netz = new THREE.Mesh(geometrie, material);
    if (ort) netz.position.copy(ort);
    this.szene.add(netz);
    return netz;
  }

  baueRaum({ buehne, publikum, traverse }) {
    const { breite_m: B, hoehe_m: H, hinten_m: hinten, vorne_m: vorne } = this.raum;
    const tiefe = hinten - vorne;
    // Die Halle als Kasten von innen: Von außen sieht man durch die vorderen Wände hindurch (Puppenhaus).
    const halle = new THREE.MeshStandardMaterial({ color: 0x1b1d21, roughness: 0.95, side: THREE.BackSide });
    this.netz(new THREE.BoxGeometry(B, H, tiefe), halle, punkt(0, (hinten + vorne) / 2, H / 2));
    const raster = new THREE.GridHelper(Math.max(B, tiefe), Math.round(Math.max(B, tiefe)), 0x23262b, 0x1c1e22);
    raster.position.copy(punkt(0, (hinten + vorne) / 2, 0.003));
    this.szene.add(raster);

    const kante = buehne.hoehe_kante_m;
    const holz = new THREE.MeshStandardMaterial({ color: 0x2b2e33, roughness: 0.8 });
    this.netz(new THREE.BoxGeometry(buehne.breite_m, kante, buehne.tiefe_m), holz, punkt(0, buehne.tiefe_m / 2, kante / 2));
    const markierung = new THREE.MeshBasicMaterial({ color: 0x8a8f96 });
    this.netz(new THREE.BoxGeometry(buehne.breite_m, 0.012, 0.04), markierung, punkt(0, 0.02, kante + 0.006));

    // Sperrzone: Publikum bis Kopfhöhe (ein- und ausblendbar)
    const pb = publikum.x_bis_m - publikum.x_von_m, pt = publikum.y_bis_m - publikum.y_von_m;
    this.sperrzone = this.netz(new THREE.BoxGeometry(pb, publikum.kopfhoehe_m, pt),
      new THREE.MeshBasicMaterial({ color: 0xd04a3a, transparent: true, opacity: 0.12, depthWrite: false }),
      punkt((publikum.x_von_m + publikum.x_bis_m) / 2, (publikum.y_von_m + publikum.y_bis_m) / 2, publikum.kopfhoehe_m / 2));
    this.baueTraverse(traverse, kante, buehne);
    this.baueFiguren(publikum);
  }

  baueTraverse(t, kante, buehne) {
    const metall = new THREE.MeshStandardMaterial({ color: 0xa9adb3, metalness: 0.75, roughness: 0.35 });
    const halb = 0.145, z = t.hoehe_m + 0.2, laenge = t.x_bis_m - t.x_von_m + 0.4;
    const mitteX = (t.x_von_m + t.x_bis_m) / 2;
    const rohr = new THREE.CylinderGeometry(0.024, 0.024, laenge, 8);
    rohr.rotateZ(Math.PI / 2);
    for (const dy of [-halb, halb]) for (const dz of [-halb, halb]) this.netz(rohr, metall, punkt(mitteX, t.y_m + dy, z + dz));
    // Diagonalen auf allen vier Seiten
    const linien = [];
    const schritt = 2 * halb;
    for (let x = mitteX - laenge / 2; x < mitteX + laenge / 2 - 0.01; x += schritt) {
      const x2 = Math.min(x + schritt, mitteX + laenge / 2);
      for (const [a, b] of [[[-halb, -halb], [-halb, halb]], [[halb, -halb], [halb, halb]], [[-halb, -halb], [halb, -halb]], [[-halb, halb], [halb, halb]]]) {
        linien.push(punkt(x, t.y_m + a[0], z + a[1]), punkt(x2, t.y_m + b[0], z + b[1]));
      }
    }
    this.szene.add(new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(linien),
      new THREE.LineBasicMaterial({ color: 0x8d9197 })));
    // Zwei Türme bis auf den Boden (auf der Bühne: bis zur Bühnenkante)
    const aufBuehne = Math.abs(t.x_von_m) <= buehne.breite_m / 2 && t.y_m >= 0 && t.y_m <= buehne.tiefe_m;
    const unten = aufBuehne ? kante : 0;
    for (const x of [t.x_von_m - 0.2, t.x_bis_m + 0.2]) {
      const hoehe = z + halb - unten;
      const saeule = new THREE.CylinderGeometry(0.035, 0.035, hoehe, 8);
      this.netz(saeule, metall, punkt(x, t.y_m, unten + hoehe / 2));
      for (let i = 0; i < 3; i++) {                                  // Stativ-Füße
        const w = (i / 3) * Math.PI * 2;
        const fuss = new THREE.CylinderGeometry(0.015, 0.015, 0.9, 6);
        const bein = this.netz(fuss, metall, punkt(x + Math.cos(w) * 0.3, t.y_m + Math.sin(w) * 0.3, unten + 0.3));
        bein.lookAt(punkt(x, t.y_m, unten + 0.75));
        bein.rotateX(Math.PI / 2);
      }
    }
  }

  baueFiguren(p) {
    const plaetze = [];
    const abstandX = 0.62, abstandY = 0.85;
    let zufall = 12345;
    const zahl = () => ((zufall = (zufall * 16807) % 2147483647) / 2147483647);
    for (let y = p.y_bis_m - 0.6; y > p.y_von_m + 0.3 && plaetze.length < FIGUREN_MAX; y -= abstandY) {
      for (let x = p.x_von_m + 0.4; x < p.x_bis_m - 0.3 && plaetze.length < FIGUREN_MAX; x += abstandX) {
        if (zahl() < 0.18) continue;                                  // Lücken wie im echten Publikum
        plaetze.push([x + (zahl() - 0.5) * 0.3, y + (zahl() - 0.5) * 0.3, 0.92 + zahl() * 0.14]);
      }
    }
    // Reihenfolge mischen: Bei weniger Figuren fehlen sie gleichmäßig, nicht hinten ganz.
    for (let i = plaetze.length - 1; i > 0; i--) { const j = Math.floor(zahl() * (i + 1)); [plaetze[i], plaetze[j]] = [plaetze[j], plaetze[i]]; }
    const koerper = new THREE.CapsuleGeometry(0.19, 0.95, 3, 8);
    const kopf = new THREE.SphereGeometry(0.115, 10, 8);
    const stoff = new THREE.MeshStandardMaterial({ color: 0x24272c, roughness: 0.9 });
    const haut = new THREE.MeshStandardMaterial({ color: 0x3a3532, roughness: 0.85 });
    this.figuren = [new THREE.InstancedMesh(koerper, stoff, plaetze.length), new THREE.InstancedMesh(kopf, haut, plaetze.length)];
    const m = new THREE.Matrix4();
    plaetze.forEach(([x, y, s], i) => {
      m.makeScale(1, s, 1).setPosition(punkt(x, y, 0.67 * s));
      this.figuren[0].setMatrixAt(i, m);
      m.makeScale(1, 1, 1).setPosition(punkt(x, y, 1.6 * s));
      this.figuren[1].setMatrixAt(i, m);
    });
    this.figurenAnzahl = plaetze.length;
    for (const f of this.figuren) this.szene.add(f);
  }

  // --- Geräte als Modelle --------------------------------------------------------------------------------

  baueGeraet(geraet) {
    const { ort } = geraet;
    const art = geraet.art ?? (geraet.beweglich ? "kopf" : geraet.leuchtet ? "par" : "nebel");
    const gruppe = new THREE.Group();
    gruppe.position.copy(punkt(ort.x, ort.y, ort.z));
    this.szene.add(gruppe);
    const schwarz = new THREE.MeshStandardMaterial({ color: 0x17181b, metalness: 0.4, roughness: 0.55 });
    const linsenStoff = new THREE.MeshBasicMaterial({ color: 0x0d0e10, toneMapped: false });
    const licht = { id: geraet.id, art, ort, geraet, gruppe, wert: null, weich: null, linsen: [], strahlen: [], flecken: [],
      kegel: geraet.kegel, kegelMin: geraet.kegel_min ?? geraet.kegel, kegelMax: geraet.kegel_max ?? geraet.kegel,
      pan: 0, drehung: 0, prismaDreh: 0 };

    if (art === "kopf") {
      // Sockel, Bügel (dreht um die Sockel-Achse), Kopf (kippt im Bügel). Hängend: alles auf dem Kopf.
      if ((geraet.montage ?? ort.montage) === "haengend") gruppe.rotation.x = Math.PI;
      this.netz.call({ szene: gruppe }, new THREE.BoxGeometry(0.36, 0.11, 0.27), schwarz, new THREE.Vector3(0, 0.055, 0));
      const buegel = new THREE.Group();
      buegel.position.y = 0.11;
      gruppe.add(buegel);
      for (const x of [-0.17, 0.17]) {
        const arm = new THREE.Mesh(new THREE.BoxGeometry(0.045, 0.3, 0.12), schwarz);
        arm.position.set(x, 0.15, 0);
        buegel.add(arm);
      }
      const kopf = new THREE.Group();
      kopf.position.y = 0.24;
      buegel.add(kopf);
      const koerper = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.13, 0.32, 20), schwarz);
      kopf.add(koerper);
      const linse = new THREE.Mesh(new THREE.CircleGeometry(0.095, 24), linsenStoff);
      linse.rotation.x = -Math.PI / 2;
      linse.position.y = 0.162;
      kopf.add(linse);
      Object.assign(licht, { buegel, kopf, linsen: [linse], austritt: linse });
    } else if (art !== "nebel") {
      const form = {
        par: () => [new THREE.CylinderGeometry(0.1, 0.12, 0.26, 20), [new THREE.CircleGeometry(0.085, 20)]],
        strobo: () => [new THREE.BoxGeometry(0.46, 0.08, 0.2), [new THREE.PlaneGeometry(0.4, 0.14)]],
        leiste: () => [new THREE.BoxGeometry(1.0, 0.08, 0.1), [new THREE.PlaneGeometry(0.94, 0.05)]],
        blinder: () => [new THREE.BoxGeometry(0.42, 0.1, 0.22), [new THREE.CircleGeometry(0.075, 16), new THREE.CircleGeometry(0.075, 16)]],
      }[art] ?? (() => [new THREE.CylinderGeometry(0.1, 0.12, 0.26, 20), [new THREE.CircleGeometry(0.085, 20)]]);
      const [koerperForm, linsenFormen] = form();
      const koerper = new THREE.Mesh(koerperForm, schwarz);
      const traeger = new THREE.Group();                             // dreht in Strahlrichtung (+y = Strahl)
      gruppe.add(traeger);
      traeger.add(koerper);
      linsenFormen.forEach((lf, i) => {
        const linse = new THREE.Mesh(lf, linsenStoff.clone());
        linse.rotation.x = -Math.PI / 2;
        linse.position.set(linsenFormen.length > 1 ? (i - 0.5) * 0.2 : 0, (koerperForm.parameters.height ?? 0.08) / 2 + 0.003, 0);
        traeger.add(linse);
        licht.linsen.push(linse);
      });
      licht.traeger = traeger;
      licht.austritt = licht.linsen[0];
      if (ort.ort === "stativ") {
        const stange = new THREE.Mesh(new THREE.CylinderGeometry(0.025, 0.025, ort.z, 8),
          new THREE.MeshStandardMaterial({ color: 0x7c8086, metalness: 0.6, roughness: 0.4 }));
        stange.position.copy(punkt(ort.x, ort.y, ort.z / 2));
        this.szene.add(stange);
      }
    } else {
      const kiste = new THREE.Mesh(new THREE.BoxGeometry(0.5, 0.3, 0.32), schwarz);
      kiste.position.y = 0.15;
      gruppe.add(kiste);
    }
    if (art === "kopf" && ort.ort === "stativ") {
      const stange = new THREE.Mesh(new THREE.CylinderGeometry(0.025, 0.025, ort.z, 8),
        new THREE.MeshStandardMaterial({ color: 0x7c8086, metalness: 0.6, roughness: 0.4 }));
      stange.position.copy(punkt(ort.x, ort.y, ort.z / 2));
      this.szene.add(stange);
    }

    // Unsichtbarer Kasten zum Anklicken und gelber Rahmen für die Auswahl
    const greifen = new THREE.Mesh(new THREE.BoxGeometry(0.48, 0.5, 0.48), new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: false }));
    greifen.position.y = art === "kopf" ? 0.25 : 0;
    greifen.userData.geraet = geraet.id;
    gruppe.add(greifen);
    this.pickbar.push(greifen);
    const rahmen = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(0.5, 0.52, 0.5)),
      new THREE.LineBasicMaterial({ color: 0xffd23f }));
    rahmen.position.y = greifen.position.y;
    rahmen.visible = false;
    gruppe.add(rahmen);
    licht.rahmen = rahmen;

    licht.schild = this.schild(geraet.name, punkt(ort.x, ort.y, ort.z + (ort.montage === "haengend" ? 0.55 : 0.75)));
    licht.schild.visible = false;

    if (geraet.leuchtet !== false && art !== "nebel") {
      for (let i = 0; i < STRAHLEN_JE_GERAET; i++) {
        licht.strahlen.push(this.baueStrahl());
        licht.flecken.push(this.baueFleck());
      }
    }
    this.lichter.set(geraet.id, licht);
  }

  baueStrahl() {
    const form = new THREE.CylinderGeometry(1, 1, 1, 40, 1, true);
    form.translate(0, -0.5, 0);
    const material = new THREE.ShaderMaterial({
      vertexShader: STRAHL_VERTEX, fragmentShader: STRAHL_FRAGMENT, transparent: true, depthWrite: false,
      blending: THREE.AdditiveBlending, side: THREE.DoubleSide,
      uniforms: { uLaenge: { value: 1 }, uRadius: { value: 0.1 }, uLinse: { value: 0.06 }, uFarbe: { value: new THREE.Color() },
        uHell: { value: 0 }, uDunst: { value: 0.6 }, uGobo: { value: 0 }, uSpeichen: { value: 5 }, uDreh: { value: 0 }, uWeich: { value: 0 } },
    });
    const strahl = new THREE.Mesh(form, material);
    strahl.frustumCulled = false;
    strahl.visible = false;
    this.szene.add(strahl);
    return strahl;
  }

  baueFleck() {
    const material = new THREE.ShaderMaterial({
      vertexShader: FLECK_VERTEX, fragmentShader: FLECK_FRAGMENT, transparent: true, depthWrite: false,
      blending: THREE.AdditiveBlending, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -2,
      uniforms: { uFarbe: { value: new THREE.Color() }, uHell: { value: 0 }, uGobo: { value: 0 }, uBild: { value: null },
        uDreh: { value: 0 }, uWeich: { value: 0 } },
    });
    const fleck = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), material);
    fleck.visible = false;
    this.szene.add(fleck);
    return fleck;
  }

  // Name als Schild über dem Gerät, damit man auch dunkle Lichter findet.
  schild(text, ort) {
    const tafel = document.createElement("canvas");
    tafel.width = 256;
    tafel.height = 64;
    const z = tafel.getContext("2d");
    z.font = "600 30px -apple-system, sans-serif";
    z.textAlign = "center";
    z.textBaseline = "middle";
    z.fillStyle = "rgba(0,0,0,0.55)";
    const breite = Math.min(250, z.measureText(text).width + 24);
    z.fillRect(128 - breite / 2, 12, breite, 40);
    z.fillStyle = "#9aa0a8";                                        // nicht zu hell: sonst glänzt der Name mit
    z.fillText(text, 128, 33, 236);
    const schild = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(tafel), depthTest: false, transparent: true }));
    schild.scale.set(1.2, 0.3, 1);
    schild.position.copy(ort);
    schild.renderOrder = 10;
    this.szene.add(schild);
    return schild;
  }

  // --- Einstellungen ------------------------------------------------------------------------------------------

  einstellen(neu) {
    Object.assign(this.einst, neu);
    if ("sperrzone" in neu) this.sperrzone.visible = Boolean(neu.sperrzone);
    if ("namen" in neu) this.namenZeigen(neu.namen);
    if ("figuren" in neu) this.figurenZeigen(neu.figuren);
    if ("glanz" in neu) this.glanzBauen();
  }

  namenZeigen(an) {
    const viele = this.lichter.size > 8;
    for (const licht of this.lichter.values()) licht.schild.visible = Boolean(an) && (licht.art === "kopf" || !viele);
  }

  figurenZeigen(an) {
    const anzahl = !an ? 0 : this.stufe >= 2 ? this.figurenAnzahl : Math.floor(this.figurenAnzahl / 2);
    for (const f of this.figuren) { f.count = anzahl; f.visible = anzahl > 0; }
  }

  glanzBauen() {
    const an = this.einst.glanz && this.stufe >= 3;
    if (!an) { this.composer?.dispose?.(); this.composer = null; return; }
    if (this.composer) return;
    this.composer = new EffectComposer(this.renderer);
    this.composer.addPass(new RenderPass(this.szene, this.kamera));
    this.glanz = new UnrealBloomPass(new THREE.Vector2(256, 256), 0.85, 0.55, 0.55);
    this.composer.addPass(this.glanz);
    this.composer.addPass(new OutputPass());
    this.passeGroesseAn();
  }

  setzeAuswahl(ids) {
    const auswahl = new Set(ids ?? []);
    for (const licht of this.lichter.values()) licht.rahmen.visible = auswahl.has(licht.id);
  }

  // --- Kamera ------------------------------------------------------------------------------------------------

  kameraPlaetze() {
    const { buehne: b, publikum: p } = this.aufbau;
    const r = this.raum;
    const mitteY = (r.hinten_m + r.vorne_m) / 2;
    const sicht = 2 * Math.tan((this.kamera.fov / 2) * Math.PI / 180);
    const hoch = 1.12 * Math.max(r.hinten_m - r.vorne_m, r.breite_m / Math.max(this.kamera.aspect, 0.3)) / sicht;
    return {
      foh: { pos: punkt(0, Math.max(p.y_von_m + 2.5, r.vorne_m + 1.5), 3.8), ziel: punkt(0, 1.0, 2.2) },
      oben: { pos: punkt(0, mitteY - 0.01, hoch), ziel: punkt(0, mitteY, 0) },
      seite: { pos: punkt(r.breite_m / 2 - 0.6, p.y_bis_m - 1, 3.5), ziel: punkt(-1, 0, 1.6) },
      buehne: { pos: punkt(0, b.tiefe_m - 0.4, b.hoehe_kante_m + 1.75), ziel: punkt(0, p.y_von_m / 2, 1.5) },
      buehne_nah: { pos: punkt(0, -7.5, 4.5), ziel: punkt(0, 1, 1.2) },
    };
  }

  kameraSetzen(name, sofort = false) {
    const platz = typeof name === "string" ? this.kameraPlaetze()[name] : {
      pos: new THREE.Vector3(...name.pos), ziel: new THREE.Vector3(...name.ziel) };
    if (!platz) return;
    if (sofort) {
      this.kamera.position.copy(platz.pos);
      this.steuerung.target.copy(platz.ziel);
      this.steuerung.update();
      this.flug = null;
    } else {
      this.flug = { von: this.kamera.position.clone(), vonZiel: this.steuerung.target.clone(), ...platz, start: performance.now() };
    }
  }

  kameraStand() {
    return { pos: this.kamera.position.toArray().map((w) => Math.round(w * 100) / 100),
      ziel: this.steuerung.target.toArray().map((w) => Math.round(w * 100) / 100) };
  }

  // --- Anklicken -----------------------------------------------------------------------------------------------

  zeigerAnmelden() {
    const leinwand = this.renderer.domElement;
    let start = null;
    this.zeigerRunter = (e) => { start = [e.clientX, e.clientY]; };
    this.zeigerHoch = (e) => {
      if (!start || Math.hypot(e.clientX - start[0], e.clientY - start[1]) > 5 || !this.beiWahl) return;
      const r = leinwand.getBoundingClientRect();
      const maus = new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
      const strahl = new THREE.Raycaster();
      strahl.setFromCamera(maus, this.kamera);
      const treffer = strahl.intersectObjects(this.pickbar, false)[0];
      this.beiWahl(treffer ? treffer.object.userData.geraet : null, e.shiftKey || e.metaKey);
    };
    leinwand.addEventListener("pointerdown", this.zeigerRunter);
    leinwand.addEventListener("pointerup", this.zeigerHoch);
  }

  // --- Werte vom Server -----------------------------------------------------------------------------------------

  // Bekommt pro Gerät {hell, farbe, richtung, strobo_hz, gobo, gobo_drehung, zoom, iris, frost, fokus, prisma, nebel}.
  setzeWerte(geraete) {
    for (const wert of geraete ?? []) {
      const licht = this.lichter.get(wert.id);
      if (licht) licht.wert = wert;
    }
  }

  // Wo trifft ein Strahl von o in Richtung d (Bühnen-Koordinaten) zuerst auf? Boden, Bühne, Wände, Decke, Köpfe.
  treffer(o, d) {
    const { breite_m: B, hoehe_m: H, hinten_m: hinten, vorne_m: vorne } = this.raum;
    const { buehne: b, publikum: p } = this.aufbau;
    const kante = b.hoehe_kante_m;
    let best = { t: REICHWEITE, n: null };
    const pruefe = (t, n, gilt) => {
      if (t > 0.02 && t < best.t && gilt(o[0] + d[0] * t, o[1] + d[1] * t, o[2] + d[2] * t)) best = { t, n };
    };
    const aufBuehne = (x, y) => Math.abs(x) <= b.breite_m / 2 && y >= 0 && y <= b.tiefe_m;
    if (d[2] < -1e-4) {
      pruefe(-o[2] / d[2], [0, 0, 1], (x, y) => !aufBuehne(x, y));
      if (o[2] > kante) pruefe((kante - o[2]) / d[2], [0, 0, 1], (x, y) => aufBuehne(x, y));
      if (this.einst.figuren && o[2] > KOPF_Z) {
        pruefe((KOPF_Z - o[2]) / d[2], [0, 0, 1], (x, y) => x >= p.x_von_m && x <= p.x_bis_m && y >= p.y_von_m && y <= p.y_bis_m);
      }
    }
    if (d[2] > 1e-4) pruefe((H - o[2]) / d[2], [0, 0, -1], () => true);
    if (d[0] > 1e-4) pruefe((B / 2 - o[0]) / d[0], [-1, 0, 0], () => true);
    if (d[0] < -1e-4) pruefe((-B / 2 - o[0]) / d[0], [1, 0, 0], () => true);
    if (d[1] > 1e-4) pruefe((hinten - o[1]) / d[1], [0, -1, 0], () => true);
    if (d[1] < -1e-4) {
      pruefe((vorne - o[1]) / d[1], [0, 1, 0], () => true);
      if (o[1] > 0) pruefe(-o[1] / d[1], [0, -1, 0], (x, y, z) => Math.abs(x) <= b.breite_m / 2 && z <= kante);   // Bühnenkante vorne
    }
    return best;
  }

  aktualisiereLichter(zeit, dt) {
    const unten = new THREE.Vector3(0, -1, 0);
    const oben = new THREE.Vector3(0, 1, 0);
    const welt = new THREE.Vector3();
    const hilf = new THREE.Vector3();
    const q = new THREE.Quaternion();
    const qInv = new THREE.Quaternion();
    let nebel = 0, blitz = 0;
    // Dunst: Regler plus Nebelmaschine (weich, wie echter Nebel)
    const zielDunst = Math.min(1, (this.einst.dunst ?? 0.6) + this.nebel * 0.5);
    this.dunstWeich += (zielDunst - this.dunstWeich) * Math.min(1, dt * 1.5);
    const dunst = 0.03 + 0.97 * this.dunstWeich;
    for (const licht of this.lichter.values()) {
      const ziel = licht.wert;
      if (!ziel || !ziel.richtung) continue;
      if (licht.art === "nebel") { nebel = Math.max(nebel, ziel.nebel ?? 0); continue; }
      // Die Daten kommen 25-mal pro Sekunde, gezeichnet wird öfter: dazwischen weich rechnen.
      const wert = licht.weich ??= { ...ziel, richtung: [...ziel.richtung], farbe: [...ziel.farbe] };
      const k = Math.min(1, dt * 14);
      for (const feld of ["richtung", "farbe"]) wert[feld] = wert[feld].map((w, i) => w + (ziel[feld][i] - w) * k);
      wert.hell += (ziel.hell - wert.hell) * Math.min(1, dt * 22);
      for (const feld of ["zoom", "iris", "frost", "fokus"]) {
        if (ziel[feld] === undefined) { delete wert[feld]; continue; }
        wert[feld] = wert[feld] === undefined ? ziel[feld] : wert[feld] + (ziel[feld] - wert[feld]) * k;
      }
      const laengeVektor = Math.hypot(...wert.richtung) || 1;
      const d = wert.richtung.map((w) => w / laengeVektor);
      const richtung = punkt(d[0], d[1], d[2]).normalize();

      // Modell ausrichten: Kopf über Bügel (Pan) und Kopf (Tilt), sonst das ganze Gerät
      if (licht.art === "kopf") {
        licht.gruppe.getWorldQuaternion(q);
        qInv.copy(q).invert();
        hilf.copy(richtung).applyQuaternion(qInv);                 // Richtung im Sockel-Raum (+y = vom Sockel weg)
        const kipp = Math.acos(THREE.MathUtils.clamp(hilf.y, -1, 1));
        if (Math.sin(kipp) > 0.04) licht.pan = Math.atan2(hilf.x, hilf.z);
        licht.buegel.rotation.y = licht.pan;
        licht.kopf.rotation.x = kipp;
      } else {
        licht.traeger.quaternion.setFromUnitVectors(oben, richtung);
      }

      let hell = wert.hell;
      if (ziel.strobo_hz > 0) {
        const an = (zeit * ziel.strobo_hz) % 1 < 0.28;
        hell = an ? hell : 0;
        if (an && licht.art === "strobo") blitz += hell;
      }
      const farbe = wert.farbe;
      for (const linse of licht.linsen) {
        linse.material.color.setRGB(0.05 + farbe[0] * hell * 1.6, 0.05 + farbe[1] * hell * 1.6, 0.05 + farbe[2] * hell * 1.6, THREE.SRGBColorSpace);
      }
      if (!licht.strahlen.length) continue;

      // Kegel: Zoom zwischen eng und weit, Iris macht kleiner, Frost weich
      const kegel = wert.zoom === undefined ? licht.kegel : licht.kegelMin + (licht.kegelMax - licht.kegelMin) * wert.zoom;
      const iris = wert.iris === undefined ? 1 : 0.22 + 0.78 * wert.iris;
      const tangens = Math.tan((kegel / 2) * Math.PI / 180) * iris;
      const weich = Math.min(1, (wert.frost ?? 0) + (wert.fokus === undefined ? 0 : Math.abs(wert.fokus - 0.5) * 0.4));
      const gobo = goboNummer(ziel.gobo);
      licht.drehung += (ziel.gobo_drehung ?? 0) * dt * 2.2;
      licht.austritt.getWorldPosition(welt);
      const o = [welt.x, -welt.z, welt.y];                             // zurück in Bühnen-Koordinaten

      const prisma = Boolean(ziel.prisma);
      if (prisma) licht.prismaDreh += dt * 0.6;
      const achse = new THREE.Vector3().crossVectors(richtung, Math.abs(richtung.y) < 0.9 ? oben : new THREE.Vector3(1, 0, 0)).normalize();
      licht.strahlen.forEach((strahl, i) => {
        const fleck = licht.flecken[i];
        const sichtbar = hell > 0.003 && (i === 0 || prisma);
        strahl.visible = fleck.visible = sichtbar;
        if (!sichtbar) return;
        const r3 = richtung.clone();
        if (prisma) {
          const seitlich = achse.clone().applyAxisAngle(richtung, licht.prismaDreh + (i * 2 * Math.PI) / STRAHLEN_JE_GERAET);
          r3.applyAxisAngle(seitlich, PRISMA_WINKEL);
        }
        const di = [r3.x, -r3.z, r3.y];
        const { t, n } = this.treffer(o, di);
        const radius = Math.max(tangens * t, 0.03);
        const anteil = prisma ? 0.55 : 1;
        const u = strahl.material.uniforms;
        strahl.position.copy(welt);
        strahl.quaternion.setFromUnitVectors(unten, r3);
        u.uLaenge.value = t;
        u.uRadius.value = radius;
        u.uLinse.value = licht.art === "kopf" ? 0.07 : 0.06;
        u.uFarbe.value.setRGB(...farbe, THREE.SRGBColorSpace);
        u.uHell.value = hell * anteil * (0.55 + 0.45 * Math.min(1, 6 / (radius * 6 + 1)));
        u.uDunst.value = dunst;
        u.uGobo.value = gobo >= 0 ? 1 : 0;
        u.uSpeichen.value = gobo >= 0 ? GOBO_SPEICHEN[gobo] : 5;
        u.uDreh.value = licht.drehung;
        u.uWeich.value = weich;

        const f = fleck.material.uniforms;
        if (!n || t >= REICHWEITE) { fleck.visible = false; return; }
        const normale = punkt(n[0], n[1], n[2]);
        const schraeg = Math.max(Math.abs(r3.dot(normale)), 0.25);
        const lang = hilf.copy(r3).addScaledVector(normale, -r3.dot(normale));
        if (lang.lengthSq() < 1e-6) lang.set(1, 0, 0).addScaledVector(normale, -normale.x);
        lang.normalize();
        const quer = new THREE.Vector3().crossVectors(normale, lang);
        fleck.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(lang, quer, normale));
        fleck.position.copy(welt).addScaledVector(r3, t).addScaledVector(normale, 0.012 + i * 0.002);
        fleck.scale.set(radius / schraeg, radius, 1);
        f.uFarbe.value.setRGB(...farbe, THREE.SRGBColorSpace);
        f.uHell.value = hell * anteil * THREE.MathUtils.clamp(1.5 / (radius * 2 + 0.5), 0.12, 1);
        f.uGobo.value = gobo >= 0 ? 1 : 0;
        f.uBild.value = goboBild(gobo);
        f.uDreh.value = licht.drehung;
        f.uWeich.value = weich;
      });
    }
    this.nebel = nebel;
    this.himmel.intensity = 0.55 + Math.min(2.5, blitz * 0.9);   // Strobos hellen den Raum kurz auf
  }

  // --- Zeichnen ----------------------------------------------------------------------------------------------

  passeGroesseAn() {
    const { clientWidth: breite, clientHeight: hoehe } = this.huelle;
    if (!breite || !hoehe) return;
    this.renderer.setSize(breite, hoehe);
    this.composer?.setSize(breite, hoehe);
    this.kamera.aspect = breite / hoehe;
    this.kamera.updateProjectionMatrix();
  }

  bildrateMessen(jetzt) {
    this.bilder++;
    const vergangen = jetzt - this.messStart;
    if (vergangen < 2000) return;
    this.fps = Math.round((this.bilder * 1000) / vergangen);
    this.bilder = 0;
    this.messStart = jetzt;
    if (document.hidden || !this.anpassen) { this.beiBildrate?.(this.fps, this.stufe); return; }
    if (this.fps < 36 && this.stufe > 0) {                        // zu langsam: eine Stufe einfacher
      this.stufe--;
      if (this.stufe === 2) this.glanzBauen();
      if (this.stufe === 1) this.figurenZeigen(this.einst.figuren);
      if (this.stufe === 0) { this.renderer.setPixelRatio(1); this.passeGroesseAn(); }
    }
    this.beiBildrate?.(this.fps, this.stufe);
  }

  zeichne() {
    if (!this.laeuft) return;
    requestAnimationFrame(() => this.zeichne());
    const jetzt = performance.now();
    const dt = Math.min(0.1, (jetzt - (this.letztes ?? jetzt)) / 1000);
    this.letztes = jetzt;
    if (this.flug) {
      const a = Math.min(1, (jetzt - this.flug.start) / 700);
      const s = a * a * (3 - 2 * a);
      this.kamera.position.lerpVectors(this.flug.von, this.flug.pos, s);
      this.steuerung.target.lerpVectors(this.flug.vonZiel, this.flug.ziel, s);
      if (a >= 1) this.flug = null;
    }
    this.steuerung.update();
    this.aktualisiereLichter(jetzt / 1000, dt);
    if (this.composer) this.composer.render(); else this.renderer.render(this.szene, this.kamera);
    this.bildrateMessen(jetzt);
  }

  vollbild() {
    if (document.fullscreenElement) document.exitFullscreen?.();
    else this.huelle.requestFullscreen?.();
  }

  beenden() {
    this.laeuft = false;
    this.groesse.disconnect();
    this.renderer.domElement.removeEventListener("pointerdown", this.zeigerRunter);
    this.renderer.domElement.removeEventListener("pointerup", this.zeigerHoch);
    this.steuerung.dispose();
    this.composer?.dispose?.();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
  }
}
