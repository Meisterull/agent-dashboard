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


# --- Brücke: je Chat-Nachricht ein Claude-Code-Lauf -------------------------

MODELLE = ["opus", "sonnet", "haiku"]          # Aliase, die Claude Code kennt
STUFEN = ["low", "medium", "high", "xhigh", "max"]
ERLAUBT = "mcp__dashboard,Read,Glob,Grep"      # frei; alles andere → Freigabe
LEERLAUF_S = 20 * 60                           # > Freigabe-Frist (15 min)
WANDUHR_S = 2 * 3600
PID_ORDNER = ".agent-dashboard/leitstand"

SYSTEM = """Du bist der Leitstand des Agent-Dashboards und trittst dort als `orchestrator` auf.
Der MCP-Server `dashboard` ist dein Werkzeugkasten (list_agents, send_task, send_message, ask,
answer, inbox, mark_read, read_responses, remind, thread_status …). Deine Identität ergibt sich aus
dem Kanal — `sender` und `agent` nie angeben.
Der Mensch spricht mit dir über den Chat im Dashboard. Aufträge an andere Maschinen gibst du mit
send_task; Ergebnisse, Rückfragen und Nachrichten der Agenten landen in deinem Postfach, neue Post
wird dir auch als Nachricht zugestellt — dann mit inbox() lesen, bearbeiten, mit mark_read
abhaken. Melde nur, was wirklich zurückkam.
Auf dieser Maschine ist Lesen frei. Schreiben und Befehle braucht die Freigabe des Menschen: das
Dashboard fragt ihn, warte die Entscheidung ab und umgehe eine Ablehnung nie.
Antworte auf Deutsch und knapp: was du veranlasst hast und was noch offen ist."""


def befehl(e: dict[str, Any], lauf_id: str, sitzung: str | None = None,
           modell: str = "", stufe: str = "") -> str:
    """Die EINE Shell-Zeile für die Maschine. Der Text der Nachricht kommt
    über stdin (keine Kommandozeile, keine Quoting-Fallen); die PID landet in
    einer Datei — Abbrechen tötet den Prozess darüber, denn ohne PTY kommt
    beim Schließen des Kanals kein SIGHUP an (s. Automatik)."""
    import json as _json
    import shlex

    from app import gesundheit

    if not re.fullmatch(r"[0-9a-f]{8,64}", lauf_id):
        raise LeitstandFehler("ungültige Lauf-Kennung")
    mcp = _json.dumps({"mcpServers": {"dashboard": {"type": "http", "url": mcp_url()}}})
    teile = ["--print", "--verbose", "--output-format", "stream-json",
             "--strict-mcp-config", "--mcp-config", mcp,
             "--allowed-tools", ERLAUBT,
             "--permission-prompt-tool", "mcp__dashboard__freigabe",
             "--append-system-prompt", SYSTEM]
    if sitzung:
        if not re.fullmatch(r"[0-9a-fA-F-]{8,64}", sitzung):
            raise LeitstandFehler("ungültige Sitzungs-Kennung")
        teile += ["--resume", sitzung]
    if modell:
        if modell not in MODELLE:
            raise LeitstandFehler(f"Modell für den Leitstand: {', '.join(MODELLE)}")
        teile += ["--model", modell]
    if stufe:
        if stufe not in STUFEN:
            raise LeitstandFehler(f"Stufe für den Leitstand: {', '.join(STUFEN)}")
        teile += ["--effort", stufe]
    pid = f'"$HOME/{PID_ORDNER}/{lauf_id}.pid"'
    # Die Freigabe wartet bis zu ihrer Frist auf den Menschen; Claude Code
    # bricht ein stilles MCP-Tool sonst nach 300 s ab (gemessen 2.1.337).
    from app import freigaben
    still_ms = (int(freigaben.einstellung(ORCHESTRATOR)["timeout"]) + 120) * 1000
    # Claude-Konto (F14): das der Leitstand-Maschine laut ihren Agenten-
    # Einstellungen; fehlt es dort, bricht die Zeile mit Klartext ab
    from app import konten
    try:
        konto = konten.fuer_agent(e["maschine"])
    except konten.KontoFehler as exc:
        raise LeitstandFehler(str(exc)) from exc
    return (gesundheit._FINDE
            + 'if [ -z "$CL" ]; then echo "claude nicht gefunden" >&2; exit 3; fi; '
            + konten.pruef_shell(konto)
            + f'mkdir -p "$HOME/{PID_ORDNER}"; '
            + f'cd {shlex.quote(e["workdir"])} || exit 3; '
            + f'echo $$ > {pid}; export CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT={still_ms}; '
            + (f'export {konten.env_praefix(konto).strip()}; ' if konten.ordner(konto) else '')
            + 'exec "$CL" ' + " ".join(shlex.quote(t) for t in teile))


def kurzname(tool: str) -> str:
    return tool[len("mcp__dashboard__"):] if tool.startswith("mcp__dashboard__") else tool


