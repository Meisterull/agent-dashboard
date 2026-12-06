#!/usr/bin/env python3
"""Inbox-Wache für interaktive Claude-Code-Sitzungen (Issue #79) — nur Standardlib.

Eine Sitzung, an der ein Mensch arbeitet, sieht ihr Dashboard-Postfach nur,
wenn sie nachschaut. Die Wache schaut für sie nach: sie fragt das Postfach
alle zwei Minuten ab und ENDET, sobald neue Post da ist — mit einer kurzen
Liste auf stdout. Gestartet wird sie von der Sitzung im Hintergrund; ihr Ende
weckt die Sitzung, die die Post bearbeitet und die Wache danach neu startet
(so steht es im Skill `inbox-wache`).

    python3 ~/.agent-dashboard/inbox_wache.py --model opus --effort high --project <ordner>

  * Jede Abfrage ist ein normales `inbox()` über den MCP-Kanal der Maschine —
    für das Dashboard ist das ein Lebenszeichen („hier liest eine Sitzung").
  * Gemeldet wird nur NEUE Post: was schon einmal gemeldet wurde, steht in
    ~/.agent-dashboard/inbox_wache.gemeldet.json. Eine Rückfrage, die noch
    auf Antwort wartet, weckt die Sitzung also nicht alle zwei Minuten.
    `--alles` meldet den ganzen Bestand (einmal, beim Start).
  * Beim Start meldet die Wache dem Dashboard, womit die Sitzung läuft
    (`session_status`, Issue #75) — soweit `--model`/`--effort` angegeben sind.
  * Verbindungsfehler (Tunnel kurz weg, Dashboard startet neu) überbrückt sie
    still und versucht es weiter.

Die MCP-Adresse kommt aus `--mcp-url`, sonst aus dem Eintrag `dashboard` in
~/.claude.json (so wie `claude mcp add` ihn angelegt hat), sonst
http://127.0.0.1:9000/mcp. Ein Bearer-Token (Token-Maschinen) aus MCP_TOKEN
bzw. MCP_TOKEN_FILE.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

STANDARD_URL = "http://127.0.0.1:9000/mcp"
GEMELDET = Path.home() / ".agent-dashboard" / "inbox_wache.gemeldet.json"
MAX_GEMERKT = 2000
BEZEICHNUNG = {"task": "Task", "message": "Nachricht", "question": "Rückfrage",
               "answer": "Antwort", "response": "Ergebnis"}


class McpFehler(RuntimeError):
    pass


class McpClient:
    """Minimaler MCP-Client (Streamable-HTTP: JSON-RPC per POST, Antwort als
    JSON oder SSE) — dieselbe Machart wie im agent_watcher."""

    def __init__(self, url: str, timeout: float = 30.0) -> None:
        self.url, self.timeout = url, timeout
        self.session_id: str | None = None
        self.protocol = "2025-03-26"
        self._id = 0
        self.token = os.environ.get("MCP_TOKEN") or ""
        if not self.token and os.environ.get("MCP_TOKEN_FILE"):
            try:
                self.token = Path(os.environ["MCP_TOKEN_FILE"]).read_text(encoding="utf-8").strip()
            except OSError:
                self.token = ""

    def _post(self, body: dict, erwarte_antwort: bool = True) -> dict | None:
        req = urllib.request.Request(self.url, data=json.dumps(body).encode("utf-8"), method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Accept", "application/json, text/event-stream")
        req.add_header("MCP-Protocol-Version", self.protocol)
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        if self.session_id:
            req.add_header("Mcp-Session-Id", self.session_id)
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            self.session_id = resp.headers.get("Mcp-Session-Id") or self.session_id
            if not erwarte_antwort:
                resp.read()
                return None
            ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip()
            roh = resp.read().decode("utf-8", errors="replace")
        if ctype == "text/event-stream":
            for zeile in roh.splitlines():
                if zeile.startswith("data:"):
                    try:
                        msg = json.loads(zeile[5:].strip())
                    except json.JSONDecodeError:
                        continue
                    if msg.get("id") == body.get("id"):
                        return msg
            raise McpFehler("keine Antwort im SSE-Stream")
        return json.loads(roh)

    def _rpc(self, method: str, params: dict) -> dict:
        self._id += 1
        antwort = self._post({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params})
        if "error" in antwort:
            raise McpFehler(f"{method}: {antwort['error']}")
        return antwort.get("result") or {}

    def connect(self) -> None:
        ergebnis = self._rpc("initialize", {"protocolVersion": self.protocol, "capabilities": {},
                                            "clientInfo": {"name": "inbox-wache", "version": "1.0"}})
        self.protocol = ergebnis.get("protocolVersion", self.protocol)
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"}, erwarte_antwort=False)

    def call(self, tool: str, argumente: dict | None = None):
        ergebnis = self._rpc("tools/call", {"name": tool, "arguments": argumente or {}})
        if ergebnis.get("isError"):
            raise McpFehler(f"{tool}: " + " ".join(c.get("text", "") for c in ergebnis.get("content", [])))
        strukturiert = ergebnis.get("structuredContent")
        if isinstance(strukturiert, dict):
            return strukturiert.get("result", strukturiert) if set(strukturiert) == {"result"} else strukturiert
        daten = []
        for c in ergebnis.get("content", []):
            if c.get("text") is None:
                continue
            try:
                daten.append(json.loads(c["text"]))
            except json.JSONDecodeError:
                daten.append(c["text"])
        return daten[0] if len(daten) == 1 else daten


def mcp_url_aus_claude(datei: Path | None = None) -> str | None:
    """Adresse des MCP-Servers `dashboard`, wie `claude mcp add` sie in
    ~/.claude.json abgelegt hat."""
    try:
        daten = json.loads((datei or Path.home() / ".claude.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    eintrag = (daten.get("mcpServers") or {}).get("dashboard") if isinstance(daten, dict) else None
    url = (eintrag or {}).get("url") if isinstance(eintrag, dict) else None
    return url if isinstance(url, str) and url.startswith(("http://", "https://")) else None


def eintrag_id(e: dict) -> str:
    return str(e.get("id") or e.get("task_id") or "")


def lade_gemeldet(datei: Path) -> list[str]:
    try:
        daten = json.loads(datei.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [str(x) for x in daten] if isinstance(daten, list) else []


def merke_gemeldet(datei: Path, ids: list[str]) -> None:
    try:
        datei.parent.mkdir(parents=True, exist_ok=True)
        tmp = datei.with_suffix(".tmp")
        tmp.write_text(json.dumps(ids[-MAX_GEMERKT:]), encoding="utf-8")
        os.replace(tmp, datei)
    except OSError:
        pass  # dann meldet die Wache eben einmal doppelt — kein Grund zu scheitern


def neue_post(eintraege, gemeldet: list[str]) -> list[dict]:
    """Was noch nie gemeldet wurde — in der Reihenfolge des Postfachs."""
    bekannt = set(gemeldet)
    return [e for e in eintraege if isinstance(e, dict) and eintrag_id(e) and eintrag_id(e) not in bekannt]


def meldung(neu: list[dict]) -> str:
    """Die Zeilen, die die Sitzung zu sehen bekommt: knapp, mit ID, Art,
    Absender und dem Anfang des Texts — die Sitzung holt den Rest mit inbox()."""
    arten: dict[str, int] = {}
    for e in neu:
        art = str(e.get("kind") or "task")
        arten[art] = arten.get(art, 0) + 1
    kopf = ", ".join(f"{n}× {BEZEICHNUNG.get(a, a)}" for a, n in arten.items())
    zeilen = [f"NEUE POST im Dashboard-Postfach: {kopf}"]
    for e in neu[:10]:
        text = " ".join(str(e.get("instruction") or e.get("text") or e.get("result") or "").split())
        zeilen.append(f"- {BEZEICHNUNG.get(str(e.get('kind') or 'task'), e.get('kind'))} {eintrag_id(e)} "
                      f"von {e.get('sender') or '?'}: {text[:140]}")
    if len(neu) > 10:
        zeilen.append(f"- … und {len(neu) - 10} weitere")
    zeilen.append("Jetzt inbox() aufrufen und die Post nach dem Skill inbox-wache bearbeiten; "
                  "danach die Wache neu starten.")
    return "\n".join(zeilen)


def wache(client: McpClient, intervall: float, max_sekunden: float, alles: bool,
          gemeldet_datei: Path, status: dict | None = None, einmal: bool = False,
          schlafen=time.sleep, uhr=time.monotonic) -> int:
    """Hauptschleife. Rückgabe = Exit-Code: 0 neue Post bzw. Zeitgrenze,
    3 dauerhaft keine Verbindung beim ersten Versuch mit --einmal."""
    gemeldet = [] if alles else lade_gemeldet(gemeldet_datei)
    start = uhr()
    verbunden = False
    stoerung_seit: float | None = None
    gewarnt = False
    while True:
        try:
            if not verbunden:
                client.connect()
                verbunden = True
                if status and (status.get("model") or status.get("effort")):
                    try:
                        client.call("session_status", {k: v for k, v in status.items() if v})
                    except (McpFehler, OSError, ValueError):
                        pass  # älteres Dashboard oder Tool nicht freigegeben
            post = client.call("inbox", {})
            stoerung_seit = None
            eintraege = post if isinstance(post, list) else []
            neu = neue_post(eintraege, gemeldet)
            if neu:
                merke_gemeldet(gemeldet_datei, lade_gemeldet(gemeldet_datei) + [eintrag_id(e) for e in neu])
                print(meldung(neu), flush=True)
                return 0
        except (urllib.error.URLError, OSError, McpFehler, ValueError) as exc:
            verbunden = False
            client.session_id = None
            if einmal:
                print(f"Inbox-Wache: Dashboard nicht erreichbar ({exc})", flush=True)
                return 3
            stoerung_seit = stoerung_seit if stoerung_seit is not None else uhr()
            if not gewarnt and uhr() - stoerung_seit >= 600:
                gewarnt = True
                print(f"Inbox-Wache: seit 10 min keine Verbindung zum Dashboard ({exc}) — "
                      f"versuche es weiter.", file=sys.stderr, flush=True)
        if einmal:
            print("Inbox-Wache: keine neue Post.", flush=True)
            return 0
        if max_sekunden and uhr() - start >= max_sekunden:
            print("Inbox-Wache: Zeitgrenze erreicht, keine neue Post — neu starten, "
                  "wenn weiter gewacht werden soll.", flush=True)
            return 0
        schlafen(intervall)


def main() -> int:
    ap = argparse.ArgumentParser(description="Wartet auf neue Post im Dashboard-Postfach.")
    ap.add_argument("--mcp-url", default=None, help="MCP-Adresse (sonst aus ~/.claude.json)")
    ap.add_argument("--interval", type=float, default=120.0, help="Sekunden zwischen den Abfragen")
    ap.add_argument("--max-minuten", type=float, default=720.0,
                    help="nach so vielen Minuten ohne Post beenden (0 = nie)")
    ap.add_argument("--alles", action="store_true", help="auch schon Gemeldetes melden")
    ap.add_argument("--einmal", action="store_true", help="einmal nachsehen und beenden")
    ap.add_argument("--model", default=None, help="Modell dieser Sitzung (für die Anzeige im Dashboard)")
    ap.add_argument("--effort", default=None, help="Reasoning-Stufe dieser Sitzung")
    ap.add_argument("--project", default=None, help="Projekt/Verzeichnis dieser Sitzung")
    args = ap.parse_args()
    url = args.mcp_url or os.environ.get("DASHBOARD_MCP_URL") or mcp_url_aus_claude() or STANDARD_URL
    return wache(McpClient(url), max(5.0, args.interval), args.max_minuten * 60, args.alles,
                 GEMELDET, {"model": args.model, "effort": args.effort,
                            "project": args.project or os.path.basename(os.getcwd())},
                 einmal=args.einmal)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
