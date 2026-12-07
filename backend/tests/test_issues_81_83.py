"""Issues #81–#83 (07.12.2026), reine Stdlib:

    cd backend && python -m tests.test_issues_81_83

  #82  Gesundheit: die Claude-Sitzungen einer Maschine (letzte 24 h) aus
       ihren Transkripten — Kontext der letzten Anfrage, Alter,
       Kompaktierungen, Subagenten; Ampel nach Einstellung, Push „Sitzung
       groß" je Sitzung und Stufe einmal (Default aus); nichts Persönliches
       (keine Zeit der letzten Menschen-Eingabe) verlässt die Maschine.
  #83  Ereignis-Log: „bearbeitet 13 h (lag 2 min)" statt „lag 765 min";
       thread_note und das Transkript der Sitzung sind Lebenszeichen für
       beanspruchte Sitzungs-Tasks (Watcher-Ansprüche bleiben unberührt).
  #81  Frische Sitzung im Handbetrieb: ab Kontext/Alter, bei neuem Vorgang ab
       kleinerem Kontext; nie, solange ein Mensch in der Ruhezeit getippt hat;
       die Inbox-Wache startet den Helfer und merkt die Post NICHT als
       gemeldet; der Watcher (Zustellung in die Sitzung) sichert erst den
       Stand, dann /clear; Schwellen je Agent über session_status.
"""
from __future__ import annotations

import asyncio
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from tests.test_issues_73_80 import _WacheClient, _frisch
from tests.test_mcp_tools import _tools

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).isoformat().replace("+00:00", "Z")


def _transkript(pfad: Path, start: float, kontext: int, mensch: float | None = None,
                dashboard: float | None = None, kompakt: int = 0, arbeitet: bool = False,
                fuell_mb: float = 0.0) -> Path:
    """Ein Transkript wie Claude Code es schreibt — so weit, wie es hier zählt."""
    pfad.parent.mkdir(parents=True, exist_ok=True)
    z = [{"type": "permission-mode"},
         {"type": "user", "timestamp": _iso(start), "cwd": "/srv/arbeit/projekt",
          "origin": {"kind": "human"}, "message": {"content": "los geht's"}}]
    for i in range(kompakt):
        z.append({"type": "system", "subtype": "compact_boundary", "timestamp": _iso(start + 10 + i)})
    if fuell_mb:
        z.append({"type": "attachment", "x": "y" * int(fuell_mb * 1e6)})
    if mensch:
        z.append({"type": "user", "timestamp": _iso(mensch), "origin": {"kind": "human"},
                  "message": {"content": [{"type": "text", "text": "mach weiter"}]}})
    if dashboard:
        # vom Dashboard getippt — zählt nicht als Mensch
        z.append({"type": "user", "timestamp": _iso(dashboard), "origin": {"kind": "human"},
                  "message": {"content": "[Dashboard-Automatik · Task t9] tu was"}})
    ende = max(t for t in (start, mensch, dashboard) if t) + 5
    z.append({"type": "assistant", "timestamp": _iso(ende),
              "message": {"model": "claude-opus-5-5", "stop_reason": "tool_use" if arbeitet else "end_turn",
                          "usage": {"input_tokens": 2, "cache_read_input_tokens": kontext - 1002,
                                    "cache_creation_input_tokens": 1000, "output_tokens": 50}}})
    if arbeitet:
        z.append({"type": "user", "timestamp": _iso(ende + 1), "toolUseResult": {},
                  "message": {"content": [{"type": "tool_result"}]}})
    pfad.write_text("\n".join(json.dumps(x, separators=(",", ":")) for x in z) + "\n", encoding="utf-8")
    return pfad


def _task(box, task_id: str, thread: str | None = None) -> dict:
    from app.mailbox import Task
    box.put_task(Task(task_id=task_id, agent=box.agent, instruction=f"auftrag {task_id}",
                      sender="chef", thread=thread))
    return {"task_id": task_id}


def _wache(ws: Path):
    import inbox_wache as iw
    iw.PROJEKTE = ws / "projects"
    iw.SITZUNG_DATEI = ws / "wache.sitzung.json"
    iw.PID_DIR = ws / "wache-pids"
    for var in ("CLAUDE_CODE_SESSION_ID", "TMUX_PANE"):
        os.environ.pop(var, None)
    return iw


