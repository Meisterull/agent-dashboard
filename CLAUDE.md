# CLAUDE.md

Arbeitsanleitung für Claude Code in diesem Repo. Kurz und aktuell halten.
Ausführliche Doku: `README.md`. Ursprünglicher Plan + Statushistorie: `PROJECT.md`.

Verzeichnisbaum mit einer Zeile je Datei: `docs/VERZEICHNIS.md`. Datierte Bauabschnitte (Issues, Features,
Bug-Hunts) mit Entscheidungen, Dateien und Tests: `docs/CHRONIK.md` — vor einer Änderung an einem Teil dort den
passenden Abschnitt lesen (`grep -n`). Neue Bauabschnitte kommen ans Ende von `docs/CHRONIK.md`, nicht hierher.

## Was das ist

Single-Container-Dashboard, über das ein zentraler **Orchestrator** (LLM) Aufgaben
plant und an mehrere entfernte **Claude-Code-Agenten** delegiert. Transport zwischen
Container und Agenten ist eine **Datei-Mailbox** (inbox/outbox als JSON). Der
Orchestrator bekommt seine Tools über einen **MCP-Server** im Container.

```
Browser ─HTTP/WS─ nginx ─ FastAPI (orchestrator) ─MCP─ mcp_server (Tools)
                                   │
                                   └─ /workspace/mailboxes/<agent>/{inbox,outbox}
                                          ▲
                          Agent-PC: agent_watcher.py ─ startet claude-code
```


## Befehle

```bash
# Frontend
cd frontend && npm install && npm run dev        # http://localhost:5173 (proxyt /api,/ws)
cd frontend && npm run build                     # erzeugt dist/ (nginx liefert es aus)
cd frontend && for f in tests/test_*.mjs; do node $f || echo "FEHLER $f"; done   # alle rechnerischen Tests
cd frontend && node tests/test_woerter.mjs       # Wörterbuch-Konsistenz — nach jedem neuen UI-Text

# Browser-Tests (Prüfstand ohne Backend/Login, ?panel=… wählt den Teil; Host hat keine GUI-Libs)
cd frontend && npx vite build --config tests/vite.pruefstand.mjs     # → /tmp/pruefstand
python3 -m http.server 8177 --directory /tmp/pruefstand &
docker run --rm --network=host -v "$PWD/tests:/t" -e NODE_PATH=/usr/src/app/node_modules \
  --entrypoint node zenika/alpine-chrome:with-puppeteer /t/test_<teil>_browser.cjs

# Backend (braucht: pip install -r backend/requirements.txt)
cd backend && python -m mcp_server               # Tools, :9000
cd backend && uvicorn main:app --host 127.0.0.1 --port 5000
cd backend && python orchestrator.py             # CLI-Chat statt Web

# Tests: Standardlib, Host wie Container
cd backend && python -m tests.run_alle           # alle Module (je eigener Prozess)
cd backend && python -m tests.test_<modul>       # einzelnes Modul
# Module, die FastAPI brauchen (z. B. test_gaeste), testen die Routen nur im Prod-Image:
docker run --rm --network=none -u 10001 -v $PWD/backend:/app/backend:ro -v $PWD/scripts:/app/scripts:ro \
  -w /app/backend --entrypoint python agent-dashboard:latest -m tests.test_<modul>

# Vertical Slice ohne LLM
python scripts/agent_watcher.py --agent frontend --root /tmp/mb/mailboxes --dry-run --once

# Ganzer Stack / Deploy
docker compose up -d --build                     # nginx+api+mcp+mcp-tunnel via supervisord
```

Welcher Test was prüft, steht in `docs/VERZEICHNIS.md` (Abschnitt „Tests je Datei“) und im Kopf jeder Testdatei.

## Regeln beim Ändern

- **Neue UI-Texte** immer in `t("Deutscher Text")` + Eintrag in `frontend/src/sprache/woerter_*.js`;
  danach `node tests/test_woerter.mjs`.
- **Neues MCP-Tool:** in `register_tools` (mcp_server.py) registrieren UND den Namen in
  `mcp_scope.KNOWN_TOOLS` aufnehmen.
