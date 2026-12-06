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
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from app import ereignisse
from app.mailbox import (CLAIM_KANAL_MCP, CLAIM_SITZUNG, CLAIM_WATCHER, Mailbox, Task,
                         pflege)

H = 3600.0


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
         test_routine_ausblenden]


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
