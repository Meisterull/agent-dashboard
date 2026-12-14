"""Claude-Konten je Agent und Projekt (F14, per /ausfragen abgenommen 14.12.2026).

Claude Code liest Anmeldung, Einstellungen und Verlauf aus `~/.claude` — mit
`CLAUDE_CONFIG_DIR` aus einem anderen Verzeichnis. Ein zweites Abo-Konto ist
damit nur ein zweites Verzeichnis (auf dem Server: Alias `claude2` =
`~/.claude-zweit`). Dieses Modul hält die LISTE der Konten und liefert, was
die Startpfade brauchen:

  * Kontenliste global für alle Maschinen, maschinenverwaltet in
    DATA_CONFIG_DIR/konten.json. „konto1" ist fest `~/.claude` (Claude Codes
    eigener Standard, dafür wird KEINE Variable gesetzt) und nicht löschbar;
    vorbelegt ist dazu „Konto 2" = `~/.claude-zweit`. Beliebig viele weitere.
  * Ein Agent wählt sein Konto im Dialog „Agent bearbeiten" (Feld `konto`,
    Überlagerung wie #73); ein Projekt-Terminal kann es überschreiben (Feld
    `konto` in projekte.yaml, leer = wie der Agent). Nichts gesetzt = konto1,
    also genau das Verhalten vor F14.
  * Verzeichnisse nur EINE Ebene unter `~` und nur aus sicheren Zeichen — sie
    landen in einer Remote-Shell (`"$HOME/<name>"`) und im Watcher.
  * Ist das gewählte Konto auf der Maschine nicht eingerichtet, startet nichts
    heimlich mit konto1: Automatik, Leitstand und Projekt-Terminal melden es
    mit Verweis auf den Einrichtungs-Assistenten.

Bewusst NICHT (Entscheidung 14.12.2026): kein automatischer Wechsel bei
erreichtem Limit, keine Limit-Erkennung — umgestellt wird nur von Hand.

Nur Standardlib.
"""
from __future__ import annotations

import json
import re
import threading
from typing import Any

from app import config

DATEI = config.DATA_CONFIG_DIR / "konten.json"
STANDARD_ID = "konto1"
MAX_KONTEN = 10
FARBEN = ("gelb", "lila", "blau", "gruen", "rot", "grau")
_SPERRE = threading.Lock()

# Eine Ebene unter ~, Name aus sicheren Zeichen, optional mit Punkt davor.
_VERZ_RE = re.compile(r"~/(\.?[A-Za-z0-9][A-Za-z0-9._-]{0,63})")
_ID_RE = re.compile(r"konto[0-9]{1,3}")
_NAME_MAX = 40

VORBELEGUNG: list[dict[str, str]] = [
    {"id": STANDARD_ID, "name": "Konto 1", "verzeichnis": "~/.claude", "farbe": "gelb"},
    {"id": "konto2", "name": "Konto 2", "verzeichnis": "~/.claude-zweit", "farbe": "lila"},
]


class KontoFehler(ValueError):
    """Ungültige Kontenliste oder unbekanntes Konto — mit Klartext."""


def id_ok(wert: Any) -> str | None:
    wert = str(wert or "").strip()
    return wert if _ID_RE.fullmatch(wert) else None


def _ordnername(verzeichnis: str) -> str:
    """`~/.claude-zweit` → `.claude-zweit` (Prüfung vorausgesetzt)."""
    treffer = _VERZ_RE.fullmatch(verzeichnis)
    if not treffer:
        raise KontoFehler(f"Verzeichnis {verzeichnis!r}: erlaubt ist ~/<name> "
                          "(eine Ebene, Buchstaben, Zahlen, . _ -)")
    name = treffer.group(1)
    if name in (".", "..") or name.startswith("..") or name.endswith(".json"):
        raise KontoFehler(f"Verzeichnis {verzeichnis!r} ist nicht erlaubt")
    return name