- **Neues Agenten-Feld** (Einstellungen-Dialog): Eintrag in `config.OVERLAY_FELDER` + `SCHEMA` + `WIRKT`
  (app/agent_einstellungen.py) + Beschriftung in `AgentEinstellungen.jsx`. Alles, was als `--…` an den
  Watcher geht, gehört in `_ssh_cfg` (sonst kein Neustart bei Änderung).
- **Neue Route, die Gäste brauchen:** in `benutzer.erlaubt` UND in `ERWARTET` von
  `test_gaeste.test_alle_routen_gegen_die_allowlist` eintragen — sonst ist sie für Gäste zu (deny by default).
  Remote-Dateirouten prüfen Gast-Pfade zusätzlich mit `_gast_pfad`.
- **Push-Meldungen nur über `runden.melde(m)`** (app/runden.py), nicht direkt `push.sende_an_alle` — sonst
  umgeht die Meldung das Bündeln. Was sofort kommen muss, gehört in `runden.ist_sofort`.
- **Skills mitziehen:** ändert sich das Verhalten von `app/austausch.py` oder MCP-Tool-Signaturen, auch
  `skills/<name>/SKILL.md` anpassen.
- **Provider-neutral bleiben** (`app/llm.py`): nichts Anthropic-Spezifisches in orchestrator_core/main.
- **Generisch, nicht workflow-spezifisch:** Zielsysteme sind Zeilen in `integrations.yaml`
  (`call_integration`), nichts davon im Code hartverdrahten.
- **Ehrlich kennzeichnen, was verifiziert ist.** Produktiv läuft der Orchestrator gegen Ollama
  (`ORCH_PROVIDER=ollama`); der Anthropic-Pfad (Prompt-Caching, Thinking-Blöcke, `stop_reason`) ist nur
  gegen ein nachgebautes SDK getestet.
- **Neue Bauabschnitte** (Issue, Feature, Bug-Hunt) mit Entscheidungen, Dateien, Tests ans Ende von
  `docs/CHRONIK.md`; hier nur, was als Regel oder Falle dauerhaft gilt.

## Architektur — Regeln und Fallen

Die volle Begründung zu jedem Punkt steht in `docs/CHRONIK.md`, Abschnitt „Architektur, Status und Fallen im Detail“.

- **Tools laufen über MCP:** `orchestrator_core.run_turn` öffnet je Runde eine MCP-Session; CLI und FastAPI
  teilen diesen Kern.
- **Mailbox ist die riskanteste Primitive** (`app/mailbox.py`): atomar schreiben (`tmp` + `fsync` +
  `os.replace`), nie naiv `open(...).write()`. Read-Modify-Write nur unter `self._lock()` (flock; API und
  MCP-Server sind getrennte Prozesse) — Lock je Thread re-entrant, aber NIE über zwei Mailboxen
  verschachteln. `claim_task` ist exklusiv (`AlreadyClaimed`, nur `erneut=True` liefert dem eigenen
  Bearbeiter erneut), `complete_task` ist absichtlich wiederholbar (`already: true`).
- **Wartung im API-Prozess** (`mailbox.pflege`, `MAILBOX_PFLEGE_INTERVALL` 900 s): verwaist = keine
  Lebenszeichen seit `MAILBOX_STALE_ALTER` (3 h; Sitzungs-Ansprüche 24 h). Der Watcher stempelt alle
  10 min (`HERZSCHLAG`) per `claim_task(erneut=True)`; der leere Poll `inbox(kind="task")` zählt bewusst
  NICHT. Nur Watcher-Ansprüche werden nach 3 verstummten Läufen aufgegeben. `needs_confirm` (geparkt nach
  Rückfrage) fasst die Pflege nicht an — der Ausgang ist ✕ an der Frage (Task scheitert mit Klartext).
- **Multi-Provider** (`ORCH_PROVIDER=anthropic|ollama`, neutrale History): auf dem Anthropic-Pfad die rohen
  Content-Blöcke in `_anthropic` unverändert zurückgeben (Thinking-Blöcke tragen eine Signatur); jeder
  `tool_call` braucht ein `tool_result` (`llm.repariere_history`). Fehler aus dem Chat-Turn kommen als
  ExceptionGroup — immer `llm.fehler_kern(exc)`.