# --- #82 --------------------------------------------------------------------

def test_sitzung_lesen_aus_dem_transkript(ws: Path) -> None:
    iw = _wache(ws)
    jetzt = time.time()
    sid = "11111111-2222-3333-4444-555555555555"
    p = _transkript(ws / "projects" / "-srv-arbeit" / f"{sid}.jsonl", jetzt - 30 * 3600, 470_000,
                    mensch=jetzt - 3600, dashboard=jetzt - 60, kompakt=3)
    unter = p.with_suffix("") / "subagents"
    unter.mkdir(parents=True)
    for i in range(2):
        (unter / f"agent-{i}.jsonl").write_text("{}\n")
    s = iw.sitzung_lesen(p, jetzt)
    assert s["kontext"] == 470_000 and s["modell"] == "claude-opus-5-5", s
    assert s["kompaktierungen"] == 3 and s["subagenten"] == 2, s
    assert 29.9 <= s["alter_h"] <= 30.1 and s["projekt"] == "/srv/arbeit/projekt", s
    assert s["frei"] is True, "die letzte Antwort ist fertig"
    assert abs(s["mensch"] - (jetzt - 3600)) < 2, "die Dashboard-Eingabe zählt nicht als Mensch"
    # mitten in Werkzeug-Aufrufen: nicht frei
    q = _transkript(ws / "projects" / "-srv-arbeit" / "22222222-2222-3333-4444-555555555555.jsonl",
                    jetzt - 600, 90_000, arbeitet=True)
    assert iw.sitzung_lesen(q, jetzt)["frei"] is False
    # groß: nur das Ende wird gelesen, gezählt wird trotzdem alles
    gross = _transkript(ws / "projects" / "-srv-arbeit" / "33333333-2222-3333-4444-555555555555.jsonl",
                        jetzt - 7200, 650_000, kompakt=2, fuell_mb=4.0)
    g = iw.sitzung_lesen(gross, jetzt)
    assert g["kontext"] == 650_000 and g["kompaktierungen"] == 2 and g["groesse_mb"] >= 4, g
    # Liste: nur die letzten 24 h, größter Kontext zuerst
    alt = _transkript(ws / "projects" / "-srv-alt" / "44444444-2222-3333-4444-555555555555.jsonl",
                      jetzt - 90 * 3600, 999_000)
    os.utime(alt, (jetzt - 30 * 3600, jetzt - 30 * 3600))
    liste = iw.sitzungen(24, jetzt)
    assert [x["kontext"] for x in liste] == [650_000, 470_000, 90_000], [x["kontext"] for x in liste]
    # Zählen über die Blockgrenze hinweg
    datei = ws / "zaehl.bin"
    muster = b'"subtype":"compact_boundary"'
    datei.write_bytes(b"x" * ((8 << 20) - 10) + muster + b"y" * 100 + muster)
    assert iw._zaehle(datei, muster) == 2
    # Kommandozeile: --sitzungen gibt JSON aus
    aus = io.StringIO()
    sys.argv = ["inbox_wache.py", "--sitzungen"]
    with contextlib.redirect_stdout(aus):
        assert iw.main() == 0
    assert len(json.loads(aus.getvalue())["sitzungen"]) == 3


