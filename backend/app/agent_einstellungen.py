"""Agenten-Einstellungen im Dashboard bearbeiten (Issue #73).

Bis dahin stand alles, was einen Agenten ausmacht — Arbeitsverzeichnis,
Modell, Rechte, Zeit- und Kostengrenzen — nur in `agents.yaml` und wurde von
Hand gepflegt. Im Echtbetrieb lagen acht `agents.yaml.bak*` daneben (ein
Verlauf von Hand), und die Felder aus #55/#62 kannte niemand.

  * ÜBERLAGERUNG statt Überschreiben: der Dialog schreibt nach
    `config/agents_einstellungen.json`; `config.load_agents_full()` legt sie
    über agents.yaml. Die handgepflegte Datei bleibt byte-gleich.
  * Jedes Feld kennt seine HERKUNFT: "dashboard" (hier gesetzt), "yaml"
    (aus der Datei) oder "standard" (nirgends gesetzt). Ein Feld lässt sich
    bewusst leeren (Wert None überlagert die Datei) oder zurücksetzen (die
    Überlagerung fällt weg, die Datei gilt wieder).
  * Geprüft wird serverseitig und streng — jeder Wert hier landet später in
    einer Remote-Shell bzw. auf der Kommandozeile von Claude Code.
  * VERLAUF: jede Änderung als Version (Zeit, Feld, alt → neu) in
    `agents_einstellungen.verlauf.jsonl`, mit dem Stand davor — „zurückrollen"
    stellt ihn wieder her und ist selbst wieder eine Version.

Wann etwas greift, steht bei `WIRKT`: die MCP-Tool-Allowlist ohne Neustart
(der MCP-Dienst liest sie laufend), alles andere ab dem nächsten Automatik-
Lauf — der Manager startet den Watcher dafür sanft neu.
"""
from __future__ import annotations

import fcntl
import json
import threading
from datetime import datetime
from typing import Any

from app import config, mcp_scope
from app.rollen import EFFORT_STUFEN, MODEL_RE

VERLAUF = config.DATA_CONFIG_DIR / "agents_einstellungen.verlauf.jsonl"
_SPERRE = threading.Lock()
PERMISSION_MODI = ("plan", "default", "acceptEdits", "bypassPermissions")
MAX_LISTE = 100

