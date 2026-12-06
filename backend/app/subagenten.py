"""Subagenten je Maschine erlauben oder sperren, mit festem Modell (Issue #78).

Seit 23.09.2026 galt für alle Maschinen „keine Subagenten" (Kontingent) — als
Rundschreiben in den Postfächern. Durchgesetzt wurde es nicht, und eine
Ausnahme („Suchen mit Haiku ist ok") ließ sich nicht ausdrücken.

Je Agent (Dialog „Agent bearbeiten" bzw. agents.yaml):
    subagenten: aus | bibliothek | frei      (nicht gesetzt = nichts erzwingen)
    subagenten_modell: haiku                 (Modell für ALLE Subagenten)

Mit Claude Code 2.1.337 nachgemessen:
  * `--disallowed-tools Agent` (auch `Task`) nimmt das Subagenten-Werkzeug
    ganz weg. Im Werkzeug-Verzeichnis des init-Events heißt es `Task`, im
    Aufruf `Agent` — darum sperren wir immer beide Namen.
  * `--disallowed-tools "Agent(Explore)"` sperrt EINEN Typ: der Aufruf
    scheitert mit „Agent type 'Explore' has been denied by permission rule".
    Eine Erlaubnisliste gibt es nicht (ein Verbot schlägt jede Erlaubnis) —
    „nur Bibliothek" sperrt deshalb die eingebauten Typen einzeln.
  * `--agents <json|datei>` stellt eigene Subagenten bereit.
  * `CLAUDE_CODE_SUBAGENT_MODEL=sonnet` ließ einen Subagenten unter einem
    Haiku-Hauptlauf nachweislich auf Sonnet laufen (modelUsage im result).

Die Bibliothek liegt im Repo unter `agents/<name>.md` (Format wie
~/.claude/agents/ in Claude Code). Nur Standardlib (+ PyYAML fürs Frontmatter).
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from app.rollen import MODEL_RE

MODI = ("aus", "bibliothek", "frei")
# Eingebaute Subagenten-Typen von Claude Code (Stand 2.1.337, aus dem
# init-Event). Der Watcher lernt im Betrieb weitere dazu, die eine neuere
# Version mitbringt.
EINGEBAUT = ("claude", "Explore", "general-purpose", "Plan", "statusline-setup", "web-fetch")
WERKZEUG_NAMEN = ("Agent", "Task")
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.DOTALL)


def _ordner() -> Path | None:
    for kandidat in (os.environ.get("SUBAGENTEN_DIR"), "/app/agents",
                     str(Path(__file__).resolve().parents[2] / "agents")):
        if kandidat and Path(kandidat).is_dir():
            return Path(kandidat)
    return None


def bibliothek() -> dict[str, dict[str, Any]]:
    """{name: {description, prompt, tools, model, text}} aus agents/*.md.
    Kaputte Dateien werden übersprungen — lieber ein Subagent weniger als
    eine Automatik, die an der Bibliothek scheitert."""
    ordner = _ordner()
    aus: dict[str, dict[str, Any]] = {}
    if ordner is None:
        return aus
    for pfad in sorted(ordner.glob("*.md")):
        if pfad.name == "README.md":
            continue
        try:
            text = pfad.read_text(encoding="utf-8")
            m = _FRONTMATTER_RE.match(text)
            if not m:
                continue
            import yaml
            meta = yaml.safe_load(m.group(1)) or {}
        except Exception:  # noqa: BLE001
            continue
        name = str(meta.get("name") or pfad.stem)
        modell = str(meta.get("model") or "").strip()
        werkzeuge = meta.get("tools")
        if isinstance(werkzeuge, str):
            werkzeuge = [w.strip() for w in werkzeuge.split(",") if w.strip()]
        if not _NAME_RE.fullmatch(name) or not str(meta.get("description") or "").strip():
            continue
        aus[name] = {
            "description": " ".join(str(meta["description"]).split()),
            "prompt": text[m.end():].strip(),
            "tools": [str(w) for w in (werkzeuge or [])],
            "model": modell if MODEL_RE.fullmatch(modell) else None,
            "text": text,
        }
    return aus


def als_json(bib: dict[str, dict[str, Any]] | None = None) -> str:
    """Die Bibliothek im Format von `claude --agents`."""
    bib = bibliothek() if bib is None else bib
    aus = {}
    for name, a in bib.items():
        eintrag: dict[str, Any] = {"description": a["description"], "prompt": a["prompt"]}
        if a["tools"]:
            eintrag["tools"] = a["tools"]
        if a["model"]:
            eintrag["model"] = a["model"]
        aus[name] = eintrag
    return json.dumps(aus, ensure_ascii=False, indent=2)


def modus_ok(wert: Any) -> str | None:
    wert = str(wert or "").strip().lower()
    return wert if wert in MODI else None


def verbote(modus: str | None, eingebaut: tuple[str, ...] | list[str] = EINGEBAUT) -> list[str]:
    """Einträge für `--disallowed-tools` bzw. `permissions.deny`."""
    if modus == "aus":
        return list(WERKZEUG_NAMEN)
    if modus == "bibliothek":
        return [f"Agent({typ})" for typ in eingebaut]
    return []


def ist_unsere_regel(eintrag: Any) -> bool:
    """Ein deny-Eintrag, den DIESES Modul verwaltet: das Subagenten-Werkzeug
    ganz oder ein eingebauter Typ. Alles andere in der Liste gehört dem Menschen."""
    text = str(eintrag)
    if text in WERKZEUG_NAMEN:
        return True
    m = re.fullmatch(r"(?:Agent|Task)\((.+)\)", text)
    return bool(m and m.group(1) in EINGEBAUT)


def deny_liste(alt: list[Any] | None, modus: str | None) -> list[Any]:
    """`permissions.deny` einer Maschine für den Modus: fremde Einträge
    bleiben in ihrer Reihenfolge, unsere werden passend ersetzt."""
    return [e for e in (alt or []) if not ist_unsere_regel(e)] + verbote(modus)
