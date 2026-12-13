// Bildschirm wachhalten (13.12.2026): Screen Wake Lock, solange das Dashboard
// sichtbar ist — am Handy läuft oft eine lange Claude-Antwort oder ein
// Automatik-Lauf, und der Bildschirm geht mitten im Mitlesen aus.
//
// Pro Gerät im localStorage `ui.wachhalten` ("an" | "aus"); ohne Eintrag gilt
// am Touch-Gerät AN, am PC AUS. Wirkt sofort, ohne Speichern.
//
// Der Browser gibt die Sperre von selbst wieder frei, sobald die Seite
// verborgen wird (Tab-Wechsel, Bildschirm aus, App im Hintergrund) — darum
// wird sie bei jeder Rückkehr (visibilitychange) neu angefordert. Braucht
// einen sicheren Kontext (https); fehlt die API (ältere Browser, Firefox vor
// 126, http), meldet `unterstuetzt()` false und der Schalter bleibt weg.
import { lsGet, lsSet } from "./speicher";

export const SCHLUESSEL = "ui.wachhalten";
export const EREIGNIS = "ui:wachhalten";

let sperre = null; // aktives WakeLockSentinel
let gestartet = false;
let fehler = null; // letzte Ablehnung (z. B. Energiesparmodus)
let laeuft = null; // laufende Anforderung — Tipp + visibilitychange gleichzeitig ergäben sonst zwei Sperren

export function unterstuetzt() {
  return typeof navigator !== "undefined" && !!navigator.wakeLock && window.isSecureContext !== false;
}

export function standardWert(grob = istTouch()) {
  return grob ? "an" : "aus";
}

function istTouch() {
  try {
    return window.matchMedia("(pointer: coarse)").matches;
  } catch {
    return false;
  }
}

export function istAn() {
  const w = lsGet(SCHLUESSEL);
  return (w === "an" || w === "aus" ? w : standardWert()) === "an";
}

export function aktiv() {
  return !!sperre && !sperre.released;
}

export function letzterFehler() {
  return fehler;
}

function melden() {
  window.dispatchEvent(new Event(EREIGNIS));
}

function anfordern() {
  if (!unterstuetzt() || !istAn() || document.visibilityState !== "visible" || aktiv()) return laeuft;
  if (!laeuft) laeuft = anfordernJetzt().finally(() => (laeuft = null));
  return laeuft;
}

async function anfordernJetzt() {
  try {
    const s = await navigator.wakeLock.request("screen");
    // Zwischen Anfordern und Zusage ausgeschaltet → gleich wieder freigeben.
    if (!istAn()) {
      s.release().catch(() => {});
      return;
    }
    sperre = s;
    fehler = null;
    s.addEventListener("release", () => {
      if (sperre === s) sperre = null;
      melden();
    });
  } catch (e) {
    // NotAllowedError: Akku-Sparmodus, fehlende Nutzergeste o. ä. — kein Absturz,
    // nur ein Hinweis im Schalter; beim nächsten Sichtbarwerden neuer Versuch.
    fehler = e?.name || String(e);
  }
  melden();
}

async function freigeben() {
  const s = sperre;
  sperre = null;
  if (s && !s.released) {
    try {
      await s.release();
    } catch {
      /* schon weg */
    }
  }
  melden();
}

export function setzeAn(an) {
  lsSet(SCHLUESSEL, an ? "an" : "aus");
  fehler = null;
  if (an) anfordern();
  else freigeben();
  melden();
}

// Einmal beim App-Start. Manche Browser verlangen für request() eine
// Nutzergeste — dann klappt es beim ersten Tipp (pointerdown, einmalig).
export function starteWachhalten() {
  if (gestartet || !unterstuetzt()) return () => {};
  gestartet = true;
  const sichtbar = () => {
    if (document.visibilityState === "visible") anfordern();
  };
  const tipp = () => {
    if (!aktiv()) anfordern();
  };
  document.addEventListener("visibilitychange", sichtbar);
  window.addEventListener("pointerdown", tipp, { capture: true });
  anfordern();
  return () => {
    gestartet = false;
    document.removeEventListener("visibilitychange", sichtbar);
    window.removeEventListener("pointerdown", tipp, { capture: true });
    freigeben();
  };
}
