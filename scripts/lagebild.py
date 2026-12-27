#!/usr/bin/env python3
"""Lagebild (20.12.2026, per /ausfragen abgenommen) — nur Standardlib.

Ein gemeinsames Gedächtnis über alle Projekte einer Maschine: je Projekt eine
kurze, vorlesbare Seite, darüber Vorhaben-Seiten (wer wartet auf wen, Engpass,
das Wichtigste), alles in ~/lagebild/ (eigenes lokales Git). Für unterwegs geht
das Freigeschaltete als Doc „Lagebild“ in ein claude.ai-Konto; was die
Claude-App dort hineinschreibt, holt der nächste Lauf ab („Von unterwegs“).

Das Dashboard legt den Auftrag nach ~/lagebild/.auftrag.json und startet

    python3 ~/.agent-dashboard/lagebild.py lauf

abgelöst (nohup setsid). Fortschritt und Ergebnis stehen in
~/lagebild/.status.json, das Dashboard liest sie per SFTP.

Bewusste Regeln:
  * Der Lauf je Projekt bekommt sein Material von DIESEM Skript (Git-Log,
    *.md im Projektordner, Gedächtnis der Claude-Sitzungen) und läuft OHNE
    Werkzeuge — was in `sperre` steht, sieht das Modell also nie (Spoiler-
    Schutz per Bauart, nicht per Bitte). Unterordner liest das Skript nicht.
  * Nur Projekte mit geändertem Fingerabdruck bekommen einen Lauf.
  * Scheitert ein Lauf, bleibt die alte Seite stehen (mit Fehlervermerk).
  * Abholen VOR Neuschreiben: was die App ins Doc geschrieben hat, wird erst
    gesichert (unterwegs.jsonl), dann wird das Doc ersetzt.
  * Konto 1 (~/.claude) bekommt KEIN CLAUDE_CONFIG_DIR — sonst sucht Claude
    Code seine .claude.json in ~/.claude/ (nachgemessen 20.12.2026).
  * claude.ai-Connectoren gibt es nur ohne --strict-mcp-config.
"""
from __future__ import annotations

import fcntl
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

VERSION = 1                      # Teil des Fingerabdrucks: neue Anleitung → neue Seiten
WURZEL = Path(os.environ.get("LAGEBILD_WURZEL") or Path.home() / "lagebild")
CLAUDE_FRIST = int(os.environ.get("LAGEBILD_CLAUDE_FRIST", "300"))
MD_JE_DATEI = 6000
MD_GESAMT = 40000
GEDAECHTNIS_JE_DATEI = 3000
GEDAECHTNIS_GESAMT = 15000
LOG_ZEILEN = 40
NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")

PROJEKT_ABSCHNITTE = ["Worum es geht", "Stand", "Offen", "Entscheidungen",
                      "Braucht von / liefert an", "Nächster Schritt"]
VORHABEN_ABSCHNITTE = ["Ziel", "Wer wartet auf wen", "Engpass",
                       "Das Wichtigste als Nächstes", "Stand der Projekte"]

_GEMEINSAM = """Die Seite wird dem Menschen unterwegs VORGELESEN (Sprachmodus der Claude-App).
Regeln:
- Ganze, kurze Sätze. Keine Dateipfade, Befehle, Commit-Hashes, Versionsnummern-Listen.
- Keine Geheimnisse: keine Passwörter, Tokens, Schlüssel, E-Mail-Adressen, IP-Adressen, Domains.
- SPOILER-VERBOT: Halte dich an die harten Regeln aus dem Material. Verrate nie Täter,
  Auflösungen, Lösungen, Hinweislisten oder ob eine Geschichte wahr oder erfunden ist.
- Erfinde nichts. Was das Material nicht hergibt, lässt du weg oder sagst „unbekannt“.
- Schreibe nie „(bestätigt)“: bestätigt ist nur, was unter „Bestätigte Abhängigkeiten“ steht,
  und das nennst du ohne Zusatz.
- Antworte NUR im unten verlangten Format, ohne Vorrede."""

PROJEKT_SYSTEM = _GEMEINSAM + """

Du schreibst die Lageseite EINES Projekts, höchstens 250 Wörter. Format genau so:
KURZ: <zwei Sätze: worum es geht und wo es gerade steht>
## Worum es geht
## Stand
## Offen
## Entscheidungen
## Braucht von / liefert an
## Nächster Schritt
```json
{"abhaengigkeiten": [{"von": "<projekt>", "braucht_von": "<projekt>", "was": "<kurz>"}]}
```
Im Abschnitt „Braucht von / liefert an“: bestätigte Abhängigkeiten als Tatsache nennen,
jede andere Vermutung mit „(vermutet)“ kennzeichnen; nur Projekte aus der Projektliste.
Im JSON nur NEUE Vermutungen (nicht bestätigte, nicht gestrichene); „von“ braucht etwas
von „braucht_von“. Keine Vermutung → leere Liste."""

