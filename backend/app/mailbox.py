"""Atomare Datei-Mailbox — die riskanteste Primitive des Projekts.

Warum so viel Sorgfalt für "ein paar JSON-Dateien"?
Weil Polling/Watcher und Schreiber NEBENLÄUFIG auf dieselben Verzeichnisse
zugreifen. Ohne atomares Schreiben liest der Orchestrator irgendwann eine
halb geschriebene Datei und der ganze Roundtrip wird unzuverlässig.

Protokoll:
- Schreiben: erst nach <name>.tmp schreiben + fsync, dann os.replace()
  auf den Zielnamen. os.replace() ist auf POSIX atomar -> Leser sehen
  entweder die alte oder die vollständige neue Datei, nie etwas dazwischen.
- Verarbeiten: gelesene Tasks werden nach inbox/.processing/ verschoben,
  bevor gearbeitet wird -> kein Doppel-Pickup bei mehreren Watcher-Ticks.
- Verbrauch: erledigte Tasks räumt write_response ab (inbox/ UND .processing/).
  Bei status="done" wird gelöscht; bei status="error" wandert der Task nach
  inbox/.failed/ und die instruction steht zusätzlich in der Response — die
  einzige Kopie der Aufgabenbeschreibung darf bei einem Fehlschlag nicht
  verloren gehen (Issue #15). Gelesene message/answer wandern per mark_read
  nach inbox/.archive/ -> die Inbox enthält nur Offenes, nichts wird doppelt
  ausgeliefert.
- Read-Modify-Write (Rückfragen parken/auflösen, Anspruch stempeln, Antwort
  schreiben) läuft unter einem Datei-Lock je Mailbox (`<agent>/.lock`).
  Atomares Schreiben verhindert nur halbe Dateien — NICHT verlorene Updates:
  API-Prozess, MCP-Server und Watcher ändern dieselben Envelopes nebenläufig.
"""
from __future__ import annotations

import gzip
import json
import os
import re
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, asdict, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator, Optional

from app import ereignisse

try:  # POSIX-Lock; auf Plattformen ohne fcntl bleibt nur die Atomarität
    import fcntl
except ImportError:  # pragma: no cover — Windows
    fcntl = None  # type: ignore[assignment]

VALID_STATUS = {"pending", "running", "done", "error", "needs_confirm"}

# Der Orchestrator ist die Instanz am Dashboard — also der MENSCH davor.
# Default-Absender für Aufträge und Empfänger der Rückfragen, die wirklich
# eine menschliche Entscheidung brauchen (Issue #22).
ORCHESTRATOR = "orchestrator"
# Wer einen Task beansprucht hat (Envelope-Feld `claim_von`, Issue #46).
# Ohne das Feld (Anspruch vor dem Update) gilt der Task als Sitzungs-Anspruch.
CLAIM_WATCHER = "watcher"
CLAIM_SITZUNG = "sitzung"
# Issue #69: Watcher-Ansprüche über den MCP-Kanal tragen diese Marke. Solche
# Watcher melden sich alle paar Minuten am Task (`zuletzt_aktiv`) — nur für
# sie darf die Pflege die kurze Frist „Automatik ist aus" anwenden. Der
# Datei-Watcher stempelt nicht nach und läuft ohne den Manager.
CLAIM_KANAL_MCP = "mcp"
# Kennung im `log` einer von der Pflege geschriebenen Abbruch-Antwort.
LOG_AUFGEGEBEN = "requeue-limit erreicht"

# Agent-Namen werden roh in Pfade gejoint (root/<agent>/inbox) — ohne diese
# Allowlist wäre `to="../.."` ein Path-Traversal aus dem Workspace heraus.
AGENT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")

# Envelope-/Task-IDs landen ebenfalls als Dateinamen unter <agent>/inbox —
# dieselbe Härte gehört in die PRIMITIVEN, nicht nur in die API-Schicht:
# sonst bricht ein gebundener Kanal per complete_task(task_id="../../opfer/…")
# aus seiner Mailbox aus (Review 02.09.2026, P0-1 — reproduziert: Exfiltration
# der Instruction, gefälschte Response, Doppelausführung).
ENV_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


def _sichere_id(wert, feld: str = "Envelope-ID") -> str:
    if not ENV_ID_RE.fullmatch(str(wert or "")):
        raise ValueError(f"ungültige {feld}: {wert!r}")
    return str(wert)

# Inbox-Envelopes haben ein `kind`:
#   task     – Arbeitsauftrag (nur diese holt der Watcher und führt sie aus)
#   message  – informativer Hinweis Agent → Agent
#   question – Rückfrage, die eine Antwort braucht (Status needs_confirm)
#   answer   – Antwort auf eine question (reply_to verweist auf deren id)
#   response – Ergebnis eines erledigten Tasks (reply_to = task_id); legt
#              write_response in die Inbox des Auftraggebers
MESSAGE_KINDS = {"task", "message", "question", "answer", "response"}


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def new_id(prefix: str = "msg") -> str:
    """Kollisionsarme ID für Envelopes (z.B. msg-1a2b3c4d5e6f7a8b).

    16 Hex-Zeichen statt 8: bei 8 liegt die Kollisionsschwelle (Geburtstag) bei
    ~65k Nachrichten, und eine Kollision würde einen fremden Envelope beim
    Schreiben still überschreiben.
    """
    return f"{prefix}-{uuid.uuid4().hex[:16]}"


class AlreadyClaimed(RuntimeError):
    """Task wird bereits bearbeitet — ein zweiter Claim ist kein Erfolg.

    Ohne dieses Signal liefert claim_task einen fremd beanspruchten Task erneut
    aus, und zwei Watcher führen denselben Auftrag doppelt aus.
    """

    def __init__(self, task_id: str, seit: str | None = None) -> None:
        self.task_id = task_id
        self.seit = seit
        super().__init__(
            f"Task {task_id} wird bereits bearbeitet"
            + (f" (seit {seit})" if seit else "")
        )


class ZuFrueh(RuntimeError):
    """Task ist geplant (nicht_vor liegt in der Zukunft) — jetzt kein Claim.

    Eigener Fehlertyp statt None: der Aufrufer muss „liegt nicht (mehr) da"
    von „liegt da, ist aber noch nicht dran" unterscheiden können."""

    def __init__(self, task_id: str, nicht_vor: str) -> None:
        self.task_id = task_id
        self.nicht_vor = nicht_vor
        super().__init__(f"Task {task_id} ist geplant für {nicht_vor}")


def zu_frueh(env: dict[str, Any], jetzt: float | None = None) -> bool:
    """Liegt der Ausführungszeitpunkt (nicht_vor) noch in der Zukunft?

    Unparsebare Zeitstempel gelten als NICHT zu früh — ein kaputtes Feld darf
    einen Task nicht für immer einfrieren. Naive Zeiten gelten als lokale
    Serverzeit (TZ steht in docker-compose)."""
    roh = env.get("nicht_vor")
    if not roh:
        return False
    try:
        # "Z" normalisieren (P1-5) — Python ≤3.10 würfe sonst ValueError und
        # der geplante Task liefe sofort.
        ziel = datetime.fromisoformat(str(roh).replace("Z", "+00:00"))
    except ValueError:
        return False
    if ziel.tzinfo is None:
        ziel = ziel.astimezone()
    return ziel.timestamp() > (jetzt if jetzt is not None else time.time())


