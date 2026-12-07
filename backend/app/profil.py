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

from app import config, subagenten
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


def _modell(wert: Any) -> str | None:
    name = str(wert or "").strip()
    return name if name and MODEL_RE.fullmatch(name) else None


def profil(name: str) -> dict[str, Any]:
    """{"model", "effort", "auf_maschine"} eines Agenten — nur geprüfte Werte."""
    agent = next((a for a in config.load_agents_full() if a.get("name") == name), None) or {}
    modell = str(_wert(agent, "model") or "").strip()
    return {
        "model": modell if modell and MODEL_RE.fullmatch(modell) else None,
        "effort": effort_ok(_wert(agent, "effort")),
        "auf_maschine": _wert(agent, "profil_auf_maschine") is True,
        "ssh": (agent.get("connection") or {}).get("type") == "ssh",
        # Subagenten (Issue #78) gehören zum selben Schreibvorgang
        "subagenten": subagenten.modus_ok(_wert(agent, "subagenten")),
        "subagenten_modell": _modell(_wert(agent, "subagenten_modell")),
    }


def frisch_einstellung(name: str, agent: dict[str, Any] | None = None) -> dict[str, Any]:
    """Schwellen für eine frische Sitzung im Handbetrieb (Issue #81) — in den
    Einheiten der Inbox-Wache: an, kontext (Tokens), alter_h, vorgang_ab
    (Tokens), ruhe_min. Fehlendes = Standard aus agent_einstellungen.SCHEMA."""
    from app.agent_einstellungen import SCHEMA
    if agent is None:
        agent = next((a for a in config.load_agents_full() if a.get("name") == name), None) or {}

    def zahl(feld: str) -> int:
        wert = _wert(agent, feld)
        try:
            return max(int(SCHEMA[feld].get("min", 0)), int(wert))
        except (TypeError, ValueError):
            return int(SCHEMA[feld]["standard"])
    an = _wert(agent, "frisch")
    return {"an": an is not False, "kontext": zahl("frisch_kontext"),
            "alter_h": zahl("frisch_alter_h"), "vorgang_ab": zahl("frisch_vorgang_ab"),
            "ruhe_min": zahl("frisch_ruhe_min")}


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


def _glieder(text: str, auf: int | None = None) -> tuple[list[tuple[str, int, int, int]], int, int]:
    """Die Einträge EINES JSON-Objekts (das bei `auf` beginnt; ohne Angabe das
    äußerste) als (Schlüssel, Schlüssel-Anfang, Wert-Anfang, Wert-Ende) — dazu
    die Positionen der öffnenden und der schließenden Klammer."""
    if auf is None:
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


def _dump(wert: Any, einzug: str = "") -> str:
    """Einen NEUEN Wert schreiben: Skalare und Listen einzeilig, Objekte
    mehrzeilig, eingerückt wie ihre Umgebung."""
    if isinstance(wert, dict):
        return json.dumps(wert, ensure_ascii=False, indent=2).replace("\n", "\n" + einzug)
    return json.dumps(wert, ensure_ascii=False)


def _verschachtelt(pfad: tuple[str, ...], wert: Any) -> Any:
    for schluessel in reversed(pfad):
        wert = {schluessel: wert}
    return wert


def _zeilen_einzug(text: str, pos: int) -> str:
    """Leerraum vor `pos`, wenn davor in der Zeile nichts anderes steht."""
    anfang = text.rfind("\n", 0, pos) + 1
    davor = text[anfang:pos]
    return davor if davor.strip() == "" else ""


def _setze(text: str, auf: int, pfad: tuple[str, ...], wert: Any) -> str:
    """Im Objekt ab `auf` den Wert unter `pfad` setzen — nur dort wird Text
    ersetzt bzw. angefügt, alles andere bleibt Zeichen für Zeichen stehen."""
    glieder, auf, zu = _glieder(text, auf)
    treffer = next((g for g in glieder if g[0] == pfad[0]), None)
    if treffer is not None:
        _k, k_anfang, w_anfang, w_ende = treffer
        if len(pfad) == 1:
            return text[:w_anfang] + _dump(wert, _zeilen_einzug(text, k_anfang)) + text[w_ende:]
        if text[w_anfang] == "{":
            return _setze(text, w_anfang, pfad[1:], wert)
        return (text[:w_anfang] + _dump(_verschachtelt(pfad[1:], wert), _zeilen_einzug(text, k_anfang))
                + text[w_ende:])
    neu = wert if len(pfad) == 1 else _verschachtelt(pfad[1:], wert)
    name = json.dumps(pfad[0], ensure_ascii=False)
    if glieder:
        einzug = _zeilen_einzug(text, glieder[0][1])
        stelle = glieder[-1][3]
        if einzug or text.rfind("\n", auf, glieder[0][1]) >= 0:
            return text[:stelle] + f",\n{einzug}{name}: {_dump(neu, einzug)}" + text[stelle:]
        # einzeilig geschriebenes Objekt bleibt einzeilig
        return text[:stelle] + f", {name}: {_dump(neu)}" + text[stelle:]
    # leeres Objekt: eine Stufe tiefer einrücken als die Zeile, in der es steht
    zeile = text.rfind("\n", 0, auf) + 1
    basis = text[zeile:auf][:len(text[zeile:auf]) - len(text[zeile:auf].lstrip(" \t"))]
    innen = basis + "  "
    return text[:auf + 1] + f"\n{innen}{name}: {_dump(neu, innen)}\n{basis}" + text[zu:]


