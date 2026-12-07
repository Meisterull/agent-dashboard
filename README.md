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

- **Orchestrator chat** — an LLM plans tasks and delegates them via MCP tools.
  Works with the **Claude API** or **any tool-capable Ollama model** (fully
  local, no API key).
- **File-mailbox transport** — every task and reply is a plain JSON file in an
  `inbox/`/`outbox/` pair: robust, offline-tolerant, atomic, and trivially
  debuggable with `cat`.
- **Agents can ask back** — a worker that needs clarification parks its task,
  you answer in a banner, the task resumes with your answer in context.
- **Usage meter** — per agent: today's and the rolling 5-hour token/cost
  consumption, read from each run's result event; an optional threshold
  pauses *scheduled* tasks above budget (an honest self-imposed brake — plan
  limits aren't queryable headlessly).
- **Scheduled tasks** — one-off ("run this at 10 pm") via a not-before field,
  and recurring plans ("weekdays 7:00, role review") managed in a dialog;
  missed slots expire by default (opt-in single catch-up), results arrive as
  push like any other task.
- **Roles for runs** — define roles like a read-only `review` centrally
  (prompt + permission subset) and attach one to any task; a role can only
  narrow an agent's permissions, never widen them.
- **Automatic mode** — per agent, the dashboard keeps a watcher running on the
  remote machine that works through its inbox on its own; follow-up tasks
  resume the same Claude session instead of starting from zero each time; a
  global emergency stop halts everything at once.
- **Interactive sessions, looked after** — work by hand in Claude Code while
  an inbox watch waits for new mail; the dashboard shows each machine's
  session size and age, keeps long tasks alive, and starts a fresh session
  when one has grown too large (never while you are typing). With "deliver
  into session", automatic tasks are typed into the open project terminal
  instead of running headless.
- **Control room** — optionally, a real Claude Code session on one of your
  machines answers in the chat as the orchestrator; its permission requests
  appear right in the chat.
- **Health overview** — one row per machine: Claude Code version, login, MCP,
  who reads the inbox, open mail, session size; setup assistant for new
  machines (keys, host key, MCP, skills, probe in one pass).
- **Agent settings in the UI** — model, reasoning effort, cost caps,
  subagent policy and more per agent, validated, with history and rollback;
  no hand-editing of `agents.yaml`, no restart.
- **Real SSH terminals in the browser** — tabs per host, several terminals per
  connection, sessions survive disconnects (reattach later, even from another
  device), swipe-scrolling that actually works on touch screens.
- **Project terminals** — a project list per connection (path + start command,
  default `claude --continue`); one tap on 📁 opens a persistent tmux session
  in the project folder with Claude Code running. It survives dashboard
  restarts and redraws cleanly on reattach.
- **File exchange between machines** — switch on an exchange folder per
  machine; agents (`send_file`) and you (file panel) drop files into another
  machine's folder. The dashboard copies disk to disk over SFTP, so binaries
  and large files never pass through an LLM context.
- **Workspace views** — arrange chat, files, terminals and the agent monitor
  freely and save named layouts.
- **Agents without SSH** — machines behind NAT (say, a Windows laptop with
  Claude Desktop) join via token-authenticated HTTPS instead of a tunnel.
- **Identity from the channel** — each agent gets its own MCP port or token;
  the server derives *who is calling* from the channel itself, and optional
  per-agent tool allowlists limit what a channel may do.
- **Config-driven integrations** — attach named HTTP APIs (ticketing, ERP,
  home automation, …) as callable tools via a YAML file, no code.
- **English and German UI** — switchable in the settings, synced across your
  devices.
- **One hardened container** — nginx + FastAPI + MCP server under supervisord:
  non-root, `cap_drop: ALL`, no `docker.sock`, path-traversal-safe file access,
  password-protected UI.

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
