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

Sitzungen (Issues #81/#82) — dasselbe Skript liest auch die Claude-Sitzungen
der Maschine und hält sie klein:

  * `--sitzungen`: alle Sitzungen, die in den letzten 24 h geschrieben haben,
    als JSON (Kontext, Alter, Kompaktierungen, Subagenten). Das Dashboard
    schickt das Skript dafür per SSH auf stdin — es muss nicht installiert sein.
  * Frische Sitzung: Steht neue Post mit einem Task an und ist die Sitzung zu
    groß oder zu alt (bzw. beginnt ein neuer Vorgang bei schon großem
    Kontext), sagt die Wache der Sitzung „Stand sichern, nichts beanspruchen"
    und startet einen abgelösten Helfer (`--frisch`). Der wartet, bis die
    Sitzung frei ist und seit der Ruhezeit kein Mensch getippt hat, tippt
    `/clear` per tmux und danach die Bitte, die Wache neu zu starten.
  * `--frisch --sitzung <id> --ansage --sofort`: derselbe Helfer vom Knopf
    „Frische Sitzung" im Dashboard (Mensch hat entschieden → ohne Ruhezeit).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import http.client
import urllib.error
import urllib.request
from datetime import datetime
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


def _zu_frueh(e: dict) -> bool:
    """Task mit nicht_vor in der Zukunft (wie mailbox.zu_frueh): noch nicht
    melden — sonst gälte er als gemeldet und käme, wenn fällig, nie wieder."""
    roh = e.get("nicht_vor")
    if (e.get("kind") or "task") != "task" or not roh:
        return False
    from datetime import datetime
    try:
        ziel = datetime.fromisoformat(str(roh).replace("Z", "+00:00"))
    except ValueError:
        return False
    if ziel.tzinfo is None:
        ziel = ziel.astimezone()
    return ziel.timestamp() > time.time()


def neue_post(eintraege, gemeldet: list[str]) -> list[dict]:
    """Was noch nie gemeldet wurde und schon fällig ist — in der Reihenfolge
    des Postfachs."""
    bekannt = set(gemeldet)
    return [e for e in eintraege if isinstance(e, dict) and eintrag_id(e)
            and eintrag_id(e) not in bekannt and not _zu_frueh(e)]


def meldung(neu: list[dict], frisch: tuple[str, str] | None = None) -> str:
    """Die Zeilen, die die Sitzung zu sehen bekommt: knapp, mit ID, Art,
    Absender und dem Anfang des Texts — die Sitzung holt den Rest mit inbox().
    `frisch` = ("clear", Grund) bzw. ("hinweis", Grund), Issue #81."""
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
    if frisch and frisch[0] == "clear":
        zeilen.append(f"FRISCHE SITZUNG FÄLLIG ({frisch[1]}). Bearbeite diese Post jetzt NICHT und "
                      "beanspruche nichts. Sichere den Stand deiner offenen Vorgänge kurz mit "
                      "thread_note (falls es welche gibt), sag dem Menschen in einem Satz Bescheid "
                      "und beende dann deine Antwort. Starte die Wache NICHT neu: das Dashboard "
                      "leert die Sitzung gleich (/clear) und bittet die frische Sitzung, die Wache "
                      "zu starten.")
        return "\n".join(zeilen)
    zeilen.append("Jetzt inbox() aufrufen und die Post nach dem Skill inbox-wache bearbeiten; "
                  "danach die Wache neu starten.")
    if frisch and frisch[0] == "hinweis":
        zeilen.append(f"Hinweis: Diese Sitzung ist groß ({frisch[1]}). Eine frische Sitzung wäre "
                      "fällig, wurde aber zurückgestellt, weil hier gerade ein Mensch arbeitet — "
                      "sag es ihm am Ende kurz (er kann /clear tippen).")
    return "\n".join(zeilen)


def _melde_frisch(client: "McpClient", status: dict | None, was: str, grund: str,
                  kontext) -> None:
    """Dem Dashboard sagen, was mit der frischen Sitzung geschah (Ereignis)."""
    try:
        client.call("session_status", {**{k: v for k, v in (status or {}).items() if v},
                                       "frisch": was, "frisch_grund": grund[:200],
                                       **({"kontext": int(kontext)} if kontext else {})})
    except (McpFehler, http.client.HTTPException, OSError, ValueError):
        pass


def frisch_pruefen(client: "McpClient", neu: list[dict], einst: dict,
                   status: dict | None) -> tuple[str, str] | None:
    """Neue Post mit einem Task: ist eine frische Sitzung fällig? Dann den
    Helfer abgelöst starten → ("clear", Grund). Arbeitet gerade ein Mensch in
    der Sitzung bzw. läuft sie nicht in tmux → ("hinweis", Grund)."""
    sitzung = os.environ.get("CLAUDE_CODE_SESSION_ID") or ""
    if not sitzung or not einst.get("an"):
        return None
    ist_neu, vorgang = vorgang_neu(sitzung, neu)
    if vorgang is None:
        return None            # nur Nachrichten/Antworten — dafür kein /clear
    pfad = transkript_zu(sitzung)
    stand = sitzung_lesen(pfad) if pfad else None
    grund = frisch_grund(stand, einst, ist_neu)
    if not grund:
        merke_vorgang(sitzung, vorgang)
        return None
    kontext = (stand or {}).get("kontext")
    pane = os.environ.get("TMUX_PANE") or ""
    if mensch_aktiv(stand, einst.get("ruhe_min") or 0):
        merke_vorgang(sitzung, vorgang)
        _melde_frisch(client, status, "zurueckgestellt", grund, kontext)
        return ("hinweis", grund)
    if not pane or not shutil.which("tmux"):
        merke_vorgang(sitzung, vorgang)
        _melde_frisch(client, status, "kein_tmux", grund, kontext)
        return ("hinweis", grund)
    befehl = [sys.executable, os.path.abspath(__file__), "--frisch", "--sitzung", sitzung,
              "--pane", pane, "--grund", grund, "--ruhe-min", str(einst.get("ruhe_min") or 0),
              "--wache-neu", "--mcp-url", client.url]
    for k in ("model", "effort", "project"):
        if (status or {}).get(k):
            befehl += [f"--{k}", str(status[k])]
    try:
        subprocess.Popen(befehl, start_new_session=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        merke_vorgang(sitzung, vorgang)
        return ("hinweis", grund)
    _melde_frisch(client, status, "ausgeloest", grund, kontext)
    return ("clear", grund)


# --- Claude-Sitzungen lesen (Issues #81/#82) ---------------------------------

PROJEKTE = Path.home() / ".claude" / "projects"
SITZUNG_DATEI = Path.home() / ".agent-dashboard" / "inbox_wache.sitzung.json"
PID_DIR = Path.home() / ".agent-dashboard" / "wache"
MARKE = "[Dashboard"            # so beginnt alles, was das Dashboard tippt
SCHWANZ_BYTES = 3_000_000       # vom Ende gelesen: letzte Antwort, letzte Eingabe
FRISCH_STANDARD = {"an": True, "kontext": 300_000, "alter_h": 24,
                   "vorgang_ab": 150_000, "ruhe_min": 15}


def _zeitpunkt(stempel) -> float | None:
    try:
        return datetime.fromisoformat(str(stempel).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def _text(inhalt) -> str:
    if isinstance(inhalt, str):
        return inhalt
    if isinstance(inhalt, list):
        return " ".join(str(c.get("text") or "") for c in inhalt
                        if isinstance(c, dict) and c.get("type") == "text")
    return ""


def _ist_mensch(d: dict) -> bool:
    """Eine Eingabe, die ein Mensch getippt hat. Claude Code markiert sie
    (seit 2.1.3xx) mit origin.kind == "human"; ältere Fassungen erkennt man
    daran, dass es eine echte Texteingabe ohne Werkzeug-Ergebnis ist. Was das
    Dashboard selbst tippt, beginnt mit MARKE und zählt nicht."""
    if d.get("type") != "user" or "toolUseResult" in d or d.get("isMeta"):
        return False
    text = _text((d.get("message") or {}).get("content")).strip()
    if not text or text.startswith(MARKE):
        return False
    origin = d.get("origin")
    if isinstance(origin, dict):
        return origin.get("kind") == "human"
    if d.get("userType") not in (None, "external"):
        return False
    return not text.startswith("<") and not text.startswith("This session is being continued")


def _zaehle(pfad: Path, muster: bytes) -> int:
    """Vorkommen in einer womöglich mehrere 100 MB großen Datei, blockweise."""
    n, rest = 0, b""
    try:
        with open(pfad, "rb") as f:
            while True:
                block = f.read(8 << 20)
                if not block:
                    break
                daten = rest + block
                n += daten.count(muster)
                # ein Treffer über die Blockgrenze wird nicht doppelt gezählt
                rest = daten[-(len(muster) - 1):]
    except OSError:
        return n
    return n


def sitzung_lesen(pfad: Path, jetzt: float | None = None) -> dict | None:
    """Stand einer Claude-Sitzung aus ihrem Transkript — nur Kopf und Ende
    gelesen (die Dateien werden mehrere 100 MB groß), gezählt wird blockweise.

    kontext   Tokens der letzten Anfrage (Eingabe + Cache lesen + Cache schreiben)
    frei      die letzte Antwort ist fertig (nicht mitten in Werkzeug-Aufrufen)
    mensch    Unix-Zeit der letzten Eingabe eines Menschen (None = keine gesehen)"""
    jetzt = time.time() if jetzt is None else jetzt
    try:
        st = pfad.stat()
    except OSError:
        return None
    start = cwd = None
    try:
        with open(pfad, "rb") as f:
            for i, zeile in enumerate(f):
                if i > 80 or (start and cwd):
                    break
                try:
                    d = json.loads(zeile)
                except ValueError:
                    continue
                if isinstance(d, dict):
                    start = start or _zeitpunkt(d.get("timestamp"))
                    cwd = cwd or d.get("cwd")
            f.seek(max(0, st.st_size - SCHWANZ_BYTES))
            schwanz = f.read().split(b"\n")
    except OSError:
        return None
    if st.st_size > SCHWANZ_BYTES:
        schwanz = schwanz[1:]       # angeschnittene erste Zeile
    kontext = modell = mensch = None
    frei = False
    letzte = None
    for zeile in schwanz:
        try:
            d = json.loads(zeile)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        art = d.get("type")
        cwd = d.get("cwd") or cwd
        if art == "assistant":
            m = d.get("message") or {}
            u = m.get("usage") if isinstance(m.get("usage"), dict) else None
            if u and str(m.get("model") or "") != "<synthetic>":
                kontext = sum(int(u.get(f) or 0) for f in (
                    "input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
                modell = m.get("model") or modell
            frei = m.get("stop_reason") not in ("tool_use", None)
            letzte = _zeitpunkt(d.get("timestamp")) or letzte
        elif art == "user":
            if _ist_mensch(d):
                mensch = _zeitpunkt(d.get("timestamp")) or mensch
            text = _text((d.get("message") or {}).get("content")).lstrip()
            if text.startswith("[Request interrupted by user"):
                frei = True         # Esc: Claude Code wartet wieder (Bug-Hunt 14.12.)
            elif text.startswith(("<command-name>", "<local-command-")):
                pass                # /model, /cost …: geht nicht ans Modell
            elif not d.get("isMeta"):
                frei = False        # auf diese Eingabe kam noch keine fertige Antwort
            letzte = _zeitpunkt(d.get("timestamp")) or letzte
    unter = pfad.with_suffix("") / "subagents"
    try:
        subagenten = sum(1 for p in unter.iterdir() if p.suffix == ".jsonl")
    except OSError:
        subagenten = 0
    start = start or st.st_mtime
    return {"id": pfad.stem, "projekt": cwd, "transkript": str(pfad),
            "start": datetime.fromtimestamp(start).astimezone().isoformat(timespec="seconds"),
            "alter_h": round(max(0.0, jetzt - start) / 3600, 1),
            "geaendert": datetime.fromtimestamp(st.st_mtime).astimezone().isoformat(timespec="seconds"),
            "still_min": int(max(0.0, jetzt - st.st_mtime) // 60),
            "groesse_mb": round(st.st_size / 1e6, 1),
            "kontext": kontext, "modell": modell,
            "kompaktierungen": _zaehle(pfad, b'"subtype":"compact_boundary"'),
            "subagenten": subagenten, "frei": frei,
            "mensch": mensch, "letzte": letzte}


def transkript_zu(sitzung: str) -> Path | None:
    """~/.claude/projects/<projekt>/<sitzung>.jsonl"""
    if not re.fullmatch(r"[0-9a-fA-F-]{8,64}", sitzung or ""):
        return None
    try:
        treffer = sorted(PROJEKTE.glob(f"*/{sitzung}.jsonl"),
                         key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return None
    return treffer[0] if treffer else None


def sitzungen(stunden: float = 24.0, jetzt: float | None = None) -> list[dict]:
    """Alle Sitzungen, die in den letzten `stunden` geschrieben haben — die mit
    dem größten Kontext zuerst."""
    jetzt = time.time() if jetzt is None else jetzt
    aus = []
    try:
        dateien = list(PROJEKTE.glob("*/*.jsonl"))
    except OSError:
        dateien = []
    for p in dateien:
        try:
            if jetzt - p.stat().st_mtime > stunden * 3600:
                continue
        except OSError:
            continue
        s = sitzung_lesen(p, jetzt)
        if s and (s["kontext"] or s["letzte"]):
            aus.append(s)
    aus.sort(key=lambda s: (s["kontext"] or 0), reverse=True)
    return aus


def frisch_einstellung(roh) -> dict:
    aus = dict(FRISCH_STANDARD)
    if isinstance(roh, dict):
        for k, v in roh.items():
            if k in aus and v is not None:
                aus[k] = bool(v) if k == "an" else float(v)
    return aus


def frisch_grund(stand: dict | None, einst: dict, vorgang_neu: bool) -> str | None:
    """Ist eine frische Sitzung fällig? → Grund in Worten, sonst None."""
    if not stand or not einst.get("an"):
        return None
    k = int(stand.get("kontext") or 0)
    if einst.get("kontext") and k >= einst["kontext"]:
        return f"Kontext {k // 1000}k ≥ {int(einst['kontext']) // 1000}k"
    alter = float(stand.get("alter_h") or 0)
    if einst.get("alter_h") and alter >= einst["alter_h"]:
        return f"Sitzung {alter:.0f} h alt (Grenze {einst['alter_h']:.0f} h)"
    if vorgang_neu and einst.get("vorgang_ab") is not None and k >= einst["vorgang_ab"]:
        return f"neuer Vorgang bei schon {k // 1000}k Kontext"
    return None


def mensch_aktiv(stand: dict | None, ruhe_min: float, jetzt: float | None = None) -> bool:
    jetzt = time.time() if jetzt is None else jetzt
    m = (stand or {}).get("mensch")
    return bool(m) and jetzt - m < ruhe_min * 60


def _vorgaenge() -> dict:
    try:
        d = json.loads(SITZUNG_DATEI.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def vorgang_neu(sitzung: str, neu: list[dict]) -> tuple[bool, str | None]:
    """Gehört der erste neue Task zu einem anderen Vorgang als der letzte,
    den diese Sitzung bekam? (Keine Erinnerung = neu.)"""
    task = next((e for e in neu if str(e.get("kind") or "task") == "task"), None)
    if task is None:
        return False, None
    vorgang = str(task.get("vorgang") or task.get("thread") or eintrag_id(task))
    vorher = (_vorgaenge().get(sitzung) or {}).get("vorgang")
    return vorher != vorgang, vorgang


def merke_vorgang(sitzung: str, vorgang: str | None) -> None:
    if not sitzung or not vorgang:
        return
    d = _vorgaenge()
    d[sitzung] = {"vorgang": vorgang, "zeit": time.time()}
    d = dict(sorted(d.items(), key=lambda kv: (kv[1] or {}).get("zeit", 0))[-50:])
    try:
        SITZUNG_DATEI.parent.mkdir(parents=True, exist_ok=True)
        tmp = SITZUNG_DATEI.with_suffix(".tmp")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        os.replace(tmp, SITZUNG_DATEI)
    except OSError:
        pass


# --- tmux: Bildschirm lesen und tippen (wie im agent_watcher, #67) -----------

_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_DIM_RE = re.compile(r"\x1b\[2m.*?(?:\x1b\[(?:0|22)?m|$)")


def _tmux(*args: str, eingabe: str | None = None) -> str | None:
    try:
        r = subprocess.run(["tmux", *args], input=eingabe, capture_output=True,
                           text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def bildschirm_frei(text: str) -> tuple[bool, str]:
    """Wartet Claude Code auf Eingabe, und ist die Eingabezeile leer?
    (Gleiche Regeln wie `bildschirm_lesen` im agent_watcher.)"""
    zeilen = text.splitlines()
    roh = [_ANSI_RE.sub("", z) for z in zeilen]
    linien = [i for i, z in enumerate(roh) if z.strip() and set(z.strip()) <= {"─"}
              and len(z.strip()) >= 10]
    if len(linien) < 2:
        return False, "keine Eingabezeile (Dialog offen?)"
    oben, unten = linien[-2], linien[-1]
    fuss = " ".join(roh[unten + 1:]).lower()
    if "esc to interrupt" in fuss or "esc zum unterbrechen" in fuss:
        return False, "Claude arbeitet"
    if not any("❯" in z or z.lstrip().startswith(">") for z in roh[oben + 1:unten]):
        return False, "keine Eingabezeile (Dialog offen?)"
    eingabe = ""
    for z in zeilen[oben + 1:unten]:
        z = _ANSI_RE.sub("", _DIM_RE.sub("", z))
        eingabe += z.replace("❯", "").replace(">", "", 1).replace("\xa0", " ").strip()
    if eingabe:
        return False, "Eingabe nicht leer (jemand tippt)"
    return True, "frei"


def finde_pane(cwd: str | None) -> str | None:
    """tmux-Fenster, das im Ordner der Sitzung steht und Claude Code zeigt."""
    if not cwd or not shutil.which("tmux"):
        return None
    aus = _tmux("list-panes", "-a", "-F", "#{pane_id}\t#{pane_current_path}\t#{pane_current_command}")
    ziel = os.path.realpath(cwd)
    treffer = []
    for zeile in (aus or "").splitlines():
        teile = zeile.split("\t")
        if len(teile) == 3 and os.path.realpath(teile[1]) == ziel \
                and ("claude" in teile[2].lower() or teile[2] == "node"):
            treffer.append(teile[0])
    return treffer[0] if len(treffer) == 1 else None


def tippen(pane: str, text: str) -> bool:
    """Als Bracketed Paste einfügen, dann Enter (mehrzeilig sicher)."""
    puffer = f"wache-{os.getpid()}-{int(time.time() * 1000) % 100000}"
    if _tmux("load-buffer", "-b", puffer, "-", eingabe=text) is None:
        return False
    if _tmux("paste-buffer", "-p", "-d", "-b", puffer, "-t", pane) is None:
        return False
    time.sleep(0.8)
    return _tmux("send-keys", "-t", pane, "Enter") is not None


ANSAGE = ("[Dashboard] Frische Sitzung fällig ({grund}). Beanspruche jetzt nichts. Sichere den "
          "Stand deiner offenen Vorgänge kurz mit thread_note (falls es welche gibt) und beende "
          "dann deine Antwort — gleich folgt /clear.")
NEUSTART = ("[Dashboard] Frische Sitzung nach /clear ({grund}). Starte die Inbox-Wache nach dem "
            "Skill inbox-wache — im Postfach liegt neue Post.")
NEUSTART_OHNE_WACHE = "[Dashboard] Frische Sitzung nach /clear ({grund})."


def _warte(pruefe, frist: float, takt: float, schlafen=time.sleep, uhr=time.monotonic):
    ende = uhr() + frist
    while uhr() < ende:
        erg = pruefe()
        if erg:
            return erg
        schlafen(takt)
    return None


def frisch_helfer(sitzung: str, pane: str | None, grund: str, ruhe_min: float,
                  ansage: bool, wache_neu: bool, frist: float = 4 * 3600,
                  takt: float = 15.0, melden=None) -> dict:
    """Wartet, bis die Sitzung frei ist (Transkript: Antwort fertig; Bildschirm:
    Eingabezeile leer) und seit `ruhe_min` kein Mensch getippt hat, dann
    `/clear` und die Bitte, weiterzumachen. → {ok, grund}"""
    pfad = transkript_zu(sitzung)
    stand = sitzung_lesen(pfad) if pfad else None
    if not stand:
        return {"ok": False, "grund": "Sitzung nicht gefunden"}
    pane = pane or finde_pane(stand.get("projekt"))
    if not pane:
        return {"ok": False, "grund": "kein eindeutiges tmux-Fenster mit dieser Sitzung"}

    def bereit():
        s = sitzung_lesen(pfad)
        bild = _tmux("capture-pane", "-p", "-e", "-t", pane)
        if bild is None:
            return {"weg": True}
        frei, _ = bildschirm_frei(bild)
        if not (s and s["frei"] and frei) or mensch_aktiv(s, ruhe_min):
            return None
        # eine Atempause: schreibt das Transkript noch, ist sie nicht frei
        time.sleep(min(5.0, takt))
        s2 = sitzung_lesen(pfad)
        return {"ok": True} if s2 and s2["geaendert"] == s["geaendert"] else None

    if ansage:
        erg = _warte(bereit, frist, takt)
        if not erg or erg.get("weg"):
            return {"ok": False, "grund": "Sitzung wurde nicht frei" if not erg else "Fenster weg"}
        tippen(pane, ANSAGE.format(grund=grund))
        time.sleep(takt)
    erg = _warte(bereit, frist, takt)
    if not erg or erg.get("weg"):
        return {"ok": False, "grund": "Sitzung wurde nicht frei" if not erg else "Fenster weg"}
    # alte Wache dieser Sitzung beenden — sie gehörte zum alten Gespräch
    alte = PID_DIR / f"{sitzung}.pid"
    # (gab es eine, soll die frische Sitzung sie wieder starten)
    try:
        pid = int(alte.read_text().strip())
        wache_neu = True
        cmd = Path(f"/proc/{pid}/cmdline")
        if not cmd.exists() or b"inbox_wache" in cmd.read_bytes():
            os.kill(pid, 15)
    except (OSError, ValueError):
        pass
    alte.unlink(missing_ok=True)
    _tmux("send-keys", "-t", pane, "-l", "/clear")
    time.sleep(0.8)
    _tmux("send-keys", "-t", pane, "Enter")
    time.sleep(4.0)
    _warte(lambda: bildschirm_frei(_tmux("capture-pane", "-p", "-e", "-t", pane) or "")[0],
           60, 2.0)
    tippen(pane, (NEUSTART if wache_neu else NEUSTART_OHNE_WACHE).format(grund=grund))
    if melden:
        melden("ausgefuehrt", grund, stand.get("kontext"))
    return {"ok": True, "grund": grund}


def wache(client: McpClient, intervall: float, max_sekunden: float, alles: bool,
          gemeldet_datei: Path, status: dict | None = None, einmal: bool = False,
          schlafen=time.sleep, uhr=time.monotonic, frisch_aus: bool = False) -> int:
    """Hauptschleife. Rückgabe = Exit-Code: 0 neue Post bzw. Zeitgrenze,
    3 dauerhaft keine Verbindung beim ersten Versuch mit --einmal."""
    gemeldet = [] if alles else lade_gemeldet(gemeldet_datei)
    start = uhr()
    verbunden = False
    stoerung_seit: float | None = None
    gewarnt = False
    frisch = None if frisch_aus else dict(FRISCH_STANDARD)
    while True:
        try:
            if not verbunden:
                client.connect()
                verbunden = True
                if status:
                    try:
                        antwort = client.call("session_status", {k: v for k, v in status.items() if v})
                        if frisch is not None and isinstance(antwort, dict) and "frisch" in antwort:
                            frisch = frisch_einstellung(antwort["frisch"])
                    except (McpFehler, http.client.HTTPException, OSError, ValueError):
                        pass  # älteres Dashboard oder Tool nicht freigegeben
            post = client.call("inbox", {})
            stoerung_seit = None
            eintraege = post if isinstance(post, list) else []
            neu = neue_post(eintraege, gemeldet)
            if neu:
                aufraeumen = frisch_pruefen(client, neu, frisch, status) if frisch else None
                if aufraeumen and aufraeumen[0] == "clear":
                    # NICHT als gemeldet merken: die frische Sitzung soll die
                    # Post von ihrer eigenen Wache gemeldet bekommen
                    print(meldung(neu, aufraeumen), flush=True)
                    return 0
                merke_gemeldet(gemeldet_datei, lade_gemeldet(gemeldet_datei) + [eintrag_id(e) for e in neu])
                print(meldung(neu, aufraeumen), flush=True)
                return 0
        except (urllib.error.URLError, http.client.HTTPException, OSError, McpFehler, ValueError) as exc:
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


def _pid_merken(sitzung: str) -> Path | None:
    """Die Wache dieser Sitzung merken — der Frisch-Helfer beendet sie nach
    /clear (sie gehörte zum alten Gespräch) und lässt die neue starten."""
    if not re.fullmatch(r"[0-9a-fA-F-]{8,64}", sitzung or ""):
        return None
    try:
        PID_DIR.mkdir(parents=True, exist_ok=True)
        datei = PID_DIR / f"{sitzung}.pid"
        datei.write_text(str(os.getpid()))
        return datei
    except OSError:
        return None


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
    ap.add_argument("--ohne-frisch", action="store_true",
                    help="nie eine frische Sitzung auslösen (Issue #81)")
    # Sitzungen (Issues #81/#82)
    ap.add_argument("--sitzungen", action="store_true",
                    help="Claude-Sitzungen der letzten --stunden als JSON ausgeben")
    ap.add_argument("--stunden", type=float, default=24.0)
    ap.add_argument("--stand", action="store_true", help="Stand EINER Sitzung (--sitzung) als JSON")
    ap.add_argument("--frisch", action="store_true", help="Helfer: Sitzung frei → /clear")
    ap.add_argument("--pruefen", action="store_true", help="mit --frisch: nur prüfen, ob es ginge")
    ap.add_argument("--sitzung", default=None, help="Sitzungs-ID")
    ap.add_argument("--pane", default=None, help="tmux-Fenster (sonst gesucht)")
    ap.add_argument("--grund", default="auf Wunsch")
    ap.add_argument("--ruhe-min", type=float, default=15.0)
    ap.add_argument("--ansage", action="store_true", help="vorher „Stand sichern“ tippen")
    ap.add_argument("--wache-neu", action="store_true", help="danach die Wache neu starten lassen")
    args = ap.parse_args()
    if args.sitzungen:
        print(json.dumps({"sitzungen": sitzungen(args.stunden)}, ensure_ascii=False))
        return 0
    if args.stand:
        pfad = transkript_zu(args.sitzung or "")
        print(json.dumps({"stand": sitzung_lesen(pfad) if pfad else None}, ensure_ascii=False))
        return 0
    url = args.mcp_url or os.environ.get("DASHBOARD_MCP_URL") or mcp_url_aus_claude() or STANDARD_URL
    status = {"model": args.model, "effort": args.effort,
              # Helfer „Frische Sitzung" läuft in $HOME: ohne --project kein
              # erfundenes Projekt namens basename($HOME) (Bug-Hunt 14.12.)
              "project": args.project or (None if args.frisch
                                          else os.path.basename(os.getcwd()))}
    if args.frisch:
        pfad = transkript_zu(args.sitzung or "")
        stand = sitzung_lesen(pfad) if pfad else None
        if args.pruefen:
            pane = args.pane or finde_pane((stand or {}).get("projekt"))
            print(json.dumps({"ok": bool(stand and pane), "pane": pane,
                              "grund": None if stand and pane else
                              ("Sitzung nicht gefunden" if not stand else
                               "kein eindeutiges tmux-Fenster mit dieser Sitzung")},
                             ensure_ascii=False))
            return 0

        def melden(was: str, grund: str, kontext) -> None:
            try:
                client = McpClient(url)
                client.connect()
                _melde_frisch(client, status, was, grund, kontext)
            except (McpFehler, http.client.HTTPException, OSError, ValueError):
                pass
        erg = frisch_helfer(args.sitzung or "", args.pane, args.grund, args.ruhe_min,
                            args.ansage, args.wache_neu, melden=melden)
        if not erg["ok"]:
            melden("gescheitert", f"{args.grund}: {erg['grund']}", (stand or {}).get("kontext"))
        print(json.dumps(erg, ensure_ascii=False), flush=True)
        return 0 if erg["ok"] else 1
    pid = _pid_merken(os.environ.get("CLAUDE_CODE_SESSION_ID") or "")
    try:
        return wache(McpClient(url), max(5.0, args.interval), args.max_minuten * 60, args.alles,
                     GEMELDET, status, einmal=args.einmal, frisch_aus=args.ohne_frisch)
    finally:
        if pid is not None:
            try:
                if pid.read_text().strip() == str(os.getpid()):
                    pid.unlink()
            except OSError:
                pass


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
