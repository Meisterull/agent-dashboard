# Agent-Dashboard — Chronik

Datierte Bauabschnitte, verschoben aus CLAUDE.md am 26.12.2026 (Wortlaut unverändert). Neuere überholen ältere.

## Issues #52–#65 (20.11.2026) — gebaut, Tests `tests/test_issues_52_65.py`

Je Issue ein Commit. Kurzfassung, was wo wohnt (Details stehen in den Modul-Docstrings):

- **#65 Post, die nicht weckt** (`weckruf.py`): `absender_hinweis` → `hinweis` im Ergebnis von
  `send_message`/`ask`; `melde_ungeweckt` → Ereignis `ungeweckt` (einmal je Eintrag); settings
  `automatik_weckt` gewinnt gegen agents.yaml; `/api/automatik/{n}/weckt` + `/wecken`; Einschalt-Dialog
  mit Haken (`bestaetigen({haken})` in Dialog.jsx).
- **#54 project-Verzeichnis** (Watcher `projekt_aufloesen`): eindeutiger Namens-Treffer → dort laufen;
  sonst Rückfrage an den Auftraggeber (Task wird geparkt, #17), nach der Antwort bzw. mit
  `project_fallback: basis` Lauf im Basisverzeichnis. `lauf.fehlstart` → Ereignis `fehlstart`;
  Handbetrieb wird am `claim_von` erkannt (`lauf_ereignisse(claim_von=…)`).
- **#60 Monatsarchiv** (`Mailbox.aufraeumen`): nichts wird gelöscht, Abgelaufenes geht zeilenweise nach
  `<mailbox>/.archiv/<JJJJ-MM>.jsonl.gz` (gzip-Mitglieder angehängt); `.failed` eigene Frist; Antworten zu
  offenen Tasks bleiben. `archiv_lesen`, `read_responses(archiv=True)`, `/api/agents/{n}/archiv`.
- **#62 Modell** (Watcher `wirksames_modell`): Task (nur aus `modelle_erlaubt`) > Rolle (Frontmatter
  `model`) > `model_nachlauf` > Agent-`model`. Task-Modell = eigener Sitzungsschlüssel.
- **#55 Kosten**: `sitzung_waehlen(kalt_s, kompakt_ab)` — kalt UND groß → neue Sitzung mit
  `uebergabe_text` (letzte Ergebnisse im Sitzungsbuch). `lauf.pause/cache_kalt` (gemessen an der ersten
  Anfrage). `app/kosten.py`: `max_kosten_tag` sperrt Watcher-Claims (`kosten_gesperrt`) und fragt den
  Menschen (weiter/stopp), `max_kosten_lauf` warnt.
- **#57 Token-Maschinen** (`app/zwischenspeicher.py`): `send_file` → Zwischenspeicher, `fetch_file`
  liefert die URL, `upload_url` eine PUT-URL; Routen `/mcp/<agent>/datei/<id>?schluessel=…` (kein
  Cookie, kein Bearer — der Schlüssel je Datei ist die Berechtigung; stehen VOR den Auffang-Routen;
  eigene nginx-Location mit Upload-Grenze). `austausch-speicher/` ist fürs Datei-Panel gesperrt.
- **#53 Uploads**: Terminal 📎/Drag&Drop/Einfügen → `POST /api/remote/{n}/eingang` →
  `~/.agent-dashboard/eingang/<Datum>/`, Pfad in die Eingabe (nicht in Container-Shells `c:…`).
  Chat: `ChatIn.files`, MCP `deliver_upload` (nur freier Kanal) → `austausch.stelle_zu`
  (relativ zum workdir, absolut nur `ablage_erlaubt`).
- **#56 Freigaben** (`app/freigaben.py`): `--permission-prompt-tool mcp__dashboard__freigabe`
  (Vertrag am 20.11.2026 mit Claude Code 2.1.326 nachgemessen: Argumente `tool_name`, `input`,
  `tool_use_id`; Antwort JSON-Text `{"behavior": "allow", "updatedInput": …}` / `{"behavior":
  "deny", "message": …}`). Tool `freigabe` gibt es auf JEDEM gebundenen Kanal (auch mit Allowlist),
  ohne Schalter ist es taub. Eigener Threadpool (`MCP_FREIGABE_PARALLEL`), weil der Aufruf bis zur
  Frist wartet; der Watcher hebt dafür den Leerlauf-Wächter an (`LAUF_EINST`). Einschalten wirkt
  erst beim nächsten Start der Automatik. Push je Anfrage mit Knöpfen (nie gebündelt).
- **#64 Geheimnisse** (`app/geheimnisse.py`): Fernet in `keys/geheimnisse.json`; an den Watcher über
  stdin (`env <base64>`, `--erwartet-env`), als `env` an claude; `schwaerze` im Watcher (alles, was
  er druckt/abliefert) und im Server (complete_task, `/api/ssh/…/buffer`).
- **#52 Erinnerungen** (`app/erinnerungen.py`): MCP `remind`/`reminders`/`cancel_reminder`/
  `snooze_reminder` (auch Token-Grundmenge); Zustell-Schleife `_erinnerungen_schleife` (30 s) in main.py.
- **#59 Liegezeit** (`app/liegezeit.py`): geprüft im Manager-Takt für ALLE Agenten; Ereignis `liegt`
  → eigener Push mit Aktionen; Einmal-Lauf über settings `automatik_einmal` (von Hand schalten löscht
  den Merker). Default an, Mo–Fr 07–18.
- **#58 Vorgänge** (`app/vorgaenge.py`): liest nur auf Anforderung alle Mailboxen. Task-Felder
  `vorgang`/`parent_task_id`; `send_task` auf einem gebundenen Kanal mit GENAU EINEM laufenden Task
  vererbt thread und Vorgang; die Outbox-Antwort trägt `vorgang: {…}`. MCP `thread_status`/`thread_note`.
- **#61 Deploy-Pakete** (`app/pakete.py`): MCP `deploy_status`, `<workspace>/pakete.json` unter
  Datei-Lock. Bewusst generisch — nichts vom konkreten Deploy-Ablauf im Code.
- **#63 Tagesbericht** (`app/tagesbericht.py`): feste Auswertung, Seite immer, Push Default AUS;
  läuft im Takt der Erinnerungs-Schleife. Push-Tipp öffnet den Dialog über `?zeige=bericht` bzw. das
  Ereignis `dashboard:zeige`.

