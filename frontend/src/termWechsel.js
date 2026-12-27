// Quer wischen über dem Terminal = nächstes/voriges offenes Terminal
// (27.12.2026, Handy). Senkrechtes Wischen bleibt Blättern (termScroll.js):
// zählt nur ein klar waagerechter, zügiger Wisch mit EINEM Finger.

export const MIN_WEG = 60; // px quer
export const MAX_ZEIT = 700; // ms
export const STEIL = 0.5; // höchstens so viel senkrecht wie quer (× dx)

/** -1 = nach links gewischt (nächstes), 1 = nach rechts (voriges), 0 = nichts. */
export function wischRichtung(dx, dy, dt) {
  if (dt > MAX_ZEIT || Math.abs(dx) < MIN_WEG || Math.abs(dy) > Math.abs(dx) * STEIL) return 0;
  return dx < 0 ? -1 : 1;
}

/** Nachbar in der Liste der offenen Tabs, im Kreis. */
export function nachbar(liste, aktiv, richtung) {
  if (liste.length < 2 || !richtung) return null;
  const i = liste.indexOf(aktiv);
  if (i < 0) return liste[0];
  return liste[(i - richtung + liste.length) % liste.length];
}

/** Geste am Element anmelden; liefert die Abmeldung. Nur Touch, nur ein Finger. */
export function querWischen(el, onWisch) {
  if (!el) return () => {};
  let start = null;
  let finger = 0;
  const ab = (e) => {
    if (e.pointerType !== "touch") return;
    finger += 1;
    start = finger === 1 ? { x: e.clientX, y: e.clientY, t: e.timeStamp, id: e.pointerId } : null;
  };
  const auf = (e) => {
    if (e.pointerType !== "touch") return;
    finger = Math.max(0, finger - 1);
    if (!start || e.pointerId !== start.id) return;
    const r = wischRichtung(e.clientX - start.x, e.clientY - start.y, e.timeStamp - start.t);
    start = null;
    if (r) onWisch(r);
  };
  const weg = (e) => {
    if (e.pointerType !== "touch") return;
    finger = Math.max(0, finger - 1);
    start = null;
  };
  el.addEventListener("pointerdown", ab, true);
  el.addEventListener("pointerup", auf, true);
  el.addEventListener("pointercancel", weg, true);
  return () => {
    el.removeEventListener("pointerdown", ab, true);
    el.removeEventListener("pointerup", auf, true);
    el.removeEventListener("pointercancel", weg, true);
  };
}