def test_gesundheit_sitzungen_und_ampel(ws: Path) -> None:
    _ms, config, _ae = _frisch(ws)
    from app import ereignisse, gesundheit as g
    roh = {"sitzungen": [
        {"id": "aaaaaaaa-1111-2222-3333-444444444444", "projekt": "/srv/a", "kontext": 650_000,
         "alter_h": 5, "kompaktierungen": 4, "subagenten": 1, "frei": True,
         "mensch": 1765000000.0, "transkript": "/home/dev/.claude/projects/x/a.jsonl", "letzte": 1.0},
        {"id": "bbbbbbbb-1111-2222-3333-444444444444", "kontext": 120_000, "alter_h": 30},
        {"id": "kein; gueltiger name", "kontext": 1}]}
    liste = g.sitzungen_auswerten("Willkommen\n" + json.dumps(roh))
    assert [s["id"][:8] for s in liste] == ["aaaaaaaa", "bbbbbbbb"], liste
    assert "mensch" not in liste[0] and "transkript" not in liste[0], "nichts Persönliches"
    try:
        g.sitzungen_auswerten("kaputt")
        raise AssertionError("unlesbar muss auffallen")
    except ValueError:
        pass
    e = g.ampel_einstellung({})
    assert [g.sitzung_ampel(s, e) for s in liste] == ["rot", "gelb"]
    assert g.sitzung_ampel({"kontext": 100, "alter_h": 1}, e) == "gruen"
    eigen = g.ampel_einstellung({"sitzung_ampel": {"rot_kontext": 900_000}})
    assert g.sitzung_ampel(liste[0], eigen) == "gelb"
    # Ampel-Spalte in der Übersicht: die schlimmste Sitzung zählt
    g.merke("werkstatt", {"erreichbar": True, "claude": {"pfad": "/x", "version": "2.1.337"},
                          "sitzungen": {"liste": liste, "geprueft": "2026-12-07T10:00:00+01:00"}})
    zeile = next(z for z in g.zeilen(ws / "mailboxes", set()) if z["agent"] == "werkstatt")
    assert zeile["ampel"]["sitzung"] == "rot", zeile["ampel"]
    assert [s["ampel"] for s in zeile["fern"]["sitzungen"]["liste"]] == ["rot", "gelb"]
    # nur den Sitzungs-Teil ersetzen
    g.merke_sitzungen("werkstatt", {"liste": [], "geprueft": "x"})
    zeile = next(z for z in g.zeilen(ws / "mailboxes", set()) if z["agent"] == "werkstatt")
    assert zeile["ampel"]["sitzung"] == "grau" and zeile["fern"]["claude"]["version"] == "2.1.337"
    # Push: Default aus; an → je Sitzung und Stufe einmal
    root = ws / "mailboxes"
    (root / "werkstatt").mkdir(parents=True, exist_ok=True)
    stand = {"liste": liste}
    assert g.sitzung_hinweise(root, "werkstatt", stand, {}) == []
    an = {"sitzung_ampel": {"push": True}}
    erst = g.sitzung_hinweise(root, "werkstatt", stand, an)
    assert [x["details"]["stufe"] for x in erst] == ["rot", "gelb"], erst
    assert erst[0]["schwere"] == "warnung" and "650k" in erst[0]["text"], erst[0]
    assert g.sitzung_hinweise(root, "werkstatt", stand, an) == [], "nicht zweimal"
    liste[1]["kontext"] = 700_000            # gelb → rot: eine neue Meldung
    assert [x["details"]["stufe"] for x in g.sitzung_hinweise(root, "werkstatt", stand, an)] == ["rot"]
    assert ereignisse.lies(root, "werkstatt")["eintraege"][0]["art"] == "sitzung_gross"


def test_gesundheit_sitzungen_fern_ueber_ssh(ws: Path) -> None:
    """Das Skript geht per stdin auf die Maschine; Fehler werden zum Befund."""
    _ms, _config, _ae = _frisch(ws)
    from app import gesundheit as g, remote_files

    class Erg:
        def __init__(self, rc, out="", err=""):
            self.exit_status, self.stdout, self.stderr = rc, out, err

    gesehen = {}

    class Conn:
        def __init__(self, erg):
            self.erg = erg

        async def run(self, befehl, check=False, input=None, timeout=None):
            gesehen.update(befehl=befehl, input=input)
            return self.erg

    class V:
        def __init__(self, erg):
            self.conn = Conn(erg)

    def nutze(erg):
        @contextlib.asynccontextmanager
        async def _n(_name):
            yield V(erg)
        return _n

    alt = remote_files._nutze
    try:
        remote_files._nutze = nutze(Erg(0, json.dumps({"sitzungen": [
            {"id": "aaaaaaaa-1111-2222-3333-444444444444", "kontext": 5}]})))
        stand = asyncio.run(g.sitzungen_fern("werkstatt"))
        assert stand["liste"][0]["kontext"] == 5, stand
        assert gesehen["befehl"].startswith("python3 - --sitzungen")
        assert "def sitzung_lesen" in gesehen["input"], "das Skript kommt auf stdin"
        remote_files._nutze = nutze(Erg(127, err="python3: not found"))
        assert asyncio.run(g.sitzungen_fern("werkstatt"))["fehler"] == "python3 fehlt auf der Maschine"
    finally:
        remote_files._nutze = alt


