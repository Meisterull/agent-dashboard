# CLAUDE.md

Arbeitsanleitung für Claude Code in diesem Repo. Kurz und aktuell halten.
Ausführliche Doku: `README.md`. Ursprünglicher Plan + Statushistorie: `PROJECT.md`.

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

## Verzeichnisstruktur

```
backend/
  main.py                  FastAPI-App (alle /api-Endpunkte + /ws/ssh)
  mcp_server.py            MCP-Server (Tools fürs Orchestrator-LLM), Streamable-HTTP :9000;
                           jedes Tool wird über `werkzeug` als async registriert und
                           läuft im Thread (#34) — das SDK führt sync-Tools sonst im
                           Event-Loop aus, und ALLE Kanäle teilen sich einen
  orchestrator.py          CLI-Variante des Orchestrators
  app/
    orchestrator_core.py   gemeinsamer Kern: MCP-Anbindung + run_turn (provider-neutral)
    llm.py                 Provider-Schicht: ollama (Standardlib-HTTP) + anthropic (SDK lazy)
    mailbox.py             atomare Mailbox v2: Envelopes (task/message/question/
                           answer/response), post/read_inbox/claim_tasks+
                           claim_task(nur task)/write_response(rettet sender als
                           `to`, legt Ergebnis als response in die Inbox des
                           Auftraggebers, räumt inbox UND .processing; error →
                           inbox/.failed/ + instruction in der Response, #15)/
                           mark_read(→ inbox/.archive)/normalize_envelope;
                           Rückfragen-Parken (#17): link_question (ask heftet
                           Frage an laufende Tasks), park_wenn_offene_fragen
                           (done mit offener Frage → needs_confirm in
                           .processing), resolve_question (answer → Nachtrag +
                           zurück in die Inbox), merged_instruction (Prompt
                           inkl. Antworten/Zwischenstand für den Folgelauf);
                           beantworte_frage = die EINE Antwort-Primitive
                           (Dashboard + MCP-`answer`: zustellen, Frage
                           archivieren, geparkte Tasks anstoßen; `answered_by`
                           vermerkt den Menschen, der für einen Agenten
                           antwortet, #22); schliesse_frage/verwerfe_frage =
                           der Ausgang OHNE Antwort (#23, s.u.);
                           requeue_stale/aufraeumen/pflege (Wartung, s.u.)
    files.py               pfad-sichere Datei-Ops (Dateibaum, Editor, Up-/Download)
    remote_files.py        SFTP-Datei-Ops auf den Agenten-PCs (/api/remote/…)
    upload.py              gestreamter Datei-Upload (#48): je Datei eine Anfrage, Rumpf =
                           Bytes (`?name=` bzw. `?datei=` bei /api/remote), stückweise
                           in den Workspace oder per SFTP ins Ziel; Grenze
                           `UPLOAD_MAX_MB` (5120, 0 = keine) — dieselbe Variable setzt
                           entrypoint.sh in die nginx-Vorlage (nur die zwei
                           Upload-Routen, ohne Zwischenpuffer); Abbruch räumt das
                           Bruchstück weg; multipart `files` geht weiter
    zipstrom.py            Ordner als ZIP herunterladen (⤓ an der Ordner-Zeile):
                           gestreamt beim Packen, Workspace (os.walk, GESPERRT an
                           der Wurzel) und SFTP (readdir); Symlinks nie verfolgt;
                           Unlesbares → _DOWNLOAD_FEHLER.txt im Archiv; Routen
                           …/download-ordner, eigene nginx-Location ohne Puffer
    austausch.py           Austausch-Ordner je Maschine (21.09.2026): kopiert per
                           SFTP von Maschine A nach <ordner>/von-<A>/ auf B —
                           am Modell vorbei, also auch Binäres/Großes. Schalter
                           in settings.json `austausch` (/api/austausch, 📥 im
                           Datei-Panel), MCP-Tool send_file, 📤 an der Dateizeile
    container.py           Container-Fenster (Issue #49): Docker/Proxmox je Rechner NUR
                           lesend über die SSH-Verbindung (docker ps/logs/exec ls|head|cat,
                           pct list/exec, qm list = VMs nur Ansicht); Schalter in
                           settings.json `container` (Verbindungen-Dialog); sudo -n-Rückfall
                           bei „permission denied"; Shell = sid "c:docker:<name>" /
                           "c:lxc:<vmid>" in ssh_bridge (docker exec -it / pct enter)
    chat_store.py          SQLite-Persistenz der Chat-Sessions (/workspace/chat.db)
    events.py              Mailbox-Wächter (F4/F10): watchfiles (mtime-Fallback) →
                           SSE-Broadcaster für GET /api/events + Push-Auslöser
                           (Schnappschuss-Diff: NEUE Mensch-Rückfragen,
                           Orchestrator-Responses und Nachrichten an den
                           Menschen (#33), Bestand nie)
    push.py                Web-Push (F10): VAPID-Keys (vapid.json, auto-erzeugt) +
                           Subscriptions (push_subscriptions.json) in DATA_CONFIG_DIR,
                           Versand via pywebpush (lazy — fehlt es, wird still
                           übersprungen); sw.js in frontend/public zeigt die Meldung
    ssh_connect.py         zentraler SSH-Connect mit Host-Key-Pinning (TOFU,
                           /workspace/config/known_hosts) — von bridge/SFTP/tunnel genutzt
    config.py              Settings (settings.json) + Verbindungen (agents.yaml)
    integrations.py        config-getriebene HTTP-Tools (integrations.yaml), generisch;
                           Timeout Default 60 s (INTEGRATION_TIMEOUT, je Integration
                           `timeout:`) — lange Vorgänge asynchron anstoßen, nicht
                           das Timeout hochdrehen (#34)
    rollen.py              Rollen für Task-Läufe (St.1): config/rollen/<name>.md
                           (Frontmatter beschreibung/permission_mode/allowed_tools
                           + Prompt), SERVERSEITIG beim send_task(rolle=…) in den
                           Envelope eingefroren (rolle/rollen_prompt/…); der
                           Watcher rechnet die SCHNITTMENGE mit seinen
                           Agenten-Rechten (wirksame_rechte — Rolle kann nur
                           einschränken, nie erweitern) und hängt den Prompt per
                           --append-system-prompt an. UI: Agenten-Panel → Rollen
    verbrauch.py           Verbrauchszähler (St.3): usage/total_cost_usd aus dem
                           result-Event (Watcher → complete_task(verbrauch)/
                           Outbox-Response), Aggregation ON-READ aus der Outbox
                           (keine eigene Persistenz — Datei-Watcher schreibt
                           remote am Server vorbei), hängt an
                           /api/agents/{name}/tasks; Schwelle
                           verbrauch_schwelle_5h (Settings) färbt Panel rot +
                           Planer pausiert GEPLANTE Tasks (▶/Chat laufen weiter)
    zeitplaene.py          Geplante Tasks (St.2): Planer-Loop im API-Prozess
                           postet fällige Pläne (config/zeitplaene.yaml, Dialog
                           im Agenten-Panel ⏰) als normale Tasks (sender=
                           orchestrator → Ergebnis+Push an den Menschen);
                           verpasst = verfallen (PLANER_KULANZ 600 s),
                           nachholen: true = höchstens EIN Nachzügler. Dazu
                           nicht_vor am Task-Envelope: claim_tasks überspringt,
                           claim_task wirft ZuFrueh, Datei-Watcher lässt liegen.
                           TZ=Europe/Berlin steht in docker-compose (UTC-Falle!)
    mcp_scope.py           Kanal-Identität + Tool-Allowlists je Agent (Issue #13):
                           Port-Vergabe (frei :9000, gebunden ab :9100), Port-Map
                           mcp_ports.json, resolve_ident; reine Stdlib, Tests in
                           backend/tests/test_mcp_scope.py
    ssh_bridge.py          WebSocket ↔ asyncssh (Terminal); Sessions überleben
                           das Fenster-Schließen (stabile sids "main", "2", … —
                           mehrere Terminals pro Verbindung möglich;
                           SSH_GRACE_SECONDS Default 24 h, 0 = ∞;
                           GET /api/ssh/sessions fürs UI-Badge/Auto-Reopen)
    projekte.py            Projekt-Terminals (11.10.2026): {verbindung: [{name,
                           pfad, befehl}]} in /workspace/config/projekte.yaml
                           (PUT /api/projekte/<verbindung>, Dialog „+" → Projekte);
                           sid "p:<name>" → ssh_bridge startet die tmux-Zeile
                           (posix_startkommando) statt der Shell; s. Gotchas
    mcp_tunnel.py          Reverse-SSH-Tunnel: MCP-Server auf die Agenten-PCs
                           (supervisord `mcp-tunnel`, Gate MCP_TUNNEL_ENABLED)
    benutzer.py            Gast-Benutzer (25.12.2026): Name+Passwort (scrypt), Freigaben je Projekt,
                           Gast-Token, Allowlist der Middleware, Pfadprüfung (s. Abschnitt „Gäste")
    lagebild.py            Lagebild (20.12.2026): Einstellungen, Lauf auf der Maschine anstoßen,
                           Stand per SFTP lesen, Planer (s. Abschnitt „Lagebild")
    auto_watcher.py        Automatikmodus (Issue #12): hält pro Agent einen
                           Remote-Watcher per SSH (Muster mcp_tunnel, aber im
                           API-Prozess); gewünschter Zustand in settings.json
                           (automatik/automatik_notaus), /api/automatik*
  requirements.txt
frontend/                  React 18 + Vite 6 + Tailwind v4 (komplettes Dashboard)
  src/App.jsx              Layout; src/api.js fetch-Helfer; src/components/*.jsx
  src/sprache.js           Oberfläche zweisprachig (de/en), ohne i18n-Paket:
                           t("Deutscher Text") — Deutsch IST der Schlüssel,
                           Englisch aus sprache/woerter_*.js (fehlender Eintrag
                           → Deutsch). Platzhalter {0},{1} via t(text, werte…).
                           Sprache = Setting `language` (global) + localStorage-
                           Spiegel `ui.sprache` (synchron beim ersten Render);
                           Umschalten in den Settings lädt die Seite neu.
                           NEUE UI-STRINGS immer in t() + Wörterbuch-Eintrag.
  src/termVerbindung.js    Terminal-Verbindungshygiene (10.09.2026): Sichtbarkeits-
                           Wächter (kein fit/resize bei display:none — das FitAddon
                           liest „100%" als 100 px → 7 Spalten an die Shell),
                           Herzschlag (Ping → binäres Pong; kein Pong → Socket
                           verwerfen + sofort neu, statt auf ein close zu warten,
                           das bei totem Netz minutenlang ausbleibt), Warteschlange
                           für Eingaben während der Trennung
  src/termScroll.js        Wischen + Größenwechsel im Terminal (#35): xterm
                           verliert bei einer Wischgeste das Berührungsziel
                           (DOM-Renderer ersetzt die Zeilen) — Zeiger festhalten
                           statt nativ scrollen; fittenOhneSprung hält die
                           Stelle im Verlauf beim Tastatur-Wechsel; Schwung
                           (15.12.2026): schneller Wisch rollt nach dem Loslassen
                           weiter (v0·e^(−t/400 ms)), Aufsetzen fängt ihn — nötig,
                           seit die tmux-Rad-Drossel den Finger 1:1 laufen lässt; Wisch-Tempo je
                           Gerät (`term.wischTempo`, 1–4×, Standard 2×, Einstellungen → Terminal)
                           vervielfacht Fingerweg UND Schwung
  src/termEingabe.js       Bildschirmtastatur im Terminal (10.10.2026): xterm schickt
                           nach einem angenommenen Wortvorschlag die GANZE Zeile noch
                           einmal (`neu.replace(alt, "")` im CompositionHelper) — auf
                           Touch-Geräten fangen wir keyCode-229-/input-/composition-
                           Ereignisse an der Terminal-Wurzel ab und schicken den echten
                           Unterschied (Rücktasten + neuer Schluss). Was am Textfeld
                           vorbei ans Terminal geht (Tastenleiste), ruft `leeren()`
scripts/agent_watcher.py   Remote-Watcher, nur Standardlib. Transporte: --root
                           (Datei-Mailbox) ODER --mcp-url (über den gebundenen
                           MCP-Kanal, kein Mount); auf stdin: "stop"/EOF = sanft
                           beenden, "kill" = laufenden claude-Lauf sofort
                           abschießen (--mcp-hint: Identitäts-Kontext
                           voranstellen); Instanz-Lock je Agent (rc=2 bei
                           Doppelstart, rc=1 bei Preflight/Fehlerserie);
                           claude läuft mit stream-json (#18): Tool-Calls/Text
                           als Live-Fortschritt ins Panel, Timeout killt die
                           ganze Prozessgruppe, stdin=DEVNULL (#16); fertige
                           Ergebnisse werden mit eigener Retry-Schleife
                           abgeliefert — auch nach "stop" (30 min Arbeit dürfen
                           nicht an einem Tunnel-Reconnect verloren gehen)
scripts/setup_agent_pc.sh  auf dem Agenten-PC: Dashboard-MCP in Claude-Code
                           registrieren (http://127.0.0.1:<mcp_port>/mcp) und
                           die Skills aus skills/ nach ~/.claude/skills/ legen
scripts/gast_einrichten.sh Gast auf der Maschine einrichten (sudo, idempotent): Linux-Benutzer,
                           ACL auf den Projektordner, Bind-Mount nach /home/<gast>/<ordner>
scripts/lagebild.py        Lagebild-Lauf auf der Maschine (nur Standardlib): Seiten je Projekt/Vorhaben
                           in ~/lagebild/, Docs-Abgleich mit claude.ai (Abholen vor Schreiben)
scripts/inbox_wache.py     Inbox-Wache für interaktive Sitzungen (#79), nur Standardlib:
                           fragt das Postfach über den MCP-Kanal ab und endet, sobald
                           NEUE Post da ist — der Assistent legt sie auf die Maschine
skills/<name>/SKILL.md     Claude-Code-Skills FÜR DIE AGENTEN (im Image unter
                           /app/skills, der Assistent verteilt sie):
                           dateiaustausch = send_file + Austausch-Ordner aus
                           Agenten- und Menschensicht; inbox-wache = Post
                           abarbeiten. Ändert sich das Verhalten (app/austausch.py,
                           MCP-Tool-Signaturen), den Skill mitziehen.
agents/<name>.md           Subagenten-Bibliothek (#78), im Image unter /app/agents
Dockerfile · docker-compose.yml · entrypoint.sh · supervisord.conf · nginx/
```

