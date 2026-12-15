# Technische Referenz

> Vollständige Architektur- und API-Doku (deutsch). Einstieg und Überblick: [README](../README.de.md) · Funktionen: [FUNKTIONEN.md](FUNKTIONEN.md) · English: [README](../README.md) · Setup Schritt für Schritt: [START.md](../START.md)

Ein Single-Container-Dashboard zur zentralen Steuerung mehrerer entfernter
**Claude-Code-Agenten**. Ein **Orchestrator-LLM** im Container plant Aufgaben,
legt Projektdateien an und delegiert Arbeit über einen **MCP-Server** an die
Agenten. Der Transport zu den Agenten läuft über eine **Datei-Mailbox**
(inbox/outbox als JSON) — robust, offline-tolerant, debugbar.

> Weitere Dokumente: **`CLAUDE.md`** (Arbeitsanleitung/Konventionen),
> **`PROJECT.md`** (ursprünglicher Plan + Designentscheidungen + Statushistorie).

---

## Inhalt

1. [Überblick](#überblick)
2. [Architektur](#architektur)
3. [Datenflüsse](#datenflüsse)
4. [Komponenten](#komponenten)
5. [API-Referenz](#api-referenz)
6. [Konfiguration](#konfiguration)
7. [Schnellstart](#schnellstart)
8. [Deployment (Docker)](#deployment-docker)
9. [Sicherheit](#sicherheit)
10. [Status & getestet](#status--getestet)
11. [Roadmap](#roadmap)

---

## Überblick

Das Dashboard besteht aus vier Schichten:

- **Frontend** (React) — komplettes Dashboard: Chat, Dateibaum, SSH-Terminal,
  MCP-Monitor (Aufgaben), Einstellungen.
- **Backend** (FastAPI) — REST + WebSocket; betreibt den Orchestrator-Loop und
  liefert Dashboard-Daten (Dateien, Tasks, Verbindungen, Settings).
- **MCP-Server** — stellt dem Orchestrator-LLM strukturierte Tools bereit
  (`create_task`, `read_responses`, `list_agents`, `write/read_project_file`).
- **Datei-Mailbox** — die Brücke zu den entfernten Agenten. Jeder Agent hat
  `inbox/` (Aufgaben) und `outbox/` (Rückmeldungen) unter `/workspace/mailboxes/`.

Der Orchestrator führt **selbst keinen Code** auf den Ziel-Rechnern aus — er
delegiert nur. Ein kleiner Watcher auf jedem Agenten-PC zieht Aufgaben aus seiner
Inbox, startet dort Claude-Code und schreibt das Ergebnis in die Outbox.

**Multi-Provider:** Der Orchestrator läuft über eine provider-neutrale Schicht
(`app/llm.py`) — umschaltbar per `ORCH_PROVIDER`: **anthropic** (Claude, braucht
`ANTHROPIC_API_KEY`) oder **ollama** (lokal, **kein Key**, z.B. `gpt-oss:120b`).
Derselbe Agentic-Loop und dieselben MCP-Tools für beide.

---

## Architektur

```
                         Browser
                            │ HTTP / WebSocket
                            ▼
                  ┌───────────────────┐
                  │   nginx (80/443)  │   Reverse Proxy, SSL, liefert dist/
                  │   / → Frontend    │
                  │   /api → :5000    │
                  │   /ws  → :5000    │
                  └─────────┬─────────┘
                            ▼
        ┌──────────────────────────────────────────┐
        │   FastAPI (backend/main.py, :5000)        │
        │   ├ /api/chat → orchestrator_core.run_turn│──MCP(:9000)──┐
        │   ├ /api/files, /api/agents/.../tasks     │              │
        │   ├ /api/connections, /api/settings       │              ▼
        │   └ /ws/ssh/<name> → asyncssh             │   ┌────────────────────┐
        └──────────────────┬───────────────────────┘   │  mcp_server.py     │
                           │                            │  (Tools)           │
                           ▼                            │  create_task, …    │
            /workspace/mailboxes/<agent>/               └─────────┬──────────┘
              ├ inbox/<task>.json   ◄───────────────────── create_task
              └ outbox/<task>-response.json ──► read_responses
                           ▲
                           │ SSHFS / SFTP / SSH
              ┌────────────┴───────────────┐
              │  Agenten-PC                │
              │  scripts/agent_watcher.py  │  zieht inbox, startet claude-code,
              │  → claude --print          │  schreibt outbox (atomar)
              └────────────────────────────┘
```

Alle Teile laufen im selben Container, beaufsichtigt von **supervisord**
(nginx · uvicorn · mcp_server · optional mcp-tunnel).

---

## Datenflüsse

**1. Aufgabe delegieren**

```
User schreibt im Chat
  → POST /api/chat
  → run_turn: Claude plant, ruft via MCP create_task("frontend", "...")
  → mcp_server schreibt /workspace/mailboxes/frontend/inbox/task-0001.json (atomar)
  → Antwort + Tool-Call-Chips zurück ans Frontend
```

**2. Agent arbeitet (Variante B: Pull über Mailbox)**

```
agent_watcher.py auf dem Agenten-PC pollt inbox/
  → verschiebt task-0001.json atomar nach .processing/ (exklusiver Anspruch)
  → startet `claude --print "<instruction>"`
  → schreibt outbox/task-0001-response.json (tmp + fsync + os.replace)
```

**3. Ergebnis sichtbar machen**

```
write_response legt das Ergebnis als kind="response" in die Inbox des
Auftraggebers (sender des Tasks) — der sieht es im normalen inbox()-Zyklus
  → GET /api/agents/frontend/tasks zeigt Inbox/Outbox mit Status-Badges
  → read_responses(worker) liest zusätzlich das Outbox-Archiv
```

Status eines Tasks: `pending` · `running` · `done` · `error` · `needs_confirm`.

---

## Komponenten

### Backend (`backend/`)

| Datei | Zweck |
|-------|-------|
| `main.py` | FastAPI-App: alle `/api`-Endpunkte + `/ws/ssh/<name>` |
| `mcp_server.py` | MCP-Server (Streamable-HTTP, `127.0.0.1:9000/mcp`), Tools für den Orchestrator |
| `orchestrator.py` | CLI-Variante des Orchestrators (Chat im Terminal) |
| `app/orchestrator_core.py` | Gemeinsamer Kern: `mcp_session()` + `run_turn()`. CLI **und** API nutzen ihn |
| `app/llm.py` | Provider-neutrale LLM-Schicht (ein Loop, Backends **ollama** + **anthropic**) |
| `app/mailbox.py` | Atomare Mailbox v2: Envelopes (task/message/question/answer/response), `post`, `read_inbox` (FIFO nach `created_at`), `claim_tasks`/`claim_task` (nur Tasks, **exklusiv**: ein laufender Task wirft `AlreadyClaimed`), `write_response` (rettet `sender` als `to`, legt das Ergebnis als `response` in die Inbox des Auftraggebers, räumt inbox **und** .processing), `mark_read` (Archiv), `beantworte_frage` (die eine Antwort-Primitive für Dashboard und MCP), `schliesse_frage`/`verwerfe_frage` (Rückfrage ohne Antwort beenden — der nur auf sie wartende Task scheitert mit Klartext), `requeue_stale`/`aufraeumen`/`pflege` (verwaiste Tasks zurück in die Warteschlange — verwaist heißt 3 h **ohne Lebenszeichen**: der Watcher meldet sich alle 10 min per `claim_task(erneut=True)`, jede echte MCP-Aktivität des Agenten frischt `<mailbox>/.aktiv` auf; der Agent bekommt beim Rückreihen eine Notiz; alte Ablagen rotieren), `normalize_envelope`. Read-Modify-Write läuft unter einem Datei-Lock je Mailbox |
| `app/files.py` | Pfad-sichere Datei-Ops für Dateibaum und Editor: `list_dir`, `read_file`, `write_file`, `make_dir`, `rename`, `delete`, `save_upload`, `file_path` (Download) — alles über `_safe` gegen Path-Traversal gehärtet; `GESPERRT` hält `keys/`, `ssl/` und `chat.db` aus dem Panel |
| `app/config.py` | Settings (`settings.json`) + Verbindungen (`agents.yaml`, ohne Credentials) |
| `app/integrations.py` | Config-getriebene HTTP-Integrationen (`integrations.yaml`, generisch) |
| `app/mcp_scope.py` | Kanal-Identität + Tool-Allowlists je Agent (Port-Vergabe, Port-Map, `resolve_ident`) |
| `app/auto_watcher.py` | Automatikmodus: hält pro Agent einen Remote-Watcher per SSH (`/api/automatik*`), stößt im Reconcile-Takt die Weckrufe an |
| `app/weckruf.py` | Automatik-Weckruf: bündelt ungelesene Nachrichten/Ergebnisse/Rückfragen je Absender zu einem Task (`automatik_weckt`), mit Schleifenschutz |
| `app/ssh_bridge.py` | WebSocket ↔ asyncssh für das Browser-Terminal; Projekt-sids `p:<name>` starten eine tmux-Sitzung (ohne Replay, Resize-Wackler nach Reattach) |
| `app/projekte.py` | Projekt-Terminals: Liste je Verbindung in `projekte.yaml`, tmux-Startzeile/Rückfall/Windows, kill + capture-pane |
| `app/remote_files.py` | SFTP-Datei-Ops auf den Agenten-PCs (`/api/remote/…`) |
| `app/upload.py` | Gestreamter Datei-Upload (#48): je Datei eine Anfrage, deren Rumpf die Bytes sind; Grenze `UPLOAD_MAX_MB` (5120 MB, `0` = keine) für nginx und Backend; abgebrochene Uploads hinterlassen kein Bruchstück |
| `app/austausch.py` | Austausch-Ordner je Maschine: kopiert per SFTP von Maschine A nach `<ordner>/von-<A>/` auf Maschine B (nie überschreiben, `.teil` + Umbenennen, Deckel `AUSTAUSCH_MAX_MB`), Schalter in `settings.json` → `austausch`, Benachrichtigung als `message` (`/api/austausch*`, MCP `send_file`) |
| `app/ssh_connect.py` | zentraler SSH-Connect mit Host-Key-Pinning (TOFU, `known_hosts`) |
| `app/mcp_tunnel.py` | Reverse-SSH-Tunnel: gebundene MCP-Kanäle auf die Agenten-PCs |
| `app/mcp_token.py` | Bearer-Token-Prüfung für den HTTPS-MCP-Kanal (`/mcp/{agent}`, Issue #32) |
| `app/chat_store.py` | SQLite-Persistenz der Chat-Sessions (`/workspace/chat.db`) |
| `app/events.py` | Mailbox-Wächter: watchfiles/mtime → SSE (`/api/events`) + Push-Auslöser |
| `app/push.py` | Web-Push: VAPID-Keys + Subscriptions, Versand via pywebpush |
| `app/auth.py` | Session-Cookie-Auth (Login, Middleware) |
| `app/rollen.py` | Rollen für Task-Läufe (`config/rollen/*.md`), beim send_task eingefroren |
| `app/zeitplaene.py` | geplante Tasks (`config/zeitplaene.yaml`) + Planer-Loop im API-Prozess |
| `app/verbrauch.py` | Verbrauchszähler je Agent, ON-READ aus der Outbox aggregiert |
| `app/ereignisse.py` | Ereignis-Log je Agent (`mailboxes/<agent>/ereignisse.jsonl`): Läufe, Sitzungen, Verweigerungen, Fehlserien … — schreiben, lesen, rotieren |
| `app/zipstrom.py` | Ordner als ZIP herunterladen (Workspace und SFTP), gestreamt beim Packen; Symlinks werden nie verfolgt, Unlesbares steht in `_DOWNLOAD_FEHLER.txt` im Archiv |
| `app/container.py` | Container-Fenster (#49): Docker/Proxmox je Rechner **nur lesend** über die SSH-Verbindung (Liste, Logs, Dateien), Shell per `docker exec`/`pct enter` |
| `app/erinnerungen.py` | Erinnerungen (#52/#70): MCP `remind`/`reminders`/`cancel_reminder`/`snooze_reminder`; für Agenten oder für den Menschen (Banner + Push mit Knöpfen: erledigt, später, morgen …) |
| `app/freigaben.py` | Freigaben (#56): Claude-Code-Berechtigungsfragen eines Automatik-Laufs oder des Leitstands als Push/Banner an den Menschen (`--permission-prompt-tool mcp__dashboard__freigabe`) |
| `app/geheimnisse.py` | Geheimnisse (#64): Fernet-verschlüsselt im Container, an den Watcher über stdin, als Umgebung an Claude Code; geschwärzt in allem, was zurückkommt |
| `app/kosten.py` | Kostenbremsen (#55): Tagesdeckel je Agent sperrt neue Watcher-Claims und fragt den Menschen; Warnung je Lauf. Harter Deckel je Lauf (#76) über `--max-budget-usd` |
| `app/liegezeit.py` | Liegezeit (#59): Post, die zu lange niemand abholt, meldet sich per Push (mit „einmal Automatik laufen lassen“) |
| `app/vorgaenge.py` | Vorgänge (#58): Tasks über Agenten hinweg zu einem Faden verbinden (`thread_status`, `thread_note`) |
| `app/pakete.py` | Deploy-Pakete (#61): generischer Status je Paket (`deploy_status`), Datei unter Lock |
| `app/tagesbericht.py` | Tagesbericht (#63): feste Auswertung des Vortags (Läufe, Kosten, Fehler), Seite immer, Push optional |
| `app/zwischenspeicher.py` | Dateien für Token-Maschinen (#57): Abhol-/Upload-URLs mit Schlüssel je Datei |
| `app/zustellung.py` | Zustellung in die Terminal-Sitzung (#67): Automatik tippt Tasks in die offene Claude-Code-Sitzung im tmux statt headless |
| `app/agent_einstellungen.py` | Agenten-Einstellungen im Dashboard (#73): Überlagerung über `agents.yaml` (die bleibt unverändert), streng geprüft, mit Verlauf und Zurückrollen |
| `app/profil.py` | Profil auch im Handbetrieb (#75): Modell/Effort/Subagenten/Telemetrie gezielt in `~/.claude/settings.json` der Maschine; Schwellen für „frische Sitzung“ (#81) |
| `app/subagenten.py` | Subagenten-Regel je Agent (#78): aus, nur Bibliothek (`agents/*.md`) oder frei, dazu das Modell |
| `app/gesundheit.py` | Gesundheits-Übersicht (#77/#82): eine Zeile je Maschine — Claude-Code-Version, Anmeldung, MCP, wer liest, offene Post, Sitzungsgröße; „Frische Sitzung“ |
| `app/telemetrie.py` | Verbrauch interaktiver Sitzungen (#74): OTLP/HTTP-JSON-Empfänger auf dem gebundenen Kanal, nur erlaubte Attribute (keine Mail, keine Konto-IDs) |
| `app/einrichtung.py` | Einrichtungs-Assistent (#79): sechs wiederholbare Schritte je Maschine (Schlüssel, Host-Key bestätigen, MCP, Skills, Konten, Probe) |
| `app/leitstand.py` | Leitstand (#80 B): eine echte Claude-Code-Sitzung auf einer Maschine antwortet im Chat als Orchestrator; Post wird gebündelt nachgereicht |
| `app/konten.py` | Claude-Konten (F14): mehrere Konten über `CLAUDE_CONFIG_DIR`, wählbar je Agent und Projekt, kein automatischer Wechsel |

**MCP-Tools** (im `mcp_server.py`, pfad-gehärtet gegen `WORKSPACE_DIR`):
- Delegation: `list_agents()` · `send_task(to, instruction, sender?, project?, files?, rolle?, nicht_vor?)` — `files` sind Workspace-Pfade, die als Kontextzeile in die Instruction wandern; `nicht_vor` plant den Start (serverseitig tz-eingefroren) (`create_task` als Alias) · `list_rollen()` · `read_responses(worker, for_sender?)` (Outbox-Archiv des Bearbeiters)
- Task-Lebenszyklus (Agent-Seite): `claim_task(task_id, agent?, erneut?)` (→ "in Arbeit"; ein bereits laufender Task wird **nicht** erneut vergeben — `erneut=True` holt dem eigenen Bearbeiter seinen Auftragstext zurück) · `complete_task(task_id, result, status?, log?, agent?)` — das Gegenstück zu `send_task`: legt das Ergebnis als `kind="response"` in die Inbox des Auftraggebers (`sender` des Tasks), archiviert es in der Outbox und räumt den Task ab; ein wiederholter Aufruf ist kein Fehler (`already: true`), damit eine verlorene Antwort erneut abgeliefert werden kann
- Agent-↔-Agent: `send_message(to, text, sender?)` · `ask(to, question, sender?, reply_to?)` · `answer(to, text, sender?, reply_to)` (archiviert die beantwortete Frage gleich mit) · `inbox(agent, kind?)` · `mark_read(envelope_id, agent?)` (Gelesenes archivieren, sonst kommt es bei jedem `inbox()` wieder). Empfänger müssen bekannt sein (Mailbox oder `agents.yaml`) — sonst Fehler statt Geister-Mailbox
- Projektdateien: `write_project_file(...)` · `read_project_file(...)`
- Beobachtbarkeit: `agent_events(agent?, seit?, art?, limit?, nur_probleme?)` — das Ereignis-Log eines Agenten lesen (nur lesend; auf dem gebundenen Kanal ohne `agent` = man selbst; ein FREMDES Log nur mit `darf_ereignisse_lesen: [name, …]` bzw. `"*"` am eigenen Eintrag in `agents.yaml`)
- Dateiaustausch: `send_file(to, paths, note?, source?)` — Dateien der EIGENEN Maschine in den Austausch-Ordner einer anderen legen (SFTP von Platte zu Platte, der Inhalt läuft nicht durchs Modell; max. 20 Dateien, je `AUSTAUSCH_MAX_MB`); gebundener Kanal: `source` = eigene Maschine (fremde Werte abgelehnt), freier Kanal: `source` Pflicht; Ziel braucht einen eingeschalteten Ordner, nur SSH-Maschinen; Rückgabe `zugestellt`/`fehler` je Datei, der Empfänger bekommt eine `message` mit den Zielpfaden. Nicht in der Grundmenge der Token-Agenten
- Integrationen (config-getrieben): `list_integrations()` · `call_integration(name, method, path, body?)` — Aufruf-Timeout `INTEGRATION_TIMEOUT` (Default 60 s, je Integration per `timeout:`); lange Vorgänge asynchron anstoßen (Job-ID zurück, Status pollen) statt das Timeout hochzudrehen

**Rollen für Task-Läufe** (Dashboard-Paket St.1): Eine Rolle ist eine
Markdown-Datei `workspace/config/rollen/<name>.md` — YAML-Frontmatter
(`beschreibung`, optional `permission_mode`/`allowed_tools`), darunter der
Rollen-Prompt. `send_task(rolle="review")` löst sie SERVERSEITIG auf und
friert Prompt + Rechte im Task-Envelope ein (`rolle`, `rollen_prompt`,
`rollen_permission_mode`, `rollen_tools`) — beide Watcher-Transporte lesen
dieselben Felder, eine später editierte Rollen-Datei ändert keinen schon
eingereihten Task. Der Watcher hängt den Prompt per `--append-system-prompt`
an und rechnet die Rechte als **Schnittmenge** mit seinen Agenten-Rechten
(`wirksame_rechte`): der `permission_mode` kann nur SINKEN (plan < default <
acceptEdits < bypassPermissions; ohne Agent-Vorgabe ist claudes „default" die
Messlatte), `allowed_tools` ist die exakte String-Schnittmenge — auf einem
Agenten ohne eigene Liste schaltet eine Rolle also NICHTS frei. Eine
Nur-Lese-Review-Rolle setzt `permission_mode: default` und
`allowed_tools: []` (die Auto-Werkzeuge Read/Grep/Glob brauchen keine
Freigabe). Gepflegt werden Rollen im Agenten-Panel („Rollen"-Dialog) oder als
Datei; API: `GET/PUT/DELETE /api/rollen[/{name}]`. Unbekannte Rollen lehnt
`send_task` mit der Liste der verfügbaren ab (kein Tippfehler-Task ohne die
gemeinte Rolle). Das Rollen-Badge am Task zeigt nur den Namen.

**Zeitpläne + geplante Tasks** (Dashboard-Paket St.2): Zwei Bausteine. (1)
`send_task(nicht_vor="2026-09-02T22:00")` plant einen EINZELNEN Task: er
liegt in der Inbox (die Mailbox ist der Wartepuffer), und kein claim liefert
ihn vor der Zeit aus — `claim_tasks` überspringt ihn, `claim_task` antwortet
mit `zu_frueh`, der Datei-Watcher lässt ihn liegen; das Panel zeigt ein
⏰-Badge. (2) WIEDERKEHRENDE Pläne stehen in
`workspace/config/zeitplaene.yaml` (Dialog: Agenten-Panel → ⏰): je Plan
Agent, Instruction, optionale Rolle/Projekt, `zeit` (HH:MM, lokale
Serverzeit — `TZ` steht in docker-compose!), `tage` (mo…so, leer = täglich),
`an`, `nachholen`. Der Planer-Loop läuft im API-Prozess (Muster
Mailbox-Pflege) und postet Fälliges als GANZ NORMALEN Task mit Absender
`orchestrator` — Automatik, Rückfragen und Push greifen von selbst, und der
Not-Aus wirkt wie überall (der Task bleibt dann eben liegen). VERPASSTE
Termine verfallen (Kulanz `PLANER_KULANZ`, Default 600 s); `nachholen: true`
holt höchstens EINEN nach (den jüngsten verpassten Soll-Termin), nie eine
Salve. `letzter_lauf` stempelt der Planer — auch bei Fehlversuchen
(unbekannter Agent, kaputte Rolle): ein Termin = höchstens ein Versuch.
`POST /api/zeitplaene/{name}/jetzt` (▶ im Dialog) führt einen Plan sofort
aus.

**Verbrauchszähler** (Dashboard-Paket St.3): Der Watcher liest `usage` und
`total_cost_usd` aus dem result-Event jedes Claude-Laufs und liefert sie mit
dem Ergebnis ab (`verbrauch` an `complete_task` bzw. direkt in der
Outbox-Response des Datei-Transports). Aggregiert wird ON-READ aus der
Outbox (`app/verbrauch.py`) — bewusst keine eigene Persistenz, denn der
Datei-Transport-Watcher schreibt remote am Server vorbei; die Outbox-Rotation
(30 Tage) deckt die 7-Tage-Anzeige locker. `/api/agents/{name}/tasks` liefert
das Aggregat gleich mit (dieselbe Outbox-Lesung, kein Doppel-I/O); das Panel
zeigt ⚡ heute + rollierendes 5-h-Fenster, Antippen die letzten 7 Tage.
**Ereignis-Log (Beobachtbarkeit, 26.09.2026):** Warum ein Lauf lange dauerte,
teuer war, seine Sitzung verlor oder der Watcher stehen blieb, stand vorher
verstreut in Task-Antworten, im 20-Zeilen-Roh-Log und im Container-Log. Jetzt
schreibt der Server je Agent eine Zeitleiste nach
`mailboxes/<agent>/ereignisse.jsonl` (`app/ereignisse.py`): je Task-Abschluss
ein `lauf`-Eintrag (Status, Dauer aus `claimed_at`→`responded_at`, Tokens,
Kosten, Kontext, Modell), dazu `sitzung` (neu/fortgesetzt + Grund; ein
Kontext-Neustart ist eine Warnung), `verweigert`, `timeout`; vom
Automatik-Manager `watcher_start`, `watcher_abriss`, `fehlserie`, `weckruf`;
vom MCP-Server `send_file` und `integration`. Nur der Server schreibt, der
Watcher bleibt unverändert; nachgetragene Lauf-Daten (Issue #43) ergänzen die
Einträge. Rotation nach `MAILBOX_ARCHIV_TAGE` (30 Tage) und 5000 Zeilen in der
Mailbox-Pflege. Im Agenten-Panel: Block „Ereignisse" (letzte 50, neueste oben,
Warnungen gelb, Fehler rot, „nur Probleme", „mehr laden"; ein Eintrag mit Task
klappt den Task auf), das Roh-Log des Watchers bleibt daneben aufklappbar.
Web-Push: Warnungen und Fehler gehen gebündelt aufs Handy — höchstens eine
Meldung je Agent alle 10 Minuten (`EREIGNIS_PUSH_SPERRE_S`), weitere werden
gezählt („+3 weitere Ereignisse"); Fehlserie, Watcher-Abriss und ein von der
Pflege aufgegebener Task durchbrechen die Sperre. Die Pflege schreibt je Runde
EINEN Eintrag `rueckreihung` (welche Tasks, Zählerstand) und beim Aufgeben
`aufgegeben` mit Grund; am Task im Panel steht der Zähler als „↩ 2/3". Der Bestand beim Start wird nie gemeldet. Per MCP liest
`agent_events(...)` dieselbe Datei, damit der Orchestrator „was lief bei
deverp zuletzt schief?" beantworten kann.

Optionale Schwelle `verbrauch_schwelle_5h` (Settings, Tokens/5 h je Agent,
0 = aus): darüber färbt sich der Zähler rot und der Planer pausiert
GEPLANTE Tasks dieses Agenten (der ▶-Sofort-Knopf und Chat-Delegation laufen
weiter — die Schwelle ist eine Automatik-Bremse, kein Verbot). EHRLICHE
Messung, kein offizielles Limit-%: die Abo-Limits von Claude Code sind
headless nicht abfragbar (Stand 09/2026).

**Nebenläufigkeit:** Jedes Tool wird als `async` registriert und läuft in einem
Thread (Integrationen in einem eigenen, kleinen Pool). Das SDK würde synchrone
Tools sonst direkt im Event-Loop ausführen — und da sich **alle** Kanäle einen
Loop teilen, legte ein einziger langer Aufruf sämtliche Agenten still. Im Log
steht zu jedem Tool-Aufruf eine Start- und eine Endzeile mit Dauer; eine
Startzeile ohne Endzeile ist der Aufruf, der gerade noch läuft.

**Kanal-Identität + Tool-Scoping** (`app/mcp_scope.py`): Neben dem freien Kanal
`:9000` (Orchestrator, intern) lauscht **pro SSH-Agent ein eigener, an dessen
Namen gebundener Port** (automatisch ab `:9100`, explizit via `mcp_local_port`).
Der Reverse-Tunnel des Agenten forwardet auf genau diesen Port — die Identität
kommt fälschungssicher aus dem Kanal, nicht aus einem Parameter: auf gebundenen
Kanälen werden `agent`/`sender` aus der Bindung abgeleitet (Parameter einfach
weglassen), abweichende Werte lehnt der Server ab. Optional begrenzt eine
Allowlist am Agenten (`tools: [inbox, mark_read, …]` in `agents.yaml`), welche
Tools der Kanal überhaupt in der Tool-Liste sieht — so lässt sich z. B. ein
Claude-Desktop-Client auf reine Mailbox-Nutzung beschränken. Die aktive
Port-Zuordnung schreibt der Server nach `/workspace/config/mcp_ports.json`
(liest der Tunnel); jeder Tool-Aufruf wird mit Kanal-Namen geloggt. Agenten ohne
Eintrag in der Map fallen auf `:9000` zurück — **außer** sie haben eine
Allowlist, dann pausiert ihr Tunnel, bis der MCP-Dienst neu gestartet wurde
(die Allowlist wird nie über den freien Kanal umgangen).

**Agenten ohne SSH** (Issue #32): Ein Gerät, zu dem das Dashboard keinen Tunnel
aufbauen kann — Windows-Notebook mit Claude Desktop, Rechner hinter NAT, mal im
LAN und mal im VPN — meldet sich stattdessen selbst über denselben HTTPS-Zugang,
den auch der Browser nimmt:

```yaml
  - name: PMNB029
    connection:
      type: token
      token_file: /app/config/tokens/PMNB029.token   # nie im Klartext in der YAML
```

Token erzeugen mit `scripts/make_agent_token.sh PMNB029`, dann auf dem Gerät
`claude mcp add --scope user --transport http dashboard https://<dashboard>/mcp/PMNB029
--header "Authorization: Bearer …"`. Das Backend prüft den Token in konstanter
Zeit und reicht die Anfrage an den gebundenen Loopback-Port weiter; die
MCP-Ports selbst bleiben unveröffentlicht wie bisher. **Die Identität kommt
weiter aus dem Kanal**: Ein Token öffnet genau den Port seines Agenten, wer
Token X hat, kann nicht als Y auftreten. Zwei Unterschiede zu SSH-Kanälen, beide
absichtlich: Ohne eigene `tools:`-Liste gibt es hier nur die Mailbox-Grundmenge
(ein Token liegt auf einem Gerät, das das Dashboard nicht kennt, und ist
leichter zu verlieren als ein Schlüssel auf einem bekannten Host), und nach
zehn Fehlversuchen in einer Minute ist der Agent kurzzeitig gesperrt.

**Automatikmodus** (`app/auto_watcher.py`, Toggle im Agenten-Panel): pro Agent
per Klick ein-/ausschaltbar — das Dashboard hält dann per SSH einen
`agent_watcher.py --mcp-url …` auf dem Agenten-PC, der die Inbox selbständig
abarbeitet (Script wird bei jedem Start per SFTP aktuell hingelegt, kein
Installationsschritt; kein SSHFS-Mount nötig). Der gewünschte Zustand steht in
`settings.json` und übersteht Neustarts; angezeigt wird der ECHTE
Prozess-Zustand. „Aus" stoppt sanft (laufender Claude-Lauf darf fertig werden
und sein Ergebnis abliefern), der globale **Not-Aus** im Panel-Kopf stoppt alle
Automatiken sofort hart. Optional je Agent in `agents.yaml`: `workdir`
(Basis-Arbeitsverzeichnis für Claude), `python` (Default `python3`) und
`claude_bin` (Pfad zum Claude-Binary, falls die automatische Suche — PATH plus
`~/.local/bin` & Co. — nicht greift). Das `project`-Feld eines Tasks wählt ein
Unterverzeichnis unter `workdir` — so bedient ein Agent mehrere Repos; ohne
`project` läuft Claude im `workdir` selbst, ein unbekanntes oder ausbrechendes
`project` lässt den Task mit Klartext scheitern statt im falschen Verzeichnis
zu laufen. Vor dem ersten Task prüft der Watcher
die Umgebung (Binary, Arbeitsverzeichnis) und hält bei Serien sofortiger
Fehlschläge an, statt die Warteschlange zu verbrauchen.

**Sitzung fortsetzen:** Der Watcher startet nicht mehr für jeden Task einen
frischen, gedächtnislosen Claude-Lauf, sondern führt je Arbeitsverzeichnis und
Rolle eine Sitzung weiter (`claude --resume`). Der zweite Task kennt das Projekt
und die Vorgeschichte schon — das spart den Startkontext, die erneute
Orientierung im Code und nach einer Rückfrage den kompletten zweiten Lauf. Eine
neue Sitzung beginnt von selbst nach 12 Stunden Pause, wenn der Kontext 85 %
des Fensters des Sitzungs-Modells übersteigt (1M bei der Claude-5-Familie und
Opus ab 4.6, 200k bei Haiku 4.5; unbekanntes Modell = keine Kontextgrenze,
Claude Code kompaktiert dann selbst) oder nach 25 Tasks, außerdem nach einem
fehlgeschlagenen Lauf (nicht nach einem Timeout — dort bleibt der Stand in der
Sitzung und der erneut angestoßene Task macht weiter). Wer Folge-Aufträge ausdrücklich an einen Vorgang binden will,
gibt bei `send_task` einen `thread` mit: gleicher thread = gleiche Sitzung,
auch nach Tagen. Im Automatik-Log steht je Task „neue Sitzung (…)" oder „setzt
Sitzung fort (…)". Jede Antwort trägt die Lauf-Daten (`lauf`): Sitzung,
Kontextgröße, Modell, die `session_id` und den Grund, warum die Sitzung neu
begann oder fortgesetzt wurde — im Panel aufgeklappt als
`claude --resume <id>`, damit ein Mensch denselben Faden im Terminal übernehmen
kann. Optional je Agent in `agents.yaml`: `resume: false` (jeder Task wieder
frisch), `resume_max_pause` (Sekunden) und `resume_max_kontext` (Tokens; ein
positiver Wert ist eine harte Grenze statt der 85 %-Regel — 150 000 waren auf
einer Bash-lastigen Box schon nach einem Task erreicht, deshalb ist der Default
relativ). Schließt der Lauf seinen eigenen Task selbst per `complete_task` ab,
trägt der Watcher `lauf`, `verbrauch` und `log` anschließend nach; der Lauf
wird zudem im Kontext gebeten, `claim_task`/`complete_task` für seinen eigenen
Task nicht aufzurufen. Das
Sitzungsbuch liegt auf dem Agenten-PC unter
`~/.agent-dashboard/<agent>.sitzungen.json`; löschen setzt es gefahrlos zurück.

**Zeitgrenzen:** Ein Lauf wird abgebrochen, wenn 15 Minuten lang kein
Lebenszeichen kommt (hängt), spätestens aber nach 2 Stunden Gesamtdauer. Je
Agent in `agents.yaml`: `automatik_leerlauf` und `automatik_timeout` (Sekunden;
Leerlauf `0` schaltet den Wächter ab). Ein einzelner Auftrag kann seine Grenze
mit `send_task(timeout=…)` senken, nie erhöhen. Der Lauf erfährt seine Frist
vorab. Nach einem Abbruch steht im Panel „abgebrochen · fortsetzbar", der
Auftraggeber bekommt den Grund, und der Mensch eine Benachrichtigung.

**Auf Nachrichten reagieren:** Von sich aus führt die Automatik nur Aufträge
(`task`) aus. Mit `automatik_weckt: [task, message, response, question]` in
`agents.yaml` wecken auch Nachrichten, Ergebnisse delegierter Aufträge und
Rückfragen den Agenten: das Dashboard bündelt ungelesene Post je Absender zu
einem Auftrag. Jeder Eintrag weckt höchstens einmal; mehr als sechs Weckrufe je
Absender und Stunde werden angehalten und dem Menschen gemeldet
(`WECK_MAX_JE_STUNDE`). Ist die Option aus und es liegt Post, sagt das Panel:
„n ungelesene Einträge — die Automatik reagiert darauf nicht".

**Verweigerte Werkzeuge:** Lehnt Claude Code einen Aufruf ab, nennt das Log den
Befehl und ob das Werkzeug gar nicht, nur eingeschränkt oder pauschal
freigegeben war; die Antwort ist im Panel mit „mit Einschränkungen" markiert.

Stellt der Agent während eines Tasks eine Rückfrage (`ask`), wird der Task
beim Abschluss **geparkt** statt als erledigt gemeldet: er bleibt als „wartet
auf Antwort" (needs_confirm) sichtbar und läuft nach der Antwort automatisch
erneut — mit der Antwort im Kontext. Fehlgeschlagene Tasks wandern nach
`inbox/.failed/` und behalten ihre Aufgabenbeschreibung in der Antwort.

Achtung: im Automatikmodus arbeitet `claude --print` unbeaufsichtigt —
Berechtigungs-Rückfragen von Claude Code selbst kann headless niemand
beantworten. Was der Lauf dürfen soll, gehört deshalb je Agent in
`agents.yaml`: `permission_mode` (z. B. `acceptEdits`) und `allowed_tools`
(z. B. `[Edit, Write, "Bash(git:*)"]`) werden an `claude --permission-mode` /
`--allowed-tools` durchgereicht — die Betriebsberechtigung steht damit im
Dashboard-Config statt unsichtbar in der Settings-Datei des Agenten-PCs.
Verweigert Claude ein Werkzeug trotzdem, erscheint das ausdrücklich im Log
der Antwort („Berechtigung verweigert: …") statt nur im Fließtext des
Ergebnisses unterzugehen.

### Frontend (`frontend/src/`)

| Datei | Zweck |
|-------|-------|
| `App.jsx` | Dashboard-Layout (Top-Bar · Dateibaum · Chat · Terminal · MCP-Monitor) |
| `api.js` | zentrale fetch-Helfer (relative `/api`-Pfade) |
| `components/TopBar.jsx` | Kopfzeile, Session-Anzeige, Einstellungen-Button |
| `components/Chat.jsx` | Orchestrator-Chat mit Tool-Call-Chips |
| `components/FileTree.jsx` | lazy-ladender Dateibaum über `/api/files` |
| `components/FileViewer.jsx` | Datei-Inhalt im Modal |
| `components/AgentsPanel.jsx` | MCP-Monitor: Inbox/Outbox je Agent mit Status-Badges, dazu der Abschnitt **Nachrichten** (alles Nicht-Task aus der Inbox: Hinweise, Antworten, Task-Ergebnisse) mit Zähler am Agenten-Kopf und ✓ zum Archivieren |
| `termScroll.js` | Wischen im Terminal-Verlauf und Größenwechsel: xterm verliert bei einer Wischgeste das Berührungsziel (der DOM-Renderer ersetzt die Zeilen darunter) — die Geste wird per Pointer-Capture selbst geführt; dazu bleibt die Stelle im Verlauf erhalten, wenn die Bildschirmtastatur auf- oder zugeht; ein schneller Wisch rollt mit Schwung weiter, das Wisch-Tempo (1–4×, Standard 2×) stellt jedes Gerät selbst ein |
| `termMaus.js` / `termLangdruck.js` / `termTastatur.js` / `termEingabe.js` | Terminal am Handy: Maus-Schalter 🖱/✂ (App oder Markieren), langer Druck kopiert Zeile/Absatz, die Bildschirmtastatur ändert die Terminalgröße nicht, Wortvorschläge kommen ohne Doppelung an |
| `ordnerUpload.js` / `wachhalten.js` | Ordner hochladen (Auswahl oder Drag & Drop, mit Konflikt-Rückfrage) · Bildschirm wachhalten (Screen Wake Lock, je Gerät) |
| `components/TerminalPanel.jsx` / `Terminal.jsx` | SSH-Tabs + xterm.js über `/ws/ssh`; das ganze Panel lässt sich verdoppeln (◫, bis 4 Fenster nebeneinander, Tabs per ⇄ hinüberlegen — `terminalFenster.js`); pro Verbindung mehrere Terminals (⧉-Knopf, z. B. Claude Code + eigene Shell nebeneinander); Fenster schließen detacht nur — die Session läuft serverseitig weiter (`SSH_GRACE_SECONDS`, Default 24 h, `0` = unbegrenzt) und lässt sich auch von einem anderen PC wieder öffnen; beendet wird per ⏻-Knopf. **Projekt-Terminals** (📁 an der Verbindung, Liste im Dialog „+" → Projekte): Tab `werkstatt · zeitalter` = tmux-Sitzung `zeitalter` im Projektpfad mit Startbefehl (Default `claude --continue`); ⏻ killt die tmux-Sitzung nach Rückfrage, × detacht nur; „Voller Verlauf" im Kopier-Modus liest `tmux capture-pane` |
| `components/Settings.jsx` | Einstellungen-Modal (Modellwahl/Sprache/externe Fenster) |
| `components/Modal.jsx` | generischer Modal-Container (Escape schließt nur den obersten Dialog) |
| `components/QuestionsBanner.jsx` | Banner offener Rückfragen (`/api/questions`), fremde Fragen eingeklappt |
| `components/Workspace.jsx` / `WorkspaceViews.jsx` | frei verschiebbare Fenster + gespeicherte Anordnungen (localStorage) |
| `components/RollenDialog.jsx` / `ZeitplaeneDialog.jsx` | Rollen-Editor bzw. geplante Tasks (Agenten-Panel) |
| `components/Dialog.jsx` / `Fehlergrenze.jsx` | Bestätigungs-Dialoge · ErrorBoundary um jedes Panel |
| `sprache.js` + `sprache/woerter_*.js` | Oberfläche de/en: `t("Deutscher Text")`, Deutsch ist der Schlüssel |
| `speicher.js` | abgesicherte localStorage-Helfer (WebView-Privatmodus wirft beim Zugriff) |
| `live.js` / `viewport.js` / `keys.js` | SSE-Client (entprellt) · sichtbare Höhe/Tastatur · KeyBar-Definitionen |

### Agenten-Seite (`scripts/`)

`agent_watcher.py` — läuft auf dem **entfernten** PC, nur Standardlib (kein pip
nötig). Pollt die Inbox, startet Claude-Code, schreibt die Outbox atomar.
`--dry-run` echoed die Aufgabe zurück (Test ohne echtes Claude-Code).

---

## API-Referenz

Alle Endpunkte unter `/api` (nginx proxyt `/api` und `/ws` an `:5000`).

| Methode | Pfad | Beschreibung |
|---------|------|--------------|
| `GET` | `/api/health` | Liveness (Docker-Healthcheck), unabhängig von MCP/Anthropic |
| `GET` | `/api/agents` | Liste der Agenten (= Mailbox-Ordner) |
| `GET` | `/api/agents/{name}/tasks` | `{inbox, outbox, messages}` eines Agenten (beanspruchte Tasks als `running`; `messages` = alles Nicht-Task aus der Inbox, neueste zuerst) |
| `GET` | `/api/agents/{name}/inbox?kind=` | Alle Eingänge (Tasks + Nachrichten + Rückfragen), normalisiert |
| `POST` | `/api/agents/{name}/inbox/read-all` | Alles Erledigte ins Archiv (offene Tasks/Rückfragen bleiben) |
| `POST` | `/api/agents/{name}/inbox/{id}/read` | Eine gelesene Nachricht ins Archiv |
| `POST` | `/api/tasks/{agent}/{task_id}/close` | Hängengebliebenen Task von Hand abschließen (`{status?, result?}`) |
| `GET` | `/api/questions?to=` | Offene Rückfragen (`needs_confirm`) über alle Agenten; je Frage `fuer_mensch` (an den `orchestrator` gerichtet), `?to=` filtert auf eine Mailbox |
| `POST` | `/api/questions/{agent}/{qid}/answer` | Rückfrage beantworten → Antwort an Fragesteller (`answered_by: "dashboard"`) |
| `POST` | `/api/questions/{agent}/{qid}/close` | Rückfrage ohne Antwort schließen (`{grund?}`) → Frage ins Archiv, der wartende Task scheitert mit Klartext nach `.failed/` |
| `GET` | `/api/integrations` | Konfigurierte Integrationen (Name + Methoden, ohne Secrets) |
| `POST` | `/api/chat` | Body `{message, session_id?}` → `{session_id, reply, tool_calls}` |
| `GET` | `/api/files?path=` | Verzeichnis auflisten (path-traversal-sicher) |
| `GET` | `/api/files/content?path=` | Dateiinhalt (begrenzt auf 256 KB) |
| `GET` | `/api/files/suche?path=&q=&inhalt=` | rekursive Suche ab `path`: Namen (Teilstring) oder mit `inhalt=1` Textinhalt (erste Trefferzeile); Deckel 500 Treffer / 20 s (`gekuerzt`), bricht ab, wenn der Browser die Anfrage aufgibt |
| `GET` | `/api/connections` | SSH-Verbindungen aus `agents.yaml` (ohne Credentials) |
| `GET` | `/api/settings` | editierbare UI-Settings |
| `PUT` | `/api/settings` | Settings speichern (Whitelist) |
| `GET` | `/api/agents/{name}/ereignisse?limit=&vor=&seit=&art=&probleme=` | Ereignis-Log eines Agenten, neueste zuerst; `vor` = ältere nachladen, `art` kommagetrennt, `probleme=1` = nur warnung/fehler (ETag/304) |
| `GET` | `/api/agents/{name}/outbox/{task_id}` | Eine Antwort ungekürzt (die Task-Liste trägt lange Texte nur angeschnitten, `gekuerzt: true`; Liste antwortet mit ETag/304) |
| `GET` | `/api/automatik` | Automatikmodus: Not-Aus + gewünschter/echter Status je Agent, dazu `weckt`/`ungeweckt` |
| `POST` | `/api/automatik/{name}` | Body `{an}` — Automatik eines Agenten an/aus (aus = sanft) |
| `POST` | `/api/automatik/notaus` | Body `{an}` — globaler Not-Aus (an = alle sofort hart stoppen) |
| `GET` | `/api/ssh/sessions` | laufende Terminal-Sessions (`name`, `sid`, `attached`, `age`, `idle`) |
| `DELETE` | `/api/ssh/{name}/session?sid=` | Terminal-Session explizit beenden (⏻-Knopf) |
| `GET` | `/api/ssh/{name}/buffer?sid=` | Klartext-Verlauf einer Session (Replay-Puffer; bei Projekt-Terminals `tmux capture-pane`) |
| `GET` | `/api/projekte` | Projekt-Terminals je Verbindung: `{projekte: {verbindung: [{name, pfad, befehl}]}}` |
| `PUT` | `/api/projekte/{verbindung}` | Projektliste ersetzen (`{projekte: [...]}`, leer = Verbindung raus); Name `[A-Za-z0-9_-]{1,32}`, Pfad/Befehl ohne Steuerzeichen |
| `WS` | `/ws/ssh/{name}` | SSH-Terminal-Bridge (JSON `{type:"data"/"resize"}` rein, Text raus) |
| `POST` | `/api/chat/stream` | wie `/api/chat`, als SSE-Strom (`start` → `tool`… → `done`/`aborted`/`error`) |
| `POST` | `/api/chat/stream/{id}/cancel` | laufenden Stream-Turn anhalten |
| `GET`/`DELETE` | `/api/chat/sessions` · `/api/chat/{id}` | Session-Liste · History lesen/löschen |
| `PUT`/`DELETE` | `/api/files/content` · `/api/files` | Editor-Speichern · Datei/Ordner löschen |
| `POST` | `/api/files/upload` · `/mkdir` · `/rename` | Upload (`?path=&name=`, Rumpf = Bytes, gestreamt; multipart `files` geht weiter) · anlegen · umbenennen |
| `GET` | `/api/upload/grenze` | Grenze je hochgeladener Datei in MB (`UPLOAD_MAX_MB`, `0` = keine) |
| `GET` | `/api/files/download` · `/raw` | herunterladen · inline anzeigen/abspielen |
| `*` | `/api/remote/{name}/…` | dieselben Datei-Ops auf Agenten-PCs via SFTP |
| `GET` | `/api/remote/{name}/suche?path=&q=&inhalt=` | Suche auf der Maschine per `find`/`grep` über die SSH-Verbindung (Begriff nur geprüft + `shlex.quote` in die Zeile; Windows: `dir /s /b` mit Zeichen-Whitelist, keine Inhaltssuche); braucht einen SSH-Key, der Befehle ausführen darf |
| `GET` | `/api/austausch` | je Maschine: Austausch möglich (SSH)? an? Ordner + absoluter Pfad; dazu `max_mb` |
| `PUT`/`DELETE` | `/api/austausch/{name}` | Ordner per SFTP anlegen + Empfang einschalten (`{ordner}`, leer = `austausch`) · ausschalten (löscht nichts auf der Maschine) |
| `POST` | `/api/austausch/senden` | `{von, an, pfade[], nachricht?}` — Dateien von Maschine zu Maschine; nginx-Lesefrist 1800 s (eigene Location) |
| `POST`/`DELETE` | `/api/connections` · `/{name}` | Verbindung anlegen (erzeugt Key) · entfernen |
| `GET` | `/api/connections/{name}/pubkey` | Public Key + fertiges Setup-Kommando |
| `GET`/`PUT`/`DELETE` | `/api/rollen` · `/{name}` | Rollen fürs Task-Laufen (config/rollen/*.md) |
| `GET`/`PUT` | `/api/zeitplaene` (+ `POST /{name}/jetzt`) | geplante Tasks lesen/ersetzen · sofort ausführen |
| `GET` | `/api/models` | Modell-Liste des aktiven Providers |
| `GET` | `/api/events` | Mailbox-Änderungen als SSE (Polling bleibt Fallback) |
| `GET`/`POST` | `/api/push/key` · `/subscribe` · `/unsubscribe` · `/test` | Web-Push: VAPID-Key · Gerät an/abmelden · Testmeldung |
| `*` | `/mcp/{agent}` | MCP über HTTPS (Bearer-Token je Agent, Issue #32) |

---

## Konfiguration

```
/workspace/                 (Volume, beschreibbar)
├── projects/               vom Orchestrator angelegte Projekte
├── mailboxes/<agent>/      inbox/ · outbox/ · inbox/.processing/
├── config/
│   ├── settings.json       editierbare UI-Settings (vom Dashboard gepflegt)
│   ├── agents.yaml         Agenten: SSH-Verbindungen, Rolle (coordinator/worker)
│   ├── integrations.yaml   benannte HTTP-Integrationen je Workflow
│   ├── rollen/             Rollen für Task-Läufe (St.1, *.md mit Frontmatter)
│   ├── zeitplaene.yaml     geplante Tasks (St.2, Dialog im Agenten-Panel)
│   ├── tokens/             HTTPS-MCP-Zugangstoken (scripts/make_agent_token.sh)
│   ├── mcp_ports.json      aktive Port-Map der gebundenen MCP-Kanäle
│   ├── known_hosts         SSH-Host-Key-Pinning (TOFU)
│   └── vapid.json · push_subscriptions.json   Web-Push-Schlüssel + Geräte
├── keys/                   private SSH-Schlüssel der UI-Verbindungen (im Datei-Panel gesperrt)
├── chat.db                 Chat-Sessions (SQLite, im Datei-Panel gesperrt)
├── logs/
└── ssl/                    self-signed Platzhalter, bis echtes Zertifikat da ist
```

**`.env`** (aus `.env.example` kopieren) — Secrets, nie committen:
`ANTHROPIC_API_KEY`, `OLLAMA_BASE_URL`, `ADMIN_INITIAL_PASSWORD`,
`SESSION_SECRET`, …

**Wichtige Env-Variablen:** `WORKSPACE_DIR` (Default `/workspace`),
`DATA_CONFIG_DIR` (`/workspace/config`), `MCP_HOST`/`MCP_PORT` (`127.0.0.1`/`9000`),
`API_PORT` (`5000`), `ORCH_MODEL` (`claude-opus-4-8`).

---

## Schnellstart

### Nur den Vertical Slice testen (ohne LLM, ohne pip)

`mailbox.py` und `agent_watcher.py` brauchen nur die Python-Standardlib:

```bash
ROOT=/tmp/mb/mailboxes
PYTHONPATH=backend python3 -c "from app.mailbox import Mailbox, Task; \
  Mailbox('$ROOT','frontend').put_task(Task('task-0001','frontend','Erstelle login.html'))"
python3 scripts/agent_watcher.py --agent frontend --root "$ROOT" --dry-run --once
cat "$ROOT"/frontend/outbox/*-response.json   # status: done
```

### Vollständig lokal (Frontend + Backend + LLM)

```bash
# 1. Frontend (Terminal A)
cd frontend && npm install && npm run dev          # http://localhost:5173

# 2. Backend-Deps + Keys
cd backend && pip install -r requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...
export WORKSPACE_DIR=/tmp/mb

# 3. MCP-Server (Terminal B)
cd backend && python -m mcp_server                 # :9000

# 4. FastAPI (Terminal C)
cd backend && uvicorn main:app --host 127.0.0.1 --port 5000

# 5. optional: ein Test-Agent (Terminal D)
python scripts/agent_watcher.py --agent frontend --root "$WORKSPACE_DIR/mailboxes" --dry-run
```

Dann im Browser `http://localhost:5173` öffnen und chatten — die Aufgabe landet
real in der Mailbox, der Watcher bearbeitet sie, das Ergebnis erscheint im
MCP-Monitor.

---

## Deployment (Docker)

> **Schritt-für-Schritt-Anleitung: siehe [`START.md`](START.md)** — `.env`,
> Konfig, erster Durchlauf, Remote-Agenten, Troubleshooting.

```bash
cp .env.example .env        # ausfüllen (mindestens ANTHROPIC_API_KEY)
docker compose up --build
# Dashboard:  https://localhost:8443   (self-signed Zertifikat im MVP)
```

Der Build ist **mehrstufig**: Node baut das Frontend, ein Build-Stage kompiliert
die Python-Wheels, das schlanke Runtime-Image enthält weder `npm` noch
`build-essential`. **supervisord** startet nginx + uvicorn + mcp_server (+ optional
mcp-tunnel) und startet abgestürzte Dienste neu; bleibt ein Dienst endgültig
unten (FATAL), beendet sich der Container, damit Docker ihn neu startet.

Härtung in `docker-compose.yml`: non-root, `no-new-privileges`, `cap_drop: ALL`
+ nur nötige Caps, Healthcheck auf `/api/health`, **kein** `docker.sock`-Mount,
FastAPI/MCP-Ports nicht nach außen veröffentlicht.

---

## Sicherheit

- **Path-Traversal** unterbunden: jeder Workspace-Zugriff resolved + gegen
  `WORKSPACE_DIR` geprüft (`app/files._safe`, `_safe` im MCP-Server). Getestet.
- **Atomare Mailbox**: `tmp` + `fsync` + `os.replace` → keine halb gelesenen
  JSON-Dateien; `.processing/`-Claim verhindert Doppel-Pickup.
- **Secrets** nur in `.env`/Docker-Secrets — nie ins Frontend, nie im Klartext in
  `agents.yaml`. `/api/connections` liefert nur Name/Host/User/Modus.
- **Settings-Whitelist** (`config.ALLOWED_KEYS`): `/api/settings` ignoriert
  unbekannte Keys.
- **SSH**: Key-Only vorgesehen, `sshpass` bewusst entfernt; Credentials verlassen
  den Server nie Richtung Frontend.
- **Container**: non-root `app`-User, read-only Vorlagen-Config, kein Host-Socket.

---

## Status

Verifikations-Stand und Testkommandos pflegt **`CLAUDE.md`** (eine Quelle
statt zweier driftender Tabellen — die frühere Kopie hier behauptete noch
„MCP-Server nie gestartet", während er längst produktiv lief; Review
02.09.2026). Kurzfassung: alles Kernige läuft produktiv und ist per
`cd backend && python -m tests.run_alle` plus Browser-Prüfstand abgedeckt.

Die frühere Roadmap an dieser Stelle stammte aus der MVP-Phase und
widersprach dem eigenen Dokument (SQLite-Chat-Persistenz und der
`needs_confirm`-Rückfragen-Flow sind seit Juli 2026 gebaut und oben
beschrieben). Offene Vorhaben stehen in `PROJECT.md` bzw. der Ideenliste
des Betreibers.

Details und Designentscheidungen: siehe **`PROJECT.md`**.
