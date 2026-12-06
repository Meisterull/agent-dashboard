"""Modell und Reasoning-Stufe auch für interaktive Sitzungen (Issue #75).

Im Echtbetrieb ist die Automatik bei allen Agenten aus; gearbeitet wird in
interaktiven Claude-Code-Sitzungen. Modell, Rolle und Effort (#62, #72) hingen
aber am headless-Watcher — für die tatsächliche Arbeit stellte das Dashboard
das Modell weder ein, noch sah es, welches läuft.

Das PROFIL eines Agenten sind `model` und `effort` aus seinen Einstellungen
(agents.yaml bzw. Dialog „Agent bearbeiten", #73). Es wirkt jetzt dreifach:

  * Automatik — wie bisher über die Watcher-Flags.
  * Projekt-Terminals — beim Anlegen einer NEUEN tmux-Sitzung bekommt der
    Startbefehl `--model`/`--effort`, wenn er `claude` ist und selbst keine
    Angabe dazu macht (`claude_mit_profil`).
  * Auf Wunsch die Maschine selbst (`profil_auf_maschine`, Default aus):
    `model` und `effortLevel` in `~/.claude/settings.json` — dann gilt das
    Profil auch für Sitzungen, die der Mensch von Hand startet. Nur diese
    Schlüssel, zusammengeführt statt überschrieben, mit Sicherung daneben.
    Mit Claude Code 2.1.337 nachgemessen: `effortLevel` in den Einstellungen
    wirkt (CLAUDE_EFFORT zeigt low/high; ohne Eintrag medium).

WAS LÄUFT, meldet die Sitzung selbst (MCP-Tool `session_status`, z. B. die
Inbox-Wache beim Start) oder die Verbrauchsmeldung (#74). Ohne Meldung steht
im Dashboard „unbekannt" — nie eine Vermutung.

Nur Standardlib.
"""
from __future__ import annotations

import json
import os
import re
import shlex
from datetime import datetime
from pathlib import Path
from typing import Any

from app import config
from app.mailbox import Mailbox, atomic_write_json
from app.rollen import MODEL_RE, effort_ok

SETTINGS_PFAD = ".claude/settings.json"
SICHERUNG = ".claude/settings.json.dashboard-sicherung"
# Eine Meldung „was läuft" gilt so lange; danach heißt es wieder „unbekannt".
MELDUNG_GILT_H = float(os.environ.get("SITZUNG_MELDUNG_GILT_H", "12"))
MAX_SITZUNGEN = 12
# Startbefehl eines Projekt-Terminals, an den sich Schalter gefahrlos anhängen
# lassen: `claude` mit schlichten Argumenten — keine Shell-Verkettung.
_SCHLICHT_RE = re.compile(r"^[A-Za-z0-9_./=:@%+,-]+$")


class ProfilFehler(Exception):
    """Klartext für den Dialog."""


def _wert(agent: dict[str, Any], feld: str) -> Any:
    wert = agent.get(feld)
    return wert if wert is not None else (agent.get("connection") or {}).get(feld)


def profil(name: str) -> dict[str, Any]:
    """{"model", "effort", "auf_maschine"} eines Agenten — nur geprüfte Werte."""
    agent = next((a for a in config.load_agents_full() if a.get("name") == name), None) or {}
    modell = str(_wert(agent, "model") or "").strip()
    return {
        "model": modell if modell and MODEL_RE.fullmatch(modell) else None,
        "effort": effort_ok(_wert(agent, "effort")),
        "auf_maschine": _wert(agent, "profil_auf_maschine") is True,
        "ssh": (agent.get("connection") or {}).get("type") == "ssh",
    }


