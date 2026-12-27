import { lsGet, lsSet } from "../speicher";
import { useEffect, useRef, useState } from "react";
import { Terminal as XTerm } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import { Unicode11Addon } from "@xterm/addon-unicode11";
import "@xterm/xterm/css/xterm.css";
import { SCHRIFT_FAMILIE, schriftenLaden, schriftFuerSpalten, vergroessernErlaubt } from "../termSchrift";
import { tastaturRahmen } from "../termTastatur";
import { langDruck, kurzTipp, pufferZeileBei, spalteBei } from "../termLangdruck";
import { linkAn, linksInZeile, oeffenbar, zeileLesen } from "../termLink";
import { logischeZeilen, textBei } from "../termAbsatz";
import KeyBar from "./KeyBar";
import Schnellbefehle from "./Schnellbefehle";
import { abholen } from "../teilen";
import { tastaturOffen, tastaturSchliessen } from "../viewport";
import { fittenOhneSprung, wischScrollen } from "../termScroll";
import { querWischen } from "../termWechsel";
import { imeEingabe } from "../termEingabe";
import { kopierSauber, zeilenEnden } from "../termKopie";
import { Herzschlag, Warteschlange, istSichtbar, plausibleGroesse } from "../termVerbindung";
import { encodeKey, encodeChar } from "../keys";
import { getSshBuffer, uploadEingang } from "../api";
import { alsEintraege, ausDrop, obersteOrdner } from "../ordnerUpload";
import { mausSchalter, mausStandard, rechtsklickFuerBrowser } from "../termMaus";
import MausHinweis from "./MausHinweis";
import { t } from "../sprache";
import { statusVon, useProjektStatus } from "../projektStatus";

// Ein SSH-Terminal. Spricht /ws/ssh/<name>?sid=… — die sid identifiziert
// eine serverseitig persistente Session: bricht der WebSocket ab (Handy
// gesperrt, Netzwechsel) oder wird das Fenster geschlossen, läuft die Shell
// serverseitig weiter; beim nächsten Öffnen wird der gepufferte Output
// nachgespielt. Pro Verbindung sind mehrere Terminals möglich; die sids sind
// bewusst stabil ("main", "2", "3", … — nicht pro Browser vergeben): so hängt
// sich auch ein anderer PC/Browser an dieselbe Session — der bisherige
// Client wird per Close-Code 4000 übernommen.
// Explizit beendet wird die Session vom TerminalPanel (DELETE-Endpoint);
// endet die Shell (exit/kill), meldet das Terminal das über onEnded.
//
// Für Mobilgeräte gibt es eine KeyBar mit Sondertasten und Sticky-Modifikatoren
// (Strg/Alt/Shift): ein aktiver Modifikator wirkt auf die nächste Taste — egal
// ob aus der Leiste oder von der Bildschirmtastatur — und schaltet sich danach
// selbst ab.
//
// Kopieren (Issue #4 + #6 + #8 + #10): Auswahl landet beim Loslassen sofort in
// der Zwischenablage (mouseup auf document, gegated über mousedown im Terminal);
// Strg+C mit Auswahl kopiert statt SIGINT. Fängt eine TUI die Maus ab
// (Claude Code, ?1000h), zeigt ein Badge den Ausweg (Shift+Ziehen, Mac: ⌥)
// und der ⎘-Kopier-Modus in der KeyBar (Umschalter mit Aktiv-Zustand) bietet
// den Puffer als frei markierbaren Text an — der einzige Weg auf Touch-Geräten.
// Im Alt-Screen kommt buffer.normal mit dazu; den vollen Sitzungsverlauf
// liefert der serverseitige Replay-Puffer (GET /api/ssh/{name}/buffer).
//
// Verbindungs-Hygiene (10.09.2026, termVerbindung.js): ausgeblendet wird
// weder gefittet noch eine Größe gemeldet (sonst 7 Spalten an die Shell);
// ein Herzschlag erkennt eingeschlafene Sockets, die bei schlechtem Netz
// nie ein close melden; Eingaben während der Trennung warten in einer
// Schlange und werden nach dem Reattach nachgeliefert.

export const DEFAULT_SID = "main";

// Kopieren in die Zwischenablage, mit Fallback ohne Clipboard-API (Zugriff
// per IP/HTTP oder https mit ungültigem Zertifikat — Chrome sperrt "powerful
// features" dann). Das ta.focus() ist zwingend: ohne Fokus kopiert execCommand
// die Auswahl des Dokuments, nicht die des Textfelds — und die xterm-Auswahl
// ist gemalt, keine DOM-Selection, also landet sonst nichts in der
// Zwischenablage. `term` optional: wenn gesetzt, geht die Tastatur danach
// zurück ans Terminal.
function copyFallback(text, term) {
  // Review N: term.focus() springt ans Pufferende — wer oben im Verlauf
  // etwas kopiert, verlor seine Leseposition. Merken und zurückspringen.
  const merkeY = term?.buffer?.active?.viewportY;
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.focus();
  ta.select();
  try {
    document.execCommand("copy");
  } catch {
    /* mehr als Fallback haben wir nicht */
  }
  ta.remove();
  term?.focus();
  if (term && typeof merkeY === "number" && typeof term.scrollToLine === "function")
    term.scrollToLine(merkeY);
}

// writeText kann trotz vorhandener API scheitern (Fokus, Berechtigung,
// unsicherer Kontext) — die Ablehnung muss in den Fallback führen,
// sonst schluckt der catch den Fehler und es wird gar nichts kopiert.
function copyText(text, term) {
  if (navigator.clipboard?.writeText) {
    navigator.clipboard.writeText(text).catch(() => copyFallback(text, term));
  } else {
    copyFallback(text, term);
  }
}

// Schriftgröße des Terminals (Issue #31). Sie gilt geräteweit, nicht pro
// Sitzung: Hochkant am Handy sind 13 px rund 45 Spalten — Claude Code bricht
// damit jede Zeile mehrfach um. Pinch-Zoom hilft nicht, weil dabei der ganze
// Viewport skaliert und xterm die Spalten nicht neu rechnet.
const SCHRIFT_MIN = 9;
const SCHRIFT_MAX = 20;

function leseSchrift() {
  const gemerkt = Number(lsGet("term.fontSize"));
  return gemerkt >= SCHRIFT_MIN && gemerkt <= SCHRIFT_MAX ? gemerkt : 13;
}

