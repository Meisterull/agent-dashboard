// Reasoning-Stufe (`effort:`) im Frontmatter einer Rollen-Datei lesen und
// setzen (Issue #72). Der Rollen-Dialog bearbeitet den Dateitext als Ganzes;
// der Stufen-Schalter darüber ändert nur diese eine Zeile und lässt alles
// andere — Kommentare, Reihenfolge, Prompt — unangetastet.
// Reines Modul, geprüft in tests/test_rollentext.mjs.

export const EFFORT_STUFEN = ["low", "medium", "high", "xhigh", "max"];

const KOPF = /^---[ \t]*\n([\s\S]*?)\n?---[ \t]*(?:\n|$)/;
const ZEILE = /^effort:[ \t]*["']?([A-Za-z]+)["']?[ \t]*(?:#.*)?$/m;

/** Stufe aus dem Frontmatter, oder null (keine / unbekannte / auskommentiert). */
export function effortAusText(text) {
  const m = KOPF.exec(text || "");
  if (!m) return null;
  const z = ZEILE.exec(m[1]);
  const stufe = z ? z[1].toLowerCase() : null;
  return EFFORT_STUFEN.includes(stufe) ? stufe : null;
}

/** Stufe setzen (oder mit null entfernen). Ohne Frontmatter wird eines angelegt. */
export function setzeEffort(text, stufe) {
  text = text || "";
  const zeile = EFFORT_STUFEN.includes(stufe) ? `effort: ${stufe}` : null;
  const m = KOPF.exec(text);
  if (!m) return zeile ? `---\n${zeile}\n---\n${text}` : text;
  let kopf = m[1];
  if (/^effort:.*$/m.test(kopf)) {
    kopf = zeile
      ? kopf.replace(/^effort:.*$/m, zeile)
      : kopf.replace(/^effort:.*(?:\n|$)/m, "").replace(/\n$/, "");
  } else if (zeile) {
    kopf = kopf ? `${kopf}\n${zeile}` : zeile;
  }
  return `---\n${kopf}${kopf ? "\n" : ""}---\n${text.slice(m[0].length)}`;
}
