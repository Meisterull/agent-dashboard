"""Issues #69–#76 (06.12.2026), reine Stdlib:

    cd backend && python -m tests.test_issues_69_76

  #69  Pflege: für einen WATCHER-Anspruch zählt nur der Stempel am Task —
       eine Sitzung, die dieselbe Mailbox abfragt, hält ihn nicht am Leben.
       Läuft gar kein Watcher mehr (Automatik aus), geht ein MCP-Watcher-
       Anspruch nach kurzer Frist ohne Zähler zurück; beim Ausschalten
       sofort; von Hand über das Panel.
  #71  Ereignis-Log: archivierte Einträge werden je TAG gezählt und erst am
       Folgetag als EIN Eintrag gemeldet; `lies(ohne_routine=True)` blendet
       die Pflege-Zeilen aus.
  #70  Erinnerungen an den Menschen: `remind(fuer="mensch")` landet NICHT in
       der Inbox des Agenten, wird beim Menschen fällig, lässt sich erledigen
       und verschieben; eine eigene Erinnerung eines Agenten, bei dem niemand
       ist, wird dem Menschen ebenfalls gezeigt; Push abschaltbar.
  #72  Reasoning-Stufe (`claude --effort`): Rangfolge Task (nur aus der
       Allowlist) > Rolle > Nachlauf > Agent; nur Stufen der festen Liste
       erreichen die Kommandozeile; eine Claude-Code-Version ohne den
       Schalter läuft ohne ihn weiter (`lauf.effort_ignoriert`).
  #76  Harter Kostendeckel (`claude --max-budget-usd`): ein Task darf den
       Deckel nur senken; der Abbruch am Deckel ist ein eigener Grund
       (`lauf.budget_erreicht`, Ereignis `budget`), die Sitzung bleibt
       fortsetzbar und der Auftraggeber bekommt die Push-Zeile.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from app import erinnerungen, ereignisse, events
from app.mailbox import (CLAIM_KANAL_MCP, CLAIM_SITZUNG, CLAIM_WATCHER, Mailbox, Task,
                         pflege)

H = 3600.0
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
import agent_watcher as aw  # noqa: E402


def _task(root: Path, task_id: str, agent: str = "worker", sender: str = "chef") -> Mailbox:
    mb = Mailbox(root, agent)
    mb.put_task(Task(task_id=task_id, agent=agent, instruction=f"auftrag {task_id}",
                     sender=sender))
    return mb


def _vor(sekunden: float) -> str:
    return (datetime.now().astimezone() - timedelta(seconds=sekunden)).isoformat(timespec="seconds")


def _altern(mb: Mailbox, task_id: str, sekunden: float, **felder) -> dict:
    """Anspruch und letztes Lebenszeichen des Tasks zurückdatieren."""
    p = mb.processing / f"{task_id}.json"
    env = json.loads(p.read_text(encoding="utf-8"))
    env["claimed_at"] = _vor(sekunden + 600)
    env["zuletzt_aktiv"] = _vor(sekunden)
    env.update(felder)
    p.write_text(json.dumps(env), encoding="utf-8")
    return env


def _marke(mb: Mailbox, sekunden: float = 0.0) -> None:
    """Mailbox-Marke `.aktiv`: eine Sitzung hat vor `sekunden` zuletzt gepollt."""
    marke = mb.base / ".aktiv"
    marke.touch()
    os.utime(marke, (time.time() - sekunden, time.time() - sekunden))


def _lies(pfad: Path) -> dict:
    return json.loads(pfad.read_text(encoding="utf-8"))


# --- #69 --------------------------------------------------------------------

def test_watcher_anspruch_trotz_frischer_mailbox_marke(root: Path) -> None:
    """Der Fall aus dem Issue: der Watcher ist seit Tagen weg, eine Sitzung
    pollt die Inbox alle zwei Minuten. Vor dem Fix brach die Pflege für die
    ganze Mailbox ab — der Task hing für immer in .processing."""
    mb = _task(root, "task-w")
    _task(root, "task-s")
    mb.claim_task("task-w", von=CLAIM_WATCHER)
    mb.claim_task("task-s")
    _altern(mb, "task-w", 11 * 24 * H)
    _altern(mb, "task-s", 11 * 24 * H)
    _marke(mb, 60)   # die Sitzung hat gerade eben ihre Inbox abgefragt
    ergebnis = mb.requeue_stale(3 * H, max_alter_sitzung=24 * H)
    assert ergebnis == {"requeued": ["task-w"], "aufgegeben": []}, ergebnis
    zurueck = _lies(mb.inbox / "task-w.json")
    assert zurueck["status"] == "pending" and zurueck["requeues"] == 1, zurueck
    assert "claim_von" not in zurueck and "claim_kanal" not in zurueck, zurueck
    # der Sitzungs-Anspruch unter denselben Bedingungen bleibt liegen (#42/#46)
    assert (mb.processing / "task-s.json").exists()
    e = ereignisse.lies(root, "worker")["eintraege"][0]
    assert e["art"] == "rueckreihung" and e["details"]["tasks"] == {"task-w": "1/3"}, e


def test_watcher_herzschlag_schuetzt_weiter(root: Path) -> None:
    """Ein lebender Watcher stempelt seinen Task alle paar Minuten — der
    bleibt, auch wenn die Mailbox-Marke uralt ist oder ganz fehlt."""
    mb = _task(root, "task-w")
    mb.claim_task("task-w", von=CLAIM_WATCHER)
    _altern(mb, "task-w", 300)
    assert mb.requeue_stale(3 * H)["requeued"] == []
    _marke(mb, 5 * 24 * H)
    assert mb.requeue_stale(3 * H)["requeued"] == []
    assert (mb.processing / "task-w.json").exists()


def test_automatik_aus_kurze_frist_ohne_zaehler(root: Path) -> None:
    mb = _task(root, "task-w")
    mb.claim_task("task-w", von=CLAIM_WATCHER)
    assert _lies(mb.processing / "task-w.json")["claim_kanal"] == CLAIM_KANAL_MCP
    _altern(mb, "task-w", 40 * 60)
    # mit laufendem Watcher (Normalregel 3 h): bleibt
    assert mb.requeue_stale(3 * H)["requeued"] == []
    # kein Watcher mehr, Frist 30 min: zurück — ohne Versuchszähler
    ergebnis = mb.requeue_stale(3 * H, watcher_weg=1800)
    assert ergebnis == {"requeued": ["task-w"], "aufgegeben": []}, ergebnis
    zurueck = _lies(mb.inbox / "task-w.json")
    assert "requeues" not in zurueck and zurueck["status"] == "pending", zurueck
    e = ereignisse.lies(root, "worker")["eintraege"][0]
    assert e["art"] == "rueckreihung" and "Automatik ist aus" in e["text"], e
    assert e["details"]["tasks"] == {"task-w": "automatik aus"}, e
    notiz = [x for x in (_lies(p) for p in mb.inbox.glob("*.json")) if x.get("kind") == "message"]
    assert len(notiz) == 1 and "task-w" in notiz[0]["text"] and notiz[0]["weckt"] is False, notiz
    # innerhalb der Frist bleibt auch dann alles liegen
    mb.claim_task("task-w", von=CLAIM_WATCHER)
    _altern(mb, "task-w", 10 * 60)
    assert mb.requeue_stale(3 * H, watcher_weg=1800)["requeued"] == []


def test_kurze_frist_nicht_fuer_datei_watcher_und_geparkte(root: Path) -> None:
    """Der Datei-Watcher stempelt nicht nach und läuft ohne den Manager —
    für ihn bleibt es bei 3 h. Und was auf eine Rückfrage wartet, bleibt."""
    mb = _task(root, "task-datei")
    _task(root, "task-frage")
    _task(root, "task-sitzung")
    mb.claim_task("task-datei", von=CLAIM_WATCHER)
    mb.claim_task("task-frage", von=CLAIM_WATCHER)
    mb.claim_task("task-sitzung")
    env = _altern(mb, "task-datei", 2 * H)
    env.pop("claim_kanal")          # so schreibt ihn agent_watcher.py --root
    (mb.processing / "task-datei.json").write_text(json.dumps(env), encoding="utf-8")
    _altern(mb, "task-frage", 2 * H, status="needs_confirm")
    _altern(mb, "task-sitzung", 2 * H)
    assert mb.requeue_stale(3 * H, max_alter_sitzung=24 * H, watcher_weg=1800)["requeued"] == []
    assert mb.watcher_ansprueche_zurueck("die Automatik wurde ausgeschaltet") == []
    assert len(list(mb.processing.glob("*.json"))) == 3


def test_beim_ausschalten_sofort_zurueck(root: Path) -> None:
    mb = _task(root, "task-w")
    _task(root, "task-s")
    mb.claim_task("task-w", von=CLAIM_WATCHER)
    mb.claim_task("task-s")
    _marke(mb)
    assert mb.watcher_ansprueche_zurueck("die Automatik wurde ausgeschaltet") == ["task-w"]
    assert (mb.inbox / "task-w.json").exists() and (mb.processing / "task-s.json").exists()
    assert "requeues" not in _lies(mb.inbox / "task-w.json")
    e = ereignisse.lies(root, "worker")["eintraege"][0]
    assert "die Automatik wurde ausgeschaltet" in e["text"], e


def test_pflege_kennt_den_ist_zustand(root: Path) -> None:
    """`watcher_laeuft` = Agenten mit wirklich gehaltenem Watcher. Nur für die
    ANDEREN gilt die kurze Frist; ohne die Liste bleibt die Regel aus."""
    for agent in ("laeuft", "aus"):
        mb = _task(root, "task-1", agent)
        mb.claim_task("task-1", von=CLAIM_WATCHER)
        _altern(mb, "task-1", 40 * 60)
    assert pflege(root, 3 * H, 30)["requeued"] == []
    assert pflege(root, 3 * H, 30, watcher_weg=1800)["requeued"] == []
    bericht = pflege(root, 3 * H, 30, watcher_weg=1800, watcher_laeuft={"laeuft"})
    assert bericht["requeued"] == ["aus/task-1"], bericht


def test_von_hand_zurueck(root: Path) -> None:
    mb = _task(root, "task-h")
    _task(root, "task-frage")
    mb.claim_task("task-h")
    mb.claim_task("task-frage")
    _altern(mb, "task-frage", 60, status="needs_confirm")
    assert mb.zurueck_von_hand("task-h") is True
    zurueck = _lies(mb.inbox / "task-h.json")
    assert zurueck["status"] == "pending" and "claim_von" not in zurueck, zurueck
    e = ereignisse.lies(root, "worker")["eintraege"][0]
    assert (e["art"], e["schwere"]) == ("rueckreihung", "info") and "von Hand" in e["text"], e
    # geparkt (Rückfrage offen) und unbekannt: bleibt bzw. False
    assert mb.zurueck_von_hand("task-frage") is False
    assert mb.zurueck_von_hand("task-gibts-nicht") is False
    assert (mb.processing / "task-frage.json").exists()


def test_sitzungs_zustellung_verliert_die_watcher_marke(root: Path) -> None:
    """#67: tippt der Watcher den Task in die Terminal-Sitzung, wird daraus
    ein Sitzungs-Anspruch — die kurze Watcher-Frist darf ihn nicht treffen."""
    mb = _task(root, "task-t")
    mb.claim_task("task-t", von=CLAIM_WATCHER)
    env = mb.claim_task("task-t", erneut=True, von=CLAIM_WATCHER, an_sitzung=True)
    assert env["claim_von"] == CLAIM_SITZUNG and "claim_kanal" not in env, env
    _altern(mb, "task-t", 2 * H)
    assert mb.requeue_stale(3 * H, max_alter_sitzung=24 * H, watcher_weg=1800)["requeued"] == []


# --- #71 --------------------------------------------------------------------

def _alte_antwort(mb: Mailbox, name: str, tage: float = 40) -> None:
    p = mb.outbox / f"{name}-response.json"
    p.write_text(json.dumps({"task_id": name, "status": "done", "result": "x"}), encoding="utf-8")
    alt = time.time() - tage * 86400
    os.utime(p, (alt, alt))


def test_pflege_meldet_einmal_je_tag(root: Path) -> None:
    """Zehn Pflegeläufe an einem Tag mit je einem archivierten Eintrag →
    am Folgetag EIN Ereignis mit anzahl 10 (vorher: zehn Zeilen)."""
    mb = Mailbox(root, "worker")
    gestern, heute = date(2026, 12, 5), date(2026, 12, 6)
    for _ in range(10):
        assert mb.pflege_tagesbilanz(1, heute=gestern) is None
    assert mb.pflege_tagesbilanz(0, heute=gestern) is None
    fertig = mb.pflege_tagesbilanz(2, heute=heute)
    assert fertig == {"tag": "2026-12-05", "anzahl": 10, "wann": "gestern"}, fertig
    # der neue Tag zählt schon weiter, gemeldet wird er erst morgen
    assert _lies(mb.base / ".pflege_heute.json") == {"tag": "2026-12-06", "anzahl": 2}
    assert mb.pflege_tagesbilanz(0, heute=heute) is None
    # mehrere Tage Pause: Datum statt „gestern"; ein Tag ohne Archiv meldet nichts
    spaeter = mb.pflege_tagesbilanz(0, heute=date(2026, 12, 9))
    assert spaeter == {"tag": "2026-12-06", "anzahl": 2, "wann": "am 06.12."}, spaeter
    assert mb.pflege_tagesbilanz(0, heute=date(2026, 12, 10)) is None


def test_pflege_schreibt_das_tagesereignis(root: Path) -> None:
    mb = Mailbox(root, "worker")
    _alte_antwort(mb, "task-a")
    assert pflege(root, 3 * H, 30)["geloescht"] == 1
    assert ereignisse.lies(root, "worker")["eintraege"] == [], "am selben Tag noch nichts"
    # Tageswechsel nachstellen: der Zähler gehört zu gestern
    stand = _lies(mb.base / ".pflege_heute.json")
    assert stand["anzahl"] == 1, stand
    stand["tag"] = (date.today() - timedelta(days=1)).isoformat()
    (mb.base / ".pflege_heute.json").write_text(json.dumps(stand), encoding="utf-8")
    pflege(root, 3 * H, 30)       # archiviert selbst nichts, meldet aber gestern
    eintraege = ereignisse.lies(root, "worker")["eintraege"]
    assert len(eintraege) == 1, eintraege
    e = eintraege[0]
    assert e["art"] == "pflege" and e["text"] == "gestern 1 alter Eintrag archiviert", e
    assert e["details"] == {"anzahl": 1, "tag": stand["tag"]}, e
    pflege(root, 3 * H, 30)
    assert len(ereignisse.lies(root, "worker")["eintraege"]) == 1, "kein zweiter Eintrag"


def test_routine_ausblenden(root: Path) -> None:
    for i in range(3):
        ereignisse.schreibe(root, "worker", "pflege", f"gestern {i + 1} alte Einträge archiviert")
    ereignisse.schreibe(root, "worker", "rueckreihung", "1 Task zurückgereiht", schwere="warnung")
    alles = ereignisse.lies(root, "worker")
    assert (len(alles["eintraege"]), alles["gesamt"], alles["routine"]) == (4, 4, 3), alles
    ohne = ereignisse.lies(root, "worker", ohne_routine=True)
    assert [e["art"] for e in ohne["eintraege"]] == ["rueckreihung"], ohne
    assert (ohne["gesamt"], ohne["routine"]) == (1, 3), ohne
    # „mehr laden" rechnet auf der gefilterten Liste
    assert ereignisse.lies(root, "worker", limit=1, ohne_routine=True)["mehr"] is False
    assert ereignisse.lies(root, "worker", limit=1)["mehr"] is True


# --- #70 --------------------------------------------------------------------

def _zeit(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone()


def _inbox(root: Path, agent: str) -> list[dict]:
    ordner = Path(root) / agent / "inbox"
    return [_lies(p) for p in sorted(ordner.glob("*.json"))] if ordner.is_dir() else []


def test_erinnerung_an_den_menschen(root: Path) -> None:
    """Akzeptanz aus dem Issue: zum Termin beim Menschen fällig — und NICHT
    in der Inbox des Agenten. „Morgen erneut" verschiebt, „Erledigt" schließt."""
    Mailbox(root, "zabbix")
    e = erinnerungen.lege_an(root, "zabbix", "2026-11-23T09:00", "Zählerstand ablesen",
                             als="task", von="zabbix", fuer="mensch")
    assert e["fuer"] == "mensch" and e["als"] is None, e
    # vor dem Termin: steht schon in „Meine Erinnerungen" (offen), nichts fällig
    assert erinnerungen.stelle_faellige_zu(root, lambda n: True, _zeit("2026-11-23T08:00")) == []
    assert [x["zustand"] for x in erinnerungen.fuer_mensch(root)] == ["offen"]
    zugestellt = erinnerungen.stelle_faellige_zu(root, lambda n: True, _zeit("2026-11-23T09:01"))
    assert len(zugestellt) == 1 and zugestellt[0]["mensch"] == "faellig", zugestellt
    assert zugestellt[0]["art"] == "mensch", zugestellt
    assert _inbox(root, "zabbix") == [], "nichts in der Inbox des Agenten"
    # zum Nachlesen beim Orchestrator, Absender = der Agent; ohne eigenen Push
    post = _inbox(root, "orchestrator")
    assert len(post) == 1 and post[0]["sender"] == "zabbix", post
    assert post[0]["erinnerung_mensch"] == e["id"] and "Zählerstand ablesen" in post[0]["text"]
    assert events.lies_snapshot(Path(root))["nachrichten"] == {}
    meldung = erinnerungen.push_meldung(zugestellt[0])
    assert meldung["extra"]["optionen"][:2] == ["erledigt", "spaeter"], meldung
    assert meldung["extra"]["eid"] == e["id"] and "zabbix" in meldung["titel"], meldung
    # ein zweiter Takt stellt nichts doppelt zu
    assert erinnerungen.stelle_faellige_zu(root, lambda n: True, _zeit("2026-11-23T09:02")) == []
    assert len(_inbox(root, "orchestrator")) == 1
    # „Morgen erneut": weg aus dem Fälligen, morgen 08:00 wieder da
    jetzt = _zeit("2026-11-23T10:00")
    v = erinnerungen.mensch_aktion(root, "zabbix", e["id"], "morgen", jetzt=jetzt)
    assert v["zustand"] == "spaeter" and v["mensch_wieder"].startswith("2026-11-24T08:00"), v
    assert erinnerungen.stelle_faellige_zu(root, lambda n: True, _zeit("2026-11-23T18:00")) == []
    wieder = erinnerungen.stelle_faellige_zu(root, lambda n: True, _zeit("2026-11-24T08:00"))
    assert len(wieder) == 1 and wieder[0]["erneut"] and wieder[0]["mensch"] == "faellig", wieder
    assert len(_inbox(root, "orchestrator")) == 1, "die Nachricht kommt nur einmal"
    # „Erledigt" schließt sie
    fertig = erinnerungen.mensch_aktion(root, "zabbix", e["id"], "erledigt")
    assert fertig["zustand"] == "erledigt", fertig
    assert erinnerungen.fuer_mensch(root) == []
    assert [x["id"] for x in erinnerungen.fuer_mensch(root, mit_erledigten=True)] == [e["id"]]
    try:
        erinnerungen.mensch_aktion(root, "zabbix", e["id"], "erledigt")
        raise AssertionError("zweimal erledigen muss scheitern")
    except erinnerungen.ErinnerungFehler:
        pass


def test_niemand_da_zeigt_es_dem_menschen(root: Path) -> None:
    """Eigene Erinnerung des Agenten, aber dort liest niemand: sie liegt wie
    bisher in seiner Inbox — und wird zusätzlich beim Menschen fällig."""
    Mailbox(root, "zabbix")
    Mailbox(root, "erp")
    a = erinnerungen.lege_an(root, "zabbix", "2026-11-23T09:00", "Backup prüfen", von="zabbix")
    b = erinnerungen.lege_an(root, "erp", "2026-11-23T09:00", "Lauf prüfen", von="erp")
    zugestellt = erinnerungen.stelle_faellige_zu(
        root, lambda n: False, _zeit("2026-11-23T09:01"), niemand_da=lambda n: n == "zabbix")
    nach = {e["agent"]: e for e in zugestellt}
    assert nach["zabbix"]["niemand"] is True and nach["zabbix"]["mensch"] == "faellig", nach
    assert "mensch" not in nach["erp"], nach
    assert len(_inbox(root, "zabbix")) == 1 and len(_inbox(root, "erp")) == 1
    beim_menschen = erinnerungen.fuer_mensch(root)
    assert [(e["agent"], e["id"], e["zustand"]) for e in beim_menschen] == [("zabbix", a["id"], "faellig")]
    assert "dort ist niemand" in erinnerungen.push_meldung(nach["zabbix"])["titel"]
    # „1 h später" und der neue Fälligkeits-Takt
    jetzt = _zeit("2026-11-23T09:30")
    erinnerungen.mensch_aktion(root, "zabbix", a["id"], "spaeter", jetzt=jetzt)
    assert erinnerungen.stelle_faellige_zu(root, lambda n: False, _zeit("2026-11-23T10:00")) == []
    wieder = erinnerungen.stelle_faellige_zu(root, lambda n: False, _zeit("2026-11-23T10:31"))
    assert [e["id"] for e in wieder] == [a["id"]] and len(_inbox(root, "zabbix")) == 1
    assert b["id"] not in [e["id"] for e in erinnerungen.fuer_mensch(root, True)]


def test_faelliges_ueberlebt_die_aufbewahrungsfrist(root: Path) -> None:
    """Was beim Menschen noch fällig ist, wird nie weggeräumt — genau das
    unbemerkte Verschwinden war der Fehler aus dem Issue."""
    Mailbox(root, "zabbix")
    e = erinnerungen.lege_an(root, "zabbix", "2026-01-05T09:00", "ablesen", fuer="mensch")
    erinnerungen.stelle_faellige_zu(root, lambda n: False, _zeit("2026-01-05T09:01"))
    erinnerungen.stelle_faellige_zu(root, lambda n: False, _zeit("2026-06-01T09:00"))
    assert [x["id"] for x in erinnerungen.fuer_mensch(root)] == [e["id"]]
    erinnerungen.mensch_aktion(root, "zabbix", e["id"], "erledigt", jetzt=_zeit("2026-06-01T10:00"))
    erinnerungen.stelle_faellige_zu(root, lambda n: False, _zeit("2026-08-01T09:00"))
    assert erinnerungen.fuer_mensch(root, mit_erledigten=True) == [], "erledigt + 30 Tage: weg"


def test_verschieben_per_auswahl(root: Path) -> None:
    sa = _zeit("2026-12-05T15:30")     # ein Samstag
    assert erinnerungen.ziel_fuer("spaeter", jetzt=sa) == sa + timedelta(hours=1)
    assert erinnerungen.ziel_fuer("morgen", jetzt=sa).isoformat()[:16] == "2026-12-06T08:00"
    assert erinnerungen.ziel_fuer("montag", jetzt=sa).isoformat()[:16] == "2026-12-07T08:00"
    mo = _zeit("2026-12-07T07:00")     # am Montag selbst: der NÄCHSTE Montag
    assert erinnerungen.ziel_fuer("montag", jetzt=mo).isoformat()[:16] == "2026-12-14T08:00"
    assert erinnerungen.ziel_fuer("wann", "2026-12-24").isoformat()[:16] == "2026-12-24T08:00"
    # eine noch nicht fällige Erinnerung an den Menschen bekommt nur einen neuen Termin
    Mailbox(root, "zabbix")
    e = erinnerungen.lege_an(root, "zabbix", "2026-12-10T09:00", "ablesen", fuer="mensch")
    v = erinnerungen.mensch_aktion(root, "zabbix", e["id"], "wann", "2026-12-20T10:00")
    assert v["zustand"] == "offen" and v["faellig"].startswith("2026-12-20T10:00"), v
    for unsinn in ("uebermorgen", ""):
        try:
            erinnerungen.mensch_aktion(root, "zabbix", e["id"], unsinn)
            raise AssertionError("unbekannte Aktion muss scheitern")
        except erinnerungen.ErinnerungFehler:
            pass


def test_push_abschaltbar(root: Path) -> None:
    jetzt = _zeit("2026-12-06T12:00")
    assert erinnerungen.push_erlaubt({}, "zabbix", jetzt) is True, "Default an"
    assert erinnerungen.push_erlaubt({"erinnerung_push": {"an": False}}, "zabbix", jetzt) is False
    je_agent = {"erinnerung_push": {"ohne": ["zabbix"]}}
    assert erinnerungen.push_erlaubt(je_agent, "zabbix", jetzt) is False
    assert erinnerungen.push_erlaubt(je_agent, "erp", jetzt) is True
    urlaub = {"erinnerung_push": {"pause_bis": "2026-12-20T00:00"}}
    assert erinnerungen.push_erlaubt(urlaub, "erp", jetzt) is False
    assert erinnerungen.push_erlaubt(urlaub, "erp", _zeit("2026-12-21T08:00")) is True


def test_remind_tool_fuer_mensch(ws: Path) -> None:
    from tests.test_mcp_tools import _mcp_server_laden, _tools
    ms = _mcp_server_laden(ws)
    root = ws / "mailboxes"
    (root / "zabbix").mkdir(parents=True, exist_ok=True)
    gebunden = _tools(ms, identity="zabbix")
    e = gebunden["remind"](when="2026-11-23", text="Zähler ablesen", fuer="mensch")
    assert e.get("fuer") == "mensch" and e["agent"] == "zabbix" and e["von"] == "zabbix", e
    assert "error" in gebunden["remind"](when="2026-11-23", text="x", fuer="chef")
    # freier Kanal ohne agent: hängt am Orchestrator
    frei = _tools(ms)
    o = frei["remind"](when="2026-11-23", text="Urlaub eintragen", fuer="mensch")
    assert o.get("agent") == "orchestrator" and o.get("fuer") == "mensch", o
    assert "error" in frei["remind"](when="2026-11-23", text="ohne agent")


# --- #72 --------------------------------------------------------------------

# Gefaktes claude: schreibt seine Argumente in eine Datei neben sich und
# liefert ein result-Event. `--help` nennt nur die Schalter aus KENNT.
FAKE_CLAUDE = r'''#!/usr/bin/env python3
import json, sys
from pathlib import Path
KENNT = %(kennt)r
hier = Path(__file__).resolve().parent
if "--help" in sys.argv:
    print("Usage: claude [options]\\n  --model <model>\\n" + "\\n".join("  " + k + " <x>" for k in KENNT))
    sys.exit(0)
unbekannt = [a for a in sys.argv[1:] if a in ("--effort", "--max-budget-usd") and a not in KENNT]
if unbekannt:
    sys.stderr.write("error: unknown option '" + unbekannt[0] + "'\\n")
    sys.exit(1)
auftrag = sys.stdin.read()
(hier / "argv.json").write_text(json.dumps(sys.argv[1:]))
print(json.dumps({"type": "system", "subtype": "init", "session_id": "11111111-2222-3333-4444-555555555555", "model": "claude-test"}))
if "budget" in auftrag and "--max-budget-usd" in sys.argv:
    # so endet ein Lauf am Kostendeckel (Claude Code 2.1.337, nachgemessen):
    # kein result-Feld, subtype error_max_budget_usd, Exit-Code 1
    print(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "Schritt eins ist fertig."}]}}))
    print(json.dumps({"type": "result", "subtype": "error_max_budget_usd", "is_error": True,
                      "terminal_reason": "budget_exhausted", "errors": ["Reached maximum budget ($5)"],
                      "total_cost_usd": 5.07, "usage": {"input_tokens": 0, "output_tokens": 0},
                      "session_id": "11111111-2222-3333-4444-555555555555"}))
    sys.exit(1)
print(json.dumps({"type": "result", "result": "FERTIG", "is_error": False, "usage": {"input_tokens": 5, "output_tokens": 1}, "total_cost_usd": 0.01, "session_id": "11111111-2222-3333-4444-555555555555"}))
'''


def _fake_claude(ordner: Path, kennt: tuple = ("--effort", "--max-budget-usd")) -> str:
    pfad = ordner / "claude-fake"
    pfad.write_text(FAKE_CLAUDE % {"kennt": list(kennt)}, encoding="utf-8")
    pfad.chmod(0o755)
    aw._KANN.pop(str(pfad), None)
    return str(pfad)


def _argv(ordner: Path) -> list[str]:
    return json.loads((ordner / "argv.json").read_text(encoding="utf-8"))


def test_effort_kommandozeile(root: Path) -> None:
    """Akzeptanz: `--effort high` — und nichts Freies gelangt in die Shell."""
    cmd = aw.baue_claude_cmd("claude", effort="high")
    assert cmd[-2:] == ["--effort", "high"], cmd
    assert aw.baue_claude_cmd("claude", effort="HIGH ")[-2:] == ["--effort", "high"]
    for unsinn in ("max; rm -rf ~", "ultra", "", None, "high low", 3):
        assert "--effort" not in aw.baue_claude_cmd("claude", effort=unsinn), unsinn
    # die übrigen Schalter bleiben, wo sie waren
    voll = aw.baue_claude_cmd("claude", "plan", "Read", None, None, "opus", "sonnet", None, effort="max")
    assert voll[voll.index("--model") + 1] == "opus" and voll[-2:] == ["--effort", "max"], voll


def test_effort_rangfolge(root: Path) -> None:
    """Wie beim Modell: Task (nur aus der Allowlist) > Rolle > Nachlauf > Agent."""
    w = aw.wirksamer_effort
    assert w() == (None, "")
    assert w("medium") == ("medium", "agent")
    assert w("medium", "high") == ("high", "rolle"), "Rolle schlägt Agent"
    assert w("medium", "high", "max", ["max"]) == ("max", "task")
    assert w("medium", "high", "max", ["low", "medium"]) == ("high", "rolle"), \
        "Task außerhalb der Allowlist wird ignoriert"
    assert w("medium", None, "max", []) == ("medium", "agent"), "ohne Allowlist keine Stufenwahl je Task"
    assert w("high", None, None, None, "medium", ist_nachlauf=True) == ("medium", "nachlauf")
    assert w("high", None, None, None, "medium", ist_nachlauf=False) == ("high", "agent")
    assert w("high", "max", None, None, "low", ist_nachlauf=True) == ("max", "rolle"), \
        "die Rolle gilt auch im Nachlauf"
    assert w("quatsch", "ultra", "max; rm", ["max; rm"]) == (None, ""), "Unbekanntes fällt weg"


def test_effort_erreicht_claude(root: Path) -> None:
    claude = _fake_claude(root)
    lauf: dict = {}
    result, _log, rc = aw.run_claude_sitzung(
        None, "worker", "task-1", claude, "bau das", root, False,
        lauf_meta=lauf, effort="high", effort_quelle="rolle")
    assert (result, rc) == ("FERTIG", 0), (result, rc)
    argv = _argv(root)
    assert argv[argv.index("--effort") + 1] == "high", argv
    assert lauf.get("effort") == "high" and lauf.get("effort_quelle") == "rolle", lauf
    assert "effort_ignoriert" not in lauf, lauf
    # ohne Stufe: kein Schalter, kein Vermerk
    lauf2: dict = {}
    aw.run_claude_sitzung(None, "worker", "task-2", claude, "bau das", root, False, lauf_meta=lauf2)
    assert "--effort" not in _argv(root) and "effort" not in lauf2, (_argv(root), lauf2)


def test_alte_claude_version_ohne_effort(root: Path) -> None:
    """Akzeptanz: kennt `claude --help` den Schalter nicht, startet der Lauf
    OHNE ihn (statt mit „unknown option" zu scheitern) — mit Vermerk."""
    claude = _fake_claude(root, kennt=())
    assert aw.claude_kann(claude) == frozenset()
    lauf: dict = {}
    result, _log, rc = aw.run_claude_sitzung(
        None, "worker", "task-1", claude, "bau das", root, False,
        lauf_meta=lauf, effort="max", effort_quelle="agent")
    assert (result, rc) == ("FERTIG", 0), "der Lauf darf nicht scheitern"
    assert "--effort" not in _argv(root), _argv(root)
    assert lauf.get("effort_ignoriert") is True and "effort" not in lauf, lauf
    assert lauf.get("effort_quelle") == "agent", lauf
    # die Gegenprobe: MIT dem Schalter wäre genau dieser Lauf gescheitert
    import subprocess
    aus = subprocess.run([claude, "--print", "--effort", "max"], input="x", text=True,
                         capture_output=True)
    assert aus.returncode == 1 and "unknown option" in aus.stderr, aus
    # ein Binary, das es gar nicht gibt: nichts gilt als bekannt
    assert aw.claude_kann(str(root / "gibts-nicht")) == frozenset()


def test_rollen_effort_und_vorlagen(ws: Path) -> None:
    # eigener Workspace samt config/ — _mcp_server_laden setzt die Umgebung
    # und wirft die schon geladenen app.*-Module weg
    from tests.test_mcp_tools import _mcp_server_laden
    _mcp_server_laden(ws)
    from app import rollen
    assert str(rollen.ROLLEN_DIR).startswith(str(ws)), rollen.ROLLEN_DIR
    rollen.speichere_rolle("gruendlich", "---\nbeschreibung: Fehlersuche\nmodel: opus\neffort: max\n---\nSuche gründlich.\n")
    felder = rollen.rolle_fuer_task("gruendlich")
    assert felder["rollen_effort"] == "max" and felder["rollen_model"] == "opus", felder
    eintrag = next(r for r in rollen.liste_rollen() if r["name"] == "gruendlich")
    assert eintrag["effort"] == "max", eintrag
    try:
        rollen.speichere_rolle("kaputt", "---\neffort: ultra\n---\nx\n")
        raise AssertionError("unbekannte Stufe muss beim Speichern auffallen")
    except rollen.RollenFehler as exc:
        assert "low" in str(exc) and "max" in str(exc), exc
    assert rollen.rolle_fuer_task("gruendlich")["rollen_effort"] == "max"
    # Vorlagen: vier Vorschläge, jede eine gültige Rollen-Datei — und keine aktiv
    namen = [v["name"] for v in rollen.VORLAGEN]
    assert namen == ["routine", "entwicklung", "knifflig", "doku"], namen
    for v in rollen.VORLAGEN:
        geparst = rollen._parse(rollen.vorlage_text(v))
        assert (geparst["model"], geparst["effort"]) == (v["model"], v["effort"]), geparst
        assert geparst["prompt"] and geparst["beschreibung"] == v["beschreibung"], geparst
    assert [r["name"] for r in rollen.liste_rollen()] == ["gruendlich"], "Vorlagen sind nicht aktiv"
    assert rollen.effort_liste("low, MAX ,quatsch") == ["low", "max"]


def test_send_task_effort(ws: Path) -> None:
    from tests.test_mcp_tools import _mcp_server_laden, _tools
    ms = _mcp_server_laden(ws)
    root = ws / "mailboxes"
    for n in ("worker", "chef"):
        (root / n).mkdir(parents=True, exist_ok=True)
    agenten = [{"name": "worker", "effort_erlaubt": ["low", "medium"]}, {"name": "chef"}]
    ms.load_agents_full = lambda: agenten
    t = _tools(ms)
    ok = t["send_task"](to="worker", instruction="doku", sender="chef", effort="low")
    assert ok.get("effort") == "low", ok
    env = _lies(root / "worker" / "inbox" / f"{ok['id']}.json")
    assert env["effort"] == "low", env
    zuviel = t["send_task"](to="worker", instruction="x", sender="chef", effort="max")
    assert "nicht freigegeben" in zuviel.get("error", "") and "low, medium" in zuviel["error"], zuviel
    unsinn = t["send_task"](to="worker", instruction="x", sender="chef", effort="ultra")
    assert "gibt es nicht" in unsinn.get("error", ""), unsinn
    ohne = t["send_task"](to="chef", instruction="x", sender="worker", effort="low")
    assert "keine Stufenwahl" in ohne.get("error", ""), ohne
    assert len(list((root / "worker" / "inbox").glob("*.json"))) == 1, "abgelehnt = nichts eingereiht"


def test_effort_flags_und_auswertung(root: Path) -> None:
    from app import auto_watcher, verbrauch
    f = auto_watcher._effort_flags
    assert f({}) == ""
    assert f({"effort": "high", "effort_nachlauf": "medium", "effort_erlaubt": ["low", "max"]}) == \
        " --effort high --effort-nachlauf medium --effort-erlaubt low,max"
    assert f({"effort": "max; rm -rf ~", "effort_nachlauf": "$(id)", "effort_erlaubt": "low,`id`, MAX"}) == \
        " --effort-erlaubt low,max"
    jetzt = datetime.now().astimezone()
    antworten = [
        {"responded_at": jetzt.isoformat(), "lauf": {"effort": "high", "modell": "opus"},
         "verbrauch": {"input_tokens": 1000, "output_tokens": 100, "total_cost_usd": 0.5}},
        {"responded_at": jetzt.isoformat(), "lauf": {"effort": "high"},
         "verbrauch": {"input_tokens": 500, "output_tokens": 50, "total_cost_usd": 0.25}},
        {"responded_at": jetzt.isoformat(), "lauf": {"effort": "low"},
         "verbrauch": {"input_tokens": 100, "output_tokens": 10, "total_cost_usd": 0.01}},
        {"responded_at": jetzt.isoformat(), "lauf": {}, "verbrauch": {"total_cost_usd": 9.0}},
    ]
    stufen = verbrauch.aggregiere(antworten, jetzt)["stufen"]
    assert [(s["effort"], s["tasks"]) for s in stufen] == [("high", 2), ("low", 1)], stufen
    assert abs(stufen[0]["kosten"] - 0.75) < 1e-9, stufen
    # Ereignis-Log nennt die Stufe bzw. dass sie ignoriert wurde
    ereignisse.lauf_ereignisse(root, "worker", "task-1", "done", None, 60.0,
                               {"total_cost_usd": 0.5}, {"effort": "high"})
    ereignisse.lauf_ereignisse(root, "worker", "task-2", "done", None, 60.0,
                               {"total_cost_usd": 0.5}, {"effort_ignoriert": True})
    texte = [e["text"] for e in ereignisse.lies(root, "worker")["eintraege"] if e["art"] == "lauf"]
    assert any("Effort high" in x for x in texte) and any("Effort ignoriert" in x for x in texte), texte


# --- #76 --------------------------------------------------------------------

def test_budget_kommandozeile_und_deckel(root: Path) -> None:
    """Akzeptanz: `--max-budget-usd 2.5`; 0, Negatives und Text liefern kein
    Flag; ein Task mit höherem Deckel behält den des Agenten."""
    assert aw.baue_claude_cmd("claude", max_budget=2.5)[-2:] == ["--max-budget-usd", "2.5"]
    assert aw.baue_claude_cmd("claude", max_budget="5")[-2:] == ["--max-budget-usd", "5"]
    for unsinn in (0, -3, "viel", "2.5; rm -rf ~", None, float("inf"), float("nan"), True):
        assert "--max-budget-usd" not in aw.baue_claude_cmd("claude", max_budget=unsinn), unsinn
    d = aw.wirksamer_deckel
    assert d(5, 20) == 5, "Task darf den Deckel nur senken"
    assert d(5, 2) == 2
    assert d(5, None) == 5 and d(5, "quatsch") == 5 and d(5, 0) == 5
    assert d(None, 3) == 3, "ohne Deckel des Agenten gilt der des Tasks"
    assert d(None, None) is None and d(0, -1) is None


def test_budget_abbruch_ist_ein_eigener_grund(root: Path) -> None:
    """Akzeptanz: endet claude mit error_max_budget_usd, steht
    lauf.budget_erreicht, und die Sitzung bleibt im Sitzungsbuch."""
    heim = root / "heim"
    heim.mkdir()
    alt_home = os.environ.get("HOME")
    os.environ["HOME"] = str(heim)      # Sitzungsbuch liegt unter ~/.agent-dashboard
    try:
        arbeit = root / "arbeit"
        arbeit.mkdir()
        claude = _fake_claude(root)
        lauf: dict = {}
        verbrauch: dict = {}
        resume = {"an": True}
        result, log, rc = aw.run_claude_sitzung(
            resume, "worker", "task-teuer", claude, "budget: rechne lange", arbeit, False,
            verbrauch=verbrauch, lauf_meta=lauf, max_budget=5)
        argv = _argv(root)
        assert argv[argv.index("--max-budget-usd") + 1] == "5", argv
        assert rc == 1, "angehalten ist kein Erfolg"
        assert lauf.get("budget_erreicht") is True and lauf.get("budget") == 5, lauf
        assert lauf.get("fortsetzbar") is True and lauf.get("session_id"), lauf
        assert "Schritt eins ist fertig." in result and "Kostendeckel 5 $ erreicht" in result, result
        assert "Kostendeckel 5 $ erreicht (nach 5.07 $)" in log and "claude --resume" in log, log
        assert abs(verbrauch.get("total_cost_usd") - 5.07) < 1e-9, verbrauch
        buch = aw.lade_sitzungen("worker")
        assert buch["tasks"].get("task-teuer"), f"Sitzung muss im Buch bleiben: {buch}"
        # derselbe Task noch einmal angestoßen: setzt GENAU diese Sitzung fort
        lauf2: dict = {}
        aw.run_claude_sitzung(resume, "worker", "task-teuer", claude, "weiter", arbeit, False,
                              lauf_meta=lauf2, max_budget=5)
        argv = _argv(root)
        assert argv[argv.index("--resume") + 1] == lauf["session_id"], argv
        assert lauf2.get("sitzung") == "fortgesetzt" and "budget_erreicht" not in lauf2, lauf2
        # ein Budget-Stopp zählt nicht als sofortiger Fehlschlag (Fehlerserie)
        aw._schnelle_fehler = 0
        for _ in range(aw.FEHLER_SCHWELLE + 2):
            assert aw.fehlerserie("error", 1.0, budget_stopp=True) is False
        assert [aw.fehlerserie("error", 1.0) for _ in range(aw.FEHLER_SCHWELLE)][-1] is True
        aw._schnelle_fehler = 0
    finally:
        if alt_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = alt_home


def test_alte_claude_version_ohne_budget(root: Path) -> None:
    claude = _fake_claude(root, kennt=("--effort",))
    lauf: dict = {}
    result, _log, rc = aw.run_claude_sitzung(
        None, "worker", "task-1", claude, "budget egal", root, False,
        lauf_meta=lauf, max_budget=5)
    assert (result, rc) == ("FERTIG", 0), "ohne den Schalter läuft der Task einfach durch"
    assert "--max-budget-usd" not in _argv(root)
    assert lauf.get("budget_ignoriert") is True and "budget_erreicht" not in lauf, lauf


def test_budget_ereignis_und_meldung(root: Path) -> None:
    """Server-Seite: Ereignis `budget` (Warnung) und die Push-Zeile an den
    Auftraggeber — „nach 5,07 $ angehalten, mit claude --resume … fortsetzbar"."""
    lauf = {"budget_erreicht": True, "budget": 5.0, "fortsetzbar": True,
            "session_id": "11111111-2222-3333-4444-555555555555", "sitzung": "neu"}
    for sender in ("orchestrator", "chef"):
        mb = _task(root, f"task-{sender}", sender=sender)
        mb.claim_task(f"task-{sender}", von=CLAIM_WATCHER)
        mb.write_response(f"task-{sender}", "Schritt eins.", "error",
                          verbrauch={"total_cost_usd": 5.07}, lauf=lauf)
    arten = [e for e in ereignisse.lies(root, "worker", 50)["eintraege"] if e["art"] == "budget"]
    assert len(arten) == 2, arten
    e = arten[0]
    assert e["schwere"] == "warnung" and "Kostendeckel 5.00 $ erreicht" in e["text"], e
    assert "nach 5.07 $ angehalten" in e["text"] and "fortsetzbar" in e["text"], e
    # Auftraggeber = Mensch: die Response trägt den Hinweis (Push-Zeile)
    antwort = [x for x in _inbox(root, "orchestrator") if x.get("kind") == "response"]
    assert len(antwort) == 1, antwort
    hinweis = antwort[0]["hinweis"]
    assert "nach 5.07 $ angehalten" in hinweis and "Kostendeckel 5.00 $" in hinweis, hinweis
    assert "claude --resume 11111111-2222-3333-4444-555555555555" in hinweis, hinweis
    # Auftraggeber = Agent: zusätzlich eine Nachricht an den Menschen
    an_chef = [x for x in _inbox(root, "chef") if x.get("kind") == "response"]
    assert an_chef and "angehalten" in an_chef[0]["hinweis"], an_chef
    post = [x for x in _inbox(root, "orchestrator") if x.get("kind") == "message"]
    assert len(post) == 1 and "task-chef" in post[0]["text"] and post[0]["weckt"] is False, post
    # ignorierter Deckel steht im Lauf-Eintrag
    ereignisse.lauf_ereignisse(root, "worker", "task-x", "done", None, 60.0,
                               {"total_cost_usd": 0.5}, {"budget_ignoriert": True})
    assert any("Kostendeckel ignoriert" in x["text"]
               for x in ereignisse.lies(root, "worker", 50)["eintraege"] if x["art"] == "lauf")


def test_budget_flags_und_send_task(ws: Path) -> None:
    from app import auto_watcher
    f = auto_watcher._kosten_flags
    assert f({"max_kosten_lauf": 5}) == "", "ohne Modus bleibt es beim Warnen (#55)"
    assert f({"max_kosten_lauf": 5, "max_kosten_lauf_modus": "warnen"}) == ""
    assert f({"max_kosten_lauf": 5, "max_kosten_lauf_modus": "stoppen"}) == " --max-budget 5"
    assert f({"max_kosten_lauf": "2.50", "max_kosten_lauf_modus": "Stoppen"}) == " --max-budget 2.5"
    for unsinn in (0, -1, "viel", "5; rm -rf ~", None):
        assert f({"max_kosten_lauf": unsinn, "max_kosten_lauf_modus": "stoppen"}) == "", unsinn
    from tests.test_mcp_tools import _mcp_server_laden, _tools
    ms = _mcp_server_laden(ws)
    root = ws / "mailboxes"
    for n in ("worker", "chef"):
        (root / n).mkdir(parents=True, exist_ok=True)
    t = _tools(ms)
    ok = t["send_task"](to="worker", instruction="rechne", sender="chef", max_kosten=2.5)
    assert ok.get("max_kosten") == 2.5, ok
    assert _lies(root / "worker" / "inbox" / f"{ok['id']}.json")["max_kosten"] == 2.5
    for unsinn in (0, -4, "viel"):
        assert "max_kosten" in t["send_task"](to="worker", instruction="x", sender="chef",
                                              max_kosten=unsinn).get("error", ""), unsinn


TESTS = [test_watcher_anspruch_trotz_frischer_mailbox_marke,
         test_watcher_herzschlag_schuetzt_weiter,
         test_automatik_aus_kurze_frist_ohne_zaehler,
         test_kurze_frist_nicht_fuer_datei_watcher_und_geparkte,
         test_beim_ausschalten_sofort_zurueck,
         test_pflege_kennt_den_ist_zustand,
         test_von_hand_zurueck,
         test_sitzungs_zustellung_verliert_die_watcher_marke,
         test_pflege_meldet_einmal_je_tag,
         test_pflege_schreibt_das_tagesereignis,
         test_routine_ausblenden,
         test_erinnerung_an_den_menschen,
         test_niemand_da_zeigt_es_dem_menschen,
         test_faelliges_ueberlebt_die_aufbewahrungsfrist,
         test_verschieben_per_auswahl,
         test_push_abschaltbar,
         test_remind_tool_fuer_mensch,
         test_effort_kommandozeile,
         test_effort_rangfolge,
         test_effort_erreicht_claude,
         test_alte_claude_version_ohne_effort,
         test_rollen_effort_und_vorlagen,
         test_send_task_effort,
         test_effort_flags_und_auswertung,
         test_budget_kommandozeile_und_deckel,
         test_budget_abbruch_ist_ein_eigener_grund,
         test_alte_claude_version_ohne_budget,
         test_budget_ereignis_und_meldung,
         test_budget_flags_und_send_task]


def main() -> None:
    for test in TESTS:
        tmp = Path(tempfile.mkdtemp(prefix="issues-69-76-"))
        try:
            test(tmp)
            print(f"OK  {test.__name__}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print(f"alle {len(TESTS)} Tests zu den Issues #69–#76 grün")


if __name__ == "__main__":
    main()