# feld -> Beschreibung. `art` bestimmt Prüfung und Eingabefeld, `gruppe` den
# Abschnitt im Dialog, `standard` was gilt, wenn nirgends etwas gesetzt ist.
SCHEMA: dict[str, dict[str, Any]] = {
    "description": {"gruppe": "allgemein", "art": "text", "max": 300},
    "workdir": {"gruppe": "allgemein", "art": "pfad"},
    # F14: Claude-Konto (CLAUDE_CONFIG_DIR) für Automatik, Leitstand und die
    # Projekt-Terminals dieses Agenten; Optionen = Kontenliste (app/konten.py)
    "konto": {"gruppe": "allgemein", "art": "konto", "standard": "konto1"},
    "model": {"gruppe": "modell", "art": "modell"},
    "fallback_model": {"gruppe": "modell", "art": "modell"},
    "model_nachlauf": {"gruppe": "modell", "art": "modell"},
    "modelle_erlaubt": {"gruppe": "modell", "art": "modell_liste"},
    "effort": {"gruppe": "modell", "art": "wahl", "optionen": list(EFFORT_STUFEN)},
    "effort_nachlauf": {"gruppe": "modell", "art": "wahl", "optionen": list(EFFORT_STUFEN)},
    "effort_erlaubt": {"gruppe": "modell", "art": "wahl_liste", "optionen": list(EFFORT_STUFEN)},
    # Issue #75: Modell + Stufe auch in ~/.claude/settings.json der Maschine
    # schreiben — gilt dann für Sitzungen, die der Mensch selbst startet.
    "profil_auf_maschine": {"gruppe": "modell", "art": "bool", "standard": False},
    "permission_mode": {"gruppe": "rechte", "art": "wahl", "optionen": list(PERMISSION_MODI)},
    "allowed_tools": {"gruppe": "rechte", "art": "tool_liste"},
    "disallowed_tools": {"gruppe": "rechte", "art": "tool_liste"},
    "tools": {"gruppe": "rechte", "art": "mcp_tools"},
    # Issue #78: Subagenten sperren / nur die Bibliothek / frei — und ein
    # festes (günstiges) Modell für alle Subagenten dieser Maschine
    "subagenten": {"gruppe": "rechte", "art": "segment",
                   "optionen": ["aus", "bibliothek", "frei"]},
    "subagenten_modell": {"gruppe": "rechte", "art": "modell"},
    "automatik_timeout": {"gruppe": "automatik", "art": "ganzzahl", "min": 60, "standard": 7200},
    "automatik_leerlauf": {"gruppe": "automatik", "art": "ganzzahl", "min": 0, "standard": 900},
    "resume": {"gruppe": "automatik", "art": "bool", "standard": True},
    "resume_max_pause": {"gruppe": "automatik", "art": "ganzzahl", "min": 1, "standard": 43200},
    "resume_max_kontext": {"gruppe": "automatik", "art": "ganzzahl", "min": 1},
    "resume_kalt_minuten": {"gruppe": "automatik", "art": "ganzzahl", "min": 0, "standard": 60},
    "resume_kompakt_ab": {"gruppe": "automatik", "art": "ganzzahl", "min": 0, "standard": 200000},
    "project_fallback": {"gruppe": "automatik", "art": "wahl", "optionen": ["basis"]},
    "max_kosten_tag": {"gruppe": "kosten", "art": "betrag"},
    "max_kosten_lauf": {"gruppe": "kosten", "art": "betrag"},
    "max_kosten_lauf_modus": {"gruppe": "kosten", "art": "wahl",
                              "optionen": ["warnen", "stoppen"], "standard": "warnen"},
    # Issue #74: Verbrauch der interaktiven Sitzungen (OpenTelemetry). „aus"
    # verwirft, was die Maschine meldet; eingerichtet wird per Knopf im Dialog.
    "verbrauchsmeldung": {"gruppe": "kosten", "art": "bool", "standard": True},
    # Issue #81: frische Sitzung im Handbetrieb (Inbox-Wache bzw. Zustellung in
    # die Terminal-Sitzung) — ab Kontext/Alter, bei neuem Vorgang ab Kontext;
    # nie, solange ein Mensch in der Ruhezeit getippt hat
    "frisch": {"gruppe": "handbetrieb", "art": "bool", "standard": True},
    "frisch_kontext": {"gruppe": "handbetrieb", "art": "ganzzahl", "min": 10000, "standard": 300000},
    "frisch_alter_h": {"gruppe": "handbetrieb", "art": "ganzzahl", "min": 1, "standard": 24},
    "frisch_vorgang_ab": {"gruppe": "handbetrieb", "art": "ganzzahl", "min": 0, "standard": 150000},
    "frisch_ruhe_min": {"gruppe": "handbetrieb", "art": "ganzzahl", "min": 0, "standard": 15},
}
assert set(SCHEMA) <= config.OVERLAY_FELDER, "SCHEMA-Feld fehlt in config.OVERLAY_FELDER"

# Wann eine Änderung greift — der Dialog sagt es dazu, statt es zu verschweigen.
#   sofort   der MCP-Dienst liest die Allowlist laufend neu (kein Neustart)
#   lauf     ab dem nächsten Automatik-Lauf (Watcher wird sanft neu gestartet)
#   anzeige  nur Beschriftung
WIRKT = {feld: "lauf" for feld in SCHEMA}
WIRKT.update(tools="sofort", description="anzeige",
             max_kosten_tag="sofort", max_kosten_lauf="sofort",
             profil_auf_maschine="maschine", verbrauchsmeldung="sofort",
             # die Inbox-Wache fragt bei jedem Start nach (session_status)
             frisch="sofort", frisch_kontext="sofort", frisch_alter_h="sofort",
             frisch_vorgang_ab="sofort", frisch_ruhe_min="sofort")


class EinstellungFehler(ValueError):
    """Ungültiger Wert — mit Klartext für den Dialog."""


def _leer(wert: Any) -> bool:
    return wert is None or (isinstance(wert, str) and not wert.strip())


def _liste(wert: Any) -> list[str]:
    if isinstance(wert, str):
        return _tools_liste(wert)
    if isinstance(wert, (list, tuple)):
        return [str(x).strip() for x in wert if str(x).strip()]
    raise EinstellungFehler("erwartet wird eine Liste")


