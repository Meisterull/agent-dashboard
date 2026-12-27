"""Lagebild (20.12.2026, per /ausfragen abgenommen) — die Dashboard-Seite.

Das Lagebild selbst entsteht auf EINER Maschine (`verbindung`, Standard: die
Leitstand-Maschine) durch `scripts/lagebild.py` und liegt dort in ~/lagebild/
(Projektseiten, Vorhaben-Seiten, Übersicht, Eingang, eigenes Git). Dieses
Modul hält, was der Mensch einstellt, und spricht per SSH/SFTP mit der
Maschine:

  * Einstellungen in DATA_CONFIG_DIR/lagebild.json: an/aus, Uhrzeit, Konto
    und Modell der Läufe, je Projekt `unterwegs` (Konto-ID oder leer) und
    `sperre` (Dateimuster, die der Lauf nie sieht), Vorhaben (Name, Ziel,
    Mitglieder, unterwegs), bestätigte Abhängigkeiten, gestrichene
    Vorschläge, erledigte Einträge von unterwegs.
  * Lauf: Auftrag (.auftrag.json) + Skript per SFTP hinlegen, Skript
    abgelöst starten (nohup setsid) — ein Deploy des Dashboards bricht ihn
    nicht ab. Fortschritt in ~/lagebild/.status.json.
  * Planer (`runde`, jede Minute aus main.py): einmal am Tag ab `uhrzeit`;
    nach einem Lauf meldet er neue Einträge von unterwegs als Nachricht an
    den Orchestrator (→ Leitstand-Post) und Fehler im Ereignis-Log.

Die Projektliste ist die der Projekt-Terminals der Maschine (projekte.yaml) —
eine zweite Liste gibt es nicht.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import Any

from app import config

DATEI = config.DATA_CONFIG_DIR / "lagebild.json"
ZUSTAND = config.DATA_CONFIG_DIR / "lagebild_zustand.json"
REMOTE_SKRIPT = ".agent-dashboard/lagebild.py"
REMOTE_ORDNER = "lagebild"
MODELLE = ("haiku", "sonnet")
TOT_NACH_S = 2 * 3600          # .status.json sagt „läuft“, aber so alt → abgestürzt
MAX_VORHABEN = 20
MAX_ABH = 300
_SPERRE = threading.Lock()
_NAME_RE = re.compile(r"^[a-zA-Z0-9_-]{1,32}$")
_STEUER = re.compile(r"[\x00-\x1f\x7f]")
_UHR_RE = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
_MUSTER_RE = re.compile(r"^[^\x00-\x1f\x7f/][^\x00-\x1f\x7f]{0,99}$")
_ID_RE = re.compile(r"^[0-9a-f]{6,24}$")


class LagebildFehler(Exception):
    """Klartext für den Menschen."""


# --- Einstellungen ------------------------------------------------------------

def _vorgabe_verbindung() -> str:
    from app import leitstand, projekte
    try:
        m = leitstand.einstellung()["maschine"]
    except Exception:  # noqa: BLE001
        m = ""
    if m:
        return m
    alle = projekte.lade_alle()
    return next(iter(alle), "")


def _leer() -> dict[str, Any]:
    return {"an": False, "verbindung": "", "uhrzeit": "03:00", "konto": "konto1",
            "modell": "haiku", "projekte": {}, "vorhaben": [], "abhaengigkeiten": [],
            "gestrichen": [], "erledigt_unterwegs": []}


def lade() -> dict[str, Any]:
    """Wirksame Einstellung; eine kaputte Datei gilt als leer (der Planer
    läuft dann nicht an, weil `an` fehlt)."""
    cfg = _leer()
    try:
        roh = json.loads(DATEI.read_text(encoding="utf-8"))
        if isinstance(roh, dict):
            cfg.update({k: roh[k] for k in cfg if k in roh})
    except (OSError, ValueError):
        pass
    if not cfg["verbindung"]:
        cfg["verbindung"] = _vorgabe_verbindung()
    return cfg


def _text(wert: Any, feld: str, grenze: int, leer_ok: bool = True) -> str:
    s = str(wert if wert is not None else "").strip()
    if _STEUER.search(s.replace("\n", " ")) or len(s) > grenze:
        raise LagebildFehler(f"{feld}: höchstens {grenze} Zeichen, keine Steuerzeichen")
    if not s and not leer_ok:
        raise LagebildFehler(f"{feld} fehlt")
    return s


def _konto_ok(wert: Any, feld: str) -> str:
    from app import konten
    s = str(wert or "").strip()
    if s and konten.hole(s) is None:
        raise LagebildFehler(f"{feld}: Konto {s!r} ist unbekannt")
    return s


def pruefe(roh: Any) -> dict[str, Any]:
    """Was der Dialog speichern darf — ganz oder gar nicht. Abhängigkeiten,
    Gestrichenes und Erledigtes ändern nur die eigenen Aktionen."""
    if not isinstance(roh, dict):
        raise LagebildFehler("Einstellung muss ein Objekt sein")
    aus: dict[str, Any] = {"an": bool(roh.get("an"))}
    v = str(roh.get("verbindung") or "").strip()
    if v and not _NAME_RE.match(v):
        raise LagebildFehler("Verbindung: ungültiger Name")
    aus["verbindung"] = v
    uhr = str(roh.get("uhrzeit") or "03:00").strip()
    if not _UHR_RE.match(uhr):
        raise LagebildFehler("Uhrzeit bitte als HH:MM")
    aus["uhrzeit"] = uhr
    aus["konto"] = _konto_ok(roh.get("konto") or "konto1", "Konto der Läufe") or "konto1"
    modell = str(roh.get("modell") or "haiku")
    if modell not in MODELLE:
        raise LagebildFehler(f"Modell: {', '.join(MODELLE)}")
    aus["modell"] = modell
    if "projekte" not in roh:          # nicht mitgeschickt = unverändert lassen
        projekte_roh = None
    else:
        projekte_roh = roh.get("projekte") or {}
    if projekte_roh is not None and not isinstance(projekte_roh, dict):
        raise LagebildFehler("projekte muss ein Objekt sein")
    pr: dict[str, Any] = {}
    for name, e in (projekte_roh or {}).items():
        if not _NAME_RE.match(str(name)) or not isinstance(e, dict):
            raise LagebildFehler(f"Projekt {name!r}: ungültig")
        sperre = e.get("sperre") or []
        if isinstance(sperre, str):
            sperre = [s for s in (x.strip() for x in sperre.split(",")) if s]
        if not isinstance(sperre, list) or len(sperre) > 30:
            raise LagebildFehler(f"Projekt {name}: Sperrliste ungültig")
        for m in sperre:
            if not isinstance(m, str) or not _MUSTER_RE.match(m) or ".." in m:
                raise LagebildFehler(f"Projekt {name}: Muster {m!r} ungültig")
        eintrag = {"unterwegs": _konto_ok(e.get("unterwegs"), f"Projekt {name}"),
                   "sperre": list(sperre)}
        if eintrag["unterwegs"] or eintrag["sperre"]:
            pr[str(name)] = eintrag
    if projekte_roh is not None:
        aus["projekte"] = pr
    if "vorhaben" not in roh:
        return aus
    vh_roh = roh.get("vorhaben") or []
    if not isinstance(vh_roh, list) or len(vh_roh) > MAX_VORHABEN:
        raise LagebildFehler(f"höchstens {MAX_VORHABEN} Vorhaben")
    vh, namen = [], set()
    for e in vh_roh:
        if not isinstance(e, dict):
            raise LagebildFehler("Vorhaben ungültig")
        name = _text(e.get("name"), "Name des Vorhabens", 60, leer_ok=False)
        if name.lower() in namen:
            raise LagebildFehler(f"Vorhaben „{name}“ doppelt")
        namen.add(name.lower())
        mitglieder = e.get("mitglieder") or []
        if not isinstance(mitglieder, list) or not all(
                isinstance(m, str) and _NAME_RE.match(m) for m in mitglieder):
            raise LagebildFehler(f"Vorhaben „{name}“: Mitglieder ungültig")
        vh.append({"name": name, "ziel": _text(e.get("ziel"), "Ziel", 500),
                   "mitglieder": list(dict.fromkeys(mitglieder)),
                   "unterwegs": _konto_ok(e.get("unterwegs"), f"Vorhaben {name}")})
    aus["vorhaben"] = vh
    return aus


def _schreibe(cfg: dict[str, Any]) -> None:
    gespeichert = {k: cfg[k] for k in _leer()}
    config._atomic_write_text(DATEI, json.dumps(gespeichert, ensure_ascii=False, indent=2))


def speichere(roh: Any) -> dict[str, Any]:
    neu = pruefe(roh)
    with _SPERRE:
        cfg = lade()
        cfg.update(neu)
        _schreibe(cfg)
    return lade()


def _neue_id(was: str) -> str:
    import hashlib
    return hashlib.sha1(f"{was}|{time.time()}".encode()).hexdigest()[:10]


def abhaengigkeit(aktion: str, daten: dict[str, Any]) -> dict[str, Any]:
    """bestaetigen {von, braucht_von, was} · streichen {von, braucht_von, was}
    · status {id, status: offen|erledigt} · entfernen {id}."""
    with _SPERRE:
        cfg = lade()
        deps = list(cfg["abhaengigkeiten"])
        if aktion in ("bestaetigen", "streichen"):
            von = _text(daten.get("von"), "von", 32, leer_ok=False)
            bv = _text(daten.get("braucht_von"), "braucht_von", 32, leer_ok=False)
            was = _text(daten.get("was"), "was", 200, leer_ok=False)
            if not (_NAME_RE.match(von) and _NAME_RE.match(bv)):
                raise LagebildFehler("Projektname ungültig")
            schluessel = schluessel_von(von, bv, was)
            if aktion == "bestaetigen":
                if len(deps) >= MAX_ABH:
                    raise LagebildFehler("zu viele Abhängigkeiten")
                if not any(schluessel_von(d["von"], d["braucht_von"], d["was"]) == schluessel
                           for d in deps):
                    deps.append({"id": _neue_id(schluessel), "von": von, "braucht_von": bv,
                                 "was": was, "status": "offen"})
            elif schluessel not in cfg["gestrichen"]:
                cfg["gestrichen"] = (cfg["gestrichen"] + [schluessel])[-1000:]
        elif aktion in ("status", "entfernen"):
            did = str(daten.get("id") or "")
            treffer = [d for d in deps if d.get("id") == did]
            if not treffer:
                raise LagebildFehler("Abhängigkeit nicht gefunden")
            if aktion == "entfernen":
                deps = [d for d in deps if d.get("id") != did]
            else:
                st = str(daten.get("status") or "")
                if st not in ("offen", "erledigt"):
                    raise LagebildFehler("Status: offen oder erledigt")
                treffer[0]["status"] = st
        else:
            raise LagebildFehler(f"unbekannte Aktion {aktion!r}")
        cfg["abhaengigkeiten"] = deps
        _schreibe(cfg)
        return cfg


def schluessel_von(von: str, braucht_von: str, was: str) -> str:
    """Gleiche Regel wie dep_schluessel in scripts/lagebild.py."""
    return f"{von.strip().lower()}|{braucht_von.strip().lower()}|{' '.join(was.lower().split())}"


def unterwegs_erledigt(eid: str, erledigt: bool = True) -> None:
    if not _ID_RE.match(eid or ""):
        raise LagebildFehler("ungültige Kennung")
    with _SPERRE:
        cfg = lade()
        liste = [x for x in cfg["erledigt_unterwegs"] if x != eid]
        if erledigt:
            liste.append(eid)
        cfg["erledigt_unterwegs"] = liste[-2000:]
        _schreibe(cfg)


# --- Auftrag für das Skript ---------------------------------------------------

def auftrag(cfg: dict[str, Any], nur: list[str] | None = None,
            erzwingen: bool = False) -> dict[str, Any]:
    from app import konten, projekte

    liste = projekte.lade(cfg["verbindung"])
    if not liste:
        raise LagebildFehler(f"Auf „{cfg['verbindung']}“ sind keine Projekt-Terminals eingerichtet.")
    alle_konten = konten.lade()
    lauf_konto = konten.hole(cfg["konto"])
    if lauf_konto is None:
        raise LagebildFehler(f"Konto {cfg['konto']!r} ist unbekannt")
    ordner = [".claude"] + [o for o in (konten.ordner(k) for k in alle_konten) if o]
    eigen = cfg.get("projekte") or {}
    namen = {p["name"] for p in liste}
    if nur:
        fremd = [n for n in nur if n not in namen]
        if fremd:
            raise LagebildFehler(f"unbekanntes Projekt: {', '.join(fremd)}")
    return {
        "modell": cfg["modell"],
        "konto_ordner": konten.ordner(lauf_konto),
        "konten_ordner": list(dict.fromkeys(ordner)),
        "konten": {k["id"]: {"name": k["name"], "ordner": konten.ordner(k)} for k in alle_konten},
        "projekte": [{"name": p["name"], "pfad": p["pfad"],
                      "unterwegs": (eigen.get(p["name"]) or {}).get("unterwegs") or "",
                      "sperre": (eigen.get(p["name"]) or {}).get("sperre") or []}
                     for p in liste],
        "vorhaben": [{**v, "mitglieder": [m for m in v["mitglieder"] if m in namen]}
                     for v in cfg["vorhaben"]],
        "abhaengigkeiten": cfg["abhaengigkeiten"],
        "gestrichen": cfg["gestrichen"],
        "erledigt_unterwegs": cfg["erledigt_unterwegs"],
        "nur": nur or None,
        "erzwingen": bool(erzwingen),
        "wissen": _wissen_abschnitte(),
    }


def _wissen_abschnitte() -> dict[str, str]:
    """Abschnitt „Wissen“ je Konto fürs Doc (Wissensspeicher, 27.12.2026):
    Bereich firma → Konto Firma, privat → Konto Privat — nie über Kreuz."""
    from app import wissen
    einst = wissen.einstellung()
    if not einst["unterwegs"]:
        return {}
    aus = {}
    for bereich in wissen.BEREICHE:
        konto = wissen.konto_von(bereich, einst)
        if konto and konto not in aus:
            text = wissen.unterwegs_abschnitt(bereich)
            if text:
                aus[konto] = text
    return aus


def _wissen_von_unterwegs(neu: list[dict[str, Any]], verbindung: str) -> list[dict[str, Any]]:
    """„Merk dir: …“ aus dem Eingang wird ein Wissens-Eintrag (Bereich nach dem
    Konto, aus dem er kam). Rückgabe: was übrig bleibt (normale Ideen)."""
    from app import wissen
    einst = wissen.einstellung()
    bereich_von_konto = {wissen.konto_von(b, einst): b for b in wissen.BEREICHE}
    rest = []
    for e in neu:
        inhalt = wissen.aus_unterwegs(str(e.get("text") or ""))
        if not inhalt:
            rest.append(e)
            continue
        titel = inhalt.split(".")[0].split("\n")[0][:80].strip() or "Von unterwegs"
        projekt = f"{verbindung}/{e['projekt']}" if e.get("projekt") else ""
        try:
            wissen.neu(titel, inhalt, projekt=projekt, quelle="unterwegs",
                       bereich=bereich_von_konto.get(e.get("konto")) or "privat")
        except wissen.WissenFehler:
            rest.append(e)      # z. B. Geheimnis-Filter: bleibt als Idee sichtbar
    return rest


def _skript() -> Path:
    for wurzel in (Path(__file__).resolve().parents[2], Path("/app")):
        p = wurzel / "scripts" / "lagebild.py"
        if p.is_file():
            return p
    raise LagebildFehler("scripts/lagebild.py fehlt im Dashboard")


# --- Zustand des Planers (nicht vom Menschen editiert) ------------------------

def _zustand() -> dict[str, Any]:
    try:
        z = json.loads(ZUSTAND.read_text(encoding="utf-8"))
        return z if isinstance(z, dict) else {}
    except (OSError, ValueError):
        return {}


def _zustand_setzen(**werte: Any) -> None:
    with _SPERRE:
        z = _zustand()
        z.update(werte)
        config._atomic_write_text(ZUSTAND, json.dumps(z, ensure_ascii=False, indent=1))


# --- Mit der Maschine sprechen ------------------------------------------------

async def _lies(sftp, pfad: str, vorgabe: Any = None, roh: bool = False) -> Any:
    try:
        async with sftp.open(pfad, "rb") as f:
            daten = (await f.read()).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001 — fehlt/unlesbar = Vorgabe
        return vorgabe
    if roh:
        return daten
    try:
        return json.loads(daten)
    except ValueError:
        return vorgabe


async def _schreib(sftp, pfad: str, text: str) -> None:
    tmp = pfad + ".tmp"
    async with sftp.open(tmp, "wb") as f:
        await f.write(text.encode("utf-8"))
    await sftp.posix_rename(tmp, pfad)


def _laeuft(status: dict[str, Any] | None) -> bool:
    if not isinstance(status, dict) or not status.get("laeuft"):
        return False
    try:
        start = time.mktime(time.strptime(str(status.get("start"))[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return False
    return time.time() - start < TOT_NACH_S


async def starte(nur: list[str] | None = None, erzwingen: bool = False) -> dict[str, Any]:
    """Lauf auf der Maschine anstoßen; kehrt sofort zurück."""
    from app import remote_files

    cfg = lade()
    if not cfg["verbindung"]:
        raise LagebildFehler("Keine Maschine für das Lagebild gewählt.")
    a = auftrag(cfg, nur, erzwingen)
    skript = _skript().read_text(encoding="utf-8")
    try:
        async with remote_files._nutze(cfg["verbindung"]) as v:
            for d in (".agent-dashboard", REMOTE_ORDNER):
                try:
                    await v.sftp.mkdir(d)
                except Exception:  # noqa: BLE001 — gibt es schon
                    pass
            if _laeuft(await _lies(v.sftp, f"{REMOTE_ORDNER}/.status.json")):
                raise LagebildFehler("Es läuft schon ein Lagebild-Lauf.")
            await _schreib(v.sftp, REMOTE_SKRIPT, skript)
            await _schreib(v.sftp, f"{REMOTE_ORDNER}/.auftrag.json",
                           json.dumps(a, ensure_ascii=False))
            await v.conn.run(
                f'cd "$HOME/{REMOTE_ORDNER}" && nohup setsid python3 "$HOME/{REMOTE_SKRIPT}" lauf '
                f'> "$HOME/{REMOTE_ORDNER}/.lauf.log" 2>&1 < /dev/null &', check=False, timeout=20)
    except LagebildFehler:
        raise
    except Exception as exc:  # noqa: BLE001
        raise LagebildFehler(f"„{cfg['verbindung']}“ ist nicht erreichbar: {exc}") from exc
    gestartet = time.strftime("%Y-%m-%dT%H:%M:%S")
    _zustand_setzen(laeuft=True, gestartet=gestartet)
    return {"gestartet": gestartet, "projekte": len(a["projekte"]), "nur": nur or []}


async def stand() -> dict[str, Any]:
    """Alles, was der Dialog zeigt — aus den Dateien der Maschine."""
    from app import remote_files

    cfg = lade()
    async with remote_files._nutze(cfg["verbindung"]) as v:
        status = await _lies(v.sftp, f"{REMOTE_ORDNER}/.status.json", {})
        st = await _lies(v.sftp, f"{REMOTE_ORDNER}/.stand.json", {})
        vorschlaege = await _lies(v.sftp, f"{REMOTE_ORDNER}/.vorschlaege.json", [])
        unterwegs_roh = await _lies(v.sftp, f"{REMOTE_ORDNER}/unterwegs.jsonl", "", roh=True)
    return aufbereiten(cfg, status or {}, st or {}, vorschlaege or [], unterwegs_roh or "")


def aufbereiten(cfg: dict[str, Any], status: dict[str, Any], st: dict[str, Any],
                vorschlaege: list[Any], unterwegs_roh: str) -> dict[str, Any]:
    from app import projekte as projekte_mod

    erledigt = set(cfg["erledigt_unterwegs"])
    unterwegs = []
    for zeile in unterwegs_roh.splitlines():
        try:
            e = json.loads(zeile)
        except ValueError:
            continue
        if isinstance(e, dict) and e.get("id") and e["id"] not in erledigt:
            unterwegs.append({k: e.get(k) for k in ("id", "zeit", "konto", "text", "projekt")})
    best = {schluessel_von(d["von"], d["braucht_von"], d["was"]) for d in cfg["abhaengigkeiten"]}
    offen_vorschlaege = []
    for v in vorschlaege:
        if not isinstance(v, dict) or not all(isinstance(v.get(k), str) for k in ("von", "braucht_von", "was")):
            continue
        k = schluessel_von(v["von"], v["braucht_von"], v["was"])
        if k in best or k in cfg["gestrichen"]:
            continue
        offen_vorschlaege.append({x: v.get(x) for x in ("von", "braucht_von", "was", "quelle")})
    sp = st.get("projekte") or {}
    eigen = cfg.get("projekte") or {}
    projekte = []
    for p in projekte_mod.lade(cfg["verbindung"]):
        s = sp.get(p["name"]) or {}
        projekte.append({"name": p["name"], "kurz": s.get("kurz") or "",
                         "zeit": ((s.get("roh") or {}).get("zeit") or ""),
                         "fehler": s.get("fehler") or "",
                         "unterwegs": (eigen.get(p["name"]) or {}).get("unterwegs") or "",
                         "sperre": (eigen.get(p["name"]) or {}).get("sperre") or []})
    sv = st.get("vorhaben") or {}
    vorhaben = []
    for v in cfg["vorhaben"]:
        s = sv.get(_slug(v["name"])) or {}
        vorhaben.append({**v, "kurz": s.get("kurz") or "", "zeit": s.get("zeit") or "",
                         "fehler": s.get("fehler") or "", "datei": f"vorhaben/{_slug(v['name'])}"})
    docs = {k: {"link": d.get("link") or (f"https://claude.ai/artifact/{d['id']}" if d.get("id") else ""),
                "geschrieben": d.get("geschrieben") or ""}
            for k, d in (st.get("docs") or {}).items() if isinstance(d, dict)}
    return {"lauf": {"laeuft": _laeuft(status), "start": status.get("start") or "",
                     "ende": status.get("ende") or "", "schritt": status.get("schritt") or "",
                     "erneuert": status.get("erneuert") or [], "fehler": status.get("fehler") or [],
                     "kosten": status.get("kosten") or 0},
            "projekte": projekte, "vorhaben": vorhaben, "vorschlaege": offen_vorschlaege,
            "unterwegs": unterwegs, "docs": docs}


def _slug(text: str) -> str:
    """Gleiche Regel wie slug() in scripts/lagebild.py."""
    s = re.sub(r"[^a-z0-9]+", "-", text.lower().replace("ä", "ae").replace("ö", "oe")
               .replace("ü", "ue").replace("ß", "ss")).strip("-")
    return s[:48] or "vorhaben"


_SEITE_RE = re.compile(r"^(uebersicht|eingang|[a-zA-Z0-9_-]{1,32}|vorhaben/[a-z0-9-]{1,48})$")


async def seite(name: str) -> str:
    from app import remote_files

    if not _SEITE_RE.match(name or ""):
        raise LagebildFehler("ungültiger Seitenname")
    cfg = lade()
    async with remote_files._nutze(cfg["verbindung"]) as v:
        text = await _lies(v.sftp, f"{REMOTE_ORDNER}/{name}.md", None, roh=True)
    if text is None:
        raise LagebildFehler("Diese Seite gibt es noch nicht.")
    return text


# --- Planer -------------------------------------------------------------------

def faellig(cfg: dict[str, Any], zustand: dict[str, Any], jetzt: time.struct_time) -> bool:
    if not cfg["an"] or not cfg["verbindung"]:
        return False
    heute = time.strftime("%Y-%m-%d", jetzt)
    return (time.strftime("%H:%M", jetzt) >= cfg["uhrzeit"]
            and zustand.get("planer_tag") != heute)


def nachricht_text(neu: list[dict[str, Any]]) -> str:
    zeilen = [f"📋 Lagebild: {len(neu)} neue Idee(n) von unterwegs"]
    for e in neu:
        zeilen.append(f"- {e.get('projekt') or 'ohne Projekt'}: {e.get('text')}")
    zeilen.append("Sie stehen auf der jeweiligen Projektseite unter „Neu von unterwegs“ "
                  "(ohne Projekt: ~/lagebild/eingang.md).")
    return "\n".join(zeilen)


async def runde(mailboxes, jetzt: time.struct_time | None = None) -> str:
    """Eine Planer-Runde: fälligen Lauf starten bzw. einen beendeten auswerten."""
    from app import ereignisse
    from app.mailbox import ORCHESTRATOR, Mailbox

    jetzt = jetzt or time.localtime()
    cfg = lade()
    z = _zustand()
    if z.get("laeuft"):
        st = await stand()
        if st["lauf"]["laeuft"]:
            return "laeuft"
        _zustand_setzen(laeuft=False)
        gemeldet = set(z.get("gemeldet") or [])
        neu = [e for e in st["unterwegs"] if e["id"] not in gemeldet]
        gemerkt = [e["id"] for e in neu]
        neu = _wissen_von_unterwegs(neu, cfg["verbindung"])
        if gemerkt and not neu:
            _zustand_setzen(gemeldet=(list(gemeldet) + gemerkt)[-2000:])
        if neu:
            Mailbox(mailboxes, ORCHESTRATOR).post({
                "kind": "message", "sender": "lagebild", "text": nachricht_text(neu)})
            _zustand_setzen(gemeldet=(list(gemeldet) + gemerkt)[-2000:])
        if st["lauf"]["fehler"]:
            kurz = "; ".join(f"{f.get('wo')}: {f.get('text')}" for f in st["lauf"]["fehler"][:3])
            ereignisse.schreibe(mailboxes, cfg["verbindung"], "lagebild",
                                f"Lagebild: {len(st['lauf']['fehler'])} Fehler — {kurz}",
                                schwere="warnung")
        return f"ausgewertet:{len(neu)}"
    if faellig(cfg, z, jetzt):
        _zustand_setzen(planer_tag=time.strftime("%Y-%m-%d", jetzt))
        await starte()
        return "gestartet"
    return "nichts"
