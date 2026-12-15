# Agent Dashboard

**Command your Claude Code agents from anywhere — self-hosted mission control
in a single container, orchestrated by Claude or a fully local LLM.**

Deutsche Fassung: **[README.de.md](README.de.md)** · License: **AGPL-3.0**

<!-- TODO: record a 30-second demo (phone view: chat → task lands on agent →
     result comes back) and drop it in docs/demo.gif, then uncomment:
<p align="center"><img src="docs/demo.gif" alt="Agent Dashboard demo" width="720"></p>
-->

You chat with an orchestrator LLM in your browser. It plans, then delegates
real work to **Claude Code running on your own machines** — your desktop, your
build box, the laptop in the other room. Results, questions and progress flow
back into one dashboard that works just as well on a phone as on a desktop.
No SaaS, no telemetry, one hardened Docker container on your own server.

## Highlights

A complete tour, feature by feature, is in **[docs/FUNKTIONEN.md](docs/FUNKTIONEN.md)** (German).

### Orchestration and agents

- **Orchestrator chat**: an LLM plans tasks and delegates them via MCP tools.
  It works with the **Claude API** or **any tool-capable Ollama model** (fully
  local, no API key). Model and reasoning effort can be picked per
  conversation, and every answer says which ones produced it. Files and whole
  folders can be attached.
- **Control room (optional)**: a real Claude Code session on one of your
  machines answers in the chat as the orchestrator. Its permission requests
  appear right in the chat, and new mail for the orchestrator is delivered to
  it in bundles.
- **File-mailbox transport**: every task and reply is a plain JSON file in an
  `inbox/`/`outbox/` pair. It is robust, offline-tolerant and atomic, and you
  can debug it with `cat`.
- **Agents talk to each other**: tasks, messages, questions and answers
  between agents. Results flow back to whoever asked. Related tasks across
  agents form one *thread* with a shared status.
- **Agents can ask back**: a worker that needs clarification parks its task.
  You answer in a banner (or by push), and the task resumes with your answer
  in context.
- **Automatic mode**: per agent, the dashboard keeps a watcher running on the
  remote machine, and the watcher works through the inbox on its own.
  - Follow-up tasks resume the same Claude session instead of starting from
    zero.
  - Idle and wall-clock time limits apply to every run.
  - Messages can wake the agent, not only tasks.
  - A global emergency stop halts everything at once.
- **Roles and scheduled tasks**: central roles such as a read-only `review`
  (prompt, permission subset, model, effort); a role can only narrow an
  agent's rights, never widen them. One-off ("at 10 pm") and recurring plans
  ("weekdays 7:00"); missed slots expire unless catch-up is switched on.
- **Agent settings in the UI**: model, reasoning effort, permissions, cost
  caps, subagent policy, time limits and more per agent. Every change is
  validated and kept in a history with rollback. You never hand-edit
  `agents.yaml`, and no restart is needed.
- **Several Claude accounts**: register accounts (`CLAUDE_CONFIG_DIR`) and
  pick one per agent and per project; the setup assistant prepares the folder,
  you log in once in a terminal. No automatic switching.
- **Agents without SSH**: machines behind NAT (say, a Windows laptop) join via
  token-authenticated HTTPS instead of a tunnel, including file transfer by
  link.

### Working by hand in Claude Code

- **Interactive sessions, looked after**: you work by hand in Claude Code
  while an inbox watch waits for new mail.
  - The dashboard shows each machine's session size and age.
  - It keeps long tasks alive.
  - When a session has grown too large, it starts a fresh one, never while
    you are typing.
- **Deliver into the session**: automatic tasks can be typed into the open
  project terminal instead of running headless. You watch them run, and
  usage is still counted from the transcript.
- **Usage of interactive sessions**: Claude Code's own telemetry is received
  per machine and per account. Only the numbers are kept, never email
  addresses or account IDs.

### Terminal, made for the phone too

- **Real SSH terminals in the browser**: tabs per host and several terminals
  per connection.
  - Sessions survive disconnects; you can reattach later, even from another
    device.
  - Split the terminal area into up to four windows side by side.
- **Project terminals**: a project list per connection (path plus start
  command, default `claude --continue`). One tap opens a persistent tmux
  session in the project folder. It survives dashboard restarts.
- **Touch that works**:
  - Swiping scrolls, with momentum, at a speed you choose per device (1–4×).
  - A long press copies a line or a paragraph.
  - The on-screen keyboard does not resize the terminal.
  - Autocorrect suggestions arrive without duplicates.
  - A mouse toggle switches between "app" (tmux/Claude Code) and "select".
  - A key bar has Esc, Tab, Ctrl and arrows, and a bundled font covers
    Claude Code's symbols.
- **Uploads into the terminal**: drop files or folders onto a terminal (or
  paste them). They land in an inbox folder on that machine, and their path
  is typed for you.
- **Container window**: Docker and Proxmox containers per machine, *read
  only*: list, logs, files, and a shell with one tap.

### Files

- **File browser for the workspace and every SSH machine**: editor (keeps
  UTF-16/cp1252 encodings), streamed upload (default limit 5 GB), download,
  rename, delete, and search by name or content.
