// Maus zurückhalten im Terminal (src/termMaus.js, Issue #68): die Logik des
// Abfängers gegen ein nachgebautes xterm. Reines Node:  node tests/test_maus.mjs
// (Das echte xterm prüft tests/test_maus_browser.cjs im Prüfstand.)

import { MAUS_PROTOKOLLE, hinweisStufe, mausSchalter, mausStandard, radDrossel } from "../src/termMaus.js";

let fehler = 0;
const pruefe = (was, ist, soll) => {
  const ok = JSON.stringify(ist) === JSON.stringify(soll);
  if (!ok) fehler++;
  console.log(`  ${ok ? "✓" : "✗"} ${was}${ok ? "" : `  ${JSON.stringify(ist)} statt ${JSON.stringify(soll)}`}`);
};

// Nachgebautes xterm: führt DECSET/DECRST der Maus-Protokolle so aus wie das
// echte (zuletzt gesetztes Protokoll gilt), merkt den Alternativpuffer und
// spielt term.write() zeitversetzt nach — wie der Schreibpuffer von xterm.
function doppel() {
  const handler = { h: [], l: [], p: [], c: [] };
  const t = {
    aktiv: new Set(), alt: false, warteschlange: [], rad: null,
    buffer: { active: { get type() { return t.alt ? "alternate" : "normal"; } } },
    parser: {
      registerCsiHandler: (id, fn) => (handler[id.final].push(fn), { dispose() {} }),
      registerEscHandler: (id, fn) => (handler[id.final].push(fn), { dispose() {} }),
    },
    attachCustomWheelEventHandler: (fn) => (t.rad = fn),
    write: (daten) => t.warteschlange.push(daten),
    // Eine Folge „von der App": erst unsere Handler, dann xterm selbst
    empfange(folge) {
      const m = /^\x1b\[\?([\d;]+)([hl])$/.exec(folge);
      if (!m) {
        if (folge === "\x1bc") handler.c.forEach((fn) => fn());
        t.aktiv.clear();
        return;
      }
      const params = m[1].split(";").map(Number);
      const an = m[2] === "h";
      if (handler[m[2]].some((fn) => fn(params) === true)) return; // verschluckt
      for (const p of params) {
        if (p === 1049) t.alt = an;
        if (MAUS_PROTOKOLLE.includes(p)) an ? t.aktiv.add(p) : t.aktiv.delete(p);
      }
    },
    leeren() { while (t.warteschlange.length) t.empfange(t.warteschlange.shift()); },
    get mausAn() { return t.aktiv.size > 0; },
  };
  return t;
}

console.log("Einstellungen (ohne localStorage = Standard):");
pruefe("Hinweis-Stufe", hinweisStufe(), "kurz");
pruefe("Maus in neuen Terminals", mausStandard(), "app");

console.log("Modus App (xterm-Standard):");
{
  const t = doppel(); const wunsch = [];
  const m = mausSchalter(t, { onWunsch: (w) => wunsch.push(w) });
  t.empfange("\x1b[?1000h"); t.empfange("\x1b[?1006h");
  pruefe("Maus geht an die App", t.mausAn, true);
  pruefe("Wunsch der App gemeldet", wunsch, [true]);
  pruefe("nichts zurückgehalten", m.zurueckgehalten(), false);
  t.empfange("\x1b[?1000l");
  pruefe("…und wieder aus", [t.mausAn, wunsch], [false, [true, false]]);
}

console.log("Modus Markieren:");
{
  const t = doppel();
  const m = mausSchalter(t, { modus: "markieren" });
  t.empfange("\x1b[?1000h"); t.empfange("\x1b[?1002h"); t.empfange("\x1b[?1006h");
  t.leeren();
  pruefe("Maus-Anforderung wird verschluckt", t.mausAn, false);
  pruefe("gemerkt, dass die App sie wollte", [m.appWillMaus(), m.zurueckgehalten()], [true, true]);
  // gemischte Folge: der Alternativpuffer muss SOFORT wirken, die Maus bleibt aus
  const g = doppel();
  mausSchalter(g, { modus: "markieren" });
  g.empfange("\x1b[?1000;1049h");
  pruefe("?1000;1049h schaltet den Alternativpuffer in der Folge selbst", g.alt, true);
  g.leeren();
  pruefe("…und die Maus ist danach wieder aus", g.mausAn, false);
  g.empfange("\x1b[?1049;1000l");
  pruefe("Ausschalten geht durch", [g.alt, g.mausAn], [false, false]);
}

console.log("Umschalten im laufenden Betrieb:");
{
  const t = doppel();
  const m = mausSchalter(t, { modus: "app" });
  t.empfange("\x1b[?1000h"); t.empfange("\x1b[?1002h");
  m.setze("markieren"); t.leeren();
  pruefe("App → Markieren schaltet die aktive Maus lokal aus", t.mausAn, false);
  pruefe("der Wunsch der App bleibt gemerkt", m.appWillMaus(), true);
  m.setze("app"); t.leeren();
  pruefe("Markieren → App spielt genau das Gewollte wieder ein", [...t.aktiv], [1000, 1002]);
  t.empfange("\x1b[?1002l"); m.setze("markieren"); t.leeren(); m.setze("app"); t.leeren();
  pruefe("inzwischen Abgeschaltetes kommt nicht zurück", [...t.aktiv], [1000]);
  m.setze("markieren"); t.leeren();
  t.empfange("\x1bc");
  pruefe("Voll-Reset vergisst den Wunsch", [m.appWillMaus(), m.zurueckgehalten()], [false, false]);
  m.setze("app"); t.leeren();
  pruefe("…dann wird auch nichts eingespielt", t.mausAn, false);
}

console.log("Mausrad:");
{
  const t = doppel(); const gesperrt = [];
  const m = mausSchalter(t, { modus: "markieren", onRadGesperrt: (i) => gesperrt.push(i.finger) });
  pruefe("ohne Maus-Wunsch bleibt das Rad bei xterm", t.rad({ isTrusted: true }), true);
  t.empfange("\x1b[?1000h");
  pruefe("Normalpuffer: Rad blättert im xterm-Verlauf", t.rad({ isTrusted: true }), true);
  t.empfange("\x1b[?1049h");
  pruefe("Alternativpuffer + zurückgehalten: keine Pfeiltasten in die App", t.rad({ isTrusted: true }), false);
  pruefe("gemeldet (echtes Rad)", gesperrt, [false]);
  t.rad({ isTrusted: true });
  pruefe("nicht bei jedem Rastschritt neu gemeldet", gesperrt.length, 1);
  m.setze("app"); t.leeren();
  pruefe("Modus App: das Rad gehört wieder der App", t.rad({ isTrusted: true }), true);
}

console.log("Rad-Drossel für tmux (Projekt-Terminal, 5 Zeilen je Meldung):");
{
  // Node kennt kein WheelEvent — so viel wie radDrossel braucht
  globalThis.WheelEvent ??= class { constructor(typ, init) { Object.assign(this, init, { type: typ, isTrusted: false }); } };
  const meldungen = [];
  let rad;
  const term = {
    rows: 10,
    element: {
      querySelector: () => ({ clientHeight: 200 }), // 20 px je Zeile
      // xterm: der Handler sieht das Ereignis zuerst; true = es wird zur Meldung
      dispatchEvent: (ev) => { if (rad(ev)) meldungen.push(Math.sign(ev.deltaY)); },
    },
  };
  rad = radDrossel(term, 5);
  const finger = (dy) => rad({ isTrusted: false, deltaMode: 1, deltaY: dy });
  for (let i = 0; i < 4; i++) finger(-1);
  pruefe("Finger: 4 Zeilen → noch keine Meldung", meldungen, []);
  finger(-1);
  pruefe("…die 5. Zeile → genau EINE Meldung nach oben", meldungen, [-1]);
  meldungen.length = 0;
  for (let i = 0; i < 20; i++) rad({ isTrusted: true, deltaMode: 0, deltaY: 5 }); // Touchpad: 100 px = 5 Zeilen
  pruefe("Touchpad: 100 px in 5-px-Schritten → eine Meldung nach unten", meldungen, [1]);
  meldungen.length = 0;
  rad({ isTrusted: true, deltaMode: 0, deltaY: 30 }); // 1,5 Zeilen Rest Richtung unten …
  for (let i = 0; i < 5; i++) finger(-1); // … verfällt beim Richtungswechsel
  pruefe("Richtungswechsel verwirft den Rest", meldungen, [-1]);
  meldungen.length = 0;
  rad({ isTrusted: true, deltaMode: 0, deltaY: 400 }); // 20 Zeilen auf einmal
  pruefe("großer Sprung → so viele Meldungen, wie er Zeilen hat", meldungen, [1, 1, 1, 1]);
  pruefe("Mausrad im Zeilenraster (Firefox) geht unverändert durch", rad({ isTrusted: true, deltaMode: 1, deltaY: 3 }), true);
  pruefe("Shift+Rad bleibt bei xterm", rad({ isTrusted: true, deltaMode: 0, deltaY: 5, shiftKey: true }), true);
  pruefe("ohne Drossel (1 Zeile) läuft alles durch", radDrossel(term, 1)({ isTrusted: false, deltaMode: 1, deltaY: 1 }), true);
  // Im Schalter greift die Drossel nur, solange die App die Maus hat
  const t = doppel();
  t.element = term.element;
  t.rows = 10;
  mausSchalter(t, { radZeilen: 5 });
  rad = t.rad;
  pruefe("Schalter: ohne Maus-Wunsch der App keine Drossel", t.rad({ isTrusted: false, deltaMode: 1, deltaY: -1 }), true);
  t.empfange("\x1b[?1000h");
  pruefe("Schalter: App hat die Maus → gedrosselt", t.rad({ isTrusted: false, deltaMode: 1, deltaY: -1 }), false);
}

console.log(fehler ? `\n${fehler} Prüfung(en) fehlgeschlagen` : "\nalles grün");
process.exit(fehler ? 1 : 0);