def _tools_liste(text: str) -> list[str]:
    """Komma-Split mit Klammertiefe — wie `_tools_liste` im Watcher:
    `Bash(echo a,b)` ist EIN Muster."""
    teile, tiefe, akt = [], 0, ""
    for zeichen in text or "":
        if zeichen == "," and tiefe == 0:
            if akt.strip():
                teile.append(akt.strip())
            akt = ""
            continue
        akt += zeichen
        if zeichen == "(":
            tiefe += 1
        elif zeichen == ")":
            tiefe = max(0, tiefe - 1)
    if akt.strip():
        teile.append(akt.strip())
    return teile


def _tool_muster(muster: str) -> str:
    """Ein Werkzeug-Muster wie `Bash(git *)` oder `Read`. Der Watcher reicht
    die Liste als EIN Komma-Argument weiter — ein Komma außerhalb der Klammern
    oder unausgeglichene Klammern zerlegten sie in Unsinn."""
    if len(muster) > 200 or any(ord(z) < 32 for z in muster):
        raise EinstellungFehler(f"Werkzeug-Muster ungültig: {muster[:40]!r}")
    tiefe = 0
    for zeichen in muster:
        if zeichen == "(":
            tiefe += 1
        elif zeichen == ")":
            tiefe -= 1
            if tiefe < 0:
                break
        elif zeichen == "," and tiefe == 0:
            raise EinstellungFehler(f"Komma außerhalb der Klammern: {muster!r}")
    if tiefe != 0:
        raise EinstellungFehler(f"Klammern passen nicht: {muster!r}")
    return muster


def pruefe(feld: str, wert: Any) -> Any:
    """Wert für `feld` prüfen und in seine gespeicherte Form bringen.
    None/leer = „bewusst nicht gesetzt". Wirft EinstellungFehler mit Klartext."""
    if feld not in SCHEMA:
        raise EinstellungFehler(f"{feld}: dieses Feld lässt sich hier nicht einstellen")
    spez = SCHEMA[feld]
    art = spez["art"]
    try:
        if art in ("modell_liste", "wahl_liste", "tool_liste", "mcp_tools"):
            if wert is None:
                return None
            liste = _liste(wert)
            if len(liste) > MAX_LISTE:
                raise EinstellungFehler(f"höchstens {MAX_LISTE} Einträge")
            if art == "modell_liste":
                for m in liste:
                    if not MODEL_RE.fullmatch(m):
                        raise EinstellungFehler(f"kein Modellname: {m!r}")
            elif art == "wahl_liste":
                fremd = [x for x in liste if x not in spez["optionen"]]
                if fremd:
                    raise EinstellungFehler(
                        f"unbekannt: {', '.join(fremd)} — möglich: {', '.join(spez['optionen'])}")
            elif art == "tool_liste":
                liste = [_tool_muster(m) for m in liste]
            else:  # mcp_tools
                fremd = sorted(set(liste) - mcp_scope.KNOWN_TOOLS)
                if fremd:
                    raise EinstellungFehler(f"unbekannte MCP-Tools: {', '.join(fremd)}")
            return list(dict.fromkeys(liste))  # ohne Doppelte, Reihenfolge bleibt
        if art == "bool":
            if wert is None:
                return None
            if isinstance(wert, bool):
                return wert
            raise EinstellungFehler("erwartet wird an oder aus")
        if _leer(wert):
            return None
        if art == "text":
            text = " ".join(str(wert).split())
            if len(text) > spez.get("max", 300):
                raise EinstellungFehler(f"höchstens {spez.get('max', 300)} Zeichen")
            return text
        if art == "pfad":
            pfad = str(wert).strip()
            if len(pfad) > 400 or any(ord(z) < 32 for z in pfad):
                raise EinstellungFehler("kein gültiger Pfad")
            return pfad
        if art == "konto":
            from app import konten
            kennung = str(wert).strip()
            if konten.hole(kennung) is None:
                namen = ", ".join(f"{k['id']} ({k['name']})" for k in konten.lade())
                raise EinstellungFehler(f"unbekanntes Konto — möglich: {namen}")
            return kennung
        if art == "modell":
            name = str(wert).strip()
            if not MODEL_RE.fullmatch(name):
                raise EinstellungFehler(
                    "kein Modellname (Alias wie sonnet/opus/haiku oder die volle Modell-ID)")
            return name
        if art in ("wahl", "segment"):
            wahl = str(wert).strip()
            if wahl not in spez["optionen"]:
                raise EinstellungFehler(f"möglich: {', '.join(spez['optionen'])}")
            return wahl
        if art == "ganzzahl":
            if isinstance(wert, bool):
                raise ValueError
            zahl = int(float(wert))
            if zahl != float(wert) or zahl < spez.get("min", 0):
                raise EinstellungFehler(f"ganze Zahl ab {spez.get('min', 0)}")
            return zahl
        if art == "betrag":
            if isinstance(wert, bool):
                raise ValueError
            betrag = float(wert)
            if not (0 <= betrag < 1e9):
                raise EinstellungFehler("Betrag in US-Dollar, 0 oder größer")
            return round(betrag, 2) or None   # 0 = keine Grenze
    except EinstellungFehler as exc:
        raise EinstellungFehler(f"{feld}: {exc}") from None
    except (TypeError, ValueError, OverflowError):
        raise EinstellungFehler(f"{feld}: {wert!r} ist kein gültiger Wert") from None
    raise EinstellungFehler(f"{feld}: unbekannte Art {art}")


