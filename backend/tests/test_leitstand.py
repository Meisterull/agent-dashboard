"""Leitstand (Issue #80 B), reine Stdlib:

    cd backend && python -m tests.test_leitstand

Der Chat als Fenster auf eine echte Claude-Code-Sitzung, die als
Orchestrator auftritt: eigener gebundener Kanal mit Orchestrator-Identität,
Tunnel NUR auf die Leitstand-Maschine, je Nachricht ein `claude --print
--resume` per SSH, Freigaben im Chat, neue Post wird von selbst zugestellt.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

from tests.test_mcp_tools import _mcp_server_laden

AGENTS_YAML = """agents:
  - name: werkstatt
    connection: {{type: ssh, host: 192.0.2.10, user: dev, key_file: {key}, mcp_port: 9000}}
  - name: notebook
    connection: {{type: token}}
"""


def _frisch(ws: Path):
    ms = _mcp_server_laden(ws)
    from app import config
    config.DATA_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    key = ws / "key"
    key.write_text("x")
    config.AGENTS_YAML.write_text(AGENTS_YAML.format(key=key), encoding="utf-8")
    return ms, config


def test_kanal_und_tunnel_nur_mit_leitstand(ws: Path) -> None:
    """Ohne Leitstand: nichts Neues. Mit: ein Kanal `orchestrator` (alle Tools)
    und ein zweiter Tunnel NUR auf die Leitstand-Maschine, auf eigenem Port."""
    _ms, config = _frisch(ws)
    from app import leitstand, mcp_scope, mcp_tunnel
    scopes, _ = mcp_scope.compute_scopes(mcp_scope.agenten_fuer_kanaele())
    assert set(scopes) == {"werkstatt", "notebook"}, scopes
    assert leitstand.einstellung() == {"maschine": "", "workdir": "", "port": 9099, "post": True, "an": False}
    config.save_settings({"leitstand": {"maschine": "werkstatt", "workdir": "/srv/leit", "port": 9098}})
    scopes, warnungen = mcp_scope.compute_scopes(mcp_scope.agenten_fuer_kanaele())
    assert set(scopes) == {"werkstatt", "notebook", "orchestrator"} and not warnungen, (scopes, warnungen)
    assert scopes["orchestrator"]["tools"] is None, "der Orchestrator hat alle Tools"
    assert len({sc["port"] for sc in scopes.values()}) == 3, "eigener Port"
    assert "orchestrator" not in [a["name"] for a in config.load_agents_full()], \
        "der Leitstand-Kanal taucht NICHT als Agent auf (Listen, Gesundheit, Automatik)"
    mcp_scope.write_port_map(scopes)
    tunnel = mcp_tunnel._load_ssh_agents()
    assert set(tunnel) == {"werkstatt", "orchestrator@werkstatt"}, set(tunnel)
    t = tunnel["orchestrator@werkstatt"]
    assert t["host"] == "192.0.2.10" and t["remote_port"] == 9098 and t["ziel_port"] == scopes["orchestrator"]["port"]
    assert tunnel["werkstatt"]["remote_port"] == 9000, "der normale Tunnel der Maschine bleibt"
    assert leitstand.mcp_url() == "http://127.0.0.1:9098/mcp"
    # Leitstand auf einer Maschine ohne Schlüssel(-datei): kein Leitstand-Tunnel
    config.save_settings({"leitstand": {"maschine": "notebook", "workdir": "/x"}})
    assert "orchestrator@notebook" not in mcp_tunnel._load_ssh_agents()
    # kaputte Einstellung schaltet nur den Leitstand ab
    config.save_settings({"leitstand": "kaputt"})
    assert leitstand.kanal_agent() is None and "orchestrator" not in \
        mcp_scope.compute_scopes(mcp_scope.agenten_fuer_kanaele())[0]


def test_eingaben_werden_geprueft(ws: Path) -> None:
    _ms, config = _frisch(ws)
    from app import leitstand
    leitstand.pruefe_eingabe("werkstatt", "/srv/leit", 9099)
    leitstand.pruefe_eingabe("", "", 0)   # leer = ausschalten
    for maschine, ordner, port, satz in (("gibtsnicht", "/x", 9099, "gibt es nicht"),
                                         ("notebook", "/x", 9099, "SSH-Maschine"),
                                         ("werkstatt", "", 9099, "Arbeitsverzeichnis"),
                                         ("werkstatt", "/x\nrm", 9099, "Arbeitsverzeichnis"),
                                         ("werkstatt", "/x", 80, "Port"),
                                         ("werkstatt", "/x", 9000, "MCP-Port der Maschine selbst")):
        try:
            leitstand.pruefe_eingabe(maschine, ordner, port)
            raise AssertionError(f"{maschine}/{ordner!r}/{port} darf nicht durchgehen")
        except leitstand.LeitstandFehler as exc:
            assert satz in str(exc), (satz, str(exc))


class _Strom:
    def __init__(self, zeilen, warte_auf=None):
        self.zeilen, self.warte_auf = list(zeilen), warte_auf

    async def readline(self):
        import asyncio
        if self.warte_auf is not None and not self.zeilen:
            await self.warte_auf.wait()
        await asyncio.sleep(0)
        return self.zeilen.pop(0) if self.zeilen else ""

    async def read(self):
        return "".join(self.zeilen)


class _Prozess:
    def __init__(self, stdout, stderr=()):
        self.stdout, self.stderr = stdout, _Strom(stderr)
        self.eingabe = ""
        self.stdin = self

    def write(self, text):
        self.eingabe += text

    def write_eof(self):
        pass

    async def wait(self):
        return None


class _Verbindung:
    """Spielt die SSH-Verbindung zur Leitstand-Maschine: je Lauf ein Prozess
    mit vorgegebenem stream-json; `run` merkt sich Kill/Aufräumen."""

    def __init__(self, laeufe):
        self.laeufe, self.befehle, self.runs, self.prozesse = list(laeufe), [], [], []

    async def create_process(self, zeile, encoding=None):
        self.befehle.append(zeile)
        p = self.laeufe.pop(0)
        self.prozesse.append(p)
        return p

    async def run(self, zeile, check=False, timeout=None):
        self.runs.append(zeile)
        if "kill -TERM" in zeile and self.prozesse and self.prozesse[-1].stdout.warte_auf is not None:
            self.prozesse[-1].stdout.warte_auf.set()


def _json_zeilen(*ereignisse):
    import json
    return [json.dumps(e) + "\n" for e in ereignisse]


def _mit_verbindung(verbindung):
    import contextlib
    from types import SimpleNamespace

    from app import remote_files

    @contextlib.asynccontextmanager
    async def nutze(name):
        assert name == "werkstatt"
        yield SimpleNamespace(conn=verbindung)
    remote_files._nutze = nutze


INIT = {"type": "system", "subtype": "init", "session_id": "11111111-aaaa", "model": "claude-opus-5-5"}


def test_befehlszeile(ws: Path) -> None:
    """Die eine Shell-Zeile: Text über stdin, eigene MCP-Konfiguration nur mit
    dem Orchestrator-Kanal, Freigabe-Tool, Lesen frei — und nichts Ungeprüftes."""
    import shlex
    _ms, config = _frisch(ws)
    from app import leitstand
    config.save_settings({"leitstand": {"maschine": "werkstatt", "workdir": "/srv/leit stand", "port": 9098}})
    e = leitstand.einstellung()
    zeile = leitstand.befehl(e, "abcdef0123456789", "11111111-aaaa", "opus", "high")
    rest = zeile.split('exec "$CL" ', 1)[1]
    teile = shlex.split(rest)
    wert = lambda schalter: teile[teile.index(schalter) + 1]
    assert "cd '/srv/leit stand' || exit 3" in zeile
    assert 'echo $$ > "$HOME/.agent-dashboard/leitstand/abcdef0123456789.pid"' in zeile
    assert "export CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT=1020000;" in zeile, "Freigabe-Frist 900 s + 120 s"
    assert "--strict-mcp-config" in teile
    assert wert("--mcp-config") == '{"mcpServers": {"dashboard": {"type": "http", "url": "http://127.0.0.1:9098/mcp"}}}'
    assert wert("--allowed-tools") == "mcp__dashboard,Read,Glob,Grep"
    assert wert("--permission-prompt-tool") == "mcp__dashboard__freigabe"
    assert (wert("--resume"), wert("--model"), wert("--effort")) == ("11111111-aaaa", "opus", "high")
    assert "orchestrator" in wert("--append-system-prompt")
    ohne = shlex.split(leitstand.befehl(e, "abcdef0123456789").split('exec "$CL" ', 1)[1])
    assert "--resume" not in ohne and "--model" not in ohne and "--effort" not in ohne
    for args in (("x; rm",), ("abcdef0123456789", "1; rm"), ("abcdef0123456789", None, "gpt"),
                 ("abcdef0123456789", None, "", "ultra")):
        try:
            leitstand.befehl(e, *args)
            raise AssertionError(f"{args} darf nicht in die Zeile")
        except leitstand.LeitstandFehler:
            pass


def test_lauf_live_und_ergebnis(ws: Path) -> None:
    import asyncio
    _ms, config = _frisch(ws)
    from app import leitstand
    config.save_settings({"leitstand": {"maschine": "werkstatt", "workdir": "/srv/leit"}})
    v = _Verbindung([_Prozess(_Strom(_json_zeilen(
        INIT,
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1", "name": "mcp__dashboard__send_task", "input": {"to": "erp"}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "content": "ok"}]}},
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t2", "name": "Bash", "input": {"command": "ls"}}]}},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "Auftrag ist raus."}]}},
        {"type": "result", "subtype": "success", "is_error": False, "result": "Auftrag ist raus.",
         "session_id": "11111111-aaaa", "total_cost_usd": 0.0123,
         "permission_denials": [{"tool_name": "Bash"}]}) + ["kein json\n"]))])
    _mit_verbindung(v)
    live = []

    async def on_tool(name):
        live.append(name)
    erg = asyncio.run(leitstand.lauf("Bitte erp beauftragen", None, "", "", on_tool, lambda: False, "abcdef0123456789"))
    assert live == ["send_task", "Bash"], live
    assert erg["text"] == "Auftrag ist raus." and erg["session_id"] == "11111111-aaaa" and erg["modell"] == "claude-opus-5-5"
    assert erg["kosten"] == 0.0123 and erg["verweigert"] == ["Bash"] and not erg["abgebrochen"]
    assert [c["name"] for c in erg["tool_calls"]] == ["send_task", "Bash"]
    assert v.prozesse[0].eingabe == "Bitte erp beauftragen", "Text über stdin, nicht in der Zeile"
    assert "Bitte erp" not in v.befehle[0]
    assert any("rm -f" in r and "abcdef0123456789.pid" in r for r in v.runs), "PID-Datei wird aufgeräumt"


def test_lauf_abbrechen_und_rueckfall(ws: Path) -> None:
    import asyncio
    _ms, config = _frisch(ws)
    from app import leitstand
    config.save_settings({"leitstand": {"maschine": "werkstatt", "workdir": "/srv/leit"}})
    # Abbrechen: tötet den Prozess über die PID-Datei
    stopp = {"jetzt": False}
    async def ablauf():
        warte = asyncio.Event()
        v = _Verbindung([_Prozess(_Strom(_json_zeilen(INIT), warte_auf=warte))])
        _mit_verbindung(v)

        async def on_tool(name):
            pass
        aufgabe = asyncio.create_task(leitstand.lauf("x", "11111111-aaaa", "", "", on_tool,
                                                     lambda: stopp["jetzt"], "abcdef0123456789"))
        await asyncio.sleep(0.2)
        stopp["jetzt"] = True
        return await asyncio.wait_for(aufgabe, 5), v
    erg, v = asyncio.run(ablauf())
    assert erg["abgebrochen"] is True
    assert any('kill -TERM "$(cat "$HOME/.agent-dashboard/leitstand/abcdef0123456789.pid")"' in r for r in v.runs), v.runs
    # --resume scheitert sofort ohne Antwort (Transkript weg) → EINMAL neu
    weg = {"type": "result", "subtype": "error_during_execution", "is_error": True,
           "errors": ["No conversation found with session ID: 11111111-aaaa"], "session_id": "11111111-aaaa"}
    gut = {"type": "result", "subtype": "success", "is_error": False, "result": "neu da", "session_id": "22222222-bbbb"}
    v = _Verbindung([_Prozess(_Strom(_json_zeilen(weg))), _Prozess(_Strom(_json_zeilen(INIT, gut)))])
    _mit_verbindung(v)
    erg = asyncio.run(leitstand.lauf("x", "11111111-aaaa", "", "", None, None, "abcdef0123456789"))
    assert erg["neu_begonnen"] is True and erg["session_id"] == "22222222-bbbb" and erg["text"] == "neu da"
    assert "--resume" in v.befehle[0] and "--resume" not in v.befehle[1]
    # nach echter Arbeit KEIN zweiter Lauf, sondern der Fehler
    arbeit = {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t", "name": "Read", "input": {}}]}}
    budget = {"type": "result", "subtype": "error_max_budget_usd", "is_error": True,
              "errors": ["Reached maximum budget ($0.10)"], "session_id": "11111111-aaaa"}
    v = _Verbindung([_Prozess(_Strom(_json_zeilen(INIT, arbeit, budget)))])
    _mit_verbindung(v)
    erg = asyncio.run(leitstand.lauf("x", "11111111-aaaa", "", "", None, None, "abcdef0123456789"))
    assert len(v.befehle) == 1 and "maximum budget" in erg["fehler"] and "neu_begonnen" not in erg
    # Claude Code fehlt: stderr kommt als Klartext an
    v = _Verbindung([_Prozess(_Strom([]), ["claude nicht gefunden\n"])])
    _mit_verbindung(v)
    erg = asyncio.run(leitstand.lauf("x", None, "", "", None, None, "abcdef0123456789"))
    assert erg["fehler"] == "claude nicht gefunden", erg
    # ohne Leitstand: Klartext
    config.save_settings({"leitstand": {}})
    try:
        asyncio.run(leitstand.lauf("x"))
        raise AssertionError("ohne Leitstand darf nichts laufen")
    except leitstand.LeitstandFehler as exc:
        assert "kein Leitstand" in str(exc)


def test_chat_speichert_art_und_sitzung(ws: Path) -> None:
    import importlib
    import os
    os.environ["WORKSPACE_DIR"] = str(ws)
    from app import chat_store
    store = importlib.reload(chat_store)
    store._init_done = False
    assert store.leitstand_stand(None) == {"art": "", "sid": "", "neu": True}
    assert store.leitstand_stand("x") == {"art": "", "sid": "", "neu": True}
    store.save("x", [{"role": "user", "content": "hallo"},
                     {"role": "assistant", "content": "da", "tool_calls": [{"id": "t", "name": "inbox", "input": {}}],
                      "modell": "claude-opus-5-5", "reasoning": "high", "maschine": "werkstatt",
                      "kosten": 0.01, "sitzung": "11111111-aaaa"}])
    assert store.leitstand_stand("x") == {"art": "", "sid": "", "neu": False}
    assert store.setze_leitstand("x", "leitstand", "11111111-aaaa") is True
    assert store.leitstand_stand("x") == {"art": "leitstand", "sid": "11111111-aaaa", "neu": False}
    store.setze_leitstand("x", "leitstand")
    assert store.leitstand_stand("x")["sid"] == "11111111-aaaa", "ohne sid bleibt die alte"
    assert store.list_sessions()[0]["art"] == "leitstand"
    assert store.letzte_leitstand_session() == "x"
    store.save("y", [{"role": "user", "content": "📬 Neue Post", "zustellung": True}])
    assert store.letzte_leitstand_session() == "x", "nur Leitstand-Unterhaltungen"
    assert store.display_messages("y")[0]["zustellung"] is True
    a = store.display_messages("x")[1]
    assert (a["maschine"], a["kosten"], a["sitzung"], a["modell"]) == ("werkstatt", 0.01, "11111111-aaaa", "claude-opus-5-5")


def test_post_zustellung(ws: Path) -> None:
    """Neue Post: Bestand beim ersten Blick nur merken; System-Notizen und
    Erinnerungs-Kopien zählen nicht; nichts doppelt; höchstens 6× je Stunde."""
    _ms, _config = _frisch(ws)
    from app import leitstand
    from app.mailbox import Mailbox
    root = ws / "mailboxes"
    box = Mailbox(root, "orchestrator")
    box.post({"kind": "response", "sender": "erp", "to": "orchestrator", "result": "alt", "reply_to": "t0"})
    assert leitstand.neue_post(root) == [], "Bestand wird beim ersten Mal nur gemerkt"
    a = box.post({"kind": "response", "sender": "erp", "to": "orchestrator", "result": "Bericht liegt im Ordner", "reply_to": "t1"})
    box.post({"kind": "message", "sender": "orchestrator", "to": "orchestrator", "text": "Pflege-Notiz", "weckt": False})
    box.post({"kind": "message", "sender": "erp", "to": "orchestrator", "text": "Erinnerung", "erinnerung_mensch": True})
    q = box.post({"kind": "question", "sender": "planer", "to": "orchestrator", "question": "Welche Datenbank?\n Postgres?"})
    neu = leitstand.neue_post(root)
    assert sorted(e["id"] for e in neu) == sorted([a["id"], q["id"]]), [e["id"] for e in neu]
    text = leitstand.post_text(neu)
    zeilen = text.splitlines()
    assert zeilen[0] == "📬 Neue Post im Orchestrator-Postfach (2):"
    assert sorted(zeilen[1:3]) == sorted([f"- Ergebnis {a['id']} von erp: Bericht liegt im Ordner",
                                          f"- Rückfrage {q['id']} von planer: Welche Datenbank? Postgres?"]), zeilen
    assert "inbox()" in zeilen[-1] and "mark_read" in zeilen[-1]
    leitstand.zugestellt(root, neu, jetzt=1000.0)
    assert leitstand.neue_post(root) == [], "nichts doppelt"
    for i in range(5):
        leitstand.zugestellt(root, [], jetzt=1000.0 + i)
    assert leitstand.darf_zustellen(root, jetzt=1100.0) is False, "6 in der letzten Stunde → Deckel"
    assert leitstand.darf_zustellen(root, jetzt=1000.0 + 3601) is True, "eine Stunde später wieder"
    # ohne Leitstand-Unterhaltung bleibt es beim Merken; ein frischer Stand ohne Datei:
    (root / "orchestrator" / leitstand.POST_DATEI).unlink()
    assert leitstand.neue_post(root, beim_ersten_mal_nur_merken=False) != []


TESTS = [test_kanal_und_tunnel_nur_mit_leitstand,
         test_eingaben_werden_geprueft,
         test_befehlszeile,
         test_lauf_live_und_ergebnis,
         test_lauf_abbrechen_und_rueckfall,
         test_chat_speichert_art_und_sitzung,
         test_post_zustellung]


def main() -> None:
    for test in TESTS:
        tmp = Path(tempfile.mkdtemp(prefix="leitstand-"))
        try:
            test(tmp)
            print(f"OK  {test.__name__}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print(f"alle {len(TESTS)} Tests zum Leitstand grün")


if __name__ == "__main__":
    main()