def werte_ereignisse(zeilen: list[dict[str, Any]]) -> dict[str, Any]:
    """stream-json eines Laufs → Ergebnis für den Chat."""
    init = next((z for z in zeilen if z.get("type") == "system" and z.get("subtype") == "init"), {})
    result = next((z for z in reversed(zeilen) if z.get("type") == "result"), None)
    texte, aufrufe = [], []
    for z in zeilen:
        if z.get("type") != "assistant":
            continue
        for b in (z.get("message") or {}).get("content") or []:
            if b.get("type") == "text" and b.get("text"):
                texte.append(b["text"])
            elif b.get("type") == "tool_use":
                aufrufe.append({"id": b.get("id") or "", "name": kurzname(str(b.get("name") or "?")),
                                "input": b.get("input") or {}})
    aus = {"modell": init.get("model") or "", "session_id": (result or init).get("session_id") or "",
           "tool_calls": aufrufe, "assistant": bool(texte or aufrufe)}
    if result is None:
        aus.update(text="\n".join(texte), fehler="Der Lauf endete ohne Ergebnis.")
        return aus
    aus["kosten"] = result.get("total_cost_usd")
    aus["verweigert"] = [kurzname(str(d.get("tool_name"))) for d in result.get("permission_denials") or []]
    if result.get("is_error"):
        grund = result.get("result") or "; ".join(result.get("errors") or []) or result.get("subtype")
        aus.update(text="\n".join(texte), fehler=str(grund or "Fehler"))
    else:
        aus["text"] = result.get("result") or "\n".join(texte)
    return aus


async def lauf(text: str, sitzung: str | None = None, modell: str = "", stufe: str = "",
               on_tool=None, ist_abgebrochen=None, lauf_id: str | None = None,
               _erneut: bool = True) -> dict[str, Any]:
    """Eine Chat-Nachricht auf der Leitstand-Maschine bearbeiten lassen.

    Rückgabe wie `werte_ereignisse`, dazu `abgebrochen`. Scheitert `--resume`
    sofort und ohne jede Antwort (Transkript auf der Maschine weg), läuft die
    Nachricht EINMAL in einer neuen Sitzung — nie nach echter Arbeit."""
    import asyncio
    import json as _json
    import secrets
    import time

    from app import remote_files

    e = einstellung()
    if not e["an"]:
        raise LeitstandFehler("Es ist kein Leitstand eingerichtet (Einstellungen → Leitstand).")
    lauf_id = lauf_id or secrets.token_hex(8)
    zeile = befehl(e, lauf_id, sitzung, modell, stufe)
    zeilen: list[dict[str, Any]] = []
    abgebrochen = False
    fehlertext = ""
    try:
        async with remote_files._nutze(e["maschine"]) as v:
            proc = await v.conn.create_process(zeile, encoding="utf-8")
            proc.stdin.write(text)
            proc.stdin.write_eof()

            async def toete() -> None:
                try:
                    await v.conn.run(f'kill -TERM "$(cat "$HOME/{PID_ORDNER}/{lauf_id}.pid")" 2>/dev/null; '
                                     f'rm -f "$HOME/{PID_ORDNER}/{lauf_id}.pid"', check=False, timeout=15)
                except Exception:  # noqa: BLE001
                    pass

            start = letzte = time.monotonic()
            while True:
                if ist_abgebrochen is not None and ist_abgebrochen():
                    abgebrochen = True
                    await toete()
                    break
                try:
                    roh = await asyncio.wait_for(proc.stdout.readline(), timeout=0.5)
                except asyncio.TimeoutError:
                    jetzt = time.monotonic()
                    if jetzt - letzte > LEERLAUF_S or jetzt - start > WANDUHR_S:
                        fehlertext = "Der Lauf wurde angehalten (zu lange ohne Lebenszeichen)."
                        await toete()
                        break
                    continue
                if not roh:
                    break
                letzte = time.monotonic()
                try:
                    z = _json.loads(roh)
                except ValueError:
                    continue
                if not isinstance(z, dict):
                    continue
                zeilen.append(z)
                if z.get("type") == "assistant" and on_tool is not None:
                    for b in (z.get("message") or {}).get("content") or []:
                        if b.get("type") == "tool_use":
                            await on_tool(kurzname(str(b.get("name") or "?")))
            try:
                await asyncio.wait_for(proc.wait(), timeout=10)
            except Exception:  # noqa: BLE001
                pass
            if not zeilen:
                try:
                    fehlertext = fehlertext or (await asyncio.wait_for(proc.stderr.read(), 5) or "").strip()[-500:]
                except Exception:  # noqa: BLE001
                    pass
            try:
                await v.conn.run(f'rm -f "$HOME/{PID_ORDNER}/{lauf_id}.pid"', check=False, timeout=10)
            except Exception:  # noqa: BLE001
                pass
    except LeitstandFehler:
        raise
    except Exception as exc:  # noqa: BLE001
        raise LeitstandFehler(f"Die Leitstand-Maschine ist nicht erreichbar: {exc}") from exc
    aus = werte_ereignisse(zeilen)
    aus["abgebrochen"] = abgebrochen
    if fehlertext and not zeilen:
        aus["fehler"] = fehlertext
    if (sitzung and _erneut and not abgebrochen and aus.get("fehler") and not aus["assistant"]):
        neu = await lauf(text, None, modell, stufe, on_tool, ist_abgebrochen, None, _erneut=False)
        neu["neu_begonnen"] = True
        return neu
    return aus