def _lies_pfad(daten: Any, pfad: tuple[str, ...]) -> Any:
    for schluessel in pfad:
        if not isinstance(daten, dict) or schluessel not in daten:
            return _FEHLT
        daten = daten[schluessel]
    return daten


def _setze_pfad_daten(daten: dict[str, Any], pfad: tuple[str, ...], wert: Any) -> None:
    for schluessel in pfad[:-1]:
        if not isinstance(daten.get(schluessel), dict):
            daten[schluessel] = {}
        daten = daten[schluessel]
    daten[pfad[-1]] = wert


_FEHLT = object()


def setze_pfade(text: str | None, werte: dict[tuple[str, ...], Any]) -> tuple[str, bool]:
    """Werte unter (auch verschachtelten) Schlüssel-Pfaden in einen JSON-Text
    setzen. → (neuer Text, geändert?).

    Ein gezielter TEXT-Eingriff, kein Neu-Schreiben: ein vorhandener Schlüssel
    bekommt nur einen neuen Wert, ein fehlender wird hinter dem letzten Eintrag
    seines Objekts angefügt (dessen Zeile bekommt dafür ein Komma). Alles
    andere — Reihenfolge, Einrückung, von Hand einzeilig geschriebene Listen —
    bleibt byte-gleich. Ein Neu-Formatieren über json.dumps hätte genau das
    zerstört. Kein gültiges JSON-Objekt → ProfilFehler (nichts wird angefasst)."""
    if text is None or not text.strip():
        daten: dict[str, Any] = {}
        for pfad, wert in werte.items():
            _setze_pfad_daten(daten, pfad, wert)
        return json.dumps(daten, ensure_ascii=False, indent=2) + "\n", True
    try:
        daten = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ProfilFehler(
            f"~/{SETTINGS_PFAD} ist kein gültiges JSON ({exc.msg}, Zeile {exc.lineno}) — "
            f"nicht angefasst") from None
    if not isinstance(daten, dict):
        raise ProfilFehler(f"~/{SETTINGS_PFAD} enthält kein JSON-Objekt — nicht angefasst")
    offen = {pfad: wert for pfad, wert in werte.items() if _lies_pfad(daten, pfad) != wert}
    if not offen:
        return text, False
    erwartet = json.loads(text)
    for pfad, wert in offen.items():
        _setze_pfad_daten(erwartet, pfad, wert)
    try:
        neu = text
        for pfad, wert in offen.items():
            neu = _setze(neu, neu.index("{"), pfad, wert)
        if json.loads(neu) != erwartet:
            raise ValueError("Ergebnis weicht ab")
    except (ValueError, IndexError):
        # Ungewöhnlich geformte Datei: lieber vollständig neu schreiben als
        # etwas Halbes hinterlassen — die Sicherung liegt daneben.
        neu = json.dumps(erwartet, ensure_ascii=False, indent=2) + ("\n" if text.endswith("\n") else "")
    return neu, True


def fuege_ein(text: str | None, werte: dict[str, Any]) -> tuple[str, bool]:
    """Wie `setze_pfade`, für Schlüssel der obersten Ebene."""
    return setze_pfade(text, {(k,): v for k, v in werte.items()})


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


def maschinen_werte(p: dict[str, Any], alt_text: str | None) -> dict[tuple[str, ...], Any]:
    """Was das Profil in ~/.claude/settings.json setzt — als Pfad → Wert.

    Ein leerer Profil-Wert lässt den Schlüssel dort in Ruhe: entfernt wird
    nichts, was der Mensch selbst eingetragen haben könnte. Nur bei den
    Subagenten-Regeln (Issue #78) werden UNSERE Einträge in `permissions.deny`
    passend zum Modus ersetzt — fremde Verbote bleiben in ihrer Reihenfolge."""
    werte: dict[tuple[str, ...], Any] = {}
    if p.get("model"):
        werte[("model",)] = p["model"]
    if p.get("effort"):
        werte[("effortLevel",)] = p["effort"]
    if p.get("subagenten_modell"):
        werte[("env", "CLAUDE_CODE_SUBAGENT_MODEL")] = p["subagenten_modell"]
    if p.get("subagenten"):
        try:
            bisher = json.loads(alt_text) if alt_text and alt_text.strip() else {}
        except json.JSONDecodeError:
            bisher = {}   # setze_pfade meldet das kaputte JSON gleich selbst
        deny = _lies_pfad(bisher, ("permissions", "deny"))
        deny = deny if isinstance(deny, list) else []
        neu = subagenten.deny_liste(deny, p["subagenten"])
        if neu != deny:
            werte[("permissions", "deny")] = neu
    return werte