## Befehle

```bash
# Frontend
cd frontend && npm install && npm run dev      # http://localhost:5173 (proxyt /api,/ws)
cd frontend && npm run build                   # erzeugt dist/ (nginx liefert es aus)
cd frontend && node tests/test_layout.mjs      # Fensteranordnung, rein rechnerisch (kein Browser)
cd frontend && node tests/test_terminalfenster.mjs  # Terminal-Fenster verdoppeln: Tab-Zuordnung, Nebeneinander
cd frontend && node tests/test_woerter.mjs     # Wörterbuch-Konsistenz (Duplikate, Platzhalter)
cd frontend && node tests/test_verbindung.mjs  # Terminal: Herzschlag, Eingabe-Warteschlange, Zwergen-Maße
cd frontend && node tests/test_eingabe.mjs     # Terminal: Textvergleich für Wortvorschläge der Bildschirmtastatur
cd frontend && node tests/test_kopie.mjs       # Terminal: kopierte Auswahl aufräumen (Leerzeichen, umbrochene Links/Befehle)
cd frontend && node tests/test_fassung.mjs     # Hinweis „Neue Fassung — neu laden" nach einem Deploy
cd frontend && node tests/test_schrift.mjs     # Terminal-Schrift: Mindestspalten am Handy (rein rechnerisch)
cd frontend && node tests/test_tastatur.mjs    # Tastatur ohne Größenänderung: Versatz-Rechnung
cd frontend && node tests/test_absatz.mjs      # Langer Druck: Zeile/Absatz unter dem Finger
cd frontend && node tests/test_fenstersichtbar.mjs  # Fenster ein-/ausblenden (#50): Sichtbarkeit, Ersatz-Tab, letztes bleibt
cd frontend && node tests/test_maus.mjs            # Terminal-Maus (#68): Abfänger gegen ein nachgebautes xterm
cd frontend && node tests/test_rollentext.mjs      # Rollen-Dialog (#72): effort-Zeile im Frontmatter lesen/setzen
cd frontend && node tests/test_kennung.mjs         # „Was läuft" (#75): Kennung Modell · Stufe, soll/ist
cd frontend && node tests/test_bughunt.mjs         # Bug-Hunt Runde 2: Strg+ß, Sprachabgleich im Privatmodus, fittenOhneSprung
cd frontend && node tests/test_schwung.mjs         # Terminal: Schwung nach dem Wischen (Messen, Auslaufen, bildratenunabhängig)
cd frontend && node tests/test_menuelage.mjs       # Projektliste (📁) bleibt am Handy im Bild, nach oben bei wenig Platz
cd frontend && node tests/test_link.mjs            # Links im Terminal finden, auch über von Claude Code umbrochene Zeilen
# Im echten Browser (Prüfstand ohne Backend/Login, ?panel=… wählt den Teil) —
# Aufruf steht im Kopf der Testdatei; Handy-Format + Touch-Emulation:
#   tests/test_workspace_browser.cjs  Fensteranordnung (#24)
#   tests/test_terminalfenster_browser.cjs  Terminal verdoppeln (◫/⇄/✕, ?panel=terminalfenster; &viele = 19 Projekte
#                                     und Tab-Leiste am Handy: eine Zeile, Knöpfe nur am aktiven Tab, Konto im Tab)
#   tests/test_agents_browser.cjs     Agenten-Panel: Nachrichten (#33)
#   tests/test_terminal_browser.cjs   Terminal wischen/Größenwechsel (#35), Wortvorschläge
#   tests/test_keybar_browser.cjs     Tastenleiste bleibt wischbar
#   tests/test_dateien_browser.cjs    Datei-Panel: Austausch-Ordner (📥/📤)
#   tests/test_schrift_browser.cjs    Terminal-Schrift geladen, Unicode 11, ≥ 50 Spalten (?panel=schrift)
#   tests/test_tastatur_browser.cjs   Tastatur auf/zu: Zeilen bleiben, Cursor sichtbar (?panel=tastatur, ?roh = Gegenprobe)
#   tests/test_langdruck_browser.cjs  Langer Druck → Zeile/Absatz, Tipp/Wisch lösen nicht aus (?panel=langdruck)
#   tests/test_link_browser.cjs       Links im Terminal: Tipp → Menü (öffnen/kopieren), PC-Klick; echtes Terminal.jsx (?panel=link, &maus)
#   tests/test_lagebild_browser.cjs   Lagebild-Dialog: Stand, unterwegs abhaken, Vorschläge, Freischalten, Vorhaben, Lauf (?panel=lagebild)
#   tests/test_gast_browser.cjs       Gast-Ansicht + Benutzer-Verwaltung (?panel=gast, ?panel=benutzer)
#   tests/test_fenster_browser.cjs    Fenster ein-/ausblenden (#50): Platz frei, kein Remount, Neuladen, Ansicht (?panel=fenster)
#   tests/test_container_browser.cjs  Container-Fenster (#49): Karten, Knöpfe je Zustand, Shell-Ereignis, Logs, Dateien (?panel=container)
#   tests/test_maus_browser.cjs       Maus für App/Markieren (#68) gegen echtes xterm, Hinweis-Stufen, Finger (?panel=maus)
#   tests/test_erinnerungen_browser.cjs  Erinnerungen an den Menschen (#70): Banner, Liste, Verschieben (?panel=erinnerungen; &viele = am Handy eingeklappt/gedeckelt)
#   tests/test_banner_browser.cjs        Rückfragen/Freigaben/Erinnerungen: am Handy eingeklappt, gedeckelt, Entwurf bleibt (?panel=banner)
#   tests/test_einstellungen_browser.cjs Agent bearbeiten (#73/#74/#75/#78): Felder, Herkunft, Verlauf (?panel=agenten)
#   tests/test_gesundheit_browser.cjs    Gesundheits-Übersicht (#77): Ampeln, eine Abfrage, Update-Knopf (?panel=agenten)
#   tests/test_einrichtung_browser.cjs   Einrichtungs-Assistent (#79): sechs Schritte, Token-Weg, geänderter Host-Key (?panel=einrichtung)
#   tests/test_chat_browser.cjs          Chat (#80 A): Modell + Reasoning je Unterhaltung, Angabe an jeder Antwort (?panel=chat)
#   tests/test_leitstand_browser.cjs     Leitstand im Chat (#80 B): Wer antwortet, Freigabe, Zustellung (?panel=chat&leitstand=1)
#   tests/test_ordner_browser.cjs        Ordner hochladen (#84): Drop mit Ordnern, Konflikt-Rückfrage, Chat, Eingang, iOS (?panel=ordner)
#   tests/test_wachhalten_browser.cjs    Bildschirm wachhalten: Standard je Gerät, Sichtbarkeit, Ablehnung (?panel=wachhalten)
#   (test_gesundheit_browser.cjs prüft auch die Claude-Sitzungen + „Frische Sitzung“ (#82),
#    test_einstellungen_browser.cjs den Abschnitt „Handbetrieb“ (#81))

# Backend (braucht: pip install -r backend/requirements.txt + ANTHROPIC_API_KEY)
cd backend && python -m mcp_server             # Tools, :9000
cd backend && uvicorn main:app --host 127.0.0.1 --port 5000
cd backend && python orchestrator.py           # CLI-Chat statt Web

# Vertical Slice ohne LLM (nur Standardlib, läuft überall)
python scripts/agent_watcher.py --agent frontend --root /tmp/mb/mailboxes --dry-run --once

# Tests: alles Standardlib, läuft auf dem Host wie im Container
cd backend && python -m tests.run_alle             # alle Module (je eigener Prozess)
cd backend && python -m tests.test_mcp_tools       # einzelnes Modul
cd backend && python -m tests.test_projekte        # Projekt-Terminals: YAML, tmux-Zeile, Brücke
cd backend && python -m tests.test_container       # Container-Fenster: Parser, Prüfungen, sudo-Rückfall, Shell-sid
cd backend && python -m tests.test_issues_52_65    # Issues #52–#65 (Freigaben, Geheimnisse, Vorgänge, Kosten …)
cd backend && python -m tests.test_issue_67        # Zustellung in die Terminal-Sitzung (echte Bildschirm-Aufnahmen)
cd backend && python -m tests.test_issue_67_tmux   # dasselbe im Prüfstand: echtes tmux + nachgebautes Claude Code
cd backend && python -m tests.test_issues_69_76    # Issues #69–#76 (Pflege, Tagesbilanz, Erinnerungen an den Menschen, Effort, Kostendeckel)
cd backend && python -m tests.test_issues_73_80    # Issues #73–#80 (Einstellungen, Profil, Subagenten, Gesundheit, Verbrauchsmeldung, Assistent, Chat-Wahl)
cd backend && python -m tests.test_leitstand       # Leitstand (#80 B): Kanal, Tunnel, Befehlszeile, Brücke, Post-Zustellung
cd backend && python -m tests.test_issue_84        # Ordner hochladen: Pfadprüfung, Unterordner, behalten, Remote/Windows, Zustellen
cd backend && python -m tests.test_zipstrom        # Ordner als ZIP: Inhalt, Strom, Symlinks, gesperrt, Fehlerliste (Workspace + SFTP)
cd backend && python -m tests.test_bughunt_runde2  # Bug-Hunt 22.10., Runde 2: M2–M29, N1–N11 (je Test der Name aus dem Bericht)
cd backend && python -m tests.test_bughunt_2026_12_14  # Bug-Hunt 14.12. (Backend+Scripts seit 268e28e): je Fund ein Test
cd backend && python -m tests.test_lagebild        # Lagebild: Skript gegen nachgebautes claude (Sperre, Konto, Abholen vor Schreiben) + Dashboard-Seite
cd backend && python -m tests.test_gaeste          # Gäste: Token, Allowlist, sids, Pfade (echte Platte); im Container ALLE Routen + Middleware
cd backend && python -m tests.test_f14_konten     # F14 Claude-Konten: Liste, Startzeilen (echtes tmux), Watcher, Leitstand, Verbrauch, Assistent

# Ganzer Stack
docker compose up --build                      # nginx+api+mcp(+tunnel) via supervisord
```

