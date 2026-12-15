import { lsGet, lsSet } from "./speicher.js";

// Wischen und Größenwechsel im Terminal (xterm) — die zwei Stellen, an denen
// xterm.js am Handy nicht das tut, was ein Finger erwartet.
//
// Beides steckt hier statt in Terminal.jsx, damit der Prüfstand genau diesen
// Code im Browser prüfen kann (frontend/tests/test_terminal_browser.cjs).

/** Zeilenhöhe in Pixeln, aus dem Scrollbereich gerechnet (keine interne API). */
function zeilenHoehe(term, el) {
  const zeilen = Math.max(1, term.buffer.active.length);
  const hoehe = el ? el.scrollHeight / zeilen : 0;
  return hoehe > 0 ? hoehe : 17;
}

// Schwung nach dem Loslassen (15.12.2026): seit der Rad-Drossel für tmux
// (termMaus.radDrossel) läuft der Inhalt genau so weit wie der Finger — am
// Handy mit 30–40 Zeilen je Bildschirm hieß das „Scrollen geht sehr langsam“.
// Wie überall am Handy rollt ein schneller Wisch darum weiter und läuft aus:
// v(t) = v0 · e^(−t/τ), Gesamtweg = v0 · τ. Schnell nacheinander in dieselbe
// Richtung geworfen, addiert sich der Schwung (wie iOS/Android).
export const SCHWUNG_TAU = 400; // ms, Auslaufzeit
export const SCHWUNG_FENSTER = 100; // ms, über diese Spanne wird gemessen
export const SCHWUNG_MIN = 0.02; // Zeilen je ms — darunter kein Schwung (langsames Lesen)
export const SCHWUNG_STOPP = 0.004; // Zeilen je ms — darunter ist er ausgelaufen
export const SCHWUNG_MAX = 3; // Zeilen je ms — Deckel gegen Ausreißer

// Wisch-Tempo je Gerät (15.12.2026): so viele Zeilen läuft der Inhalt je
// Fingerzeile — und der Schwung danach entsprechend schneller. 1 = genau
// mit dem Finger. Gelesen bei jedem Aufsetzen, wirkt also sofort.
export const LS_WISCH_TEMPO = "term.wischTempo";
export const WISCH_TEMPI = [1, 1.5, 2, 3, 4];
export const WISCH_TEMPO_STANDARD = 2;
export const WISCH_TEMPO_EREIGNIS = "term:wisch-tempo";

export function wischTempo() {
  const v = Number(lsGet(LS_WISCH_TEMPO));
  return WISCH_TEMPI.includes(v) ? v : WISCH_TEMPO_STANDARD;
}

export function setzeWischTempo(v) {
  if (!WISCH_TEMPI.includes(v)) return;
  lsSet(LS_WISCH_TEMPO, String(v));
  if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent(WISCH_TEMPO_EREIGNIS));
}

/**
 * Geschwindigkeit am Ende einer Geste in Zeilen je ms. `proben` = [{t, zeilen}]
 * (Weg je Bewegung, Vorzeichen = Richtung), `jetzt` = Zeit des Loslassens.
 * Ruhte der Finger vor dem Loslassen, gibt es keinen Schwung (0).
 */
export function schwungMessen(proben, jetzt, fenster = SCHWUNG_FENSTER) {
  const frisch = proben.filter((p) => jetzt - p.t <= fenster);
  if (frisch.length < 2) return 0;
  const weg = frisch.slice(1).reduce((a, p) => a + p.zeilen, 0);
  const dauer = Math.max(jetzt - frisch[0].t, 16);
  const v = weg / dauer;
  if (Math.abs(v) < SCHWUNG_MIN) return 0;
  return Math.max(-SCHWUNG_MAX, Math.min(SCHWUNG_MAX, v));
}