# --- #83 --------------------------------------------------------------------

def test_log_trennt_bearbeitung_und_liegezeit(ws: Path) -> None:
    _frisch(ws)
    from app import ereignisse
    from app.mailbox import Mailbox
    root = ws / "mailboxes"
    e = ereignisse.lauf_ereignisse(root, "dev", "t1", "done",
                                   "2026-12-06T08:02:00+01:00", "2026-12-07T09:00:00+01:00",
                                   None, None, erstellt_at="2026-12-06T08:00:00+01:00")
    assert e[0]["text"] == "abgeschlossen · bearbeitet 25 h (lag 2 min)", e[0]["text"]
    assert e[0]["details"]["bearbeitung"] == 89880.0 and e[0]["details"]["liegezeit"] == 120.0
    # über drei Tage in Tagen
    lang = ereignisse.lauf_ereignisse(root, "dev", "t2", "done", "2026-12-01T08:00:00+01:00",
                                      "2026-12-05T08:00:00+01:00", None, None)
    assert lang[0]["text"] == "abgeschlossen · bearbeitet 4 Tage", lang[0]["text"]
    # Ende zu Ende über die Mailbox: created_at → claimed_at → complete
    box = Mailbox(root, "werk")
    env = _task(box, "t-ende")
    box.claim_task(env["task_id"])
    box.write_response(env["task_id"], "fertig", "done")
    text = ereignisse.lies(root, "werk")["eintraege"][0]["text"]
    assert text.startswith("abgeschlossen · bearbeitet ") and "(lag " in text, text


def test_lebenszeichen_thread_note_und_transkript(ws: Path) -> None:
    ms, _config, _ae = _frisch(ws)
    from app import liegezeit
    from app.mailbox import Mailbox
    root = ws / "mailboxes"
    (root / "chef").mkdir(parents=True, exist_ok=True)
    box = Mailbox(root, "werkstatt")
    a = _task(box, "t-a", "gehaeuse")
    b = _task(box, "t-b", "anderes")
    w = _task(box, "t-w", "gehaeuse")
    for env in (a, b):
        box.claim_task(env["task_id"])
    box.claim_task(w["task_id"], von="watcher")
    vor3h = (datetime.now().astimezone() - timedelta(hours=3)).isoformat(timespec="seconds")
    for p in box.processing.glob("*.json"):
        d = json.loads(p.read_text())
        d["claimed_at"] = vor3h
        p.write_text(json.dumps(d))
    assert liegezeit.stille_sitzungs_tasks(root, "werkstatt", 90) == 2, "Watcher zählt nicht"
    # thread_note: nur die Sitzungs-Tasks dieses Vorgangs
    t = _tools(ms, identity="werkstatt")
    erg = t["thread_note"](thread="gehaeuse", note="CAD-Lauf 3 von 5")
    assert erg["lebenszeichen"] == [a["task_id"]], erg
    assert liegezeit.stille_sitzungs_tasks(root, "werkstatt", 90) == 1
    # Transkript-Zeit: ein älterer Stempel ersetzt keinen jüngeren
    assert box.lebenszeichen_setzen(time.time() - 4 * 3600) == []
    assert box.lebenszeichen_setzen(time.time() - 60) == [b["task_id"]]
    assert liegezeit.stille_sitzungs_tasks(root, "werkstatt", 90) == 0
    warte = json.loads(next(p for p in box.processing.glob("*.json")
                            if json.loads(p.read_text())["task_id"] == w["task_id"]).read_text())
    assert "zuletzt_aktiv" not in warte, "Watcher-Ansprüche bleiben unberührt (#69)"


