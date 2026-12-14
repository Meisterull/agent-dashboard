"""Verbrauch der interaktiven Sitzungen: OpenTelemetry-Empfänger (Issue #74).

Verbrauchszähler, Kostengrenzen und Tagesbericht rechneten nur mit dem
`verbrauch` der Automatik-Läufe. Im Echtbetrieb ist die Automatik überall
aus — für die tatsächliche Arbeit (über 200 Tasks in 30 Tagen, alle im
Handbetrieb) hatte das Dashboard keine einzige Zahl.

Claude Code meldet seine Nutzung als OTel-Metriken. Mit 2.1.337 nachgemessen
(echte Meldung an einen lokalen Mitschnitt):

    POST <endpoint>            Content-Type application/json (OTLP/HTTP-JSON)
    claude_code.token.usage    [tokens]  type = input | output | cacheRead | cacheCreation
    claude_code.cost.usage     [USD]
    claude_code.active_time.total [s], claude_code.session.count
    alle als Summe mit aggregationTemporality 1 = DELTA: jeder Wert ist der
    ZUWACHS seit der letzten Meldung — einfach aufaddieren.
    Attribute je Datenpunkt: session.id, model, effort, query_source (main …)
    — und Persönliches: user.email, user.id, organization.id, account-IDs.

Das Persönliche wird hier NIE gelesen oder gespeichert: ausgewertet werden
ausschließlich die Attribute aus `_ERLAUBT`.

Empfang je Agent auf SEINEM gebundenen MCP-Kanal (Route /mcp/otel/v1/metrics
in mcp_server.py) — die Identität kommt aus der Bindung, über den Kanal von
Agent A lässt sich nichts für Agent B einspeisen. SSH-Maschinen erreichen ihn
über den bestehenden Tunnel (127.0.0.1:<mcp_port>), Token-Maschinen über
/mcp/<agent>/otel/v1/metrics mit ihrem Bearer-Token.

Gespeichert werden Tageswerte je Modell in `<mailbox>/verbrauch_sitzungen.json`
(35 Tage). Im Handbetrieb wird nur GEMELDET, nie gestoppt.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from app import config, ereignisse, konten, kosten, profil
from app.mailbox import Mailbox, atomic_write_json
from app.rollen import MODEL_RE, effort_ok

DATEI = "verbrauch_sitzungen.json"
TAGE_BEHALTEN = 35
TAGE_ANZEIGE = 7
MAX_SITZUNGEN_JE_TAG = 300
MAX_REIHEN = 800           # gemerkte Zeitstempel je Messreihe (gegen Doppel-Meldungen)
MAX_BYTES = 4 * 1024 * 1024
ROUTE = "/mcp/otel/v1/metrics"

# Die EINZIGEN Attribute, die ausgewertet werden.
_ERLAUBT = ("session.id", "model", "effort", "type", "query_source",
            # F14: vom Dashboard selbst gesetzt (OTEL_RESOURCE_ATTRIBUTES beim
            # Start), steht in den Resource-Attributen der Meldung
            "dashboard.konto")
_TOKEN_ART = {"input": "input", "output": "output",
              "cacheRead": "cache_read", "cacheCreation": "cache_creation"}


def _attribute(punkt: dict[str, Any]) -> dict[str, str]:
    aus = {}
    for a in (punkt.get("attributes") if isinstance(punkt.get("attributes"), list) else []):
        if isinstance(a, dict) and a.get("key") in _ERLAUBT and isinstance(a.get("value"), dict):
            wert = next(iter(a["value"].values()), None)
            if isinstance(wert, (str, int, float)) and not isinstance(wert, bool):
                aus[a["key"]] = str(wert)[:80]
    return aus


def _zahl(punkt: dict[str, Any]) -> float:
    for feld in ("asDouble", "asInt"):
        try:
            if punkt.get(feld) is not None:
                z = float(punkt[feld])
                return z if z == z and 0 <= z < 1e15 else 0.0
        except (TypeError, ValueError):
            continue
    return 0.0


def punkte(daten: Any):
    """Die Datenpunkte der beiden Verbrauchs-Metriken (plus aktive Zeit) aus
    einer OTLP/JSON-Meldung: (metrik, wert, attribute, zeit_ns)."""
    def liste(wert: Any) -> list:
        # eine fremde Meldung darf hier nichts umwerfen: nur echte Listen von
        # Objekten werden durchlaufen
        return [x for x in wert if isinstance(x, dict)] if isinstance(wert, list) else []

    if not isinstance(daten, dict):
        return
    for rm in liste(daten.get("resourceMetrics")):
        # Resource-Attribute gelten für alle Punkte darunter — auch hier nur
        # die erlaubten (das Konto des Dashboards, F14)
        ressource = _attribute(rm.get("resource") if isinstance(rm.get("resource"), dict) else {})
        for sm in liste(rm.get("scopeMetrics")):
            for m in liste(sm.get("metrics")):
                name = m.get("name")
                if name not in ("claude_code.token.usage", "claude_code.cost.usage",
                                "claude_code.active_time.total"):
                    continue
                summe = m.get("sum") if isinstance(m.get("sum"), dict) else {}
                # 2 = kumulativ: das wäre der Gesamtstand, kein Zuwachs — nicht
                # aufaddieren (Claude Code meldet DELTA; alles andere überspringen)
                if summe.get("aggregationTemporality") not in (1, "AGGREGATION_TEMPORALITY_DELTA"):
                    continue
                for p in liste(summe.get("dataPoints")):
                    try:
                        zeit = int(p.get("timeUnixNano") or 0)
                    except (TypeError, ValueError):
                        zeit = 0
                    yield name, _zahl(p), {**ressource, **_attribute(p)}, zeit


def _leer_modell() -> dict[str, Any]:
    return {"input": 0, "output": 0, "cache_read": 0, "cache_creation": 0, "kosten": 0.0}


def _lade(box: Mailbox) -> dict[str, Any]:
    try:
        daten = json.loads((box.base / DATEI).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        daten = {}
    if not isinstance(daten, dict):
        daten = {}
    for feld in ("tage", "reihen"):
        if not isinstance(daten.get(feld), dict):
            daten[feld] = {}
    return daten


def angenommen(agent: str) -> bool:
    """Abschaltbar je Agent: nur ein ausdrückliches „aus" verwirft Meldungen."""
    eintrag = next((a for a in config.load_agents_full() if a.get("name") == agent), None) or {}
    wert = eintrag.get("verbrauchsmeldung")
    if wert is None:
        wert = (eintrag.get("connection") or {}).get("verbrauchsmeldung")
    return wert is not False


