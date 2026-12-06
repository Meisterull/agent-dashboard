"""Erinnerungs-Postfach je Agent (Issue #52).

Ein Agent hinterlegt sich selbst eine Notiz mit Fälligkeit („am 26.11. prüfen,
ob der Backup-Job durchlief"); zum Termin landet sie in SEINER Inbox — als
Task (die Automatik arbeitet sie ab) oder als Nachricht. Die Zeitpläne
(app/zeitplaene.py) decken das nicht: die pflegt nur der Mensch, sie
wiederholen sich, und einen einmaligen Termin kennen sie nicht.

  * Ablage `mailboxes/<agent>/erinnerungen.json`, geschrieben unter dem
    Mailbox-Lock des Agenten.
  * `when` = ISO-Datum oder Datum mit Uhrzeit in SERVERZEIT (TZ steht in
    docker-compose); ohne Uhrzeit gilt 08:00.
  * Verpasste Termine (Server war aus) werden NACHGEHOLT — eine vergessene
    Erinnerung ist schlimmer als eine verspätete.
  * `als`: "task" | "message"; ohne Angabe entscheidet sich das bei der
    Zustellung: Task, wenn die Automatik des Agenten an ist, sonst Nachricht.
  * Zugestellt wird mit Absender `orchestrator`: das Ergebnis eines
    Erinnerungs-Tasks erreicht so den Menschen (Panel + Push).

Erinnerungen an den MENSCHEN (Issue #70): `fuer="mensch"` — zum Termin landet
nichts in der Inbox des Agenten. Der Eintrag wird beim Menschen fällig
(`mensch: "faellig"` → Banner, Push mit Knöpfen, Liste „Meine Erinnerungen")
und bleibt es, bis er „erledigt" sagt oder verschiebt (`mensch: "spaeter"`,
`mensch_wieder`). Zum Nachlesen geht einmal eine Nachricht des anlegenden
Agenten an den Orchestrator. Dasselbe passiert mit einer EIGENEN Erinnerung
eines Agenten, bei dem zum Termin niemand ist (Automatik aus, keine Sitzung
fragt das Postfach ab): sie liegt sonst unbemerkt in seiner Inbox.

Nur Standardlib.
"""
from __future__ import annotations

import json
import os
import re
import secrets
from datetime import datetime, time as uhrzeit, timedelta
from pathlib import Path
from typing import Any, Callable

from app import ereignisse
from app.mailbox import ORCHESTRATOR, Mailbox, Task, atomic_write_json, new_id

DATEI = "erinnerungen.json"
STANDARD_UHRZEIT = uhrzeit(8, 0)
MAX_OFFEN = 200
MAX_TEXT = 4000
ERLEDIGT_TAGE = 30.0
MENSCH = "mensch"
# Zustände des Felds `mensch` (Issue #70)
M_FAELLIG, M_SPAETER, M_ERLEDIGT = "faellig", "spaeter", "erledigt"
SPAETER_MINUTEN = 60
# Push-Einstellung (settings.json `erinnerung_push`): Default AN — eine
# ausdrücklich angelegte Erinnerung, die niemand bekommt, ist genau der Fehler.
PUSH_STANDARD: dict[str, Any] = {"an": True, "ohne": [], "pause_bis": None}
_ID_RE = re.compile(r"^erin-[0-9a-f]{10}$")


class ErinnerungFehler(Exception):
    """Fachlicher Fehler mit Klartext."""


def parse_wann(when: Any) -> datetime:
    """ISO-Datum/-Zeitpunkt → tz-behafteter Zeitpunkt in Serverzeit."""
    roh = str(when or "").strip()
    if not roh:
        raise ErinnerungFehler("when fehlt — z. B. 2026-11-26 oder 2026-11-26T09:00")
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", roh):
            ziel = datetime.combine(datetime.fromisoformat(roh).date(), STANDARD_UHRZEIT)
        else:
            ziel = datetime.fromisoformat(roh.replace("Z", "+00:00"))
    except ValueError:
        raise ErinnerungFehler(
            f"when muss ein ISO-Datum sein (2026-11-26 oder 2026-11-26T09:00), "
            f"nicht {when!r}") from None
    return ziel.astimezone()


