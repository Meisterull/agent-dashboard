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