def nimm_an(root: str | os.PathLike, agent: str, daten: Any,
            jetzt: datetime | None = None) -> dict[str, Any]:
    """Eine Meldung von Agent `agent` verbuchen. → {"punkte", "verbucht"}.
    Der Agentenname kommt vom Aufrufer (gebundener Kanal), nie aus der Meldung."""
    if not angenommen(agent):
        return {"punkte": 0, "verbucht": 0, "aus": True}
    jetzt = jetzt or datetime.now().astimezone()
    alle = list(punkte(daten))
    if not alle:
        return {"punkte": 0, "verbucht": 0}
    box = Mailbox(root, agent)
    verbucht = 0
    letztes: dict[str, str] = {}
    with box._lock():
        stand = _lade(box)
        reihen = stand["reihen"]
        for metrik, wert, attr, zeit_ns in alle:
            # Doppel-Meldung (der Exporter wiederholt nach einem Netzfehler):
            # derselbe Zeitstempel derselben Messreihe wird nur einmal gezählt.
            schluessel = hashlib.sha1(
                f"{metrik}|{attr.get('session.id')}|{attr.get('model')}|{attr.get('effort')}|"
                f"{attr.get('type')}|{attr.get('query_source')}".encode()).hexdigest()[:16]
            if zeit_ns and int(reihen.get(schluessel) or 0) >= zeit_ns:
                continue
            if zeit_ns:
                reihen[schluessel] = zeit_ns
            wann = (datetime.fromtimestamp(zeit_ns / 1e9).astimezone() if zeit_ns else jetzt)
            tag = stand["tage"].setdefault(wann.date().isoformat(), {})
            verbucht += 1
            if metrik == "claude_code.active_time.total":
                tag["aktiv_s"] = round(float(tag.get("aktiv_s") or 0) + wert, 1)
                continue
            modell = attr.get("model") or "unbekannt"
            if not MODEL_RE.fullmatch(modell):
                modell = "unbekannt"
            m = tag.setdefault("modelle", {}).setdefault(modell, _leer_modell())
            if metrik == "claude_code.cost.usage":
                m["kosten"] = round(float(m.get("kosten") or 0) + wert, 6)
                stufe = effort_ok(attr.get("effort"))
                if stufe:
                    stufen = tag.setdefault("stufen", {})
                    stufen[stufe] = round(float(stufen.get(stufe) or 0) + wert, 6)
                # Claude-Konto (F14): ohne Markierung = Konto 1 (~/.claude)
                konto = konten.id_ok(attr.get("dashboard.konto")) or konten.STANDARD_ID
                je_konto = tag.setdefault("konten", {})
                je_konto[konto] = round(float(je_konto.get(konto) or 0) + wert, 6)
                quelle = (attr.get("query_source") or "main")[:40]
                quellen = tag.setdefault("quellen", {})
                quellen[quelle] = round(float(quellen.get(quelle) or 0) + wert, 6)
            else:
                art = _TOKEN_ART.get(attr.get("type") or "")
                if art:
                    m[art] = int(m.get(art) or 0) + int(wert)
            sid = attr.get("session.id")
            if sid:
                sitzungen = tag.setdefault("sitzungen", [])
                if sid not in sitzungen and len(sitzungen) < MAX_SITZUNGEN_JE_TAG:
                    sitzungen.append(sid)
            if attr.get("model") and MODEL_RE.fullmatch(attr["model"]):
                letztes = {"modell": attr["model"], "effort": attr.get("effort") or ""}
        # nur die letzten Tage und Messreihen behalten
        grenze = (jetzt - timedelta(days=TAGE_BEHALTEN)).date().isoformat()
        stand["tage"] = {t: v for t, v in stand["tage"].items() if t >= grenze}
        if len(reihen) > MAX_REIHEN:
            stand["reihen"] = dict(sorted(reihen.items(), key=lambda kv: kv[1])[-MAX_REIHEN // 2:])
        stand["zuletzt"] = jetzt.isoformat(timespec="seconds")
        if verbucht:
            atomic_write_json(box.base / DATEI, stand)
        heute = _tagessumme(stand["tage"].get(jetzt.date().isoformat()))
        gemeldet_am = stand.get("grenze_gemeldet")
    if not verbucht:
        return {"punkte": len(alle), "verbucht": 0}
    # Was läuft (Issue #75): die Meldung kennt Modell UND Stufe der Sitzung
    if letztes:
        try:
            profil.melde_sitzung(root, agent, letztes["modell"], letztes["effort"] or None,
                                 quelle="telemetrie", jetzt=jetzt)
        except (ValueError, OSError):
            pass
    _kostenhinweis(root, agent, heute["kosten"], gemeldet_am, jetzt)
    return {"punkte": len(alle), "verbucht": verbucht}


def _kostenhinweis(root, agent: str, heute: float, gemeldet_am: Any, jetzt: datetime) -> None:
    """Tagesgrenze des Agenten im Handbetrieb: NUR melden (einmal je Tag),
    nie stoppen — eine Sitzung, an der ein Mensch sitzt, bricht niemand ab."""
    eintrag = next((a for a in config.load_agents_full() if a.get("name") == agent), None) or {}
    grenze = kosten.zahl(eintrag.get("max_kosten_tag")
                         if eintrag.get("max_kosten_tag") is not None
                         else (eintrag.get("connection") or {}).get("max_kosten_tag"))
    tag = jetzt.date().isoformat()
    if not grenze or heute < grenze or gemeldet_am == tag:
        return
    box = Mailbox(root, agent)
    with box._lock():
        stand = _lade(box)
        if stand.get("grenze_gemeldet") == tag:
            return
        stand["grenze_gemeldet"] = tag
        atomic_write_json(box.base / DATEI, stand)
    ereignisse.schreibe(
        root, agent, "kosten",
        f"Sitzungen von Hand: heute {heute:.2f} $ (Tagesgrenze {grenze:.2f} $) — "
        f"nur zur Kenntnis, es wird nichts angehalten",
        schwere="warnung", heute=round(heute, 2), grenze=grenze, handbetrieb=True)


def _tagessumme(tag: dict[str, Any] | None) -> dict[str, Any]:
    tokens, summe = 0, 0.0
    for m in ((tag or {}).get("modelle") or {}).values():
        tokens += sum(int(m.get(f) or 0) for f in ("input", "output", "cache_read", "cache_creation"))
        summe += float(m.get("kosten") or 0)
    return {"tokens": tokens, "kosten": round(summe, 4),
            "sitzungen": len((tag or {}).get("sitzungen") or []),
            "aktiv_s": float((tag or {}).get("aktiv_s") or 0)}


def uebersicht(root: str | os.PathLike, agent: str,
               jetzt: datetime | None = None) -> dict[str, Any] | None:
    """Heute und die letzten 7 Tage, je Modell und je Reasoning-Stufe —
    fürs Agenten-Panel. None, wenn der Agent noch nie etwas gemeldet hat."""
    pfad = Path(root) / agent / DATEI
    try:
        stand = json.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    tage_roh = stand.get("tage") if isinstance(stand, dict) else None
    if not isinstance(tage_roh, dict):
        return None
    jetzt = jetzt or datetime.now().astimezone()
    tage, modelle, stufen, quellen, je_konto = [], {}, {}, {}, {}
    for zurueck in range(TAGE_ANZEIGE):
        datum = (jetzt - timedelta(days=zurueck)).date().isoformat()
        roh = tage_roh.get(datum) or {}
        tage.append({"datum": datum, **_tagessumme(roh)})
        for name, m in (roh.get("modelle") or {}).items():
            ziel = modelle.setdefault(name, {"tokens": 0, "kosten": 0.0})
            ziel["tokens"] += sum(int(m.get(f) or 0) for f in ("input", "output", "cache_read", "cache_creation"))
            ziel["kosten"] = round(ziel["kosten"] + float(m.get("kosten") or 0), 4)
        for ziel, feld in ((stufen, "stufen"), (quellen, "quellen"), (je_konto, "konten")):
            for name, k in (roh.get(feld) or {}).items():
                ziel[name] = round(ziel.get(name, 0.0) + float(k or 0), 4)
    return {"heute": tage[0], "tage": tage,
            "modelle": [{"modell": n, **v} for n, v in sorted(modelle.items(), key=lambda kv: -kv[1]["kosten"])],
            "stufen": [{"effort": n, "kosten": k} for n, k in sorted(stufen.items(), key=lambda kv: -kv[1])],
            "quellen": [{"quelle": n, "kosten": k} for n, k in sorted(quellen.items(), key=lambda kv: -kv[1])],
            "konten": [{"konto": n, "kosten": k} for n, k in sorted(je_konto.items())],
            "zuletzt": stand.get("zuletzt")}


def heute_kurz(root: str | os.PathLike, agent: str, tag: Any = None) -> dict[str, Any]:
    """Tokens und Kosten der Sitzungen eines Tages — für den Tagesbericht."""
    try:
        stand = json.loads((Path(root) / agent / DATEI).read_text(encoding="utf-8"))
        roh = (stand.get("tage") or {}).get(
            (tag or datetime.now().astimezone().date()).isoformat())
    except (OSError, json.JSONDecodeError, UnicodeDecodeError, AttributeError):
        roh = None
    return _tagessumme(roh)


# --- Einrichtung auf der Maschine -------------------------------------------

def env_werte(endpunkt: str, an: bool = True, kopf: str | None = None) -> dict[tuple[str, ...], Any]:
    """Die Einträge für den `env`-Block von ~/.claude/settings.json. Nur die
    Metriken werden eingeschaltet (eigene Endpunkt-Variable) — Logs und
    Traces bleiben, wie sie sind. `an=False` schaltet die Meldung wieder ab."""
    if not an:
        return {("env", "CLAUDE_CODE_ENABLE_TELEMETRY"): "0"}
    werte: dict[tuple[str, ...], Any] = {
        ("env", "CLAUDE_CODE_ENABLE_TELEMETRY"): "1",
        ("env", "OTEL_METRICS_EXPORTER"): "otlp",
        ("env", "OTEL_EXPORTER_OTLP_METRICS_PROTOCOL"): "http/json",
        ("env", "OTEL_EXPORTER_OTLP_METRICS_ENDPOINT"): endpunkt,
    }
    if kopf:
        werte[("env", "OTEL_EXPORTER_OTLP_METRICS_HEADERS")] = kopf
    return werte