def _pruefe_eintrag(roh: Any) -> dict[str, str]:
    if not isinstance(roh, dict):
        raise KontoFehler("jedes Konto braucht name und verzeichnis")
    name = " ".join(str(roh.get("name") or "").split())
    if not name or len(name) > _NAME_MAX or any(ord(z) < 32 for z in name):
        raise KontoFehler(f"Kontoname fehlt oder ist länger als {_NAME_MAX} Zeichen")
    verzeichnis = str(roh.get("verzeichnis") or "").strip().rstrip("/")
    _ordnername(verzeichnis)
    farbe = str(roh.get("farbe") or "").strip()
    if farbe not in FARBEN:
        farbe = "grau"
    return {"id": id_ok(roh.get("id")) or "", "name": name,
            "verzeichnis": verzeichnis, "farbe": farbe}


def pruefe_liste(roh: Any) -> list[dict[str, str]]:
    """Ganze Liste prüfen; neue Einträge (ohne id) bekommen die nächste freie
    id. konto1 steht immer vorn und zeigt immer auf ~/.claude."""
    if not isinstance(roh, list):
        raise KontoFehler("Kontenliste muss eine Liste sein")
    if len(roh) > MAX_KONTEN:
        raise KontoFehler(f"höchstens {MAX_KONTEN} Konten")
    eintraege = [_pruefe_eintrag(e) for e in roh]
    erstes = next((e for e in eintraege if e["id"] == STANDARD_ID), None)
    if erstes is None:
        raise KontoFehler("Konto 1 (~/.claude) lässt sich nicht entfernen")
    if erstes["verzeichnis"] != "~/.claude":
        raise KontoFehler("Konto 1 ist Claude Codes Standard ~/.claude — das Verzeichnis bleibt")
    vergeben = {e["id"] for e in eintraege if e["id"]}
    naechste = 2
    namen: set[str] = set()
    verzeichnisse: set[str] = set()
    out = [erstes]
    for e in eintraege:
        if e is erstes:
            continue
        if e["verzeichnis"] == "~/.claude":
            raise KontoFehler("~/.claude gehört schon zu Konto 1")
        if not e["id"] or e["id"] == STANDARD_ID:
            while f"konto{naechste}" in vergeben:
                naechste += 1
            e["id"] = f"konto{naechste}"
            vergeben.add(e["id"])
        out.append(e)
    ids: set[str] = set()
    for e in out:
        if e["id"] in ids:
            raise KontoFehler(f"Konto-Kennung {e['id']} doppelt")
        ids.add(e["id"])
        if e["name"].lower() in namen:
            raise KontoFehler(f"Kontoname „{e['name']}“ doppelt")
        namen.add(e["name"].lower())
        if e["verzeichnis"] in verzeichnisse:
            raise KontoFehler(f"Verzeichnis {e['verzeichnis']} doppelt")
        verzeichnisse.add(e["verzeichnis"])
    return out


def lade() -> list[dict[str, str]]:
    """Die Kontenliste. Fehlt die Datei oder ist sie kaputt, gilt die
    Vorbelegung — ein kaputter Stand darf keinen Start verhindern."""
    try:
        daten = json.loads(DATEI.read_text(encoding="utf-8"))
        return pruefe_liste(daten.get("konten") if isinstance(daten, dict) else daten)
    except (OSError, ValueError, json.JSONDecodeError):
        return [dict(k) for k in VORBELEGUNG]


def hole(konto_id: Any) -> dict[str, str] | None:
    konto_id = id_ok(konto_id)
    return next((k for k in lade() if k["id"] == konto_id), None) if konto_id else None


def benutzt_von(konto_id: str) -> list[str]:
    """Wer dieses Konto eingestellt hat: „agent" bzw. „agent · projekt"."""
    from app import projekte

    wer = []
    for a in config.load_agents_full():
        if id_ok(a.get("konto")) == konto_id:
            wer.append(str(a.get("name")))
    for verbindung, liste in projekte.lade_alle().items():
        for p in liste:
            if p.get("konto") == konto_id:
                wer.append(f"{verbindung} · {p['name']}")
    return wer