VORHABEN_SYSTEM = _GEMEINSAM + """

Du schreibst die Seite eines VORHABENS, das aus mehreren Projekten besteht, höchstens
300 Wörter. Format genau so:
KURZ: <zwei Sätze: Ziel und das Wichtigste als Nächstes>
## Ziel
## Wer wartet auf wen
## Engpass
## Das Wichtigste als Nächstes
## Stand der Projekte
```json
{"abhaengigkeiten": [{"von": "<projekt>", "braucht_von": "<projekt>", "was": "<kurz>"}]}
```
„Das Wichtigste als Nächstes“ ist GENAU EIN Schritt. Unter „Stand der Projekte“ je
Mitglied ein Satz. Bestätigte Abhängigkeiten sind Tatsachen, alles andere „(vermutet)“.
Im JSON nur NEUE Vermutungen zwischen Mitgliedern; keine → leere Liste."""


# --- kleine Helfer ------------------------------------------------------------

def jetzt_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def lies_json(pfad: Path, vorgabe: Any) -> Any:
    try:
        return json.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return vorgabe


def schreibe_atomar(pfad: Path, text: str) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    tmp = pfad.with_name(f".{pfad.name}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, pfad)


def schreibe_json(pfad: Path, daten: Any) -> None:
    schreibe_atomar(pfad, json.dumps(daten, ensure_ascii=False, indent=1))


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower().replace("ä", "ae").replace("ö", "oe")
               .replace("ü", "ue").replace("ß", "ss")).strip("-")
    return s[:48] or "vorhaben"


def kuerze(text: str, grenze: int) -> str:
    if len(text) <= grenze:
        return text
    return text[:grenze] + "\n[… gekürzt]"


def dep_schluessel(von: str, braucht_von: str, was: str) -> str:
    return f"{von.strip().lower()}|{braucht_von.strip().lower()}|{' '.join(was.lower().split())}"


def gesperrt(rel: str, sperre: list[str]) -> bool:
    return any(fnmatch.fnmatch(rel, m) or fnmatch.fnmatch(Path(rel).name, m) for m in sperre)


def sitzungs_slug(pfad: str) -> str:
    """Ordnername, unter dem Claude Code das Gedächtnis eines Projekts ablegt."""
    return re.sub(r"[^A-Za-z0-9]", "-", pfad)


# --- Material + Fingerabdruck -------------------------------------------------

