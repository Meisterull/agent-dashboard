// Links im Terminal (20.12.2026). xterm kennt ohne Zusatz keine Links in der
// Ausgabe — am Handy ließ sich keine Adresse antippen. Hier steht, wie wir die
// Adresse unter einer Zelle finden; rein rechnerisch (tests/test_link.mjs).
//
// Lange Adressen stehen selten in einer Zeile: xterm bricht am Rand um
// (isWrapped), und eine TUI wie Claude Code bricht SELBST um — harter
// Zeilenwechsel plus Einrückung, für xterm zwei getrennte Zeilen. Beides
// setzen wir wieder zusammen; die Regel für den zweiten Fall ist dieselbe wie
// beim Kopieren (termKopie.js): die Zeile reicht bis an den Rand und endet
// mitten in einer Adresse.

// Adresse: http(s):// oder www., bis zum nächsten Leerzeichen bzw. Zeichen,
// das in keiner Adresse vorkommt (Rahmen │, Anführungszeichen, spitze Klammern).
const ADRESSE = /(?:https?:\/\/|www\.)[^\s<>"'`│┃]+/gi;
const OFFEN = /(?:https?:\/\/|www\.)[^\s<>"'`│┃]*$/i;
// Beginnt die Folgezeile so, ist sie ein neuer Punkt — kein Rest der Adresse.
const NEUER_PUNKT = /^(?:[-*•●○◦▪⎿>#$❯│|]|\d+[.)])(?:\s|$)/;
const RAND = 2; // so viele Spalten lässt eine TUI am rechten Rand gern frei
const HOECHSTENS = 8; // Zeilen je Adresse

/** Satzzeichen am Ende gehören nicht zur Adresse; „)" nur, wenn sie offen war. */
export function adresseSaeubern(url) {
  let u = url;
  for (;;) {
    const letzt = u.slice(-1);
    if (/[.,;:!?'"*_]/.test(letzt)) u = u.slice(0, -1);
    else if (letzt === ")" && (u.match(/\(/g) || []).length < (u.match(/\)/g) || []).length) u = u.slice(0, -1);
    else if (letzt === "]" && (u.match(/\[/g) || []).length < (u.match(/\]/g) || []).length) u = u.slice(0, -1);
    else return u;
  }
}

/** Was der Browser öffnen soll (www. → https://). */
export const oeffenbar = (url) => (/^www\./i.test(url) ? "https://" + url : url);

/**
 * Zeile `r` des Puffers als { text, spalten: [Spalte je Zeichen], umbrochen }.
 * Breite Zeichen (Emoji, CJK) belegen zwei Zellen — darum die Spaltenliste.
 */
export function zeileLesen(buf, r) {
  const line = buf.getLine(r);
  if (!line) return null;
  let text = "";
  const spalten = [];
  for (let x = 0; x < line.length; x++) {
    const zelle = line.getCell(x);
    if (!zelle || zelle.getWidth() === 0) continue; // zweite Hälfte eines breiten Zeichens
    const ch = zelle.getChars() || " ";
    for (let i = 0; i < ch.length; i++) spalten.push(x);
    text += ch;
  }
  const ohneEnde = text.replace(/\s+$/, "");
  return { text: ohneEnde, spalten: spalten.slice(0, ohneEnde.length), umbrochen: line.isWrapped };
}

// Kette ab Zeile `s`: Teile { r, ab (Zeichenindex in der Zeile), von (Index im Ganzen) }.
function kette(lesen, s, spaltenZahl) {
  const erste = lesen(s);
  if (!erste) return null;
  const teile = [{ r: s, ab: 0, von: 0, z: erste }];
  let ganz = erste.text;
  for (let r = s + 1; r < s + HOECHSTENS; r++) {
    const z = lesen(r);
    if (!z) break;
    const davor = teile[teile.length - 1].z;
    if (z.umbrochen) {
      teile.push({ r, ab: 0, von: ganz.length, z });
      ganz += z.text;
      continue;
    }
    // von der TUI umbrochen: Vorzeile bis an den Rand, mitten in einer Adresse
    const randSpalte = davor.spalten.length ? davor.spalten[davor.spalten.length - 1] + 1 : 0;
    const kern = z.text.trimStart();
    if (
      spaltenZahl > 0 &&
      randSpalte >= spaltenZahl - RAND &&
      OFFEN.test(ganz) &&
      kern &&
      !NEUER_PUNKT.test(kern)
    ) {
      const ab = z.text.length - kern.length;
      teile.push({ r, ab, von: ganz.length, z });
      ganz += kern;
      continue;
    }
    break;
  }
  return { teile, ganz };
}

function adressenIn(ganz) {
  const raus = [];
  for (const m of ganz.matchAll(ADRESSE)) {
    const url = adresseSaeubern(m[0]);
    if (url.length > "https://".length - 1) raus.push({ url, von: m.index, bis: m.index + url.length });
  }
  return raus;
}

// Kette, die Zeile `zeile` enthält — die früheste, die bis zu ihr reicht.
function ketteMit(lesen, zeile, spaltenZahl) {
  for (let s = Math.max(0, zeile - HOECHSTENS + 1); s <= zeile; s++) {
    const k = kette(lesen, s, spaltenZahl);
    if (k && k.teile.some((t) => t.r === zeile)) return k;
  }
  return null;
}

/**
 * Adresse an Zeile `zeile`, Spalte `spalte` (beide ab 0) — oder null.
 * `lesen(r)` liefert zeileLesen(buf, r) (Tests: nachgebaut).
 */
export function linkAn(lesen, zeile, spalte, spaltenZahl) {
  const k = ketteMit(lesen, zeile, spaltenZahl);
  if (!k) return null;
  const teil = k.teile.find((t) => t.r === zeile);
  // Zeichen an der Spalte (bzw. das letzte davor — ein breites Zeichen)
  let i = -1;
  teil.z.spalten.forEach((x, j) => {
    if (x <= spalte) i = j;
  });
  if (i < teil.ab) return null;
  const pos = teil.von + (i - teil.ab);
  const treffer = adressenIn(k.ganz).find((a) => pos >= a.von && pos < a.bis);
  return treffer ? treffer.url : null;
}

/**
 * Alle Adressen, die Zeile `zeile` berühren, als xterm-Bereiche
 * ({ url, start: {x, y}, end: {x, y} }, 1-basiert, Ende einschließlich).
 */
export function linksInZeile(lesen, zeile, spaltenZahl) {
  const k = ketteMit(lesen, zeile, spaltenZahl);
  if (!k) return [];
  const stelle = (pos) => {
    let t = k.teile[0];
    for (const x of k.teile) if (x.von <= pos) t = x;
    return { x: t.z.spalten[t.ab + (pos - t.von)] + 1, y: t.r + 1 };
  };
  return adressenIn(k.ganz)
    .map((a) => ({ url: a.url, start: stelle(a.von), end: stelle(a.bis - 1) }))
    .filter((l) => l.start.y <= zeile + 1 && l.end.y >= zeile + 1);
}
