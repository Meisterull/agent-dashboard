// Bug-Hunt 22.10.2026, Runde 2 — die Frontend-Funde ohne Browser:
//   M25 Strg+ß schickte XOFF (\x13), N11 fittenOhneSprung wanderte bei jedem
//   Resize nach oben, M26 Sprachabgleich im Privatmodus lud endlos neu.
//   cd frontend && node tests/test_bughunt.mjs
// sprache.js importiert ohne Dateiendung (Vite) — dafür bündelt esbuild es
// vorher in eine Datei, die Node laden kann.
import { execFileSync } from "node:child_process";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { encodeChar } from "../src/keys.js";
import { fittenOhneSprung } from "../src/termScroll.js";

let fehler = 0;
const pruefe = (was, ist, soll) => {
  const ok = JSON.stringify(ist) === JSON.stringify(soll);
  if (!ok) fehler++;
  console.log(`  ${ok ? "✓" : "✗"} ${was}${ok ? "" : `  ${JSON.stringify(ist)} statt ${JSON.stringify(soll)}`}`);
};

console.log("M25 Tastenleiste: Strg + Zeichen ohne einzeichigen Großbuchstaben");
pruefe("Strg+ß schickt kein XOFF", encodeChar("ß", { ctrl: true }) !== "\x13", true);
pruefe("Shift+ß bleibt ß", encodeChar("ß", { shift: true }), "ß");
pruefe("Strg+c bleibt \\x03", encodeChar("c", { ctrl: true }), "\x03");
pruefe("Shift+ä → Ä", encodeChar("ä", { shift: true }), "Ä");

console.log("N11 fittenOhneSprung: gleiche Maße → Blick bleibt stehen");
{
  const term = {
    buffer: { active: { baseY: 100, viewportY: 60 } },
    scrollLines(n) { this.buffer.active.viewportY += n; },
    scrollToLine(z) { this.buffer.active.viewportY = z; },
  };
  for (let i = 0; i < 3; i++) fittenOhneSprung(term, () => {}); // fit ändert nichts
  pruefe("dreimal Resize ohne Änderung: viewportY unverändert", term.buffer.active.viewportY, 60);
  // fit setzt ans Ende (Zeilenzahl geändert) → Abstand wiederherstellen
  fittenOhneSprung(term, () => { term.buffer.active.baseY = 110; term.buffer.active.viewportY = 110; });
  pruefe("fit springt ans Ende → Abstand 40 zurück", term.buffer.active.viewportY, 70);
}

console.log("M26 Sprachabgleich: localStorage gesperrt → kein Neuladen");
{
  const hier = dirname(fileURLToPath(import.meta.url));
  const aus = join(mkdtempSync(join(tmpdir(), "sprache-")), "sprache.mjs");
  execFileSync(join(hier, "..", "node_modules", ".bin", "esbuild"),
    [join(hier, "..", "src", "sprache.js"), "--bundle", "--format=esm", `--outfile=${aus}`, "--log-level=error"]);
  let neuGeladen = 0;
  let gesperrt = true;
  const speicher = {};
  globalThis.localStorage = {
    getItem: (k) => (gesperrt ? (() => { throw new Error("SecurityError"); })() : speicher[k] ?? null),
    setItem: (k, v) => { if (gesperrt) throw new Error("QuotaExceededError"); speicher[k] = v; },
  };
  globalThis.window = { location: { reload: () => neuGeladen++ } };
  const { sprachAngleichen, sprachMerken } = await import(pathToFileURL(aus).href);
  for (let i = 0; i < 3; i++) sprachAngleichen("en");
  pruefe("Privatmodus: dreimal angeglichen, kein Neuladen", neuGeladen, 0);
  gesperrt = false;
  pruefe("mit Speicher: Umstellen meldet „geändert“", sprachMerken("en"), true);
  pruefe("…zweites Mal nicht mehr", sprachMerken("en"), false);
  writeFileSync(aus, ""); // aufräumen genügt: Datei im Temp-Ordner
}

console.log(fehler ? `\n${fehler} Prüfung(en) fehlgeschlagen` : "\nalles grün");
process.exit(fehler ? 1 : 0);