def _anzeige(feld: str, wert: Any) -> Any:
    """Einen yaml-Wert so zeigen, wie der Dialog ihn bearbeiten würde —
    nachsichtig: was die Prüfung nicht besteht, erscheint roh."""
    try:
        return pruefe(feld, wert)
    except EinstellungFehler:
        return wert


def _roh_agent(name: str) -> dict[str, Any] | None:
    return next((a for a in config.load_agents_full(mit_overlay=False)
                 if a.get("name") == name), None)


def _yaml_wert(agent: dict[str, Any], feld: str) -> Any:
    conn = agent.get("connection") or {}
    return agent.get(feld) if agent.get(feld) is not None else conn.get(feld)


def stand(name: str) -> dict[str, Any] | None:
    """Alle einstellbaren Felder eines Agenten mit Wert und Herkunft —
    oder None, wenn es den Agenten in keiner Konfigurationsdatei gibt."""
    from app import konten
    agent = _roh_agent(name)
    if agent is None:
        return None
    overlay = config.lade_agenten_overlay().get(name, {})
    felder = {}
    for feld, spez in SCHEMA.items():
        aus_datei = _yaml_wert(agent, feld)
        if feld in overlay:
            wert, quelle = overlay[feld], "dashboard"
        elif aus_datei is not None:
            wert, quelle = _anzeige(feld, aus_datei), "yaml"
        else:
            wert, quelle = None, "standard"
        felder[feld] = {"wert": wert, "quelle": quelle,
                        "yaml": _anzeige(feld, aus_datei) if aus_datei is not None else None,
                        "wirkt": WIRKT[feld]}
    return {"agent": name, "quelle_agent": agent.get("source", "yaml"),
            "typ": (agent.get("connection") or {}).get("type"),
            "felder": felder,
            "schema": {f: {k: v for k, v in s.items()} for f, s in SCHEMA.items()},
            "mcp_tools": sorted(mcp_scope.KNOWN_TOOLS),
            "konten": [konten.kurz(k) for k in konten.lade()]}