def claude_mit_profil(befehl: str, p: dict[str, Any] | None) -> str:
    """Startbefehl eines Projekt-Terminals um `--model`/`--effort` ergänzen.

    Nur wenn der Befehl ein schlichtes `claude …` ist und die Angabe nicht
    selbst macht — wer `claude --model opus` einträgt, behält seinen Willen,
    und an `claude || bash` oder ein Skript hängt niemand etwas an."""
    if not p or not (p.get("model") or p.get("effort")):
        return befehl
    try:
        teile = shlex.split(befehl)
    except ValueError:
        return befehl
    if not teile or os.path.basename(teile[0]) != "claude":
        return befehl
    if not all(_SCHLICHT_RE.fullmatch(t) for t in teile):
        return befehl

    def hat(schalter: str) -> bool:
        return any(t == schalter or t.startswith(schalter + "=") for t in teile)

    anhang = ""
    if p.get("model") and not hat("--model"):
        anhang += f" --model {p['model']}"
    if p.get("effort") and not hat("--effort"):
        anhang += f" --effort {p['effort']}"
    return befehl + anhang


# --- Profil auf die Maschine schreiben --------------------------------------

def _string_ende(text: str, pos: int) -> int:
    """Index NACH dem schließenden Anführungszeichen des Strings ab `pos`."""
    i = pos + 1
    while i < len(text):
        if text[i] == "\\":
            i += 2
            continue
        if text[i] == '"':
            return i + 1
        i += 1
    raise ValueError("String ohne Ende")


def _wert_ende(text: str, pos: int) -> int:
    """Index NACH dem JSON-Wert, der bei `pos` beginnt."""
    if text[pos] == '"':
        return _string_ende(text, pos)
    if text[pos] in "{[":
        tiefe, i = 0, pos
        while i < len(text):
            z = text[i]
            if z == '"':
                i = _string_ende(text, i)
                continue
            if z in "{[":
                tiefe += 1
            elif z in "}]":
                tiefe -= 1
                if tiefe == 0:
                    return i + 1
            i += 1
        raise ValueError("Klammer ohne Ende")
    i = pos
    while i < len(text) and text[i] not in ",}] \t\r\n":
        i += 1
    return i


def _glieder(text: str) -> tuple[list[tuple[str, int, int, int]], int, int]:
    """Die Einträge der obersten Ebene eines JSON-Objekts als
    (Schlüssel, Schlüssel-Anfang, Wert-Anfang, Wert-Ende) — dazu die
    Positionen der öffnenden und der schließenden Klammer."""
    auf = text.index("{")
    pos, aus = auf + 1, []
    while True:
        while pos < len(text) and text[pos] in " \t\r\n,":
            pos += 1
        if pos >= len(text):
            raise ValueError("Objekt ohne Ende")
        if text[pos] == "}":
            return aus, auf, pos
        if text[pos] != '"':
            raise ValueError("Schlüssel erwartet")
        k_anfang = pos
        pos = _string_ende(text, pos)
        schluessel = json.loads(text[k_anfang:pos])
        while text[pos] in " \t\r\n":
            pos += 1
        if text[pos] != ":":
            raise ValueError("Doppelpunkt erwartet")
        pos += 1
        while text[pos] in " \t\r\n":
            pos += 1
        w_anfang = pos
        pos = _wert_ende(text, pos)
        aus.append((schluessel, k_anfang, w_anfang, pos))


