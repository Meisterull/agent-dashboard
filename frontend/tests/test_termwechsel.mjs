// Quer wischen = anderes Terminal (termWechsel.js, 27.12.2026)
//   cd frontend && node tests/test_termwechsel.mjs
import { wischRichtung, nachbar } from "../src/termWechsel.js";

let fehler = 0;
const ist = (was, a, b) => {
  const ok = JSON.stringify(a) === JSON.stringify(b);
  if (!ok) fehler++;
  console.log(`${ok ? "✓" : "✗"} ${was}${ok ? "" : `: ${JSON.stringify(a)} statt ${JSON.stringify(b)}`}`);
};
ist("nach links = nächstes", wischRichtung(-120, 10, 200), -1);
ist("nach rechts = voriges", wischRichtung(120, -20, 200), 1);
ist("zu kurz", wischRichtung(-40, 0, 100), 0);
ist("zu steil (Blättern)", wischRichtung(-100, 70, 200), 0);
ist("zu langsam (Markieren/Langdruck)", wischRichtung(-200, 0, 900), 0);
ist("Nachbar im Kreis vorwärts", nachbar(["a", "b", "c"], "c", -1), "a");
ist("Nachbar im Kreis rückwärts", nachbar(["a", "b", "c"], "a", 1), "c");
ist("ein Tab: nichts", nachbar(["a"], "a", -1), null);
ist("aktiv unbekannt: erster", nachbar(["a", "b"], "x", -1), "a");
console.log(fehler ? `\n${fehler} Fehler` : "\nalles grün");
process.exit(fehler ? 1 : 0);
