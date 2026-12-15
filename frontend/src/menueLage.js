// Lage einer aufklappenden Liste (📁 Projekte im Terminal-Panel), fest am
// Bildschirm: links/rechts ins Bild geklemmt, Höhe bis zum Rand, bei zu wenig
// Platz darunter nach oben. knopf = getBoundingClientRect(), fenster = {w, h}.
export function menueLage(knopf, fenster, breite = 256) {
  const rand = 8;
  const w = Math.min(breite, fenster.w - 2 * rand);
  const left = Math.max(rand, Math.min(knopf.left, fenster.w - w - rand));
  const unten = fenster.h - knopf.bottom - rand;
  const oben = knopf.top - rand;
  // reicht der Platz darunter nicht (Knopf weit unten), nach oben aufklappen
  if (unten < 160 && oben > unten) {
    return { left, width: w, bottom: fenster.h - knopf.top + 4, maxHeight: oben - 4 };
  }
  return { left, width: w, top: knopf.bottom + 4, maxHeight: unten - 4 };
}