/** Ein Zeitschritt des Auslaufens: [Weg in Zeilen, neue Geschwindigkeit]. */
export function schwungSchritt(v, dt, tau = SCHWUNG_TAU) {
  const neu = v * Math.exp(-dt / tau);
  // exakt integriert, damit die Summe nicht von der Bildrate abhängt
  return [(v - neu) * tau, Math.abs(neu) < SCHWUNG_STOPP ? 0 : neu];
}

/**
 * Wischen im Verlauf. Gibt eine Abräumfunktion zurück.
 *
 * Am Handy kam man mit dem Finger nicht in den Verlauf: Ein Wisch über 300 px
 * bewegte das Terminal um zwei Zeilen. Der Grund liegt tiefer, als er aussieht
 * — im Browser nachgemessen kommt bei einer Wischgeste genau EIN `touchmove`
 * am Terminal an. xterm zeichnet mit dem DOM-Renderer, beim Scrollen werden
 * die Zeilen-Elemente ersetzt; das berührte Element ist danach aus dem
 * Dokument entfernt. Weitere Berührungsereignisse gehen weiter an dieses (nun
 * lose) Ziel und erreichen das Terminal nie mehr. Die Geste bricht also nach
 * dem ersten Schritt ab — auch die von xterm selbst mitgebrachte.
 *
 * Gegenmittel ist `setPointerCapture` auf der Terminal-Wurzel: der Zeiger wird
 * festgehalten, alle weiteren Ereignisse landen dort, egal was unter dem
 * Finger gerade neu gezeichnet wurde. Der Fingerweg wird aufsummiert, in
 * Zeilen umgerechnet und über die öffentliche API gescrollt.
 *
 * `touch-action: none` auf dem Terminal ist dafür nötig: sonst deutet der
 * Browser die Geste selbst und bricht den Zeiger-Strom mit `pointercancel` ab.
 * Nativ zu scrollen gibt es hier ohnehin nichts — `.xterm-screen` liegt NEBEN
 * `.xterm-viewport`, nicht darin. Verloren geht damit nur Pinch-Zoom über dem
 * Terminal, das dort noch nie etwas taugte (xterm rechnet die Spalten nicht
 * neu; dafür gibt es A− / A+ in der Tastenleiste).
 *
 * ZWEITE LAGE — eine TUI hat das Sagen (Claude Code, less, vim): Im
 * Alternativpuffer gibt es keinen Verlauf, und bei Maus-Reporting gehört das
 * Blättern der Anwendung. Am PC übersetzt xterm dafür das MAUSRAD: in
 * Maus-Reports (`ESC [ < 64/65 …`) bzw. ohne Maus-Reporting in Pfeiltasten.
 * Für den Finger gab es diese Übersetzung nicht — nachgemessen schickte ein
 * Wisch in allen drei Zuständen (Alt+Maus, nur Alt, Maus im Normalpuffer)
 * NICHTS an die Anwendung, das Rad dagegen schon: „am PC geht Scrollen, am
 * Tablet nicht". Deshalb wird der Fingerweg hier als Rad-Ereignis an xterm
 * gereicht, eines je Zeile (so hält es auch Termux). Bewusst über ein
 * synthetisches `wheel` statt selbst gebauter Escape-Folgen: xterm kennt als
 * Einziger das aktive Maus-Protokoll (X10/SGR/…) und den Cursor-Tasten-Modus
 * — und der Finger tut damit garantiert dasselbe wie das Rad.
 */
