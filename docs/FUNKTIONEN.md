# Was das Dashboard kann

> Funktionsübersicht für Nutzer, Stand Dezember 2026. Einstieg: [README](../README.de.md) ·
> Einrichtung: [START.md](../START.md) · Technik und API: [REFERENZ.md](REFERENZ.md)

Das Agent Dashboard ist ein Leitstand für **Claude Code auf deinen eigenen Rechnern**. Du sprichst mit einem
Orchestrator, er verteilt Arbeit an die Agenten, und alles läuft in einer Oberfläche zusammen, die am Handy
genauso funktioniert wie am Schreibtisch. Diese Seite geht die Funktionen der Reihe nach durch und sagt, wo
du sie findest.

## Inhalt

1. [Chat mit dem Orchestrator](#1-chat-mit-dem-orchestrator)
2. [Agenten und Aufgaben](#2-agenten-und-aufgaben)
3. [Automatikmodus](#3-automatikmodus)
4. [Handbetrieb: interaktive Claude-Code-Sitzungen](#4-handbetrieb-interaktive-claude-code-sitzungen)
5. [Terminal](#5-terminal)
6. [Dateien](#6-dateien)
7. [Container-Fenster](#7-container-fenster)
8. [Überwachung, Verbrauch und Kosten](#8-überwachung-verbrauch-und-kosten)
9. [Push, Erinnerungen und Tagesbericht](#9-push-erinnerungen-und-tagesbericht)
10. [Sicherheit, Freigaben und Geheimnisse](#10-sicherheit-freigaben-und-geheimnisse)
11. [Rechner anbinden und einrichten](#11-rechner-anbinden-und-einrichten)
12. [Claude-Konten](#12-claude-konten)
12a. [Lagebild: Stand aller Projekte, auch unterwegs](#12a-lagebild-stand-aller-projekte-auch-unterwegs)
12b. [Gäste: einzelne Projekte für andere Menschen freigeben](#12b-gäste-einzelne-projekte-für-andere-menschen-freigeben)
13. [Arbeitsfläche und Bedienung](#13-arbeitsfläche-und-bedienung)
14. [MCP-Tools der Agenten](#14-mcp-tools-der-agenten)

---

## 1. Chat mit dem Orchestrator

- **Zwei Arten von Orchestrator.** Standard ist ein LLM im Container, entweder die Claude-API oder ein
  tool-fähiges Ollama-Modell (lokal, ohne Key). Alternativ gibt es den **Leitstand**: Eine echte
  Claude-Code-Sitzung auf einer deiner Maschinen antwortet im Chat. Du richtest ihn unter Einstellungen →
  Leitstand ein. Die Wahl gilt je Unterhaltung und bleibt danach fest.
- **Modell und Reasoning je Unterhaltung** (🧠 im Chat-Kopf). Jede Antwort zeigt, welches Modell und welche
  Stufe sie erzeugt haben.
- **Werkzeuge sichtbar.** Jeder Tool-Aufruf des Orchestrators erscheint als Chip in der Antwort, etwa
  „Task an X geschickt“ oder „Datei gelesen“.
- **Anhänge.** Dateien und ganze Ordner kannst du an eine Nachricht hängen. Der Orchestrator kann sie per
  `deliver_upload` an einen Agenten weitergeben.
- **Verlauf bleibt.** Die Unterhaltungen liegen in SQLite (`chat.db`) und überstehen Neustarts.
- **Leitstand-Post** (📬): Neue Post an den Orchestrator wird gebündelt in die zuletzt benutzte
  Leitstand-Unterhaltung gereicht, nie während eines Laufs.

## 2. Agenten und Aufgaben

- **Mailbox.** Jeder Agent hat eine Inbox und eine Outbox aus JSON-Dateien. Es gibt fünf Arten:
  `task` (Arbeit), `message` (Hinweis), `question`/`answer` (Rückfrage) und `response` (Ergebnis).
- **Agenten-Panel** (MCP-Monitor), je Agent:
  - offene, laufende und fertige Tasks, Ergebnisse aufklappbar;
  - der Abschnitt „Nachrichten“;
  - am laufenden Task: wer ihn beansprucht hat (Watcher oder Sitzung) und wie lange es still ist;
  - ✕ schließt einen hängenden Task, ↩ legt ihn zurück in die Warteschlange;
  - „✓ alles gelesen“ räumt die Nachrichten weg.
- **Rückfragen.** Ein Agent kann mitten im Task fragen. Der Task wird geparkt, und die Frage erscheint als
  Banner, auf Wunsch auch als Push. Deine Antwort stößt den Task mit Kontext wieder an. ✕ im Banner
  schließt eine Frage ohne Antwort; der Task scheitert dann mit Klartext, statt ewig zu warten. Fragen
  zwischen zwei Agenten zeigt das Banner nur eingeklappt.
- **Agent ↔ Agent.** Agenten schicken einander Tasks, Nachrichten und Fragen. Das Ergebnis geht automatisch
  an den Auftraggeber zurück.
- **Vorgänge.** Zusammengehörige Tasks über mehrere Agenten bilden einen Faden mit gemeinsamem Stand
  (`thread_status`, `thread_note`).
- **Rollen** (Agenten-Panel → Rollen): Ein zentraler Prompt mit Teilmenge der Rechte, Modell und Effort,
  etwa `review` nur lesend. Eine Rolle kann Rechte nur einschränken. Es gibt Vorlagen, die nie von selbst
  aktiv werden.
- **Geplante Tasks** (⏰): einmalig zu einem Zeitpunkt oder wiederkehrend („werktags 7:00“). Verpasste
  Termine verfallen; „nachholen“ erlaubt höchstens einen Nachzügler. ▶ startet einen Plan sofort zum Testen.
- **Agenten-Einstellungen** (⚙ am Agenten). Alles, was sonst in `agents.yaml` stünde, stellst du hier ein:
  - Modell, Reasoning-Stufe, Berechtigungen und erlaubte Werkzeuge;
  - Zeitgrenzen und Kostendeckel;
  - Subagenten-Regel, MCP-Tool-Allowlist und Konto;
  - die Schwellen für „frische Sitzung“.

  Die Werte werden streng geprüft, mit Verlauf und Zurückrollen; `agents.yaml` selbst bleibt unverändert.
- **Integrationen.** HTTP-APIs aus `integrations.yaml` werden zu Tools (`call_integration`). Jedes
  Zielsystem ist nur eine Konfig-Zeile.

## 3. Automatikmodus

Schalter je Agent im Agenten-Panel; der Not-Aus stoppt alle Agenten hart.

- **Was passiert.** Das Dashboard startet per SSH einen Watcher auf dem Rechner (das Skript wird jedes Mal
  frisch übertragen, es gibt nichts zu installieren). Er holt Tasks ab, ruft Claude Code headless auf und
  liefert das Ergebnis ab.
- **Sitzungen werden fortgesetzt.** Folgeaufgaben im selben Projekt und mit derselben Rolle laufen in
  derselben Claude-Sitzung weiter (`--resume`). Eine neue beginnt nach langer Pause, zu großem Kontext
  oder zu vielen Tasks.
- **Zeitgrenzen.** Eine Leerlaufgrenze (Stille im Lauf) und eine Gesamtgrenze. Ein abgebrochener Lauf ist
  „fortsetzbar“, `claude --resume <id>` steht im Ergebnis.
- **Wecken.** Auf Wunsch weckt nicht nur ein Task, sondern auch eine Nachricht, ein Ergebnis oder eine
  Rückfrage den Agenten. Ein Schleifenschutz ist eingebaut.
- **Projekt-Unterordner.** `project` im Task wählt den Ordner unter dem Arbeitsverzeichnis. Ist der Name
  nicht eindeutig, fragt der Agent nach.
- **Modell, Effort und Kostendeckel je Task**, aber nur innerhalb dessen, was der Agent erlaubt.
- **Verweigerte Werkzeuge** stehen ausdrücklich im Ergebnis, mit dem genauen Befehl und einem Hinweis, was
  freizugeben wäre.
- **Liegt Post zu lange**, ohne dass jemand sie abholt, meldet sich das Dashboard. Ein Knopf startet die
  Automatik dann für genau einen Lauf.
- **Zustellung in die Sitzung** (Dialog „Freigaben“): Statt headless tippt der Watcher den Task in die
  offene Claude-Code-Sitzung im Projekt-Terminal (tmux). Ist sie belegt, wartet er. Den Abschluss meldet
  die Sitzung selbst, den Verbrauch liest der Watcher aus dem Transkript.

## 4. Handbetrieb: interaktive Claude-Code-Sitzungen

- **Inbox-Wache.** Der Skill `inbox-wache` lässt eine offene Sitzung auf neue Post warten. Sobald etwas da
  ist, arbeitet sie es ab.
- **Lebenszeichen.** Lange Tasks im Handbetrieb gelten nicht als verwaist, solange die Sitzung arbeitet
  (MCP-Aktivität, Transkript, `thread_note`).
- **Frische Sitzung.** Wächst eine Sitzung über die Schwellen (Kontext, Alter), macht das Dashboard sie
  frisch: `/clear` und eine neue Wache, aber nur, wenn du gerade nicht tippst. Von Hand geht das in der
  Gesundheits-Übersicht.
- **Profil auch interaktiv.** Modell, Effort und Subagenten-Regel des Agenten landen gezielt in
  `~/.claude/settings.json` der Maschine; nur diese Schlüssel werden geändert, und es gibt eine Sicherung.
- **„Was läuft“.** Die Sitzung meldet Modell und Stufe; das Panel zeigt soll gegen ist.

## 5. Terminal

- **SSH-Terminals.**
  - Tabs je Verbindung, mehrere Terminals je Verbindung (⧉).
  - Sitzungen laufen weiter, wenn du das Fenster schließt (Standard 24 h), und lassen sich von jedem Gerät
    wieder öffnen; ⏻ beendet sie.
  - ◫ teilt den Terminal-Bereich in bis zu vier Fenster, ⇄ legt einen Tab hinüber.
- **Projekt-Terminals** (📁 an der Verbindung, Liste unter „+“ → Projekte): Je Projekt Pfad und Startbefehl.
  Ein Tipp öffnet eine dauerhafte tmux-Sitzung mit Claude Code im Projektordner. Ist für das Projekt ein
  anderes Konto gewählt als das laufende, bietet das Terminal „neu starten“ an.
- **Am Handy.**
  - **Wischen** scrollt den Verlauf, auch in tmux und Claude Code. Ein schneller Wisch rollt mit Schwung
    weiter, Aufsetzen fängt ihn.
  - **Wisch-Tempo** 1–4× (Standard 2×) unter Einstellungen → Terminal.
  - **Langer Druck** öffnet ein Menü: Zeile kopieren, Absatz kopieren, Markieren.
  - **Kopier-Modus** (⎘) mit dem vollen tmux-Verlauf.
  - **Tastenleiste** mit Esc, Tab, Strg, Alt und Pfeilen.
  - **Bildschirmtastatur:** Sie ändert die Terminalgröße nicht, das Terminal rückt nur so weit hoch, dass
    der Cursor sichtbar bleibt. So zeichnet Claude Code nicht doppelt.
  - **Wortvorschläge** der Tastatur kommen ohne Doppelung an.
  - **Schrift:** Eine mitgelieferte Schrift kennt die Symbole von Claude Code. Am Handy bleiben mindestens
    50 Spalten.
- **Maus-Schalter** 🖱/✂ je Terminal: Bei 🖱 bekommt die App (tmux, Claude Code) Klicks und Mausrad, bei ✂
  markierst du wie gewohnt. Hinweis und Vorgabe stellst du unter Einstellungen → Terminal ein.
- **Dateien ins Terminal.** 📎, Drag & Drop oder Einfügen legen Dateien und Ordner in
  `~/.agent-dashboard/eingang/<Datum>/` auf dem Rechner und tippen den Pfad ein.
- **Textzeile** (Aa) für längere Eingaben mit der normalen Handy-Tastatur.

## 6. Dateien

- **Datei-Panel für den Workspace und jede SSH-Maschine.**
  - Dateibaum, Editor und Neue Datei/Ordner, Umbenennen, Löschen.
  - Der Editor behält die Kodierung (UTF-8, UTF-16, cp1252, wichtig für Windows-Rechner).
  - Der Upload ist gestreamt, je Datei standardmäßig bis 5 GB (`UPLOAD_MAX_MB`).
  - **Suche:** Tippen filtert, Enter sucht rekursiv nach Namen; „Inhalt“ sucht im Text, ein Treffer öffnet
    den Editor an der Zeile.
- **Ordner hochladen** (⇪📁 oder Drag & Drop).
  - Gibt es den Ordner schon, wählst du: zusammenführen und Vorhandenes behalten, zusammenführen und
    ersetzen, umbenennen oder überspringen.
  - Pfade werden serverseitig geprüft, auf Windows-Zielen auch reservierte Namen.
- **Ordner als ZIP herunterladen** (⤓ an der Ordner-Zeile). Das Archiv wird schon beim Packen gestreamt.
  Symlinks werden nicht verfolgt; was unlesbar war, steht in `_DOWNLOAD_FEHLER.txt`.
- **Austausch-Ordner** (📥 im Datei-Panel, 📤 an der Datei). Je Rechner einschaltbar. Dateien gehen von
  Rechner A nach `<ordner>/von-A/` auf Rechner B, per SFTP von Platte zu Platte.
  - Nichts wird überschrieben.
  - Der Empfänger bekommt eine Nachricht.
  - Agenten nutzen dafür `send_file` (Skill `dateiaustausch`).
- **Token-Maschinen** (ohne SSH) holen Dateien über eine Abhol-URL bzw. laden sie per Upload-URL hoch.

## 7. Container-Fenster

Für Rechner mit Haken im Verbindungen-Dialog: Docker-Container und Proxmox-LXC/VMs, **nur lesend**.
- Liste mit Zustand und Logs.
- Ein Blick in die Dateien des Containers.
- „Shell“ öffnet ein Terminal im Container (`docker exec` bzw. `pct enter`).
- Ohne Rechte versucht es das Dashboard mit `sudo -n`.
- Starten, Stoppen und Hochladen gibt es bewusst nicht.

## 8. Überwachung, Verbrauch und Kosten

- **Ereignis-Log je Agent** (im Agenten-Panel):
  - Läufe, neue oder fortgesetzte Sitzungen und Verweigerungen;
  - Zeitüberschreitungen, Abbrüche des Watchers und Rückreihungen;
  - frische Sitzungen.

  Routine-Einträge lassen sich ausblenden.
- **Gesundheit** (🩺): Eine Zeile je Rechner mit Ampeln für
  - Claude-Code-Version und Anmeldung (je Konto);
  - MCP-Verbindung und wer die Inbox liest (Automatik, Sitzung oder niemand);
  - offene Post mit Alter und hängende Ansprüche;
  - die größte Claude-Sitzung mit Kontext und Alter.

  Ein Knopf aktualisiert Claude Code auf dem Rechner. Abgefragt wird nur beim Öffnen und auf Knopfdruck.
- **Verbrauch:**
  - Tokens und Kosten je Agent für heute und die rollenden 5 Stunden, aufgeteilt nach Modell, Stufe und
    Konto.
  - Interaktive Sitzungen melden ihren Verbrauch über die Telemetrie von Claude Code. Das Dashboard
    übernimmt nur die Zahlen, keine Mail-Adressen und keine Konto-IDs.
- **Kostenbremsen:**
  - Eine Schwelle je 5 Stunden pausiert geplante Tasks.
  - Ein Tagesdeckel je Agent sperrt neue Automatik-Läufe und fragt dich „weiter oder stopp“.
  - Der Deckel je Lauf warnt oder stoppt hart (`--max-budget-usd`).

## 9. Push, Erinnerungen und Tagesbericht

- **Web Push** (Einstellungen → Push), auf Android und auf iOS als Home-Bildschirm-App. Meldungen kommen bei:
  - neuen Rückfragen an dich, Ergebnissen und Nachrichten an dich;
  - Freigabe-Anfragen;
  - Fehlserien und Abbrüchen des Watchers;
  - liegender Post und Erinnerungen.

  Tippen öffnet die passende Stelle (Projekt-Terminal, Bericht, Erinnerungen).
- **Erinnerungen** (🔔): Agenten und Orchestrator erinnern sich selbst (`remind`) oder dich. Deine
  erscheinen als Banner und Push mit erledigt, 1 h später, morgen, Montag oder Wunschzeit. Ist auf der
  Maschine niemand da, landen auch Erinnerungen eines Agenten bei dir.
- **Tagesbericht:** Eine feste Auswertung des Vortags (Läufe, Kosten, Fehler, offene Punkte). Die Seite
  gibt es immer, den Push nur auf Wunsch.
- **Deploy-Pakete** (`deploy_status`): Agenten melden den Stand ihrer Pakete, und das Dashboard sammelt
  sie.

## 10. Sicherheit, Freigaben und Geheimnisse

- **Freigaben:**
  - Was ein Automatik-Lauf nicht pauschal darf, fragt Claude Code bei dir an, per Push mit Knöpfen oder im
    Banner, mit Frist.
  - Ohne Freigaben wird nur abgelehnt, und das Ergebnis sagt, was gefehlt hat.
  - Der Leitstand fragt genauso, direkt im Chat.
- **Geheimnisse** (Einstellungen): Sie liegen verschlüsselt im Container und gehen nur über stdin an den
  Watcher, von dort als Umgebung an Claude Code. In Ergebnissen, Logs und im Terminal-Puffer werden sie
  geschwärzt.
- **Kanal-Identität:** Jeder Agent spricht über einen eigenen MCP-Port bzw. ein eigenes Token. Wer anruft,
  ergibt sich aus dem Kanal, nicht aus einem Parameter, und eine Tool-Allowlist je Agent ist möglich.
- **Host-Key-Pinning** für alle SSH-Verbindungen. Über den Assistenten angelegte Rechner verlangen eine
  ausdrückliche Bestätigung des Host-Keys.
- **Container:** nicht als root, `cap_drop: ALL`, kein `docker.sock`, Passwort-Login. Jeder Dateizugriff
  wird gegen Path-Traversal geprüft. Der Proxy für externe Fenster erreicht nur freigegebene private Ziele.

## 11. Rechner anbinden und einrichten

- **Verbindungen** (Dialog „+“): SSH-Rechner mit Schlüssel oder Token-Rechner ohne SSH (HTTPS + Bearer).
- **Einrichtungs-Assistent** (🧭): sechs Schritte, jeder einzeln wiederholbar.
  1. Schlüssel
  2. Host-Key bestätigen
  3. MCP in Claude Code registrieren
  4. Skills verteilen
  5. Konten
  6. Probe

  Bei Token-Rechnern wird das Token genau einmal angezeigt.
- **Reverse-SSH-Tunnel:** Der MCP-Server des Dashboards erscheint auf jedem Rechner unter
  `127.0.0.1:<port>`. Kein Port des Dashboards muss offen sein.
- **Subagenten-Bibliothek** (`agents/*.md`): Je Agent sind Subagenten aus, nur aus der Bibliothek oder frei
  erlaubt, dazu wählst du ihr Modell.

## 12. Claude-Konten

- Einstellungen → Claude-Konten: Konten mit Name und Farbe anlegen. Jedes ist ein eigener
  `CLAUDE_CONFIG_DIR`, `konto1` ist das normale `~/.claude`.
- Wahl je Agent (⚙) und je Projekt. Projekt-Terminal, Automatik und Leitstand starten Claude Code dann mit
  diesem Konto.
- Der Assistent legt den Ordner an und verlinkt Projekte, Skills und Einstellungen aus `~/.claude`. Die
  Anmeldung machst du einmal selbst im Anmelde-Terminal.
- Abzeichen in Panel, Terminal und Ergebnis zeigen das Konto; der Verbrauch wird je Konto getrennt gezählt.
- **Kein automatischer Wechsel**, wenn ein Konto an seine Grenze kommt. Das ist bewusst so.

## 12a. Lagebild: Stand aller Projekte, auch unterwegs

- 📋 in der Kopfleiste. Je Projekt-Terminal entsteht eine kurze, vorlesbare Seite (Worum es geht, Stand,
  Offen, Entscheidungen, Braucht von / liefert an, Nächster Schritt) in `~/lagebild/` auf der Maschine,
  mit eigenem Git-Verlauf. Die Übersicht und die Seiten lassen sich im Dialog aufklappen und kopieren.
- **Vorhaben** fassen Projekte zusammen, die voneinander abhängen. Ihre Seite nennt, wer auf wen wartet,
  den Engpass und das eine Wichtigste als Nächstes.
- **Abhängigkeiten** schlägt der Lauf vor; du bestätigst oder streichst sie. Gestrichene kommen nicht
  wieder, unbestätigte stehen auf den Seiten als „(vermutet)“.
- Erzeugt wird nachts (Uhrzeit wählbar) oder per Knopf, mit einem günstigen Modell und einem wählbaren
  Konto. Nur Projekte, die sich geändert haben, kosten einen Lauf. Das Modell bekommt nur Git-Log, die
  `*.md` im Projektordner und das Gedächtnis der Claude-Sitzungen — ohne Werkzeuge. Dateimuster unter
  „Nie lesen“ (Spoiler) sieht es nie.
- **Unterwegs:** je Projekt bzw. Vorhaben ein claude.ai-Konto wählen. Dann steht es im Doc „Lagebild“
  dieses Kontos, das die Claude-App im Sprachmodus vorliest. Was du der App diktierst, holt der nächste
  Lauf ab, ordnet es dem Projekt zu („Neu von unterwegs“) und meldet es dem Leitstand. Ohne Wahl bleibt
  alles auf der Maschine.
- Claude-Code-Sitzungen finden das Lagebild über einen Hinweis in der globalen `CLAUDE.md` des Kontos.

## 12b. Gäste: einzelne Projekte für andere Menschen freigeben

- Einstellungen → **Benutzer**: Gast anlegen (Name, Passwort, Maschine, Claude-Konto), Projekte anhaken.
  Der Gast meldet sich mit seinem Namen an (das Feld „Benutzer“ der Anmeldeseite; `admin` oder leer =
  wie bisher) und sieht **nur** seine Projekte: je Projekt das Terminal (Claude Code) und die Dateien ab
  dem Projektordner. Kein Chat, keine Agenten, keine Einstellungen, keine freie Shell.
- Durchgesetzt wird das im Server, nicht in der Oberfläche: Gäste kommen nur an eine kurze Liste von
  Routen, Dateizugriffe werden auf der Maschine aufgelöst und müssen im Projektordner liegen (`..` und
  Symlinks helfen nicht), das Terminal öffnet nur die freigegebenen Projekte.
- Auf der Maschine arbeitet jeder Gast als **eigener Linux-Benutzer** ohne Passwort, ohne sudo/docker.
  Der Dialog zeigt die eine Zeile zum Einrichten (`sudo bash ~/.agent-dashboard/gast_einrichten.sh …`):
  sie legt den Benutzer an, gibt ihm Lese-/Schreibrechte (ACL) auf den Projektordner und hängt ihn als
  `/home/<gast>/<ordner>` ein. Auf dein Home bekommt der Gast kein Recht. Dateien, die er anlegt, bleiben
  für dich bearbeitbar. Nach neuen Freigaben die Zeile noch einmal ausführen.
- **Eigene Projekte:** mit „+ Projekt“ legt der Gast selbst ein Projekt an — einen Ordner in seinem Home mit
  eigenem Terminal. ✕ nimmt es wieder aus der Liste, der Ordner bleibt. Du erreichst diese Projekte über die
  Verbindung `gast-<name>` (Dateien, Terminal).
- „Claude anmelden“ öffnet für den Gast einmal das Anmelde-Terminal seines Kontos.
- Abschalten, neues Passwort oder Löschen wirken sofort: offene Anmeldungen und Terminals fliegen raus.
  Löschen entfernt die Gast-Verbindung samt Schlüssel; der Linux-Benutzer bleibt (ohne Schlüssel kommt
  niemand mehr hinein). Eine Freigabe auf der Maschine zurückzunehmen (Mount, ACL), geht von Hand.

## 13. Arbeitsfläche und Bedienung

- **Fenster frei anordnen:**
  - Chat, Dateien, Terminals, Agenten-Monitor, Container und externe Web-Apps (`IP:Port`, über den Proxy,
    auch noVNC).
  - Anordnungen speicherst du unter „Ansichten“.
  - Unter „Fenster“ blendest du Fenster je Gerät aus; sie laufen weiter.
- **Handy-Ansicht** mit Tabs statt Fenstern.
- **Sprache:** Deutsch oder Englisch (Einstellungen), auf allen Geräten gleich.
- **Bildschirm wachhalten** (🔆/💤), je Gerät, solange das Dashboard sichtbar ist.
- **Neue Fassung:** Nach einem Deploy erscheint „Neue Fassung — neu laden“.

## 14. MCP-Tools der Agenten

Was ein Agent (oder der Orchestrator) über den Dashboard-MCP aufrufen kann; eine Allowlist je Agent
schränkt das ein.

| Bereich | Tools |
|---|---|
| Post | `inbox`, `mark_read`, `send_task` (alter Name `create_task`), `send_message`, `ask`, `answer`, `read_responses` |
| Task-Lebenszyklus | `claim_task`, `complete_task` |
| Überblick | `list_agents`, `list_rollen`, `agent_events`, `session_status`, `thread_status`, `thread_note` |
| Dateien | `deliver_upload` (nur Orchestrator: Chat-Anhang zustellen), `send_file`, `fetch_file`, `upload_url`, `read_project_file`, `write_project_file` |
| Erinnerungen | `remind`, `reminders`, `cancel_reminder`, `snooze_reminder` |
| Sonstiges | `call_integration`, `list_integrations`, `deploy_status`, `freigabe` (Freigabe-Anfragen von Claude Code) |