def test_sitzungs_runde_gibt_lebenszeichen(ws: Path) -> None:
    """Der Manager schaut nur hin, wenn ein Sitzungs-Task still wird — und
    setzt dann die Uhr nach dem Transkript zurück."""
    _frisch(ws)
    from app import auto_watcher, gesundheit, liegezeit
    from app.mailbox import Mailbox
    root = ws / "mailboxes"
    auto_watcher.MAILBOX_ROOT = root
    box = Mailbox(root, "werkstatt")
    env = _task(box, "t-cad")
    box.claim_task(env["task_id"])
    abfragen = []

    async def fern(name):
        abfragen.append(name)
        return {"liste": [{"id": "aaaaaaaa-1111-2222-3333-444444444444",
                           "geaendert": datetime.now().astimezone().isoformat(timespec="seconds")}]}
    alt = gesundheit.sitzungen_fern
    gesundheit.sitzungen_fern = fern
    try:
        m = auto_watcher.AutoWatcherManager() if hasattr(auto_watcher, "AutoWatcherManager") \
            else type(auto_watcher.manager)()
        asyncio.run(m._sitzungs_runde())
        assert abfragen == [], "frischer Anspruch: kein Anlass"
        p = next(box.processing.glob("*.json"))
        d = json.loads(p.read_text())
        d["claimed_at"] = (datetime.now().astimezone() - timedelta(hours=2)).isoformat(timespec="seconds")
        p.write_text(json.dumps(d))
        asyncio.run(m._sitzungs_runde())
        assert abfragen == ["werkstatt"], abfragen
        assert liegezeit.stille_sitzungs_tasks(root, "werkstatt", 60) == 0, "Uhr zurückgesetzt"
        asyncio.run(m._sitzungs_runde())
        assert abfragen == ["werkstatt"], "höchstens alle 10 min je Agent"
    finally:
        gesundheit.sitzungen_fern = alt


# --- #81 --------------------------------------------------------------------

def test_frisch_regeln(ws: Path) -> None:
    iw = _wache(ws)
    import agent_watcher as aw
    e = iw.frisch_einstellung({"kontext": 300_000, "alter_h": 24, "vorgang_ab": 150_000, "ruhe_min": 15})
    faelle = [({"kontext": 470_000, "alter_h": 2}, False, "Kontext 470k ≥ 300k"),
              ({"kontext": 50_000, "alter_h": 30}, False, "Sitzung 30 h alt"),
              ({"kontext": 200_000, "alter_h": 2}, True, "neuer Vorgang bei schon 200k Kontext"),
              ({"kontext": 200_000, "alter_h": 2}, False, None),
              ({"kontext": 100_000, "alter_h": 2}, True, None)]
    w = aw.frisch_flag("1:300000:24:150000:15")
    for stand, neu, erwartet in faelle:
        grund = iw.frisch_grund(stand, e, neu)
        assert (grund or "").startswith(erwartet or "") and bool(grund) == bool(erwartet), (stand, grund)
        assert bool(aw.frisch_grund(stand, w, neu)) == bool(erwartet), "Watcher wie Wache"
    assert iw.frisch_grund({"kontext": 999_999}, {**e, "an": False}, True) is None
    assert aw.frisch_flag("kaputt") is None and aw.frisch_flag("0:1:1:1:1")["an"] is False
    jetzt = time.time()
    assert iw.mensch_aktiv({"mensch": jetzt - 600}, 15, jetzt) is True
    assert iw.mensch_aktiv({"mensch": jetzt - 1200}, 15, jetzt) is False
    assert iw.mensch_aktiv({"mensch": None}, 15, jetzt) is False
    # Vorgang: unbekannt = neu; gemerkt = nicht neu; anderer = neu
    sid = "aaaaaaaa-1111-2222-3333-444444444444"
    task = {"id": "t1", "kind": "task", "thread": "gehaeuse"}
    assert iw.vorgang_neu(sid, [task]) == (True, "gehaeuse")
    iw.merke_vorgang(sid, "gehaeuse")
    assert iw.vorgang_neu(sid, [task]) == (False, "gehaeuse")
    assert iw.vorgang_neu(sid, [{"id": "t2", "kind": "task"}]) == (True, "t2")
    assert iw.vorgang_neu(sid, [{"id": "m1", "kind": "message"}]) == (False, None)
    # Watcher liest dasselbe Transkript gleich
    p = _transkript(ws / "projects" / "-x" / f"{sid}.jsonl", jetzt - 3600, 333_000,
                    mensch=jetzt - 120, dashboard=jetzt - 30)
    st = aw.transkript_stand(str(p), jetzt)
    assert st["kontext"] == 333_000 and abs(st["mensch"] - (jetzt - 120)) < 2, st


