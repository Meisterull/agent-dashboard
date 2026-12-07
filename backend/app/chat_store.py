"""SQLite-Persistenz für Chat-Sessions (/workspace/chat.db).

Speichert die komplette neutrale LLM-History (user/assistant+tool_calls/tool)
pro Session — damit überleben Gespräche Container-Neustarts und der
Orchestrator behält seinen Kontext. Nach jedem Turn wird die Session komplett
neu geschrieben (Sessions sind klein, das ist robuster als Delta-Tracking).

Je Session stehen außerdem Modell und Reasoning-Stufe (Issue #80): leer =
Standard aus den Einstellungen. Womit eine einzelne Antwort entstand, steht an
der Assistant-Nachricht selbst (`modell`, `reasoning`).
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path
from typing import Any

DB_PATH = Path(os.environ.get("WORKSPACE_DIR", "/workspace")) / "chat.db"

_lock = threading.Lock()
_init_done = False


def _conn() -> sqlite3.Connection:
    """Neue Verbindung. Immer in `closing(...)` benutzen: `with con:` committet
    nur die Transaktion, es schließt die Verbindung NICHT."""
    global _init_done
    con = sqlite3.connect(DB_PATH)
    con.execute("PRAGMA journal_mode=WAL")
    if not _init_done:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
              id      TEXT PRIMARY KEY,
              title   TEXT NOT NULL DEFAULT '',
              created REAL NOT NULL,
              updated REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS messages (
              session_id TEXT NOT NULL,
              idx        INTEGER NOT NULL,
              payload    TEXT NOT NULL,
              PRIMARY KEY (session_id, idx)
            );
            """
        )
        # Issue #80: Modell + Reasoning je Unterhaltung — bestehende
        # Datenbanken bekommen die Spalten nachgezogen.
        spalten = {r[1] for r in con.execute("PRAGMA table_info(sessions)")}
        # #80 B: `art` = "" (eingebauter Orchestrator) | "leitstand", und die
        # Claude-Code-Sitzung des Leitstands, die die Unterhaltung fortsetzt
        for spalte in ("model", "reasoning", "art", "leitstand_sid"):
            if spalte not in spalten:
                con.execute(f"ALTER TABLE sessions ADD COLUMN {spalte} TEXT NOT NULL DEFAULT ''")
        con.commit()
        _init_done = True
    return con


def einstellung(session_id: str | None) -> dict[str, str]:
    """Gewähltes Modell + Stufe der Unterhaltung ("" = Standard)."""
    if not session_id:
        return {"model": "", "reasoning": ""}
    with _lock, closing(_conn()) as con, con:
        zeile = con.execute("SELECT model, reasoning FROM sessions WHERE id=?",
                            (session_id,)).fetchone()
    return {"model": zeile[0], "reasoning": zeile[1]} if zeile else {"model": "", "reasoning": ""}


def leitstand_stand(session_id: str | None) -> dict[str, str]:
    """Wer antwortet in der Unterhaltung, und welche Claude-Code-Sitzung —
    `art` "" = eingebauter Orchestrator (auch: Unterhaltung gibt es noch nicht)."""
    if not session_id:
        return {"art": "", "sid": "", "neu": True}
    with _lock, closing(_conn()) as con, con:
        zeile = con.execute("SELECT art, leitstand_sid FROM sessions WHERE id=?",
                            (session_id,)).fetchone()
    return {"art": zeile[0], "sid": zeile[1], "neu": False} if zeile else {"art": "", "sid": "", "neu": True}


def letzte_leitstand_session() -> str | None:
    """Die zuletzt benutzte Leitstand-Unterhaltung — dorthin geht neue Post."""
    with _lock, closing(_conn()) as con, con:
        zeile = con.execute("SELECT id FROM sessions WHERE art='leitstand' "
                            "ORDER BY updated DESC LIMIT 1").fetchone()
    return zeile[0] if zeile else None


def setze_leitstand(session_id: str, art: str, sid: str | None = None) -> bool:
    with _lock, closing(_conn()) as con, con:
        cur = con.execute("UPDATE sessions SET art=? WHERE id=?", (art, session_id))
        if sid is not None:
            con.execute("UPDATE sessions SET leitstand_sid=? WHERE id=?", (sid, session_id))
    return cur.rowcount > 0


