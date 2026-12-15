// Schwung nach dem Loslassen (termScroll.js, 15.12.2026) — rein rechnerisch.
//   cd frontend && node tests/test_schwung.mjs
import { schwungMessen, schwungSchritt, SCHWUNG_TAU, SCHWUNG_MAX } from "../src/termScroll.js";

let fehler = 0;
const pruefe = (was, ok, info = "") => {
  if (!ok) fehler++;
  console.log(`  ${ok ? "✓" : "✗"} ${was}${ok ? "" : "  " + info}`);
};

// schneller Wisch: 5 Bewegungen à 16 ms, je 3 Zeilen → ~0.19 Zeilen/ms
const wisch = [0, 16, 32, 48, 64, 80].map((t, i) => ({ t, zeilen: i ? 3 : 0 }));
const v = schwungMessen(wisch, 84);
pruefe("schneller Wisch hat Schwung", v > 0.15 && v < 0.25, v);
pruefe("Richtung bleibt erhalten", schwungMessen(wisch.map((p) => ({ ...p, zeilen: -p.zeilen })), 84) < 0);
pruefe("Finger ruhte vor dem Loslassen → kein Schwung", schwungMessen(wisch, 300) === 0);
const langsam = [0, 50, 100].map((t, i) => ({ t, zeilen: i ? 0.5 : 0 }));
pruefe("langsames Lesen → kein Schwung", schwungMessen(langsam, 100) === 0);
pruefe("Tipp ohne Bewegung → kein Schwung", schwungMessen([{ t: 0, zeilen: 0 }], 5) === 0);
pruefe("Ausreißer gedeckelt", schwungMessen([{ t: 0, zeilen: 0 }, { t: 1, zeilen: 500 }], 1) === SCHWUNG_MAX);

// Auslaufen: Gesamtweg ≈ v0·τ, unabhängig von der Bildrate, endet von selbst
const auslaufen = (v0, dt) => {
  let v = v0, weg = 0, schritte = 0;
  while (v && schritte < 10000) {
    const [w, neu] = schwungSchritt(v, dt);
    weg += w; v = neu; schritte++;
  }
  return { weg, schritte };
};
const a = auslaufen(0.2, 16), b = auslaufen(0.2, 33);
pruefe("Gesamtweg ≈ v0·τ (80 Zeilen)", Math.abs(a.weg - 0.2 * SCHWUNG_TAU) < 5, a.weg);
pruefe("gleicher Weg bei 30 und 60 Bildern/s", Math.abs(a.weg - b.weg) < 1, `${a.weg} vs ${b.weg}`);
pruefe("läuft von selbst aus (< 3 s)", a.schritte * 16 < 3000, a.schritte);

console.log(fehler ? `\n${fehler} Prüfung(en) fehlgeschlagen` : "\nalles grün");
process.exit(fehler ? 1 : 0);