def test_wache_loest_frische_sitzung_aus(ws: Path) -> None:
    iw = _wache(ws)
    gemeldet = ws / "gemeldet.json"
    sid = "aaaaaaaa-1111-2222-3333-444444444444"
    jetzt = time.time()
    _transkript(ws / "projects" / "-srv" / f"{sid}.jsonl", jetzt - 3600, 470_000,
                mensch=jetzt - 3 * 3600)
    os.environ["CLAUDE_CODE_SESSION_ID"] = sid
    task = {"id": "t1", "kind": "task", "sender": "chef", "instruction": "Neues", "thread": "neu"}
    gestartet = []

    class Popen:
        def __init__(self, befehl, **kw):
            gestartet.append((befehl, kw))

    def lauf(client, status=None):
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus):
            rc = iw.wache(client, 120, 0, False, gemeldet, status, schlafen=lambda _s: None,
                          uhr=lambda: 0)
        return rc, aus.getvalue()

    class Client(_WacheClient):
        url = "http://127.0.0.1:9000/mcp"

        def call(self, tool, argumente=None):
            if tool == "session_status":
                self.aufrufe.append((tool, argumente or {}))
                return {"frisch": {"an": True, "kontext": 300000, "alter_h": 24,
                                   "vorgang_ab": 150000, "ruhe_min": 15}}
            return super().call(tool, argumente)

    alt_popen, alt_which = iw.subprocess.Popen, iw.shutil.which
    iw.subprocess.Popen = Popen
    try:
        # ohne tmux: nur Hinweis, Post wird normal gemeldet
        c = Client([[task]])
        rc, text = lauf(c, {"project": "srv"})
        assert "Hinweis: Diese Sitzung ist groß (Kontext 470k" in text and gestartet == [], text
        assert ("session_status", {"project": "srv", "frisch": "kein_tmux",
                                   "frisch_grund": "Kontext 470k ≥ 300k", "kontext": 470000}) in c.aufrufe
        assert json.loads(gemeldet.read_text()) == ["t1"]
        # mit tmux: Helfer abgelöst gestartet, Post NICHT als gemeldet gemerkt
        gemeldet.unlink()
        os.environ["TMUX_PANE"] = "%7"
        iw.shutil.which = lambda _n: "/usr/bin/tmux"
        c = Client([[task]])
        rc, text = lauf(c, {"project": "srv"})
        assert "FRISCHE SITZUNG FÄLLIG (Kontext 470k ≥ 300k)" in text and "NICHT" in text, text
        befehl, kw = gestartet[0]
        assert "--frisch" in befehl and befehl[befehl.index("--pane") + 1] == "%7", befehl
        assert "--wache-neu" in befehl and kw.get("start_new_session") is True
        assert not gemeldet.exists(), "die frische Sitzung bekommt die Post selbst gemeldet"
        # ein Mensch hat vor 5 min getippt: zurückgestellt, nur Hinweis
        _transkript(ws / "projects" / "-srv" / f"{sid}.jsonl", jetzt - 3600, 470_000,
                    mensch=time.time() - 300)
        gestartet.clear()
        c = Client([[task]])
        rc, text = lauf(c, {"project": "srv"})
        assert gestartet == [] and "zurückgestellt" in text, text
        assert any(a[1].get("frisch") == "zurueckgestellt" for a in c.aufrufe)
        # Dashboard schaltet es ab → nichts
        gemeldet.unlink()

        class Aus(Client):
            def call(self, tool, argumente=None):
                if tool == "session_status":
                    return {"frisch": {"an": False}}
                return _WacheClient.call(self, tool, argumente)
        rc, text = lauf(Aus([[task]]), {"project": "srv"})
        assert "FRISCH" not in text and "Hinweis" not in text, text
    finally:
        iw.subprocess.Popen, iw.shutil.which = alt_popen, alt_which
        for var in ("CLAUDE_CODE_SESSION_ID", "TMUX_PANE"):
            os.environ.pop(var, None)


