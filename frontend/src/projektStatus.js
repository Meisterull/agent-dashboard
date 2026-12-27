// Status der Projekt-Terminals (27.12.2026, app/projektstatus.py): EIN Abruf
// für das ganze Dashboard, alle 5 s, nur solange die Seite sichtbar ist.
// Kopfleiste (Abzeichen „n warten“), Tab-Punkte und der Projekt-Wähler lesen
// denselben Stand über useProjektStatus().
import { useSyncExternalStore } from "react";
import { getProjektStatus } from "./api";

const TAKT = 5000;
let stand = { status: {}, geladen: false };
const hoerer = new Set();
let takt = null;

function setze(neu) {
  stand = neu;
  hoerer.forEach((f) => f());
}

function laden() {
  if (document.hidden) return;
  getProjektStatus()
    .then((d) => setze({ status: d.status || {}, geladen: true }))
    .catch(() => {});
}

function abonnieren(f) {
  hoerer.add(f);
  if (!takt) {
    laden();
    takt = setInterval(laden, TAKT);
    document.addEventListener("visibilitychange", laden);
  }
  return () => {
    hoerer.delete(f);
    if (!hoerer.size && takt) {
      clearInterval(takt);
      takt = null;
      document.removeEventListener("visibilitychange", laden);
    }
  };
}

export function useProjektStatus() {
  return useSyncExternalStore(abonnieren, () => stand);
}

/** Status eines Projekts: {zustand, text, seit} oder null. */
export function statusVon(s, verbindung, projekt) {
  return s.status?.[verbindung]?.[projekt] || null;
}

/** Alle wartenden Projekte, je Maschine nur einmal (gleicher Projektname auf
 *  zwei Verbindungsnamen desselben Rechners = eine Sitzung). */
export function wartende(s) {
  const gesehen = new Set();
  const out = [];
  for (const [verbindung, liste] of Object.entries(s.status || {}))
    for (const [projekt, e] of Object.entries(liste))
      if (e.zustand === "wartet" && !gesehen.has(projekt + "\u0000" + e.text)) {
        gesehen.add(projekt + "\u0000" + e.text);
        out.push({ verbindung, projekt, ...e });
      }
  return out.sort((a, b) => a.seit - b.seit);
}

// Farben je Zustand — Punkt am Tab und in der Liste
export const STATUS_FARBE = {
  arbeitet: "bg-amber-400 animate-pulse",
  wartet: "bg-rose-500 animate-pulse",
  frei: "bg-emerald-500",
  aus: "bg-slate-400",
};

export const STATUS_TEXT = {
  arbeitet: "arbeitet",
  wartet: "wartet auf dich",
  frei: "frei",
  aus: "kein Claude",
};