def fuege_ein(text: str | None, werte: dict[str, Any]) -> tuple[str, bool]:
    """Nur die Schlüssel aus `werte` in den JSON-Text setzen. → (neuer Text,
    geändert?).

    Ein gezielter TEXT-Eingriff, kein Neu-Schreiben: ein vorhandener Schlüssel
    bekommt nur einen neuen Wert, ein fehlender wird hinter dem letzten Eintrag
    angefügt (dessen Zeile bekommt dafür ein Komma). Alles andere — Reihenfolge,
    Einrückung, von Hand einzeilig geschriebene Listen — bleibt byte-gleich.
    Ein Neu-Formatieren über json.dumps hätte genau das zerstört.
    Kein gültiges JSON-Objekt → ProfilFehler (die Datei wird nicht angefasst)."""
    if text is None or not text.strip():
        zeilen = ",\n".join(f"  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}"
                            for k, v in werte.items())
        return "{\n" + zeilen + "\n}\n", True
    try:
        daten = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ProfilFehler(
            f"~/{SETTINGS_PFAD} ist kein gültiges JSON ({exc.msg}, Zeile {exc.lineno}) — "
            f"nicht angefasst") from None
    if not isinstance(daten, dict):
        raise ProfilFehler(f"~/{SETTINGS_PFAD} enthält kein JSON-Objekt — nicht angefasst")
    if all(k in daten and daten[k] == v for k, v in werte.items()):
        return text, False
    erwartet = {**daten, **werte}
    try:
        glieder, auf, zu = _glieder(text)
        vorhanden = {k: (wa, we) for k, _ka, wa, we in glieder}
        neu = text
        # von hinten nach vorn, damit die Positionen davor gültig bleiben
        fehlend = [(k, v) for k, v in werte.items() if k not in vorhanden]
        if fehlend:
            if glieder:
                erster = glieder[0][1]
                zeilenanfang = text.rfind("\n", 0, erster) + 1
                einzug = text[zeilenanfang:erster]
                einzug = einzug if einzug.strip() == "" and zeilenanfang > 0 else "  "
                stelle = glieder[-1][3]
                anhang = "".join(f",\n{einzug}{json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}"
                                 for k, v in fehlend)
                neu = neu[:stelle] + anhang + neu[stelle:]
            else:
                innen = ",\n".join(f"  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}"
                                   for k, v in fehlend)
                neu = neu[:auf + 1] + "\n" + innen + "\n" + neu[zu:]
        for k, (wa, we) in sorted(vorhanden.items(), key=lambda kv: -kv[1][0]):
            if k in werte and daten[k] != werte[k]:
                neu = neu[:wa] + json.dumps(werte[k], ensure_ascii=False) + neu[we:]
        if json.loads(neu) != erwartet:
            raise ValueError("Ergebnis weicht ab")
    except (ValueError, IndexError):
        # Ungewöhnlich geformte Datei: lieber vollständig neu schreiben als
        # etwas Halbes hinterlassen — die Sicherung liegt daneben.
        neu = json.dumps(erwartet, ensure_ascii=False, indent=2) + ("\n" if text.endswith("\n") else "")
    return neu, True


async def _lies(sftp, pfad: str) -> str | None:
    if not await sftp.exists(pfad):
        return None
    async with sftp.open(pfad, "rb") as f:
        roh = await f.read(4 * 1024 * 1024)
    return (roh.decode("utf-8") if isinstance(roh, bytes) else roh) or ""


async def _schreib(sftp, pfad: str, text: str) -> None:
    async with sftp.open(pfad, "wb") as f:
        await f.write(text.encode("utf-8"))


async def _ersetze(sftp, tmp: str, ziel: str) -> None:
    """tmp → ziel. Erst das atomare POSIX-Umbenennen (OpenSSH-Erweiterung);
    kann der Server es nicht, Ziel entfernen und normal umbenennen (das
    einfache SFTP-rename überschreibt nicht)."""
    atomar = getattr(sftp, "posix_rename", None)
    if atomar is not None:
        try:
            await atomar(tmp, ziel)
            return
        except Exception:  # noqa: BLE001 — Server ohne die Erweiterung
            pass
    if await sftp.exists(ziel):
        await sftp.remove(ziel)
    await sftp.rename(tmp, ziel)