def _lies_datei() -> dict[str, Any]:
    try:
        daten = json.loads(config.AGENTS_EINSTELLUNGEN.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        daten = {}
    if not isinstance(daten, dict):
        daten = {}
    if not isinstance(daten.get("agents"), dict):
        daten["agents"] = {}
    daten["version"] = int(daten.get("version") or 0)
    return daten


class _Dateisperre:
    """Schreibzugriffe serialisieren — über Threads (Lock) und Prozesse (flock)."""

    def __enter__(self):
        _SPERRE.acquire()
        config.DATA_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        self._f = open(config.DATA_CONFIG_DIR / ".agents_einstellungen.lock", "w")
        fcntl.flock(self._f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *_exc):
        try:
            fcntl.flock(self._f, fcntl.LOCK_UN)
            self._f.close()
        finally:
            _SPERRE.release()


def _schreibe(name: str, neu: dict[str, Any], hinweis: str = "",
              wer: str = "dashboard") -> dict[str, Any] | None:
    """Überlagerung eines Agenten ersetzen und die Version festhalten.
    → der Verlaufseintrag, oder None wenn sich nichts geändert hat.
    Muss unter `_Dateisperre` laufen."""
    daten = _lies_datei()
    alt = {f: w for f, w in (daten["agents"].get(name) or {}).items() if f in SCHEMA}
    if alt == neu:
        return None
    agent = _roh_agent(name) or {}

    def wirksam(overlay: dict[str, Any], feld: str) -> Any:
        if feld in overlay:
            return overlay[feld]
        aus_datei = _yaml_wert(agent, feld)
        return _anzeige(feld, aus_datei) if aus_datei is not None else None

    aenderungen = []
    for feld in SCHEMA:
        if (feld in alt) == (feld in neu) and alt.get(feld) == neu.get(feld):
            continue
        aenderungen.append({
            "feld": feld, "alt": wirksam(alt, feld), "neu": wirksam(neu, feld),
            # zurückgesetzt = die Überlagerung fiel weg, die Datei gilt wieder
            "zurueckgesetzt": feld in alt and feld not in neu})
    daten["version"] += 1
    if neu:
        daten["agents"][name] = neu
    else:
        daten["agents"].pop(name, None)
    eintrag = {"version": daten["version"],
               "zeit": datetime.now().astimezone().isoformat(timespec="seconds"),
               "agent": name, "wer": wer, "aenderungen": aenderungen,
               "vorher": alt, "nachher": neu}
    if hinweis:
        eintrag["hinweis"] = hinweis
    # Erst der Verlauf, dann die Datei: bricht es dazwischen ab, steht eine
    # Version zu viel im Verlauf — nie eine Änderung ohne Spur.
    with open(VERLAUF, "a", encoding="utf-8") as f:
        f.write(json.dumps(eintrag, ensure_ascii=False, separators=(",", ":")) + "\n")
    config._atomic_write_text(
        config.AGENTS_EINSTELLUNGEN, json.dumps(daten, ensure_ascii=False, indent=2))
    return eintrag


def aendere(name: str, setzen: dict[str, Any] | None = None,
            zuruecksetzen: list[str] | None = None,
            wer: str = "dashboard") -> dict[str, Any]:
    """Felder setzen (`setzen`: feld → Wert, None = bewusst leeren) und/oder
    auf den Dateistand zurücksetzen. Alles oder nichts: ist EIN Wert ungültig,
    wird nichts gespeichert. → {"version": Eintrag | None, "stand": …}"""
    if _roh_agent(name) is None:
        raise EinstellungFehler(f"Agent '{name}' steht in keiner Konfigurationsdatei")
    fehler, geprueft = [], {}
    for feld, wert in (setzen or {}).items():
        try:
            geprueft[feld] = pruefe(feld, wert)
        except EinstellungFehler as exc:
            fehler.append(str(exc))
    for feld in zuruecksetzen or []:
        if feld not in SCHEMA:
            fehler.append(f"{feld}: dieses Feld lässt sich hier nicht einstellen")
    if fehler:
        raise EinstellungFehler("; ".join(fehler))
    with _Dateisperre():
        neu = {f: w for f, w in (_lies_datei()["agents"].get(name) or {}).items()
               if f in SCHEMA}
        neu.update(geprueft)
        for feld in zuruecksetzen or []:
            neu.pop(feld, None)
        eintrag = _schreibe(name, neu, wer=wer)
    return {"version": eintrag, "stand": stand(name)}


def verlauf(name: str, limit: int = 50) -> list[dict[str, Any]]:
    """Versionen eines Agenten, neueste zuerst."""
    aus: list[dict[str, Any]] = []
    try:
        zeilen = VERLAUF.read_text(encoding="utf-8").splitlines()
    except OSError:
        return aus
    for zeile in zeilen:
        try:
            e = json.loads(zeile)
        except json.JSONDecodeError:
            continue
        if isinstance(e, dict) and e.get("agent") == name:
            aus.append(e)
    aus.reverse()
    return aus[:max(1, int(limit))]


def rolle_zurueck(name: str, version: int, wer: str = "dashboard") -> dict[str, Any]:
    """Den Stand VOR der genannten Version wiederherstellen — selbst wieder
    eine Version, damit auch das Zurückrollen im Verlauf steht."""
    ziel = next((e for e in verlauf(name, 10 ** 6) if e.get("version") == int(version)), None)
    if ziel is None:
        raise EinstellungFehler(f"Version {version} gibt es für {name} nicht")
    vorher = {f: w for f, w in (ziel.get("vorher") or {}).items() if f in SCHEMA}
    with _Dateisperre():
        eintrag = _schreibe(name, vorher, wer=wer,
                            hinweis=f"zurückgerollt auf den Stand vor Version {version}")
    return {"version": eintrag, "stand": stand(name)}


def vergiss(name: str) -> None:
    """Überlagerung eines gelöschten Agenten entfernen — sonst erbte eine
    später gleich benannte andere Maschine dessen Rechte und Modell."""
    with _Dateisperre():
        if name in _lies_datei()["agents"]:
            _schreibe(name, {}, hinweis="Verbindung gelöscht")
