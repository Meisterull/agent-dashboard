// Stufen-Schalter im Rollen-Dialog (src/rollenText.js, Issue #72): die
// `effort:`-Zeile im Frontmatter lesen/setzen, ohne den Rest anzufassen.
// Reines Node:  node tests/test_rollentext.mjs
import { effortAusText, setzeEffort } from "../src/rollenText.js";

let fehler = 0;
const pruefe = (was, ist, soll) => {
  const ok = ist === soll;
  if (!ok) fehler++;
  console.log(`  ${ok ? "✓" : "✗"} ${was}${ok ? "" : `  ${JSON.stringify(ist)} statt ${JSON.stringify(soll)}`}`);
};

const rolle = "---\nbeschreibung: Doku\n# allowed_tools: []\nmodel: sonnet\n---\n\nDu schreibst Doku.\n";

console.log("Lesen:");
pruefe("keine Stufe gesetzt", effortAusText(rolle), null);
pruefe("Stufe aus dem Kopf", effortAusText("---\neffort: high\n---\nPrompt"), "high");
pruefe("Anführungszeichen und Kommentar", effortAusText('---\neffort: "MAX"  # teuer\n---\n'), "max");
pruefe("auskommentiert zählt nicht", effortAusText("---\n# effort: high\n---\n"), null);
pruefe("unbekannte Stufe zählt nicht", effortAusText("---\neffort: ultra\n---\n"), null);
pruefe("effort im Prompt (kein Kopf) zählt nicht", effortAusText("effort: high\nText"), null);

console.log("Setzen:");
const mit = setzeEffort(rolle, "medium");
pruefe("hängt die Zeile an den Kopf", mit, "---\nbeschreibung: Doku\n# allowed_tools: []\nmodel: sonnet\neffort: medium\n---\n\nDu schreibst Doku.\n");
pruefe("ersetzt eine vorhandene Zeile", setzeEffort(mit, "max"), mit.replace("effort: medium", "effort: max"));
pruefe("entfernt sie wieder — der Rest bleibt byte-gleich", setzeEffort(mit, null), rolle);
pruefe("Datei ohne Kopf bekommt einen", setzeEffort("Nur Prompt.\n", "low"), "---\neffort: low\n---\nNur Prompt.\n");
pruefe("ohne Kopf und ohne Stufe: unverändert", setzeEffort("Nur Prompt.\n", null), "Nur Prompt.\n");
pruefe("unbekannte Stufe wird nicht geschrieben", setzeEffort(mit, "ultra"), rolle);
pruefe("Hin und zurück liest dasselbe", effortAusText(setzeEffort(rolle, "xhigh")), "xhigh");

console.log(fehler ? `\n${fehler} Prüfung(en) fehlgeschlagen` : "\nalles grün");
process.exit(fehler ? 1 : 0);
