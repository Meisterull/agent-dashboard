#!/usr/bin/env python3
"""Wissensspeicher: Startvorschläge aus den Claude-Gedächtnissen (27.12.2026).

Einmaliger Lauf auf der Leitstand-Maschine (nur Standardlib). Liest je
Gedächtnis-Ordner (~/<konto>/projects/<slug>/memory/*.md) die Dateien und
lässt ein kleines Modell OHNE Werkzeuge vorschlagen, was davon über das
Projekt hinaus gilt. Nichts wird übernommen — der Mensch wählt im Dashboard.

    python3 ~/.agent-dashboard/wissen_vorschlaege.py lauf

Auftrag: ~/.agent-dashboard/wissen/.auftrag.json
  {"modell", "konten": {id: {"name", "ordner"}}, "projekte": [{"schluessel",
   "pfad", "bereich"}], "konto_fuer": {"privat": id, "firma": id},
   "firma_konten": [id, ...]}
Ergebnis: .status.json (Fortschritt) und .vorschlaege.json im selben Ordner.

Regeln:
  * Bereich eines Ordners: das Projekt, dessen Pfad zum Ordnernamen passt;
    sonst „firma“, wenn der Ordner im Firmenkonto liegt, sonst „privat“.
  * Jeder Ordner läuft über das Konto SEINES Bereichs (Firmen-Gedächtnis nie
    über das Privatkonto und umgekehrt).
  * Konto 1 (~/.claude) bekommt KEIN CLAUDE_CONFIG_DIR (s. lagebild.py).
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

WURZEL = Path(os.environ.get("WISSEN_VORSCHLAG_WURZEL") or Path.home() / ".agent-dashboard" / "wissen")
FRIST = int(os.environ.get("WISSEN_CLAUDE_FRIST", "300"))
JE_DATEI = 4000
JE_ORDNER = 14000
MAX_JE_ORDNER = 8

SYSTEM = """Du liest das Gedächtnis (Notizen) von Claude-Code-Sitzungen EINES Projekts und schlägst
Einträge für einen gemeinsamen Wissensspeicher vor, den ALLE Projekte und Agenten lesen.
Hinein gehört nur, was über dieses Projekt hinaus nützt und dauerhaft gilt:
- Fakten: Maschinen, Dienste, Konten, Werkzeuge, Fallen und ihre Lösung, Vorlieben des Menschen.
- Entscheidungen mit Begründung, die auch andere Projekte betreffen.
NICHT hinein: Tagesstand, Aufgabenlisten, Details, die nur dieses Projekt angehen, Anleitungen
Schritt für Schritt, Geheimnisse (Passwörter, Tokens, Schlüssel, IPs, E-Mail-Adressen),
Spoiler (Täter, Auflösungen, Lösungen von Rätseln/Geschichten).
Erfinde nichts. Lieber wenige gute Einträge als viele; nichts Passendes → leere Liste.
Antworte NUR mit JSON:
{"vorschlaege": [{"titel": "<kurz, suchbar>", "text": "<1–4 Sätze>", "art": "fakt|entscheidung",
  "fuer_alle": true|false, "schlagworte": ["..."]}]}