# Welche Mailbox-Locks dieser Thread schon hält — flock ist an die geöffnete
# Datei gebunden, ein verschachtelter Lock auf denselben Pfad würde sich also
# selbst blockieren.
_gehaltene_locks = threading.local()


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    """Schreibt JSON atomar (tmp + fsync + replace) im selben Verzeichnis."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)  # atomar
    except BaseException:
        # Aufräumen, falls zwischen mkstemp und replace etwas schiefgeht.
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


@dataclass
class Task:
    task_id: str
    agent: str  # Empfänger
    instruction: str
    project: Optional[str] = None
    files: list[str] = field(default_factory=list)
    status: str = "pending"
    sender: str = ORCHESTRATOR  # wer die Aufgabe stellt (z.B. ein Koordinator)
    kind: str = "task"
    created_at: str = field(default_factory=_now)
    # Rolle des Laufs (Dashboard-Paket St.1): serverseitig beim send_task aus
    # config/rollen/<name>.md aufgelöst und hier EINGEFROREN — beide
    # Watcher-Transporte lesen dieselben Felder, und eine später editierte
    # Rollen-Datei ändert keinen schon eingereihten Task. Der Watcher rechnet
    # daraus die SCHNITTMENGE mit seinen Agenten-Rechten (nie erweitern).
    rolle: Optional[str] = None
    rollen_prompt: Optional[str] = None
    rollen_permission_mode: Optional[str] = None
    rollen_tools: Optional[list[str]] = None
    # Modell des Laufs (Issue #62): `rollen_model` friert die Rolle ein,
    # `model` bestellt der Auftraggeber (nur aus der Allowlist des Agenten).
    rollen_model: Optional[str] = None
    model: Optional[str] = None
    # Reasoning-Stufe des Laufs (Issue #72), gleiche Aufteilung: `rollen_effort`
    # aus der Rolle, `effort` vom Auftraggeber (nur aus `effort_erlaubt`).
    rollen_effort: Optional[str] = None
    effort: Optional[str] = None
    # Vorgangs-Ansicht (Issue #58): `vorgang` = thread, sonst der Vorgang des
    # Tasks, aus dem heraus dieser entstand (`parent_task_id`), sonst eigener.
    vorgang: Optional[str] = None
    parent_task_id: Optional[str] = None
    # Geplanter Task (Paket St.2): vor diesem Zeitpunkt (ISO-8601, lokale
    # Serverzeit) liefert kein claim ihn aus — die Inbox ist der Wartepuffer.
    nicht_vor: Optional[str] = None
    # Vorgang (Issue #37): Folge-Aufträge mit demselben `thread` setzen beim
    # Empfänger dieselbe claude-Sitzung fort — der Watcher bildet daraus den
    # Schlüssel seines Sitzungsbuchs.
    thread: Optional[str] = None
    # Wanduhr-Deckel dieses Laufs in Sekunden (Issue #38). Kann den Wert des
    # Agenten (agents.yaml `automatik_timeout`) nur SENKEN.
    timeout: Optional[int] = None
    # Harter Kostendeckel dieses Laufs in US-Dollar (Issue #76). Kann den
    # Deckel des Agenten nur SENKEN — wie der Timeout.
    max_kosten: Optional[float] = None
    # Automatik-Weckruf (Issue #36, app/weckruf.py): dieser Task wurde vom
    # Server aus ungelesenen Nachrichten gebündelt; `weck_ids` = ihre IDs.
    weckruf: bool = False
    weck_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def merged_instruction(env: dict[str, Any]) -> str:
    """Instruction eines Tasks inklusive Kontext aus einem früheren Lauf.

    Wurde ein Task wegen einer Rückfrage geparkt (Issue #17), stehen die
    Antworten in `nachtraege` und das bisherige Ergebnis in `zwischenstand`.
    Der nächste Lauf ist ein frischer Claude-Prozess ohne Gedächtnis — er
    braucht beides im Prompt, sonst ist die Antwort kontextlos."""
    teile = [env.get("instruction", "")]
    if env.get("zwischenstand"):
        teile.append("[Zwischenstand deines vorherigen Laufs — er endete mit "
                     "einer Rückfrage:]\n" + str(env["zwischenstand"]))
    for n in env.get("nachtraege") or []:
        teile.append(f'[Antwort auf deine Rückfrage "{n.get("frage", "")}": '
                     f'{n.get("antwort", "")}]')
    return "\n\n".join(t for t in teile if t)


def _timeout_hinweis(agent: str, task_id: str, lauf: dict[str, Any] | None) -> str:
    lauf = lauf or {}
    text = (f"{agent}: Task {task_id} abgebrochen — {lauf.get('timeout')}. "
            f"Bereits geleistete Arbeit liegt womöglich uncommittet auf dem Rechner.")
    if lauf.get("session_id"):
        text += (f" Stand übernehmen: claude --resume {lauf['session_id']}"
                 + (" — oder den Task erneut anstoßen, er setzt die Sitzung fort."
                    if lauf.get("fortsetzbar") else "."))
    return text


def _budget_hinweis(agent: str, task_id: str, lauf: dict[str, Any] | None,
                    verbrauch: dict[str, Any] | None = None) -> str:
    """Push-Zeile zum Kostendeckel (Issue #76): angehalten, nicht gescheitert."""
    lauf = lauf or {}
    kosten = (verbrauch or {}).get("total_cost_usd")
    nach = f"nach {kosten:.2f} $ " if isinstance(kosten, (int, float)) else ""
    deckel = lauf.get("budget")
    text = (f"{agent}: Task {task_id} {nach}angehalten — Kostendeckel"
            + (f" {deckel:.2f} $" if isinstance(deckel, (int, float)) else "") + " erreicht.")
    if lauf.get("session_id"):
        text += (f" Stand übernehmen: claude --resume {lauf['session_id']}"
                 + (" — oder den Task erneut anstoßen, er setzt die Sitzung fort."
                    if lauf.get("fortsetzbar") else "."))
    return text


def normalize_envelope(env: dict[str, Any]) -> dict[str, Any]:
    """Vereinheitlicht Task- und Message-Envelopes für UI/Tools.

    Liefert immer: id, kind, sender, to, text, status, reply_to, created_at.
    """
    kind = env.get("kind", "task")
    return {
        "id": env.get("id") or env.get("task_id"),
        "kind": kind,
        "sender": env.get("sender") or env.get("from") or ORCHESTRATOR,
        "to": env.get("to") or env.get("agent"),
        "text": env.get("text") or env.get("instruction") or env.get("result") or "",
        "status": env.get("status", "pending"),
        "reply_to": env.get("reply_to"),
        "created_at": env.get("created_at"),
        # project/files gehören zum Auftrag: der Watcher wählt daraus sein
        # Arbeitsverzeichnis (Issue #19). Fehlen sie hier, arbeitet er still im
        # falschen Verzeichnis statt zu scheitern.
        "project": env.get("project"),
        "files": env.get("files") or [],
        # Vorgegebene Antworten einer Rückfrage (Issue #30): Sie werden im
        # Banner zu Knöpfen und in der Push-Benachrichtigung zu Aktionen.
        # Ohne Durchreichen hier wären sie im Envelope zwar gespeichert, für
        # die Oberfläche aber unsichtbar.
        "options": env.get("options") or [],
        # Rollen-Badge am Task (Dashboard-Paket St.1) — nur der Name; Prompt
        # und Rechte gehen die Oberfläche nichts an.
        "rolle": env.get("rolle"),
        # Geplant-Badge (St.2): „läuft nicht vor …".
        "nicht_vor": env.get("nicht_vor"),
        # Vorgang (Issue #37) — der Datei-unabhängige Weg zum Watcher.
        "thread": env.get("thread"),
        "vorgang": env.get("vorgang") if isinstance(env.get("vorgang"), str) else None,
        # Automatik-Weckruf (Issue #36): vom Server gebündelter Auftrag aus
        # ungelesenen Nachrichten; `weckt: False` = darf nie wecken.
        "weckruf": bool(env.get("weckruf")),
        "weckt": env.get("weckt", True),
    }


def _sortier_schluessel(env: dict[str, Any], pfad: Path) -> tuple[str, str]:
    """Eingangsreihenfolge (FIFO): created_at, ersatzweise die Dateizeit.

    Nach Dateinamen zu sortieren hieße nach Zufalls-Hex zu sortieren — Tasks
    liefen dann in beliebiger Reihenfolge statt in der ihrer Einreichung.
    """
    stamp = env.get("created_at")
    if not stamp:
        try:
            stamp = datetime.fromtimestamp(
                pfad.stat().st_mtime, timezone.utc
            ).astimezone().isoformat(timespec="seconds")
        except OSError:
            stamp = ""
    return (str(stamp), pfad.name)


def _alter_sekunden(env: dict[str, Any], pfad: Path) -> float:
    """Wie lange liegt dieser Envelope schon OHNE Lebenszeichen in Arbeit?

    Maßgeblich ist der jüngste Stempel aus `zuletzt_aktiv` (Issue #42: der
    Bearbeiter hat sich per claim_task(erneut=True) gemeldet) und
    `claimed_at`; ohne beide die mtime."""
    juengster: float | None = None
    for feld in ("zuletzt_aktiv", "claimed_at"):
        stamp = env.get(feld)
        if not stamp:
            continue
        try:
            wert = datetime.fromisoformat(str(stamp)).timestamp()
        except ValueError:
            continue
        juengster = wert if juengster is None else max(juengster, wert)
    if juengster is not None:
        return max(0.0, time.time() - juengster)
    try:
        return max(0.0, time.time() - pfad.stat().st_mtime)
    except OSError:
        return 0.0


def _lese_ordner(ordner: Path) -> list[tuple[Path, dict[str, Any]]]:
    """Alle Envelopes eines Ordners in Eingangsreihenfolge (kaputte übersprungen)."""
    out = []
    for p in ordner.glob("*.json"):
        try:
            env = json.loads(p.read_text(encoding="utf-8"))
        except (ValueError, OSError):  # kaputt, Nicht-UTF-8, weg
            continue
        # Bug-Hunt M6: `[]`/`null`/`"s"` legten mit einem AttributeError im
        # Sortierschlüssel die ganze Mailbox lahm
        if isinstance(env, dict):
            out.append((p, env))
    out.sort(key=lambda paar: _sortier_schluessel(paar[1], paar[0]))
    return out


class Mailbox:
    """Eine Mailbox = inbox/ + outbox/ unterhalb von root/<agent>/."""

    def __init__(self, root: str | os.PathLike, agent: str) -> None:
        if not AGENT_NAME_RE.fullmatch(agent):
            raise ValueError(f"ungültiger Agent-Name: {agent!r}")
        self.agent = agent
        self.root = Path(root)
        self.base = self.root / agent
        self.inbox = self.base / "inbox"
        self.processing = self.inbox / ".processing"
        self.archive = self.inbox / ".archive"
        self.failed = self.inbox / ".failed"
        self.outbox = self.base / "outbox"
        for d in (self.inbox, self.processing, self.archive, self.failed, self.outbox):
            d.mkdir(parents=True, exist_ok=True)

    # --- Nebenläufigkeit ----------------------------------------------------
    @contextmanager
    def _lock(self) -> Iterator[None]:
        """Exklusiver Lock für Read-Modify-Write-Folgen auf DIESER Mailbox.

        Nötig, weil API-Prozess und MCP-Server getrennte Prozesse sind und
        beide dieselben Envelopes ändern (Frage parken vs. Antwort einarbeiten
        überschrieben sich sonst gegenseitig). Ohne fcntl (Windows) bleibt es
        beim atomaren Schreiben — dort läuft nur der Datei-Watcher.
        """
        gehalten = getattr(_gehaltene_locks, "pfade", None)
        if gehalten is None:
            gehalten = _gehaltene_locks.pfade = set()
        key = str(self.base)
        if fcntl is None or key in gehalten:
            yield  # kein flock verfügbar oder in diesem Thread schon gehalten
            return
        gehalten.add(key)
        try:
            try:
                fh = open(self.base / ".lock", "a", encoding="utf-8")
            except OSError as exc:
                # Kein Lock möglich (z.B. Dateisystem ohne flock) — weiterarbeiten
                # ist besser als gar nicht: atomares Schreiben greift trotzdem.
                print(f"[mailbox] {self.agent}: Lock nicht möglich ({exc})", flush=True)
                yield
                return
            try:
                fcntl.flock(fh, fcntl.LOCK_EX)
            except OSError as exc:
                print(f"[mailbox] {self.agent}: flock nicht unterstützt ({exc})", flush=True)
                fh.close()
                yield
                return
            try:
                yield
            finally:
                try:
                    fcntl.flock(fh, fcntl.LOCK_UN)
                finally:
                    fh.close()
        finally:
            gehalten.discard(key)

    def _freier_pfad(self, ordner: Path, env_id: str) -> Path:
        """Zielpfad für einen neuen Envelope — nie einen bestehenden treffen."""
        ziel = ordner / f"{env_id}.json"
        if not ziel.exists():
            return ziel
        raise FileExistsError(f"Envelope {env_id} existiert bereits")

    # --- Orchestrator-Seite ------------------------------------------------
    def put_task(self, task: Task) -> Path:
        if task.status not in VALID_STATUS:
            raise ValueError(f"ungültiger Status: {task.status}")
        target = self._freier_pfad(self.inbox, task.task_id)
        atomic_write_json(target, task.to_dict())
        return target

    def post(self, envelope: dict[str, Any]) -> dict[str, Any]:
        """Beliebigen Envelope (message/question/answer) in DIESE Inbox legen.

        Das ist die Agent-↔-Agent-Primitive: ein Koordinator legt Aufträge in
        Worker-Inboxes, ein Worker legt eine Rückfrage in die Koordinator-Inbox.
        """
        env = dict(envelope)
        env.setdefault("kind", "message")
        env.setdefault("id", new_id(env["kind"]))
        env.setdefault("status", "pending")
        env.setdefault("to", self.agent)
        env.setdefault("created_at", _now())
        if env["kind"] not in MESSAGE_KINDS:
            raise ValueError(f"ungültiges kind: {env['kind']}")
        if env["status"] not in VALID_STATUS:
            raise ValueError(f"ungültiger Status: {env['status']}")
        for _ in range(5):
            try:
                ziel = self._freier_pfad(self.inbox, env["id"])
            except FileExistsError:
                env["id"] = new_id(env["kind"])  # ID-Kollision: neu würfeln
                continue
            atomic_write_json(ziel, env)
            return env
        raise FileExistsError(f"keine freie Envelope-ID in {self.inbox}")

    def read_inbox(self, kind: str | None = None) -> list[dict[str, Any]]:
        """Inbox lesen (ohne zu beanspruchen). Optional nach kind filtern."""
        return [
            env
            for _, env in _lese_ordner(self.inbox)
            if kind is None or env.get("kind", "task") == kind
        ]

    def mark_read(self, env_id: str) -> bool:
        """Gelesenen Envelope aus der Inbox ins Archiv verschieben.

        Damit message/answer/response (und erledigte questions) nicht bei
        jedem Inbox-Lesen erneut auftauchen. Offene Tasks sind tabu — die schließt
        write_response (sonst verschwände Arbeit ohne Rückmeldung).
        """
        env_id = _sichere_id(env_id)  # P0-1
        with self._lock():
            src = self.inbox / f"{env_id}.json"
            try:
                env = json.loads(src.read_text(encoding="utf-8"))
            except (FileNotFoundError, json.JSONDecodeError):
                return False
            if env.get("kind", "task") == "task" and env.get("status") not in ("done", "error"):
                raise ValueError(
                    f"{env_id} ist ein offener Task — mit complete_task/write_response "
                    f"abschließen statt archivieren"
                )
            try:
                os.replace(src, self.archive / f"{env_id}.json")
            except FileNotFoundError:
                return False
            return True

    def alle_gelesen(self) -> int:
        """Alles Archivierbare auf einmal aus der Inbox räumen (Issue #21).

        Wer nur beauftragt und die Ergebnisse im Dashboard liest, ruft nie
        `mark_read` — die Responses stapeln sich dann für immer. Das hier ist
        der Knopf dafür: ein Durchgang, alles Erledigte ins Archiv.

        Tabu bleiben offene Tasks (die schließt write_response) und offene
        Rückfragen — eine weggeräumte `needs_confirm`-Frage verschwände aus
        dem Banner, ohne dass jemand geantwortet hätte.
        """
        weg = 0
        for _, env in _lese_ordner(self.inbox):
            env_id = env.get("id")
            if not env_id:
                continue
            if env.get("kind") == "question" and env.get("status") == "needs_confirm":
                continue
            try:
                if self.mark_read(env_id):
                    weg += 1
            except ValueError:
                continue  # offener Task
        return weg

    def read_responses(self, limit: int | None = None,
                       mit_archiv: bool = False) -> list[dict[str, Any]]:
        """Antworten aus der Outbox, neueste zuerst.

        `limit` deckelt die Menge: die Outbox wächst unbegrenzt, und ein
        ungedeckelter Aufruf schiebt irgendwann das halbe Archiv in den
        LLM-Kontext.
        """
        out = []
        for p in self.outbox.glob("*-response.json"):
            try:
                out.append(json.loads(p.read_text(encoding="utf-8")))
            except (json.JSONDecodeError, OSError):
                # Halb geschriebene Datei beim nächsten Tick erneut versuchen.
                continue
        out.sort(key=lambda r: str(r.get("responded_at") or ""), reverse=True)
        if mit_archiv and (not limit or len(out) < limit):
            # Monatsarchiv (Issue #60): alles dort ist älter als der aktive Bereich
            out += [{**r, "archiviert": True} for r in self.archiv_lesen(
                "outbox", limit - len(out) if limit else None)]
        return out[:limit] if limit else out

    # --- Agent-Seite (Watcher) --------------------------------------------
    def claim_tasks(self) -> Iterable[tuple[str, dict[str, Any]]]:
        """Verschiebt offene *Tasks* atomar nach .processing/ und liefert sie.

        Nur kind == "task" (oder ohne kind, Rückwärtskompatibilität) wird
        beansprucht — message/question/answer bleiben für Koordinator/Dashboard.
        """
        for p, env in _lese_ordner(self.inbox):
            if env.get("kind", "task") != "task":
                continue
            if zu_frueh(env):
                continue  # geplant (St.2): liegen lassen, bis die Zeit kommt
            # Claim + Stempel unter dem Mailbox-Lock (Review N): das
            # os.replace ist für sich atomar, aber der Stempel-Write
            # konnte mit einem Server-Rückschreiber kollidieren. Das
            # yield bleibt bewusst AUSSERHALB — der Consumer arbeitet
            # Minuten, so lange darf niemand die Mailbox sperren.
            claimed = self.processing / p.name
            with self._lock():
                try:
                    os.replace(p, claimed)  # atomar -> exklusiver Anspruch
                except FileNotFoundError:
                    continue
                env["claimed_at"] = _now()
                env["claim_von"] = CLAIM_WATCHER  # Issue #46, s. claim_task
                try:
                    atomic_write_json(claimed, env)
                except OSError:
                    pass  # Stempel ist Diagnose, kein Grund den Task fallenzulassen
            yield claimed.name, env

    def task_offen(self, task_id: str) -> bool:
        """Liegt der Task noch irgendwo offen (Inbox oder in Arbeit)?"""
        task_id = _sichere_id(task_id, "Task-ID")  # P0-1
        return (self.inbox / f"{task_id}.json").exists() or (
            self.processing / f"{task_id}.json"
        ).exists()

    def response_ergaenzen(
        self, task_id: str, log: str = "",
        verbrauch: dict[str, Any] | None = None,
        lauf: dict[str, Any] | None = None,
    ) -> list[str]:
        """Lauf-Daten in eine SCHON geschriebene Response nachtragen (Issue #43).

        Der Watcher startet einen Lauf, dessen Modell den eigenen Task oft
        selbst per complete_task abschließt — dann kommt der Watcher mit
        `lauf`/`verbrauch`/`log` erst als Zweiter und traf bisher auf
        „bereits abgeschlossen": session_id, Kontextgröße, Kosten und
        Watcher-Log gingen verloren. Jetzt werden nur die Felder ergänzt, die
        in der Response fehlen oder leer sind; `result`/`status` bleiben
        unangetastet (die Antwort ist zugestellt). → Namen der ergänzten Felder.
        """
        task_id = _sichere_id(task_id, "Task-ID")  # P0-1
        target = self.outbox / f"{task_id}-response.json"
        with self._lock():
            try:
                response = json.loads(target.read_text(encoding="utf-8"))
            except (FileNotFoundError, json.JSONDecodeError, OSError):
                return []
            if not isinstance(response, dict):
                return []
            ergaenzt: list[str] = []
            if log and not response.get("log"):
                response["log"] = log
                ergaenzt.append("log")
            if isinstance(verbrauch, dict) and verbrauch and not response.get("verbrauch"):
                response["verbrauch"] = dict(verbrauch)
                ergaenzt.append("verbrauch")
            if isinstance(lauf, dict) and lauf and not response.get("lauf"):
                response["lauf"] = dict(lauf)
                ergaenzt.append("lauf")
            if ergaenzt:
                atomic_write_json(target, response)
                # nachgetragene Lauf-Daten → nachgetragene Ereignisse
                try:
                    ereignisse.lauf_ereignisse(
                        self.root, self.agent, task_id, str(response.get("status") or "done"),
                        None, None,
                        verbrauch if "verbrauch" in ergaenzt else None,
                        lauf if "lauf" in ergaenzt else None, nachgetragen=True)
                except Exception as exc:  # noqa: BLE001 — Bug-Hunt M20, s. _write_response
                    print(f"[ereignisse] {self.agent}/{task_id}: {exc}", flush=True)
            return ergaenzt

    def claim_task(self, task_id: str, erneut: bool = False,
                   von: str = CLAIM_SITZUNG,
                   an_sitzung: bool = False) -> Optional[dict[str, Any]]:
        """EINEN bestimmten Task beanspruchen (inbox → .processing).

        `von` (Issue #46): `CLAIM_WATCHER` kennzeichnet den Anspruch eines
        Watchers, alles andere ist eine interaktive Sitzung. Nur Watcher-
        Ansprüche zählen für die Aufgabe-Grenze der Pflege — dort heißt
        „wieder beansprucht und wieder verstummt" giftiger Task. Eine Sitzung
        dagegen beansprucht den ganzen Stapel und baut dann stundenlang lokal:
        ihr frischer Anspruch beweist, dass der Bearbeiter lebt, und setzt
        den Zähler zurück.

        Der Anspruch ist EXKLUSIV: liegt der Task schon in .processing, wirft
        das AlreadyClaimed statt ihn erneut auszuliefern — sonst führen zwei
        Watcher (Netz-Flap, manuell gestarteter zweiter Watcher) denselben
        Auftrag doppelt aus. `erneut=True` liefert ihn trotzdem: der EIGENE
        Bearbeiter braucht nach einem Kontextverlust seinen Auftragstext.
        None, wenn der Task nirgends (mehr) liegt.
        """
        task_id = _sichere_id(task_id, "Task-ID")  # P0-1
        src = self.inbox / f"{task_id}.json"
        dst = self.processing / f"{task_id}.json"
        with self._lock():
            env = None
            try:
                env = json.loads(src.read_text(encoding="utf-8"))
                if env.get("kind", "task") != "task":
                    raise ValueError(f"{task_id} ist kein Task (kind={env.get('kind')!r})")
                if zu_frueh(env):  # geplant (St.2): noch nicht ausliefern
                    raise ZuFrueh(task_id, str(env.get("nicht_vor")))
                os.replace(src, dst)  # atomar -> exklusiver Anspruch
            except (FileNotFoundError, json.JSONDecodeError):
                env = None
            if env is not None:
                # Zeitstempel des Anspruchs: Grundlage für "verwaist?" und für
                # die Fehlermeldung an einen zweiten Claimer.
                env["claimed_at"] = _now()
                if von == CLAIM_WATCHER:
                    env["claim_von"] = CLAIM_WATCHER
                    env["claim_kanal"] = CLAIM_KANAL_MCP  # Issue #69
                else:
                    env["claim_von"] = CLAIM_SITZUNG
                    env.pop("requeues", None)
                    env.pop("claim_kanal", None)
                atomic_write_json(dst, env)
                return env
            try:
                laufend = json.loads(dst.read_text(encoding="utf-8"))
            except (FileNotFoundError, json.JSONDecodeError):
                return None
            if not erneut:
                raise AlreadyClaimed(task_id, laufend.get("claimed_at"))
            # Lebenszeichen (Issue #42): der EIGENE Bearbeiter meldet sich —
            # der Watcher tut das alle paar Minuten, solange sein Lauf
            # arbeitet. Für die Pflege ist der Task damit nicht verwaist.
            laufend["zuletzt_aktiv"] = _now()
            if an_sitzung:
                # Issue #67: der Watcher hat den Task in die interaktive
                # Terminal-Sitzung getippt — ab jetzt gilt die Sitzungs-Frist
                # der Pflege (24 h) statt der Watcher-Regel (3 h, Zähler).
                laufend["claim_von"] = CLAIM_SITZUNG
                laufend["zustellung"] = "sitzung"
                laufend.pop("requeues", None)
                laufend.pop("claim_kanal", None)
            try:
                atomic_write_json(dst, laufend)
            except OSError:
                pass  # Stempel ist Schutz, kein Grund den Aufruf scheitern zu lassen
            return laufend

    def zurueckgeben(self, task_id: str) -> bool:
        """Beanspruchten Task unverändert zurück in die Inbox (Issue #67: die
        Automatik wurde gestoppt, während sie auf eine freie Terminal-Sitzung
        wartete — sonst läge er bis zur Pflege-Frist verwaist herum)."""
        task_id = _sichere_id(task_id, "Task-ID")
        src = self.processing / f"{task_id}.json"
        with self._lock():
            try:
                env = json.loads(src.read_text(encoding="utf-8"))
            except (FileNotFoundError, json.JSONDecodeError):
                return False
            if env.get("status") == "needs_confirm":
                return False
            for feld in ("claimed_at", "zuletzt_aktiv", "claim_von", "claim_kanal",
                         "zustellung"):
                env.pop(feld, None)
            env["status"] = "pending"
            atomic_write_json(src, env)
            try:
                os.replace(src, self.inbox / src.name)
            except FileNotFoundError:
                return False
            return True

    # --- Lebenszeichen des Agenten (Issue #42) -------------------------------

    AKTIV_TAKT = 60.0  # höchstens so oft wird die Marke wirklich neu geschrieben

    def lebenszeichen(self) -> None:
        """Marke „dieser Agent arbeitet gerade" auffrischen.

        Eine INTERAKTIVE Sitzung beansprucht einen Task und arbeitet dann
        stundenlang daran (Rückfragen an den Auftraggeber, Entscheidungen) —
        ohne dass der Envelope sich je wieder ändert. Die Pflege hielt ihn
        nach 3 h für verwaist und reihte ihn zurück; eine eingeschaltete
        Automatik hätte ihn parallel ein zweites Mal ausgeführt. Jede echte
        MCP-Aktivität des Agenten frischt deshalb diese Marke auf (der
        MCP-Server ruft das; das Leerlauf-Pollen des Watchers zählt NICHT —
        sonst hielte ein neu gestarteter Watcher den Task seines abgestürzten
        Vorgängers für immer am Leben)."""
        marke = self.base / ".aktiv"
        try:
            if time.time() - marke.stat().st_mtime < self.AKTIV_TAKT:
                return
        except OSError:
            pass
        try:
            marke.touch()
        except OSError:
            pass

    def lebenszeichen_setzen(self, zeit: float | None = None, thread: str | None = None,
                             nur_sitzung: bool = True) -> list[str]:
        """Beanspruchten Tasks ein Lebenszeichen geben (Issue #83) — ohne sie
        abzuschließen. `thread`: nur Tasks dieses Vorgangs (thread_note);
        `zeit`: wann der Bearbeiter zuletzt etwas tat (Transkript der Sitzung),
        ein älteres Lebenszeichen wird nie durch ein noch älteres ersetzt.
        Nur Sitzungs-Ansprüche — der Watcher meldet sich selbst (#69).
        → IDs der Tasks, deren Uhr zurückgesetzt wurde."""
        stempel = datetime.fromtimestamp(time.time() if zeit is None else zeit).astimezone()
        neu = stempel.isoformat(timespec="seconds")
        aus: list[str] = []
        with self._lock():
            for p, env in _lese_ordner(self.processing):
                if env.get("kind", "task") != "task":
                    continue
                if nur_sitzung and env.get("claim_von") == CLAIM_WATCHER:
                    continue
                if thread is not None and thread not in (env.get("thread"), env.get("vorgang")):
                    continue
                if _alter_sekunden(env, p) <= max(0.0, time.time() - stempel.timestamp()):
                    continue          # hat schon ein jüngeres Lebenszeichen
                env["zuletzt_aktiv"] = neu
                atomic_write_json(p, env)
                aus.append(str(env.get("task_id") or p.stem))
        return aus

    def sekunden_seit_lebenszeichen(self) -> float | None:
        try:
            return max(0.0, time.time() - (self.base / ".aktiv").stat().st_mtime)
        except OSError:
            return None

    # --- Rückfragen während eines Tasks (Issue #17) --------------------------

    def link_question(self, question_id: str, question_text: str) -> None:
        """Eine gestellte Rückfrage an die laufenden Tasks DIESES Agenten heften.

        Wird beim ask() des Agenten aufgerufen: jeder Task in .processing/
        bekommt die Frage in `open_questions`. complete_task weiß dadurch
        später, dass der Task nicht wirklich fertig ist — ohne dass der Agent
        etwas mitschicken muss (der Watcher hat genau einen Task in Arbeit)."""
        with self._lock():
            for p, env in _lese_ordner(self.processing):
                if env.get("kind", "task") != "task":
                    continue
                # GEPARKTE Tasks überspringen (Review P2): die laufen gerade
                # nicht — eine fremde Frage daran zu heften hieße: fremde
                # Antwort im Folge-Prompt, und der Task hinge zusätzlich an
                # einer Frage, die nie für ihn war.
                if env.get("status") == "needs_confirm":
                    continue
                fragen = env.get("open_questions") or []
                if any(f.get("id") == question_id for f in fragen):
                    continue
                fragen.append({"id": question_id, "frage": question_text})
                env["open_questions"] = fragen
                if not p.exists():  # P1-10: nie einen abgeräumten Task wiederbeleben
                    continue
                atomic_write_json(p, env)

    def _beantwortet(self, question_id: str) -> bool:
        """Liegt bereits eine Antwort auf diese Frage in Inbox oder Archiv?"""
        for ordner in (self.inbox, self.archive):
            for p in ordner.glob("*.json"):
                try:
                    env = json.loads(p.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    continue
                if env.get("kind") == "answer" and env.get("reply_to") == question_id:
                    return True
        return False

    def park_wenn_offene_fragen(self, task_id: str, zwischenstand: str) -> list[dict[str, Any]] | None:
        """Task mit unbeantworteter Rückfrage parken statt "done" melden (Issue #17).

        Ein `--print`-Lauf kann nicht auf Antworten warten — endet er, während
        seine Frage offen ist, wäre "done" ein falsches Erfolgssignal. Der Task
        bleibt stattdessen in .processing/ mit Status needs_confirm ("wartet
        auf Antwort" im Panel); resolve_question stößt ihn nach der Antwort
        wieder an. Rückgabe: die offenen Fragen, oder None (nichts offen,
        normal abschließen)."""
        with self._lock():
            p = self.processing / f"{task_id}.json"
            try:
                env = json.loads(p.read_text(encoding="utf-8"))
            except (FileNotFoundError, json.JSONDecodeError):
                return None
            offen = [f for f in env.get("open_questions") or []
                     if f.get("id") and not self._beantwortet(f["id"])]
            if not offen:
                return None
            env["open_questions"] = offen
            env["status"] = "needs_confirm"
            if zwischenstand:
                env["zwischenstand"] = zwischenstand
            atomic_write_json(p, env)
            return offen

    def verwerfe_frage(self, question_id: str, grund: str = "") -> list[str]:
        """Eine ohne Antwort geschlossene Rückfrage aus den eigenen Tasks lösen (Issue #23).

        Gegenstück zu resolve_question, auf der Mailbox des FRAGESTELLERS: es
        kommt keine Antwort mehr. Die Frage fliegt aus `open_questions`, der
        Klartext bleibt als Nachtrag stehen — und ein Task, der NUR auf sie
        gewartet hat (needs_confirm, keine weitere Frage offen), scheitert mit
        ebendiesem Klartext. Über Issue #15 landet er mitsamt instruction in
        inbox/.failed/ und ist von dort wiederanlauffähig; ohne das bliebe er
        für immer in .processing/ liegen (requeue_stale fasst needs_confirm
        bewusst nicht an). Hängen weitere Fragen an ihm, bleibt er geparkt.
        Gibt die IDs der gescheiterten Tasks zurück."""
        hinweis = grund.strip() or "kein Grund angegeben"
        text = f"Rückfrage wurde ohne Antwort geschlossen: {hinweis}"
        gescheitert: list[str] = []
        with self._lock():
            for p, env in _lese_ordner(self.processing):
                fragen = env.get("open_questions") or []
                passend = [f for f in fragen if f.get("id") == question_id]
                if not passend:
                    continue
                env["open_questions"] = [f for f in fragen if f.get("id") != question_id]
                env.setdefault("nachtraege", []).append(
                    {"frage": passend[0].get("frage", ""), "antwort": f"[{text}]"}
                )
                if not p.exists():  # P1-10: abgeräumt = nicht wiederbeleben
                    continue
                # Erst den Envelope aktualisieren, dann ggf. scheitern lassen —
                # so trägt auch die Kopie in .failed/ den Nachtrag.
                atomic_write_json(p, env)
                if env.get("status") == "needs_confirm" and not env["open_questions"]:
                    task_id = env.get("task_id") or p.stem
                    try:
                        self._write_response(task_id, text, "error",
                                             log="question closed")
                    except ValueError:
                        continue  # kaputte Task-ID im Envelope — nicht crashen (P0-1)
                    gescheitert.append(task_id)
        return gescheitert

    def resolve_question(self, question_id: str, antwort: str) -> list[str]:
        """Antwort auf eine Rückfrage in geparkte/laufende Tasks einarbeiten.

        Auf der Mailbox des FRAGESTELLERS aufrufen, sobald eine answer zu
        `question_id` zugestellt wird: entfernt die Frage aus open_questions,
        hält Frage+Antwort als Nachtrag fest (merged_instruction reicht beides
        an den nächsten Lauf durch) und legt geparkte Tasks ohne weitere
        offene Fragen zurück in die Inbox — der Watcher greift sie beim
        nächsten Tick. Gibt die IDs der wieder angestoßenen Tasks zurück."""
        wieder: list[str] = []
        with self._lock():
            for p, env in _lese_ordner(self.processing):
                fragen = env.get("open_questions") or []
                passend = [f for f in fragen if f.get("id") == question_id]
                if not passend:
                    continue
                env["open_questions"] = [f for f in fragen if f.get("id") != question_id]
                env.setdefault("nachtraege", []).append(
                    {"frage": passend[0].get("frage", ""), "antwort": antwort}
                )
                if not p.exists():  # P1-10: abgeräumt = nicht wiederbeleben
                    continue
                if env.get("status") == "needs_confirm" and not env["open_questions"]:
                    # Erst in .processing/ aktualisieren, DANN atomar in die Inbox
                    # schieben — so existiert der Task nie an zwei Orten zugleich.
                    env["status"] = "pending"
                    env.pop("claimed_at", None)  # zurück in der Warteschlange
                    atomic_write_json(p, env)
                    try:
                        os.replace(p, self.inbox / p.name)
                    except FileNotFoundError:
                        continue
                    wieder.append(env.get("task_id") or p.stem)
                else:
                    # Task läuft noch (oder weitere Fragen offen): nur vermerken.
                    atomic_write_json(p, env)
        return wieder

    def write_response(
        self, task_id: str, result: str, status: str = "done", log: str = "",
        verbrauch: dict[str, Any] | None = None,
        lauf: dict[str, Any] | None = None,
        aufgegeben: str = "",
    ) -> Path:
        """Task abschließen: Response schreiben, zustellen, Task abräumen.

        Läuft unter dem Mailbox-Lock, weil Abschluss und Rückfragen-Parken
        (Issue #17) denselben Envelope anfassen. `verbrauch` (St.3) sind die
        usage-/Kosten-Felder des Laufs — der Zähler aggregiert sie aus der
        Outbox. `aufgegeben` (Issues #46/#47): Grund, mit dem die PFLEGE den
        Task abbricht — die Response trägt dann `aufgegeben: true` (ein
        späterer echter Abschluss darf sie ersetzen, `nach_aufgabe_oeffnen`)
        und im Ereignis-Log steht `aufgegeben` statt eines `lauf`-Eintrags.
        """
        with self._lock():
            return self._write_response(task_id, result, status, log, verbrauch, lauf,
                                        aufgegeben)

    def _write_response(
        self, task_id: str, result: str, status: str = "done", log: str = "",
        verbrauch: dict[str, Any] | None = None,
        lauf: dict[str, Any] | None = None,
        aufgegeben: str = "",
    ) -> Path:
        task_id = _sichere_id(task_id, "Task-ID")  # P0-1
        if status not in VALID_STATUS:
            raise ValueError(f"ungültiger Status: {status}")
        target = self.outbox / f"{task_id}-response.json"
        # Auftraggeber (`sender`) VOR dem Abräumen aus dem Task-Envelope retten —
        # danach wäre nicht mehr rekonstruierbar, für wen die Antwort war.
        stale_paths = (self.processing / f"{task_id}.json", self.inbox / f"{task_id}.json")
        task_env = None
        for p in stale_paths:
            try:
                task_env = json.loads(p.read_text(encoding="utf-8"))
                break
            except (FileNotFoundError, json.JSONDecodeError):
                continue
        to = (task_env or {}).get("sender")
        if to is None:
            # Doppelter Abschluss: Task-Envelope ist schon weg — `to` aus der
            # bereits geschriebenen Response erhalten statt es zu überschreiben.
            try:
                to = json.loads(target.read_text(encoding="utf-8")).get("to")
            except (FileNotFoundError, json.JSONDecodeError):
                pass
        response = {
            "task_id": task_id,
            "agent": self.agent,
            "to": to,
            "result": result,
            "status": status,
            "log": log,
            "responded_at": _now(),
        }
        if verbrauch:
            response["verbrauch"] = dict(verbrauch)
        # Vorgangs-Ansicht (Issue #58): was die Zeitleiste später braucht,
        # bleibt an der Antwort — der Task-Envelope wird gleich abgeräumt.
        if task_env is not None:
            response["vorgang"] = {
                "vorgang": task_env.get("vorgang") or task_env.get("thread"),
                "thread": task_env.get("thread"), "sender": task_env.get("sender"),
                "created_at": task_env.get("created_at"),
                "claimed_at": task_env.get("claimed_at"),
                "parent_task_id": task_env.get("parent_task_id"),
                "titel": str(task_env.get("instruction") or "")[:300],
            }
        # Lauf-Daten des Watchers (Issues #37–#39): Sitzung zum Übernehmen
        # (`claude --resume <session_id>`), Timeout-Grund, verweigerte Aufrufe.
        # Das Panel kennzeichnet damit „done mit Einschränkungen" und
        # „abgebrochen, fortsetzbar", statt dass es nur im log-Freitext steht.
        if lauf:
            response["lauf"] = dict(lauf)
        if aufgegeben:
            response["aufgegeben"] = True
        # Fehlschlag: Aufgabenbeschreibung mit in die Antwort nehmen — der
        # Auftraggeber muss nachvollziehen können, WORUM es ging (Issue #15).
        if status == "error" and task_env is not None:
            for feld in ("instruction", "project", "files"):
                if task_env.get(feld):
                    response[feld] = task_env[feld]
        atomic_write_json(target, response)
        # Ergebnis zusätzlich als kind="response" in die Inbox des Auftraggebers
        # legen — analog ask/answer greift dann dessen normaler inbox()/
        # mark_read-Zyklus, ohne dass er fremde Outboxen pollen muss. Nur beim
        # ersten Abschluss (task_env noch da), sonst käme es doppelt an.
        if task_env is not None and to and to != self.agent:
            envelope = {
                "kind": "response",
                "sender": self.agent,
                "to": to,
                "text": result,
                "status": status,
                "reply_to": task_id,
            }
            if "instruction" in response:
                envelope["instruction"] = response["instruction"]
            if task_env.get("weckruf"):
                # Schleifenschutz (Issue #36): das Ergebnis eines WECKRUFS darf
                # den Absender nicht seinerseits wecken — sonst spielten zwei
                # Automatik-Agenten endlos Ping-Pong mit Abschlussmeldungen.
                # Wer eine Reaktion will, schickt send_message/send_task.
                envelope["weckt"] = False
            if (lauf or {}).get("timeout"):
                # Issue #38: der Timeout-Grund gehört in die Meldung an den
                # Auftraggeber (und in die Push-Zeile), nicht nur ins log.
                envelope["hinweis"] = _timeout_hinweis(self.agent, task_id, lauf)
            elif (lauf or {}).get("budget_erreicht"):
                # Issue #76: am Kostendeckel angehalten — mit dem Weg zurück
                envelope["hinweis"] = _budget_hinweis(self.agent, task_id, lauf, verbrauch)
            elif task_env.get("nach_aufgabe"):
                # Issue #46: der Auftraggeber hat für diesen Task schon eine
                # Abbruchmeldung der Pflege — dies ist das echte Ergebnis.
                envelope["hinweis"] = (
                    f"Nachgereichtes Ergebnis von {self.agent} zu {task_id} — "
                    f"ersetzt die Abbruchmeldung der Pflege.")
            try:
                Mailbox(self.root, to).post(envelope)
            except (ValueError, OSError):
                pass  # Zustellung ist best-effort; die Outbox-Response bleibt
        # Timeout-Abbruch ist eine Benachrichtigung wert (Issue #38): kam der
        # Auftrag von einem anderen AGENTEN, erführe der Mensch sonst nichts —
        # und die Arbeit liegt womöglich uncommittet auf der Box. (Kam er vom
        # Orchestrator, meldet sich schon die Response samt `hinweis`.)
        # Dasselbe gilt für den Kostendeckel (Issue #76).
        gestoppt = (lauf or {}).get("timeout") or (lauf or {}).get("budget_erreicht")
        if task_env is not None and gestoppt and to != ORCHESTRATOR:
            try:
                Mailbox(self.root, ORCHESTRATOR).post({
                    "kind": "message", "sender": self.agent, "weckt": False,
                    "text": (_timeout_hinweis(self.agent, task_id, lauf)
                             if (lauf or {}).get("timeout")
                             else _budget_hinweis(self.agent, task_id, lauf, verbrauch)),
                })
            except (ValueError, OSError):
                pass
        # Erledigten Task abräumen — aus BEIDEN möglichen Ablagen: .processing/
        # (beansprucht) UND inbox/ (nie beansprucht, z.B. interaktiver Agent
        # ohne claim_task). Sonst würde der Task trotz Antwort weiter geliefert.
        # done: löschen. error: nach inbox/.failed/ verschieben — die einzige
        # Kopie der instruction bleibt so für einen Wiederanlauf erhalten (#15).
        for stale in stale_paths:
            if status == "error":
                try:
                    os.replace(stale, self.failed / stale.name)
                except FileNotFoundError:
                    pass
            else:
                stale.unlink(missing_ok=True)
        # Ereignis-Log (Beobachtbarkeit): der Lauf mit Dauer/Kosten/Kontext,
        # dazu Sitzung, Verweigerungen, Timeout — nur beim ERSTEN Abschluss
        # (task_env da), ein Wiederholungs-Abschluss ist kein neues Ereignis.
        if task_env is not None and aufgegeben:
            # Issue #47: kein `lauf` — hier ist niemand gelaufen. Die „Dauer"
            # wäre der Abstand vom letzten Anspruch bis zur Pflege und läse
            # sich wie ein sechsstündiger Fehllauf.
            ereignisse.schreibe(
                self.root, self.agent, "aufgegeben",
                f"von der Pflege aufgegeben: {aufgegeben}",
                schwere="fehler", task_id=task_id, grund=aufgegeben)
        elif task_env is not None:
            # Bug-Hunt M20: die Antwort ist schon geschrieben — ein krummer
            # Wert in `lauf` darf den Abschluss nicht nachträglich scheitern
            # lassen (der Aufrufer hielte ihn sonst für misslungen)
            try:
                ereignisse.lauf_ereignisse(
                    self.root, self.agent, task_id, status,
                    task_env.get("claimed_at") or task_env.get("created_at"),
                    response["responded_at"], verbrauch, lauf,
                    claim_von=task_env.get("claim_von"), grund=log or "",
                    erstellt_at=task_env.get("created_at") if task_env.get("claimed_at") else None)
            except Exception as exc:  # noqa: BLE001
                print(f"[ereignisse] {self.agent}/{task_id}: {exc}", flush=True)
        return target

    def nach_aufgabe_oeffnen(self, task_id: str) -> bool:
        """Einen von der Pflege aufgegebenen Task für den ECHTEN Abschluss
        wieder öffnen (Issue #46).

        Die Pflege gibt einen Task auf, an dem der Bearbeiter in Wahrheit noch
        arbeitet — dessen späteres `complete_task` traf auf eine vorhandene
        Response, endete in `already: true`, und das Ergebnis war weg; beim
        Auftraggeber blieb „error". Trägt die Response `aufgegeben`, wandert
        der Envelope aus `.failed/` zurück nach `.processing/` (Vermerk
        `nach_aufgabe`), und der normale Abschluss ersetzt die Abbruch-Antwort
        und stellt neu zu. True = geöffnet; False = keine Pflege-Aufgabe."""
        task_id = _sichere_id(task_id, "Task-ID")  # P0-1
        target = self.outbox / f"{task_id}-response.json"
        with self._lock():
            try:
                response = json.loads(target.read_text(encoding="utf-8"))
            except (FileNotFoundError, json.JSONDecodeError, OSError):
                return False
            if not isinstance(response, dict) or not response.get("aufgegeben"):
                return False
            quelle = self.failed / f"{task_id}.json"
            try:
                env = json.loads(quelle.read_text(encoding="utf-8"))
            except (FileNotFoundError, json.JSONDecodeError, OSError):
                env = None
            if not isinstance(env, dict):
                # .failed schon rotiert: das Nötigste steht in der Response.
                env = {"task_id": task_id, "kind": "task",
                       "sender": response.get("to") or ORCHESTRATOR,
                       "instruction": response.get("instruction") or ""}
            env["nach_aufgabe"] = True
            env["status"] = "running"
            env.pop("requeues", None)
            atomic_write_json(self.processing / f"{task_id}.json", env)
            quelle.unlink(missing_ok=True)
            return True

    # --- Aufräumen / Wiederanlauf -------------------------------------------

    def beantworte_frage(
        self,
        question_id: str,
        text: str,
        an: str | None = None,
        answered_by: str | None = None,
    ) -> dict[str, Any]:
        """Eine Rückfrage aus DIESER Inbox beantworten — eine Wahrheit für alle Wege.

        Dashboard und MCP-`answer` liefen früher auseinander: der eine setzte
        die Frage auf "done" und ließ sie liegen (Inbox wuchs), der andere
        fasste sie gar nicht an (Banner zeigte sie weiter als offen). Hier
        passiert beides zusammen: Antwort in die Inbox des Fragestellers, Frage
        ins Archiv, geparkte Tasks des Fragestellers wieder anstoßen.

        `answered_by` vermerkt, WER statt des Empfängers geantwortet hat
        (Dashboard-Mensch statt Agent, Issue #22) — für den Fragesteller wäre
        das sonst ununterscheidbar.
        """
        question_id = _sichere_id(question_id, "Fragen-ID")  # P0-1
        qpath = self.inbox / f"{question_id}.json"
        frage: dict[str, Any] | None = None
        with self._lock():
            try:
                frage = json.loads(qpath.read_text(encoding="utf-8"))
            except (FileNotFoundError, json.JSONDecodeError):
                frage = None
            if frage is not None:
                frage["status"] = "done"
                frage["answered_at"] = _now()
                atomic_write_json(qpath, frage)
                try:
                    os.replace(qpath, self.archive / qpath.name)
                except FileNotFoundError:
                    pass
        ziel = (frage or {}).get("sender") or an
        if not ziel:
            raise ValueError(f"kein Empfänger für die Antwort auf {question_id}")
        # Lock ist hier bewusst wieder frei: die nächsten Schritte laufen auf
        # der Mailbox des FRAGESTELLERS, die ihren eigenen Lock nimmt.
        fragesteller = Mailbox(self.root, ziel)
        envelope = {
            "kind": "answer",
            "sender": self.agent,
            "to": ziel,
            "text": text,
            "reply_to": question_id,
        }
        if answered_by:
            envelope["answered_by"] = answered_by
        antwort = fragesteller.post(envelope)
        wieder = fragesteller.resolve_question(question_id, text)
        return {
            "answer": antwort,
            "to": ziel,
            "frage_archiviert": frage is not None,
            "wieder_angestossen": wieder,
        }

    def schliesse_frage(self, question_id: str, grund: str = "") -> dict[str, Any]:
        """Eine Rückfrage aus DIESER Inbox OHNE Antwort schließen (Issue #23).

        Das Gegenstück zu `beantworte_frage`, für Fragen, die sich erledigt
        haben, ins Leere zielen oder falsch adressiert sind. Bisher gab es aus
        einer Rückfrage genau einen Ausgang — antworten. Seit Issue #17 hängt
        an ihr aber ein geparkter Task, also war das auch der einzige Ausgang
        aus dem Task.

        Frage ins Archiv (mit `closed_at`/`closed_reason`, damit dort nicht wie
        bei einer echten Antwort "done" ohne Kontext steht), dann beim
        Fragesteller aufräumen: `verwerfe_frage` lässt den geparkten Task mit
        Klartext scheitern statt ihn stillschweigend weiterlaufen zu lassen.
        """
        question_id = _sichere_id(question_id, "Fragen-ID")  # P0-1
        qpath = self.inbox / f"{question_id}.json"
        frage: dict[str, Any] | None = None
        with self._lock():
            try:
                frage = json.loads(qpath.read_text(encoding="utf-8"))
            except (FileNotFoundError, json.JSONDecodeError):
                frage = None
            if frage is not None:
                frage["status"] = "done"  # VALID_STATUS kennt kein "closed"
                frage["closed_at"] = _now()
                frage["closed_reason"] = grund
                atomic_write_json(qpath, frage)
                try:
                    os.replace(qpath, self.archive / qpath.name)
                except FileNotFoundError:
                    pass
        ziel = (frage or {}).get("sender")
        # Lock wieder frei — der Fragesteller nimmt seinen eigenen (s.o.).
        try:
            gescheitert = (
                Mailbox(self.root, ziel).verwerfe_frage(question_id, grund)
                if ziel else []
            )
        except (OSError, ValueError) as exc:
            # Review N: die Frage IST zu diesem Zeitpunkt archiviert — ein
            # Fehlschlag beim Aufräumen des Fragestellers darf daraus kein
            # 500 machen (das UI zeigte "Fehler", obwohl das Schließen
            # gelang; den geparkten Task fängt später requeue_stale).
            gescheitert = [f"aufräumen fehlgeschlagen: {exc}"]
        return {
            "to": ziel,
            "frage_archiviert": frage is not None,
            "gescheiterte_tasks": gescheitert,
        }

    def requeue_stale(
        self, max_alter: float, max_versuche: int = 3,
        max_alter_sitzung: float | None = None,
        watcher_weg: float | None = None,
        anlass: str | None = None,
    ) -> dict[str, list[str]]:
        """Verwaiste Tasks aus .processing/ zurück in die Warteschlange.

        Stirbt ein Watcher mitten im Lauf (Absturz, Not-Aus, Stromausfall,
        SSH-Abbruch), bleibt sein Task für immer "running" — .processing/ liest
        sonst niemand mehr. Wartet ein Task auf eine Rückfrage (needs_confirm),
        bleibt er unangetastet. Nach `max_versuche` vergeblichen Anläufen wird
        er als Fehlschlag abgeschlossen, damit ein giftiger Task nicht ewig
        zwischen Inbox und .processing kreist.

        Issue #46 — aufgegeben wird nur, was ein WATCHER beansprucht hat
        (`claim_von`). Eine interaktive Sitzung beansprucht den ganzen Stapel
        und baut dann stundenlang ohne Dashboard-Kontakt; jede Nacht kostete
        bisher einen Versuch, und nach der vierten Ruhephase meldete die
        Pflege dem Auftraggeber einen Fehlschlag, den es nie gab. Sitzungs-
        Ansprüche werden deshalb nur zurückgereiht (ohne Zähler, nie
        aufgegeben) und erst nach der längeren Frist `max_alter_sitzung`.

        Issue #69 — welches Lebenszeichen zählt, hängt am Anspruch:
          * WATCHER: nur der Stempel am Task selbst (`zuletzt_aktiv`, den der
            Watcher alle paar Minuten setzt). Die Marke `.aktiv` gilt für die
            ganze Mailbox — pollt dort eine interaktive Sitzung ihre Inbox,
            hielt sie den Task eines längst beendeten Watchers für immer am
            Leben (im Echtbetrieb 11 Tage, ohne jede Meldung).
          * SITZUNG: wie bisher zusätzlich die Mailbox-Marke (#42).
        `watcher_weg` (Sekunden): es läuft KEIN Watcher mehr für diesen
        Agenten (Automatik aus) — MCP-Watcher-Ansprüche gehen dann schon nach
        dieser kurzen Frist zurück, und zwar ohne den Versuchszähler: nicht
        der Task ist giftig, sein Bearbeiter wurde abgeschaltet. `anlass`
        ersetzt dabei den Text der Meldung (Ausschalten der Automatik).
        """
        grenze_sitzung = max_alter if max_alter_sitzung is None else max_alter_sitzung
        # task_id -> (Zählerstand, Frist, "aus" = Automatik-aus-Regel,
        #             Zeitpunkt des letzten Lebenszeichens)
        requeued: dict[str, tuple[str, float, bool, float]] = {}
        aufgegeben: dict[str, int] = {}               # task_id -> Ruhephasen
        # Issue #42: meldet sich der Agent noch (interaktive Sitzung arbeitet,
        # fragt nach, schreibt Nachrichten), ist kein SITZUNGS-Task von ihm
        # verwaist. Für Watcher-Ansprüche zählt das nicht (Issue #69).
        seit = self.sekunden_seit_lebenszeichen()
        with self._lock():
            for p, env in _lese_ordner(self.processing):
                if env.get("kind", "task") != "task":
                    continue
                if env.get("status") == "needs_confirm":
                    continue  # wartet auf eine Antwort, nicht verwaist
                watcher = env.get("claim_von") == CLAIM_WATCHER
                ohne_watcher = False
                if watcher:
                    grenze = max_alter
                    if (watcher_weg is not None and watcher_weg < grenze
                            and env.get("claim_kanal") == CLAIM_KANAL_MCP):
                        grenze, ohne_watcher = watcher_weg, True
                else:
                    grenze = grenze_sitzung
                    if seit is not None and seit < grenze:
                        continue
                alter = _alter_sekunden(env, p)
                if alter < grenze:
                    continue
                # Letztes Lebenszeichen: beim Watcher der Stempel am Task, bei
                # einer Sitzung zählt auch die Marke der Mailbox.
                still = alter if watcher or seit is None else min(alter, seit)
                task_id = env.get("task_id") or p.stem
                if ohne_watcher:
                    stand = "automatik aus"
                elif watcher:
                    try:
                        versuche = int(env.get("requeues") or 0) + 1
                    except (TypeError, ValueError):  # Bug-Hunt M7
                        versuche = 1
                    if versuche > max_versuche:
                        aufgegeben[task_id] = versuche
                        continue
                    env["requeues"] = versuche
                    stand = f"{versuche}/{max_versuche}"
                else:
                    stand = CLAIM_SITZUNG
                env["status"] = "pending"
                env.pop("claimed_at", None)
                env.pop("zuletzt_aktiv", None)
                env.pop("claim_von", None)
                env.pop("claim_kanal", None)
                atomic_write_json(p, env)
                try:
                    os.replace(p, self.inbox / p.name)
                except FileNotFoundError:
                    continue
                requeued[task_id] = (stand, grenze, ohne_watcher, time.time() - still)
        # Aufgeben heißt abschließen — außerhalb der Schleife, weil
        # write_response denselben Lock nimmt (bei uns re-entrant, aber die
        # Ordner-Iteration soll nicht unter der Hand verändert werden).
        # Nicht mehr lautlos (Issue #42): der Agent erfährt, dass sein Task
        # wieder in der Warteschlange liegt. `weckt: False` — die Notiz selbst
        # darf keinen Automatik-Lauf auslösen (Issue #36).
        for task_id, (_stand, grenze, aus, _zuletzt) in requeued.items():
            if aus:
                self._pflege_notiz(
                    f"[Pflege] Dein Task {task_id} war vom Automatik-Watcher "
                    f"beansprucht, {anlass or 'die Automatik ist aber aus'} — er "
                    f"liegt wieder in deiner Inbox.")
                continue
            self._pflege_notiz(
                f"[Pflege] Dein Task {task_id} lag {grenze / 3600:.0f} h "
                f"ohne Lebenszeichen in Arbeit und wurde zurück in deine "
                f"Inbox gereiht. Arbeitest du noch daran: "
                f"claim_task('{task_id}') erneut aufrufen.")
        if requeued:
            # Issue #47: EIN gebündelter Eintrag je Runde — die Vorwarnung
            # stand bisher nur als [pflege]-Zeile im Container-Log.
            menge = f"{len(requeued)} Task{'s' if len(requeued) != 1 else ''} zurückgereiht: "
            juengstes = datetime.fromtimestamp(max(z for *_r, z in requeued.values()))
            letztes = juengstes.strftime(
                "%H:%M" if juengstes.date() == datetime.now().date() else "%d.%m. %H:%M")
            if all(aus for _s, _g, aus, _z in requeued.values()):
                text = menge + (anlass or "Automatik ist aus, es läuft kein Watcher mehr")
            else:
                fristen = sorted({g for _s, g, aus, _z in requeued.values() if not aus})
                text = menge + f"{fristen[0] / 3600:.0f} h ohne Lebenszeichen"
            ereignisse.schreibe(
                self.root, self.agent, "rueckreihung", f"{text} (letztes {letztes})",
                schwere="warnung",
                tasks={t: stand for t, (stand, *_r) in requeued.items()},
                anzahl=len(requeued))
        for task_id, versuche in aufgegeben.items():
            grund = (f"{versuche}× länger als {max_alter / 3600:.0f} h ohne "
                     f"Lebenszeichen in Arbeit")
            self.write_response(
                task_id,
                f"[Aufgegeben: lag {grund} — der Watcher-Lauf kommt offenbar "
                f"nicht zu einem Ergebnis.]",
                "error",
                log=LOG_AUFGEGEBEN,
                aufgegeben=grund,
            )
            # Auch der Bearbeiter erfährt es (Issue #46) — sonst arbeitet er
            # an einem Task weiter, der im Dashboard schon gescheitert ist.
            self._pflege_notiz(
                f"[Pflege] Dein Task {task_id} wurde aufgegeben ({grund}); der "
                f"Auftraggeber hat eine Fehlermeldung bekommen. Arbeitest du "
                f"noch daran: complete_task('{task_id}', …) ersetzt sie durch "
                f"dein Ergebnis.")
        return {"requeued": list(requeued), "aufgegeben": list(aufgegeben)}

    def watcher_ansprueche_zurueck(self, anlass: str) -> list[str]:
        """Issue #69: die Automatik wurde ausgeschaltet und ihr Watcher ist
        beendet — was er noch beansprucht hält, bearbeitet niemand mehr.
        Sofort zurück in die Inbox, ohne Versuchszähler. Sitzungs-Ansprüche
        und geparkte Tasks (Rückfrage offen) bleiben unberührt."""
        unendlich = float("inf")
        return self.requeue_stale(unendlich, max_alter_sitzung=unendlich,
                                  watcher_weg=0.0, anlass=anlass)["requeued"]

    def zurueck_von_hand(self, task_id: str) -> bool:
        """Knopf „↩ zurück in die Inbox" im Agenten-Panel (Issue #69): einen
        beanspruchten Task von Hand zurückreihen — mit Notiz an den Agenten
        und Eintrag im Ereignis-Log, damit es nicht lautlos geschieht."""
        if not self.zurueckgeben(task_id):
            return False
        self._pflege_notiz(
            f"[Dashboard] Dein Task {task_id} wurde von Hand zurück in deine "
            f"Inbox gereiht. Arbeitest du noch daran: claim_task('{task_id}') "
            f"erneut aufrufen.")
        ereignisse.schreibe(
            self.root, self.agent, "rueckreihung",
            "1 Task zurückgereiht: von Hand im Dashboard",
            schwere="info", tasks={task_id: "von hand"}, anzahl=1)
        return True

    def pflege_tagesbilanz(self, archiviert: int,
                           heute: date | None = None) -> dict[str, Any] | None:
        """Archivierte Einträge je TAG sammeln (Issue #71).

        Die Zahl steht in `<mailbox>/.pflege_heute.json`; gemeldet wird erst,
        wenn der Tag vorbei ist — beim ersten Pflegelauf des Folgetags, als
        {"tag", "anzahl", "wann"} („gestern" bzw. „am 03.12."). Sonst None.
        Das Ereignis-Log bleibt damit reines Anhängen."""
        heute = heute or date.today()
        datei = self.base / ".pflege_heute.json"
        with self._lock():
            try:
                stand = json.loads(datei.read_text(encoding="utf-8"))
                tag, anzahl = str(stand["tag"]), int(stand["anzahl"])
            except (OSError, ValueError, KeyError, TypeError):
                tag, anzahl = heute.isoformat(), 0
            fertig = None
            if tag != heute.isoformat():
                if anzahl > 0:
                    try:
                        war = date.fromisoformat(tag)
                        wann = ("gestern" if (heute - war).days == 1
                                else f"am {war.strftime('%d.%m.')}")
                    except ValueError:
                        wann = "zuletzt"
                    fertig = {"tag": tag, "anzahl": anzahl, "wann": wann}
                tag, anzahl = heute.isoformat(), 0
            elif archiviert <= 0:
                return None   # nichts Neues, kein Tageswechsel: Datei bleibt
            anzahl += max(0, int(archiviert))
            try:
                if anzahl > 0 or fertig or datei.exists():
                    atomic_write_json(datei, {"tag": tag, "anzahl": anzahl})
            except OSError:
                pass
            return fertig

    def _pflege_notiz(self, text: str) -> None:
        """Notiz der Pflege in die eigene Inbox — `weckt: False`, sie darf
        keinen Automatik-Lauf auslösen (Issue #36)."""
        try:
            self.post({"kind": "message", "sender": ORCHESTRATOR, "weckt": False,
                       "text": text})
        except (ValueError, OSError):
            pass

    @property
    def monatsarchiv(self) -> Path:
        return self.base / ".archiv"

    def _ins_monatsarchiv(self, pfad: Path, ablage: str, mtime: float) -> bool:
        """Eine Ablage-Datei als Zeile ans Monatsarchiv hängen (Issue #60).
        gzip erlaubt aneinandergehängte Mitglieder — Anhängen kostet kein
        Neupacken. False = nicht archiviert (Datei bleibt dann liegen)."""
        try:
            env = json.loads(pfad.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            env = {"_roh": pfad.read_text(encoding="utf-8", errors="replace")}
        if not isinstance(env, dict):
            env = {"_roh": env}
        env["_ablage"], env["_datei"] = ablage, pfad.name
        monat = time.strftime("%Y-%m", time.localtime(mtime))
        self.monatsarchiv.mkdir(parents=True, exist_ok=True)
        try:
            with gzip.open(self.monatsarchiv / f"{monat}.jsonl.gz", "at", encoding="utf-8") as f:
                f.write(json.dumps(env, ensure_ascii=False, separators=(",", ":")) + "\n")
        except OSError:
            return False
        return True

    def archiv_lesen(self, ablage: str | None = "outbox", limit: int | None = None,
                     monate: int | None = None) -> list[dict[str, Any]]:
        """Einträge aus den Monatsarchiven, neueste zuerst (Issue #60).
        `ablage` filtert auf outbox | inbox-archiv | failed (None = alles)."""
        out: list[dict[str, Any]] = []
        dateien = sorted(self.monatsarchiv.glob("*.jsonl.gz"), reverse=True)
        for datei in dateien[:monate] if monate else dateien:
            try:
                zeilen = _gzip_zeilen(datei.read_bytes())
            except OSError:
                continue
            teil = []
            for z in zeilen:
                try:
                    env = json.loads(z)
                except json.JSONDecodeError:
                    continue
                if isinstance(env, dict) and (ablage is None or env.get("_ablage") == ablage):
                    teil.append(env)
            teil.sort(key=lambda r: str(r.get("responded_at") or r.get("created_at") or ""),
                      reverse=True)
            out += teil
            if limit and len(out) >= limit:
                break
        return out[:limit] if limit else out

    def speicher(self) -> dict[str, int]:
        """Belegter Platz der Mailbox in Bytes: aktiv und Monatsarchiv."""
        aktiv = archiv = 0
        for p in self.base.rglob("*"):
            try:
                if not p.is_file():
                    continue
                if self.monatsarchiv in p.parents:
                    archiv += p.stat().st_size
                else:
                    aktiv += p.stat().st_size
            except OSError:
                continue
        return {"aktiv": aktiv, "archiv": archiv}

    def aufraeumen(self, max_tage: float, inbox_tage: float = 0,
                   failed_tage: float = 0) -> int:
        """Alte Ablagen rotieren: .archive/, .failed/ und Outbox-Responses.

        Ohne das wächst die Mailbox unbegrenzt — und `read_responses` bzw. das
        Agenten-Panel liefern irgendwann Jahresarchive aus.

        `inbox_tage` > 0 nimmt zusätzlich die Inbox mit (Issue #21), aber nur
        alte **Protokoll**-Envelopes: `response` und `answer`. Die stapeln sich
        bei einem Agenten, der nur beauftragt und nie `mark_read` ruft. Tasks
        und Fragen bleiben ausdrücklich liegen — das ist Arbeitsvorrat, kein
        Protokoll, und niemand darf ihn im Hintergrund verschwinden lassen.
        Die Envelopes wandern ins Archiv und von dort nach `max_tage` ins
        Monatsarchiv (Issue #60). Deshalb ist `inbox_tage` sinnvoll
        kleiner als `max_tage`.
        """
        # Issue #60: nichts wird mehr gelöscht — Abgelaufenes wandert
        # zeilenweise in ein Monatsarchiv `<mailbox>/.archiv/<JJJJ-MM>.jsonl.gz`
        # (Feld `_ablage` = Herkunft). `.failed` hat die längere Frist: dort
        # liegt die einzige Kopie einer gescheiterten instruction (#15).
        jetzt = time.time()
        weg = 0
        fristen = ((self.archive, "inbox-archiv", max_tage),
                   (self.failed, "failed", failed_tage if failed_tage else max_tage),
                   (self.outbox, "outbox", max_tage))
        with self._lock():
            # Nie archivieren: Antworten, deren Task noch läuft bzw. auf eine
            # Rückfrage wartet (liegt dann noch in .processing/ oder inbox/).
            offen = {p.stem for o in (self.processing, self.inbox) for p in o.glob("*.json")}
            for ordner, ablage, tage in fristen:
                grenze = jetzt - tage * 86400
                for p in sorted(ordner.glob("*.json")):
                    try:
                        mtime = p.stat().st_mtime
                        if mtime >= grenze:
                            continue
                        if ablage == "outbox" and p.stem.removesuffix("-response") in offen:
                            continue
                        if not self._ins_monatsarchiv(p, ablage, mtime):
                            continue
                        p.unlink()
                        weg += 1
                    except OSError:
                        continue
        if inbox_tage > 0:
            grenze_inbox = time.time() - inbox_tage * 86400
            with self._lock():
                for p, env in _lese_ordner(self.inbox):
                    if env.get("kind") not in ("response", "answer"):
                        continue
                    try:
                        if p.stat().st_mtime >= grenze_inbox:
                            continue
                        os.replace(p, self.archive / p.name)
                        weg += 1
                    except OSError:
                        continue
        return weg


# --- Wartung über alle Mailboxen ------------------------------------------

def alle_mailboxen(root: str | os.PathLike) -> list["Mailbox"]:
    """Jede existierende Mailbox unter root (ungültige Ordnernamen ignoriert)."""
    basis = Path(root)
    if not basis.is_dir():
        return []
    out = []
    for p in sorted(basis.iterdir()):
        if not p.is_dir() or not AGENT_NAME_RE.fullmatch(p.name):
            continue
        try:
            out.append(Mailbox(basis, p.name))
        except (ValueError, OSError):
            continue
    return out


def _gzip_zeilen(roh: bytes) -> list[str]:
    """Zeilen aus angehängten gzip-Mitgliedern — tolerant gegen ein kaputtes
    Mitglied (Prozess beim Anhängen getötet, Platte voll). Ein einziges
    gzip.read() warf dann für den GANZEN Monat (zlib.error), obwohl alles
    davor und danach heil ist (Bug-Hunt 14.12.): kaputtes Mitglied
    überspringen, beim nächsten gzip-Kopf weiterlesen."""
    import zlib

    zeilen: list[str] = []
    pos = 0
    while pos < len(roh):
        d = zlib.decompressobj(31)
        try:
            daten = d.decompress(roh[pos:])
            heil = d.eof
        except zlib.error:
            daten, heil = b"", False
        if heil:
            zeilen += daten.decode("utf-8", "replace").splitlines()
            pos = len(roh) - len(d.unused_data)
            continue
        naechster = roh.find(b"\x1f\x8b\x08", pos + 1)
        if naechster < 0:
            break
        pos = naechster
    return zeilen


def pflege(
    root: str | os.PathLike, stale_alter: float, archiv_tage: float,
    inbox_tage: float = 0, stale_alter_sitzung: float | None = None,
    failed_tage: float = 0,
    watcher_weg: float | None = None,
    watcher_laeuft: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Periodische Mailbox-Pflege: verwaiste Tasks + alte Ablagen.

    Wird vom API-Prozess regelmäßig aufgerufen (main.py). Bewusst hier und
    nicht im Watcher: der Watcher ist genau der Prozess, der stirbt.

    `inbox_tage` reicht die Inbox-Rotation aus Issue #21 durch (nur alte
    response/answer, siehe `Mailbox.aufraeumen`). `stale_alter_sitzung` ist
    die längere Frist für Tasks, die eine interaktive Sitzung beansprucht hat
    (Issue #46, siehe `Mailbox.requeue_stale`).

    Issue #69: `watcher_laeuft` sind die Agenten, für die der Manager gerade
    wirklich einen Watcher hält (IST-Zustand, nicht der Wunsch in
    settings.json). Für alle anderen gilt bei MCP-Watcher-Ansprüchen die kurze
    Frist `watcher_weg`. Ohne die Liste (None) bleibt die Regel aus.
    """
    bericht: dict[str, Any] = {"requeued": [], "aufgegeben": [], "geloescht": 0}
    laufend = None if watcher_laeuft is None else set(watcher_laeuft)
    for box in alle_mailboxen(root):
        try:
            ohne_watcher = laufend is not None and box.agent not in laufend
            ergebnis = box.requeue_stale(
                stale_alter, max_alter_sitzung=stale_alter_sitzung,
                watcher_weg=watcher_weg if ohne_watcher else None)
            bericht["requeued"] += [f"{box.agent}/{t}" for t in ergebnis["requeued"]]
            bericht["aufgegeben"] += [f"{box.agent}/{t}" for t in ergebnis["aufgegeben"]]
            archiviert = box.aufraeumen(archiv_tage, inbox_tage, failed_tage)
            bericht["geloescht"] += archiviert
            # Issue #71: EIN Eintrag je Tag statt einem je Pflegelauf — fast
            # jeder Lauf archiviert ein, zwei Einträge, und die Zeilen
            # verdrängten alles Wichtige aus dem Ereignis-Log.
            fertig = box.pflege_tagesbilanz(archiviert)
            if fertig:
                n = fertig["anzahl"]
                menge = "1 alter Eintrag" if n == 1 else f"{n} alte Einträge"
                ereignisse.schreibe(root, box.agent, "pflege",
                                    f"{fertig['wann']} {menge} archiviert",
                                    anzahl=n, tag=fertig["tag"])
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            # Bug-Hunt M7: EIN kaputter Envelope (z. B. ungültige task_id)
            # hielt die Pflege für alle folgenden Mailboxen dauerhaft an
            print(f"[pflege] {box.agent}: übersprungen ({type(exc).__name__}: {exc})",
                  flush=True)
            continue
    return bericht
