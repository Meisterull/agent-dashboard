# Subagenten-Bibliothek (Issue #78)

Subagenten, die das Dashboard den Agenten-Maschinen bereitstellt — bewusst
wenige, mit festem (günstigem) Modell und nur lesenden Werkzeugen. Format wie
`~/.claude/agents/<name>.md` in Claude Code: Frontmatter (`name`,
`description`, `tools`, `model`), darunter der Prompt.

Ob eine Maschine Subagenten nutzen darf, steht in ihren Einstellungen
(Dashboard → ⚙ am Agenten → Rechte → „Subagenten"):

- **aus** — das Subagenten-Werkzeug ist gesperrt.
- **nur Bibliothek** — nur die Subagenten aus diesem Ordner.
- **frei** — alle; die Bibliothek steht zusätzlich bereit.

Verteilt werden sie von selbst: an Automatik-Läufe als `--agents`-Datei, an
interaktive Sitzungen nach `~/.claude/agents/` (Schalter „auf die Maschine
schreiben" bzw. `scripts/setup_agent_pc.sh`).