Offen nach dem Deploy (nicht live geprüft): Freigabe-Tool gegen den echten MCP-Kanal einer
Maschine, Geheimnis-Übergabe an einen echten Watcher, Abhol-/Upload-URL von einer echten
Token-Maschine, Terminal-Upload gegen echtes SFTP, Push-Knöpfe am Handy. Nicht gebaut:
Aufwandsstufe je Rolle (#62 — kam mit #72: `--effort`),
harter Kostenabbruch mitten im Lauf (#55 — kam mit #76: `--max-budget-usd`),
„Sitzung anstupsen" (#59 — kam mit #67), Prüfung auf Klartext-Geheimnisse in ~/.claude/settings*.json (#64,
optional), Meldung der Pakete direkt aus Shell-Skripten (#61 — heute über den Agenten).

## Issue #67 (25.11.2026) — Automatik in die Terminal-Sitzung, per /ausfragen abgenommen

Schalter je Agent im Dialog „Freigaben" (settings `zustellung: {agent: {sitzung, push}}`,
`app/zustellung.py`, `/api/zustellung/{agent}`, wirkt beim nächsten Automatik-Start →
Watcher-Flags `--zustellung sitzung [--zustellung-push]`). Default bleibt headless.
Ablauf im Watcher (`in_sitzung_bearbeiten`, nur MCP-Transport, nur mit tmux):
- **Sitzung finden:** `tmux list-panes -a`, Ordner == Projektordner des Tasks (realpath), Prozess
  `claude`/`node`. Keine → headless wie bisher (Ereignis `rueckfall`).
- **Frei-Erkennung = Hook UND Bildschirm.** Hooks (UserPromptSubmit/Stop/SessionStart/SessionEnd)
  trägt der Watcher in `<projekt>/.claude/settings.local.json` ein (nur ergänzen, kaputtes JSON
  bleibt); Hook = `agent_watcher.py --sitzung-hook` schreibt `~/.agent-dashboard/sitzungen/
  <sha1(realpath)>.json`. Bildschirm = `capture-pane -p -e`: Eingabe zwischen den beiden letzten
  `────`-Linien, gedimmter Text (\e[2m, Platzhalter/Vorschlag) zählt nicht, „esc to interrupt" in
  der Fußzeile = arbeitet, keine Linien = Dialog. **Gemessen mit Claude Code 2.1.332:** Hooks
  greifen auch in einer schon laufenden Sitzung, aber die Datei entsteht erst beim ersten
  Ereignis; **Esc löst KEINEN Stop-Hook aus** → fehlt die Hook-Meldung oder steht sie auf
  „arbeitet", gilt die Sitzung nach `SITZUNG_HAENGT` (60 s) durchgehend leerem Bildschirm als frei.
- **Belegt:** Task wartet (Ereignis `wartet`) bis zur Frist (`wirksamer_timeout`), dann headless.
  Stopp während des Wartens → `claim_task(zurueckgeben=True)` legt ihn zurück in die Inbox.
- **Zustellen:** `claim_task(erneut, sitzung=True)` → `claim_von: sitzung` (24-h-Regel, Zähler weg),
  dann **Bracketed Paste** (`load-buffer` + `paste-buffer -p`) und Enter — `send-keys -l` schickte
  jede Zeile einzeln ab. Bestätigt durch den UserPromptSubmit-Hook, sonst einmal Enter nach.
- **Abschluss:** die Sitzung ruft selbst `complete_task` (steht im Kopf des getippten Texts). Der
  Watcher prüft per `claim_task(erneut)` („liegt nicht (mehr)" = erledigt); Sitzung frei ohne
  Abschluss → EINE Erinnerung; Frist um / Sitzung geschlossen → Fehlschlag „offen in der Sitzung"
  mit `claude --resume <id>`. Danach zweites `complete_task` mit `verbrauch` aus dem Transkript
  (je `message.id` einmal, ab Zustellzeit; Kosten GESCHÄTZT nach `PREISE` im Watcher, Stand
  25.11.2026 — Preise dort pflegen) und `lauf.zustellung = sitzung` (#43-Weg).
- **Meldungen:** Watcher druckt `@@zustellung {json}`; der Manager macht daraus Ereignisse der Art
  `zustellung` (nicht ins Panel-Log). Push nur mit Schalter, Tipp öffnet das Projekt-Terminal
  (`?tab=terminal&verbindung=…&projekt=…` → Ereignis `terminal:oeffnen`).
Echt geprüft 25.11.2026 auf dem Server: Claude Code (Haiku) in tmux, Hooks frisch eingetragen,
mehrzeiliger Task zugestellt, Abschluss erkannt, Verbrauch aus dem Transkript. Nicht geprüft:
gegen ein deploytes Dashboard (Ereignisse/Push/Dialog live), Windows (dort bleibt es headless).

## Issues #68–#72, #76 (06.12.2026) — Tests `tests/test_issues_69_76.py`

Je Issue ein Commit; aus der Auswertung des Echtbetriebs (Automatik überall aus, gearbeitet
wird in interaktiven Sitzungen mit Inbox-Wache).

- **#69 Watcher-Anspruch hing ewig in `.processing`** (`Mailbox.requeue_stale`): die Marke
  `.aktiv` gilt für die GANZE Mailbox — pollte dort eine Sitzung ihre Inbox, brach die Pflege
  für alle Tasks ab. Jetzt: **Watcher-Anspruch = nur der Stempel am Task** (`zuletzt_aktiv`),
  Sitzungs-Anspruch wie bisher zusätzlich `.aktiv`. MCP-Watcher-Ansprüche tragen
  `claim_kanal: "mcp"`; hält der Manager für den Agenten gar keinen Watcher mehr
  (`AutoWatcherManager.laufende()` = IST-Zustand, im Event-Loop gelesen), gehen sie nach
  `MAILBOX_STALE_WATCHER_WEG` (1800 s = drei Herzschläge) OHNE Versuchszähler zurück. Der
  Datei-Watcher stempelt nicht nach → für ihn bleibt es bei 3 h. Beim Ausschalten der Automatik
  (sanft/hart) reiht `watcher_ansprueche_zurueck` sofort zurück — **nicht** beim Herunterfahren
  des Dashboards (`stopp_alle_hart(rueckreihen=False)`, sonst liefe nach jedem Deploy alles neu).
  Panel: Bearbeiter + Stille am beanspruchten Task, Knopf ↩ (`POST /api/tasks/{a}/{id}/requeue`).
- **#71 Ereignis-Log**: `Mailbox.pflege_tagesbilanz` sammelt je Tag in `.pflege_heute.json`,
  EIN Eintrag am Folgetag. `ereignisse.ROUTINE` + `lies(ohne_routine=True)` (serverseitig, damit
  „mehr laden" stimmt); Filter-Zustand im localStorage `ereignisse.filter`.
- **#70 Erinnerungen an den Menschen** (`app/erinnerungen.py`): `remind(fuer="mensch")` → zum
  Termin nichts in die Agenten-Inbox, sondern Feld `mensch: faellig` (→ `spaeter` mit
  `mensch_wieder` → `erledigt`). `fuer_mensch` sammelt über alle Mailboxen, `mensch_aktion`
  (erledigt | spaeter | morgen | montag | wann); Routen `/api/erinnerungen/mensch[/{agent}/{id}]`.
  „Dort ist niemand" (`_niemand_da` in main.py: kein Watcher UND `.aktiv` älter als
  `ERINNERUNG_NIEMAND_MIN`) zeigt auch eigene Erinnerungen eines Agenten dem Menschen. Push kommt
  aus der Erinnerungs-Schleife (eigene Meldung mit Knöpfen; die Nachricht „zum Nachlesen" an den
  Orchestrator trägt `erinnerung_mensch` und pusht deshalb nicht noch einmal). Settings
  `erinnerung_push` {an, ohne, pause_bis}, Default AN. **Push-Knöpfe: Android zeigt nur zwei**
  (Erledigt, 1 h später) — der Rest steht im Banner. UI `components/MeineErinnerungen.jsx`
  (Banner + Liste; 🔔 im Agenten-Panel und `?zeige=erinnerungen` öffnen sie).
- **#68 Terminal-Maus** (`frontend/src/termMaus.js`, `components/MausHinweis.jsx`): Schalter je
  Terminal 🖱 App ⇄ ✂ Markieren. Abgefangen werden am Parser NUR die Protokolle
  (?9/1000/1002/1003); die Kodierungen (1006 …) bleiben bei xterm. **Gemischte Folgen**
  (`?1000;1049h`) führt xterm selbst in ihrer Reihenfolge aus, danach schaltet eine eigene Folge
  die Maus wieder ab — eigene Folgen tragen die Kennzahl 31337, an der der Abfänger sie erkennt
  (ein `term.write` aus dem Handler heraus käme zu spät für den Alternativpuffer). Mausrad/Wisch
  im Alternativpuffer: `attachCustomWheelEventHandler` verhindert Pfeiltasten in die App
  (PC: Hinweis, Finger: Kopier-Modus). Hinweis-Stufe `term.mausHinweis` (aus | kurz | immer),
  Standard neuer Terminals `term.mausStandard`; Änderungen melden sich über das Window-Ereignis
  `term:maus-einstellung`. Nicht gebaut: `tmux set-option mouse off` beim Umschalten (brächte
  gegenüber dem Abfangen nichts).
- **#72 Reasoning-Stufe**: Watcher `wirksamer_effort` (Task nur aus `effort_erlaubt` > Rolle >
  `effort_nachlauf` > Agent), `--effort` nur aus `EFFORT_STUFEN`. **Fähigkeitsprüfung**
  `claude_kann(bin)`: einmal je Binary `claude --help` lesen (`NEUE_SCHALTER`); fehlt ein
  Schalter, läuft der Task ohne ihn (`lauf.effort_ignoriert`). Rollen-Frontmatter `effort:`,
  `rollen.VORLAGEN` (vier Vorschläge, nie von selbst aktiv), `send_task(effort=…)`;
  `frontend/src/rollenText.js` ändert im Dialog nur die effort-Zeile. Verbrauch je Stufe:
  `verbrauch.aggregiere()["stufen"]`. Nicht gebaut: Auswertung je Stufe im Tagesbericht.
- **#76 harter Kostendeckel**: agents.yaml `max_kosten_lauf_modus: stoppen` → Watcher
  `--max-budget` → `claude --max-budget-usd`; `send_task(max_kosten=…)` senkt nur
  (`wirksamer_deckel`). **Gemessen (Claude Code 2.1.337):** result-Event `subtype:
  error_max_budget_usd`, `terminal_reason: budget_exhausted`, KEIN `result`-Feld, Exit 1;
  geprüft wird zwischen den Anfragen (eine kann überschießen). → `lauf.budget_erreicht` +
  `fortsetzbar`, Sitzung bleibt im Buch, kein Rückfall „frisch", zählt nicht zur Fehlerserie;
  Ereignis `budget`, `hinweis` an den Auftraggeber (`_budget_hinweis`).

Offen nach dem Deploy (nicht live geprüft): Push-Knöpfe der Erinnerung am Handy, Maus-Schalter
mit echtem tmux/Claude Code im Projekt-Terminal, Effort/Kostendeckel über einen echten
Automatik-Lauf (gemessen ist nur der direkte Aufruf auf dem Server).

## Issues #73–#80 (06.12.2026) — Tests `tests/test_issues_73_80.py`

Je Issue ein Commit. Abnahme-Proben liefen im Wegwerf-Container (Prod-Image, neuer Code
gemountet, `--network=none`): echter MCP-Prozess, für #79 dazu ein asyncssh-Server im
Probe-Prozess — das Muster, wenn keine echte entfernte Maschine zur Hand ist.

- **#73 Agenten-Einstellungen im Dashboard** (`app/agent_einstellungen.py`, ⚙ im Agenten-Panel):
  Überlagerungsdatei `agents_einstellungen.json` über agents.yaml (die bleibt byte-gleich),
  `config.OVERLAY_FELDER`, `SCHEMA` (Gruppe/Art/Optionen je Feld), strenge Prüfung ganz-oder-gar-nicht,
  Verlauf mit Zurückrollen. Die MCP-Allowlist greift ohne Neustart (`KanalMCP`, s. Kanal-Identität),
  der Watcher startet bei geänderten Einstellungen sanft neu (`auto_watcher._cfg_signatur`).
  **Neues Feld = Eintrag in OVERLAY_FELDER + SCHEMA + WIRKT + Beschriftung in AgentEinstellungen.jsx.**
- **#75 Profil auch interaktiv** (`app/profil.py`): Projekt-Terminals hängen `--model/--effort` an ein
  schlichtes `claude …`; `profil_auf_maschine` schreibt `model`/`effortLevel` in
  `~/.claude/settings.json` — **gezielter Texteingriff** (`setze_pfade`: nur die genannten Schlüssel,
  alles andere byte-gleich, Sicherung `.dashboard-sicherung`; ein JSON-Neuschrieb hätte von Hand
  einzeilig gehaltene Listen zerlegt). Leere Profil-Werte entfernen dort nie etwas. „Was läuft":
  MCP-Tool `session_status` (auch Token-Grundmenge) → `<mailbox>/.sitzungen.json`, sonst „unbekannt".
- **#78 Subagenten** (`app/subagenten.py`, `agents/*.md` = Bibliothek, im Image unter /app/agents):
  Modus `aus | bibliothek | frei` + `subagenten_modell`. **Gemessen (Claude Code 2.1.337):** das
  Werkzeug heißt `Task` in der Tool-Liste und `Agent` im Aufruf; `--disallowed-tools Agent` entfernt
  es, `Agent(<Typ>)` sperrt einen Typ, `--agents <json>` lädt Bibliotheks-Agenten,
  `CLAUDE_CODE_SUBAGENT_MODEL` setzt das Modell. Automatik = Watcher-Flags, Handbetrieb =
  `permissions.deny` + `env` über das Profil (#75; nur UNSERE Einträge werden ersetzt).
- **#77 Gesundheit** (`app/gesundheit.py`, 🩺): eine Zeile je Agent mit Ampeln — wer liest (Automatik /
  Sitzung / niemand), offene Post mit Alter, hängende Ansprüche; Fern-Befund per EINER Shell-Zeile
  (`pruef_befehl`, nur lesend; `claude auth status --json` → nur angemeldet/Art/Abo/gilt-bis, **nie
  Mail oder Organisation**), gemerkt in `gesundheit.json`. Abgefragt wird nur beim Öffnen und auf
  Knopfdruck. Hinweis „niemand liest" (settings `niemand_liest`, Default aus, einmal je Tag).
- **#74 Verbrauch der Sitzungen** (`app/telemetrie.py`): OTLP/HTTP-**JSON**-Empfänger als
  `custom_route` `/mcp/otel/v1/metrics` auf dem gebundenen Kanal (Identität = die Bindung; Token-
  Maschinen über `/mcp/<agent>/otel/v1/metrics` mit ihrem Bearer-Token). **Gemessen:** Summen mit
  `aggregationTemporality: 1` (Delta), Metriken `claude_code.cost.usage` / `token.usage`
  (`type` = input|output|cacheRead|cacheCreation) / `active_time.total`. Die Meldung trägt
  `user.email` und Konto-IDs → ausgewertet wird NUR `_ERLAUBT`. Je Tag/Modell in
  `<mailbox>/verbrauch_sitzungen.json`; Tagesgrenze im Handbetrieb nur gemeldet. Einrichtung per
  Knopf = vier Variablen im `env`-Block der Maschine (`profil.schreibe_werte`).
- **#79 Einrichtungs-Assistent** (`app/einrichtung.py`, `components/EinrichtungsAssistent.jsx`, 🧭 im
  Verbindungen-Dialog): sechs einzeln wiederholbare, idempotente Schritte unter
  `/api/einrichtung/<name>/…`. **Host-Key:** über den Assistenten angelegte Verbindungen tragen
  `hostkey: bestaetigen` — `connect_ssh` wirft `HostKeyUnbestaetigt`, statt beim ersten Kontakt still
  zu merken; bestehende bleiben bei TOFU. Token-Maschinen: Token in `keys/<name>_token` (0600), nur
  einmal angezeigt. **Inbox-Wache** jetzt im Repo: `scripts/inbox_wache.py` (nur Standardlib; endet
  mit einer Liste, sobald NEUE Post da ist, gemerkt in `inbox_wache.gemeldet.json`) +
  `skills/inbox-wache/SKILL.md`. Repo-Dateien sucht `_repo_ordner` zuerst neben dem laufenden Code.
- **#80 Teil A, Chat** (`llm.py`, `chat_store.py`, Knopf 🧠 im Chat-Kopf): Modell + Reasoning-Stufe je
  Unterhaltung, provider-neutral in `cfg["reasoning"]` → Ollama `think` / Anthropic
  `output_config.effort`; Wahl in chat.db an der Session, Herkunft (`modell`, `reasoning`) an jeder
  Assistant-Nachricht. **Gemessen (Ollama 0.40.19):** `think: false` schaltet ab, Stufen-Texte werden
  angenommen, `/api/show` nennt die Fähigkeit `thinking`. **Falle:** Ausnahmen aus dem Chat-Turn
  kommen von der MCP-Session als ExceptionGroup verpackt an — immer `llm.fehler_kern(exc)` fragen
  (sonst geht der Satz des Providers verloren und ein Nutzer-Abbruch zählt als Fehler).
- **#80 Teil B, Leitstand** (`app/leitstand.py`, Einstellungen → Leitstand, per /ausfragen
  abgenommen 06.12.2026): im Chat antwortet eine echte Claude-Code-Sitzung auf EINER festen
  SSH-Maschine, als `orchestrator`. Je Unterhaltung wählbar (Vorgabe: Leitstand, sobald
  eingerichtet), danach fest (`chat.db`: `art`, `leitstand_sid`).
  **Kanal:** `mcp_scope.agenten_fuer_kanaele()` hängt einen Eintrag `orchestrator` (Typ
  `leitstand`, alle Tools) an — nicht in `load_agents_full`, taucht also nirgends als Agent auf;
  über HTTPS nicht erreichbar (kein Token). Der Tunnel legt ihn NUR auf die Leitstand-Maschine,
  eigener Port (Standard 9099). **Brücke:** je Nachricht EIN `claude --print --output-format
  stream-json [--resume <sid>]` per SSH (`leitstand.befehl`): Text über stdin,
  `--strict-mcp-config` nur mit dem Orchestrator-Kanal als `dashboard`, `--allowed-tools
  mcp__dashboard,Read,Glob,Grep`, alles andere über `--permission-prompt-tool
  mcp__dashboard__freigabe` (Freigaben des Orchestrators schaltet `richte_ein` ein; Anfrage im
  Banner UND im Chat). Abbrechen tötet den Prozess über `~/.agent-dashboard/leitstand/<id>.pid`
  (ohne PTY kein SIGHUP). Scheitert `--resume` sofort ohne Antwort, EINMAL neu — nie nach Arbeit.
  Anhänge gehen per SFTP in den Eingang der Maschine. **Post:** `_leitstand_post_schleife`
  (`LEITSTAND_POST_TAKT` 30 s) stellt neue Orchestrator-Post gebündelt an die zuletzt benutzte
  Leitstand-Unterhaltung zu (Schalter 📬 / `leitstand.post`), nie während eines Laufs, höchstens
  6× je Stunde, Bestand beim ersten Blick nur gemerkt (`<mailbox orchestrator>/.leitstand_post.json`);
  der Chat lädt offene Leitstand-Unterhaltungen alle 10 s leise nach.
  **Gemessen (Claude Code 2.1.337, 07.12.2026), gilt auch für die Automatik-Freigaben (#56):**
  ein Permission-Prompt-Tool muss GENAU einen Textblock liefern — FastMCP legte zum
  str-Rückgabewert `structuredContent` dazu, Claude Code lehnte ab („Expected a single text
  block") → `freigabe` mit `structured_output=False`; und Claude Code bricht ein MCP-Tool nach
  300 s Stille ab → `CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT` = Freigabe-Frist + 120 s (Watcher-Kind
  und Leitstand-Lauf). Echt geprüft gegen echtes Claude Code (Haiku) über einen Loopback-SSH-Server.

Offen nach dem Deploy (nicht live geprüft): alles, was eine echte entfernte Maschine braucht —
Schreiben in deren `~/.claude/settings.json` (#75/#78/#74), Gesundheits-Abfrage und Assistent gegen
einen echten sshd, Verbrauchsmeldung durch den echten Tunnel, Inbox-Wache in einer echten Sitzung;
der Anthropic-Pfad des Chats (nur gegen ein nachgebautes SDK). Abweichungen von den Issues stehen in
den Commit-Texten.

## Issues #81–#83 (07.12.2026) — Tests `tests/test_issues_81_83.py`

Anlass: eine Sitzung im Handbetrieb lief 13 Tage, 22 Kompaktierungen, Median 470k Kontext je
Aufruf — niemand merkte es. Per /ausfragen abgenommen (alle Empfehlungen).

- **Sitzungen lesen** (`scripts/inbox_wache.py`, ein Skript für alles): `sitzung_lesen` liest
  von `~/.claude/projects/*/<id>.jsonl` nur Kopf und die letzten 3 MB (Kontext = input +
  cache_read + cache_creation der letzten Antwort, `frei` = letzte Antwort nicht `tool_use`,
  letzte Menschen-Eingabe = `origin.kind == "human"`, ohne Text mit `[Dashboard`-Marke) und zählt
  `"subtype":"compact_boundary"` blockweise; Subagenten = `<id>/subagents/*.jsonl`.
  `--sitzungen` (letzte 24 h, größter Kontext zuerst) schickt das Dashboard per SSH auf stdin
  (`python3 - --sitzungen`) — die Maschine braucht nur python3.
- **#82 Gesundheit:** Spalte „Claude-Sitzung“ (die größte), aufklappbar alle; Ampel nach
  settings `sitzung_ampel` (gelb 300k/24 h, rot 600k/72 h); die Zeit der letzten Menschen-
  Eingabe und der Transkript-Pfad verlassen die Maschine nicht (`sitzungen_auswerten`). Push
  „Sitzung groß“ (Ereignis `sitzung_gross`, je Sitzung und Stufe einmal) Default aus; nur dann
  fragt der Manager alle 30 min. Knopf „Frische Sitzung“ → `POST /api/gesundheit/{name}/frisch`:
  legt die aktuelle Wache hin, prüft das tmux-Fenster (`--frisch --pruefen`), startet den
  Helfer abgelöst (`nohup setsid … --ansage --ruhe-min 0`).
- **#83 Log + Lebenszeichen:** Handbetrieb-Abschluss heißt „bearbeitet 25 h (lag 2 min)“
  (Details `bearbeitung` = Anspruch→fertig, `liegezeit` = erstellt→Anspruch). `thread_note`
  setzt `zuletzt_aktiv` der Sitzungs-Tasks dieses Vorgangs (`Mailbox.lebenszeichen_setzen`,
  nie bei Watcher-Ansprüchen, nie rückwärts). Der Manager (`_sitzungs_schleife`, Takt
  `SITZUNG_RUNDE`) liest die Sitzungen einer Maschine nur, wenn ein Sitzungs-Task ¾ der
  Still-Schwelle erreicht (höchstens alle 10 min): schrieb ein Transkript seither, gilt das
  als Lebenszeichen. Grenze: ein einzelner stundenlanger Bash-Aufruf schreibt nichts — dafür
  sagt der Skill „stündlich `claim_task(task_id, erneut=True)`“ (kein neues Tool).
- **#81 Frische Sitzung:** Schwellen je Agent (Gruppe „Handbetrieb“: `frisch`,
  `frisch_kontext` 300k, `frisch_alter_h` 24, `frisch_vorgang_ab` 150k, `frisch_ruhe_min` 15),
  an die Wache über die Antwort von `session_status` (`profil.frisch_einstellung`; die Wache
  ruft es jetzt immer). Nur ein TASK löst aus. **Wache:** kennt ihre Sitzung aus
  `CLAUDE_CODE_SESSION_ID` und das Fenster aus `TMUX_PANE`; fällig → Meldung „FRISCHE SITZUNG
  FÄLLIG“ (nichts beanspruchen, Stand per thread_note, Antwort beenden), Post NICHT als
  gemeldet gemerkt, Helfer `--frisch` per `start_new_session`: wartet (Transkript fertig +
  Eingabezeile leer + 5 s Ruhe + keine Menschen-Eingabe in der Ruhezeit), beendet eine alte
  Wache der Sitzung (`~/.agent-dashboard/wache/<sid>.pid`), tippt `/clear` (send-keys -l) und
  danach „[Dashboard] … Starte die Inbox-Wache“. Mensch aktiv bzw. kein tmux → nur Hinweis.
  Was geschah, meldet `session_status(frisch=…)` → Ereignis `frisch`. **Watcher (#67):**
  `--frisch an:kontext:alter_h:vorgang_ab:ruhe` (nur mit Zustellung „Sitzung“),
  `frisch_vorher` vor dem Eintippen: Ansage, warten bis wieder frei, `/clear`, neue
  session_id im Hook abwarten; Meldungen `frisch_*` → Ereignis `frisch`.
  **Echt geprüft (Claude Code 2.1.337, Haiku in tmux):** Ruhezeit verhindert /clear; Ansage →
  Antwort → /clear → neue Sitzung mit eigener Datei, die Dashboard-Eingabe zählt dort nicht als
  Mensch; die Wache in der Sitzung sieht `TMUX_PANE` und `CLAUDE_CODE_SESSION_ID` und löst den
  Helfer aus. Achtung beim Testen: die frische Sitzung startet auf Bitte eine Wache — ohne
  `--mcp-url` spricht die mit dem echten Kanal der Maschine.

## Ordner hochladen (Issue #84, 13.12.2026) — Tests `tests/test_issue_84.py`, Browser `test_ordner_browser.cjs`

Ein Ordner ist weiter eine Folge einzelner Datei-Uploads (#48), jede mit `relpath=projekt/sub/datei.txt`.
- **Prüfung serverseitig je Teil** (`files.relpfad_teile`): kein `..`/`.`/leerer Teil, nichts Absolutes, kein
  Laufwerksbuchstabe/UNC, keine Steuerzeichen, ≤ 32 Ebenen; auf **Windows-Zielen** (erkannt am SFTP-Pfad `/C:/…`,
  ohne Befehl) zusätzlich reservierte Namen (CON, aux.txt …), `<>:"|?*`, Punkt/Leerzeichen am Ende — abgewiesen,
  nie still umbenannt. Workspace: Unterordner Schritt für Schritt angelegt, Symlink unterwegs/am Ziel = Fehler.
- **`vorhanden=behalten`** legt exklusiv an (`xb`), `SchonDa` → `uebersprungen` in der Antwort; geöffnet wird VOR
  dem Aufräum-try, sonst löschte das Aufräumen die vorhandene Datei. Vorgabe bleibt `ersetzen` (alter Weg).
  `POST /api/files/vorhanden` bzw. `/api/remote/{n}/vorhanden` sagt vorab, was es gibt.
- **Frontend** (`frontend/src/ordnerUpload.js`): `<input webkitdirectory>` (Knopf ⇪📁, auf iOS ausgeblendet) und
  Drag & Drop über `webkitGetAsEntry` (Items IM Ereignis lesen; `readEntries` liefert in Stücken). Datei-Panel:
  gibt es den obersten Ordner schon → `waehlen` (Dialog.jsx): zusammenführen/behalten (Vorhandenes wird gar nicht
  erst gesendet), zusammenführen/ersetzen, umbenennen (name-2), überspringen; Abbrechen = nichts. Bei Ordnern
  läuft der Upload über Einzelfehler weiter, Bilanz am Ende; Abbruch nennt, was schon angekommen ist.
- **Chat:** ein Chip je Ordner, Upload nach `uploads/chat/<Tag>/<freier Name>`, der Server bekommt den
  Ordnerpfad (`_chat_text`: eine Zeile mit Umfang); Leitstand legt ihn per `eingang_ordner` + Upload in den
  Eingang, `deliver_upload` stellt Ordner zu (`austausch.stelle_ordner_zu`: oberster Name frei per `mkdir`, nur
  SSH-Maschinen, ≤ 2000 Dateien, Symlinks nicht verfolgt).
- **Terminal:** Drop mit Ordner → `POST /api/remote/{n}/eingang-ordner` (freier Ordner im Eingang), Dateien per
  `/upload?relpath=…&vorhanden=behalten`; in die Eingabe kommt der Ordnerpfad einmal.
Nicht gebaut: „als ZIP hochladen und entpacken" (Vorschlag 6 im Issue), Ordnerknopf in der Terminal-KeyBar
(dort nur Drag & Drop).

## Bildschirm wachhalten (13.12.2026)

`frontend/src/wachhalten.js` + `components/Wachhalten.jsx`: Screen Wake Lock, solange das Dashboard sichtbar ist.
Pro Gerät `ui.wachhalten` (an/aus; ohne Eintrag: Touch an, PC aus), Knopf 🔆/💤 in der TopBar und Haken unter
Einstellungen → Bildschirm, wirkt sofort. Der Browser gibt die Sperre beim Verbergen frei → bei `visibilitychange`
und beim nächsten Tipp neu anfordern (eine laufende Anforderung wird geteilt, nie zwei Sperren); Ablehnung
(Energiesparmodus) = ⚠️, kein Absturz. Braucht https; ohne API kein Knopf.

## F14 Claude-Konten (14.12.2026) — Tests `tests/test_f14_konten.py`, per /ausfragen abgenommen

Mehrere Claude-Konten über `CLAUDE_CONFIG_DIR`, wählbar je Agent und je Projekt. **Kein
automatischer Wechsel, keine Limit-Erkennung** (bewusst; Nutzungsgrenzen nicht umgehen).
- **Liste** (`app/konten.py`, Einstellungen → Claude-Konten): `DATA_CONFIG_DIR/konten.json`,
  global für alle Maschinen, benannt, mit Farbe. `konto1` = `~/.claude` = Verhalten wie vor F14,
  Pflicht und Vorgabe. Verzeichnis immer `~/<ein Name>`; Löschen nur, wenn kein Agent/Projekt es nutzt.
- **Wahl:** Agenten-Feld `konto` (Overlay #73), Projekt-Feld `konto` (leer = wie Agent).
  `konten.fuer_agent/fuer_projekt`; unbekannt → Klartext-Fehler, NIE still Konto 1.
- **Startpfade:** Projekt-Terminal (`posix_startkommando`: Prüfung `[ -d … ] || exit 4`, Marke
  `@dashboard_konto` an der tmux-Sitzung, `export CLAUDE_CONFIG_DIR=… OTEL_RESOURCE_ATTRIBUTES=
  dashboard.konto=<id>` vor dem Befehl; Windows über `set`), Automatik (`--konto/--konto-ordner`
  → Watcher setzt die Variablen fürs claude-Kind, fehlender Ordner = Preflight rc=1, Manager sperrt
  vorher selbst), Leitstand (`leitstand.befehl`). Konto-Wechsel bei laufender tmux-Sitzung:
  `ProjektKonto.jsx` vergleicht soll/ist (`GET /api/projekte/{v}/{p}/konto`) → Hinweis +
  „neu starten“ (`respawn-pane -k`, `claude --continue`). Ohne tmux kein Neustart-Knopf.
- **Anzeige:** Abzeichen im Agenten-Panel, Terminal, Ergebnis (nur ≠ konto1), Verbrauch je Konto
  (`verbrauch.aggregiere()["konten"]`, Sitzungs-Telemetrie über das OTEL-Attribut `dashboard.konto`
  — gemessen 2.1.347: steht in Resource UND an jedem Datenpunkt; `_ERLAUBT` lässt es durch).
- **Einrichtung** (Assistent, Schritt „Konten“; `einrichtung.konten_stand/konto_einrichten`):
  Ordner 0700, `projects/skills/plugins/settings.json/settings.local.json` als Link auf ~/.claude
  (nur wenn dort vorhanden; Eigenes bleibt und wird gemeldet), dashboard-MCP mit CLAUDE_CONFIG_DIR
  in `<ordner>/.claude.json`. Anmeldung macht der Mensch: sid `k:<konto>` in der Brücke →
  `claude auth login` + Shell. Gesundheit (#77) zeigt je Konto eingerichtet/angemeldet (gleiche
  Shell-Zeile; Marke heißt `@@angemeldet`, weil der Prüfbefehl das Wort „login“ nicht enthalten darf).
Nicht gebaut: Konto für Token-Maschinen (dort setzt der Mensch die Variable selbst). Handsitzungen
ohne Dashboard (z. B. Alias) zählen im Verbrauch als Konto 1, solange sie das OTEL-Attribut nicht setzen.

## Lagebild (20.12.2026, per /ausfragen abgenommen) — Tests `tests/test_lagebild.py`, Browser `test_lagebild_browser.cjs`

Gemeinsames Gedächtnis über alle Projekt-Terminals EINER Maschine (`lagebild.json` → `verbindung`,
Vorgabe Leitstand-Maschine), auch für unterwegs (Sprachmodus der Claude-App über Claude Docs).
- **Skript auf der Maschine** (`scripts/lagebild.py`, nur Standardlib): das Dashboard legt Skript +
  `~/lagebild/.auftrag.json` per SFTP hin und startet `nohup setsid … lauf` (ein Deploy bricht nichts ab);
  Fortschritt `~/lagebild/.status.json`, Ergebnis `.stand.json`, `.vorschlaege.json`, `unterwegs.jsonl`
  (append-only), Seiten `<projekt>.md`, `vorhaben/<slug>.md`, `uebersicht.md`, `eingang.md`, eigenes Git.
  flock auf `.lock` gegen Doppelläufe; „läuft“ älter als 2 h gilt als abgestürzt.
- **Spoiler-Schutz per Bauart:** das Modell läuft OHNE Werkzeuge (`--tools "" --strict-mcp-config
  --setting-sources ""`, eigene `--system-prompt`) und bekommt nur, was das Skript sammelt: Git-Log,
  `*.md` DIREKT im Projektordner (minus `sperre`-Muster), Gedächtnis `~/<konto>/projects/<slug>/memory`.
  Unterordner nie. Fingerabdruck (HEAD, status, Größe+mtime dieser Dateien, bestätigte Abhängigkeiten,
  VERSION) → nur Geänderte bekommen einen Lauf. Kaputte Antwort (Abschnitt fehlt) → alte Seite bleibt.
- **Docs-Weg, gemessen 20.12.2026 (Claude Code 2.1.353):** headless `claude --print --allowed-tools
  mcp__claude_ai_Claude_Docs` legt Docs an, liest und ersetzt sie — in beiden Konten. **Fallen:**
  `--strict-mcp-config` blendet die claude.ai-Connectoren aus; für konto1 KEIN `CLAUDE_CONFIG_DIR`
  setzen (sonst sucht Claude Code `.claude.json` in `~/.claude/`). Die App schreibt im Sprachmodus in
  das Doc, das sie gerade offen hat, und in eigenen Worten → EIN Doc je Konto mit Abschnitt „Von
  unterwegs“; der Lauf holt VOR dem Neuschreiben alles ab, was nicht aus der zuletzt geschriebenen Fassung
  (`.docs/<konto>.md`) stammt. Scheitert das Abholen, wird das Doc NICHT überschrieben.
- **Dashboard** (`app/lagebild.py`, Routen `/api/lagebild…`, Dialog `components/Lagebild.jsx`, 📋 in der
  TopBar, `?zeige=lagebild`): Einstellungen ganz-oder-gar-nicht geprüft; nicht mitgeschickte Teile
  (`projekte`, `vorhaben`) bleiben. Abhängigkeiten bestätigen/streichen/Status; Schlüssel- und Slug-Regel
  doppelt (Skript + Modul, Test prüft Gleichheit). Planer `_lagebild_schleife` (60 s): einmal am Tag ab
  `uhrzeit`, danach neue Einträge von unterwegs als `message` von `lagebild` an den Orchestrator
  (→ Leitstand-Post), Fehler als Ereignis `lagebild` bei der Maschine.
Nicht gebaut: Sprachfunktion im Dashboard, mehrere Maschinen, Schreiben in die Projekt-Repos.

## Gäste (25.12.2026, per /ausfragen abgenommen) — Tests `tests/test_gaeste.py`, Browser `test_gast_browser.cjs`

Andere Menschen bekommen einzelne Projekte (Terminal + Dateien), sonst nichts. Admin bleibt das
`.env`-Passwort, alte Token (`ts.sig`) gelten weiter.
- **Benutzer** (`app/benutzer.py`, `DATA_CONFIG_DIR/benutzer.json` 0600): scrypt-Hash, `version`
  (Passwort/Abschalten/Verbindung ändern → +1 = alle Gast-Token tot; Token `g1:<name>:<version>:<ts>.<sig>`),
  `quelle` (Maschine), `konto`, `linux`, `projekte`. `auth.sitzung(token)` → admin | gast | None — Middleware
  UND `/ws/ssh` fragen das. Abschalten/Passwort trennt offene Terminals (`ssh_bridge.trenne_clients`, 4401).
- **Deny by default:** `benutzer.erlaubt` (Middleware) = kurze Allowlist; `/api/auth/verify` (/ext) ist NICHT
  drin. Zweite Stufe in den Routen: `_gast_pfad` (jede Remote-Datei-Route, Pfad auf der Maschine per
  `realpath` aufgelöst, nicht vorhandene Ziele über den nächsten Vorfahren, Link ins Leere = nein, Löschen/
  Umbenennen der Projektwurzel = nein), `_gast_sid` (buffer/session), `/ws/ssh` nur `p:<freigegeben>` der
  eigenen Verbindung (4403). `test_alle_routen_gegen_die_allowlist` zählt JEDE Route der App — **eine neue
  Route, die Gäste brauchen, muss dort UND in `erlaubt` eingetragen werden**, sonst ist sie für Gäste zu.
- **Gast-Verbindung** `gast-<name>` (agents_ui.yaml, `gast: true`, eigener Schlüssel, User = Linux-Gast):
  `load_agents_full` blendet sie aus (kein MCP-Kanal, Tunnel, Automatik, Gesundheit, kein Empfänger);
  `agent_connection` und `load_connections` (Feld `gast`) kennen sie. Projekte der Gast-Verbindung spiegelt
  `projekte_spiegeln` aus der Quelle, Pfad `/home/<linux>/<ordnername>`.
- **Auf der Maschine** (`scripts/gast_einrichten.sh`, Zeile im Dialog, Skript legt das Dashboard per SFTP
  nach `~/.agent-dashboard/`): Benutzer ohne Passwort/Gruppen, Schlüssel mit `no-port-forwarding,…`,
  `setfacl -R -P u:<gast>:rwX` + Default-ACL für Gast UND Eigentümer, **Bind-Mount** via /etc/fstab.
  **Kein Durchgangsrecht auf das Home des Admins** — nachgestellt: mit `x` dort liest der Gast jeden
  755-Ordner, dessen Namen er kennt. Echt geprüft im Wegwerf-Container (Debian, privileged): 20 Proben.
- **Eigene Projekte** („+ Projekt“ in der Gast-Ansicht): `POST /api/ich/projekte` legt `/home/<linux>/<name>`
  über die GAST-Verbindung an (SFTP `mkdir`, exklusiv), Liste `eigene` im Benutzer; `projekte_spiegeln`
  hängt sie an (Befehl `claude`, freigegebenes Projekt gleichen Namens gewinnt), Admin-Änderungen lassen
  sie stehen. `DELETE /api/ich/projekte/<name>` nimmt nur aus der Liste + beendet die tmux-Sitzung, der
  Ordner bleibt. Der Admin erreicht sie über die Verbindung `gast-<name>` (Dateien/Terminal).
- **Claude Code beim Gast:** eigene Installation in seinem Home (offizieller Installer über seine
  Verbindung) — die des Admins liegt in dessen Home und ist bewusst unerreichbar.
Nicht gebaut: Rücknahme auf der Maschine (umount/ACL von Hand), Gäste auf Token-Maschinen, Push/Chat für Gäste.
Offen nach dem Deploy: Einrichtung auf dem echten Server, Claude-Anmeldung des Gastes, Datei-ACL bei
Dateien, die ein Projekt-Container neu anlegt.

## Bug-Hunt 22.10.2026 (Stand 268e28e)

Multi-Agent-Lauf (16 Leser, 4 Zweitprüfer, Rest wegen Kontolimit von Hand bewiesen): 48 bestätigte
Fehler, Bericht in Claudes Memory (`reference_agent_dashboard_bugreport_2026-10-22.md`), 144 Verdachte
mit Bewertung ≤ 3 ungeprüft. Gefixt in Runde 1 (Tests `tests/test_bughunt_2026_10_22.py`):
- **Neue Datei** überschrieb eine vorhandene gleichen Namens mit 0 Byte → `write_file(…, neu=True)`
  (lokal + SFTP per `lstat`), `FileWriteIn.neu`, `saveFile(…, neu)` in api.js.
- **▶-Testknopf** eines Zeitplans stempelte `letzter_lauf` → der reguläre Lauf desselben Kalendertags
  fiel aus (Tagesregel in `ist_faellig`). `_poste(stempeln=False)` für `jetzt_ausfuehren`.
- **Remote-Suche** lieferte nach dem Zeitdeckel „0 Treffer": `_fuehre_aus` las mit EINEM `read()` bis
  EOF, `wait_for` warf das Gelesene weg → jetzt stückweise in `bytearray`s. Test-Fakes für Ströme
  müssen sich wie Ströme verhalten (Daten einmal, dann `b""`), sonst Endlosschleife.
- **Symlink löschen/umbenennen** traf das Ziel (`_safe` löst auf) → `_eintrag()` nimmt den rohen Pfad,
  wenn er ein Link ist; `delete` hängt Links nur aus.
- **Chat-Anhänge** scheiterten immer („kein Verzeichnis: uploads/chat/<Datum>") — niemand legte den
  Tagesordner an. `upload_ziel` legt fehlende Zielordner jetzt an (Datei an der Stelle bleibt Fehler).
Runde 2 (14.12.2026): alle übrigen Funde M2–M29 und N1–N11 gefixt — M11 und M27 waren schon
nebenbei erledigt. Tests `tests/test_bughunt_runde2.py` (M8/M9 nur mit FastAPI, also im Container),
dazu in `test_mcp_tools` (M10), `test_mcp_send_file` (N4), `test_ssh_bridge` (M12/M13), `test_suche`
(N2/N3) und `frontend/tests/test_bughunt.mjs` (M25/M26/N11). Ohne Test, nur gelesen: M15 (Automatik
„Aus" während „startet"), M29 (Chat-Wechsel beim Upload), N8/N9 (Agenten-Panel), N5 (make_cert.sh,
von Hand durchgespielt). Merker daraus: Ereignis-Log sperrt Anhängen/Rotieren über
`.ereignisse.jsonl.lock` (NICHT den Mailbox-Lock — schreibe läuft unter ihm); JSONL nur an `\n`
trennen; Schreib-Pfade für agents_ui/projekte/zeitplaene lesen streng (kaputt → ablehnen, 409);
Remote-Suche erkennt GNU-find in der System-Probe (`SYSTEM_PROBE`), Inhaltssuche mit `grep --null`.
Ungeprüft aus dem Bericht bleiben die 144 Verdachte mit Bewertung ≤ 3.

## Bug-Hunt 14.12.2026 (Backend + Scripts seit 268e28e)

44 Agenten, 22 Verdachte bewiesen → 20 Fehler, 19 gefixt (Tests `tests/test_bughunt_2026_12_14.py`, dazu
`test_mcp_tools`, `test_ssh_bridge`, `test_bughunt_runde2`). Bericht in Claudes Memory
(`reference_agent_dashboard_bugreport_2026-12-14.md`). Bewusst NICHT geändert: ein nach Rückfrage
geparkter Task beginnt bei „kalt UND groß“ (#55) neu mit Übergabe — Zwischenstand und Antworten
kommen über `merged_instruction` mit; die Regel „dieselbe task_id setzt IMMER fort“ gilt nur ohne
diese Kostenbremse. Merker: `claim_task` muss jedes Feld liefern, das der Watcher aus dem Envelope
liest (effort, rollen_effort, max_kosten fehlten); `gesundheit.pruef_befehl(None)` = keine
Tunnel-Probe — SSH-Aufrufer geben `mcp_port or 9000`; alles, was als `--…` an den Watcher geht,
gehört in `_ssh_cfg` (sonst kein Neustart bei Änderung); Monatsarchiv liest gzip-Mitglieder
einzeln (`_gzip_zeilen`); 18 ungeprüfte Verdachte mit Bewertung 3 stehen im Bericht.
