// Maus im Terminal: wer bekommt sie — die App oder die Auswahl? (Issue #68)
//
// Schaltet eine TUI Maus-Reporting ein (tmux mit `mouse on`, Claude Code),
// gehören Klicks, Ziehen und Mausrad der App; xterm.js stellt dafür seinen
// Auswahl-Dienst ab. Markieren ging dann nur noch mit Shift+Ziehen oder im
// Kopier-Modus. In Projekt-Terminals ist das der Dauerzustand, weil das
// Dashboard dort selbst `tmux set-option mouse on` setzt.
//
// Der Schalter hier hält die Maus auf Wunsch zurück („Markieren"): die
// Maus-Anforderungen der App werden am Parser abgefangen, bevor xterm sie
// ausführt. xterm setzt dann kein `enable-mouse-events`, Ziehen markiert ganz
// normal, Strg+C kopiert. Die App merkt davon nichts — sie bekommt nur keine
// Maus-Ereignisse. Gemerkt wird, was sie eingeschaltet haben WILL: beim
// Zurückschalten auf „App" wird genau das wieder eingespielt, ohne dass der
// Tab neu verbinden oder die App neu zeichnen muss.
//
// Steckt in einem eigenen Modul, damit Node-Test (tests/test_maus.mjs) und
// Browser-Prüfstand (tests/test_maus_browser.cjs) denselben Code prüfen.
import { lsGet, lsSet } from "./speicher.js";

// Die Protokolle, die Maus-Ereignisse EINSCHALTEN (X10, Klick, Ziehen, jede
// Bewegung). Die Kodierungen (1005/1006/1015/1016) bleiben bei xterm: ohne
// Protokoll bewirken sie nichts, und so stimmen sie beim Zurückschalten noch.
export const MAUS_PROTOKOLLE = [9, 1000, 1002, 1003];
// Kennzahl in UNSEREN eigenen Folgen (kein echter DEC-Modus, xterm übergeht
// ihn): an ihr erkennt der Abfänger, was er durchlassen muss.
const EIGEN = 31337;

export const LS_HINWEIS = "term.mausHinweis"; // aus | kurz | immer
export const LS_STANDARD = "term.mausStandard"; // app | markieren
export const HINWEIS_STUFEN = ["aus", "kurz", "immer"];
export const HINWEIS_KURZ_MS = 4000;
// Feuert am window, wenn eine der beiden Einstellungen geändert wurde — alle
// offenen Terminals dieses Geräts ziehen sofort nach.
export const EREIGNIS = "term:maus-einstellung";

const melde = () => {
  if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent(EREIGNIS));
};

/** Stufe des Hinweises „App steuert die Maus": aus | kurz (Standard) | immer. */
export function hinweisStufe() {
  const v = lsGet(LS_HINWEIS);
  return HINWEIS_STUFEN.includes(v) ? v : "kurz";
}

export function setzeHinweisStufe(stufe) {
  if (!HINWEIS_STUFEN.includes(stufe)) return;
  lsSet(LS_HINWEIS, stufe);
  melde();
}

/** Womit neue Terminals starten: "app" (Standard) | "markieren". */
export function mausStandard() {
  return lsGet(LS_STANDARD) === "markieren" ? "markieren" : "app";
}

export function setzeMausStandard(modus) {
  lsSet(LS_STANDARD, modus === "markieren" ? "markieren" : "app");
  melde();
}

const flach = (params) =>
  (Array.isArray(params) ? params : params.toArray()).flat().map(Number);

const folge = (modi, an) => `\x1b[?${[EIGEN, ...modi].join(";")}${an ? "h" : "l"}`;

/**
 * Hängt den Schalter an ein xterm. `modus` = "app" | "markieren".
 *   onWunsch(will)   die App hat Maus-Reporting ein- bzw. ausgeschaltet
 *   onRadGesperrt({finger})  im Alternativpuffer gedreht/gewischt, während die
 *                    Maus zurückgehalten wird — zum Blättern taugt dann nur
 *                    der Kopier-Modus
 *   radZeilen        so viele Zeilen blättert die App je Rad-Meldung (tmux: 5,
 *                    siehe radDrossel) — 1 = nichts drosseln
 */