def _lade(box: Mailbox) -> list[dict[str, Any]]:
    try:
        daten = json.loads((box.base / DATEI).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return []
    return [e for e in daten if isinstance(e, dict) and e.get("id")] if isinstance(daten, list) else []


def _speichere(box: Mailbox, eintraege: list[dict[str, Any]]) -> None:
    atomic_write_json(box.base / DATEI, eintraege)  # type: ignore[arg-type]


def lege_an(root: str | os.PathLike, agent: str, when: Any, text: str,
            project: str | None = None, als: str | None = None,
            von: str | None = None, thread: str | None = None,
            fuer: str | None = None) -> dict[str, Any]:
    text = str(text or "").strip()
    if not text:
        raise ErinnerungFehler("text fehlt — woran soll erinnert werden?")
    if als not in (None, "", "task", "message"):
        raise ErinnerungFehler('als muss "task" oder "message" sein')
    fuer = str(fuer or "").strip().lower() or None
    if fuer not in (None, MENSCH):
        raise ErinnerungFehler('fuer muss "mensch" sein oder fehlen (= du selbst)')
    if fuer == MENSCH:
        als = None   # geht an den Menschen, nicht als Task/Nachricht an den Agenten
    ziel = parse_wann(when)
    box = Mailbox(root, agent)
    eintrag = {
        "id": "erin-" + secrets.token_hex(5), "agent": agent,
        "faellig": ziel.isoformat(timespec="minutes"), "text": text[:MAX_TEXT],
        "project": (str(project).strip() or None) if project else None,
        "thread": thread or None, "als": als or None, "von": von or agent,
        "angelegt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": "offen",
    }
    if fuer == MENSCH:
        eintrag["fuer"] = MENSCH
    with box._lock():
        eintraege = _lade(box)
        if sum(1 for e in eintraege if e.get("status") == "offen") >= MAX_OFFEN:
            raise ErinnerungFehler(f"schon {MAX_OFFEN} offene Erinnerungen — erst aufräumen")
        eintraege.append(eintrag)
        _speichere(box, eintraege)
    ereignisse.schreibe(root, agent, "erinnerung",
                        f"Erinnerung {'an den Menschen ' if fuer == MENSCH else ''}angelegt für "
                        f"{eintrag['faellig'][:16].replace('T', ' ')}: "
                        f"{text[:120]}", erinnerung_id=eintrag["id"], zustand="angelegt")
    return eintrag


def liste(root: str | os.PathLike, agent: str,
          mit_erledigten: bool = False) -> list[dict[str, Any]]:
    if not (Path(root) / agent).is_dir():
        return []
    eintraege = _lade(Mailbox(root, agent))
    if not mit_erledigten:
        eintraege = [e for e in eintraege if e.get("status") == "offen"]
    return sorted(eintraege, key=lambda e: str(e.get("faellig") or ""))


def _aendere(root, agent: str, eid: str, fn: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    if not _ID_RE.fullmatch(eid or ""):
        raise ErinnerungFehler(f"ungültige Erinnerungs-ID: {eid!r}")
    box = Mailbox(root, agent)
    with box._lock():
        eintraege = _lade(box)
        treffer = next((e for e in eintraege if e["id"] == eid), None)
        if treffer is None or treffer.get("status") != "offen":
            raise ErinnerungFehler(f"keine offene Erinnerung {eid} bei {agent}")
        fn(treffer)
        _speichere(box, eintraege)
    return treffer


def loesche(root: str | os.PathLike, agent: str, eid: str) -> dict[str, Any]:
    e = _aendere(root, agent, eid, lambda e: e.update(
        status="geloescht", erledigt=datetime.now().astimezone().isoformat(timespec="seconds")))
    ereignisse.schreibe(root, agent, "erinnerung", f"Erinnerung gelöscht: {e['text'][:120]}",
                        erinnerung_id=eid, zustand="geloescht")
    return e


def verschiebe(root: str | os.PathLike, agent: str, eid: str, when: Any) -> dict[str, Any]:
    ziel = parse_wann(when).isoformat(timespec="minutes")
    return _aendere(root, agent, eid, lambda e: e.update(faellig=ziel))


def _auftrag(e: dict[str, Any]) -> str:
    return (f"[Erinnerung {e['id']}, angelegt am {str(e.get('angelegt'))[:16].replace('T', ' ')} "
            f"von {e.get('von') or e['agent']}, fällig {e['faellig'][:16].replace('T', ' ')}]\n\n"
            f"{e['text']}")


def stelle_faellige_zu(root: str | os.PathLike, automatik_an: Callable[[str], bool],
                       jetzt: datetime | None = None,
                       niemand_da: Callable[[str], bool] | None = None) -> list[dict[str, Any]]:
    """Alle fälligen Erinnerungen zustellen (auch verspätete): eigene in die
    Inbox ihres Agenten, solche mit `fuer="mensch"` an den Menschen.

    `niemand_da(agent)` (Issue #70): ist beim Agenten gerade niemand, wird
    auch seine EIGENE fällige Erinnerung beim Menschen fällig (`niemand`).
    → die zugestellten Einträge; was beim Menschen fällig geworden ist, trägt
    `mensch == "faellig"` (auch erneut Fällige nach „später": `erneut`)."""
    jetzt = jetzt or datetime.now().astimezone()
    stempel = jetzt.isoformat(timespec="seconds")
    zugestellt: list[dict[str, Any]] = []
    try:
        ordner = [d for d in Path(root).iterdir() if d.is_dir() and (d / DATEI).is_file()]
    except OSError:
        return zugestellt
    for d in ordner:
        try:
            box = Mailbox(root, d.name)
        except ValueError:
            continue
        with box._lock():
            eintraege = _lade(box)
            geaendert = False
            for e in eintraege:
                # „später" beim Menschen: zum neuen Termin wieder fällig
                if e.get("mensch") == M_SPAETER:
                    try:
                        wieder = datetime.fromisoformat(str(e.get("mensch_wieder"))).astimezone()
                    except ValueError:
                        wieder = jetzt
                    if wieder <= jetzt:
                        e.update(mensch=M_FAELLIG, mensch_seit=stempel)
                        e.pop("mensch_wieder", None)
                        geaendert = True
                        zugestellt.append({**e, "erneut": True})
                    continue
                if e.get("status") != "offen":
                    continue
                try:
                    if datetime.fromisoformat(str(e["faellig"])).astimezone() > jetzt:
                        continue
                except (ValueError, KeyError):
                    continue
                if e.get("fuer") == MENSCH:
                    art = MENSCH   # NICHT in die Inbox des Agenten (Issue #70)
                    e.update(mensch=M_FAELLIG, mensch_seit=stempel)
                else:
                    art = e.get("als") or ("task" if automatik_an(d.name) else "message")
                    if art == "task":
                        task = Task(task_id=new_id("task"), agent=d.name, sender=ORCHESTRATOR,
                                    instruction=_auftrag(e), project=e.get("project"),
                                    thread=e.get("thread"))
                        box.put_task(task)
                        e["zugestellt_als"] = task.task_id
                    else:
                        env = box.post({"kind": "message", "sender": ORCHESTRATOR, "to": d.name,
                                        "text": "⏰ " + _auftrag(e), "erinnerung": e["id"]})
                        e["zugestellt_als"] = env.get("id")
                    if d.name != ORCHESTRATOR and niemand_da is not None and niemand_da(d.name):
                        e.update(mensch=M_FAELLIG, mensch_seit=stempel, niemand=True)
                e.update(status="zugestellt", art=art, erledigt=stempel)
                geaendert = True
                zugestellt.append(dict(e))
            # Erledigtes nach einer Weile vergessen — aber nie, was beim
            # Menschen noch fällig oder verschoben ist
            grenze = jetzt.timestamp() - ERLEDIGT_TAGE * 86400
            behalten = []
            for e in eintraege:
                try:
                    alt = (e.get("status") != "offen" and e.get("erledigt")
                           and e.get("mensch") not in (M_FAELLIG, M_SPAETER)
                           and datetime.fromisoformat(str(e["erledigt"])).timestamp() < grenze)
                except ValueError:
                    alt = False
                if alt:
                    geaendert = True
                else:
                    behalten.append(e)
            if geaendert:
                _speichere(box, behalten)
    # Außerhalb des Agenten-Locks (nie zwei Mailbox-Locks verschachteln):
    # Nachricht zum Nachlesen an den Orchestrator, Absender = der Agent.
    for e in zugestellt:
        if e.get("erneut"):
            continue
        if e["art"] == MENSCH:
            try:
                Mailbox(root, ORCHESTRATOR).post({
                    "kind": "message", "sender": e["agent"], "to": ORCHESTRATOR,
                    "text": "⏰ " + _auftrag(e), "erinnerung_mensch": e["id"], "weckt": False})
            except (ValueError, OSError):
                pass
            ereignisse.schreibe(root, e["agent"], "erinnerung",
                                f"Erinnerung an den Menschen fällig: {e['text'][:120]}",
                                erinnerung_id=e["id"], zustand="faellig")
            continue
        ereignisse.schreibe(root, e["agent"], "erinnerung",
                            f"Erinnerung zugestellt als {e['art']}"
                            + (" — dort ist niemand, dem Menschen gezeigt" if e.get("niemand") else "")
                            + f": {e['text'][:120]}",
                            task_id=e["zugestellt_als"] if e["art"] == "task" else None,
                            erinnerung_id=e["id"], zustand="zugestellt")
    return zugestellt


# --- Erinnerungen beim Menschen (Issue #70) ---------------------------------

def _zustand(e: dict[str, Any]) -> str | None:
    """faellig | spaeter | offen | erledigt — oder None: geht den Menschen nichts an."""
    if e.get("status") == "geloescht":
        return None
    if e.get("mensch") in (M_FAELLIG, M_SPAETER, M_ERLEDIGT):
        return e["mensch"]
    if e.get("fuer") == MENSCH and e.get("status") == "offen":
        return "offen"
    return None


def fuer_mensch(root: str | os.PathLike, mit_erledigten: bool = False) -> list[dict[str, Any]]:
    """Alles, was den Menschen betrifft, über ALLE Mailboxen: fällig zuerst,
    dann verschoben/offen nach Termin, zuletzt (auf Wunsch) Erledigtes."""
    aus: list[dict[str, Any]] = []
    try:
        ordner = [d for d in Path(root).iterdir() if d.is_dir() and (d / DATEI).is_file()]
    except OSError:
        return aus
    for d in ordner:
        try:
            eintraege = _lade(Mailbox(root, d.name))
        except ValueError:
            continue
        for e in eintraege:
            zustand = _zustand(e)
            if zustand is None or (zustand == M_ERLEDIGT and not mit_erledigten):
                continue
            aus.append({**e, "agent": d.name, "zustand": zustand})
    rang = {M_FAELLIG: 0, M_SPAETER: 1, "offen": 1, M_ERLEDIGT: 2}
    aus.sort(key=lambda e: (rang[e["zustand"]],
                            str(e.get("mensch_wieder") or e.get("faellig") or "")))
    return aus


def ziel_fuer(aktion: str, when: Any = None, jetzt: datetime | None = None) -> datetime:
    """Neuer Termin für „später": 1 h, morgen 08:00, nächster Montag 08:00
    oder ein eigener Zeitpunkt (`wann` + when)."""
    jetzt = jetzt or datetime.now().astimezone()
    if aktion == "spaeter":
        return jetzt + timedelta(minutes=SPAETER_MINUTEN)
    if aktion in ("morgen", "montag"):
        tage = 1 if aktion == "morgen" else ((7 - jetzt.weekday()) % 7 or 7)
        tag = (jetzt + timedelta(days=tage)).date()
        return datetime.combine(tag, STANDARD_UHRZEIT).astimezone()
    if aktion == "wann":
        return parse_wann(when)
    raise ErinnerungFehler(f"unbekannte Aktion: {aktion!r}")


def mensch_aktion(root: str | os.PathLike, agent: str, eid: str, aktion: str,
                  when: Any = None, jetzt: datetime | None = None) -> dict[str, Any]:
    """Der Mensch reagiert: `erledigt` schließt, `spaeter`/`morgen`/`montag`/
    `wann` verschieben. Eine noch nicht fällige Erinnerung an den Menschen
    bekommt dabei einfach einen neuen Termin."""
    if not _ID_RE.fullmatch(eid or ""):
        raise ErinnerungFehler(f"ungültige Erinnerungs-ID: {eid!r}")
    jetzt = jetzt or datetime.now().astimezone()
    stempel = jetzt.isoformat(timespec="seconds")
    ziel = None if aktion == "erledigt" else ziel_fuer(aktion, when, jetzt)
    box = Mailbox(root, agent)
    with box._lock():
        eintraege = _lade(box)
        e = next((x for x in eintraege if x["id"] == eid), None)
        zustand = _zustand(e) if e else None
        if zustand not in (M_FAELLIG, M_SPAETER, "offen"):
            raise ErinnerungFehler(f"keine offene Erinnerung {eid} für den Menschen bei {agent}")
        if aktion == "erledigt":
            if zustand == "offen":   # vor dem Termin abgehakt
                e.update(status="zugestellt", art=MENSCH)
            # `erledigt` neu stempeln: ab jetzt läuft die Aufbewahrungsfrist
            e.update(mensch=M_ERLEDIGT, mensch_erledigt=stempel, erledigt=stempel)
            e.pop("mensch_wieder", None)
        elif zustand == "offen":
            e["faellig"] = ziel.isoformat(timespec="minutes")
        else:
            e.update(mensch=M_SPAETER, mensch_wieder=ziel.isoformat(timespec="minutes"))
        _speichere(box, eintraege)
        ergebnis = {**e, "agent": agent, "zustand": _zustand(e)}
    if aktion == "erledigt":
        ereignisse.schreibe(root, agent, "erinnerung",
                            f"Erinnerung vom Menschen erledigt: {e['text'][:120]}",
                            erinnerung_id=eid, zustand="erledigt")
    else:
        ereignisse.schreibe(root, agent, "erinnerung",
                            f"Erinnerung vom Menschen verschoben auf "
                            f"{ziel.isoformat(timespec='minutes')[:16].replace('T', ' ')}: "
                            f"{e['text'][:120]}", erinnerung_id=eid, zustand="verschoben")
    return ergebnis


def push_einstellung(settings: dict[str, Any] | None) -> dict[str, Any]:
    roh = (settings or {}).get("erinnerung_push")
    aus = dict(PUSH_STANDARD)
    if isinstance(roh, dict):
        aus.update({k: v for k, v in roh.items() if k in PUSH_STANDARD and v is not None})
    return aus


def push_erlaubt(settings: dict[str, Any] | None, agent: str,
                 jetzt: datetime | None = None) -> bool:
    """Push abschaltbar: global, je Agent und zeitweise (Urlaub). Die Anzeige
    im Banner bleibt in jedem Fall."""
    einst = push_einstellung(settings)
    if not einst.get("an") or agent in (einst.get("ohne") or []):
        return False
    try:
        bis = einst.get("pause_bis")
        if bis and datetime.fromisoformat(str(bis)).astimezone() > (jetzt or datetime.now().astimezone()):
            return False
    except ValueError:
        pass
    return True


def push_meldung(e: dict[str, Any]) -> dict[str, Any]:
    """Titel, Text und Knöpfe der Push-Meldung zu einer beim Menschen
    fälligen Erinnerung. Der Service Worker zeigt so viele Knöpfe, wie das
    Gerät zulässt (meist zwei) — die wichtigsten stehen vorn."""
    if e.get("niemand"):
        titel = f"⏰ {e['agent']}: dort ist niemand"
        text = f"{e['agent']} wollte sich erinnern: {e['text']}"
    else:
        titel = f"⏰ Erinnerung von {e.get('von') or e['agent']}"
        text = e["text"]
    return {"titel": titel, "text": text[:180], "tag": e["id"],
            "url": "/?tab=agenten&zeige=erinnerungen",
            "extra": {"art": "erinnerung", "agent": e["agent"], "eid": e["id"],
                      "optionen": ["erledigt", "spaeter", "morgen", "stumm"]}}
