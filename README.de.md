# Agent Dashboard

**Dirigiere deine Claude-Code-Agenten von überall — selbst gehosteter
Leitstand in einem einzigen Container, orchestriert von Claude oder einem
komplett lokalen LLM.**

English version: **[README.md](README.md)** · Lizenz: **AGPL-3.0**

<!-- TODO: 30-Sekunden-Demo aufnehmen (Handy-Ansicht: Chat → Task landet beim
     Agenten → Ergebnis kommt zurück), als docs/demo.gif ablegen, dann:
<p align="center"><img src="docs/demo.gif" alt="Agent-Dashboard-Demo" width="720"></p>
-->

Du chattest im Browser mit einem Orchestrator-LLM. Es plant — und delegiert
echte Arbeit an **Claude Code auf deinen eigenen Rechnern**: Desktop,
Build-Kiste, das Notebook im anderen Zimmer. Ergebnisse, Rückfragen und
Fortschritt laufen in einem Dashboard zusammen, das auf dem Handy genauso gut
funktioniert wie am Schreibtisch. Kein SaaS, keine Telemetrie, ein gehärteter
Docker-Container auf deinem eigenen Server.

## Highlights

Eine ausführliche Tour, Funktion für Funktion, steht in **[docs/FUNKTIONEN.md](docs/FUNKTIONEN.md)**.

### Orchestrierung und Agenten

- **Orchestrator-Chat**: Ein LLM plant Aufgaben und delegiert sie über
  MCP-Tools. Das geht mit der **Claude-API** oder mit **jedem tool-fähigen
  Ollama-Modell** (komplett lokal, ohne API-Key). Modell und Reasoning-Stufe
  wählst du je Unterhaltung, und jede Antwort nennt, womit sie entstand.
  Dateien und ganze Ordner lassen sich anhängen.
- **Leitstand (optional)**: Eine echte Claude-Code-Sitzung auf einem deiner
  Rechner antwortet im Chat als Orchestrator. Ihre Freigabe-Fragen erscheinen
  direkt im Chat, und neue Post an den Orchestrator wird ihr gebündelt
  zugestellt.
- **Datei-Mailbox als Transport**: Jeder Task und jede Antwort ist eine
  schlichte JSON-Datei in `inbox/`/`outbox/`. Das ist robust, offline-tolerant
  und atomar, und du kannst es mit `cat` debuggen.
- **Agenten reden miteinander**: Tasks, Nachrichten, Rückfragen und Antworten
  laufen zwischen Agenten hin und her. Ergebnisse gehen an den Auftraggeber
  zurück. Zusammengehörige Tasks über mehrere Agenten bilden einen *Vorgang*
  mit gemeinsamem Stand.
- **Agenten dürfen nachfragen**: Ein Worker, der eine Klärung braucht, parkt
  seinen Task. Du antwortest im Banner (oder per Push), und der Task läuft
  mit deiner Antwort im Kontext weiter.
- **Automatikmodus**: Je Agent hält das Dashboard einen Watcher auf dem
  entfernten Rechner am Laufen, der die Inbox selbstständig abarbeitet.
  - Folgeaufgaben setzen dieselbe Claude-Sitzung fort, statt bei null zu
    beginnen.
  - Für jeden Lauf gelten eine Leerlauf- und eine Gesamt-Zeitgrenze.
  - Auf Wunsch wecken auch Nachrichten den Agenten, nicht nur Tasks.
  - Ein globaler Not-Aus stoppt alles auf einmal.
- **Rollen und geplante Tasks**: Rollen wie ein lesendes `review` legst du
  zentral an (Prompt, Teilmenge der Rechte, Modell, Effort). Eine Rolle kann
  Rechte nur einschränken, nie erweitern. Dazu einmalige („um 22 Uhr“) und
  wiederkehrende Pläne („werktags 7:00“); verpasste Termine verfallen, außer
  Nachholen ist eingeschaltet.
- **Agenten-Einstellungen in der Oberfläche**: Modell, Reasoning-Stufe,
  Berechtigungen, Kostendeckel, Subagenten-Regel, Zeitgrenzen und mehr je
  Agent. Jede Änderung wird geprüft und mit Verlauf und Zurückrollen
  gespeichert. Du musst `agents.yaml` nicht von Hand bearbeiten, und es
  braucht keinen Neustart.
- **Mehrere Claude-Konten**: Du legst Konten an (`CLAUDE_CONFIG_DIR`) und
  wählst eines je Agent und je Projekt. Der Einrichtungs-Assistent bereitet
  den Ordner vor, angemeldet wird einmal im Terminal. Es gibt keinen
  automatischen Wechsel.
- **Agenten ohne SSH**: Rechner hinter NAT (etwa ein Windows-Notebook) melden
  sich per Token über HTTPS statt über einen Tunnel an. Dateien tauschen sie
  dann per Link aus.

### Handbetrieb in Claude Code