async def schreibe_auf_maschine(sftp, p: dict[str, Any]) -> dict[str, Any]:
    """`model`/`effortLevel` des Profils in ~/.claude/settings.json der
    Maschine setzen. Ein leerer Profil-Wert lässt den Schlüssel dort in Ruhe —
    entfernt wird nichts, was der Mensch selbst eingetragen haben könnte."""
    werte: dict[str, Any] = {}
    if p.get("model"):
        werte["model"] = p["model"]
    if p.get("effort"):
        werte["effortLevel"] = p["effort"]
    if not werte:
        return {"pfad": f"~/{SETTINGS_PFAD}", "geschrieben": {}, "unveraendert": True,
                "hinweis": "Weder Modell noch Reasoning-Stufe eingestellt — nichts zu schreiben."}
    alt = await _lies(sftp, SETTINGS_PFAD)
    neu, geaendert = fuege_ein(alt, werte)
    if not geaendert:
        return {"pfad": f"~/{SETTINGS_PFAD}", "geschrieben": werte, "unveraendert": True}
    await sftp.makedirs(".claude", exist_ok=True)
    if alt is not None:
        await _schreib(sftp, SICHERUNG, alt)   # Stand VOR unserem Eingriff
    # Erst daneben schreiben, dann umbenennen — nie eine halbe settings.json.
    tmp = SETTINGS_PFAD + ".dashboard-neu"
    await _schreib(sftp, tmp, neu)
    await _ersetze(sftp, tmp, SETTINGS_PFAD)
    return {"pfad": f"~/{SETTINGS_PFAD}", "geschrieben": werte, "unveraendert": False,
            "sicherung": f"~/{SICHERUNG}" if alt is not None else None}


# --- Was läuft? Die Sitzung meldet es selbst --------------------------------

def _datei(root: str | os.PathLike, agent: str) -> Path:
    return Path(root) / agent / ".sitzungen.json"


def melde_sitzung(root: str | os.PathLike, agent: str, modell: Any = None,
                  effort: Any = None, projekt: Any = None,
                  quelle: str = "sitzung", jetzt: datetime | None = None) -> dict[str, Any]:
    """Modell/Stufe einer laufenden Sitzung festhalten (je Projekt eine Zeile).
    Unbekanntes bleibt unbekannt: ein fehlender Wert überschreibt keinen, der
    schon gemeldet ist (die Verbrauchsmeldung kennt nur das Modell)."""
    modell = str(modell or "").strip()[:64] or None
    if modell and not MODEL_RE.fullmatch(modell):
        modell = None
    stufe = effort_ok(effort)
    schluessel = " ".join(str(projekt or "").split())[:80]
    box = Mailbox(root, agent)
    stempel = (jetzt or datetime.now().astimezone()).isoformat(timespec="seconds")
    with box._lock():
        try:
            daten = json.loads(_datei(root, agent).read_text(encoding="utf-8"))
            sitzungen = daten.get("sitzungen") if isinstance(daten, dict) else None
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            sitzungen = None
        if not isinstance(sitzungen, dict):
            sitzungen = {}
        eintrag = dict(sitzungen.get(schluessel) or {})
        if modell:
            eintrag["modell"] = modell
        if stufe:
            eintrag["effort"] = stufe
        eintrag.update(projekt=schluessel or None, gemeldet=stempel, quelle=quelle)
        sitzungen[schluessel] = eintrag
        # nur die jüngsten behalten
        jung = sorted(sitzungen.items(), key=lambda kv: str(kv[1].get("gemeldet")), reverse=True)
        atomic_write_json(_datei(root, agent), {"sitzungen": dict(jung[:MAX_SITZUNGEN])})
    return eintrag


def sitzungen(root: str | os.PathLike, agent: str,
              jetzt: datetime | None = None) -> list[dict[str, Any]]:
    """Gemeldete Sitzungen eines Agenten, jüngste zuerst — nur solche, deren
    Meldung noch gilt. Leere Liste = „unbekannt"."""
    try:
        daten = json.loads(_datei(root, agent).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return []
    jetzt = jetzt or datetime.now().astimezone()
    aus = []
    for eintrag in (daten.get("sitzungen") or {}).values() if isinstance(daten, dict) else []:
        try:
            alter = (jetzt - datetime.fromisoformat(str(eintrag["gemeldet"])).astimezone()).total_seconds()
        except (KeyError, ValueError, TypeError):
            continue
        if 0 <= alter <= MELDUNG_GILT_H * 3600 or alter < 0:
            aus.append({**eintrag, "minuten": max(0, int(alter // 60))})
    aus.sort(key=lambda e: e["minuten"])
    return aus