- **Kanal-Identität** (`app/mcp_scope.py`): je SSH-Agent ein gebundener MCP-Port (ab :9100), der Server leitet
  agent/sender aus der Bindung ab. **Kein Fallback auf den freien Kanal :9000** — dort wären agent/sender frei
  wählbar. Auto-Ports bleiben stabil (`mcp_ports.json` wird wiederverwendet). Allowlist/Port-Änderungen
  wirken ohne Neustart (`KanalMCP`, Abgleich alle 20 s). Empfänger nur aus `list_agents` (keine
  Geister-Mailboxen durch Tippfehler).
- **Automatik** (`app/auto_watcher.py`): Watcher-Skript wird bei jedem Start per SFTP hingelegt. Not-Aus =
  **"kill" auf stdin** (killpg / `taskkill /F /T`) — Verbindung schließen allein reicht NICHT (ohne PTY kein
  SIGHUP, der Lauf liefe verwaist weiter). rc=1 (Preflight/Fehlerserie) → „gesperrt“, kein Auto-Neustart.
  Die instruction geht über **STDIN** des claude-Kinds, nie in die Argumentzeile (Windows: cmd.exe parst die
  Zeile des claude.cmd-Shims erneut). Headless beantwortet niemand Freigabe-Fragen — was die Automatik
  darf, MUSS als Flag mitkommen. `finde_claude` sucht auch in ~/.local/bin (nicht-interaktive SSH-Shell
  hat den Login-PATH nicht). Zeitgrenzen: `CLAUDE_LEERLAUF` 900 s ohne Event, `CLAUDE_TIMEOUT` 7200 s Wanduhr;
  ein Task darf sie nur senken.
- **Sitzung fortsetzen** (Watcher `run_claude_sitzung`): je Arbeitsverzeichnis + Rolle eine Sitzung per
  `--resume`; dieselbe task_id setzt immer ihre eigene Sitzung fort. Scheitert `--resume` sofort ohne
  Assistant-Nachricht, EINMAL frisch — nie nach echter Arbeit.
- **Weckruf** (`app/weckruf.py`): Post weckt einen Automatik-Agenten nur über einen gebündelten Task vom
  Server; Schleifenschutz `weckt: false` + höchstens 6 je Absender/Stunde.
- **Ereignis-Log** (`app/ereignisse.py`): nur der Server schreibt (O_APPEND-Zeilen < 4 KiB); Anhängen/Rotieren
  über `.ereignisse.jsonl.lock`, NICHT den Mailbox-Lock. Ereignisse aus dem MCP-Prozess erreichen keinen
  In-Process-Hook → Push über Datei-Wächter.
- **Rückfragen:** Am Dashboard sitzt der `orchestrator` (`mailbox.ORCHESTRATOR`); nur Fragen mit
  `fuer_mensch` sind seine. Antwortet er für einen Agenten, steht `answered_by: "dashboard"` im Envelope.
- **Dateiaustausch** (`app/austausch.py`): nie überschreiben (-2, -3 …), exklusiv in `.<name>.teil` schreiben,
  dann nicht überschreibend umbenennen. Die API nimmt den Verbindungs-Cache `remote_files.sftp_client`; das
  MCP-Tool `send_file` läuft im MCP-PROZESS und baut frische Verbindungen (der Cache hängt am Event-Loop der
  API und ist dort tabu).

- **Globale Skills** (`app/skills.py`): auf den Maschinen nur anfassen, was in `~/.claude/skills/.dashboard.json`
  steht — ein fremder Skill gleichen Namens bleibt (Konflikt). Die globale CLAUDE.md nur zwischen
  `<!-- dashboard:anfang -->`/`<!-- dashboard:ende -->` ändern; weitere Konten verlinken skills/, NICHT CLAUDE.md.

- **Wissensspeicher** (`app/wissen.py`): das Original liegt in `/workspace/wissen` (API und MCP-Prozess, flock);
  `~/wissen` auf der Leitstand-Maschine ist nur ein Spiegel mit Git — dort nie von Hand ändern. Neue Einträge
  meldet der API-Prozess (`wissen.pflege` → `runden.melde`), der MCP-Prozess schreibt nur Dateien. Bereich
  (privat|firma) kommt vom Projekt; Firma und Privat nie über Kreuz, Gäste nie globale Einträge.

## Sicherheit

