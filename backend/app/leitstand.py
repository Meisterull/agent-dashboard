"""Leitstand (Issue #80 B): der Chat als Fenster auf eine echte Claude-Code-Sitzung.

Statt des eingebauten Orchestrator-Loops (llm.py) antwortet im Chat eine
Claude-Code-Sitzung auf EINER festen Maschine — mit denselben Werkzeugen,
Skills und demselben Gedächtnis wie jede andere Sitzung, aber in der Rolle
des Orchestrators: ihre Aufträge kommen von `orchestrator`, Ergebnisse und
Rückfragen landen in dessen Postfach.

Bausteine:
  * Einstellung `leitstand` in settings.json: {maschine, workdir, port, post}.
    Gesetzt über `richte_ein` (prüft die Maschine per SSH, schaltet die
    Freigaben des Orchestrators ein).
  * Kanal: der MCP-Dienst öffnet einen gebundenen Kanal mit Identität
    `orchestrator` (`kanal_agent`), der Tunnel legt ihn NUR auf die
    Leitstand-Maschine (127.0.0.1:<port>, Standard 9099). Die Leitstand-Läufe
    bekommen ihn per `--strict-mcp-config` als Server `dashboard` — andere
    Sitzungen auf der Maschine behalten ihre eigene Identität.
  * Brücke (`lauf`): je Chat-Nachricht ein `claude --print` per SSH, der die
    Sitzung der Unterhaltung mit `--resume` fortsetzt (übersteht Deploys und
    SSH-Abrisse). Lesen und Dashboard-Werkzeuge sind frei, alles andere geht
    über `--permission-prompt-tool mcp__dashboard__freigabe` (#56) an den
    Menschen.

Gemessen mit Claude Code 2.1.337 (07.12.2026): die Regel `mcp__dashboard`
erlaubt alle Tools dieses Servers; `--strict-mcp-config --mcp-config` ersetzt
die registrierten Server; `--resume` setzt dieselbe Sitzung fort.
"""
from __future__ import annotations

import re
from typing import Any

from app import config
from app.mailbox import ORCHESTRATOR

PORT_STANDARD = 9099
_PFAD_RE = re.compile(r"^[^\x00\n\r]{1,400}$")


class LeitstandFehler(Exception):
    """Klartext für den Menschen."""


def einstellung(settings: dict[str, Any] | None = None) -> dict[str, Any]:
    """Wirksame Einstellung; `an` = eine Maschine ist festgelegt."""
    roh = (settings if settings is not None else config.load_settings()).get("leitstand") or {}
    try:
        port = int(roh.get("port") or PORT_STANDARD)
    except (TypeError, ValueError):
        port = PORT_STANDARD
    maschine = str(roh.get("maschine") or "")
    return {"maschine": maschine, "workdir": str(roh.get("workdir") or ""),
            "port": port, "post": roh.get("post") is not False, "an": bool(maschine)}


def kanal_agent(settings: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Der Eintrag, aus dem der MCP-Dienst den Orchestrator-Kanal baut —
    None ohne Leitstand. Alle Tools (wie der freie Kanal des Orchestrators)."""
    try:
        e = einstellung(settings)
    except Exception:  # noqa: BLE001 — kaputte settings.json schaltet nur den Leitstand ab
        return None
    if not e["an"]:
        return None
    return {"name": ORCHESTRATOR, "connection": {"type": "leitstand", "maschine": e["maschine"]}}


def tunnel_eintrag(settings: dict[str, Any] | None = None) -> tuple[str, int] | None:
    """(Maschine, Port auf der Maschine) für den Tunnel — None ohne Leitstand."""
    e = einstellung(settings)
    return (e["maschine"], e["port"]) if e["an"] else None


def mcp_url(settings: dict[str, Any] | None = None) -> str:
    return f"http://127.0.0.1:{einstellung(settings)['port']}/mcp"


def pruefe_eingabe(maschine: str, workdir: str, port: int) -> None:
    if not maschine:
        return
    agent = next((a for a in config.load_agents_full() if a.get("name") == maschine), None)
    if agent is None:
        raise LeitstandFehler(f"Die Maschine '{maschine}' gibt es nicht.")
    conn = agent.get("connection") or {}
    if conn.get("type") != "ssh" or not conn.get("host"):
        raise LeitstandFehler("Der Leitstand braucht eine SSH-Maschine — Token-Maschinen erreicht "
                              "das Dashboard nicht.")
    if not _PFAD_RE.match(workdir or ""):
        raise LeitstandFehler("Arbeitsverzeichnis fehlt.")
    if not 1024 <= int(port) <= 65535:
        raise LeitstandFehler("Port zwischen 1024 und 65535.")
    if int(port) == int(conn.get("mcp_port") or 9000):
        raise LeitstandFehler(f"Port {port} ist schon der MCP-Port der Maschine selbst — "
                              f"der Leitstand braucht einen eigenen (Standard {PORT_STANDARD}).")


async def richte_ein(maschine: str, workdir: str, port: int | None = None,
                     post: bool | None = None) -> dict[str, Any]:
    """Leitstand festlegen (leere Maschine = abschalten). Prüft auf der
    Maschine, dass es das Arbeitsverzeichnis und Claude Code gibt, und schaltet
    die Freigaben des Orchestrators ein — sonst würde jeder Schreib- oder
    Befehlsaufruf still abgelehnt."""
    import shlex

    from app import freigaben, gesundheit, remote_files

    alt = einstellung()
    port = int(port or alt["port"] or PORT_STANDARD)
    post = alt["post"] if post is None else bool(post)
    maschine = (maschine or "").strip()
    workdir = (workdir or "").strip()
    if not maschine:
        config.save_settings({"leitstand": {"maschine": "", "workdir": workdir, "port": port, "post": post}})
        return {**einstellung(), "geprueft": None}
    pruefe_eingabe(maschine, workdir, port)
    befehl = (gesundheit._FINDE
              + f'if cd {shlex.quote(workdir)} 2>/dev/null; then echo "@@ordner=$(pwd)"; '
                f'else echo "@@ordner="; fi; echo "@@claude=$CL"; '
              + 'if [ -n "$CL" ]; then echo "@@version=$("$CL" --version 2>/dev/null | head -1)"; fi')
    try:
        async with remote_files._nutze(maschine) as v:
            aus, _abgebrochen, _fehler = await remote_files._fuehre_aus(v.conn, befehl, 25)
    except Exception as exc:  # noqa: BLE001
        raise LeitstandFehler(f"Die Maschine ist nicht erreichbar: {exc}") from exc
    werte = dict(re.findall(r"@@([a-z]+)=(.*)", aus))
    if not werte.get("ordner"):
        raise LeitstandFehler(f"Das Arbeitsverzeichnis {workdir} gibt es auf {maschine} nicht.")
    if not werte.get("claude"):
        raise LeitstandFehler(f"Auf {maschine} ist Claude Code nicht zu finden.")
    config.save_settings({"leitstand": {"maschine": maschine, "workdir": werte["ordner"].strip(),
                                        "port": port, "post": post}})
    # Freigaben für die Orchestrator-Identität einschalten (Listen bleiben)
    if not freigaben.einstellung(ORCHESTRATOR)["an"]:
        freigaben.setze_einstellung(ORCHESTRATOR, an=True)
    return {**einstellung(), "geprueft": {"ordner": werte["ordner"].strip(),
                                          "claude": werte["claude"].strip(),
                                          "version": gesundheit.versions_text(werte.get("version"))}}
