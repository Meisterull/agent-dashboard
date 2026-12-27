// Offene Rückfragen AN DEN MENSCHEN (fuer_mensch) als gemeinsamer Stand für
// Kopfleiste (⏳-Zahl) und Sammelstelle (27.12.2026). Abruf alle 10 s,
// sofort bei „live:mailbox“, nur bei sichtbarer Seite.
import { useSyncExternalStore } from "react";
import { getQuestions } from "./api";

let stand = { fragen: [], geladen: false };
const hoerer = new Set();
let takt = null;

export function fragenLaden() {
  if (document.hidden) return;
  getQuestions()
    .then((d) => {
      stand = { fragen: (d.questions || []).filter((q) => q.fuer_mensch), geladen: true };
      hoerer.forEach((f) => f());
    })
    .catch(() => {});
}

function abonnieren(f) {
  hoerer.add(f);
  if (!takt) {
    fragenLaden();
    takt = setInterval(fragenLaden, 10000);
    document.addEventListener("visibilitychange", fragenLaden);
    window.addEventListener("live:mailbox", fragenLaden);
  }
  return () => {
    hoerer.delete(f);
    if (!hoerer.size && takt) {
      clearInterval(takt);
      takt = null;
      document.removeEventListener("visibilitychange", fragenLaden);
      window.removeEventListener("live:mailbox", fragenLaden);
    }
  };
}

export function useOffeneFragen() {
  return useSyncExternalStore(abonnieren, () => stand);
}