- **Interaktive Sitzungen, betreut**: Du arbeitest von Hand in Claude Code,
  während eine Inbox-Wache auf neue Post wartet.
  - Das Dashboard zeigt Größe und Alter der Sitzung je Rechner.
  - Es hält lange Tasks am Leben.
  - Ist eine Sitzung zu groß geworden, startet es eine frische, nie während
    du tippst.
- **Zustellung in die Sitzung**: Automatik-Tasks können in das offene
  Projekt-Terminal getippt werden, statt headless zu laufen. Du siehst sie
  arbeiten, und der Verbrauch wird trotzdem aus dem Transkript gezählt.
- **Verbrauch der interaktiven Sitzungen**: Die eigene Telemetrie von Claude
  Code kommt je Rechner und je Konto an. Gespeichert werden nur Zahlen, nie
  Mail-Adressen oder Konto-IDs.

### Terminal, auch fürs Handy gemacht

- **Echte SSH-Terminals im Browser**: Tabs je Host und mehrere Terminals je
  Verbindung.
  - Sitzungen überleben Verbindungsabbrüche; du kannst später wieder
    andocken, auch von einem anderen Gerät.
  - Bis zu vier Terminal-Fenster nebeneinander.
- **Projekt-Terminals**: Je Verbindung eine Projektliste (Pfad und
  Startbefehl, Standard `claude --continue`). Ein Tipp öffnet eine dauerhafte
  tmux-Sitzung im Projektordner. Sie übersteht auch Neustarts des Dashboards.
- **Touch, das funktioniert**:
  - Wischen scrollt mit Schwung, im Tempo, das du je Gerät wählst (1–4×).
  - Ein langer Druck kopiert Zeile oder Absatz.
  - Die Bildschirmtastatur ändert die Terminalgröße nicht.
  - Wortvorschläge kommen ohne Doppelung an.
  - Ein Maus-Schalter wechselt zwischen „App“ (tmux/Claude Code) und
    „Markieren“.
  - Die Tastenleiste hat Esc, Tab, Strg und Pfeile, und eine mitgelieferte
    Schrift kennt die Symbole von Claude Code.
- **Uploads ins Terminal**: Dateien oder Ordner aufs Terminal ziehen (oder
  einfügen). Sie landen in einem Eingangsordner auf dem Rechner, und ihr Pfad
  wird dir eingetippt.
- **Container-Fenster**: Docker- und Proxmox-Container je Rechner, *nur
  lesend*: Liste, Logs, Dateien, dazu eine Shell per Tipp.

### Dateien

- **Datei-Browser für den Workspace und jeden SSH-Rechner**: ein Editor, der
  UTF-16/cp1252 beibehält, gestreamter Upload (Grenze standardmäßig 5 GB),
  Download, Umbenennen, Löschen und Suche nach Name oder Inhalt.
- **Ordner rein und raus**: Ganze Ordner per Drag & Drop oder Auswahl
  hochladen. Gibt es den Ordner schon, fragt das Dashboard nach
  zusammenführen, behalten oder umbenennen. Jeden Ordner kannst du als ZIP
  herunterladen, gestreamt schon beim Packen.
- **Dateiaustausch zwischen Rechnern**: Je Rechner lässt sich ein
  Austausch-Ordner einschalten. Agenten (`send_file`) und du (Datei-Panel)
  legen Dateien in den Ordner eines anderen Rechners. Das Dashboard kopiert
  per SFTP von Platte zu Platte, Binäres und Großes läuft also nie durch
  einen LLM-Kontext.

### Im Blick behalten

- **Agenten-Monitor**: Tasks, Ergebnisse, Nachrichten und Rückfragen je
  Agent, live aktualisiert. Er zeigt, wer einen Task beansprucht hat und wie
  lange es schon still ist.
- **Ereignis-Log je Agent**: Läufe, Sitzungswechsel, verweigerte Werkzeuge,
  Zeitüberschreitungen und Rückreihungen. Routine-Einträge lassen sich
  ausblenden.
- **Gesundheits-Übersicht**: Eine Zeile je Rechner mit Claude-Code-Version,
  Anmeldung je Konto, MCP, wer die Inbox liest, offener Post und
  Sitzungsgröße.
- **Verbrauch und Kosten**: Je Agent und je Konto, für heute und die
  rollenden 5 Stunden.
  - Ein Tagesdeckel sperrt neue Automatik-Läufe und fragt dich vorher.
  - Ein harter Deckel je Lauf ist möglich.
- **Push-Meldungen** (Web Push, auch auf Android und iOS als Home-Bildschirm-
  App), wo sinnvoll mit Knöpfen:
  - Rückfragen an dich, Ergebnisse und Nachrichten;
  - Freigabe-Anfragen aus Automatik-Läufen;
  - Post, die niemand abholt;
  - Erinnerungen;
  - auf Wunsch ein Tagesbericht.
- **Erinnerungen**: Agenten (und der Orchestrator) können sich selbst oder
  dich erinnern. Deine erscheinen als Banner mit *erledigt / später /
  morgen*.