def test_frisch_helfer_tippt_clear(ws: Path) -> None:
    iw = _wache(ws)
    sid = "aaaaaaaa-1111-2222-3333-444444444444"
    jetzt = time.time()
    _transkript(ws / "projects" / "-srv" / f"{sid}.jsonl", jetzt - 3600, 470_000)
    iw.PID_DIR.mkdir(parents=True)
    (iw.PID_DIR / f"{sid}.pid").write_text("999999999")      # alte Wache (schon weg)
    bild = "\n".join(["Antwort", "─" * 40, "❯ ", "─" * 40, "  ? for shortcuts"])
    getippt = []

    def tmux(*args, eingabe=None):
        if args[0] == "capture-pane":
            return bild
        if args[0] == "load-buffer":
            getippt.append(("paste", eingabe))
        elif args[0] == "send-keys":
            getippt.append(("keys", args[3:]))
        return ""
    alt_tmux, alt_sleep = iw._tmux, iw.time.sleep
    iw._tmux, iw.time.sleep = tmux, lambda _s: None
    try:
        gemeldet = []
        erg = iw.frisch_helfer(sid, "%7", "Kontext 470k ≥ 300k", 0, ansage=True, wache_neu=False,
                               takt=0.01, melden=lambda *a: gemeldet.append(a))
        assert erg["ok"], erg
        texte = [x[1] for x in getippt]
        assert texte[0].startswith("[Dashboard] Frische Sitzung fällig"), texte
        assert ("-l", "/clear") in texte, texte
        eingefuegt = [x[1] for x in getippt if x[0] == "paste"]
        assert "Inbox-Wache" in eingefuegt[-1], "eine alte Wache gab es → neu starten lassen"
        assert texte.index(("-l", "/clear")) < texte.index(eingefuegt[-1]), "erst /clear, dann die Bitte"
        assert gemeldet and gemeldet[0][0] == "ausgefuehrt"
        assert not (iw.PID_DIR / f"{sid}.pid").exists()
        # jemand tippt: nie frei → kein /clear
        bild = "\n".join(["Antwort", "─" * 40, "❯ halb getippt", "─" * 40])
        getippt.clear()
        erg = iw.frisch_helfer(sid, "%7", "x", 0, ansage=False, wache_neu=False, frist=0.05, takt=0.01)
        assert not erg["ok"] and not getippt, (erg, getippt)
        assert iw.frisch_helfer("ffffffff-0000-0000-0000-000000000000", "%7", "x", 0, False, False)["ok"] is False
    finally:
        iw._tmux, iw.time.sleep = alt_tmux, alt_sleep


def test_watcher_frisch_vor_der_zustellung(ws: Path) -> None:
    import agent_watcher as aw
    jetzt = time.time()
    sid = "aaaaaaaa-1111-2222-3333-444444444444"
    tr = _transkript(ws / "projects" / "-srv" / f"{sid}.jsonl", jetzt - 3600, 470_000,
                     mensch=jetzt - 3 * 3600)
    hook = {"session_id": sid, "transcript": str(tr), "zeit": jetzt - 10, "zustand": "frei"}
    meldungen, getippt = [], []
    alt = (aw.hook_lesen, aw.sitzung_meldung, aw.zustellen, aw._tmux, aw.sitzung_pruefen, aw.time.sleep)
    aw.hook_lesen = lambda _p: dict(hook)
    aw.sitzung_meldung = lambda zustand, text, task_id=None, **kw: meldungen.append((zustand, text))
    aw.zustellen = lambda _s, text: getippt.append(text) or True
    aw._tmux = lambda *a, **kw: getippt.append(a) or ""

    def pruefen(_s, _p, _m):
        return {"frei": True, "hook": dict(hook)}
    aw.sitzung_pruefen = pruefen
    aw.time.sleep = lambda _s: None
    sitz = {"sitzung": "werk", "pane": "%3"}
    einst = aw.frisch_flag("1:300000:24:150000:15")
    try:
        def warte(bedingung, frist):
            # nach der Ansage antwortet die Sitzung, nach /clear kommt eine neue
            hook["zeit"] = time.time() + 1
            if any(isinstance(x, tuple) and "/clear" in x for x in getippt):
                hook["session_id"] = "bbbbbbbb-1111-2222-3333-444444444444"
            return bedingung()
        z = aw.frisch_vorher(sitz, Path("/srv"), "t1", "neu", einst, {}, warte=warte)
        assert z == "ausgefuehrt", (z, meldungen)
        assert getippt[0].startswith("[Dashboard-Automatik] Frische Sitzung fällig (Kontext 470k")
        assert ("send-keys", "-t", "%3", "-l", "/clear") in getippt, getippt
        assert meldungen[-1][0] == "frisch_ausgefuehrt"
        # Mensch hat eben getippt → zurückgestellt, nichts getippt
        _transkript(tr, jetzt - 3600, 470_000, mensch=time.time() - 60)
        hook["session_id"] = sid
        getippt.clear()
        assert aw.frisch_vorher(sitz, Path("/srv"), "t2", "neu", einst, {}, warte=warte) == "zurueckgestellt"
        assert getippt == [] and meldungen[-1][0] == "frisch_zurueckgestellt"
        # klein und derselbe Vorgang → nichts
        _transkript(tr, jetzt - 3600, 100_000)
        aw.FRISCH_VORGANG[sid] = "alt"
        assert aw.frisch_vorher(sitz, Path("/srv"), "t3", "alt", einst, {}, warte=warte) is None
        assert aw.frisch_vorher(sitz, Path("/srv"), "t3", "alt", None, {}, warte=warte) is None
    finally:
        (aw.hook_lesen, aw.sitzung_meldung, aw.zustellen, aw._tmux, aw.sitzung_pruefen,
         aw.time.sleep) = alt
    # die Meldungen werden Ereignisse der Art „frisch"
    from app import ereignisse, zustellung
    root = ws / "mb"
    (root / "werk").mkdir(parents=True)
    zustellung.verarbeite_zeile(root, "werk", "@@zustellung " + json.dumps(
        {"zustand": "frisch_ausgefuehrt", "text": "Frische Sitzung: /clear ausgeführt", "kontext": 470000}))
    e = ereignisse.lies(root, "werk")["eintraege"][0]
    assert e["art"] == "frisch" and e["details"] == {"zustand": "ausgefuehrt", "kontext": 470000}, e