fuer_alle = true, wenn es nicht vor allem dieses Projekt betrifft."""


def jetzt_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def lies_json(pfad: Path, vorgabe: Any) -> Any:
    try:
        return json.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return vorgabe


def schreibe_json(pfad: Path, daten: Any) -> None:
    tmp = pfad.with_name(pfad.name + ".tmp")
    tmp.write_text(json.dumps(daten, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, pfad)


def sitzungs_slug(pfad: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "-", pfad)


def finde_claude() -> str | None:
    for c in (os.environ.get("WISSEN_CLAUDE"), shutil.which("claude"),
              str(Path.home() / ".local/bin/claude"), str(Path.home() / ".npm-global/bin/claude"),
              str(Path.home() / "bin/claude"), "/usr/local/bin/claude"):
        if c and os.access(c, os.X_OK):
            return c
    return None


def frage(text: str, ordner: str | None, modell: str) -> dict[str, Any]:
    cl = finde_claude()
    if not cl:
        raise RuntimeError("claude nicht gefunden")
    env = os.environ.copy()
    env.pop("CLAUDE_CONFIG_DIR", None)
    if ordner and ordner != ".claude":
        env["CLAUDE_CONFIG_DIR"] = str(Path.home() / ordner)
    cmd = [cl, "--print", "--model", modell, "--output-format", "json", "--no-session-persistence",
           "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--system-prompt", SYSTEM]
    try:
        r = subprocess.run(cmd, input=text, capture_output=True, text=True, env=env,
                           cwd=str(WURZEL), timeout=FRIST)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Zeit überschritten") from exc
    try:
        d = json.loads(r.stdout)
    except ValueError as exc:
        raise RuntimeError((r.stderr or r.stdout or "keine Ausgabe").strip()[-300:]) from exc
    if d.get("is_error") and not d.get("result"):
        raise RuntimeError(str(d.get("subtype") or "Fehler"))
    return {"text": str(d.get("result") or ""), "kosten": float(d.get("total_cost_usd") or 0)}


def json_aus(text: str) -> dict[str, Any]:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise RuntimeError("keine JSON-Antwort")
    try:
        d = json.loads(m.group(0))
    except ValueError as exc:
        raise RuntimeError("JSON kaputt") from exc
    return d if isinstance(d, dict) else {}


def ordner_liste(auftrag: dict[str, Any]) -> list[dict[str, Any]]:
    """Alle Gedächtnis-Ordner mit Projekt, Bereich und Lauf-Konto."""
    nach_slug = {sitzungs_slug(p["pfad"]): p for p in auftrag.get("projekte") or []}
    aus = []
    for kid, info in (auftrag.get("konten") or {}).items():
        ordner = info.get("ordner") or ".claude"
        basis = Path.home() / ordner / "projects"
        try:
            kinder = sorted(basis.iterdir())
        except OSError:
            continue
        for d in kinder:
            mem = d / "memory"
            try:
                dateien = sorted(p for p in mem.iterdir() if p.is_file() and p.suffix == ".md"
                                 and p.name != "MEMORY.md" and not p.is_symlink())
            except OSError:
                continue
            if not dateien:
                continue
            pr = nach_slug.get(d.name)
            if pr:
                bereich = pr["bereich"]
            else:
                bereich = "firma" if kid in (auftrag.get("firma_konten") or []) else "privat"
            aus.append({"ordner": str(mem), "slug": d.name, "konto": kid, "bereich": bereich,
                        "projekt": pr["schluessel"] if pr else "", "dateien": dateien})
    return aus


def material(o: dict[str, Any]) -> str:
    teile, summe = [], 0
    for p in o["dateien"][:40]:
        try:
            t = p.read_text(encoding="utf-8", errors="replace")[:JE_DATEI]
        except OSError:
            continue
        if summe + len(t) > JE_ORDNER:
            break
        summe += len(t)
        teile.append(f"=== {p.name} ===\n{t}")
    wo = o["projekt"].split("/")[-1] if o["projekt"] else o["slug"]
    return f"Projekt: {wo}\n\n" + "\n\n".join(teile)


def lauf(auftrag: dict[str, Any]) -> dict[str, Any]:
    status = {"laeuft": True, "start": jetzt_iso(), "fertig": 0, "gesamt": 0, "fehler": [],
              "kosten": 0.0, "schritt": "sucht Gedächtnisse"}
    schreibe_json(WURZEL / ".status.json", status)
    vorschlaege: list[dict[str, Any]] = []
    try:
        liste = ordner_liste(auftrag)
        status["gesamt"] = len(liste)
        for o in liste:
            wo = o["projekt"].split("/")[-1] if o["projekt"] else o["slug"]
            status["schritt"] = f"liest {wo}"
            schreibe_json(WURZEL / ".status.json", status)
            konto = (auftrag.get("konto_fuer") or {}).get(o["bereich"])
            info = (auftrag.get("konten") or {}).get(konto) if konto else None
            if not info:
                status["fehler"].append({"wo": wo, "text": f"kein Konto für Bereich {o['bereich']}"})
                status["fertig"] += 1
                continue
            try:
                r = frage(material(o), info.get("ordner"), auftrag.get("modell") or "haiku")
                status["kosten"] += r["kosten"]
                d = json_aus(r["text"])
            except RuntimeError as exc:
                status["fehler"].append({"wo": wo, "text": str(exc)[:200]})
                status["fertig"] += 1
                continue
            for i, v in enumerate((d.get("vorschlaege") or [])[:MAX_JE_ORDNER]):
                if not isinstance(v, dict) or not v.get("titel") or not v.get("text"):
                    continue
                vorschlaege.append({
                    "id": f"{o['konto']}-{o['slug']}-{i}"[-120:],
                    "titel": str(v["titel"])[:120], "text": str(v["text"])[:2000],
                    "art": v.get("art") if v.get("art") in ("fakt", "entscheidung") else "fakt",
                    "projekt": "" if v.get("fuer_alle") else o["projekt"],
                    "herkunft": wo, "bereich": o["bereich"],
                    "schlagworte": [str(s)[:30] for s in (v.get("schlagworte") or [])][:8]})
            status["fertig"] += 1
            schreibe_json(WURZEL / ".vorschlaege.json", vorschlaege)
    except Exception as exc:  # noqa: BLE001 — der Status muss immer enden
        status["fehler"].append({"wo": "lauf", "text": f"{type(exc).__name__}: {exc}"})
    schreibe_json(WURZEL / ".vorschlaege.json", vorschlaege)
    status.update({"laeuft": False, "ende": jetzt_iso(), "schritt": "fertig",
                   "vorschlaege": len(vorschlaege)})
    schreibe_json(WURZEL / ".status.json", status)
    return status


def main(argv: list[str]) -> int:
    if not argv or argv[0] != "lauf":
        print("Aufruf: wissen_vorschlaege.py lauf", file=sys.stderr)
        return 2
    WURZEL.mkdir(parents=True, exist_ok=True)
    sperre = open(WURZEL / ".lock", "w")
    try:
        fcntl.flock(sperre, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("läuft schon", file=sys.stderr)
        return 3
    auftrag = lies_json(WURZEL / ".auftrag.json", None)
    if not isinstance(auftrag, dict):
        print("Auftrag fehlt", file=sys.stderr)
        return 1
    st = lauf(auftrag)
    print(json.dumps({"vorschlaege": st.get("vorschlaege"), "fehler": len(st["fehler"])}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
