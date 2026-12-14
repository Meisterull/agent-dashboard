"""Rollen für Task-Läufe (Dashboard-Paket, Stufe 1).

Eine Rolle ist eine Markdown-Datei unter DATA_CONFIG_DIR/rollen/<name>.md:
YAML-Frontmatter (beschreibung, optional permission_mode/allowed_tools),
darunter der Rollen-Prompt, den der Watcher per --append-system-prompt an
den Claude-Lauf hängt.

AUFGELÖST WIRD SERVERSEITIG beim send_task: Prompt und Rechte werden in den
Task-Envelope eingebettet (rolle/rollen_prompt/rollen_permission_mode/
rollen_tools). So bekommen BEIDE Watcher-Transporte (MCP-claim wie
Datei-Mailbox) dieselben Felder, der Watcher bleibt dumm, und die Rolle ist
zum Sendezeitpunkt eingefroren — eine später editierte Rollen-Datei ändert
keinen bereits eingereihten Task.

RECHTE-SEMANTIK (bewusste Entscheidung, 02.09.2026): Eine Rolle kann die
Rechte des Agenten (agents.yaml) nur EINSCHRÄNKEN, nie erweitern — die
Schnittmenge rechnet der Watcher (wirksame_rechte in agent_watcher.py),
denn nur er kennt seine Prozess-Defaults. Hier werden die Rollen-Werte
lediglich unverändert eingebettet.
"""
from __future__ import annotations

import re
from typing import Any

from app.config import DATA_CONFIG_DIR, _atomic_write_text

ROLLEN_DIR = DATA_CONFIG_DIR / "rollen"

# Rollennamen landen als Dateiname und im Envelope — dieselbe Strenge wie
# bei Agentennamen (Path-Traversal), zusätzlich klein gehalten, damit
# "Review" und "review" nicht zwei Rollen werden.
ROLLEN_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")

_FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.DOTALL)


class RollenFehler(ValueError):
    """Unbekannte Rolle oder ungültige Rollen-Datei — mit Klartext."""


# Modellname für `claude --model` (Issue #62) — wie MODEL_RE im Watcher.
MODEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
# Reasoning-Stufe für `claude --effort` (Issue #72) — wie EFFORT_STUFEN im
# Watcher. Feste Liste: nichts Freies erreicht die Kommandozeile.
EFFORT_STUFEN = ("low", "medium", "high", "xhigh", "max")


def effort_ok(stufe: Any) -> str | None:
    stufe = str(stufe or "").strip().lower()
    return stufe if stufe in EFFORT_STUFEN else None


def effort_liste(roh: Any) -> list[str]:
    """`effort_erlaubt` aus agents.yaml (Liste oder Komma-Text) → gültige Stufen."""
    if isinstance(roh, str):
        roh = roh.split(",")
    return [e for e in (effort_ok(x) for x in (roh or [])) if e]


# Rollen-Vorlagen (Issue #72): im Echtbetrieb gab es keine einzige Rolle,
# auch weil man nicht wusste, womit anfangen. Vorschläge für den Dialog
# („aus Vorlage anlegen") — nichts davon ist von selbst aktiv.
VORLAGEN: list[dict[str, str]] = [
    {"name": "routine", "model": "sonnet", "effort": "medium",
     "beschreibung": "Nachläufe, Rückmeldungen, kleine Korrekturen",
     "prompt": "Du erledigst eine Routineaufgabe: knapp, ohne Umbauten am Rand. "
               "Ändere nur, was der Auftrag verlangt, und melde kurz, was du getan hast."},
    {"name": "entwicklung", "model": "opus", "effort": "high",
     "beschreibung": "Features und Bugfixes",
     "prompt": "Du setzt ein Feature um oder behebst einen Fehler. Lies erst den "
               "betroffenen Code, halte dich an die Muster des Projekts, und prüfe das "
               "Ergebnis mit den vorhandenen Tests, bevor du fertig meldest."},
    {"name": "knifflig", "model": "opus", "effort": "max",
     "beschreibung": "Fehlersuche und Architektur",
     "prompt": "Du untersuchst ein schwieriges Problem. Sammle Belege, bevor du eine "
               "Ursache nennst; nenne Annahmen als Annahmen. Ändere nichts, was du "
               "nicht begründen kannst."},
    {"name": "doku", "model": "sonnet", "effort": "low",
     "beschreibung": "Doku und Zusammenfassungen",
     "prompt": "Du schreibst Dokumentation oder fasst zusammen. Am Code änderst du "
               "nichts. Schreibe für jemanden, der den Vorgang nicht kennt."},
]


def vorlage_text(vorlage: dict[str, str]) -> str:
    """Dateitext einer Vorlage — dasselbe Format wie eine gespeicherte Rolle."""
    return (f"---\nbeschreibung: {vorlage['beschreibung']}\n"
            f"model: {vorlage['model']}\neffort: {vorlage['effort']}\n---\n"
            f"{vorlage['prompt']}\n")