def _git(pfad: str, *args: str) -> str:
    try:
        r = subprocess.run(["git", "-C", pfad, *args], capture_output=True, text=True,
                           timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout if r.returncode == 0 else ""


def md_dateien(pfad: str, sperre: list[str]) -> list[Path]:
    """*.md direkt im Projektordner (keine Unterordner), wichtige zuerst."""
    wurzel = Path(pfad)
    try:
        alle = [p for p in wurzel.iterdir() if p.is_file() and p.suffix.lower() == ".md"
                and not p.is_symlink() and not gesperrt(p.name, sperre)]
    except OSError:
        return []
    vorne = ["CLAUDE.md", "TODO.md", "README.de.md", "README.md", "BAUPLAN.md",
             "PROJECT.md", "IDEE.md"]
    def rang(p: Path) -> tuple:
        try:
            m = p.stat().st_mtime
        except OSError:
            m = 0
        return (vorne.index(p.name) if p.name in vorne else len(vorne), -m)
    return sorted(alle, key=rang)


def gedaechtnis_dateien(pfad: str, konten_ordner: list[str]) -> list[Path]:
    aus: list[Path] = []
    s = sitzungs_slug(pfad)
    for ordner in konten_ordner:
        d = Path.home() / ordner / "projects" / s / "memory"
        try:
            aus += sorted(p for p in d.iterdir() if p.is_file() and p.suffix == ".md")
        except OSError:
            continue
    return aus


def fingerabdruck(projekt: dict[str, Any], auftrag: dict[str, Any]) -> str:
    pfad = projekt["pfad"]
    h = hashlib.sha256()
    h.update(f"v{VERSION}|{auftrag.get('modell')}|{json.dumps(projekt.get('sperre') or [])}".encode())
    h.update(_git(pfad, "rev-parse", "HEAD").encode())
    h.update(_git(pfad, "status", "--porcelain").encode())
    for p in md_dateien(pfad, projekt.get("sperre") or []) + gedaechtnis_dateien(
            pfad, auftrag.get("konten_ordner") or [".claude"]):
        try:
            st = p.stat()
        except OSError:
            continue
        h.update(f"{p}|{st.st_size}|{int(st.st_mtime)}".encode())
    for d in bestaetigte_fuer(projekt["name"], auftrag):
        h.update(json.dumps(d, sort_keys=True).encode())
    return h.hexdigest()[:24]


def bestaetigte_fuer(name: str, auftrag: dict[str, Any]) -> list[dict[str, Any]]:
    return [d for d in auftrag.get("abhaengigkeiten") or []
            if name in (d.get("von"), d.get("braucht_von"))]


def material(projekt: dict[str, Any], auftrag: dict[str, Any], alte_seite: str,
             unterwegs: list[dict[str, Any]]) -> str:
    pfad, sperre = projekt["pfad"], projekt.get("sperre") or []
    teile = [f"# Projekt: {projekt['name']}",
             "Projektliste (für Abhängigkeiten): "
             + ", ".join(p["name"] for p in auftrag.get("projekte") or [])]
    best = bestaetigte_fuer(projekt["name"], auftrag)
    if best:
        teile.append("## Bestätigte Abhängigkeiten\n" + "\n".join(
            f"- {d['von']} braucht von {d['braucht_von']}: {d['was']} ({d.get('status') or 'offen'})"
            for d in best))
    gestrichen = [g for g in auftrag.get("gestrichen") or [] if projekt["name"].lower() in g]
    if gestrichen:
        teile.append("## Gestrichene Vermutungen (nie wieder vorschlagen)\n"
                     + "\n".join(f"- {g}" for g in gestrichen))
    if unterwegs:
        teile.append("## Ideen von unterwegs (noch offen)\n" + "\n".join(
            f"- {e['text']}" for e in unterwegs))
    log = _git(pfad, "log", f"-n{LOG_ZEILEN}", "--format=%cs %s")
    if log.strip():
        teile.append("## Letzte Commits (neueste zuerst)\n" + log.strip())
    offen = _git(pfad, "status", "--porcelain")
    if offen.strip():
        teile.append(f"## Nicht eingecheckt: {len(offen.splitlines())} Dateien")
    rest = MD_GESAMT
    for p in md_dateien(pfad, sperre):
        if rest <= 0:
            break
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        text = kuerze(text, min(MD_JE_DATEI, rest))
        rest -= len(text)
        teile.append(f"## Datei {p.name}\n{text}")
    rest = GEDAECHTNIS_GESAMT
    for p in gedaechtnis_dateien(pfad, auftrag.get("konten_ordner") or [".claude"]):
        if rest <= 0 or p.name == "MEMORY.md":
            continue
        try:
            text = kuerze(p.read_text(encoding="utf-8", errors="replace"),
                          min(GEDAECHTNIS_JE_DATEI, rest))
        except OSError:
            continue
        rest -= len(text)
        teile.append(f"## Gedächtnis {p.name}\n{text}")
    if alte_seite.strip():
        teile.append("## Bisherige Lageseite (aktualisieren, nicht blind übernehmen)\n"
                     + alte_seite)
    return "\n\n".join(teile)


# --- Antwort des Modells lesen ------------------------------------------------

class Formfehler(Exception):
    pass


_JSON_BLOCK = re.compile(r"```json\s*(\{.*?\})\s*```", re.S)


def lies_antwort(text: str, abschnitte: list[str]) -> dict[str, Any]:
    """KURZ-Zeile, Rumpf (ab der ersten ##-Überschrift, ohne JSON-Block) und
    vorgeschlagene Abhängigkeiten. Fehlt ein Abschnitt → Formfehler (die alte
    Seite bleibt dann stehen)."""
    deps: list[dict[str, str]] = []
    bloecke = _JSON_BLOCK.findall(text)
    if bloecke:
        try:
            roh = json.loads(bloecke[-1])
            for d in roh.get("abhaengigkeiten") or []:
                if all(isinstance(d.get(k), str) and d.get(k).strip()
                       for k in ("von", "braucht_von", "was")):
                    deps.append({k: d[k].strip()[:200] for k in ("von", "braucht_von", "was")})
        except (ValueError, AttributeError):
            pass
    ohne = _JSON_BLOCK.sub("", text).strip()
    m = re.search(r"^\s*KURZ:\s*(.+)$", ohne, re.M)
    if not m:
        raise Formfehler("KURZ-Zeile fehlt")
    kurz = m.group(1).strip()
    start = ohne.find("## ")
    if start < 0:
        raise Formfehler("keine Abschnitte")
    rumpf = ohne[start:].strip()
    titel = [t.strip() for t in re.findall(r"^##\s+(.+)$", rumpf, re.M)]
    fehlt = [a for a in abschnitte if a not in titel]
    if fehlt:
        raise Formfehler("Abschnitt fehlt: " + ", ".join(fehlt))
    return {"kurz": kurz, "rumpf": rumpf, "abhaengigkeiten": deps}


def lies_json_antwort(text: str) -> dict[str, Any]:
    """Das letzte JSON-Objekt einer Antwort (mit oder ohne ```-Zaun)."""
    bloecke = _JSON_BLOCK.findall(text)
    kandidaten = bloecke[::-1] + [text.strip()]
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        kandidaten.append(m.group(0))
    for k in kandidaten:
        try:
            wert = json.loads(k)
        except ValueError:
            continue
        if isinstance(wert, dict):
            return wert
    raise Formfehler("keine JSON-Antwort")


# --- Claude aufrufen ----------------------------------------------------------

def finde_claude() -> str | None:
    ziel = os.environ.get("LAGEBILD_CLAUDE")
    if ziel:
        return ziel
    for c in (shutil.which("claude"), str(Path.home() / ".local/bin/claude"),
              str(Path.home() / ".npm-global/bin/claude"), str(Path.home() / "bin/claude"),
              "/usr/local/bin/claude"):
        if c and os.access(c, os.X_OK):
            return c
    return None


def frage_claude(text: str, *, ordner: str | None, modell: str, system: str | None = None,
                 docs: bool = False) -> dict[str, Any]:
    """Ein `claude --print`. docs=False: ohne jedes Werkzeug, eigene Anleitung.
    docs=True: nur das Claude-Docs-Werkzeug des Kontos (Connector braucht die
    normale MCP-Konfiguration). Rückgabe {text, kosten}."""
    cl = finde_claude()
    if not cl:
        raise RuntimeError("claude nicht gefunden")
    env = os.environ.copy()
    env.pop("CLAUDE_CONFIG_DIR", None)
    if ordner:
        env["CLAUDE_CONFIG_DIR"] = str(Path.home() / ordner)
    cmd = [cl, "--print", "--model", modell, "--output-format", "json",
           "--no-session-persistence"]
    if docs:
        cmd += ["--allowed-tools", "mcp__claude_ai_Claude_Docs",
                "--disallowed-tools", "Bash,Edit,Write,NotebookEdit,WebFetch,WebSearch,mcp__dashboard"]
    else:
        cmd += ["--tools", "", "--strict-mcp-config", "--setting-sources", ""]
        if system:
            cmd += ["--system-prompt", system]
    try:
        r = subprocess.run(cmd, input=text, capture_output=True, text=True, env=env,
                           cwd=str(WURZEL), timeout=CLAUDE_FRIST)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Zeit überschritten") from exc
    try:
        d = json.loads(r.stdout)
    except ValueError as exc:
        raise RuntimeError((r.stderr or r.stdout or "keine Ausgabe").strip()[-300:]) from exc
    if d.get("is_error") and not d.get("result"):
        raise RuntimeError(str(d.get("subtype") or "Fehler"))
    return {"text": str(d.get("result") or ""), "kosten": float(d.get("total_cost_usd") or 0)}


# --- Seiten zusammensetzen ----------------------------------------------------

def datum_kurz(iso: str) -> str:
    return f"{iso[8:10]}.{iso[5:7]}.{iso[0:4]}" if len(iso) >= 10 else iso


def projektseite(name: str, roh: dict[str, Any] | None, offen: list[dict[str, Any]],
                 fehler: str = "") -> str:
    zeilen = [f"# {name}"]
    if roh:
        zeilen.append(f"_Stand: {datum_kurz(roh.get('zeit', ''))}"
                      + (f" · letzter Lauf gescheitert ({fehler})" if fehler else "") + "_")
        zeilen += ["", f"Kurz: {roh['kurz']}", "", roh["rumpf"]]
    else:
        zeilen += ["", "Noch keine Lageseite" + (f" ({fehler})." if fehler else ".")]
    if offen:
        zeilen += ["", "## Neu von unterwegs"]
        zeilen += [f"- {datum_kurz(e['zeit'])}: {e['text']}" for e in offen]
    return "\n".join(zeilen).strip() + "\n"


def uebersicht(auftrag: dict[str, Any], stand: dict[str, Any], eingang: list[dict[str, Any]],
               nur_konto: str | None = None) -> str:
    z = ["# Lagebild", f"_Stand: {datum_kurz(jetzt_iso())}_", ""]
    vh = [v for v in auftrag.get("vorhaben") or []
          if nur_konto is None or v.get("unterwegs") == nur_konto]
    if vh:
        z.append("## Vorhaben")
        for v in vh:
            s = (stand.get("vorhaben") or {}).get(slug(v["name"])) or {}
            z.append(f"- **{v['name']}**: {s.get('kurz') or 'noch keine Seite'}")
        z.append("")
    pr = [p for p in auftrag.get("projekte") or []
          if nur_konto is None or p.get("unterwegs") == nur_konto]
    if pr:
        z.append("## Projekte")
        for p in sorted(pr, key=lambda p: p["name"].lower()):
            s = (stand.get("projekte") or {}).get(p["name"]) or {}
            z.append(f"- **{p['name']}**: {s.get('kurz') or 'noch keine Seite'}")
        z.append("")
    if nur_konto is None and eingang:
        z.append(f"## Eingang ({len(eingang)} ohne Projekt)")
        z += [f"- {e['text']}" for e in eingang]
    return "\n".join(z).strip() + "\n"


def eine_ebene_tiefer(md: str) -> str:
    return re.sub(r"^(#+)\s", lambda m: "#" + m.group(1) + " ", md, flags=re.M)


def doc_markdown(auftrag: dict[str, Any], stand: dict[str, Any], konto: str) -> str:
    """Das Doc eines Kontos: oben „Von unterwegs“ (dort schreibt die App),
    dann Übersicht, Vorhaben- und Projektseiten — nur Freigeschaltetes."""
    teile = ["# Lagebild", "",
             "## Von unterwegs",
             "Hier Ideen eintragen, je Zeile: Projekt – Idee. Der Server holt sie nachts ab.",
             "",
             eine_ebene_tiefer(uebersicht(auftrag, stand, [], nur_konto=konto)).replace(
                 "## Lagebild", "## Übersicht", 1)]
    for v in auftrag.get("vorhaben") or []:
        if v.get("unterwegs") != konto:
            continue
        p = WURZEL / "vorhaben" / f"{slug(v['name'])}.md"
        if p.exists():
            teile.append(eine_ebene_tiefer(p.read_text(encoding="utf-8")))
    for pr in sorted(auftrag.get("projekte") or [], key=lambda p: p["name"].lower()):
        if pr.get("unterwegs") != konto:
            continue
        p = WURZEL / f"{pr['name']}.md"
        if p.exists():
            teile.append(eine_ebene_tiefer(p.read_text(encoding="utf-8")))
    # Wissensspeicher (27.12.2026): der Abschnitt dieses Kontos, fertig vom Dashboard
    if (auftrag.get("wissen") or {}).get(konto):
        teile.append(auftrag["wissen"][konto])
    return "\n\n".join(t.strip() for t in teile if t.strip()) + "\n"


# --- Von unterwegs ------------------------------------------------------------

def lies_unterwegs() -> list[dict[str, Any]]:
    aus = []
    try:
        for zeile in (WURZEL / "unterwegs.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(zeile)
            except ValueError:
                continue
            if isinstance(e, dict) and e.get("id") and e.get("text"):
                aus.append(e)
    except OSError:
        pass
    return aus


def eintrag_id(konto: str, text: str) -> str:
    return hashlib.sha1(f"{konto}|{' '.join(text.split())}".encode()).hexdigest()[:12]


def merke_unterwegs(neu: list[dict[str, Any]], konto: str,
                    namen: list[str]) -> list[dict[str, Any]]:
    """Abgeholte Einträge anhängen (append-only, doppelte nicht)."""
    bekannt = {e["id"] for e in lies_unterwegs()}
    gemerkt = []
    for e in neu:
        text = " ".join(str(e.get("text") or "").split())[:1000]
        if not text:
            continue
        projekt = e.get("projekt")
        projekt = projekt if projekt in namen else None
        eid = eintrag_id(konto, text)
        if eid in bekannt:
            continue
        bekannt.add(eid)
        gemerkt.append({"id": eid, "zeit": jetzt_iso(), "konto": konto, "text": text,
                        "projekt": projekt})
    if gemerkt:
        WURZEL.mkdir(parents=True, exist_ok=True)
        with open(WURZEL / "unterwegs.jsonl", "a", encoding="utf-8") as f:
            for e in gemerkt:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
    return gemerkt


def abholen_prompt(doc: str, zuletzt: str, namen: list[str]) -> str:
    return (f"Lies mit dem Claude-Docs-Werkzeug das Doc {doc} vollständig (alle Tabs). "
            "Ändere NICHTS daran.\n\nUnten steht die Fassung, die zuletzt automatisch "
            "hineingeschrieben wurde. Finde ALLES, was im Doc steht und NICHT aus dieser "
            "Fassung stammt: dazugeschriebene Ideen, Notizen, Absätze oder Abschnitte — "
            "egal wo sie stehen und wie sie formuliert sind. Unterschiede nur in der "
            "Formatierung zählen nicht. Ordne jeden Fund einem Projekt aus dieser Liste zu "
            f"(sonst null): {', '.join(namen)}.\n\nAntworte NUR mit JSON: "
            '{"gelesen": true, "neu": [{"text": "<Fund, wörtlich>", "projekt": "<name oder null>"}]}'
            ' — kannst du das Doc nicht lesen: {"gelesen": false, "fehler": "<grund>"}'
            f"\n\n--- zuletzt geschriebene Fassung ---\n{zuletzt}")


def schreiben_prompt(doc: str | None, md: str) -> str:
    if doc:
        return (f"Ersetze mit dem Claude-Docs-Werkzeug den GESAMTEN Inhalt des Docs {doc} "
                "durch das folgende Markdown — genau so, nichts weglassen, nichts hinzufügen, "
                "keine Vorschläge (direkt speichern). Antworte danach NUR mit JSON "
                '{"ok": true} oder {"ok": false, "fehler": "<grund>"}.'
                f"\n\n--- Markdown ---\n{md}")
    return ("Lege mit dem Claude-Docs-Werkzeug ein NEUES Doc mit dem Titel „Lagebild“ an, "
            "Inhalt genau das folgende Markdown. Antworte danach NUR mit JSON "
            '{"ok": true, "link": "<Link des Docs>"} oder {"ok": false, "fehler": "<grund>"}.'
            f"\n\n--- Markdown ---\n{md}")


# --- Der Lauf -----------------------------------------------------------------

class Lauf:
    def __init__(self, auftrag: dict[str, Any]):
        self.a = auftrag
        self.stand = lies_json(WURZEL / ".stand.json", {})
        self.stand.setdefault("projekte", {})
        self.stand.setdefault("vorhaben", {})
        self.stand.setdefault("docs", {})
        self.status: dict[str, Any] = {"laeuft": True, "start": jetzt_iso(), "pid": os.getpid(),
                                       "schritt": "beginnt", "erneuert": [], "unveraendert": [],
                                       "fehler": [], "neu_unterwegs": [], "kosten": 0.0}
        self.vorschlaege = lies_json(WURZEL / ".vorschlaege.json", [])
        self.geaendert: set[str] = set()

    # Fortschritt sichtbar machen
    def melde(self, schritt: str) -> None:
        self.status["schritt"] = schritt
        schreibe_json(WURZEL / ".status.json", self.status)

    def fehler(self, wo: str, text: str) -> None:
        self.status["fehler"].append({"wo": wo, "text": str(text)[:300]})

    def frage(self, text: str, **kw: Any) -> str:
        r = frage_claude(text, modell=self.a.get("modell") or "haiku", **kw)
        self.status["kosten"] = round(self.status["kosten"] + r["kosten"], 6)
        return r["text"]

    def offen_unterwegs(self) -> list[dict[str, Any]]:
        erledigt = set(self.a.get("erledigt_unterwegs") or [])
        return [e for e in lies_unterwegs() if e["id"] not in erledigt]

    def merke_vorschlaege(self, deps: list[dict[str, str]], quelle: str) -> None:
        namen = {p["name"] for p in self.a.get("projekte") or []}
        aus = {dep_schluessel(d["von"], d["braucht_von"], d["was"])
               for d in self.a.get("abhaengigkeiten") or []}
        aus |= set(self.a.get("gestrichen") or [])
        da = {dep_schluessel(v["von"], v["braucht_von"], v["was"]) for v in self.vorschlaege}
        for d in deps:
            if d["von"] not in namen or d["braucht_von"] not in namen or d["von"] == d["braucht_von"]:
                continue
            k = dep_schluessel(d["von"], d["braucht_von"], d["was"])
            if k in aus or k in da:
                continue
            da.add(k)
            self.vorschlaege.append({**d, "schluessel": k, "quelle": quelle, "zeit": jetzt_iso()})

    # 1. Abholen, was die App in die Docs geschrieben hat
    def abholen(self) -> None:
        namen = [p["name"] for p in self.a.get("projekte") or []]
        for konto, info in (self.a.get("konten") or {}).items():
            d = (self.stand["docs"].get(konto) or {})
            if not d.get("id"):
                continue
            self.melde(f"holt ab: {info.get('name') or konto}")
            zuletzt = lies_text(WURZEL / ".docs" / f"{konto}.md")
            try:
                antwort = lies_json_antwort(self.frage(
                    abholen_prompt(d["id"], zuletzt, namen), ordner=info.get("ordner"), docs=True))
            except (RuntimeError, Formfehler) as exc:
                self.fehler(f"abholen {konto}", exc)
                d["abholen_ok"] = False
                continue
            if not antwort.get("gelesen"):
                self.fehler(f"abholen {konto}", antwort.get("fehler") or "Doc nicht lesbar")
                d["abholen_ok"] = False
                continue
            d["abholen_ok"] = True
            neu = merke_unterwegs([e for e in antwort.get("neu") or [] if isinstance(e, dict)],
                                  konto, namen)
            self.status["neu_unterwegs"] += neu

    # 2. Projektseiten
    def projekte(self) -> None:
        nur = set(self.a.get("nur") or [])
        offen = self.offen_unterwegs()
        for p in self.a.get("projekte") or []:
            name = p["name"]
            if not NAME_RE.match(name) or (nur and name not in nur):
                continue
            s = self.stand["projekte"].setdefault(name, {})
            meine = [e for e in offen if e.get("projekt") == name]
            if not Path(p["pfad"]).is_dir():
                s["fehler"] = "Ordner fehlt"
                self.fehler(name, "Ordner fehlt")
                self.seite_ablegen(name, s, meine)
                continue
            fa = fingerabdruck(p, self.a)
            erzwingen = bool(self.a.get("erzwingen")) or name in nur
            if fa == s.get("fingerabdruck") and s.get("roh") and not erzwingen:
                self.status["unveraendert"].append(name)
                self.seite_ablegen(name, s, meine)
                continue
            self.melde(f"Projekt {name}")
            alt = (s.get("roh") or {}).get("rumpf", "")
            try:
                antwort = lies_antwort(self.frage(material(p, self.a, alt, meine),
                                                  ordner=self.a.get("konto_ordner"),
                                                  system=PROJEKT_SYSTEM),
                                       PROJEKT_ABSCHNITTE)
            except (RuntimeError, Formfehler) as exc:
                s["fehler"] = str(exc)[:200]
                self.fehler(name, exc)
                self.seite_ablegen(name, s, meine)
                continue
            s.update({"fingerabdruck": fa, "fehler": "", "kurz": antwort["kurz"],
                      "roh": {"kurz": antwort["kurz"], "rumpf": antwort["rumpf"],
                              "zeit": jetzt_iso()}})
            self.merke_vorschlaege(antwort["abhaengigkeiten"], name)
            self.geaendert.add(name)
            self.status["erneuert"].append(name)
            self.seite_ablegen(name, s, meine)

    def seite_ablegen(self, name: str, s: dict[str, Any], offen: list[dict[str, Any]]) -> None:
        schreibe_atomar(WURZEL / f"{name}.md",
                        projektseite(name, s.get("roh"), offen, s.get("fehler") or ""))

    # 3. Vorhaben-Seiten
    def vorhaben(self) -> None:
        for v in self.a.get("vorhaben") or []:
            k = slug(v["name"])
            mitglieder = [m for m in v.get("mitglieder") or [] if NAME_RE.match(m)]
            s = self.stand["vorhaben"].setdefault(k, {})
            h = hashlib.sha256(json.dumps([v, [lies_text(WURZEL / f"{m}.md") for m in mitglieder],
                                           [d for d in self.a.get("abhaengigkeiten") or []
                                            if d.get("von") in mitglieder]],
                                          sort_keys=True).encode()).hexdigest()[:24]
            if h == s.get("fingerabdruck") and not self.a.get("erzwingen"):
                continue
            if not mitglieder:
                continue
            self.melde(f"Vorhaben {v['name']}")
            best = [d for d in self.a.get("abhaengigkeiten") or []
                    if d.get("von") in mitglieder or d.get("braucht_von") in mitglieder]
            text = "\n\n".join(
                [f"# Vorhaben: {v['name']}", f"Ziel laut Mensch: {v.get('ziel') or '(nicht angegeben)'}",
                 "Mitglieder: " + ", ".join(mitglieder)]
                + (["## Bestätigte Abhängigkeiten\n" + "\n".join(
                    f"- {d['von']} braucht von {d['braucht_von']}: {d['was']} ({d.get('status') or 'offen'})"
                    for d in best)] if best else [])
                + [f"## Lageseite {m}\n{lies_text(WURZEL / f'{m}.md')}" for m in mitglieder])
            try:
                antwort = lies_antwort(self.frage(text, ordner=self.a.get("konto_ordner"),
                                                  system=VORHABEN_SYSTEM), VORHABEN_ABSCHNITTE)
            except (RuntimeError, Formfehler) as exc:
                s["fehler"] = str(exc)[:200]
                self.fehler(f"Vorhaben {v['name']}", exc)
                continue
            s.update({"fingerabdruck": h, "fehler": "", "kurz": antwort["kurz"],
                      "name": v["name"], "zeit": jetzt_iso()})
            self.merke_vorschlaege(antwort["abhaengigkeiten"], f"Vorhaben {v['name']}")
            schreibe_atomar(WURZEL / "vorhaben" / f"{k}.md",
                            "\n".join([f"# Vorhaben: {v['name']}",
                                       f"_Stand: {datum_kurz(jetzt_iso())}_", "",
                                       f"Kurz: {antwort['kurz']}", "", antwort["rumpf"]]) + "\n")
            self.status["erneuert"].append(f"Vorhaben {v['name']}")

    # 4. Übersicht + Eingang
    def uebersicht(self) -> None:
        eingang = [e for e in self.offen_unterwegs() if not e.get("projekt")]
        schreibe_atomar(WURZEL / "uebersicht.md", uebersicht(self.a, self.stand, eingang))
        schreibe_atomar(WURZEL / "eingang.md",
                        "# Eingang von unterwegs (ohne Projekt)\n\n"
                        + ("\n".join(f"- {datum_kurz(e['zeit'])}: {e['text']}" for e in eingang)
                           or "Leer.") + "\n")

    # 5. Docs neu schreiben (nur, wo das Abholen geklappt hat oder noch kein Doc ist)
    def docs(self) -> None:
        for konto, info in (self.a.get("konten") or {}).items():
            freigeschaltet = any(p.get("unterwegs") == konto for p in self.a.get("projekte") or []) \
                or any(v.get("unterwegs") == konto for v in self.a.get("vorhaben") or []) \
                or bool((self.a.get("wissen") or {}).get(konto))
            d = self.stand["docs"].setdefault(konto, {})
            if not freigeschaltet and not d.get("id"):
                continue
            if d.get("id") and d.get("abholen_ok") is False:
                continue      # sonst überschriebe der Lauf, was nicht abgeholt wurde
            md = doc_markdown(self.a, self.stand, konto)
            if d.get("id") and md == lies_text(WURZEL / ".docs" / f"{konto}.md"):
                continue
            self.melde(f"schreibt Doc: {info.get('name') or konto}")
            try:
                antwort = lies_json_antwort(self.frage(schreiben_prompt(d.get("id"), md),
                                                       ordner=info.get("ordner"), docs=True))
            except (RuntimeError, Formfehler) as exc:
                self.fehler(f"Doc {konto}", exc)
                continue
            if not antwort.get("ok"):
                self.fehler(f"Doc {konto}", antwort.get("fehler") or "nicht geschrieben")
                continue
            if not d.get("id"):
                link = str(antwort.get("link") or "")
                m = re.search(r"artifact/(?:[^/\s]*-)?([A-Za-z0-9]{10,})", link)
                if not m:
                    self.fehler(f"Doc {konto}", f"kein Link in der Antwort: {link[:100]}")
                    continue
                d["id"] = m.group(1)
                d["link"] = f"https://claude.ai/artifact/{m.group(1)}"
            d["geschrieben"] = jetzt_iso()
            schreibe_atomar(WURZEL / ".docs" / f"{konto}.md", md)

    def git(self) -> None:
        if not shutil.which("git"):
            return
        w = str(WURZEL)
        if not (WURZEL / ".git").exists():
            subprocess.run(["git", "-C", w, "init", "-q"], capture_output=True)
            (WURZEL / ".gitignore").write_text(".lock\n.status.json\n.auftrag.json\n.lauf.log\n*.tmp\n")
        subprocess.run(["git", "-C", w, "add", "-A"], capture_output=True)
        subprocess.run(["git", "-C", w, "-c", "user.name=Lagebild", "-c",
                        "user.email=lagebild@localhost", "commit", "-q", "-m",
                        f"Lagebild {jetzt_iso()}"], capture_output=True)

    def los(self) -> dict[str, Any]:
        try:
            self.abholen()
            self.projekte()
            self.vorhaben()
            self.uebersicht()
            schreibe_json(WURZEL / ".vorschlaege.json", self.vorschlaege)
            schreibe_json(WURZEL / ".stand.json", self.stand)
            self.docs()
            schreibe_json(WURZEL / ".stand.json", self.stand)
            self.git()
        except Exception as exc:  # noqa: BLE001 — der Status muss immer enden
            self.fehler("lauf", f"{type(exc).__name__}: {exc}")
            schreibe_json(WURZEL / ".stand.json", self.stand)
        self.status.update({"laeuft": False, "ende": jetzt_iso(), "schritt": "fertig"})
        schreibe_json(WURZEL / ".status.json", self.status)
        return self.status


def lies_text(pfad: Path) -> str:
    try:
        return pfad.read_text(encoding="utf-8")
    except OSError:
        return ""


def main(argv: list[str]) -> int:
    if not argv or argv[0] != "lauf":
        print("Aufruf: lagebild.py lauf", file=sys.stderr)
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
        schreibe_json(WURZEL / ".status.json", {"laeuft": False, "ende": jetzt_iso(),
                                                "fehler": [{"wo": "auftrag", "text": "fehlt"}]})
        return 1
    status = Lauf(auftrag).los()
    print(json.dumps({"erneuert": status["erneuert"], "fehler": status["fehler"]},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
