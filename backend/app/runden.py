"""Meldungen in Runden (27.12.2026, Stufe B).

Statt jeder einzelnen Push-Meldung sammelt der Server, was warten kann, und
schickt alle `runde_min` Minuten EINE Meldung („🔔 3 warten auf dich, 2
fertig …“), die die Sammelstelle öffnet. Sofort (wie bisher) kommt:
  - Freigaben (der Lauf steht, bis jemand Ja/Nein sagt),
  - Rückfragen mit `dringend` (ask-Tool),
  - fällige Erinnerungen (gehen gar nicht hier durch, main.py),
  - „wartet“ aus dem Projekt-Status,
  - Ereignisse der Schwere „fehler“ (Fehlserie, Watcher-Abriss: Automatik steht).
Nachtruhe (Standard 22–7 Uhr): keine Runden; was sich sammelt, kommt danach
als eine Meldung. `runde_min = 0` schaltet das Bündeln ab (alles sofort).

Gesammeltes liegt in `DATA_CONFIG_DIR/runde.json` (übersteht Neustarts);
nach dem Versand wandert es in `verlauf` (die Liste „Neu seit …“ der
Sammelstelle), bis es abgehakt wird. Nur der API-Prozess schreibt.
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from datetime import datetime
from typing import Any

from app import config

STANDARD = {"runde_min": 30, "ruhe_von": "22:00", "ruhe_bis": "07:00"}
TAKTE = (0, 15, 30, 45, 60)
SOFORT_ARTEN = {"freigabe", "wartet", "erinnerung", "bericht"}
MAX_VERLAUF = 100
SAMMELFENSTER = 300  # s: nach Stille wartet die erste Runde nur so lange


def einstellung(settings: dict[str, Any] | None) -> dict[str, Any]:
    roh = (settings or {}).get("meldungen")
    aus = dict(STANDARD)
    if isinstance(roh, dict):
        if roh.get("runde_min") in TAKTE or isinstance(roh.get("runde_min"), int) and 0 <= roh["runde_min"] <= 240:
            aus["runde_min"] = int(roh["runde_min"])
        for k in ("ruhe_von", "ruhe_bis"):
            v = roh.get(k)
            if v == "" or (isinstance(v, str) and _minuten(v) is not None):
                aus[k] = v
    return aus


def _minuten(hhmm: str) -> int | None:
    try:
        h, m = str(hhmm).split(":")
        h, m = int(h), int(m)
    except ValueError:
        return None
    return h * 60 + m if 0 <= h < 24 and 0 <= m < 60 else None


def in_ruhe(einst: dict[str, Any], jetzt: datetime) -> bool:
    von, bis = _minuten(einst.get("ruhe_von") or ""), _minuten(einst.get("ruhe_bis") or "")
    if von is None or bis is None or von == bis:
        return False
    t = jetzt.hour * 60 + jetzt.minute
    return von <= t < bis if von < bis else (t >= von or t < bis)


def ist_sofort(m: dict[str, Any]) -> bool:
    if m.get("art") in SOFORT_ARTEN or m.get("dringend"):
        return True
    return m.get("art") == "ereignis" and str(m.get("titel", "")).startswith("⛔")


# --- Speicher -----------------------------------------------------------------

def _datei():
    return config.DATA_CONFIG_DIR / "runde.json"


def lade() -> dict[str, Any]:
    try:
        d = json.loads(_datei().read_text(encoding="utf-8"))
        if isinstance(d, dict):
            d.setdefault("gesammelt", [])
            d.setdefault("verlauf", [])
            d.setdefault("letzte", 0)
            return d
    except (OSError, ValueError):
        pass
    return {"gesammelt": [], "verlauf": [], "letzte": 0}


def speichere(d: dict[str, Any]) -> None:
    p = _datei()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(".runde.json.teil")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, p)


def _kurz(m: dict[str, Any], jetzt: float) -> dict[str, Any]:
    return {
        "id": str(m.get("tag") or f"m{int(jetzt * 1000)}"),
        "titel": str(m.get("titel") or "")[:120], "text": str(m.get("text") or "")[:300],
        "art": m.get("art") or "", "url": m.get("url") or "/", "zeit": jetzt,
        **({"projekt": m["projekt"]} if m.get("projekt") else {}),
        **({"verbindung": m["verbindung"]} if m.get("verbindung") else {}),
    }


def sammle(d: dict[str, Any], m: dict[str, Any], jetzt: float) -> None:
    e = _kurz(m, jetzt)
    # gleiche id (z. B. dieselbe Rückfrage zweimal gesehen) ersetzt
    d["gesammelt"] = [x for x in d["gesammelt"] if x["id"] != e["id"]] + [e]


def faellig(d: dict[str, Any], einst: dict[str, Any], jetzt: float, jetzt_dt: datetime) -> bool:
    if not d["gesammelt"] or not einst["runde_min"]:
        return False
    if in_ruhe(einst, jetzt_dt):
        return False
    return jetzt - float(d.get("letzte") or 0) >= einst["runde_min"] * 60


def runden_meldung(eintraege: list[dict[str, Any]]) -> dict[str, Any]:
    fragen = [e for e in eintraege if e["art"] in ("frage", "nachricht")]
    fertig = [e for e in eintraege if e["art"] in ("antwort", "fertig")]
    sonst = [e for e in eintraege if e not in fragen and e not in fertig]
    teile = []
    if fragen:
        teile.append(f"{len(fragen)} {'wartet' if len(fragen) == 1 else 'warten'} auf dich")
    if fertig:
        teile.append(f"{len(fertig)} fertig")
    if sonst:
        teile.append(f"{len(sonst)} {'Hinweis' if len(sonst) == 1 else 'Hinweise'}")
    namen = []
    for e in fragen + fertig + sonst:
        n = e.get("projekt") or e["titel"].split(":")[-1].replace("Rückfrage von", "").replace(
            "Nachricht von", "").strip()
        if n and n not in namen:
            namen.append(n)
    return {
        "titel": "🔔 " + ", ".join(teile),
        "text": ", ".join(namen)[:180] or "Sammelstelle öffnen",
        "tag": "runde", "url": "/?zeige=sammelstelle",
        "extra": {"art": "runde"},
    }


def versende_runde(d: dict[str, Any], jetzt: float) -> dict[str, Any]:
    """Runde abschließen: Meldung bauen, Gesammeltes in den Verlauf."""
    m = runden_meldung(d["gesammelt"])
    d["verlauf"] = (d["verlauf"] + d["gesammelt"])[-MAX_VERLAUF:]
    d["gesammelt"] = []
    d["letzte"] = jetzt
    return m


def abhaken(d: dict[str, Any], ids: list[str] | None) -> None:
    """ids=None hakt alles ab (Verlauf UND noch nicht Versendetes)."""
    if ids is None:
        d["verlauf"], d["gesammelt"] = [], []
        return
    weg = set(ids)
    d["verlauf"] = [x for x in d["verlauf"] if x["id"] not in weg]
    d["gesammelt"] = [x for x in d["gesammelt"] if x["id"] not in weg]


# --- Eingang aller Push-Meldungen --------------------------------------------

async def _sende(m: dict[str, Any]) -> None:
    from app import push
    extra = dict(m.get("extra") or {})
    for k in ("art", "agent", "qid", "fid", "optionen", "offen"):
        if k in m and k not in extra:
            extra[k] = m[k]
    await push.sende_an_alle(m["titel"], m.get("text") or m["titel"], tag=str(m.get("tag") or ""),
                             url=m.get("url", "/"), extra=extra or None)


async def melde(m: dict[str, Any], jetzt: float | None = None) -> bool:
    """Sofort senden oder für die Runde sammeln. True = sofort gesendet."""
    einst = einstellung(config.load_settings())
    if not einst["runde_min"] or ist_sofort(m):
        await _sende(m)
        return True
    jetzt = time.time() if jetzt is None else jetzt
    d = lade()
    if not d["gesammelt"] and jetzt - float(d.get("letzte") or 0) >= einst["runde_min"] * 60 - SAMMELFENSTER:
        # Nach langer Stille kommt die erste Meldung nicht erst nach einer
        # vollen Runde, sondern nach dem kurzen Sammelfenster (was in diesen
        # 5 min noch dazukommt, reist mit).
        d["letzte"] = jetzt - einst["runde_min"] * 60 + SAMMELFENSTER
    sammle(d, m, jetzt)
    speichere(d)
    return False


async def pruefe(jetzt: float | None = None) -> dict[str, Any] | None:
    einst = einstellung(config.load_settings())
    jetzt = time.time() if jetzt is None else jetzt
    d = lade()
    if not einst["runde_min"] and d["gesammelt"]:
        # Bündeln wurde abgeschaltet: Liegengebliebenes jetzt schicken
        m = versende_runde(d, jetzt)
    elif faellig(d, einst, jetzt, datetime.fromtimestamp(jetzt).astimezone()):
        m = versende_runde(d, jetzt)
    else:
        return None
    speichere(d)
    await _sende(m)
    return m


async def schleife() -> None:
    while True:
        await asyncio.sleep(60)
        try:
            m = await pruefe()
            if m:
                print(f"[runde] {m['titel']} — {m['text']}", flush=True)
        except Exception as exc:  # noqa: BLE001 — die Schleife darf nie sterben
            print(f"[runde] Fehler: {exc}", flush=True)