## Architektur-Kernpunkte

- **Tools laufen über MCP, nicht hartcodiert.** `orchestrator_core.run_turn` öffnet pro
  Runde eine MCP-Session (`mcp_session()`), übersetzt die Tools ins Anthropic-Format
  und führt Tool-Calls über `session.call_tool` aus. CLI und FastAPI teilen diesen Kern.
- **Mailbox ist die riskanteste Primitive** → `app/mailbox.py` schreibt atomar
  (`tmp` + `fsync` + `os.replace`) und beansprucht Tasks exklusiv über `.processing/`.
  Nie naiv `open(...).write()` für Mailbox-JSON. Dazu drei Regeln aus dem
  Review vom 16.08.2026:
  - **Read-Modify-Write nur unter `self._lock()`** (flock auf `<agent>/.lock`).
    Atomares Schreiben verhindert halbe Dateien, nicht verlorene Updates —
    API-Prozess und MCP-Server sind getrennte Prozesse und fassen dieselben
    Envelopes an. Der Lock ist pro Thread re-entrant, aber NIEMALS über zwei
    Mailboxen verschachteln (Deadlock-Gefahr).
  - **`claim_task` ist exklusiv, nicht idempotent**: ein schon beanspruchter
    Task wirft `AlreadyClaimed` (der zweite Watcher überspringt ihn); nur
    `erneut=True` liefert ihn dem eigenen Bearbeiter noch einmal aus.
    `complete_task` ist dagegen absichtlich wiederholbar (`already: true`) —
    der Watcher liefert bei Verbindungsabriss erneut ab.
  - **Wartung läuft im API-Prozess** (`mailbox.pflege`, alle
    `MAILBOX_PFLEGE_INTERVALL` s): Tasks, die länger als
    `MAILBOX_STALE_ALTER` (Default 3 h) in `.processing` liegen, gelten als
    verwaist und gehen zurück in die Inbox; `MAILBOX_ARCHIV_TAGE` rotiert
    Archiv/Fehlschläge/Outbox. Der Wert MUSS über dem `CLAUDE_TIMEOUT` des
    Watchers (1800 s) bleiben, sonst wird ein laufender Task doppelt gestartet.
    `MAILBOX_INBOX_TAGE` (Default 14, 0 = aus) nimmt zusätzlich alte
    `response`/`answer` aus der **Inbox** ins Archiv (Issue #21) — sonst wächst
    sie bei jedem, der nie `mark_read` ruft, unbegrenzt. Tasks und Fragen sind
    dabei tabu (Arbeitsvorrat, kein Protokoll); von Hand räumt der Knopf
    „✓ alles gelesen" im Agenten-Panel (`POST /api/agents/{name}/inbox/read-all`
    → `Mailbox.alle_gelesen`, lässt offene Tasks und Rückfragen liegen).
- **Multi-Provider (`app/llm.py`):** `ORCH_PROVIDER=anthropic|ollama`. Neutrale
  History (`user`/`assistant`+`tool_calls`/`tool`), erst beim Aufruf ins Provider-
  Format übersetzt. Ollama über Standardlib-HTTP (kein pip), Anthropic lazy via SDK
  (`claude-opus-4-8`, adaptives Thinking, `effort: high`, Prompt-Caching auf
  System+Tools). Agentic-Loop gegen Ollama real getestet. **Beim Erweitern
  provider-neutral bleiben** — nichts Anthropic-Spezifisches in
  orchestrator_core/main. Zwei History-Regeln:
  Assistant-Nachrichten führen auf dem Anthropic-Pfad die rohen Content-Blöcke
  in `_anthropic` mit und geben sie unverändert zurück — **Thinking-Blöcke
  tragen eine Signatur**, ein Neubau aus Text+tool_calls verliert sie und die
  API weist die Fortsetzung ab. Und jeder `tool_call` braucht ein `tool_result`:
  bricht ein Turn ab, trägt `llm.repariere_history` die fehlenden nach, statt
  die Runde (und das Wissen um bereits ausgeführte Tools) wegzuwerfen.