async def schreibe_auf_maschine(sftp, p: dict[str, Any]) -> dict[str, Any]:
    """Profil (model/effortLevel) und Subagenten-Regeln in
    ~/.claude/settings.json der Maschine setzen; im Modus „bibliothek"/„frei"
    zusätzlich die Subagenten-Bibliothek nach ~/.claude/agents/ legen."""
    alt = await _lies(sftp, SETTINGS_PFAD)
    werte = maschinen_werte(p, alt)
    bibliothek = await _bibliothek_auf_maschine(sftp, p)
    lesbar = {".".join(pfad): wert for pfad, wert in werte.items()}
    if not werte:
        return {"pfad": f"~/{SETTINGS_PFAD}", "geschrieben": {}, "unveraendert": not bibliothek,
                "bibliothek": bibliothek,
                **({} if bibliothek or p.get("subagenten") else {
                    "hinweis": "Weder Modell noch Reasoning-Stufe noch Subagenten-Regel "
                               "eingestellt — nichts zu schreiben."})}
    neu, geaendert = setze_pfade(alt, werte)
    if not geaendert:
        return {"pfad": f"~/{SETTINGS_PFAD}", "geschrieben": lesbar,
                "unveraendert": not bibliothek, "bibliothek": bibliothek}
    await sftp.makedirs(".claude", exist_ok=True)
    if alt is not None:
        await _schreib(sftp, SICHERUNG, alt)   # Stand VOR unserem Eingriff
    # Erst daneben schreiben, dann umbenennen — nie eine halbe settings.json.
    tmp = SETTINGS_PFAD + ".dashboard-neu"
    await _schreib(sftp, tmp, neu)
    await _ersetze(sftp, tmp, SETTINGS_PFAD)
    return {"pfad": f"~/{SETTINGS_PFAD}", "geschrieben": lesbar, "unveraendert": False,
            "bibliothek": bibliothek,
            "sicherung": f"~/{SICHERUNG}" if alt is not None else None}


async def schreibe_werte(sftp, werte: dict[tuple[str, ...], Any]) -> dict[str, Any]:
    """Beliebige Pfad-Werte in ~/.claude/settings.json der Maschine setzen —
    derselbe gezielte Texteingriff mit Sicherung (z. B. die Variablen der
    Verbrauchsmeldung, Issue #74)."""
    alt = await _lies(sftp, SETTINGS_PFAD)
    neu, geaendert = setze_pfade(alt, werte)
    lesbar = {".".join(pfad): wert for pfad, wert in werte.items()}
    if not geaendert:
        return {"pfad": f"~/{SETTINGS_PFAD}", "geschrieben": lesbar, "unveraendert": True}
    await sftp.makedirs(".claude", exist_ok=True)
    if alt is not None:
        await _schreib(sftp, SICHERUNG, alt)
    tmp = SETTINGS_PFAD + ".dashboard-neu"
    await _schreib(sftp, tmp, neu)
    await _ersetze(sftp, tmp, SETTINGS_PFAD)
    return {"pfad": f"~/{SETTINGS_PFAD}", "geschrieben": lesbar, "unveraendert": False,
            "sicherung": f"~/{SICHERUNG}" if alt is not None else None}


async def _bibliothek_auf_maschine(sftp, p: dict[str, Any]) -> list[str]:
    """Subagenten-Bibliothek nach ~/.claude/agents/<name>.md (Issue #78) —
    nur wenn die Maschine sie nutzen darf, und nur was dort fehlt oder anders
    ist. → Namen der geschriebenen Subagenten. Eigene Dateien dort bleiben."""
    if p.get("subagenten") not in ("bibliothek", "frei"):
        return []
    geschrieben = []
    for name, eintrag in subagenten.bibliothek().items():
        ziel = f".claude/agents/{name}.md"
        if await _lies(sftp, ziel) == eintrag["text"]:
            continue
        await sftp.makedirs(".claude/agents", exist_ok=True)
        await _schreib(sftp, ziel, eintrag["text"])
        geschrieben.append(name)
    return geschrieben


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
