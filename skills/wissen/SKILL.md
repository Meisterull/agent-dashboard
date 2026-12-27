---
name: wissen
description: Gemeinsamen Wissensspeicher des Agent-Dashboards benutzen — dauerhafte Fakten und Entscheidungen aus allen Projekten nachschlagen (wissen_suchen) und eigene Erkenntnisse ablegen (wissen_merken). Verwenden, bevor du an etwas arbeitest, das du in diesem Projekt noch nicht kennst (eine Maschine, ein Dienst, ein Kunde, ein Werkzeug, eine Vorliebe des Menschen), wenn du eine Falle samt Lösung gefunden oder eine Entscheidung mit Begründung getroffen hast, die auch andere Projekte betrifft, oder wenn der Mensch sagt „merk dir das“ bzw. „schau im Wissen nach“.
---

# Wissensspeicher

Alle Projekte und Agenten des Dashboards teilen sich einen Wissensspeicher.
Was ein Projekt herausgefunden hat, soll das nächste nicht noch einmal lernen
müssen — und der Mensch soll es nicht jedem Agenten neu erklären.

## Nachschlagen

`wissen_suchen(frage, project)` — `project` ist der Name deines Projekts (der
Ordner bzw. das Projekt-Terminal, in dem du arbeitest). Davon hängt ab, ob du
Firmen- oder Privatwissen siehst; ohne `project` gilt das Konto der Maschine.

Such, bevor du an etwas Fremdem arbeitest: eine andere Maschine, ein Dienst,
ein Kunde, ein Werkzeug mit Eigenheiten. Frag in eigenen Worten
(„chmod über SFTP auf Windows“), nicht mit einem einzelnen Stichwort.

Treffer mit `veraltet: true` sind lange nicht bestätigt. Prüfst du dabei, dass
sie noch stimmen: `wissen_bestaetigen(id)`. Stimmen sie nicht mehr:
`wissen_korrigieren(id, text=…)` (der ganze neue Text).

## Merken

`wissen_merken(titel, text, project, art, fuer_alle, schlagworte)`

Hinein gehört, was **über deine Aufgabe hinaus dauerhaft gilt**:

- **Fakt** (`art="fakt"`): Maschinen und Dienste („Backup auf dem Server läuft
  um 3 Uhr“), Eigenheiten und Fallen samt Lösung („der Windows-PC kann kein
  chmod über SFTP — Rechte mit icacls setzen“), Vorlieben des Menschen und
  seiner Kunden.
- **Entscheidung** (`art="entscheidung"`): was entschieden wurde und warum
  („Orchestrator läuft über Ollama, weil …“) — wenn es auch andere Projekte
  betrifft.

Nicht hinein:

- Tagesstand, offene Aufgaben, „ich habe gerade X gemacht“ (dafür gibt es das
  Lagebild und deine Fertigmeldung).
- Schritt-für-Schritt-Anleitungen (das wären Skills).
- Was nur genau diese Datei oder diesen Bug betrifft.
- **Geheimnisse** — Passwörter, Tokens, Schlüssel lehnt das Tool ab. Schreib
  stattdessen, WO sie liegen („DB-Passwort steht in secrets/db.env“).
- Spoiler (Täter, Auflösungen, Lösungen von Rätseln und Geschichten).

`titel` kurz und so, wie man danach suchen würde. `text` 1–5 ganze Sätze, die
ohne den Rest deiner Sitzung verständlich sind. `fuer_alle=true`, wenn es
nicht vor allem dein Projekt betrifft.

Gibt es schon Ähnliches, legt das Tool NICHT an und liefert `aehnlich`. Dann:
den passenden vorhandenen Eintrag mit `wissen_korrigieren` ergänzen (alten
Text mitschicken), oder — wenn es wirklich etwas anderes ist — mit
`trotzdem=true` neu anlegen. Widerspricht deine Erkenntnis einem Eintrag,
leg den neuen mit `widerspricht=<id>` an: der Mensch bekommt einen Hinweis
und entscheidet.

Neue Einträge sieht der Mensch in der Sammelstelle. Merk dir lieber eine gute
Sache als fünf halbe.