- **MCP-Rollen:** (1) Werkzeugkasten des Orchestrators. (2) Transport zu Agenten =
  Reverse-SSH-Tunnel (`app/mcp_tunnel.py`): pro SSH-Agent aus agents.yaml lauscht auf
  dem Agenten-PC 127.0.0.1:<mcp_port> (Default 9000) auf den Container-MCP. Claude-Code
  dort einmalig via `scripts/setup_agent_pc.sh` registrieren — dann können Agenten
  selbst inbox/ask/answer/send_message nutzen. Alle MCP-Ports bleiben
  unveröffentlicht (nur Loopback + Key-Auth-Tunnel). Einträge ohne existierende
  key_file werden übersprungen; agents.yaml wird alle 60 s neu eingelesen.
  Aufgaben-Transport an die Watcher bleibt die Datei-Mailbox.
  `list_agents` liefert Mailbox-Ordner **plus** konfigurierte Agenten — und genau
  diese Menge akzeptieren `send_task`/`send_message`/`ask` als Empfänger. Ein
  Tippfehler legt damit keine Geister-Mailbox mehr an (die sich sonst über
  `list_agents` selbst bestätigt hätte).
- **Kanal-Identität + Tool-Scoping (Issue #13, `app/mcp_scope.py`):** Pro SSH-Agent
  lauscht im Container ein EIGENER, an den Agentennamen gebundener MCP-Port (auto ab
  :9100, explizit `mcp_local_port`); der Tunnel forwardet dorthin statt auf :9000.
  Auf gebundenen Kanälen leitet der Server agent/sender aus der Bindung ab und lehnt
  fremde Werte ab; `tools:` am Agenten (agents.yaml) blendet nicht erlaubte Tools
  komplett aus. Server schreibt die aktive Port-Map nach mcp_ports.json, der Tunnel
  liest sie. **Kein Fallback auf :9000**: fehlt der gebundene Kanal, bleibt der
  Tunnel für den Agenten ausgesetzt (Logzeile) — auf dem freien Kanal wären
  agent/sender frei wählbar. Auto-Ports sind stabil (bestehende Zuordnungen
  aus mcp_ports.json werden wiederverwendet), sonst rutschte beim Einfügen
  eines Agenten die Bindung eines anderen weiter und ein Tunnel zeigte
  kurzzeitig auf eine FREMDE Identität. Der freie Kanal :9000
  (Orchestrator) verhält sich unverändert. Tool-Registrierung läuft über
  `register_tools(mcp, identity, allowed)` in mcp_server.py — beim Tool-Ergänzen dort
  registrieren UND den Namen in mcp_scope.KNOWN_TOOLS aufnehmen. Seit Issue #73
  braucht es nach Änderungen an tools/mcp_local_port KEINEN Neustart mehr: gebundene
  Kanäle sind `KanalMCP` (alle Tools registriert, gefiltert wird bei jedem
  Auflisten/Aufruf gegen `tools_erlaubt` — die aktuelle Allowlist, 10 s gemerkt), und
  `_serve` gleicht die Kanäle alle `MCP_ABGLEICH_S` (20 s) mit der Konfiguration ab
  (neuer Agent → Kanal auf, entfernter → zu, anderer Port → umgezogen; Port-Map wird
  mitgeschrieben). Signale behandelt der Prozess selbst, nicht uvicorn je Kanal.
- **Automatikmodus (Issue #12, `app/auto_watcher.py` + Toggle im Agenten-Panel):**
  Pro Agent schaltbar; der Manager (API-Prozess, Start via FastAPI-startup) hält per
  SSH einen `agent_watcher.py --mcp-url http://127.0.0.1:<mcp_port>/mcp` auf dem
  Agenten-PC — Script wird bei jedem Start per SFTP nach ~/.agent-dashboard/
  gelegt (immer aktuell, kein Install-Schritt), MCP läuft über den gebundenen
  Kanal (#13). GEWÜNSCHT lebt in settings.json (`automatik`, `automatik_notaus`),
  IST = echter Prozess (stirbt er → "fehler" + Reconnect, nie falsches "an").
  Aus = sanft ("stop" auf stdin, laufender claude-Lauf darf fertig werden, Deckel
  AUTO_STOP_GRACE 1860 s, läuft im Hintergrund — der HTTP-Request wartet NICHT
  darauf); Not-Aus = hart: **"kill" auf stdin** beendet die claude-Prozessgruppe
  (POSIX killpg, Windows `taskkill /F /T`), erst danach wird die Verbindung
  geschlossen. Verbindung-schließen allein reicht NICHT — ohne PTY schickt sshd
  kein SIGHUP, der Lauf liefe verwaist weiter und änderte Dateien, während der
  Task schon als Fehler gemeldet wäre. Ein Instanz-Lock
  (`~/.agent-dashboard/<agent>.lock`) verhindert zwei Watcher für denselben
  Agenten; ein Watcher, der wegen Preflight/Fehlerserie mit rc=1 endet, wird
  NICHT automatisch neu gestartet (Status "gesperrt", erst der Toggle löst ihn). Optional je Agent in agents.yaml: `workdir`,
  `python` (Default python3), `claude_bin` (Pfad/Name des Claude-Binaries).
  Robustheit (Issue #14): Preflight VOR dem ersten Claim (workdir + Binary via
  `finde_claude` — sucht nach `which` auch ~/.local/bin & Co., weil die
  nicht-interaktive SSH-Shell den Login-PATH nicht hat); bei kaputter Umgebung
  Exit statt Warteschlange fressen, ebenso nach 3 sofortigen Fehlschlägen in
  Folge (`fehlerserie`); leeres result bei status=error wird mit der
  Fehlerursache gefüllt. Rückfragen (Issue #17): stellt der Agent während
  eines Tasks ein ask(), parkt complete_task(done) den Task (needs_confirm in
  .processing) statt Erfolg zu melden; die Antwort (Dashboard oder answer-Tool)
  stößt ihn mit Kontext neu an. Projekt + Berechtigungen (Issue #19): das
  `project` eines Tasks wählt ein Unterverzeichnis unter `workdir`
  (`projekt_workdir` — Ausbruch/fehlendes Verzeichnis → Task scheitert mit
  Klartext); `permission_mode`/`allowed_tools` je Agent in agents.yaml werden
  an `claude --permission-mode`/`--allowed-tools` durchgereicht (allowed_tools
  als EIN Komma-Argument; **die instruction geht über STDIN des claude-Kinds**
  — seit Review 02.09. (P1-3): auf Windows parst cmd.exe die Argumentzeile des
  claude.cmd-Shims erneut, ein `&` im Task-Text konnte Kommandos ausführen;
  stdin löst zugleich Issue #20 (variadisches --allowed-tools) und ARG_MAX.
  Der Watcher-stdin bleibt der Stopp-Kanal (Issue #16). Kommandozeile baut
  `baue_claude_cmd`, dafür gibt es Tests);
  verweigerte Werkzeuge landen als „Berechtigung verweigert: …"
  im log der Antwort (permission_denials aus dem result-Event + tool_result-
  Heuristik). Headless beantwortet niemand Freigabe-Fragen — was die Automatik
  dürfen soll, MUSS als Flag mitkommen.
  **Sitzung fortsetzen (21.09.2026, Default AN):** bis dahin war jeder Task ein
  frischer `claude --print` ohne Gedächtnis (Startkontext + Projekt-Orientierung
  je Task neu, nach einer Rückfrage der ganze Lauf doppelt). `run_claude_sitzung`
  führt jetzt je **Arbeitsverzeichnis + Rolle** eine Sitzung per `--resume`
  weiter — wie im Handbetrieb EINE offene Claude-Code-Sitzung je Box alles
  abarbeitet. Ein optionaler `thread` im Task (send_task, Issue #37) spaltet
  bewusst einen eigenen Faden je Vorgang ab (darf 7 Tage ruhen). Das
  Sitzungsbuch liegt auf dem Agenten-PC
  (`~/.agent-dashboard/<agent>.sitzungen.json`: session_id, zuletzt, kontext,
  tasks + task_id→Sitzung). Neue Sitzung bei Pause > 12 h, Kontext > 150k Tokens
  oder 25 Tasks; **dieselbe task_id (geparkt nach Rückfrage, #17, oder erneut
  angestoßen nach Timeout) setzt IMMER ihre eigene Sitzung fort**. Behalten
  wird die Sitzung nach Erfolg UND nach Timeout (der Lauf hat gearbeitet, sein
  Stand steht im Transkript); nach jedem anderen Fehler und nach Not-Aus wird
  sie vergessen. Scheitert `--resume` sofort und ohne Assistant-Nachricht
  (Transkript weg — das Binary echot dann die unbekannte ID im result-Event,
  die nie ins Buch darf), läuft der Task EINMAL frisch — nie nach echter
  Arbeit (kein Doppellauf). Fortgesetzte Läufe bekommen `mcp_hint_kurz` (ohne
  die Inbox-Pflichtrunde). Je Agent in agents.yaml: `resume: false`,
  `resume_max_pause` (s), `resume_max_kontext` (Tokens) →
  `--no-resume`/`--resume-max-*` (Zahlen werden im Manager zu int gemacht,
  nichts Freies in die Remote-Shell). **Kontextgrenze (Issue #44):** Default
  `RESUME_MAX_KONTEXT = 0` = 85 % des Modellfensters (`kontext_fenster()` aus
  dem `model` des init-Events, im Buch als `modell`); unbekanntes Modell =
  keine Grenze; positiver Wert = harte Grenze. Der Grund („neue Sitzung (…)")
  steht als `lauf.sitzung_grund` in der Antwort und im Panel.
  **Eigenabschluss (Issue #43):** schließt das Kind seinen Task selbst ab,
  trägt `Mailbox.response_ergaenzen` beim zweiten `complete_task` (Watcher)
  fehlende `lauf`/`verbrauch`/`log` nach; `eigener_task_hinweis()` im
  mcp_hint sagt dem Lauf, claim/complete für SEINEN Task nicht zu rufen.
- **Datei-Suche (Issue #45):** `files.suche` (os.walk, `_safe`, GESPERRT +
  Punkt-Ordner/node_modules ausgelassen, Inhalt ≤ 5 MB via `decode_text`) und
  `remote_files.suche` (find `-printf` mit BSD-Rückfall bzw. grep `-m 1` über
  `conn.create_process`; OS je Verbindung via `uname` gemerkt in
  `_betriebssystem`; Windows `dir /s /b` mit `_WINDOWS_ERLAUBT`). Routen
  `/api/files/suche`, `/api/remote/{name}/suche` laufen über `_bis_browser_weg`
  (Abbruch bei Verbindungsabbruch → Prozess wird getötet). UI: Suchzeile im
  FilesPanel — tippen filtert live, Enter sucht rekursiv (eigene Ansicht,
  „← Ordner"), Knopf „Inhalt", 📂 springt zum Ordner; Inhaltstreffer öffnen
  den Editor an der Zeile (`onOpenFile({line})`, EditorModal `line`-Prop).
  Tests: `tests/test_suche.py`, Browser `test_dateien_browser.cjs`. Der
  Test-Agent `lokal` (restrict-Key, kein Exec) kann NICHT remote suchen.
- **Ereignis-Log / Beobachtbarkeit (26.09.2026, per /ausfragen abgenommen):**
  `app/ereignisse.py` — JSONL je Agent (`mailboxes/<agent>/ereignisse.jsonl`),
  NUR der Server schreibt (API + MCP-Prozess; O_APPEND-Zeilen < 4 KiB, kein
  Lock nötig). Anschluss: `Mailbox._write_response` (Lauf/Sitzung/Verweigert/
  Timeout via `ereignisse.lauf_ereignisse`, nur beim ERSTEN Abschluss),
  `response_ergaenzen` (nachgetragen), `auto_watcher` (watcher_start,
  fehlserie rc=1, watcher_abriss, weckruf), `mcp_server` (send_file,
  integration). Route `/api/agents/{name}/ereignisse`, MCP `agent_events`
  (lesend, in KNOWN_TOOLS, nicht in TOKEN_GRUNDTOOLS). Push-Bündler
  `events.EreignisPush` liest die Datei ab Byte-Offset (`lies_ab`; Falle:
  Ereignisse aus dem MCP-Prozess erreichen keinen In-Process-Hook → deshalb
  Datei-Wächter; mtime-Fallback beobachtet die Datei mit), Baseline beim
  Start, Sperre 10 min je Agent, `STETS_PUSHEN` = fehlserie/watcher_abriss.
  Rotation in der Pflege-Schleife (`rotiere_alle`, ARCHIV_TAGE + 5000
  Zeilen). UI `components/Ereignisse.jsx` im AgentsPanel über dem
  Verbrauchszähler; Roh-Log heißt jetzt „Roh-Log (n)". Tests:
  `test_ereignisse.py`, `test_events_push.TestEreignisPush`,
  `test_mcp_tools.test_ereignisse_beim_abschluss_und_agent_events`, Browser
  `test_agents_browser.cjs` (Abschnitt „Ereignisse").
  **Lauf-Daten (`lauf` in der Antwort, Issues #37–#39):** `complete_task(lauf=…)`
  bzw. `antwort["lauf"]` beim Dateitransport — `sitzung` (neu/fortgesetzt),
  `session_id` (Mensch übernimmt mit `claude --resume <id>`), `kontext`,
  `thread`, `timeout` + `fortsetzbar`, `verweigert: [{tool, eingabe}]`. Das
  Panel macht daraus Abzeichen („abgebrochen · fortsetzbar", „mit
  Einschränkungen", ↻) und die aufgeklappten Einzelheiten. `verbrauch` bleibt
  rein Token/Kosten. Ein älterer Server ignoriert das unbekannte Argument
  (mcp-SDK: kein extra=forbid — nachgeprüft mit 1.29.1).
  **Zeitgrenzen (Issue #38):** statt des festen 1800-s-Deckels zwei Riegel in
  `run_claude`: Leerlauf (`CLAUDE_LEERLAUF` 900 s ohne stream-json-Event — ein
  hängender Lauf verrät sich durch Stille, nicht durch Dauer) und Wanduhr
  (`CLAUDE_TIMEOUT` 7200 s). Je Agent `automatik_timeout`/`automatik_leerlauf`
  (agents.yaml → `--timeout`/`--leerlauf`), ein Task darf per `timeout` nur
  SENKEN (`wirksamer_timeout`). Der Hinweis nennt dem Lauf seine Frist
  (`frist_hinweis`). Timeout-Abbruch: Grund + `claude --resume` im log, Response
  trägt `hinweis` (Push-Zeile), bei Agent-Absendern zusätzlich eine Nachricht
  an den Orchestrator. `STOP_GRACE` des Managers richtet sich je Agent nach
  dem Deckel (+60 s), sonst kappte „Aus" einen Lauf, den der Watcher noch ließe.
  **Verweigerungen (Issue #39):** Log nennt den BEFEHL (`tool_eingabe`:
  command vor description) und einen Hinweis passend zur Lage (pauschal
  freigegeben und trotzdem abgelehnt / nur Muster freigegeben / nicht
  freigegeben) — `verweigerungs_log`.
  **Weckruf (Issue #36, `app/weckruf.py`):** der Watcher führt nur Tasks aus;
  damit Nachrichten/Ergebnisse/Rückfragen einen Automatik-Agenten wecken,
  bündelt der SERVER (Manager-Reconcile, alle 15 s, nur bei eingeschalteter
  Automatik) ungelesene Post je Absender zu EINEM normalen Task (`weckruf:
  true`, Absender = ursprünglicher Absender → das Ergebnis geht als response
  zurück). Kein Sonderweg im Watcher: Sitzung, Timeout, Verbrauch, Panel
  greifen von selbst. agents.yaml `automatik_weckt: [task, message, response,
  question]`, Default nur task. Jeder Eintrag weckt höchstens einmal
  (`<mailbox>/.weckruf.json`); Schleifenschutz zweistufig: das Ergebnis eines
  Weckrufs trägt `weckt: false`, und höchstens `WECK_MAX_JE_STUNDE` (6) je
  Absender/Stunde — darüber EINE Meldung in die Orchestrator-Inbox. System-
  Notizen (Pflege, Timeout, Schleifenschutz) tragen ebenfalls `weckt: false`.
  `/api/automatik` liefert je Agent `weckt` + `ungeweckt` (Panel-Hinweis).
  **Lebenszeichen (Issue #42):** verwaist = 3 h OHNE Lebenszeichen, nicht 3 h
  seit dem Claim. Zwei Quellen: der Watcher ruft alle 10 min
  `claim_task(erneut=True)` (stempelt `zuletzt_aktiv`), und jede echte
  MCP-Aktivität eines gebundenen Kanals frischt `<mailbox>/.aktiv` auf
  (`_im_thread` → `Mailbox.lebenszeichen`). Der leere Watcher-Poll
  `inbox(kind="task")` zählt NICHT — sonst hielte ein neu gestarteter Watcher
  den Task seines abgestürzten Vorgängers ewig am Leben. Rückreihen schickt
  dem Agenten eine Notiz.
  **Wer hat beansprucht (Issue #46):** der Envelope trägt `claim_von`
  (`watcher` | `sitzung`). Der Watcher kennzeichnet seinen Anspruch
  (`claim_task(…, watcher=True)`, Datei-Transport schreibt das Feld selbst),
  alles andere ist eine interaktive Sitzung. NUR Watcher-Ansprüche zählen
  (`requeues`) und werden nach 3 verstummten Läufen aufgegeben — dort heißt
  „wieder beansprucht und wieder verstummt" giftiger Task. Sitzungs-Ansprüche
  gelten erst nach `MAILBOX_STALE_ALTER_SITZUNG` (24 h) als verwaist, werden
  nur zurückgereiht und nie aufgegeben; ein frischer Sitzungs-Anspruch setzt
  den Zähler zurück (`erneut=True` ändert die Zuordnung nicht). Beim Aufgeben
  bekommt auch der Bearbeiter eine Notiz, die Response trägt `aufgegeben:
  true`, und ein späteres echtes `complete_task` ersetzt sie
  (`Mailbox.nach_aufgabe_oeffnen`: Envelope aus `.failed/` zurück, normaler
  Abschluss, neue response mit `hinweis` an den Auftraggeber — statt
  `already: true`). Ereignis-Log dazu (Issue #47): `rueckreihung` (warnung,
  EIN Eintrag je Runde, `details.tasks` mit Zählerstand) und `aufgegeben`
  (fehler, in `STETS_PUSHEN`) statt eines `lauf`-Eintrags; ohne Lauf-Daten vom
  Watcher heißt der Abschluss „abgeschlossen · lag 765 min" (`liegezeit`,
  `handbetrieb`) statt „Lauf done · 765 min"; Abzeichen „↩ 2/3" am Task
  (`PFLEGE_MAX_VERSUCHE` in AgentsPanel.jsx = `max_versuche`). Fremde
  Ereignis-Logs liest ein gebundener Kanal nur mit `darf_ereignisse_lesen`
  in agents.yaml. Tests: `tests/test_issues_46_47.py`.
  **Log + Polling (Issues #40/#41):** `[mcp]`/`[automatik]`/`[pflege]`-Zeilen
  tragen Zeitstempel; `ergebnis=fehler:<kurz>` auch bei `{"error": …}` als
  Rückgabewert (`fehler_im_ergebnis`); der leere Watcher-Poll loggt nicht
  (`ist_watcher_poll`), der Watcher streckt seinen Takt im Leerlauf 5→30 s;
  Integrations-Timeout nennt den Ausweg und meldet eine Serie (3) einmal an
  den Menschen. `/api/agents/{n}/tasks` kürzt lange Texte (`gekuerzt`,
  Einzelabruf `/api/agents/{n}/outbox/{task_id}`) und antwortet mit ETag/304;
  nginx loggt erfolgreiche GET-Polls nicht (`map … $ins_log`), uvicorn läuft
  mit `--no-access-log`.
- **Agent-↔-Agent (Mailbox v2):** Envelopes haben `kind` (task/message/question/
  answer/response) + `sender`/`to`. MCP-Tools: `send_task`/`send_message`/`ask`/
  `answer`/`inbox`, dazu der Task-Lebenszyklus für MCP-getriebene Agenten:
  `claim_task` (→ .processing, im Panel "running") und `complete_task` (Response
  in die Outbox + Task abräumen — ohne ihn bliebe jeder Task ewig pending,
  Issue #7) sowie `mark_read` (Envelope → inbox/.archive, sonst liefert `inbox()`
  denselben Stapel immer wieder). Das Ergebnis eines Tasks erreicht den
  Auftraggeber aktiv: `write_response` (MCP **und** Watcher) rettet `sender` vor
  dem Abräumen als `to` in die Outbox-Response und legt es als `kind=response`
  (`reply_to`=task_id) in dessen Inbox — normaler `inbox()`/`mark_read`-Zyklus
  statt Outbox-Polling; `read_responses(worker, for_sender?)` bleibt als Archiv
  (Issue #11). Der Watcher führt **nur** `kind=task` aus. `needs_confirm`-Rückfragen erscheinen im
  Dashboard (`/api/questions`, Banner) und werden dort beantwortet; hängengebliebene
  Tasks schließt `POST /api/tasks/{agent}/{task_id}/close` (✕ im Agenten-Panel).
  **Alles Nicht-Task aus der Inbox** (message/answer/response) liefert
  `/api/agents/{name}/tasks` als `messages` mit; das Panel zeigt es als
  Abschnitt „Nachrichten" samt Zähler am Agenten-Kopf, ✓ archiviert einzeln
  (`POST /api/agents/{name}/inbox/{id}/read`). Bis Issue #33 war das für
  Menschen unsichtbar — nur die MCP-Tools kamen an diese Envelopes.
- **Rückfragen im Banner: wer ist gemeint, und wie kommt man wieder raus.**
  `/api/questions` sammelt über ALLE Mailboxen — darunter Fragen, die zwei
  Agenten einander stellen. Am Dashboard sitzt aber ein Mensch, und der ist
  der `orchestrator` (`mailbox.ORCHESTRATOR`): nur Fragen an ihn sind seine
  Entscheidung. Jede Frage trägt darum `fuer_mensch`, `?to=<agent>` filtert
  hart, und das Banner zeigt fremde Fragen nur eingeklappt als Zähler
  (Issue #22); antwortet der Mensch doch für einen Agenten, steht
  `answered_by: "dashboard"` im Antwort-Envelope. Und seit #17 hängt an einer
  offenen Frage ein geparkter Task — ohne Ausgang aus der Frage gäbe es also
  auch keinen aus dem Task (`requeue_stale` fasst `needs_confirm` bewusst
  nicht an). `POST /api/questions/{agent}/{qid}/close` (✕ im Banner) ist er:
  Frage ins Archiv (`closed_at`/`closed_reason`), und der nur auf sie
  wartende Task **scheitert mit Klartext** statt still weiterzulaufen — über
  #15 landet er samt instruction in `inbox/.failed/` (Issue #23). Hängen noch
  weitere Fragen an ihm, bleibt er geparkt.
- **Dateiaustausch zwischen Maschinen (`app/austausch.py`, 21.09.2026):** Das
  Dashboard ist die Drehscheibe — es liest per SFTP auf Maschine A und schreibt
  auf Maschine B; kein Byte läuft durch ein Modell oder den Browser. Feste
  Regeln: Empfang nur mit eingeschaltetem Ordner (settings.json `austausch`,
  Muster Automatik → geht für agents.yaml- UND UI-Maschinen); Ziel immer
  `<ordner>/von-<absender>/<reiner Dateiname>`; **nie überschreiben** (-2, -3 …);
  geschrieben wird in `.<name>.teil`, exklusiv angelegt (`open(…, "xb")` = der
  Anspruch auf den Namen, auch gegen gleichzeitige Sendungen) und am Ende mit
  dem NICHT überschreibenden `rename` umbenannt; Abbruch räumt die Teil-Datei
  weg; nur einzelne Dateien, Deckel `AUSTAUSCH_MAX_MB` (200) und 20 je Aufruf;
  nur SSH-Maschinen (Token-Maschinen erreicht das Dashboard nicht); Ausschalten
  löscht nichts. Der Empfänger bekommt eine normale `message` (Feld `austausch`
  mit den Zielpfaden) — ob sie weckt, regelt `automatik_weckt`. **Zwei
  Aufrufer, zwei Verbindungswege:** die API nimmt den Verbindungs-Cache
  (`remote_files.sftp_client`), das MCP-Tool `send_file` läuft in einem Thread
  des MCP-PROZESSES und baut frische Verbindungen auf (`uebergib_sync` →
  `asyncio.run`) — der Cache hängt am Event-Loop der API und ist dort tabu.
  Darum braucht auch `[program:mcp]` in supervisord `HOME="/home/app"`
  (nachgestellt: ohne scheitert asyncssh an /root/.ssh). Auf gebundenen Kanälen
  liest `send_file` IMMER von der eigenen Maschine; eigener Threadpool
  (`MCP_AUSTAUSCH_PARALLEL`), nginx-Location `= /api/austausch/senden` mit
  1800 s Lesefrist. Wird eine UI-Verbindung gelöscht, fällt ihr Schalter mit —
  sonst empfinge eine später gleich benannte andere Maschine sofort.
  Tests: `tests/test_austausch.py` (SFTP-Doppel `tests/sftp_doppel.py`),
  `tests/test_mcp_send_file.py`, Browser `frontend/tests/test_dateien_browser.cjs`
  (Prüfstand `?panel=dateien`). Wie es sich für Agenten und Menschen anfühlt,
  steht im Skill `skills/dateiaustausch/SKILL.md`.
- **Generisch, nicht workflow-spezifisch:** Integrationen kommen aus `integrations.yaml`
  (`call_integration`-Tool); jedes Zielsystem ist nur eine Konfig-Zeile. Beim Erweitern
  nichts Workflow-Spezifisches im Code hartverdrahten.

## Konventionen / Sicherheit

- **Path-Traversal:** jeder Workspace-Zugriff über `app/files._safe` bzw. `_safe` im
  MCP-Server (resolve + Prüfung gegen WORKSPACE). Nie roh joinen — das gilt auch
  für Pfadsegmente aus der URL (`main._agent_base`/`_geprüfte_id`).
- **Secrets:** API-Keys/Tokens nur in `.env`/Docker-Secrets, nie ins Frontend, nie in
  `agents.yaml` im Klartext. `/api/connections` gibt nur Name/Host/User zurück.
  `SESSION_SECRET` setzen — sonst wird das Cookie-Secret aus dem Admin-Passwort
  abgeleitet (per PBKDF2 gebremst, aber vermeidbar). `files.GESPERRT` hält
  `keys/`, `ssl/` und `chat.db` aus dem Datei-Panel heraus.
- **`/ext/`-Proxy ist eine Allowlist:** nginx lässt jede private IPv4 durch,
  die zweite Hälfte der Prüfung macht `/api/auth/verify` gegen
  `settings.external_windows` (`config.ist_erlaubtes_ext_ziel`). Ohne sie liefe
  eine beliebige LAN-Seite unter der Dashboard-Origin und könnte mit dem
  Session-Cookie die ganze API bedienen. **Geprüft wird der Header `X-Ext-Ziel`
  (nginx-Captures = echtes proxy_pass-Ziel), NIEMALS die URI:** nginx
  normalisiert `..`-Segmente vor dem Location-Matching, `$request_uri` kann
  also ein erlaubtes Ziel vortäuschen, während wirklich ein anderes
  angesprochen wird (nachgestellt und behoben 16.08.2026).
- **Settings-Whitelist:** `config.ALLOWED_KEYS` — `/api/settings` ignoriert unbekannte Keys.
- **Container:** non-root `app`-User, `cap_drop: ALL`, kein `docker.sock`-Mount.
- **`/api/health` darf NICHT von MCP/Anthropic abhängen** (Docker-Healthcheck).

## Status (Stand: 26.06.2026)

| Teil | Verifikation |
|------|--------------|
| Login/Auth (Cookie, API+WS) | ✅ E2E getestet 12.07.2026 |
| Chat-Persistenz (SQLite) + Markdown | ✅ E2E getestet 12.07.2026 (Neustart + Kontext) |
| Host-Key-Pinning (TOFU, known_hosts) | ✅ E2E getestet 12.07.2026 (inkl. Manipulations-Test) |
| Terminal: persistente Sessions + Reconnect | ✅ E2E gegen Test-sshd 12.07.2026 |
| Datei-Browser: Editor/Up-/Download/mkdir/rename/delete (WS+SFTP) | ✅ E2E getestet 12.07.2026 |
| Mailbox-Roundtrip | ✅ real getestet |
| files.py / config.py (Dateibaum, Settings, Path-Traversal) | ✅ real getestet |
| Frontend-Build | ✅ `npm run build` grün |
| MCP-Server, Orchestrator, FastAPI (LLM-Pfad) | ✅ läuft produktiv gegen Ollama (seit 26.06.2026) |
| SSH-Bridge (`/ws/ssh`) | ✅ E2E getestet 12.07.2026 (persistente Sessions, sid-Reattach) |
| MCP-Tunnel (`app/mcp_tunnel.py`) | ✅ E2E verifiziert 07.07.2026 (Host als Test-Agent `lokal`, Port 9100: Handshake + `claude mcp list` ✔ Connected) |

| Backend-Tests (`python -m tests.run_alle`) | ✅ 21 Module grün 02.09.2026 (Standardlib, Host wie Container; httpx-Roundtrip skippt auf dem Host) |
| Review 16.08.2026 (H/M/N-Befunde) | ✅ Code gefixt + Tests + deployt 16.08.2026 (mit Issues #12–#19) |

Wenn du etwas änderst: bei reinen Standardlib-Modulen (mailbox, files, config, watcher)
gibt es echte Tests — `cd backend && python -m tests.run_alle` läuft ohne pip und ohne
Container. Beim LLM-Pfad ehrlich kennzeichnen, was verifiziert ist und was nicht:
der Anthropic-Pfad ist weiterhin nur unit-getestet (Prompt-Caching, Thinking-Blöcke,
`stop_reason` — nie gegen die echte API gelaufen, hier läuft Ollama).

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

## Gotchas

- **Banner + Tab-Leiste am Handy** (19.12.2026): Rückfragen/Freigaben/Erinnerungen über
  `bannerKlappe.js` einklappbar (je Banner + Gerät `ui.bannerZu.<name>`, am Handy ohne Eintrag
  zu), aufgeklappt `BANNER_LISTE` = höchstens 35vh. Eingeklappt mit `hidden`, nie aushängen —
  das Rückfragen-Banner hält Antwort-Entwürfe in ungesteuerten Inputs. Seit 26.12.2026: Rückfragen-Banner nur
  bei Fragen AN den Menschen (Fragen zwischen Agenten erscheinen nur darunter); Erinnerungen
  eingeklappt ohne eigene Zeile — Abzeichen `ErinnerungenAbzeichen` „⏰ n“ in der TopBar (gemeinsamer
  Stand in MeineErinnerungen.jsx). Untere Tab-Leiste: ein Knopf = eine Zeile, lange Namen mit „…“.
  Wachhalten-Knopf 👁/💤 (vorher 🔆, zu nah an ☀️). SSH-Tab-Leiste unter md
  eine wischbare Zeile, ⇄ × ⏻ nur am aktiven Tab; ⏻/⧉ als SVG (fehlen in Android-Schriften —
  die Leiste ist HTML ohne Terminal-Schrift). Das Konto-Abzeichen (F14) steht im Tab
  (`ProjektKonto` meldet per `onKonto`), über dem Terminal nur Fehler/Abweichung.

- **Auth:** alle /api-Routen außer health/auth verlangen das Session-Cookie
  (`app/auth.py`, Passwort = ADMIN_INITIAL_PASSWORD). Für curl-Tests erst
  `POST /api/auth/login`, Cookie mitschicken. Ohne gesetztes Passwort ist die
  API offen (Dev-Modus).
- Frontend/Backend-Tests im Browser: Host hat keine GUI-Libs — Headless-Chrome
  aus Docker nutzen (`zenika/alpine-chrome:with-puppeteer`, --network=host,
  NODE_PATH=/usr/src/app/node_modules).
- **TLS:** echte lokale CA statt self-signed — `scripts/make_cert.sh <domain> <ip…>`
  erzeugt/erneuert ssl/{ca.crt,fullchain.pem,privkey.pem} (CA 10 Jahre, Server-Zert
  825 Tage → ~alle 2 Jahre neu ausstellen + `docker compose restart`; Handys behalten
  die CA). ca.crt wird unter https://…/ca.crt zum Import angeboten.
  Die Domain (Default `agent-dashboard.local`) muss im lokalen DNS auf den
  Docker-Host zeigen, z.B. per Pi-hole (`pihole-FTL --config dns.hosts`).

- **Datei-Editor & Kodierung:** `files.decode_text` liest utf-8 (auch BOM), utf-16 (BOM)
  und cp1252 tolerant — nur echte Binärdaten (NUL-Bytes) werden abgelehnt. Das
  `encoding` aus dem Lese-Ergebnis geht beim Speichern mit zurück, die Datei bleibt
  also in ihrer Kodierung (Windows-Agenten-PCs!). Gilt für Workspace UND SFTP.
- **Projekt-Terminals + tmux** (11.10.2026, `app/projekte.py`, per /ausfragen
  abgenommen): Tab `werkstatt · zeitalter` = sid `p:zeitalter`; die Brücke führt
  auf dem Zielrechner EINE Shell-Zeile aus: `has-session -t =name` (exakt) →
  sonst `new-session -d -c <pfad>` + Startbefehl per `send-keys -l` (literal, die
  Eingabe wartet im PTY bis die Shell liest) → `status off`, `mouse on`,
  `history-limit 50000` (global, VOR dem Anlegen — wirkt nur für neue Fenster)
  → `exec attach -d` (wirft andere Clients ab, gewählt). **tmux 3.4 nimmt das
  `=`-Präfix nur bei has-/kill-session an**, bei send-keys/set-option/
  capture-pane/attach heißt es „can't find pane" — dort der nackte Name (die
  exakte Sitzung existiert dann schon, sie gewinnt vor Präfix-Treffern). Ohne
  tmux (Windows-PC: `uname -s` scheitert) Rückfall `cd && befehl` ohne
  Dauerhaftigkeit. **Kein Replay** für Projekt-Sessions beim Reattach (tmux
  zeichnet selbst); tmux-kill NUR bei ⏻/kill, nie wenn der SSH-Prozess von
  selbst endet (Strg-b d = bewusstes Detach). **Neuzeichnen nach Reattach** bei unveränderter Größe
  NUR für Projekt-Sessions (dort ist nichts nachgespielt, das Fenster bliebe
  leer): mit tmux per `refresh-client` (`projekte.tmux_neuzeichnen_kommando`,
  19.12.2026) — der frühere Resize-Wackler (Spalten −1, dann echt) kam als
  ZWEI SIGWINCH bei Claude Code in der Pane an (nachgemessen, tmux 3.4), und
  jedes Wiederverbinden am Handy legte jeden Absatz noch einmal in den
  Verlauf. `_wackler` nur noch ohne tmux bzw. wenn refresh-client scheitert. **refresh-client schickt die Terminal-Modi NICHT** (Maus ?1000/?1002/?1006, ?1049, ?2004 — nur Anhängen und echte Größenänderung tun das): die Brücke merkt sich den Modus-Stand aus dem Strom (`_modi_merken`) und spielt ihn beim Reattach vor (`modi_folge`), sonst blättern Rad und Finger im neuen xterm ins Leere. Replay-Sessions bekommen bei gleicher Größe GAR KEIN Resize (14.10.2026):
  Claude Code zeichnet auf jedes SIGWINCH den Bildschirm neu, ohne den alten zu
  löschen — Replay + Wackler ließen die letzte Antwort zwei- bis dreimal
  untereinander stehen. Die Brücke merkt sich `sess.cols/rows` und reicht nur
  echte Änderungen weiter. Jede echte Größenänderung ist ein Neuzeichnen von
  Claude Code (im Pseudo-Terminal nachgemessen, 08.11.2026: Cursor-hoch und
  drüberschreiben, KEIN \e[2J/\e[3J — was schon im Verlauf liegt, bleibt als
  Kopie stehen). Darum ändert die Tastatur am Handy die Größe nicht mehr
  (`frontend/src/termTastatur.js`): bei offener Tastatur behält das Terminal die
  zuletzt ohne Tastatur gemessene Höhe, wird absolut positioniert und so weit
  hochgeschoben, dass die Cursorzeile sichtbar bleibt; `anwenden()` läuft in
  `onResize` VOR dem fit, das Ereignis `tastatur` aus viewport.js stößt es an,
  der ResizeObserver beobachtet zusätzlich die Hülle. Breitenänderungen (Drehen,
  Schriftgröße) zeichnen weiter neu — selten. Verlauf im Kopier-Modus = `capture-pane -p -J -S -` über
  `hole_verlauf`. Vorbelegung liegt NUR im Volume (`workspace/config/
  projekte.yaml`, uid 10001 — per `docker exec -u app` schreiben), nicht im Repo.
- **Terminal + ausgeblendetes Panel:** Workspace.jsx versteckt inaktive Panels mit
  `hidden` (display:none), und App.jsx feuert nach jedem Tab-Wechsel ein `resize`.
  Ein xterm darin darf dann NICHT fitten und keine Größe melden — `istSichtbar()`
  aus termVerbindung.js prüfen (Browser-Test in test_terminal_browser.cjs).
  Der Server verwirft resize < 20×3 zusätzlich (`ssh_bridge.MIN_COLS/MIN_ROWS`).
  Gefittet wird außerdem über einen ResizeObserver am Terminal-Container
  (10.10.2026): Textzeile (Aa), Rückfragen-Banner und gezogene Fenster ändern den
  Platz ohne window-resize — bis zum nächsten Tab-Wechsel passten Zeilen/Spalten
  dann nicht zum sichtbaren Bereich.
- **Terminal-Schrift + Zeichenbreiten** (08.11.2026, `frontend/src/termSchrift.js`):
  Ohne eigene Schrift fiel xterm am Android-Handy auf eine Ersatzschrift ohne
  viele Claude-Code-Zeichen (⏵⏵, ☐/☒ der Rückfragen-Reiter, ✻ ◐ ⏺ → leere
  Kästchen). Mitgeliefert in `frontend/public/fonts/` (Lizenzen daneben):
  DejaVu Sans Mono (Familie „Terminal Mono") + Noto Sans Symbols 2, Teilmenge
  symbols („Terminal Symbole", per unicode-range nur bei Bedarf geladen);
  ⎿ und ⧉ übernimmt die Systemschrift. `@font-face` in index.css. Die Webschrift
  kommt nach dem ersten Messen — `schriftenLaden()` abwarten, dann fontFamily
  NEU setzen (xterm misst die Zellbreite dabei neu) und fitten. Dazu
  `@xterm/addon-unicode11` (`allowProposedApi: true`, activeVersion "11"):
  mit den Unicode-6-Tabellen zählte xterm manche Symbole anders breit als
  Claude Code, Reste alter Zeilen blieben stehen. **Mindestspalten am Handy**
  (`pointer: coarse`): unter `MIN_SPALTEN` (50) kürzt Claude Code die Reiter
  einer Mehrfach-Rückfrage zu „Tes…" — eine gemerkte zu große Schrift wird
  beim Start verkleinert, A+ bleibt an der Grenze stehen.
- **Kopieren am Handy per langem Druck** (08.11.2026, `termLangdruck.js` +
  `termAbsatz.js`): native Auswahl geht im Terminal nicht (touch-action: none
  fürs Wischen, Maus-Übernahme durch Claude Code, xterm baut Zeilen bei jeder
  Ausgabe neu). 500 ms ruhiger Finger (≤ 10 px) → Menü am Finger: „Zeile
  kopieren", „Absatz kopieren" (Block bis zur Leerzeile, ohne ●/⏺/⎿/❯-Marke,
  ohne │-Rahmen), „Markieren …" = Kopier-Modus mit vormarkiertem Absatz.
  `bufferToText` zählt Zeilen über `logischeZeilen` — dieselbe Zählung wie das
  Menü, sonst markiert „Markieren …" daneben. Der Kopier-Modus schließt sich
  nach jedem Kopieren (Menü, „Markierung kopieren", „Alles kopieren") und
  zeigt kurz „✓ kopiert". Android bietet für programmgesetzte Markierungen
  kein eigenes Kopieren-Menü → Knopf „Markierung kopieren".
- **Kopieren ohne Striche** (20.12.2026, `termKopie.rahmenWeg`): Claude Code (gemessen 2.1.353) zeichnet
  ein Markdown-Zitat mit `▎ ` vor JEDER Zeile (erste `● ▎ `, leere `  ▎`), Kästen mit `│ … │` + Kanten.
  `kopierSauber` (Kopier-Modus, natives Kopieren, Strg+C, Langdruck über `saeubern`) nimmt das weg,
  Marke+Strich werden durch gleich breite Leerzeichen ersetzt (gemeinsame Einrückung fällt danach in
  einem Zug); Tabellen (├┼┤, innere │) bleiben unverändert. Codeblöcke zeichnet 2.1.353 OHNE Rahmen.
- **Links im Terminal** (20.12.2026, `frontend/src/termLink.js`): kein web-links-Addon, eigene
  Erkennung (nur http(s):// und www.) — setzt auch Adressen zusammen, die Claude Code SELBST
  umbricht (harter Wechsel + Einrückung; Regel wie in termKopie.js: Vorzeile reicht an den Rand
  und endet mitten in einer Adresse), breite Zeichen über die Zellen-Spalten. Handy: kurzer Tipp
  (`kurzTipp` in termLangdruck.js) auf einen Link → Menü „Link öffnen ↗“ (echtes `<a target=_blank>`)
  / „Link kopieren“, NICHT sofort öffnen (ins Terminal tippt man auch so); langer Druck zeigt Link
  + Zeile/Absatz. PC: `registerLinkProvider` (Hervorheben + Klick, geht auch im Maus-Modus).
- **Terminal-Fenster verdoppeln** (07.10.2026, `frontend/src/terminalFenster.js`): ◫ in
  der SSH-Leiste legt ein weiteres Terminal-Panel daneben (Panel-Ids `terminal`,
  `terminal:2`, … — höchstens 4, Liste in localStorage `terminal-fenster-v1`). Die
  Tabs gehören ALLEN Fenstern gemeinsam (`<TerminalVorrat>` über der Arbeitsfläche,
  jeder Tab trägt `fenster`), NICHT je Panel: eine SSH-Session hängt serverseitig an
  genau einem Client (Close-Code 4000) — getrennte Listen nähmen sie sich gegenseitig
  weg. Darum öffnet ein Klick auf eine Verbindung, die schon im Nachbarfenster offen
  ist, ein NEUES Terminal (`tabsFuerKlick`); ⇄ legt einen Tab hinüber (Remount, die
  Session kommt mit Replay zurück), ✕ schließt das Zweitfenster und holt seine Tabs
  ins erste. Platz: neues Fenster teilt die Terminal-Zeile gleichmäßig
  (`nebeneinander`), ein geschlossenes gibt seine Breite dem Nachbarn zurück
  (`platzZurueck`), „Fenster anordnen" legt alle in die Zeile des ersten.
- **Fensteranordnung** (`frontend/src/workspaceLayout.js`): `standardLayout(ids)` rechnet
  die Standardanordnung über ALLE vorhandenen Panels — nie wieder feste Plätze für
  eine bekannte Handvoll Ids, sonst hat das nächste dynamische Fenster keinen Platz
  und „Fenster anordnen" liefert eine Überlappung (Issue #24). Dass das Ergebnis
  überschneidungsfrei ist, prüft `frontend/tests/test_layout.mjs` für 0–8 externe
  Fenster. Eigene Anordnungen speichert der Dialog „Ansichten"
  (`WorkspaceViews.jsx`, localStorage `workspace-views-v1`).
  **Ein iframe stellt im Elterndokument keine Pointer-Events zu** — `raise()` am
  `onPointerDownCapture` der `<section>` greift bei externen Fenstern deshalb nur
  auf der Titelleiste; das Nach-vorn-Holen beim Klick INS Fenster hängt an
  `window.blur` + `document.activeElement` (Workspace.jsx).
- **Container-Fenster** (Issue #49, `app/container.py`, `components/ContainerPanel.jsx`,
  per /ausfragen abgenommen 10.11.2026): erste Ausbaustufe NUR lesend — kein
  Start/Stopp/Hochladen. Panel „Container" gibt es nur, wenn ein Rechner einen
  Haken hat; Aktualisieren nur per Knopf (keine Dauer-Abfrage). Shell öffnet per
  Ereignis `terminal:oeffnen` {name, sid} einen Tab im Terminal-Fenster
  (TerminalVorrat), App.jsx wechselt in der Tab-Ansicht dorthin. **Falle:**
  `docker exec` liefert Exit 127 auch, wenn IM Container ein Befehl fehlt
  (distroless ohne ls) — „Werkzeug fehlt" nur bei `<werkzeug>: command not
  found` der Shell. BusyBox-ls kennt kein `--time-style` → Rückfall ohne
  Zeitstempel. Echt getestet 10.11.2026 gegen 39 Docker-Container dieses
  Servers (Test-uvicorn aus dem Prod-Image mit gemountetem backend/, eigener
  Workspace, Port 5949 — `USER` muss gesetzt sein, sonst scheitert asyncssh);
  Proxmox nur gegen nachgebaute pct/qm-Ausgaben.
- **Fenster ein-/ausblenden** (Issue #50, `frontend/src/fensterSichtbar.js` +
  `components/FensterAuswahl.jsx`): Haken im Menü „Fenster" der TopBar und im
  Abschnitt „Fenster" der Einstellungen (wirkt sofort, NICHT über Speichern).
  Pro Gerät im localStorage `workspace-versteckt-v1`. Ausgeblendet = `hidden`
  + kein Platz im Layout + kein Tab, aber **weiter gemountet** (SSH-Sessions,
  Chat-Zustand bleiben). Jeder Wechsel ordnet die sichtbaren Fenster neu an
  (`workspace:reset`); `standardLayout` gibt dafür die Breite leerer Spalten
  an die belegten ab (bei allen drei belegt unverändert). Ansichten speichern
  `versteckt` mit (ältere ohne Feld lassen die Sichtbarkeit in Ruhe). Das
  letzte sichtbare Fenster lässt sich nicht abwählen; ein Push-Sprung auf ein
  ausgeblendetes Fenster blendet es wieder ein.
- **Externe Fenster** (`settings.external_windows`, Settings-Dialog): `IP:Port[/pfad]`
  wird im Frontend zu `/ext/<ip>/<port>/…` — nginx proxyt das per `auth_request`
  (Session-Cookie) NUR auf private IPv4-Ziele, WebSocket-fähig (noVNC/websockify,
  Mixed-Content-Problem gelöst). Volle `https://`-URLs landen direkt im iframe.
  Location-Regex mit `{}`-Quantifiern muss in nginx gequotet sein.
- `app/` ist ein Namespace-Package; Backend mit cwd `backend/` oder `PYTHONPATH=backend` starten.
- FastAPI-Port 5000 und MCP-Port 9000 sind **intern** — nicht in docker-compose gemappt.
- `config/` ist read-only gemountet; editierbare Settings liegen in `/workspace/config/settings.json`
  (entrypoint kopiert Vorlagen beim ersten Start dorthin).
- Frontend nutzt relative `fetch('/api/...')` — funktioniert in Dev (Vite-Proxy) und Prod (nginx).
- supervisord `user=app` wechselt nur die UID, **nicht** HOME — Prozesse, die asyncssh
  nutzen (api, mcp-tunnel), brauchen `environment=HOME="/home/app"`, sonst
  PermissionError auf /root/.ssh.
- SSH-Keys in `secrets/` müssen uid 10001 (`app`) gehören/lesbar sein.
