// Links im Terminal finden (termLink.js) — rein rechnerisch, ohne Browser.
// node tests/test_link.mjs
import assert from "node:assert/strict";
import { linkAn, linksInZeile, adresseSaeubern, oeffenbar } from "../src/termLink.js";

let n = 0;
const fall = (name, fn) => {
  fn();
  n++;
  console.log("✓", name);
};

// Bildschirm nachbauen: Zeilen als Text, "↩" am Anfang = von xterm umbrochen
const schirm = (zeilen) => (r) => {
  if (r < 0 || r >= zeilen.length) return null;
  const roh = zeilen[r];
  const umbrochen = roh.startsWith("↩");
  const text = (umbrochen ? roh.slice(1) : roh).replace(/\s+$/, "");
  return { text, spalten: [...text].map((_, i) => i), umbrochen };
};

fall("einfache Adresse, Tipp mittendrin und daneben", () => {
  const l = schirm(["Siehe https://example.com/pfad?a=1 für mehr"]);
  assert.equal(linkAn(l, 0, 6, 80), "https://example.com/pfad?a=1");
  assert.equal(linkAn(l, 0, 33, 80), "https://example.com/pfad?a=1");
  assert.equal(linkAn(l, 0, 3, 80), null);
  assert.equal(linkAn(l, 0, 36, 80), null);
});

fall("Satzzeichen am Ende, Klammern", () => {
  assert.equal(adresseSaeubern("https://x.de/a."), "https://x.de/a");
  assert.equal(adresseSaeubern("https://x.de/a),"), "https://x.de/a");
  assert.equal(adresseSaeubern("https://de.wikipedia.org/wiki/Tau_(Physik)"), "https://de.wikipedia.org/wiki/Tau_(Physik)");
  const l = schirm(["(siehe https://x.de/seite)."]);
  assert.equal(linkAn(l, 0, 10, 80), "https://x.de/seite");
  assert.equal(linkAn(l, 0, 26, 80), null); // die schließende Klammer gehört nicht dazu
});

fall("www. bekommt https://", () => {
  const l = schirm(["auf www.example.org nachsehen"]);
  assert.equal(linkAn(l, 0, 6, 80), "www.example.org");
  assert.equal(oeffenbar("www.example.org"), "https://www.example.org");
  assert.equal(oeffenbar("http://a.de"), "http://a.de");
});

fall("nur http(s) — kein javascript:, kein file:", () => {
  const l = schirm(["javascript:alert(1) file:///etc/passwd ftp://x"]);
  for (let x = 0; x < 45; x++) assert.equal(linkAn(l, 0, x, 80), null);
});

fall("von xterm umbrochen (isWrapped)", () => {
  const l = schirm(["Link: https://example.com/sehr/lang", "↩e/adresse/ende und Text"]);
  const url = "https://example.com/sehr/lange/adresse/ende";
  assert.equal(linkAn(l, 0, 10, 35), url);
  assert.equal(linkAn(l, 1, 3, 35), url);
  assert.equal(linkAn(l, 1, 22, 35), null);
});

fall("von Claude Code umbrochen: harter Wechsel + Einrückung", () => {
  // 40 Spalten; erste Zeile reicht bis an den Rand
  const l = schirm([
    "⏺ Der PR: https://github.com/beispiel/re",
    "  po/pull/123 ist offen.",
    "",
  ]);
  const url = "https://github.com/beispiel/repo/pull/123";
  assert.equal(linkAn(l, 0, 15, 40), url);
  assert.equal(linkAn(l, 1, 4, 40), url);
  assert.equal(linkAn(l, 1, 1, 40), null); // Einrückung
  assert.equal(linkAn(l, 1, 18, 40), null); // „offen."
});

fall("drei Zeilen lang, Tipp in der mittleren", () => {
  const l = schirm([
    "  https://example.com/aaaaaaaaaaaaaaaaaaa",
    "  bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
    "  cccc fertig",
  ]);
  const url = "https://example.com/" + "a".repeat(19) + "b".repeat(38) + "cccc";
  assert.equal(linkAn(l, 1, 10, 40), url);
  assert.equal(linkAn(l, 2, 3, 40), url);
});

fall("nicht zusammensetzen: Zeile endet vor dem Rand / neuer Punkt", () => {
  const kurz = schirm(["https://a.de/x", "  weiter"]);
  assert.equal(linkAn(kurz, 0, 3, 40), "https://a.de/x");
  assert.equal(linkAn(kurz, 1, 3, 40), null);
  const punkt = schirm(["- https://example.com/eins/zwei/drei/vier", "- zweiter Punkt"]);
  assert.equal(linkAn(punkt, 0, 5, 40), "https://example.com/eins/zwei/drei/vier");
  assert.equal(linkAn(punkt, 1, 3, 40), null);
});

fall("breite Zeichen davor verschieben die Spalte", () => {
  // „🚀" belegt 2 Zellen und ist in JS zwei UTF-16-Einheiten → zeileLesen
  // schreibt die Spalte je Einheit; die Adresse beginnt in Spalte 3
  const z = { text: "🚀 https://a.de", spalten: [0, 0, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15], umbrochen: false };
  const lesen2 = (r) => (r === 0 ? z : null);
  assert.equal(linkAn(lesen2, 0, 3, 80), "https://a.de");
  assert.equal(linkAn(lesen2, 0, 1, 80), null);
});

fall("Bereiche für xterm (PC: unterstreichen, klicken)", () => {
  const l = schirm(["⏺ Der PR: https://github.com/beispiel/re", "  po/pull/123 ist offen."]);
  const [a] = linksInZeile(l, 0, 40);
  assert.equal(a.url, "https://github.com/beispiel/repo/pull/123");
  assert.deepEqual(a.start, { x: 11, y: 1 });
  assert.deepEqual(a.end, { x: 13, y: 2 });
  assert.equal(linksInZeile(l, 1, 40)[0].url, a.url);
  const zwei = schirm(["http://a.de und https://b.de/x"]);
  assert.deepEqual(linksInZeile(zwei, 0, 80).map((x) => [x.url, x.start.x, x.end.x]), [
    ["http://a.de", 1, 11],
    ["https://b.de/x", 17, 30],
  ]);
});

console.log(`\nalle ${n} Fälle grün`);