- **Path-Traversal:** jeder Workspace-Zugriff über `app/files._safe` bzw. `_safe` im MCP-Server (resolve +
  Prüfung gegen WORKSPACE). Nie roh joinen — auch nicht Pfadsegmente aus der URL (`main._agent_base`/
  `_geprüfte_id`). Symlinks beim Löschen/Umbenennen nur aushängen (`_eintrag()`).
- **Secrets:** nur in `.env`/`secrets/` (im Container `/run/secrets`, uid 10001 lesbar), nie ins Frontend,
  nie im Klartext in `agents.yaml`. `/api/connections` gibt nur Name/Host/User zurück. `SESSION_SECRET`
  setzen. `files.GESPERRT` hält `keys/`, `ssl/`, `chat.db`, `austausch-speicher/` aus dem Datei-Panel.
- **`/ext/`-Proxy ist eine Allowlist:** nginx lässt private IPv4 durch, `/api/auth/verify` prüft gegen
  `settings.external_windows`. **Geprüft wird der Header `X-Ext-Ziel`, NIEMALS die URI** (nginx normalisiert
  `..` vor dem Matching, `$request_uri` kann ein erlaubtes Ziel vortäuschen).
- **Auth:** alle /api-Routen außer health/auth verlangen das Session-Cookie (`app/auth.py`, Passwort =
  `ADMIN_INITIAL_PASSWORD`; ohne Passwort ist die API offen = Dev-Modus). `auth.sitzung(token)` → admin |
  gast | None — Middleware UND `/ws/ssh` fragen das. Gäste: deny by default (`benutzer.erlaubt`).
- **Settings-Whitelist:** `config.ALLOWED_KEYS` — `/api/settings` ignoriert unbekannte Keys.
- **Container:** non-root `app` (uid 10001), `cap_drop: ALL`, kein `docker.sock`-Mount.
- **`/api/health` darf NICHT von MCP/Anthropic abhängen** (Docker-Healthcheck).
- **Gast auf der Maschine** (`scripts/gast_einrichten.sh`): kein Durchgangsrecht auf das Home des Admins
  (mit `x` dort liest der Gast jeden 755-Ordner, dessen Namen er kennt) → Bind-Mount statt Durchgang.

## Gotchas

Betrieb:
- `app/` ist ein Namespace-Package; Backend mit cwd `backend/` oder `PYTHONPATH=backend` starten.
- FastAPI :5000 und MCP :9000 sind **intern**, nicht in docker-compose gemappt (außen nur nginx).
- `config/` ist read-only gemountet; editierbare Settings in `/workspace/config/settings.json`.
  Projekt-Terminals stehen NUR im Volume (`/workspace/config/projekte.yaml`) — per `docker exec -u app` schreiben.
- supervisord `user=app` wechselt nur die UID, **nicht** HOME — api, mcp und mcp-tunnel brauchen
  `environment=HOME="/home/app"`, sonst PermissionError auf /root/.ssh.
- `TZ=Europe/Berlin` steht in docker-compose (Zeitpläne!).
- **TLS:** eigenes Zertifikat nach `ssl/{fullchain.pem,privkey.pem}`; `scripts/make_cert.sh <domain> <ip…>`
  baut eine lokale CA (Server-Zert 825 Tage → neu ausstellen + `docker compose restart`).
- Frontend nutzt relative `fetch('/api/...')` — Dev (Vite-Proxy) wie Prod (nginx).

Terminal und tmux (`app/projekte.py`, `ssh_bridge.py`, `frontend/src/term*.js`):
- **tmux 3.4 nimmt das `=`-Präfix nur bei has-/kill-session an**; bei send-keys/set-option/capture-pane/attach
  der nackte Name. tmux-kill NUR bei ⏻/kill, nie wenn der SSH-Prozess von selbst endet (Strg-b d = Detach).
- **Jede Größenänderung ist ein Neuzeichnen von Claude Code** (Cursor hoch + drüberschreiben, kein Löschen —
  was im Verlauf liegt, bleibt als Kopie). Darum: kein Resize bei gleicher Größe (`sess.cols/rows`), die
  Handy-Tastatur ändert die Größe nicht (`termTastatur.js`), Neuzeichnen nach Reattach per
  `refresh-client` statt Größen-Wackler. **refresh-client schickt die Terminal-Modi NICHT** → die Brücke spielt
  sie vor (`modi_folge`). Kein Replay für Projekt-Sessions (tmux zeichnet selbst).