export default function Terminal({ name, sid = DEFAULT_SID, visible = true, onEnded, onWisch, ohneStatus = false }) {
  const ref = useRef(null);
  const fitRef = useRef(null);
  const wsRef = useRef(null);
  const termRef = useRef(null); // xterm-Instanz, für Kopier-Modus außerhalb des Effects
  // Am Handy: Größe → Spaltenzahl (ohne zu fitten), für die Mindestspalten-Sperre.
  const spaltenRef = useRef(null);
  // Zeigt eine TUI-App (z.B. Claude Code) Maus-Interesse an (?1000h & Co.),
  // deaktiviert xterm.js die eigene Auswahl komplett — dann hilft nur
  // Shift+Ziehen oder der Kopier-Modus. Der Zustand steuert den Hinweis-Badge.
  const [mouseCaptured, setMouseCaptured] = useState(false);
  // Maus für die App oder zum Markieren (Issue #68, termMaus.js) — je Tab;
  // neue Tabs starten mit der Geräte-Einstellung.
  const [mausModus, setMausModus] = useState(mausStandard);
  const mausModusRef = useRef(mausModus);
  const [appWillMaus, setAppWillMaus] = useState(false);
  const [radHinweis, setRadHinweis] = useState(false);
  const mausRef = useRef(null);
  const kopierModusRef = useRef(null); // openCopyMode, für den Schalter im Effect
  const [copyView, setCopyView] = useState(null); // {text} | null = Kopier-Modus
  // Langer Druck (termLangdruck.js): {x, y, treffer} | null — Kopier-Menü am Finger
  const [langMenue, setLangMenue] = useState(null);
  const [kopiertHinweis, setKopiertHinweis] = useState(false);
  const huelleRef = useRef(null);
  const [copied, setCopied] = useState(false);
  // Textzeile (primär fürs Handy): Androids Wortvorschläge laufen als
  // IME-Komposition, und direkt im xterm wird angenommener Text dabei
  // immer wieder doppelt eingefügt (auch mit xterm 5.5). In einem echten
  // <input> funktionieren die Vorschläge fehlerfrei — also dort schreiben
  // und den fertigen Text am Stück ins Terminal geben. Uncontrolled (ref),
  // wie alle Eingaben hier (GBoard-Regel, siehe Chat.jsx).
  const [textZeile, setTextZeile] = useState(false);
  const zeileRef = useRef(null);
  // Sitzung wurde in einem anderen Fenster übernommen (Close-Code 4000):
  // KEIN automatischer Reconnect — sonst klauen sich zwei Tabs die Session
  // im Wechsel (der visibilitychange-Handler hat das früher getan). Zurück
  // geht es nur über den Knopf "Wieder verbinden".
  const [takenOver, setTakenOver] = useState(false);
  const reconnectRef = useRef(null); // vom Effect gesetzt: erzwungener Reconnect
  // Verbindungs-Hinweis als Badge; null = alles gut. Früher stand
  // "[getrennt — neuer Versuch …]" als Text im Terminal: unter einer TUI im
  // Alt-Screen unsichtbar, und der reset() beim Reattach wischte es ohnehin.
  const [hinweis, setHinweis] = useState(null);
  const warteRef = useRef(new Warteschlange()); // Eingaben während der Trennung
  const herzRef = useRef(null); // Herzschlag der laufenden Verbindung
  const imeRef = useRef(null); // Bildschirmtastatur-Übersetzer (termEingabe.js)
  const [mods, setMods] = useState({ ctrl: false, alt: false, shift: false });
  const modsRef = useRef(mods);
  modsRef.current = mods;
  // Callback in einer Ref, damit ein neuer onEnded pro Re-Render nicht den
  // Verbindungs-Effect (und damit den WebSocket) neu aufbaut.
  const onEndedRef = useRef(onEnded);
  onEndedRef.current = onEnded;
  const onWischRef = useRef(onWisch);
  onWischRef.current = onWisch;

  const clearMods = () => setMods({ ctrl: false, alt: false, shift: false });
  const toggleMod = (name) => setMods((m) => ({ ...m, [name]: !m[name] }));

  // Eingabe zur Shell — oder in die Warteschlange, solange die Verbindung
  // neu aufgebaut wird (termVerbindung.js). Nichts geht mehr still verloren.
  const sendRaw = (data) => {
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: "data", data }));
      herzRef.current?.gesendet();
    } else {
      warteRef.current.push(data);
    }
  };

  // ⚡ Schnellbefehle (27.12.2026): Text ins Terminal, auf Wunsch mit Enter
  // hinterher (kurz versetzt: Claude Code soll den Text erst übernehmen,
  // sonst wählt Enter einen Vorschlag der /-Liste). Tasten-Folgen mit Pause.
  const [schnellAuf, setSchnellAuf] = useState(false);
  const schnellAufRef = useRef(setSchnellAuf);
  schnellAufRef.current = setSchnellAuf;
  const textSenden = (text, mitEnter) => {
    sendRaw(text);
    imeRef.current?.leeren();
    if (mitEnter) setTimeout(() => sendRaw("\r"), 150);
    zurueckFokus();
  };
  // Freigabe-Frage des Auto-Modus (27.12.2026), s. FreigabeLeiste unten
  const freigeben = (taste) => {
    if (taste === "nein") sendRaw("\x1b");
    else {
      sendRaw("\x18");
      setTimeout(() => sendRaw(taste), 120);
    }
    zurueckFokus();
  };
  const tastenSenden = (folge) => {
    folge.forEach(([key, m], i) => setTimeout(() => sendRaw(encodeKey(key, m || {})), i * 100));
    imeRef.current?.leeren();
    zurueckFokus();
  };
  // Text von außen in DIESES Terminal (Teilen aus anderen Apps, 27.12.2026):
  // teilen.einfuegen(name, sid, text) — nur einfügen, nie Enter.
  // Ist die Verbindung noch nicht da, nimmt die Warteschlange ihn auf.
  useEffect(() => {
    const hole = () => {
      const text = abholen(name, sid);
      if (text) sendRaw(text + " ");
    };
    hole(); // vor dem Einhängen vorgemerkt (Terminal ging erst dafür auf)
    const on = (e) => e.detail?.name === name && e.detail?.sid === sid && hole();
    window.addEventListener("terminal:einfuegen", on);
    return () => window.removeEventListener("terminal:einfuegen", on);
  }, [name, sid]);

  const handleKey = (key, fixed = {}) => {
    sendRaw(encodeKey(key, { ...modsRef.current, ...fixed }));
    // Die Taste ging am Textfeld der Bildschirmtastatur vorbei — dessen Stand
    // passt nicht mehr zur Zeile im Terminal (termEingabe.js).
    imeRef.current?.leeren();
    clearMods();
  };

  // Zurück ins Terminal — aber auf Touch-Geräten nur, wenn die Tastatur
  // ohnehin offen ist. Sonst holt jeder Knopfdruck die weggedrückte Tastatur
  // wieder hoch, und man kommt aus dem Ping-Pong nicht heraus (Issue #27).
  const zurueckFokus = () => {
    const grob = window.matchMedia("(pointer: coarse)").matches;
    if (!grob || tastaturOffen()) termRef.current?.focus();
  };

  const schriftAendern = (schritt) => {
    const term = termRef.current;
    if (!term) return;
    const alt = term.options.fontSize || 13;
    const neue = Math.min(SCHRIFT_MAX, Math.max(SCHRIFT_MIN, alt + schritt));
    // Am Handy nicht so groß, dass Claude Code unter MIN_SPALTEN rutscht:
    // dann zerfallen Rückfragen-Reiter und Statuszeilen (termSchrift.js).
    if (spaltenRef.current && !vergroessernErlaubt(alt, neue, spaltenRef.current)) {
      term.options.fontSize = alt;
      return;
    }
    term.options.fontSize = neue;
    lsSet("term.fontSize", String(neue));
    fitRef.current?.(); // fittet und meldet die neue Größe an die Gegenseite
  };

  // --- Dateien ins Terminal geben (Issue #53) ------------------------------
  // Büroklammer, Drag & Drop, Bild einfügen: die Datei wird auf die MASCHINE
  // dieses Terminals geladen (~/.agent-dashboard/eingang/<Datum>/), ihr Pfad
  // in die Eingabe eingefügt — Claude Code dort sieht sie sofort. In einer
  // Container-Shell (sid "c:…") gäbe es den Pfad nicht: dort kein Upload.
  const anhangMoeglich = !String(sid).startsWith("c:");
  const anhangRef = useRef(null);
  const [anhang, setAnhang] = useState(null); // {text} während des Uploads | {fehler}
  const [zieht, setZieht] = useState(false);
  // Ordner (#84) kommen per Drag & Drop als Einträge mit relpath — sie landen
  // als eigener Ordner im Eingang, in die Eingabe kommt der Ordnerpfad.
  const dateienHochladen = async (liste) => {
    const dateien = alsEintraege(liste).filter((x) => x.datei);
    if (!dateien.length || !anhangMoeglich) return;
    const ordner = obersteOrdner(dateien);
    setAnhang({
      text: ordner.length
        ? t("lädt Ordner {0} ({1} Dateien) auf {2} …", ordner.join(", "), dateien.length, name)
        : t("lädt {0} Datei(en) auf {1} …", dateien.length, name),
    });
    try {
      const { pfade, fehler } = await uploadEingang(name, dateien, {
        onProgress: (p) =>
          setAnhang({
            text: t("lädt {0} ({1}/{2}) — {3} %", p.datei, p.index + 1, p.anzahl,
              p.gesamt ? Math.round((p.geladen / p.gesamt) * 100) : 0),
          }),
      });
      // Pfade wie bei Drag & Drop in ein lokales Terminal: in Anführungs-
      // zeichen bei Leerzeichen, durch Leerzeichen getrennt, OHNE Enter —
      // der Mensch schreibt noch dazu, was damit geschehen soll.
      const text = pfade
        .map((p) => (/[\s'"]/.test(p) ? `'${p.replace(/'/g, "'\\''")}'` : p))
        .join(" ");
      if (textZeile && zeileRef.current) {
        const el = zeileRef.current;
        el.value = (el.value ? el.value.replace(/\s*$/, " ") : "") + text + " ";
        el.focus();
      } else if (text) {
        sendRaw(text + " ");
        termRef.current?.focus();
      }
      if (fehler?.length) {
        setAnhang({ fehler: t("{0} von {1} Dateien fehlgeschlagen — {2}", fehler.length, dateien.length,
          `${fehler[0].datei}: ${fehler[0].fehler}`) });
        setTimeout(() => setAnhang((a) => (a?.fehler ? null : a)), 8000);
      } else setAnhang(null);
    } catch (e) {
      setAnhang({ fehler: t("Upload fehlgeschlagen: {0}", e.message || e) });
      setTimeout(() => setAnhang((a) => (a?.fehler ? null : a)), 6000);
    }
  };

  const zeileSenden = (mitEnter) => {
    const el = zeileRef.current;
    if (el?.value) sendRaw(el.value);
    if (mitEnter) sendRaw("\r"); // leer + ⏎ = nur Enter (Prompts bestätigen)
    if (el) {
      el.value = "";
      el.focus(); // Tastatur offen halten für die nächste Zeile
    }
  };

  useEffect(() => {
    if (visible && fitRef.current) {
      fitRef.current();
      // Beim Öffnen/Tab-Wechsel gehört der Blick ans Ende — da steht das
      // Aktuelle. (Am Handy stand er sonst nach dem Replay oft ganz oben.)
      termRef.current?.scrollToBottom();
    }
  }, [visible]);

  useEffect(() => {
    const term = new XTerm({
      fontSize: leseSchrift(),
      // Mitgelieferte Schrift (termSchrift.js) — die Android-Ersatzschrift
      // zeigt viele Claude-Code-Zeichen als leere Kästchen.
      fontFamily: SCHRIFT_FAMILIE,
      // Für das Unicode-11-Addon (term.unicode) nötig.
      allowProposedApi: true,
      theme: { background: "#1e293b" },
      cursorBlink: true,
      // Auf dem Mac erzwingt ⌥+Ziehen die Auswahl, wenn eine TUI die Maus
      // beansprucht (Pendant zu Shift+Ziehen anderswo) — ohne diese Option
      // gäbe es dort während Claude Code KEINEN Weg zu markieren (Issue #6).
      macOptionClickForcesSelection: true,
    });
    const fit = new FitAddon();
    term.loadAddon(fit);
    // Zeichenbreiten wie Claude Code (Unicode 11): mit den alten Tabellen
    // zählt xterm Zeichen wie ✔ ☒ ⏺ anders breit als die TUI, Reste alter
    // Zeilen blieben stehen (Rückfragen-Dialog, 08.11.2026).
    const unicode11 = new Unicode11Addon();
    term.loadAddon(unicode11);
    term.unicode.activeVersion = "11";
    const termEl = ref.current;
    const sichtbar = () => istSichtbar(termEl);
    term.open(termEl);
    const grob = window.matchMedia("(pointer: coarse)").matches;
    // Spalten bei Schriftgröße g, ohne die Größe wirklich zu ändern.
    const spaltenBei = (g) => {
      const vorher = term.options.fontSize;
      term.options.fontSize = g;
      const cols = fit.proposeDimensions()?.cols;
      term.options.fontSize = vorher;
      return cols ?? Infinity;
    };
    spaltenRef.current = grob ? spaltenBei : null;
    // Ausgeblendet (display:none) misst das FitAddon Unsinn — dann bleibt es
    // bei 80×24, bis das Panel vorne liegt (termVerbindung.js, Befund 1).
    if (sichtbar()) fit.fit();
    termRef.current = term;

    // Wischen im Verlauf: xterm rastet jede Wischgeste auf Zeilenkanten
    // zurück, am Handy kam man damit nicht in den Verlauf (siehe termScroll.js).
    // Hat eine TUI das Sagen (Claude Code: Alternativpuffer/Maus-Reporting),
    // reicht dieselbe Geste den Fingerweg als Mausrad an die Anwendung weiter.
    const scrollGeste = wischScrollen(term);
    // quer wischen = anderes Terminal (termWechsel.js)
    const querAb = querWischen(term.element, (r) => onWischRef.current?.(r));

    // Wortvorschläge der Bildschirmtastatur: xterm schickt nach einem
    // angenommenen Vorschlag die ganze Zeile noch einmal (termEingabe.js).
    const ime = imeEingabe(term);
    imeRef.current = ime;

    // Hinweis-Badge: schaltet eine TUI Maus-Reporting ein (?1000h/?1006h),
    // deaktiviert xterm.js seinen Selection-Service und setzt die Klasse
    // enable-mouse-events aufs Element — das ist unser (einziges öffentliches)
    // Signal. MutationObserver statt Polling.
    const readMouseCapture = () =>
      setMouseCaptured(term.element?.classList.contains("enable-mouse-events") ?? false);
    // Maus zurückhalten („Markieren", Issue #68): fängt die Maus-Anforderungen
    // der App am Parser ab — muss hängen, BEVOR die ersten Daten kommen.
    let radTimer = null;
    const maus = mausSchalter(term, {
      modus: mausModusRef.current,
      onWunsch: setAppWillMaus,
      // Projekt-Terminal = tmux (`mouse on`): 5 Zeilen je Rad-Meldung → drosseln
      radZeilen: String(sid).startsWith("p:") ? 5 : 1,
      onRadGesperrt: ({ finger }) => {
        // Der Finger will blättern: das kann hier nur der Kopier-Modus. Das
        // Mausrad bekommt einen kurzen Hinweis statt Pfeiltasten in die App.
        if (finger) kopierModusRef.current?.();
        else {
          setRadHinweis(true);
          clearTimeout(radTimer);
          radTimer = setTimeout(() => setRadHinweis(false), 4000);
        }
      },
    });
    mausRef.current = maus;
    const mouseObs = new MutationObserver(readMouseCapture);
    if (term.element)
      mouseObs.observe(term.element, { attributes: true, attributeFilter: ["class"] });
    readMouseCapture();

    // Kopieren: Strg+C mit aktiver Auswahl kopiert in die Zwischenablage
    // (statt SIGINT an die Shell); ohne Auswahl bleibt Strg+C das gewohnte
    // Abbrechen. Deckt auch Strg+Shift+C (sonst DevTools) und Strg+Einfg ab.
    // Aufgeräumt (termKopie.js): keine Leerzeichen vom Zeilenrand, von der
    // TUI umbrochene Links und Befehle wieder an einem Stück.
    const auswahlText = () =>
      kopierSauber(term.getSelection(), {
        spalten: term.cols,
        versatz: term.getSelectionPosition()?.start.x ?? 0,
      });
    const copySelection = () => {
      const text = auswahlText();
      if (!text) return false;
      copyText(text, term);
      term.clearSelection();
      return true;
    };

    // Kopieren-bei-Auswahl (PuTTY-Stil): beim Loslassen der Maus landet die
    // Auswahl sofort in der Zwischenablage. Nötig für TUI-Apps wie Claude
    // Code: deren Alt-Screen-Wechsel löscht die xterm-Auswahl, und Ink-
    // Redraws schieben den Inhalt unter den Koordinaten weg — bis zum Strg+C
    // überlebt die Auswahl dann oft nicht. Der Schnappschuss beim Loslassen
    // umgeht dieses Zeitfenster komplett. (Erzwingt die App Mouse-Tracking,
    // entsteht die Auswahl per Shift+Ziehen — auch die landet hier.)
    //
    // mouseup hängt an DOCUMENT, nicht am Terminal-Container: xterm macht das
    // genauso — beim Markieren großer Blöcke endet das Ziehen regelmäßig
    // außerhalb des Terminals, und ein Container-Listener feuert dann nicht
    // (Issue #6, Nebenbefund). Gegated über mousedown IM Terminal, damit
    // fremde Klicks anderswo nie eine liegengebliebene Auswahl erneut
    // kopieren (und bei mehreren gemounteten Terminals nur das richtige
    // reagiert).
    let dragFromTerm = false;
    const onTermMouseDown = (e) => {
      if (e.button === 0) dragFromTerm = true;
    };
    const handleMouseUp = () => {
      if (!dragFromTerm) return;
      dragFromTerm = false;
      const text = auswahlText();
      if (text) copyText(text, term);
    };
    termEl.addEventListener("mousedown", onTermMouseDown);
    document.addEventListener("mouseup", handleMouseUp);
    // Rechtsklick → Browser-Menü statt tmux-Menü (termMaus.js)
    const rechtsklickAb = rechtsklickFuerBrowser(termEl);
    term.attachCustomKeyEventHandler((e) => {
      // Strg+Leertaste → ⚡ Schnellbefehle (sonst ginge ein NUL-Zeichen raus)
      if (e.type === "keydown" && e.ctrlKey && !e.altKey && (e.code === "Space" || e.key === " ")) {
        e.preventDefault();
        schnellAufRef.current(true);
        return false;
      }
      if (
        e.type === "keydown" &&
        e.ctrlKey &&
        !e.altKey &&
        (e.key?.toLowerCase() === "c" || e.key === "Insert") &&
        copySelection()
      ) {
        e.preventDefault();
        return false;
      }
      return true;
    });

    let gone = false; // Komponente weg oder Session endgültig zu
    let stolen = false; // Session in einem anderen Fenster übernommen (4000)
    let retry = 0;
    let retryTimer = null;
    // Kurz nach jedem (Re-)Attach folgt der Blick jedem Schreiben ans Ende:
    // Der Server spielt den Sitzungspuffer als normale Messages nach, und
    // wenn währenddessen ein fit() dazwischenfunkt (Tastatur, --app-h,
    // Panel-Layout), blieb der Blick am Handy sonst ganz oben hängen.
    let replayBis = 0;

    // Nie die Maße eines ausgeblendeten Panels melden — das waren die
    // 7 Spalten aus dem Screenshot (termVerbindung.js, Befund 1). Liegt das
    // Panel wieder vorne, feuert App.jsx ein resize → onResize meldet dann.
    const sendResize = (ws) => {
      if (
        ws.readyState === WebSocket.OPEN &&
        sichtbar() &&
        plausibleGroesse(term.cols, term.rows)
      )
        ws.send(JSON.stringify({ type: "resize", cols: term.cols, rows: term.rows }));
    };

    // Herzschlag (Befund 2): Ping bei Funkstille; bleibt das Pong aus, wird
    // die Verbindung verworfen und sofort neu aufgebaut — statt auf ein
    // close zu warten, das bei totem Netz minutenlang ausbleibt.
    const herz = new Herzschlag({
      sendePing: () => {
        const ws = wsRef.current;
        if (ws && ws.readyState === WebSocket.OPEN)
          ws.send(JSON.stringify({ type: "ping" }));
      },
      tot: () => neuVerbinden(),
    });
    herzRef.current = herz;

    const connect = () => {
      if (gone) return;
      clearTimeout(retryTimer);
      const proto = window.location.protocol === "https:" ? "wss" : "ws";
      const ws = new WebSocket(
        `${proto}://${window.location.host}/ws/ssh/${encodeURIComponent(name)}?sid=${encodeURIComponent(sid)}`,
      );
      // Binärframes sind der Kontrollkanal (Pong), Textframes Terminal-Ausgabe.
      ws.binaryType = "arraybuffer";
      wsRef.current = ws;

      ws.onopen = () => {
        retry = 0;
        setHinweis(null);
        herz.neueVerbindung();
        // Nach einem Deploy steht hier die Verbindung wieder — die Seite
        // selbst ist aber noch die alte (fassung.js).
        window.dispatchEvent(new Event("fassung:pruefen"));
        // Der Server spielt beim Reattach den KOMPLETTEN Sitzungspuffer nach
        // (ssh_bridge.bridge). Ohne Leeren stünde der Verlauf nach jedem
        // Netz-Blip doppelt/dreifach im Terminal.
        term.reset();
        sendResize(ws);
        replayBis = Date.now() + 1500;
        // Während der Trennung Getipptes am Stück nachliefern (Befund 3) —
        // die Shell lief weiter, es kommt hinter dem Replay dort an.
        const nachtrag = warteRef.current.leeren();
        if (nachtrag) ws.send(JSON.stringify({ type: "data", data: nachtrag }));
      };
      ws.onmessage = (ev) => {
        herz.empfangen();
        if (typeof ev.data !== "string") return; // Pong — nichts fürs Terminal
        if (Date.now() < replayBis) term.write(ev.data, () => term.scrollToBottom());
        else term.write(ev.data);
      };
      ws.onclose = (ev) => {
        if (gone || wsRef.current !== ws) return;
        if (ev.code === 4401) {
          // nicht angemeldet → Login-Screen statt Reconnect-Schleife
          window.dispatchEvent(new CustomEvent("auth:required"));
          return;
        }
        if (ev.code === 4404) {
          // Shell beendet / Session gekillt — Panel räumt den Tab auf
          gone = true;
          onEndedRef.current?.();
          return;
        }
        if (ev.code === 4403) {
          // Gast ohne Freigabe für dieses Terminal (app/benutzer.py) — kein Reconnect
          gone = true;
          term.write("\r\n" + t("[Dieses Terminal ist für dich nicht freigegeben]") + "\r\n");
          return;
        }
        if (ev.code === 4000) {
          term.write("\r\n" + t("[Sitzung in anderem Fenster übernommen]") + "\r\n");
          stolen = true;
          setTakenOver(true);
          return; // kein Reconnect — sonst klauen sich zwei Tabs die Session
        }
        // Netz weg / Handy gesperrt → automatisch neu verbinden
        const delay = Math.min(1000 * 2 ** retry, 10000);
        retry += 1;
        setHinweis(
          t("Verbindung unterbrochen — neuer Versuch in {0}s", Math.round(delay / 1000)),
        );
        retryTimer = setTimeout(connect, delay);
      };
    };

    // Verbindung für tot erklären und sofort neu aufbauen. wsRef wird vorher
    // geleert: das (irgendwann) kommende close des alten Sockets darf keinen
    // zweiten Reconnect anstoßen, und Eingaben landen ab jetzt in der Schlange.
    const neuVerbinden = () => {
      if (gone || stolen) return;
      const alt = wsRef.current;
      wsRef.current = null;
      try {
        alt?.close();
      } catch {
        /* egal */
      }
      setHinweis(t("Verbindung eingeschlafen — verbinde neu…"));
      connect();
    };
    connect();

    // Takt des Herzschlags. Im Hintergrund kein Urteil (Chrome drosselt Timer
    // dort ohnehin) — beim Zurückkommen fragt onVisible sofort nach.
    const herzTimer = setInterval(() => {
      const ws = wsRef.current;
      if (ws && ws.readyState === WebSocket.OPEN && !document.hidden) herz.pruefen();
    }, 5000);

    // Expliziter Reattach über den Knopf "Wieder verbinden" — der einzige Weg
    // zurück, nachdem ein anderes Fenster die Sitzung übernommen hat.
    reconnectRef.current = () => {
      if (gone) return;
      stolen = false;
      setTakenOver(false);
      clearTimeout(retryTimer);
      retry = 0;
      try {
        wsRef.current?.close();
      } catch {
        /* egal */
      }
      connect();
    };

    term.onData((data) => {
      let out = data;
      const m = modsRef.current;
      if ((m.ctrl || m.alt || m.shift) && data.length === 1) {
        out = encodeChar(data, m);
        setMods({ ctrl: false, alt: false, shift: false });
      }
      sendRaw(out);
    });

    // Zurück in die App (Handy entsperrt): sofort neu verbinden statt warten.
    // Steht der Socket noch auf OPEN, weiß niemand, ob er das Sperren
    // überlebt hat — sofort anpingen statt erst nach 15 s Funkstille.
    const onVisible = () => {
      if (document.hidden || gone || stolen) return; // übernommene Sitzung NICHT von selbst zurückholen
      const ws = wsRef.current;
      if (!ws || ws.readyState === WebSocket.CLOSED) {
        clearTimeout(retryTimer);
        retry = 0;
        connect();
      } else if (ws.readyState === WebSocket.OPEN) {
        herz.sofort();
      }
    };
    document.addEventListener("visibilitychange", onVisible);
    // Netz ist zurück (Flugmodus aus, WLAN wieder da): nicht den Backoff
    // abwarten — dieselbe Prüfung wie beim Zurückkommen in die App.
    window.addEventListener("online", onVisible);

    // Bildschirmtastatur ohne Größenänderung (termTastatur.js): bei offener
    // Tastatur behält das Terminal seine Höhe und wird nur hochgeschoben —
    // sonst zeichnet Claude Code bei jedem Auf-/Zuklappen neu und lässt die
    // alte Fassung im Verlauf stehen (doppelte Texte, 08.11.2026).
    const rahmen = grob ? tastaturRahmen(termEl, term, tastaturOffen) : null;
    // Langer Druck → Kopier-Menü an der Stelle (statt erst ⎘ umzuschalten).
    // Link unter dem Finger bzw. Zeiger (termLink.js) — auch über Zeilen,
    // die Claude Code selbst umbrochen hat.
    const lesen = (r) => zeileLesen(term.buffer.active, r);
    const linkBei = (x, y) => {
      const zeile = pufferZeileBei(term, y);
      const spalte = spalteBei(term, x);
      return zeile >= 0 && spalte >= 0 ? linkAn(lesen, zeile, spalte, term.cols) : null;
    };
    const menueAuf = (x, y, inhalt) => {
      const r = huelleRef.current?.getBoundingClientRect();
      setLangMenue({ x: x - (r?.left || 0), y: y - (r?.top || 0), ...inhalt });
    };
    const langWeg = grob
      ? langDruck(termEl, ({ x, y }) => {
          const zeile = pufferZeileBei(term, y);
          const treffer = zeile >= 0 ? textBei(logischeZeilen(term.buffer.active), zeile) : null;
          const link = linkBei(x, y);
          if (!treffer && !link) return;
          navigator.vibrate?.(15);
          menueAuf(x, y, { treffer, link });
        })
      : null;
    // Am Handy: Tipp auf einen Link → kleines Menü (öffnen / kopieren). Nicht
    // sofort öffnen — ins Terminal tippt man auch, um es anzufassen.
    const tippWeg = grob
      ? kurzTipp(termEl, ({ x, y }) => {
          const link = linkBei(x, y);
          if (!link) return;
          const tastaturWarOffen = tastaturOffen();
          menueAuf(x, y, { treffer: null, link });
          // xterm holt sich nach dem Tipp den Fokus (Tastatur ginge auf)
          if (!tastaturWarOffen) setTimeout(() => term.blur(), 60);
        })
      : null;
    // Am PC: xterm unterstreicht beim Darüberfahren, Klick öffnet.
    const linkAnbieter = grob
      ? null
      : term.registerLinkProvider({
          provideLinks(y, liefern) {
            const links = linksInZeile(lesen, y - 1, term.cols);
            liefern(
              links.length
                ? links.map((l) => ({
                    range: { start: l.start, end: l.end },
                    text: l.url,
                    decorations: { underline: true, pointerCursor: true },
                    activate: (_e, url) => window.open(oeffenbar(url), "_blank", "noopener,noreferrer"),
                  }))
                : undefined,
            );
          },
        });
    const cursorWeg = rahmen ? term.onCursorMove(() => rahmen.nachfuehren()) : null;

    const onResize = () => {
      // Ausgeblendet (display:none) sind die Maße Messmüll — nicht fitten,
      // nichts melden (termVerbindung.js, Befund 1).
      if (!sichtbar()) return;
      // VOR dem fit: hält bei offener Tastatur die gemerkte Höhe fest, dann
      // misst das FitAddon dieselben Zeilen wie vorher und es geht kein
      // resize an die Gegenseite.
      rahmen?.anwenden();
      // Die Tastatur auf- oder zuzuklappen ändert die Zeilenzahl, und xterm
      // setzt den Blick dabei ans Ende. Wer gerade im Verlauf zurückgeblättert
      // hat, verlor damit jedes Mal seine Stelle — auf dem Handy passiert das
      // bei jedem Tippen. Abstand zum Ende merken und danach wiederherstellen.
      fittenOhneSprung(term, () => fit.fit());
      if (wsRef.current) sendResize(wsRef.current);
    };
    window.addEventListener("resize", onResize);
    // Bei geöffneter Bildschirmtastatur feuert `resize` je nach Browser gar
    // nicht (Issue #27) — dann läge die Prompt-Zeile unter der Tastatur.
    window.visualViewport?.addEventListener("resize", onResize);
    // viewport.js meldet Tastatur auf/zu als eigenes Ereignis (die Erkennung
    // braucht die größte je gesehene Höhe, die hier nicht bekannt ist).
    window.addEventListener("tastatur", onResize);
    fitRef.current = onResize;
    // Direkt nach dem Mount noch einmal fitten, sobald das Layout steht:
    // Das fit() beim open() misst am Handy oft zu früh (Flex-Layout und
    // --app-h stehen noch nicht) — der Replay würde dann in falscher
    // Breite umbrochen. Der rAF-Fit kommt vor der ersten Server-Antwort.
    requestAnimationFrame(() => {
      if (!gone) onResize();
    });
    // Die Webschrift kommt nach dem ersten Messen: xterm misst die Zellbreite
    // neu, sobald fontFamily gesetzt wird — danach neu fitten. Am Handy dabei
    // eine gemerkte, zu große Schrift auf MIN_SPALTEN herunterholen.
    schriftenLaden(term.options.fontSize).then(() => {
      if (gone) return;
      term.options.fontFamily = SCHRIFT_FAMILIE;
      if (grob && sichtbar()) {
        const passend = schriftFuerSpalten(term.options.fontSize, spaltenBei, undefined, SCHRIFT_MIN);
        if (passend !== term.options.fontSize) {
          term.options.fontSize = passend;
          lsSet("term.fontSize", String(passend));
        }
      }
      onResize();
    });
    // Nicht jede Größenänderung ist ein Fenster-resize: Textzeile (Aa) auf/zu,
    // das Rückfragen-Banner, ein gezogenes oder verdoppeltes Fenster ändern
    // den Platz des Terminals, ohne dass window etwas meldet. Bis zum nächsten
    // Tab-Wechsel passten dann Zeilen/Spalten nicht zum sichtbaren Bereich —
    // TUI-Dialoge (Rückfragen in Claude Code) standen verschoben oder
    // abgeschnitten da (10.10.2026). Der Beobachter am Container fängt alles.
    // Kurz warten, bis die Größe steht: beim Ziehen eines Fensters bekäme die
    // Shell sonst jede Zwischengröße gemeldet.
    let fitTimer = null;
    const groesse = new ResizeObserver(() => {
      clearTimeout(fitTimer);
      fitTimer = setTimeout(() => {
        if (!gone) onResize();
      }, 120);
    });
    groesse.observe(termEl);
    // Bei eingefrorener Höhe ändert sich termEl nicht mehr, wohl aber der
    // Platz drumherum (Textzeile Aa, Banner) — dann den Versatz nachziehen.
    if (termEl.parentElement) groesse.observe(termEl.parentElement);

    return () => {
      gone = true;
      clearTimeout(retryTimer);
      clearInterval(herzTimer);
      herzRef.current = null;
      setHinweis(null);
      fitRef.current = null;
      termRef.current = null;
      spaltenRef.current = null;
      reconnectRef.current = null;
      setMouseCaptured(false);
      setAppWillMaus(false);
      setRadHinweis(false);
      clearTimeout(radTimer);
      maus.dispose();
      mausRef.current = null;
      setTakenOver(false);
      mouseObs.disconnect();
      groesse.disconnect();
      clearTimeout(fitTimer);
      scrollGeste();
      querAb();
      ime.abraeumen();
      imeRef.current = null;
      termEl.removeEventListener("mousedown", onTermMouseDown);
      rechtsklickAb();
      document.removeEventListener("mouseup", handleMouseUp);
      window.removeEventListener("resize", onResize);
      window.visualViewport?.removeEventListener("resize", onResize);
      window.removeEventListener("tastatur", onResize);
      cursorWeg?.dispose();
      rahmen?.loesen();
      langWeg?.();
      tippWeg?.();
      linkAnbieter?.dispose();
      setLangMenue(null);
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("online", onVisible);
      try {
        wsRef.current?.close();
      } catch {
        /* egal */
      }
      wsRef.current = null;
      term.dispose();
    };
  }, [name, sid]);

  // Kopier-Modus (Issue #6): der Puffer (inkl. Scrollback) als ganz normal
  // markierbarer Text in einem Overlay — umgeht die xterm-Auswahl komplett
  // und funktioniert damit unabhängig davon, was die laufende TUI mit der
  // Maus macht. Auf dem Handy (kein Shift+Ziehen möglich) der einzige Weg.
  // Schnappschuss beim Öffnen; umbrochene Zeilen werden zu logischen Zeilen
  // zusammengesetzt (nur echte Zeilenenden werden getrimmt, sonst gingen
  // Leerzeichen an Umbruchgrenzen verloren).
  const bufferToText = (buf) => {
    // Dieselbe Zeilenzählung wie beim langen Druck (termAbsatz.js) — sonst
    // landet „Markieren …" in der falschen Zeile.
    const parts = logischeZeilen(buf).map((z) => z.text);
    // Eine TUI füllt Zeilen mit echten Leerzeichen auf — die schneidet xterm
    // nicht ab, also hier (termKopie.js).
    return zeilenEnden(parts.join("\n")).replace(/\s+$/, "");
  };

  const openCopyMode = (markiere = null) => {
    const term = termRef.current;
    if (!term) return;
    // Im Alt-Screen (TUI wie Claude Code) hat der aktive Puffer KEINEN
    // Scrollback — was vor dem TUI-Start im Terminal stand, liegt aber noch
    // in buffer.normal und wird vorangestellt (Issue #8). Den Verlauf
    // innerhalb der TUI-Sitzung liefert nur der Server-Puffer (Knopf
    // "Voller Verlauf"), das Overlay sagt das ehrlich dazu.
    const alt = term.buffer.active.type === "alternate";
    const text = alt
      ? [bufferToText(term.buffer.normal), bufferToText(term.buffer.active)]
          .filter(Boolean)
          .join("\n")
      : bufferToText(term.buffer.active);
    setCopied(false);
    // markiere = {von, bis} logische Zeilen des aktiven Puffers; im Alt-Screen
    // steht der normale Puffer davor (dessen Zeilen mitzählen).
    let mark = null;
    if (markiere) {
      const vorn = alt ? logischeZeilen(term.buffer.normal).length : 0;
      mark = { von: markiere.von + vorn, bis: markiere.bis + vorn };
    }
    setCopyView({ text, alt, full: false, spalten: term.cols, markiere: mark });
  };

  // Serverseitigen Replay-Puffer laden — der echte Sitzungsverlauf, vom
  // Alt-Screen unberührt (ANSI-bereinigt vom Backend).
  const loadFullBuffer = async () => {
    try {
      const data = await getSshBuffer(name, sid);
      setCopied(false);
      setCopyView((v) => v && { ...v, text: zeilenEnden(data.text), full: true });
    } catch {
      /* Session weg oder Netzfehler — der Schnappschuss bleibt stehen */
    }
  };

  const refreshCopyMode = () => {
    if (copyView?.full) loadFullBuffer();
    else openCopyMode();
  };

  kopierModusRef.current = () => openCopyMode();

  // 🖱 App ⇄ ✂ Markieren (Issue #68): nur dieser Tab, sofort, ohne Reconnect.
  const mausUmschalten = () => {
    const neu = mausModusRef.current === "app" ? "markieren" : "app";
    mausModusRef.current = neu;
    setMausModus(neu);
    setRadHinweis(false);
    mausRef.current?.setze(neu);
  };

  const closeCopyMode = () => {
    setCopyView(null);
    zurueckFokus();
  };

  // Markierten Ausschnitt kopieren (auch über das Kopieren-Menü am Handy):
  // aufgeräumt wie die Auswahl im Terminal. Im Schnappschuss kennen wir die
  // Breite und setzen umbrochene Links/Befehle zusammen; der volle Verlauf
  // vom Server ist ein Mitschnitt ohne feste Breite.
  const ausschnittKopieren = (e) => {
    const auswahl = window.getSelection();
    const roh = auswahl?.toString();
    if (!roh || !e.clipboardData) return;
    let versatz = 0;
    try {
      const anfang = auswahl.getRangeAt(0);
      const davor = document.createRange();
      davor.selectNodeContents(e.currentTarget);
      davor.setEnd(anfang.startContainer, anfang.startOffset);
      const text = davor.toString();
      versatz = text.length - (text.lastIndexOf("\n") + 1);
    } catch {
      /* Auswahl beginnt außerhalb — dann eben ohne Versatz */
    }
    e.clipboardData.setData(
      "text/plain",
      kopierSauber(roh, { spalten: copyView.full ? 0 : copyView.spalten, versatz }),
    );
    e.preventDefault();
    // Kopiert = fertig: zurück ins Terminal (08.11.2026).
    setTimeout(() => {
      closeCopyMode();
      kurzKopiert();
    }, 0);
  };

  // Markierung im Overlay per Knopf kopieren — am Handy zeigt Android für
  // eine vom Programm gesetzte Markierung kein eigenes Kopieren-Menü.
  const markierungKopieren = () => {
    const roh = window.getSelection()?.toString();
    if (!roh) return;
    copyText(kopierSauber(roh, { spalten: copyView.full ? 0 : copyView.spalten }), null);
    closeCopyMode();
    kurzKopiert();
  };

  const copyAll = () => {
    copyText(copyView.text, null);
    closeCopyMode();
    kurzKopiert();
  };

  const kurzKopiert = () => {
    setKopiertHinweis(true);
    setTimeout(() => setKopiertHinweis(false), 1500);
  };

  // Aus dem Langdruck-Menü
  const langKopieren = (text) => {
    const term = termRef.current;
    copyText(kopierSauber(text, { spalten: term?.cols || 0 }), null);
    setLangMenue(null);
    kurzKopiert();
  };
  const langMarkieren = () => {
    const tr = langMenue?.treffer;
    setLangMenue(null);
    if (tr) openCopyMode({ von: tr.von, bis: tr.bis });
  };

  const overlayBtn =
    "rounded border border-slate-600 px-2 py-0.5 text-xs text-slate-200 hover:bg-slate-700";

  return (
    <div className="flex h-full w-full flex-col">
      <div
        ref={huelleRef}
        className="relative min-h-0 w-full flex-1"
        // Datei aufs Terminal ziehen / Bild einfügen (Issue #53)
        onDragOver={(e) => {
          if (!anhangMoeglich || !Array.from(e.dataTransfer?.types || []).includes("Files")) return;
          e.preventDefault();
          setZieht(true);
        }}
        onDragLeave={() => setZieht(false)}
        onDrop={(e) => {
          setZieht(false);
          if (!anhangMoeglich || !Array.from(e.dataTransfer?.types || []).includes("Files")) return;
          e.preventDefault();
          ausDrop(e.dataTransfer).then(dateienHochladen, (err) =>
            setAnhang({ fehler: t("Upload fehlgeschlagen: {0}", err.message || err) }));
        }}
        onPasteCapture={(e) => {
          const dateien = e.clipboardData?.files;
          if (!anhangMoeglich || !dateien?.length) return; // Text: xterm fügt wie immer ein
          e.preventDefault();
          e.stopPropagation();
          dateienHochladen(dateien);
        }}
      >
        <div ref={ref} className="h-full w-full" />
        {zieht && (
          <div className="pointer-events-none absolute inset-1 z-30 flex items-center justify-center rounded border-2 border-dashed border-sky-400 bg-slate-900/80 text-sm text-sky-200">
            {t("Loslassen: Datei auf {0} laden, Pfad in die Eingabe", name)}
          </div>
        )}
        {anhang && (
          <div
            className={`pointer-events-none absolute bottom-2 left-1/2 z-30 max-w-[92%] -translate-x-1/2 rounded border px-2 py-1 text-center text-[11px] ${
              anhang.fehler
                ? "border-red-500 bg-slate-900/95 text-red-300"
                : "border-sky-500 bg-slate-900/95 text-sky-200"
            }`}
          >
            {anhang.fehler || anhang.text}
          </div>
        )}
        {kopiertHinweis && (
          <div className="pointer-events-none absolute left-1/2 top-2 z-30 -translate-x-1/2 rounded border border-emerald-600 bg-slate-900/90 px-2 py-1 text-[11px] text-emerald-300">
            {t("✓ kopiert")}
          </div>
        )}
        {langMenue && (
          <>
            <div className="absolute inset-0 z-20" onPointerDown={() => setLangMenue(null)} />
            <div
              className="absolute z-30 w-60 max-w-[90%] rounded-md border border-slate-600 bg-slate-900 p-1 shadow-xl"
              style={{
                left: Math.max(4, Math.min(langMenue.x - 120, (huelleRef.current?.clientWidth || 300) - 244)),
                top: Math.max(4, Math.min(langMenue.y + 12, (huelleRef.current?.clientHeight || 300) - (langMenue.link && langMenue.treffer ? 290 : 160))),
              }}
            >
              {langMenue.link ? (
                <>
                  <div data-link-ziel className="break-all px-2 py-1 font-mono text-[11px] text-sky-300 line-clamp-3">
                    {langMenue.link}
                  </div>
                  <a
                    data-link-oeffnen
                    href={oeffenbar(langMenue.link)}
                    target="_blank"
                    rel="noopener noreferrer"
                    onClick={() => setLangMenue(null)}
                    className="block w-full rounded px-2 py-2 text-left text-sm text-slate-100 hover:bg-slate-700"
                  >
                    {t("Link öffnen ↗")}
                  </a>
                  <button
                    data-link-kopieren
                    onClick={() => {
                      copyText(langMenue.link, null);
                      setLangMenue(null);
                      kurzKopiert();
                    }}
                    className="block w-full rounded px-2 py-2 text-left text-sm text-slate-100 hover:bg-slate-700"
                  >
                    {t("Link kopieren")}
                  </button>
                </>
              ) : null}
              {langMenue.treffer ? (
                <>
                  <div className={`truncate px-2 py-1 text-[11px] text-slate-400 ${langMenue.link ? "mt-1 border-t border-slate-700" : ""}`}>
                    {langMenue.treffer.zeile}
                  </div>
                  <button onClick={() => langKopieren(langMenue.treffer.zeile)} className="block w-full rounded px-2 py-2 text-left text-sm text-slate-100 hover:bg-slate-700">
                    {t("Zeile kopieren")}
                  </button>
                  <button onClick={() => langKopieren(langMenue.treffer.absatz)} className="block w-full rounded px-2 py-2 text-left text-sm text-slate-100 hover:bg-slate-700">
                    {t("Absatz kopieren")}
                  </button>
                  <button onClick={langMarkieren} className="block w-full rounded px-2 py-2 text-left text-sm text-slate-100 hover:bg-slate-700">
                    {t("Markieren …")}
                  </button>
                </>
              ) : null}
            </div>
          </>
        )}
        {takenOver && !copyView && (
          <div className="absolute left-1/2 top-2 z-10 flex -translate-x-1/2 items-center gap-2 rounded border border-amber-600 bg-slate-900/90 px-2 py-1 text-[11px] text-amber-300">
            <span>{t("Sitzung in einem anderen Fenster übernommen")}</span>
            <button
              onClick={() => reconnectRef.current?.()}
              className="rounded border border-amber-500 px-2 py-0.5 text-amber-200 hover:bg-amber-900"
            >
              {t("Wieder verbinden")}
            </button>
          </div>
        )}
        {hinweis && !takenOver && !copyView && (
          <div className="pointer-events-none absolute left-1/2 top-2 z-10 max-w-[92%] -translate-x-1/2 rounded border border-amber-600 bg-slate-900/90 px-2 py-1 text-center text-[11px] text-amber-300">
            {hinweis} · {t("Getipptes wird nachgeliefert")}
          </div>
        )}
        {radHinweis && !copyView ? (
          <div className="pointer-events-none absolute right-2 top-1 z-10 max-w-[90%] rounded border border-slate-600 bg-slate-900/85 px-2 py-0.5 text-[10px] text-slate-300">
            {t("Mausrad blättert hier nicht, solange ✂ Markieren aktiv ist — Verlauf: ⎘, Maus zurückgeben: 🖱")}
          </div>
        ) : (
          <MausHinweis
            captured={mouseCaptured}
            appWill={appWillMaus}
            modus={mausModus}
            verdeckt={!!copyView}
          />
        )}
        {copyView && (
          <div className="absolute inset-0 z-20 flex flex-col bg-slate-900/95">
            <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-slate-700 px-2 py-1">
              <span className="text-xs font-semibold text-slate-300">
                {t("Kopier-Modus — Text frei markierbar")}
              </span>
              {copyView.full ? (
                <span className="text-[10px] text-slate-400">
                  {t("voller Sitzungsverlauf (Server)")}
                </span>
              ) : copyView.alt ? (
                <span className="text-[10px] text-amber-400">
                  {t("TUI aktiv — nur Bildschirm + Verlauf davor; alles: „Voller Verlauf“")}
                </span>
              ) : null}
              <span className="flex-1" />
              {!copyView.full && (
                <button onClick={loadFullBuffer} className={overlayBtn}>
                  {t("Voller Verlauf")}
                </button>
              )}
              <button onClick={refreshCopyMode} className={overlayBtn}>
                {t("Aktualisieren")}
              </button>
              <button onPointerDown={(e) => e.preventDefault()} onClick={markierungKopieren} className={overlayBtn}>
                {t("Markierung kopieren")}
              </button>
              <button onClick={copyAll} className={overlayBtn}>
                {copied ? t("✓ kopiert") : t("Alles kopieren")}
              </button>
              <button onClick={closeCopyMode} className={overlayBtn}>
                {t("Schließen")}
              </button>
            </div>
            <pre
              // neuer Inhalt (Aktualisieren, Voller Verlauf) = neues Element,
              // damit Scrollen/Vormarkieren im ref erneut greift
              key={`${copyView.full ? "voll" : "bild"}-${copyView.text.length}`}
              onCopy={ausschnittKopieren}
              // beim Öffnen ans Ende scrollen — da steht das Aktuelle
              ref={(el) => {
                if (!el || el.dataset.bereit === "1") return;
                el.dataset.bereit = "1";
                const m = copyView.markiere;
                const knoten = el.firstChild;
                if (!m || !knoten) {
                  el.scrollTop = el.scrollHeight;
                  return;
                }
                // Langer Druck → „Markieren …": Absatz vormarkieren und hinscrollen.
                const zeilen = copyView.text.split("\n");
                const anfang = zeilen.slice(0, m.von).reduce((n, z) => n + z.length + 1, 0);
                const ende = zeilen.slice(0, m.bis + 1).reduce((n, z) => n + z.length + 1, 0) - 1;
                try {
                  const r = document.createRange();
                  r.setStart(knoten, Math.min(anfang, knoten.length));
                  r.setEnd(knoten, Math.max(0, Math.min(ende, knoten.length)));
                  const sel = window.getSelection();
                  sel.removeAllRanges();
                  sel.addRange(r);
                  const zh = el.scrollHeight / Math.max(1, zeilen.length);
                  el.scrollTop = Math.max(0, m.von * zh - el.clientHeight / 3);
                } catch {
                  el.scrollTop = el.scrollHeight;
                }
              }}
              className="min-h-0 flex-1 select-text overflow-auto whitespace-pre px-2 py-1 font-mono text-[13px] leading-snug text-slate-200"
            >
              {copyView.text}
            </pre>
          </div>
        )}
      </div>
      <input
        ref={anhangRef}
        type="file"
        multiple
        className="hidden"
        onChange={(e) => {
          dateienHochladen(e.target.files);
          e.target.value = ""; // dieselbe Datei erneut wählbar
        }}
      />
      {textZeile && (
        <div className="flex shrink-0 items-center gap-1 border-t border-slate-700 bg-slate-900 px-1 py-1">
          <input
            ref={zeileRef}
            autoFocus
            placeholder={t("Text hier tippen — Wortvorschläge funktionieren")}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                zeileSenden(true);
              }
            }}
            className="min-w-0 flex-1 rounded bg-slate-800 px-2 py-1.5 text-sm text-slate-100 placeholder-slate-500 focus:outline-none"
          />
          {/* pointerdown abfangen: die Knöpfe dürfen dem Input nicht den
              Fokus klauen, sonst klappt die Bildschirmtastatur zu */}
          <button
            onPointerDown={(e) => e.preventDefault()}
            onClick={() => zeileSenden(false)}
            title={t("Text nur einfügen (ohne Enter)")}
            className="shrink-0 rounded bg-slate-700 px-2.5 py-1.5 text-xs text-slate-200"
          >
            →
          </button>
          <button
            onPointerDown={(e) => e.preventDefault()}
            onClick={() => zeileSenden(true)}
            title={t("Text senden (mit Enter)")}
            className="shrink-0 rounded bg-sky-600 px-2.5 py-1.5 text-xs font-semibold text-white"
          >
            ⏎
          </button>
        </div>
      )}
      {!ohneStatus && sid.startsWith("p:") && <FreigabeLeiste name={name} projekt={sid.slice(2)} onTaste={freigeben} />}
      {schnellAuf && (
        <Schnellbefehle onText={textSenden} onTasten={tastenSenden} onZu={() => setSchnellAuf(false)} />
      )}
      <KeyBar
        onSchnell={() => setSchnellAuf(true)}
        mods={mods}
        onToggleMod={toggleMod}
        onKey={handleKey}
        onSchrift={schriftAendern}
        onAnhang={anhangMoeglich ? () => anhangRef.current?.click() : undefined}
        anhangLaeuft={!!anhang && !anhang.fehler}
        onTastatur={() =>
          tastaturOffen() ? tastaturSchliessen() : termRef.current?.focus()
        }
        textActive={textZeile}
        onTextMode={() => {
          setTextZeile((v) => !v);
          if (textZeile) zurueckFokus(); // beim Schließen zurück ins Terminal
        }}
        // ⎘ ist ein Umschalter (Issue #10): im Kopier-Modus schließt er ihn —
        // gerade auf dem Handy ist er derselbe Knopf an derselben Stelle,
        // statt des weit entfernten "Schließen" am oberen Overlay-Rand.
        copyActive={!!copyView}
        onCopyMode={() => (copyView ? closeCopyMode() : openCopyMode())}
        mausModus={mausModus}
        onMaus={mausUmschalten}
      />
    </div>
  );
}

// Freigabe-Frage des Auto-Modus (27.12.2026): Claude Code will dafür Strg+X
// und dann Y/O — am Handy kaum zu finden. Der Projekt-Status erkennt die
// Frage (freigabe: "ctrlx"), dann stehen hier drei Knöpfe. Eigene Komponente,
// damit die Gast-Ansicht (ohneStatus) den Status gar nicht erst abfragt —
// /api/projektstatus ist für Gäste zu.
function FreigabeLeiste({ name, projekt, onTaste }) {
  const pstatus = useProjektStatus();
  const pst = statusVon(pstatus, name, projekt);
  const [weg, setWeg] = useState(0);
  if (!(pst?.zustand === "wartet" && pst.freigabe === "ctrlx" && Date.now() - weg > 8000)) return null;
  const drueck = (taste) => {
    setWeg(Date.now());
    onTaste(taste);
  };
  return (
    <div data-freigabe-leiste className="flex shrink-0 flex-wrap items-center gap-1.5 border-t border-amber-300 bg-amber-50 px-2 py-1.5 text-xs dark:border-amber-800 dark:bg-amber-950/60">
      <span className="min-w-0 flex-1 font-medium text-amber-800 dark:text-amber-200">{t("Claude fragt: trotzdem ausführen?")}</span>
      <button data-freigabe="y" onClick={() => drueck("y")} className="rounded bg-emerald-600 px-2 py-1 font-semibold text-white">{t("Ja, für diese Sitzung")}</button>
      <button data-freigabe="o" onClick={() => drueck("o")} className="rounded border border-emerald-600 px-2 py-1 text-emerald-700 dark:text-emerald-300">{t("Nur einmal")}</button>
      <button data-freigabe="nein" onClick={() => drueck("nein")} className="rounded border border-slate-300 px-2 py-1 dark:border-slate-600">{t("Nein")}</button>
    </div>
  );
}