def test_schwellen_je_agent_ueber_session_status(ws: Path) -> None:
    ms, _config, ae = _frisch(ws)
    from app import ereignisse, profil
    root = ws / "mailboxes"
    (root / "werkstatt").mkdir(parents=True, exist_ok=True)
    assert profil.frisch_einstellung("werkstatt") == {
        "an": True, "kontext": 300000, "alter_h": 24, "vorgang_ab": 150000, "ruhe_min": 15}
    ae.aendere("werkstatt", {"frisch_kontext": 200000, "frisch_ruhe_min": 30})
    t = _tools(ms, identity="werkstatt")
    antwort = t["session_status"](project="gehaeuse")
    assert antwort["frisch"]["kontext"] == 200000 and antwort["frisch"]["ruhe_min"] == 30, antwort
    t["session_status"](project="gehaeuse", frisch="ausgeloest", frisch_grund="Kontext 470k ≥ 200k",
                        kontext=470000)
    e = ereignisse.lies(root, "werkstatt")["eintraege"][0]
    assert e["art"] == "frisch" and "Kontext 470k" in e["text"], e
    assert e["details"]["zustand"] == "ausgeloest" and e["details"]["kontext"] == 470000
    t["session_status"](project="gehaeuse", frisch="erfunden")
    assert len(ereignisse.lies(root, "werkstatt")["eintraege"]) == 1, "nur bekannte Zustände"
    ae.aendere("werkstatt", {"frisch": False})
    assert t["session_status"](project="gehaeuse")["frisch"]["an"] is False
    try:
        ae.pruefe("frisch_kontext", 5)
        raise AssertionError("zu klein")
    except ae.EinstellungFehler:
        pass


TESTS = [test_sitzung_lesen_aus_dem_transkript,
         test_gesundheit_sitzungen_und_ampel,
         test_gesundheit_sitzungen_fern_ueber_ssh,
         test_log_trennt_bearbeitung_und_liegezeit,
         test_lebenszeichen_thread_note_und_transkript,
         test_sitzungs_runde_gibt_lebenszeichen,
         test_frisch_regeln,
         test_wache_loest_frische_sitzung_aus,
         test_frisch_helfer_tippt_clear,
         test_watcher_frisch_vor_der_zustellung,
         test_schwellen_je_agent_ueber_session_status]


def main() -> None:
    for test in TESTS:
        tmp = Path(tempfile.mkdtemp(prefix="issues-81-83-"))
        try:
            test(tmp)
            print(f"OK  {test.__name__}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print(f"alle {len(TESTS)} Tests zu den Issues #81–#83 grün")


if __name__ == "__main__":
    main()