export function wischScrollen(term) {
  const wurzel = term.element;
  if (!wurzel) return () => {};
  const vorherigeTouchAction = wurzel.style.touchAction;
  wurzel.style.touchAction = "none";
  const scrollflaeche = () => wurzel.querySelector(".xterm-viewport");

  let zeiger = null; // pointerId der laufenden Geste
  let letzteY = 0;
  let rest = 0; // angefangene Zeile, damit langsames Wischen nicht verhungert

  // Wer blättert? "verlauf" = wir, im Scrollback des Normalpuffers.
  // "rad" = die Anwendung: sie beansprucht die Maus oder läuft im
  // Alternativpuffer — der Fingerweg geht als Mausrad an xterm (siehe oben).
  // null = es gibt nichts zu blättern, die Geste bleibt unangetastet.
  const lage = () => {
    const puffer = term.buffer.active;
    if (wurzel.classList.contains("enable-mouse-events") || puffer.type === "alternate") {
      return "rad";
    }
    return puffer.baseY > 0 ? "verlauf" : null;
  };
  let modus = null; // Lage beim Aufsetzen des Fingers — gilt für die ganze Geste
  let proben = []; // [{t, zeilen}] der laufenden Geste, für den Schwung
  let letztesEreignis = null; // Koordinaten für die Rad-Ereignisse des Schwungs
  let schwung = 0; // Zeilen je ms, 0 = steht
  let schwungRahmen = null;
  let schwungZeit = 0;
  let wurfVorher = 0; // beim Aufsetzen noch rollender Schwung
  let tempo = 1; // Wisch-Tempo der laufenden Geste

  // Zeilen weiterreichen — gemeinsam für Finger und Schwung
  const schieben = (zeilen, e) => {
    rest += zeilen;
    const ganze = Math.trunc(rest);
    if (!ganze) return true;
    rest -= ganze;
    // Finger nach unten = zurück: negative Zeilen = Rad nach oben (deltaY < 0)
    if (modus === "verlauf") {
      const vorher = term.buffer.active.viewportY;
      term.scrollLines(ganze);
      return term.buffer.active.viewportY !== vorher; // Anschlag → Schwung aus
    }
    radSenden(ganze, e);
    return true;
  };

  const schwungStopp = () => {
    if (schwungRahmen !== null) cancelAnimationFrame(schwungRahmen);
    schwungRahmen = null;
    schwung = 0;
  };

  const schwungRollen = (zeit) => {
    const dt = Math.min(zeit - schwungZeit, 50); // Hintergrund-Tab: kein Riesensprung
    schwungZeit = zeit;
    const [weg, neu] = schwungSchritt(schwung, dt);
    schwung = neu;
    if (!schieben(weg, letztesEreignis) || !schwung) {
      schwungStopp();
      return;
    }
    schwungRahmen = requestAnimationFrame(schwungRollen);
  };

  // Fingerweg als Mausrad weiterreichen, ein Ereignis je Zeile: im Maus-Modus
  // macht xterm aus JEDEM wheel genau einen Report, egal wie groß deltaY ist.
  const radSenden = (zeilen, e) => {
    const schirm = wurzel.querySelector(".xterm-screen") || wurzel;
    const r = schirm.getBoundingClientRect();
    // Im Schirm bleiben: xterm rechnet die Zelle für den Report aus den
    // Koordinaten und verwirft Ereignisse, die daneben liegen.
    const x = Math.min(Math.max(e.clientX, r.left + 1), r.right - 1);
    const y = Math.min(Math.max(e.clientY, r.top + 1), r.bottom - 1);
    const richtung = Math.sign(zeilen);
    for (let i = 0; i < Math.abs(zeilen); i++) {
      wurzel.dispatchEvent(
        new WheelEvent("wheel", {
          deltaY: richtung,
          deltaMode: WheelEvent.DOM_DELTA_LINE,
          clientX: x,
          clientY: y,
          bubbles: true,
          cancelable: true,
        }),
      );
    }
  };

  const runter = (e) => {
    if (e.pointerType === "mouse") return;
    wurfVorher = schwung; // Finger fängt den Schwung (wie überall am Handy)
    schwungStopp();
    modus = lage();
    if (!modus) return;
    zeiger = e.pointerId;
    letzteY = e.clientY;
    rest = 0;
    tempo = wischTempo();
    proben = [{ t: e.timeStamp, zeilen: 0 }];
    try {
      wurzel.setPointerCapture(e.pointerId);
    } catch {
      zeiger = null; // ohne Festhalten stirbt die Geste ohnehin — dann lieber gar nicht
    }
  };

  const bewegen = (e) => {
    if (zeiger !== e.pointerId) return;
    const weg = letzteY - e.clientY; // Finger nach oben = weiter nach unten im Verlauf
    letzteY = e.clientY;
    const zeilen = weg / zeilenHoehe(term, scrollflaeche());
    proben.push({ t: e.timeStamp, zeilen });
    if (proben.length > 30) proben.shift();
    letztesEreignis = { clientX: e.clientX, clientY: e.clientY };
    schieben(zeilen * tempo, e);
  };

  const ende = (e) => {
    if (zeiger !== e.pointerId) return;
    zeiger = null;
    try {
      wurzel.releasePointerCapture(e.pointerId);
    } catch {
      /* schon losgelassen */
    }
    if (e.type !== "pointerup" || !letztesEreignis) return;
    // gemessen in Fingerzeilen (Schwellen gelten für den Finger), dann im Tempo
    let v = schwungMessen(proben, e.timeStamp) * tempo;
    // noch rollender Schwung in dieselbe Richtung: obendrauf (zweiter Wurf)
    if (v && Math.sign(wurfVorher) === Math.sign(v)) {
      const max = SCHWUNG_MAX * tempo;
      v = Math.max(-max, Math.min(max, v + wurfVorher));
    }
    if (!v || typeof requestAnimationFrame !== "function") return;
    schwung = v;
    schwungZeit = performance.now();
    schwungRahmen = requestAnimationFrame(schwungRollen);
  };

  // Während WIR die Geste führen, darf xterms eigene Touch-Behandlung nicht
  // zusätzlich am Scrollbereich ziehen (sie hängt an derselben Wurzel).
  const touchAbfangen = (e) => {
    if (zeiger === null) return;
    e.preventDefault();
    e.stopPropagation();
  };

  const fangen = { capture: true };
  wurzel.addEventListener("pointerdown", runter, fangen);
  wurzel.addEventListener("pointermove", bewegen, fangen);
  wurzel.addEventListener("pointerup", ende, fangen);
  wurzel.addEventListener("pointercancel", ende, fangen);
  wurzel.addEventListener("touchmove", touchAbfangen, { ...fangen, passive: false });
  return () => {
    schwungStopp();
    wurzel.style.touchAction = vorherigeTouchAction;
    wurzel.removeEventListener("pointerdown", runter, fangen);
    wurzel.removeEventListener("pointermove", bewegen, fangen);
    wurzel.removeEventListener("pointerup", ende, fangen);
    wurzel.removeEventListener("pointercancel", ende, fangen);
    wurzel.removeEventListener("touchmove", touchAbfangen, fangen);
  };
}

/**
 * Neu einpassen, ohne die Stelle im Verlauf zu verlieren.
 *
 * Die Bildschirmtastatur auf- oder zuzuklappen ändert die Zeilenzahl, und
 * xterm setzt den Blick dabei ans Ende. Wer gerade zurückgeblättert hat,
 * verliert seine Stelle also bei jedem Tippen. Der Abstand zum Ende ist das,
 * was der Leser behalten will — der wird gemerkt und wiederhergestellt.
 */
export function fittenOhneSprung(term, fit) {
  const abstand = term.buffer.active.baseY - term.buffer.active.viewportY;
  fit();
  // Auf den gemerkten Abstand SETZEN statt relativ zu scrollen (Bug-Hunt
  // N11): änderte fit() nichts, blieb der Blick stehen — das relative
  // scrollLines(-abstand) schob ihn dann bei jedem Resize weiter nach oben.
  const nachher = term.buffer.active;
  if (abstand > 0 && nachher.baseY - nachher.viewportY !== abstand)
    term.scrollToLine(Math.max(0, nachher.baseY - abstand));
}
