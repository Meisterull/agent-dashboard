// Deutsch → Englisch. Teil des Wörterbuchs, zusammengelegt in ../sprache.js.
export default {
  // Issue #68 — Maus für die App oder zum Markieren, Hinweis aus/kurz/immer
  "✂ Markieren — Maus für App: 🖱": "✂ Selecting — give the mouse to the app: 🖱",
  "Hinweis aus — wieder einschalten: Einstellungen → Terminal": "Hint off — switch it back on: Settings → Terminal",
  "Hinweis nicht mehr zeigen": "Do not show this hint again",
  "kurz": "brief",
  "immer": "always",
  "Wirkt sofort und nur auf diesem Gerät.": "Takes effect immediately and only on this device.",
  "Maus-Hinweis im Terminal": "Mouse hint in the terminal",
  "Maus in neuen Terminals": "Mouse in new terminals",
  "Wisch-Tempo (Finger)": "Swipe speed (finger)",
  "1,5×": "1.5×",
  "Wisch-Tempo: so viele Zeilen rollt der Verlauf je Zeile Fingerweg — der Schwung nach dem Loslassen wird mit schneller. 1× = genau mit dem Finger.":
    "Swipe speed: how many lines the scrollback moves per line of finger travel — the fling after letting go speeds up too. 1× = exactly with the finger.",
  "🖱 für die App": "🖱 for the app",
  "✂ zum Markieren": "✂ for selecting",
  "„kurz“ zeigt den Hinweis 4 s, wenn eine App die Maus übernimmt. „✂ zum Markieren“: Ziehen markiert wie gewohnt, Klicks und Mausrad erreichen tmux/Claude Code dann nicht — den Verlauf zeigt der Kopier-Modus (⎘). Je Terminal umschaltbar mit 🖱/✂ in der Tastenleiste.":
    "“brief” shows the hint for 4 s when an app takes over the mouse. “✂ for selecting”: dragging selects as usual, clicks and the mouse wheel then do not reach tmux/Claude Code — the copy mode (⎘) shows the history. Switchable per terminal with 🖱/✂ in the key bar.",
  "Mausrad blättert hier nicht, solange ✂ Markieren aktiv ist — Verlauf: ⎘, Maus zurückgeben: 🖱":
    "The mouse wheel does not scroll here while ✂ selecting is active — history: ⎘, give the mouse back: 🖱",
  "✂ Markieren ist aktiv: Ziehen markiert, Strg+C kopiert. Klicks und Mausrad erreichen die App (tmux, Claude Code) nicht — den Verlauf zeigt ⎘. Antippen gibt der App die Maus zurück.":
    "✂ Selecting is active: dragging selects, Ctrl+C copies. Clicks and the mouse wheel do not reach the app (tmux, Claude Code) — ⎘ shows the history. Tap to give the mouse back to the app.",
  "🖱 Die App darf die Maus steuern (tmux, Claude Code). Antippen hält die Maus zurück — dann markiert Ziehen ganz normal.":
    "🖱 The app may control the mouse (tmux, Claude Code). Tap to hold the mouse back — dragging then selects as usual.",
  "Datei auf diese Maschine hochladen — der Pfad wird in die Eingabe eingefügt (auch: Datei aufs Terminal ziehen, Bild einfügen)":
    "Upload a file to this machine — its path is inserted into the input (also: drag a file onto the terminal, paste an image)",
  "lädt {0} Datei(en) auf {1} …": "uploading {0} file(s) to {1} …",
  "lädt {0} ({1}/{2}) — {3} %": "uploading {0} ({1}/{2}) — {3} %",
  "Upload fehlgeschlagen: {0}": "Upload failed: {0}",
  "Loslassen: Datei auf {0} laden, Pfad in die Eingabe": "Drop: upload file to {0}, path goes into the input",
  // KeyBar.jsx — Tasten-Labels (nur die, die sich vom Englischen unterscheiden;
  // Esc/Tab/Alt/Shift/Pfeile/⏎/^C bleiben identisch und brauchen keinen Eintrag)
  "Strg": "Ctrl",
  "Entf": "Del",
  "Pos1": "Home",
  "Ende": "End",
  "Bild↑": "PgUp",
  "Bild↓": "PgDn",

  // KeyBar.jsx — Knopf-Titel
  "Kopier-Modus ein/aus: Terminal-Inhalt als frei markierbarer Text — funktioniert auch, wenn eine TUI (z.B. Claude Code) die Maus abfängt":
    "Copy mode on/off: terminal content as freely selectable text — also works when a TUI (e.g. Claude Code) captures the mouse",
  "Textzeile ein/aus: mit der Handy-Tastatur samt Wortvorschlägen schreiben und am Stück senden — Vorschläge direkt ins Terminal verdoppeln den Text":
    "Text line on/off: type with the phone keyboard including word suggestions and send it all at once — suggestions typed directly into the terminal duplicate the text",
  "Bildschirmtastatur ein- oder ausblenden": "Show or hide the on-screen keyboard",
  "Schrift kleiner": "Smaller font",
  "Schrift größer": "Larger font",

  // Terminal.jsx — Systemmeldungen im Terminal-Puffer
  "[Sitzung in anderem Fenster übernommen]": "[session taken over in another window]",

  // Terminal.jsx — Verbindungs-Badge (termVerbindung.js)
  "Verbindung unterbrochen — neuer Versuch in {0}s": "Connection lost — retrying in {0}s",
  "Verbindung eingeschlafen — verbinde neu…": "Connection went silent — reconnecting…",
  "Getipptes wird nachgeliefert": "Typed input will be delivered",

  // Terminal.jsx — Übernahme-Badge
  "Sitzung in einem anderen Fenster übernommen": "Session taken over in another window",
  "Wieder verbinden": "Reconnect",

  // Terminal.jsx — Maus-Erfassungs-Hinweis
  "App steuert die Maus — Markieren: Shift+Ziehen (Mac: ⌥) · Touch: ⎘":
    "App is controlling the mouse — select: Shift+drag (Mac: ⌥) · touch: ⎘",

  // Terminal.jsx — Kopier-Modus-Overlay
  "Kopier-Modus — Text frei markierbar": "Copy mode — text freely selectable",
  "voller Sitzungsverlauf (Server)": "full session history (server)",
  "TUI aktiv — nur Bildschirm + Verlauf davor; alles: „Voller Verlauf“":
    "TUI active — only screen + history before it; for everything: \"Full history\"",
  "Voller Verlauf": "Full history",
  "Aktualisieren": "Refresh",
  "✓ kopiert": "✓ copied",
  "Alles kopieren": "Copy all",
  "Markierung kopieren": "Copy selection",
  // Terminal.jsx — Kopier-Menü bei langem Druck (termLangdruck.js)
  "Zeile kopieren": "Copy line",
  "Link öffnen ↗": "Open link ↗",
  "Link kopieren": "Copy link",
  "Absatz kopieren": "Copy paragraph",
  "Markieren …": "Select …",
  "Schließen": "Close",

  // Terminal.jsx — Textzeile
  "Text hier tippen — Wortvorschläge funktionieren": "Type text here — word suggestions work",
  "Text nur einfügen (ohne Enter)": "Insert text only (no Enter)",
  "Text senden (mit Enter)": "Send text (with Enter)",

  // TerminalPanel.jsx
  "keine Verbindungen": "no connections",
  "Session beenden": "End session",
  "Session „{0}“ wirklich beenden?\nDie Shell auf dem Agenten-PC wird gekillt — Laufendes geht verloren.":
    "Really end session \"{0}\"?\nThe shell on the agent PC will be killed — unsaved work is lost.",
  "Beenden": "End",
  "Fehler": "Error",
  "Beenden fehlgeschlagen: {0}": "Ending failed: {0}",
  "Session läuft": "Session running",
  "Fenster schließen (Session läuft weiter)": "Close window (session keeps running)",
  "Weiteres Terminal auf dieser Verbindung öffnen": "Open another terminal on this connection",
  "In das nächste Terminal-Fenster legen": "Move to the next terminal window",
  "Terminal-Fenster verdoppeln (legt ein zweites daneben)": "Duplicate terminal window (places a second one beside it)",
  "Dieses Terminal-Fenster schließen (Sessions laufen weiter)": "Close this terminal window (sessions keep running)",
  "Terminal {0}": "Terminal {0}",
  "Verbindungen verwalten / neue anlegen": "Manage connections / create new",
  "Verbindung wählen, um ein Terminal zu öffnen": "Select a connection to open a terminal",

  // TerminalPanel.jsx — Projekt-Terminals (11.10.2026)
  "Projekt-Terminal öffnen (Claude Code in tmux)": "Open project terminal (Claude Code in tmux)",
  "Projekt-Terminal beenden": "End project terminal",
  "Projekt-Terminal „{0}“ wirklich beenden?\nDie tmux-Sitzung auf dem Zielrechner wird samt Claude Code gekillt. Die Unterhaltung bleibt — `claude --continue` holt sie zurück.":
    "Really end project terminal \"{0}\"?\nThe tmux session on the target machine is killed along with Claude Code. The conversation remains — `claude --continue` brings it back.",

  // ConnectionsModal.jsx — Projekte
  "Projekte": "Projects",
  "Projekt-Terminals: je Projekt eine dauerhafte Claude-Code-Sitzung (tmux) im Projektordner — Knopf 📁 in der Terminal-Leiste.":
    "Project terminals: one persistent Claude Code session (tmux) per project in its folder — 📁 button in the terminal bar.",
  "Name": "Name",
  "Pfad auf dem Zielrechner": "Path on the target machine",
  "Startbefehl": "Start command",
  "+ Projekt": "+ project",
  "Speichern": "Save",
  "gespeichert ✓": "saved ✓",
  "speichert…": "saving…",
  "Projekt entfernen": "Remove project",
  // 27.12.2026 — Projekt-Status, Wähler, ⚡ Schnellbefehle, Teilen, aufgeräumte Leisten
  "Projekt suchen …": "Search project …",
  "Wartet auf dich ({0})": "Waiting for you ({0})",
  "Offen": "Open",
  "Shell": "Shell",
  "+ Terminal": "+ Terminal",
  "Verbindungen und Projekte verwalten": "Manage connections and projects",
  "wartet auf dich": "waiting for you",
  "kein Claude": "no Claude",
  "Terminal wählen …": "Choose terminal …",
  "Projekte, die auf dich warten": "Projects waiting for you",
  "Schnellbefehle (/clear, weiter, eigene Textbausteine) — am PC auch Strg+Leertaste": "Quick commands (/clear, continue, your own snippets) — on a PC also Ctrl+Space",
  "Weniger Tasten": "Fewer keys",
  "Mehr Tasten: Pfeile, Pos1/Ende, Kopieren, Schrift …": "More keys: arrows, Home/End, copy, font …",
  "Schnellbefehle": "Quick commands",
  "senden ⏎": "send ⏎",
  "nur einfügen": "insert only",
  "Eigene Befehle: Einstellungen → Schnellbefehle": "Your own commands: Settings → Quick commands",
  "Esc Esc (zurückspulen)": "Esc Esc (rewind)",
  "⇧Tab (Modus wechseln)": "⇧Tab (switch mode)",
  "Strg+C (abbrechen)": "Ctrl+C (interrupt)",
  "Stehen hinter ⚡ in der Tastenleiste (am PC auch Strg+Leertaste) — auf allen Geräten gleich. „Senden“ schickt Enter hinterher.":
    "Behind ⚡ in the key bar (on a PC also Ctrl+Space) — the same on every device. “Send” adds Enter.",
  "senden": "send",
  "Befehl": "Command",
  "Vorgabe wiederherstellen": "Restore defaults",
  "Push, wenn ein Projekt auf dich wartet oder fertig ist": "Push when a project is waiting for you or done",
  "„Wartet“ = Claude stellt eine Rückfrage oder braucht eine Freigabe; „fertig“ = nach mehr als 2 Minuten Arbeit. Nicht, solange du das Terminal gerade offen hast.":
    "“Waiting” = Claude asks a question or needs an approval; “done” = after more than 2 minutes of work. Not while you have that terminal open.",
  "Projekte, die auf dich warten — Liste öffnen": "Projects waiting for you — open the list",
  "Menü": "Menu",
  "Fenster ein-/ausblenden": "Show/hide windows",
  "Bildschirm wachhalten": "Keep screen awake",
  "lädt {0} Datei(en) …": "uploading {0} file(s) …",
  "Geteilt — wohin damit?": "Shared — where to?",
  "Das Geteilte ist nicht mehr da — bitte noch einmal teilen.": "The shared item is gone — please share it again.",
  "{0} Datei(en): {1}": "{0} file(s): {1}",
  "In den Chat": "Into the chat",
  "Landet als Entwurf im Chat-Eingabefeld.": "Lands as a draft in the chat input.",
  "Dateien gehen in den Eingang der Maschine; der Pfad wird ins Terminal eingefügt, nicht gesendet.":
    "Files go to the machine's inbox folder; the path is inserted into the terminal, not sent.",
  "Fehlgeschlagen: {0}": "Failed: {0}",
  "Übernehmen": "Apply",
};
