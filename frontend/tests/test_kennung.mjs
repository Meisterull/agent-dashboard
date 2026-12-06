// Kennung „was läuft" (src/sitzungKennung.js, Issue #75). Reines Node:
//   node tests/test_kennung.mjs
import { kennung, modellKurz, sitzungFuerProjekt } from "../src/sitzungKennung.js";

let fehler = 0;
const pruefe = (was, ist, soll) => {
  const ok = JSON.stringify(ist) === JSON.stringify(soll);
  if (!ok) fehler++;
  console.log(`  ${ok ? "✓" : "✗"} ${was}${ok ? "" : `  ${JSON.stringify(ist)} statt ${JSON.stringify(soll)}`}`);
};

pruefe("volle Modell-ID wird zum Alias", modellKurz("claude-opus-5-5"), "opus");
pruefe("mit Datum", modellKurz("claude-haiku-5-5-20261001"), "haiku");
pruefe("Alias bleibt", modellKurz("sonnet"), "sonnet");
pruefe("Fremdes wird gekürzt", modellKurz("irgendein-sehr-langer-modellname"), "irgendein-sehr-…");
pruefe("Modell und Stufe", kennung({ modell: "claude-opus-5-5", effort: "high" }), "opus·high");
pruefe("nur Modell", kennung({ modell: "sonnet" }), "sonnet");
pruefe("nur Stufe: Modell unbekannt", kennung({ effort: "low" }), "?·low");
pruefe("nichts gemeldet: keine Marke", kennung({ projekt: "x" }), "");
pruefe("gar keine Sitzung", kennung(null), "");
const liste = [{ projekt: "/srv/arbeit/zeitalter/", modell: "opus" }, { projekt: "bot", modell: "haiku" }];
pruefe("Projekt per Pfad-Ende", sitzungFuerProjekt(liste, "zeitalter")?.modell, "opus");
pruefe("Projekt per Name", sitzungFuerProjekt(liste, "bot")?.modell, "haiku");
pruefe("kein Teilwort-Treffer", sitzungFuerProjekt(liste, "alter"), null);
pruefe("ohne Projekt: nichts", sitzungFuerProjekt(liste, ""), null);

console.log(fehler ? `\n${fehler} Prüfung(en) fehlgeschlagen` : "\nalles grün");
process.exit(fehler ? 1 : 0);
