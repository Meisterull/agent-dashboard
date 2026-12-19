import { useState } from "react";
import { lsGet, lsSet } from "./speicher.js";

// Banner über der Arbeitsfläche (Rückfragen, Freigaben, Erinnerungen) —
// einklappbar (19.12.2026). Am Handy standen sie mit allen Einträgen
// ausgeklappt über dem Chat; bei mehreren war vom Chat nichts mehr zu sehen.
// Je Banner und Gerät gemerkt; ohne Eintrag am Handy (pointer: coarse) zu.
//
// Eingeklappt wird mit `hidden`, NICHT durch Aushängen: das Rückfragen-Banner
// hält halb getippte Antworten in ungesteuerten Inputs — mit dem DOM-Knoten
// wären sie weg.

export const banner_schluessel = (name) => `ui.bannerZu.${name}`;

export function anfangsZu(name) {
  const v = lsGet(banner_schluessel(name));
  if (v === "1" || v === "0") return v === "1";
  return typeof window !== "undefined" && !!window.matchMedia?.("(pointer: coarse)").matches;
}

/** [zu, umschalten] für das Banner `name`. */
export function useBannerKlappe(name) {
  const [zu, setZu] = useState(() => anfangsZu(name));
  const umschalten = () =>
    setZu((z) => {
      lsSet(banner_schluessel(name), z ? "0" : "1");
      return !z;
    });
  return [zu, umschalten];
}

// Aufgeklappt höchstens 35 % der Höhe, darin scrollbar — der Chat bleibt sichtbar.
export const BANNER_LISTE = "max-h-[35vh] overflow-y-auto overscroll-contain";