export function mausSchalter(term, { modus = "app", onWunsch, onRadGesperrt, radZeilen = 1 } = {}) {
  let aktuell = modus === "markieren" ? "markieren" : "app";
  // Was die App eingeschaltet haben will — in der Reihenfolge des Einschaltens
  // (das zuletzt gesetzte Protokoll gilt).
  const gewollt = new Set();
  const wunsch = (vorher) => {
    if (vorher !== gewollt.size > 0) onWunsch?.(gewollt.size > 0);
  };
  const zurueckgehalten = () => aktuell === "markieren" && gewollt.size > 0;

  const behandle = (an) => (params) => {
    const p = flach(params);
    if (p.includes(EIGEN)) return false; // unsere eigene Folge: xterm führt sie aus
    const maus = p.filter((m) => MAUS_PROTOKOLLE.includes(m));
    if (!maus.length) return false;
    const vorher = gewollt.size > 0;
    for (const m of maus) {
      gewollt.delete(m);
      if (an) gewollt.add(m);
    }
    wunsch(vorher);
    // Ausschalten darf xterm immer selbst — auch wenn nie etwas an war.
    if (aktuell === "app" || !an) return false;
    if (maus.length === p.length) return true; // reine Maus-Folge: verschluckt
    // Gemischt (z. B. ?1000;1049h): der Rest muss in GENAU dieser Reihenfolge
    // wirken (Alternativpuffer vor dem folgenden Bildaufbau). Darum führt
    // xterm die Folge ganz aus — und die Maus geht gleich danach wieder aus.
    // Das Ausschalten kommt einen Schreibvorgang später; fürs Bild ist das
    // gleichgültig, die Maus-Modi zeichnen nichts.
    term.write(folge(MAUS_PROTOKOLLE, false));
    return false;
  };

  const vergessen = () => {
    // Voll- bzw. Soft-Reset setzt die Maus-Modi in xterm zurück
    const vorher = gewollt.size > 0;
    gewollt.clear();
    wunsch(vorher);
    return false;
  };

  const abraeumen = [
    term.parser.registerCsiHandler({ prefix: "?", final: "h" }, behandle(true)),
    term.parser.registerCsiHandler({ prefix: "?", final: "l" }, behandle(false)),
    term.parser.registerCsiHandler({ intermediates: "!", final: "p" }, vergessen),
    term.parser.registerEscHandler({ final: "c" }, vergessen),
  ];

  // Mausrad: hält der Schalter die Maus zurück, machte xterm im
  // Alternativpuffer (tmux, Claude-Code-Ansichten) aus dem Rad Pfeiltasten —
  // die blättern dort die Befehls-History durch statt den Verlauf.
  let zuletztGemeldet = 0;
  const drossel = radDrossel(term, radZeilen);
  term.attachCustomWheelEventHandler?.((ev) => {
    if (aktuell === "app" && gewollt.size > 0) return drossel(ev);
    if (!zurueckgehalten() || term.buffer.active.type !== "alternate") return true;
    const jetzt = Date.now();
    if (jetzt - zuletztGemeldet > 1000) {
      zuletztGemeldet = jetzt;
      // nicht vertrauenswürdig = von termScroll.js aus einer Wischgeste gebaut
      onRadGesperrt?.({ finger: ev.isTrusted === false });
    }
    return false;
  });

  return {
    modus: () => aktuell,
    appWillMaus: () => gewollt.size > 0,
    zurueckgehalten,
    setze(neu) {
      neu = neu === "markieren" ? "markieren" : "app";
      if (neu === aktuell) return;
      aktuell = neu;
      if (neu === "markieren") {
        // Was gerade aktiv ist, lokal ausschalten — geht nur an xterm, nicht
        // an die Shell; die App behält ihren Wunsch.
        term.write(folge(MAUS_PROTOKOLLE, false));
      } else if (gewollt.size) {
        term.write(folge([...gewollt], true));
      }
    },
    dispose() {
      for (const d of abraeumen) d?.dispose?.();
      term.attachCustomWheelEventHandler?.(() => true);
    },
  };
}

