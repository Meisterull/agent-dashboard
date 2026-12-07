// Deutsch → Englisch. Teil des Wörterbuchs, zusammengelegt in ../sprache.js.
// Chat.jsx, TopBar.jsx, Login.jsx, QuestionsBanner.jsx.
export default {
  // Chat.jsx
  "(keine Textantwort)": "(no text reply)",
  "Verlauf löschen": "Delete history",
  "Verlauf „{0}“ endgültig löschen?": "Permanently delete history “{0}”?",
  "Löschen": "Delete",
  "Löschen fehlgeschlagen: {0}": "Delete failed: {0}",
  "Anhang fehlgeschlagen: {0}": "Attachment failed: {0}",
  "Anhänge: {0}": "Attachments: {0}",
  "Chat mit Orchestrator": "Chat with orchestrator",
  "— Verlauf —": "— history —",
  "neue Session beginnen": "start new session",
  "Neu": "New",
  "diesen Verlauf löschen": "delete this history",
  "Chatte mit dem Orchestrator — z.B. „Lege dem frontend-Agent eine Aufgabe an: erstelle login.html“.":
    "Chat with the orchestrator — e.g. “Give the frontend agent a task: create login.html.”",
  "Orchestrator denkt…": "Orchestrator is thinking…",
  "Nach dem laufenden Schritt anhalten — bereits ausgeführte Tool-Aufrufe bleiben wirksam":
    "Stop after the current step — tool calls already executed stay in effect",
  "Abbrechen": "Cancel",
  "zum Ende des Verlaufs springen": "jump to the end of the history",
  "Anhang entfernen": "Remove attachment",
  "Datei anhängen": "Attach file",
  "Nachricht an den Orchestrator…": "Message to the orchestrator…",
  "Senden": "Send",

  // TopBar.jsx
  "Session {0}…": "Session {0}…",
  "neue Session": "new session",
  "Ein Panel vollflächig, Wechsel über Tabs unten": "One panel full-screen, switch via tabs below",
  "Frei verschiebbare Fenster": "Freely movable windows",
  "Tab-Modus": "Tab mode",
  "Fenster-Modus": "Window mode",
  "Fensteranordnung auf Standard zurücksetzen": "Reset window layout to default",
  "Fenster anordnen": "Arrange windows",
  "Eigene Fensteranordnungen speichern und laden": "Save and load custom window layouts",
  "Ansichten": "Views",
  "Hell-Modus": "Light mode",
  "Dunkel-Modus": "Dark mode",
  "Einstellungen": "Settings",
  "Session-Cookie löschen und zum Login zurück": "Delete session cookie and return to login",
  "Abmelden": "Log out",

  // Login.jsx
  "Benutzer": "Username",
  "Passwort": "Password",
  "prüft…": "checking…",
  "Anmelden": "Log in",

  // QuestionsBanner.jsx
  "Rückfrage ohne Antwort schließen": "Close question without an answer",
  "Rückfrage von {0} ohne Antwort schließen?\nEin Task, der nur auf sie wartet, scheitert dabei mit Klartext und liegt danach wiederanlauffähig in .failed/.":
    "Close the question from {0} without an answer?\nA task waiting only on it fails with a plain-text reason and ends up rerunnable in .failed/.",
  "Grund (optional)": "Reason (optional)",
  "Schließen": "Close",
  "fragt": "asks",
  "Antwort…": "Answer…",
  "Antworten": "Reply",
  "Ohne Antwort schließen — der wartende Task scheitert mit Klartext":
    "Close without an answer — the waiting task fails with a plain-text reason",
  "Offene Rückfragen ({0})": "Open questions ({0})",
  "Keine Rückfrage an dich": "No question for you",
  "Letzte Aktualisierung fehlgeschlagen — angezeigt wird der letzte bekannte Stand.":
    "Last update failed — showing the last known state.",
  "Verbindung gestört": "Connection disrupted",
  "{0} Rückfrage zwischen Agenten": "{0} question between agents",
  "{0} Rückfragen zwischen Agenten": "{0} questions between agents",
  "Orchestrator-Fehler": "Orchestrator error",
  "Keine Antwort vom Server nach {0} s — Netz prüfen; der Text bleibt in der Eingabe.":
    "No answer from the server after {0} s — check the network; your text stays in the input.",
  "Stream abgerissen — der Orchestrator arbeitet weiter; die Antwort erscheint danach im Verlauf (Session neu öffnen).":
    "Stream interrupted — the orchestrator keeps working; the reply will appear in the history afterwards (reopen the session).",
  "Geteilte Dateien konnten nicht hochgeladen werden — bitte im Chat neu anhängen.":
    "Shared files could not be uploaded — please attach them again in the chat.",
  "Fragen, die Agenten untereinander stellen — beantworten kann sie auch der gefragte Agent selbst":
    "Questions agents ask each other — the asked agent itself can answer them too",
  // Issue #80 — Modell und Reasoning je Unterhaltung
  "vom Modell nicht unterstützt": "not supported by the model",
  "Modell und Reasoning-Stufe dieser Unterhaltung": "Model and reasoning level of this conversation",
  "Dieses Modell kennt keine Denk-Stufen.": "This model has no reasoning levels.",
  "Gilt für diese Unterhaltung, ab der nächsten Nachricht.": "Applies to this conversation, from the next message on.",
  "„aus“ schaltet das Denken ab; ob ein Modell die Stufen unterscheidet, entscheidet es selbst.": "“off” disables thinking; whether a model distinguishes the levels is up to the model.",
  "Welche Stufen das Modell annimmt, hat der Anbieter nicht verraten.": "The provider did not reveal which levels the model accepts.",
  // Issue #80 B — Leitstand
  "Leitstand": "Control room",
  "Im Chat antwortet dann eine echte Claude-Code-Sitzung auf dieser Maschine — als Orchestrator, mit denselben Werkzeugen und Skills wie jede Sitzung dort. Lesen und Dashboard-Werkzeuge sind frei; Schreiben und Befehle fragt sie im Chat an.": "The chat is then answered by a real Claude Code session on this machine — as the orchestrator, with the same tools and skills as any session there. Reading and dashboard tools are free; writing and commands are requested in the chat.",
  "— keine (Leitstand aus) —": "— none (control room off) —",
  "Arbeitsverzeichnis, z. B. /home/dev/leitstand": "Working directory, e.g. /home/dev/leitstand",
  "Port auf der Maschine": "Port on the machine",
  "neue Post von selbst zustellen": "deliver new mail automatically",
  "prüfen und übernehmen": "check and apply",
  "Leitstand ausschalten": "Switch off control room",
  "an: {0} · Kanal bereit": "on: {0} · channel ready",
  "an: {0} · Kanal entsteht (bis 20 s)": "on: {0} · channel starting (up to 20 s)",
  "{0} gefunden, Claude Code {1}": "{0} found, Claude Code {1}",
  "Im Terminal der Leitstand-Maschine (im Arbeitsverzeichnis) fortsetzen: {0}": "Continue in the terminal of the control-room machine (in its working directory): {0}",
  "Wer antwortet": "Who answers",
  "Leitstand auf {0} — steht für diese Unterhaltung fest.": "Control room on {0} — fixed for this conversation.",
  "Eingebauter Orchestrator — steht für diese Unterhaltung fest.": "Built-in orchestrator — fixed for this conversation.",
  "Leitstand ({0})": "Control room ({0})",
  "Eingebauter Orchestrator": "Built-in orchestrator",
  "Standard (Profil der Maschine)": "Default (machine profile)",
  "Der Leitstand möchte ausführen:": "The control room wants to run:",
  "Leitstand auf {0} arbeitet…": "Control room on {0} is working…",
  "Neue Post von selbst an die zuletzt benutzte Leitstand-Unterhaltung (höchstens 6× je Stunde)": "Deliver new mail automatically to the most recently used control-room conversation (at most 6× per hour)",
};