# --- Neue Post von selbst zustellen ------------------------------------------
# Neues im Orchestrator-Postfach (Ergebnisse, Rückfragen, Nachrichten der
# Agenten) geht gebündelt als nächste Nachricht an die zuletzt benutzte
# Leitstand-Unterhaltung — nie während dort ein Lauf läuft, höchstens
# ZUSTELL_MAX_JE_STUNDE-mal je Stunde (Muster Weckruf, #36).
ZUSTELL_MAX_JE_STUNDE = 6
POST_DATEI = ".leitstand_post.json"
_BEZEICHNUNG = {"task": "Auftrag", "message": "Nachricht", "question": "Rückfrage",
                "answer": "Antwort", "response": "Ergebnis"}


def _post_stand(root) -> dict[str, Any]:
    import json as _json
    from pathlib import Path
    try:
        d = _json.loads((Path(root) / ORCHESTRATOR / POST_DATEI).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _post_merken(root, stand: dict[str, Any]) -> None:
    from pathlib import Path

    from app.mailbox import atomic_write_json
    ordner = Path(root) / ORCHESTRATOR
    ordner.mkdir(parents=True, exist_ok=True)
    # Deckel nur für Ids, die NICHT mehr in der Inbox liegen — sonst galten
    # bei über 2000 Einträgen die ältesten wieder als neu (Bug-Hunt 14.12.)
    from app.mailbox import Mailbox
    da = {e.get("id") for e in Mailbox(root, ORCHESTRATOR).read_inbox()}
    gemeldet = list(dict.fromkeys(stand.get("gemeldet") or []))
    weg = set([i for i in gemeldet if i not in da][-2000:])
    stand["gemeldet"] = [i for i in gemeldet if i in da or i in weg]
    atomic_write_json(ordner / POST_DATEI, stand)


def neue_post(root, beim_ersten_mal_nur_merken: bool = True) -> list[dict[str, Any]]:
    """Was im Orchestrator-Postfach liegt und noch nie zugestellt wurde.
    System-Notizen (`weckt: false`) und Erinnerungs-Kopien zählen nicht.
    Beim allerersten Blick wird der Bestand nur gemerkt — eingeschaltet
    wird für NEUE Post, nicht für alles, was seit Wochen liegt."""
    from app.mailbox import Mailbox
    stand = _post_stand(root)
    eintraege = [e for e in Mailbox(root, ORCHESTRATOR).read_inbox()
                 if e.get("id") and e.get("weckt") is not False and not e.get("erinnerung_mensch")]
    if "gemeldet" not in stand and beim_ersten_mal_nur_merken:
        _post_merken(root, {**stand, "gemeldet": [e["id"] for e in eintraege]})
        return []
    bekannt = set(stand.get("gemeldet") or [])
    neu = [e for e in eintraege if e["id"] not in bekannt]
    return sorted(neu, key=lambda e: (str(e.get("created_at") or ""), e["id"]))   # nach Eingang


def darf_zustellen(root, jetzt: float | None = None) -> bool:
    import time
    jetzt = time.time() if jetzt is None else jetzt
    return sum(1 for z in _post_stand(root).get("zustellungen") or []
               if jetzt - float(z) < 3600) < ZUSTELL_MAX_JE_STUNDE


def zugestellt(root, eintraege: list[dict[str, Any]], jetzt: float | None = None) -> None:
    import time
    jetzt = time.time() if jetzt is None else jetzt
    stand = _post_stand(root)
    stand["gemeldet"] = list(stand.get("gemeldet") or []) + [e["id"] for e in eintraege]
    stand["zustellungen"] = [z for z in stand.get("zustellungen") or [] if jetzt - float(z) < 3600] + [jetzt]
    _post_merken(root, stand)


def post_text(eintraege: list[dict[str, Any]]) -> str:
    """Die Nachricht an die Sitzung: knapp, mit ID und Absender — den Rest
    holt sie mit inbox()."""
    zeilen = [f"📬 Neue Post im Orchestrator-Postfach ({len(eintraege)}):"]
    for e in eintraege[:15]:
        text = " ".join(str(e.get("text") or e.get("result") or e.get("instruction")
                            or e.get("question") or "").split())
        zeilen.append(f"- {_BEZEICHNUNG.get(str(e.get('kind') or 'message'), e.get('kind'))} "
                      f"{e['id']} von {e.get('sender') or '?'}: {text[:160]}")
    if len(eintraege) > 15:
        zeilen.append(f"- … und {len(eintraege) - 15} weitere")
    zeilen.append("Lies sie mit inbox(), bearbeite sie und hake Erledigtes mit mark_read ab. "
                  "Sag mir kurz, was angekommen ist und was du veranlasst hast.")
    return "\n".join(zeilen)
