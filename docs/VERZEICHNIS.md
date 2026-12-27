# Agent-Dashboard — Verzeichnisstruktur

Verschoben aus CLAUDE.md am 26.12.2026 (Wortlaut unverändert).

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
    projektstatus.py       Status der Projekt-Terminals (27.12.2026): alle 10 s je Maschine ein
                           SSH-Befehl (tmux capture-pane) → arbeitet/wartet/frei/aus; Push bei
                           „wartet“ und „fertig“ (> 2 min), nicht für sichtbare Terminals;
                           GET /api/projektstatus, POST …/sichtbar (s. CHRONIK)
    skills.py              Globale Skills (27.12.2026, Stufe B): Bibliothek in DATA_CONFIG_DIR/skills,
                           ZIP-Import/-Export, Abgleich alle 10 min nach ~/.claude/skills jeder Maschine
                           (Manifest .dashboard.json, fremde nie überschreiben), CLAUDE.md-Block
    wissen.py              Wissensspeicher (27.12.2026): Einträge WORKSPACE/wissen/<id>.md, Bereich
                           privat|firma je Projekt, Gäste nur ihre Projekte, Geheimnis-Filter, Suche
                           Wörter + Embedding (lokales Ollama), Doppelt/Veraltet, Spiegel ~/wissen (Git),
                           Startvorschläge aus den Claude-Gedächtnissen
    runden.py              Push-Meldungen in Runden (Stufe B): sofort vs. sammeln, Takt, Nachtruhe,
                           runde.json; /api/runde für die Sammelstelle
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
  src/projektStatus.js     Status-Abruf (5 s, ein Stand fürs ganze Dashboard), wartende(), Farben;
                           components/ProjektWaehler.jsx = Liste „Wartet auf dich“ + Projekte (27.12.2026)
  src/schnellbefehle.js    ⚡ Vorgabe + Tasten-Folgen; components/Schnellbefehle.jsx (Liste),
                           SchnellbefehleEinstellung.jsx (Setting `schnellbefehle`, `projektstatus.push`)
  src/components/Wissen.jsx  Dialog „Wissen“ (☰, ?zeige=wissen, Teilen-Ziel, Sammelstelle): Liste, Suche,
                           Editor, ⚙ Bereich je Projekt / unterwegs / Vorschläge; Gäste nur lesen
  src/offeneFragen.js      Rückfragen an den Menschen als gemeinsamer Stand (⏳-Zahl, Sammelstelle);
                           components/Sammelstelle.jsx, SkillsEinstellung.jsx, RundenEinstellung.jsx (Stufe B)
  src/termWechsel.js       quer wischen über dem Terminal = nächstes/voriges offenes Terminal
  src/teilen.js            Teilen aus anderen Apps: Cache „geteilt“ lesen/leeren, Text fürs Terminal
                           vormerken; components/TeilenDialog.jsx (Ziel wählen); public/sw.js parkt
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
scripts/wissen_vorschlaege.py  Startvorschläge fürs Wissen aus den Claude-Gedächtnissen (abgelöst, je Bereich sein Konto)
scripts/lagebild.py        Lagebild-Lauf auf der Maschine (nur Standardlib): Seiten je Projekt/Vorhaben
                           in ~/lagebild/, Docs-Abgleich mit claude.ai (Abholen vor Schreiben)
scripts/inbox_wache.py     Inbox-Wache für interaktive Sitzungen (#79), nur Standardlib:
                           fragt das Postfach über den MCP-Kanal ab und endet, sobald
                           NEUE Post da ist — der Assistent legt sie auf die Maschine
skills/<name>/SKILL.md     Claude-Code-Skills FÜR DIE AGENTEN (im Image unter
                           /app/skills, der Assistent verteilt sie):
                           dateiaustausch = send_file + Austausch-Ordner aus
                           Agenten- und Menschensicht; inbox-wache = Post
                           abarbeiten; wissen = Wissensspeicher (mit CLAUDE.md-Block). Ändert sich das Verhalten (app/austausch.py,
                           MCP-Tool-Signaturen), den Skill mitziehen.
agents/<name>.md           Subagenten-Bibliothek (#78), im Image unter /app/agents
Dockerfile · docker-compose.yml · entrypoint.sh · supervisord.conf · nginx/
```

## Tests je Datei (aus CLAUDE.md verschoben am 27.12.2026)

```bash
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
#                                     im Projekt-Wähler am Handy, „Wartet auf dich“, Status-Punkte, Sichtbar-Meldung)
#   tests/test_agents_browser.cjs     Agenten-Panel: Nachrichten (#33)
#   tests/test_terminal_browser.cjs   Terminal wischen/Größenwechsel (#35), Wortvorschläge
#   tests/test_keybar_browser.cjs     Tastenleiste: Hauptzeile passt aufs Handy, „⋯“-Zeile wischbar
#   tests/test_wissen_browser.cjs     Wissensspeicher-Dialog (?panel=wissen, &gast=1)
#   tests/test_stufeb_browser.cjs     Skill-Bibliothek (?panel=skills), Sammelstelle + Runden (?panel=sammelstelle)
#   tests/test_leisten_browser.cjs    Kopfleiste ☰/⏳, Teilen-Dialog (?panel=leisten), ⚡ + Strg+Leertaste (?panel=link)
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
cd backend && python -m tests.test_wissen          # Wissen: Filter, Sichtbarkeit, Suche, Doppelt, Pflege, Spiegel, MCP, Vorschlags-Lauf
cd backend && python -m tests.test_skills          # Skills: Prüfungen, ZIP/Zip-Slip, CLAUDE.md-Block, Abgleich gegen SFTP-Doppel
cd backend && python -m tests.test_runden          # Runden: sofort/sammeln, Sammelfenster, Nachtruhe, aus, Neustart, dringend
cd backend && python -m tests.test_projektstatus   # Status je Projekt: echte Bildschirme (daten_status/), Wächter-Regeln, echtes tmux
cd backend && python -m tests.test_container       # Container-Fenster: Parser, Prüfungen, sudo-Rückfall, Shell-sid
cd backend && python -m tests.test_issues_52_65    # Issues #52–#65 (Freigaben, Geheimnisse, Vorgänge, Kosten …)
cd backend && python -m tests.test_issue_67        # Zustellung in die Terminal-Sitzung (echte Bildschirm-Aufnahmen)
cd backend && python -m tests.test_issue_67_tmux   # dasselbe im Prüfstand: echtes tmux + nachgebautes Claude Code
cd backend && python -m tests.test_issues_69_76    # Issues #69–#76 (Pflege, Tagesbilanz, Erinnerungen an den Menschen, Effort, Kostendeckel)
cd backend && python -m tests.test_issues_73_80    # Issues #73–#80 (Einstellungen, Profil, Subagenten, Gesundheit, Verbrauchsmeldung, Assistent, Chat-Wahl)
cd backend && python -m tests.test_leitstand       # Leitstand (#80 B): Kanal, Tunnel, Befehlszeile, Brücke, Post-Zustellung
cd backend && python -m tests.test_issue_84        # Ordner hochladen: Pfadprüfung, Unterordner, behalten, Remote/Windows, Zustellen
```