- **Folders in and out**: upload whole folders by drag & drop or picker, with
  a merge/keep/rename prompt when the folder exists. Download any folder as a
  ZIP, streamed while packing.
- **File exchange between machines**: switch on an exchange folder per
  machine. Agents (`send_file`) and you (file panel) drop files into another
  machine's folder. The dashboard copies disk to disk over SFTP, so binaries
  and large files never pass through an LLM context.

### Keeping an eye on things

- **Agent monitor**: tasks, results, messages and questions per agent, with
  live updates. It shows who claimed a task and how long it has been quiet.
- **Event log per agent**: runs, session changes, denied tools, timeouts and
  requeues. Routine entries can be filtered out.
- **Health overview**: one row per machine showing Claude Code version,
  login per account, MCP, who reads the inbox, open mail and session size.
- **Usage and costs**: per agent and per account, today and over the rolling
  5 hours.
  - A daily cost cap blocks new automatic runs and asks you first.
  - A hard per-run budget is available.
- **Push notifications** (Web Push, works on Android and iOS home-screen
  apps), with action buttons where useful:
  - questions to you, results and messages;
  - permission requests from automatic runs;
  - mail nobody picks up;
  - reminders;
  - an optional daily report.
- **Reminders**: agents (and the orchestrator) can set reminders for
  themselves or for you. Yours show as a banner with *done / later /
  tomorrow*.

### Desk and setup

- **Workspace views**: arrange chat, files, terminals, agent monitor and
  external web apps (proxied, e.g. noVNC) freely. Show or hide windows per
  device and save named layouts.
- **Setup assistant**: brings a new machine online in six repeatable steps:
  key, host-key confirmation, MCP, skills, accounts and a probe.
- **Secrets**: stored encrypted in the container and handed to Claude Code as
  environment variables. They are redacted from everything that comes back.
- **Config-driven integrations**: attach named HTTP APIs (ticketing, ERP,
  home automation, …) as callable tools via a YAML file, no code needed.
- **Small comforts**:
  - English and German UI;
  - a "new version, reload" hint after a deploy;
  - keep-the-screen-awake per device.
- **One hardened container**: nginx, FastAPI and the MCP server run under
  supervisord.
  - non-root, with `cap_drop: ALL` and no `docker.sock`;
  - path-traversal-safe file access;
  - host-key pinning;
  - password-protected UI.

## How it works

```
Browser / phone
      │ HTTPS
      ▼
┌──────────────────────────────┐
│  one container               │
│  nginx → FastAPI → MCP tools │   orchestrator LLM (Claude or Ollama)
└──────────────┬───────────────┘
               ▼
   /workspace/mailboxes/<agent>/     inbox/*.json · outbox/*.json
               ▲
               │ SSH tunnel or token HTTPS
┌──────────────┴───────────────┐
│  your machines               │
│  agent_watcher.py            │   pulls tasks → runs Claude Code → replies
└──────────────────────────────┘
```

The orchestrator never executes code on your machines — it only writes tasks.
A small watcher (Python **standard library only**, nothing to install) claims
each task atomically, runs Claude Code, and writes the result back.

## Quickstart

```bash
git clone https://github.com/Meisterull/agent-dashboard && cd agent-dashboard
cp .env.example .env
# pick a provider in .env:
#   ORCH_PROVIDER=anthropic  + ANTHROPIC_API_KEY=sk-ant-...     (Claude)
#   ORCH_PROVIDER=ollama     + OLLAMA_BASE_URL=...              (local, no key)
docker compose up --build
# → https://localhost:8443
```

Hook up a machine as an agent (dry run, no Claude needed):

```bash
python3 scripts/agent_watcher.py --agent frontend \
  --root /path/to/workspace/mailboxes --dry-run
```

Step-by-step setup, remote agents and troubleshooting: **[START.md](START.md)**.

## Documentation

| Document | Content |
|---|---|
| [START.md](START.md) | setup walkthrough: `.env`, config, first run, remote agents |
| [docs/FUNKTIONEN.md](docs/FUNKTIONEN.md) | what the dashboard can do — every feature, how to use it |
| [docs/REFERENZ.md](docs/REFERENZ.md) | full architecture and API reference |
| [PROJECT.md](PROJECT.md) | design decisions and project history |
| [skills/](skills/) | Claude Code skills for the agent machines (`dateiaustausch`: how `send_file` and the exchange folders work; `inbox-wache`: watching the inbox from an interactive session) — installed by the setup assistant in the connections dialog or by `scripts/setup_agent_pc.sh` |

The in-depth documentation is currently written in German — translations
welcome. The code and configuration are English-friendly throughout.

## Security model in one paragraph

Secrets live only in `.env`/Docker secrets and never reach the frontend. Every
workspace file access is resolved and checked against the workspace root. The
mailbox uses `tmp` + `fsync` + `os.replace`, so there are no half-written
tasks, and a `.processing/` claim prevents double pickup. Agent identity is
bound to the transport channel (per-agent port or token, constant-time check,
lockout after repeated failures) — a caller cannot impersonate another agent
by passing a parameter.

## License

[AGPL-3.0](LICENSE). Build something on top of it — just keep it open.