def _parse(text: str) -> dict[str, Any]:
    """Frontmatter + Prompt aus dem Dateitext; tolerant, aber ehrlich.

    Ohne Frontmatter ist die ganze Datei der Prompt (Rolle ohne
    Rechte-Wirkung). Kaputtes YAML wirft RollenFehler — eine Rolle, deren
    Rechte-Angabe still ignoriert würde, wäre ein Sicherheitsproblem.
    """
    # Bug-Hunt M21: ein UTF-8-BOM (Windows-Editoren) vor dem `---` ließ das
    # Frontmatter unerkannt — die ganze Datei wurde Prompt, permission_mode/
    # allowed_tools fielen STILL weg (voller Agentenzugriff)
    text = text.lstrip("\ufeff")
    meta: dict[str, Any] = {}
    prompt = text
    m = _FRONTMATTER_RE.match(text)
    if m is None and text.lstrip().startswith("---"):
        # Review 02.09. (P0-7): Frontmatter-Beginn ohne schließendes `---`
        # hieße „alles ist Prompt" — die Rechte-Angabe würde STILL ignoriert
        # und der Lauf bekäme die vollen Agenten-Rechte. Lieber ablehnen.
        raise RollenFehler(
            "Frontmatter beginnt mit ---, wird aber nie geschlossen — "
            "Rechte-Angaben würden sonst still ignoriert")
    if m:
        try:
            import yaml  # wie in config.py: lazy, PyYAML ist im Container da

            geladen = yaml.safe_load(m.group(1)) or {}
        except Exception as exc:  # noqa: BLE001 — Klartext statt Stille
            raise RollenFehler(f"Frontmatter ist kein gültiges YAML: {exc}") from exc
        if not isinstance(geladen, dict):
            raise RollenFehler("Frontmatter muss ein YAML-Objekt sein")
        meta = geladen
        prompt = text[m.end():]
    tools = meta.get("allowed_tools")
    if isinstance(tools, str):
        tools = [t.strip() for t in tools.split(",") if t.strip()]
    elif isinstance(tools, (list, tuple)):
        tools = [str(t).strip() for t in tools if str(t).strip()]
    elif tools is not None:
        raise RollenFehler("allowed_tools muss Liste oder Komma-Text sein")
    mode = meta.get("permission_mode")
    if mode is not None and not isinstance(mode, str):
        raise RollenFehler("permission_mode muss ein Text sein")
    model = meta.get("model")
    if model is not None and not (isinstance(model, str) and MODEL_RE.fullmatch(model.strip())):
        raise RollenFehler("model muss ein Modellname sein (z.B. sonnet, opus)")
    effort = meta.get("effort")
    if effort is not None and not effort_ok(effort):
        raise RollenFehler(f"effort muss eine dieser Stufen sein: {', '.join(EFFORT_STUFEN)}")
    return {
        "beschreibung": str(meta.get("beschreibung") or "").strip(),
        "model": model.strip() if model else None,
        "effort": effort_ok(effort),
        "permission_mode": mode,
        "allowed_tools": tools,
        "prompt": prompt.strip(),
    }


def _pfad(name: str):
    if not ROLLEN_NAME_RE.fullmatch(name or ""):
        raise RollenFehler(
            f"ungültiger Rollenname: {name!r} (erlaubt: kleinbuchstaben, "
            f"ziffern, - und _)"
        )
    return ROLLEN_DIR / f"{name}.md"


def liste_rollen() -> list[dict[str, Any]]:
    """Alle Rollen (Name + Metadaten, ohne Prompt-Volltext) — fürs UI und
    als Fehlermeldungs-Futter. Kaputte Dateien erscheinen mit `fehler`,
    statt still zu fehlen — sonst sucht man eine 'verschwundene' Rolle."""
    out: list[dict[str, Any]] = []
    if not ROLLEN_DIR.is_dir():
        return out
    for p in sorted(ROLLEN_DIR.glob("*.md")):
        name = p.stem
        if not ROLLEN_NAME_RE.fullmatch(name):
            continue
        eintrag: dict[str, Any] = {"name": name}
        try:
            geparst = _parse(p.read_text(encoding="utf-8"))
            eintrag.update(
                beschreibung=geparst["beschreibung"],
                permission_mode=geparst["permission_mode"],
                model=geparst["model"],
                effort=geparst["effort"],
                allowed_tools=geparst["allowed_tools"],
                hat_prompt=bool(geparst["prompt"]),
            )
        except (OSError, RollenFehler) as exc:
            eintrag["fehler"] = str(exc)
        out.append(eintrag)
    return out


def roher_text(name: str) -> str | None:
    """Dateitext einer Rolle (fürs Bearbeiten im Dialog); None wenn fehlt."""
    p = _pfad(name)
    try:
        return p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None


def lade_rolle(name: str) -> dict[str, Any] | None:
    p = _pfad(name)
    try:
        text = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    return {"name": name, **_parse(text)}


def rolle_fuer_task(name: str) -> dict[str, Any]:
    """Die Felder, die send_task in den Envelope einbettet.

    Unbekannte Rolle wirft mit der Liste der verfügbaren — derselbe Schutz
    wie bei unbekannten Agenten: ein Tippfehler des LLM darf keinen Task
    ohne die gemeinte Rolle losschicken.
    """
    rolle = lade_rolle(name)
    if rolle is None:
        verfuegbar = ", ".join(r["name"] for r in liste_rollen()) or "(keine)"
        raise RollenFehler(f"unbekannte Rolle {name!r} — verfügbar: {verfuegbar}")
    return {
        "rolle": name,
        "rollen_prompt": rolle["prompt"] or None,
        "rollen_permission_mode": rolle["permission_mode"],
        "rollen_tools": rolle["allowed_tools"],
        "rollen_model": rolle.get("model"),
        "rollen_effort": rolle.get("effort"),
    }


def speichere_rolle(name: str, text: str) -> dict[str, Any]:
    """Rollen-Datei schreiben (atomar) — vorher parsen, damit kaputtes
    Frontmatter beim Speichern auffällt und nicht erst beim Delegieren."""
    p = _pfad(name)
    _parse(text)  # wirft RollenFehler bei kaputtem Kopf
    ROLLEN_DIR.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(p, text)
    return {"name": name, **_parse(text)}


def loesche_rolle(name: str) -> bool:
    p = _pfad(name)
    try:
        p.unlink()
        return True
    except FileNotFoundError:
        return False