- **Verstecktes Panel:** ein xterm in `display:none` darf nicht fitten/keine Größe melden (`istSichtbar()` aus
  termVerbindung.js; FitAddon liest sonst 100 px → 7 Spalten). Server verwirft resize < 20×3.
- **Schrift:** mitgelieferte Webschriften (`public/fonts/`); nach `schriftenLaden()` fontFamily NEU setzen.
  `@xterm/addon-unicode11` nötig, sonst zählt xterm Symbole anders breit als Claude Code. Am Handy
  mindestens 50 Spalten (`MIN_SPALTEN`), sonst kürzt Claude Code die Reiter von Rückfragen.
- **Eine SSH-Session hängt an genau einem Client** (Close-Code 4000) — Terminal-Tabs gehören allen Fenstern
  gemeinsam (`TerminalVorrat`), nie je Panel.
- Kopieren: `bufferToText` und das Langdruck-Menü zählen Zeilen gleich (`logischeZeilen`); Zitat-Striche ▎ und
  Kasten-Rahmen │ entfernt `termKopie.rahmenWeg` (gemessen an Claude Code 2.1.353).

Oberfläche:
- **Banner** (Rückfragen/Freigaben/Erinnerungen, `bannerKlappe.js`): eingeklappt mit `hidden`, nie aushängen —
  das Rückfragen-Banner hält Antwort-Entwürfe in ungesteuerten Inputs. Erinnerungen eingeklappt = nur
  Abzeichen „⏰ n“ in der TopBar.
- **Ausgeblendete Fenster bleiben gemountet** (`hidden`), sonst reißen SSH-Sessions und Chat-Zustand ab.
- `standardLayout(ids)` rechnet über ALLE Panels — nie feste Plätze (`test_layout.mjs` prüft 0–8 externe).
- **Ein iframe stellt im Elterndokument keine Pointer-Events zu** — Nach-vorn-Holen externer Fenster über
  `window.blur` + `document.activeElement`.
- **Handy-Terminal = ein Wähler** (`ProjektWaehler.jsx`), die Tab-Reihe ist dort `max-md:hidden`. Tastenleiste:
  Hauptzeile passt genau auf 390 px — neue Knöpfe in die „⋯“-Zeile, nicht nach vorn.
- ⏻/⧉ als SVG (fehlen in Android-Schriften).
- nginx: Location-Regex mit `{}`-Quantifiern muss gequotet sein.

Dateien und entfernte Maschinen:
- `files.decode_text` liest utf-8/utf-16/cp1252; `encoding` geht beim Speichern zurück (Datei bleibt in ihrer
  Kodierung — Windows-PCs). Gilt für Workspace UND SFTP.
- `docker exec` liefert Exit 127 auch, wenn IM Container ein Befehl fehlt — „Werkzeug fehlt“ nur bei
  `<werkzeug>: command not found`. BusyBox-ls kennt kein `--time-style`.
- Test-Fakes für Ströme müssen sich wie Ströme verhalten (Daten einmal, dann `b""`), sonst Endlosschleife.
- Remote-Suche: GNU-find wird in der System-Probe erkannt, Inhaltssuche mit `grep --null`. Der Test-Agent
  `lokal` (restrict-Key, kein Exec) kann nicht remote suchen.
- Claude Code eines Gastes liegt in DESSEN Home (die Installation des Admins ist für ihn unerreichbar).

Claude Code (gemessen, mit Version):
- Permission-Prompt-Tool muss GENAU einen Textblock liefern (`freigabe` ohne structuredContent); MCP-Tools werden
  nach 300 s Stille abgebrochen → `CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT` (2.1.337).
- `--strict-mcp-config` blendet die claude.ai-Connectoren aus; für konto1 KEIN `CLAUDE_CONFIG_DIR` setzen
  (2.1.353, Lagebild).
- Esc löst KEINEN Stop-Hook aus (2.1.332, Zustellung in die Sitzung).
- Projekt-Status liest den BILDSCHIRM (`app/projektstatus.py`: „─“-Linien, Eingabekasten, „esc to interrupt“),
  gemessen an 2.1.358 — ändert Claude Code sein Bild, `tests/daten_status/` neu aufnehmen.