def setze_einstellung(session_id: str, model: str | None = None,
                      reasoning: str | None = None) -> bool:
    """Modell/Stufe an einer BESTEHENDEN Unterhaltung merken (None = lassen).
    Legt keine an — sonst stünde eine leere Unterhaltung in der Liste, nur
    weil jemand am Schalter gedreht hat. Rückgabe: gab es sie?"""
    with _lock, closing(_conn()) as con, con:
        gibt = con.execute("SELECT 1 FROM sessions WHERE id=?", (session_id,)).fetchone() is not None
        if gibt and model is not None:
            con.execute("UPDATE sessions SET model=? WHERE id=?", (model, session_id))
        if gibt and reasoning is not None:
            con.execute("UPDATE sessions SET reasoning=? WHERE id=?", (reasoning, session_id))
    return gibt


def load(session_id: str) -> list[dict[str, Any]]:
    with _lock, closing(_conn()) as con, con:
        rows = con.execute(
            "SELECT payload FROM messages WHERE session_id=? ORDER BY idx",
            (session_id,),
        ).fetchall()
    return [json.loads(r[0]) for r in rows]


def save(session_id: str, messages: list[dict[str, Any]]) -> None:
    title = ""
    for m in messages:
        if m.get("role") == "user":
            title = str(m.get("content", ""))[:80]
            break
    now = time.time()
    with _lock, closing(_conn()) as con, con:
        con.execute(
            "INSERT INTO sessions (id, title, created, updated) VALUES (?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET updated=excluded.updated, title=excluded.title",
            (session_id, title, now, now),
        )
        con.execute("DELETE FROM messages WHERE session_id=?", (session_id,))
        con.executemany(
            "INSERT INTO messages (session_id, idx, payload) VALUES (?,?,?)",
            [
                (session_id, i, json.dumps(m, ensure_ascii=False))
                for i, m in enumerate(messages)
            ],
        )


def list_sessions(limit: int = 50) -> list[dict[str, Any]]:
    with _lock, closing(_conn()) as con, con:
        rows = con.execute(
            "SELECT s.id, s.title, s.updated, "
            "(SELECT COUNT(*) FROM messages m WHERE m.session_id = s.id), "
            "s.model, s.reasoning, s.art "
            "FROM sessions s ORDER BY s.updated DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [
        {"id": r[0], "title": r[1], "updated": r[2], "messages": r[3],
         "model": r[4], "reasoning": r[5], "art": r[6]} for r in rows
    ]


def delete_session(session_id: str) -> bool:
    with _lock, closing(_conn()) as con, con:
        cur = con.execute("DELETE FROM sessions WHERE id=?", (session_id,))
        con.execute("DELETE FROM messages WHERE session_id=?", (session_id,))
    return cur.rowcount > 0


def display_messages(session_id: str) -> list[dict[str, Any]]:
    """History in das Anzeige-Format des Frontends übersetzen.

    Tool-Ergebnisse (role=tool) bleiben außen vor; bei Assistant-Nachrichten
    interessieren Text + Namen der Tool-Calls (wie ChatOut.tool_calls).
    """
    out = []
    for m in load(session_id):
        role = m.get("role")
        if role == "user":
            eintrag_u: dict[str, Any] = {"role": "user", "text": m.get("content", "")}
            if m.get("zustellung"):
                eintrag_u["zustellung"] = True   # #80 B: vom Dashboard zugestellte Post
            out.append(eintrag_u)
        elif role == "assistant":
            entry: dict[str, Any] = {"role": "assistant", "text": m.get("content") or ""}
            if m.get("tool_calls"):
                entry["toolCalls"] = [
                    {"name": tc.get("name", "?")} for tc in m["tool_calls"]
                ]
            # womit die Antwort entstand (Issue #80; ältere Nachrichten: nichts)
            if m.get("modell"):
                entry["modell"] = m["modell"]
                entry["stufe"] = m.get("reasoning") or ""
                if m.get("reasoning_ignoriert"):
                    entry["stufe_ignoriert"] = True
            # Leitstand (#80 B): Maschine, Kosten, Sitzung zum Übernehmen
            for feld in ("maschine", "kosten", "sitzung", "verweigert"):
                if m.get(feld):
                    entry[feld] = m[feld]
            out.append(entry)
    return out