### Arbeitsfläche und Einrichtung

- **Arbeitsflächen-Ansichten**: Chat, Dateien, Terminals, Agenten-Monitor
  und externe Web-Apps (über den Proxy, z. B. noVNC) frei anordnen. Fenster
  je Gerät ein- und ausblenden und Anordnungen unter Namen speichern.
- **Einrichtungs-Assistent**: Er bringt einen neuen Rechner in sechs
  wiederholbaren Schritten ans Netz: Schlüssel, Host-Key bestätigen, MCP,
  Skills, Konten und eine Probe.
- **Geheimnisse**: Sie liegen verschlüsselt im Container und gehen als
  Umgebungsvariablen an Claude Code. In allem, was zurückkommt, werden sie
  geschwärzt.
- **Konfigurierbare Integrationen**: Benannte HTTP-APIs (Ticketsystem, ERP,
  Hausautomation, …) hängst du per YAML-Datei als aufrufbare Tools an, ganz
  ohne Code.
- **Kleine Annehmlichkeiten**:
  - Oberfläche auf Deutsch und Englisch;
  - der Hinweis „Neue Fassung, neu laden“ nach einem Deploy;
  - Bildschirm wachhalten je Gerät.
- **Ein gehärteter Container**: nginx, FastAPI und der MCP-Server laufen
  unter supervisord.
  - nicht als root, mit `cap_drop: ALL` und ohne `docker.sock`;
  - Dateizugriffe sicher gegen Path-Traversal;
  - Host-Key-Pinning;
  - passwortgeschützte Oberfläche.

## So funktioniert es

```
Browser / Handy
      │ HTTPS
      ▼
┌──────────────────────────────┐
│  ein Container               │
│  nginx → FastAPI → MCP-Tools │   Orchestrator-LLM (Claude oder Ollama)
└──────────────┬───────────────┘
               ▼
   /workspace/mailboxes/<agent>/     inbox/*.json · outbox/*.json
               ▲
               │ SSH-Tunnel oder Token-HTTPS
┌──────────────┴───────────────┐
│  deine Rechner               │
│  agent_watcher.py            │   zieht Tasks → startet Claude Code → antwortet
└──────────────────────────────┘
```

Der Orchestrator führt auf deinen Rechnern **keinen Code** aus — er schreibt
nur Aufgaben. Ein kleiner Watcher (reine Python-**Standardbibliothek**, nichts
zu installieren) beansprucht jeden Task atomar, startet Claude Code und
schreibt das Ergebnis zurück.

## Schnellstart

```bash
git clone https://github.com/Meisterull/agent-dashboard && cd agent-dashboard
cp .env.example .env
# Provider in .env wählen:
#   ORCH_PROVIDER=anthropic  + ANTHROPIC_API_KEY=sk-ant-...     (Claude)
#   ORCH_PROVIDER=ollama     + OLLAMA_BASE_URL=...              (lokal, kein Key)
docker compose up --build
# → https://localhost:8443
```

Einen Rechner als Agent anschließen (Trockenlauf, ohne echtes Claude):

```bash
python3 scripts/agent_watcher.py --agent frontend \
  --root /pfad/zum/workspace/mailboxes --dry-run
```

Schritt-für-Schritt-Anleitung, Remote-Agenten und Troubleshooting:
**[START.md](START.md)**.

## Dokumentation

| Dokument | Inhalt |
|---|---|
| [START.md](START.md) | Setup Schritt für Schritt: `.env`, Konfig, erster Lauf, Remote-Agenten |
| [docs/FUNKTIONEN.md](docs/FUNKTIONEN.md) | was das Dashboard kann — jede Funktion, wo sie steckt |
| [docs/REFERENZ.md](docs/REFERENZ.md) | vollständige Architektur- und API-Referenz |
| [PROJECT.md](PROJECT.md) | Designentscheidungen und Projektgeschichte |
| [skills/](skills/) | Claude-Code-Skills für die Agenten-PCs (z. B. `dateiaustausch`: wie `send_file` und die Austausch-Ordner funktionieren) — installiert von `scripts/setup_agent_pc.sh` |

## Sicherheitsmodell in einem Absatz

Secrets liegen nur in `.env`/Docker-Secrets und erreichen nie das Frontend.
Jeder Workspace-Zugriff wird aufgelöst und gegen die Workspace-Wurzel geprüft.
Die Mailbox schreibt `tmp` + `fsync` + `os.replace` — keine halb geschriebenen
Tasks; ein `.processing/`-Claim verhindert doppeltes Abholen. Die Identität
eines Agenten hängt am Transportkanal (eigener Port oder Token je Agent,
Prüfung in konstanter Zeit, Sperre nach wiederholten Fehlversuchen) — kein
Aufrufer kann sich per Parameter als ein anderer Agent ausgeben.

## Lizenz

[AGPL-3.0](LICENSE). Bau gern darauf auf — aber halt es offen.