def speichere(roh: Any) -> list[dict[str, str]]:
    """Liste ersetzen. Ein Konto, das noch ein Agent oder Projekt nutzt, lässt
    sich nicht entfernen — sonst liefe dort beim nächsten Start ein Fehler."""
    neu = pruefe_liste(roh)
    with _SPERRE:
        alt = {k["id"] for k in lade()}
        for weg in sorted(alt - {k["id"] for k in neu}):
            wer = benutzt_von(weg)
            if wer:
                raise KontoFehler(f"{weg} ist noch eingestellt bei: {', '.join(wer)}")
        config._atomic_write_text(DATEI, json.dumps({"konten": neu}, ensure_ascii=False, indent=2))
    return neu


# --- Was die Startpfade brauchen ---------------------------------------------

def ordner(konto: dict[str, str]) -> str | None:
    """Ordnername unter HOME (`.claude-zweit`) — None für konto1, für das
    KEINE Variable gesetzt wird (Claude Codes eigener Standard)."""
    if konto["id"] == STANDARD_ID:
        return None
    return _ordnername(konto["verzeichnis"])


def shell_pfad(konto: dict[str, str]) -> str | None:
    """`"$HOME/.claude-zweit"` für eine POSIX-Shell — doppelt gequotet, damit
    $HOME aufgelöst wird; der Ordnername ist durch _VERZ_RE ohne Sonderzeichen."""
    name = ordner(konto)
    return f'"$HOME/{name}"' if name else None


def env_praefix(konto: dict[str, str]) -> str:
    """Zuweisungen VOR einem Befehl (`VAR=… claude …`), leer für konto1.
    `OTEL_RESOURCE_ATTRIBUTES` markiert die Verbrauchsmeldung (#74) mit dem
    Konto, damit der Sitzungsverbrauch je Konto getrennt gezählt wird."""
    pfad = shell_pfad(konto)
    if not pfad:
        return ""
    return f"CLAUDE_CONFIG_DIR={pfad} OTEL_RESOURCE_ATTRIBUTES=dashboard.konto={konto['id']} "


def pruef_shell(konto: dict[str, str]) -> str:
    """Shell-Schnipsel: bricht mit Exit 4 und Klartext ab, wenn das Konto auf
    der Maschine nicht eingerichtet ist. Leer für konto1."""
    pfad = shell_pfad(konto)
    if not pfad:
        return ""
    text = (f"Konto „{konto['name']}“ ({konto['verzeichnis']}) ist auf dieser Maschine "
            "nicht eingerichtet — Einrichtungs-Assistent → Konten")
    return f"if [ ! -d {pfad} ]; then printf '%s\\n' {_sh(text)} >&2; exit 4; fi; "


def _sh(text: str) -> str:
    import shlex
    return shlex.quote(text)


def fuer_agent(agent: dict[str, Any] | str | None) -> dict[str, str]:
    """Das Konto eines Agenten (Dict aus load_agents_full oder Name). Nichts
    gesetzt → konto1. Eine unbekannte Kennung (von Hand in agents.yaml) ist
    ein Fehler statt eines stillen Rückfalls."""
    if isinstance(agent, str) or agent is None:
        name = agent
        agent = next((a for a in config.load_agents_full() if a.get("name") == name), None) or {}
    wert = agent.get("konto")
    if wert is None:
        wert = (agent.get("connection") or {}).get("konto")
    if wert in (None, ""):
        return hole(STANDARD_ID) or dict(VORBELEGUNG[0])
    konto = hole(wert)
    if konto is None:
        raise KontoFehler(f"Konto {wert!r} ist unbekannt (Einstellungen → Konten)")
    return konto


def fuer_projekt(agent: dict[str, Any] | str | None, projekt: dict[str, Any]) -> dict[str, str]:
    """Konto eines Projekt-Terminals: eigenes, sonst das des Agenten."""
    if projekt.get("konto"):
        konto = hole(projekt["konto"])
        if konto is None:
            raise KontoFehler(f"Projekt {projekt.get('name')}: Konto "
                              f"{projekt['konto']!r} ist unbekannt")
        return konto
    return fuer_agent(agent)


def kurz(konto: dict[str, str]) -> dict[str, str]:
    """Was das Frontend für das Abzeichen braucht."""
    return {"id": konto["id"], "name": konto["name"], "farbe": konto["farbe"]}