// Rad-Drossel für tmux (Projekt-Terminals, `mouse on`). xterm macht aus JEDEM
// wheel-Ereignis genau eine Maus-Meldung, egal wie weit gedreht wurde — und
// tmux blättert im Kopier-Modus je Meldung 5 Zeilen (`send -X -N 5 scroll-up`).
// Eine Mausrad-Raste (~100 px ≈ 6 Zeilen) passt dazu. Touchpad und Finger
// (termScroll.js: ein wheel je Zeile) liefern aber viele kleine Ereignisse:
// jede überschrittene Zeile wurde zu 5 Zeilen in tmux — der Verlauf schoss
// davon und ließ sich nicht sauber ansteuern. Hier wird der Weg in Zeilen
// aufsummiert und erst je `zeilen` Zeilen EINE Meldung durchgelassen; der
// Inhalt läuft damit so schnell wie Finger bzw. Touchpad.
//
// Ein Rad im Zeilen-/Seitenraster (Firefox-Raste, deltaMode ≠ Pixel) geht
// unverändert durch: eine Raste = eine Meldung, wie gewohnt. Die Meldungen
// erzeugt xterm aus eigenen Ereignissen (deltaMode Zeile, ±1) — so bleibt das
// Maus-Protokoll Sache von xterm. Gibt den Rad-Handler zurück (true = xterm
// darf, false = verschluckt).
export function radDrossel(term, zeilen = 1) {
  let summe = 0;
  let durchlassen = false;
  const zeilenHoehe = () => {
    const schirm = term.element?.querySelector?.(".xterm-screen");
    const h = schirm && term.rows ? schirm.clientHeight / term.rows : 0;
    return h > 0 ? h : 17;
  };
  return (ev) => {
    if (durchlassen || zeilen <= 1 || !ev.deltaY || ev.shiftKey) return true;
    if (ev.isTrusted !== false && ev.deltaMode !== 0) return true; // Raste
    const weg = ev.deltaMode === 0 ? ev.deltaY / zeilenHoehe() : ev.deltaY;
    if (Math.sign(weg) !== Math.sign(summe)) summe = 0; // Richtungswechsel
    summe += weg;
    const meldungen = Math.trunc(summe / zeilen);
    if (!meldungen) return false;
    summe -= meldungen * zeilen;
    const ziel = term.element;
    if (!ziel) return false;
    for (let i = 0; i < Math.abs(meldungen); i++) {
      durchlassen = true;
      try {
        ziel.dispatchEvent(
          new WheelEvent("wheel", {
            deltaY: Math.sign(meldungen),
            deltaMode: 1, // DOM_DELTA_LINE: xterm rechnet genau eine Zeile
            clientX: ev.clientX,
            clientY: ev.clientY,
            bubbles: true,
            cancelable: true,
          }),
        );
      } finally {
        durchlassen = false;
      }
    }
    return false;
  };
}

// Rechtsklick gehört dem Browser, nie der App. Mit Maus-Reporting (tmux
// `mouse on` in Projekt-Terminals) schickte xterm den Klick an tmux, das
// daraufhin SEIN Pane-Menü öffnete — der über „Einfügen" im Browser-Menü
// eingefügte Text landete dann als Tastendrücke in diesem Menü (h/v teilen
// das Fenster, X schließt es) statt in Claude Code. Abgefangen in der
// Capture-Phase am Container, bevor xterms mousedown-Listener ihn sieht; das
// contextmenu-Ereignis bleibt unberührt — xterm legt sein Textfeld weiter
// unter den Zeiger, und „Einfügen" geht ans Terminal. Den mouseup schickt
// xterm nur nach einem weitergereichten mousedown. Gibt das Abräumen zurück.
export function rechtsklickFuerBrowser(container) {
  const fang = (e) => {
    if (e.button === 2) e.stopPropagation();
  };
  container.addEventListener("mousedown", fang, true);
  return () => container.removeEventListener("mousedown", fang, true);
}
