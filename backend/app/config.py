"""Editierbare Settings + Agenten-Verbindungen.

Settings liegen in DATA_CONFIG_DIR/settings.json (beschreibbar, vom Dashboard
gepflegt). SSH-Verbindungen kommen aus agents.yaml — Credentials werden NIE
ans Frontend gegeben, nur Name/Host/User/Modus.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any


def _atomic_write_text(path: Path, text: str) -> None:
    """Datei atomar ersetzen (tmp + fsync + replace) — Muster aus der Mailbox."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


DATA_CONFIG_DIR = Path(os.environ.get("DATA_CONFIG_DIR", "/workspace/config"))
SETTINGS_PATH = DATA_CONFIG_DIR / "settings.json"
AGENTS_YAML = DATA_CONFIG_DIR / "agents.yaml"
# Über das Dashboard angelegte Verbindungen — getrennt von der handgepflegten
# agents.yaml, damit deren Kommentare/Struktur nie maschinell zerschrieben werden.
AGENTS_UI_YAML = DATA_CONFIG_DIR / "agents_ui.yaml"
# Private Keys der UI-Verbindungen (Container-intern, 0600).
KEYS_DIR = Path(os.environ.get("WORKSPACE_DIR", "/workspace")) / "keys"

# Nicht-geheime UI-Settings. API-Keys/Tokens bleiben in .env / Secrets.
DEFAULT_SETTINGS: dict[str, Any] = {
    "language": "de",
    # Leer = Env-Default (OLLAMA_MODEL / ORCH_MODEL). Gesetzt = Live-Override
    # des Orchestrator-Modells über das Dashboard.
    "orch_model": "",
    # Externe Fenster im Workspace (z. B. noVNC): [{"name": …, "url": …}].
    # url = "IP:Port[/pfad]" (läuft über den nginx-Proxy /ext/, auch WebSocket)
    # oder eine volle https://-URL, die direkt eingebettet wird.
    "external_windows": [],
    # Automatikmodus (Issue #12): GEWÜNSCHTER Zustand je Agent ({name: true})
    # plus globaler Not-Aus. Gepflegt über /api/automatik, nicht das
    # Settings-Formular; app/auto_watcher.py stellt ihn nach Neustarts wieder her.
    "automatik": {},
    "automatik_notaus": False,
    # Worauf die Automatik außer Tasks reagiert, je Agent ({name: ["message",
    # "response", "question"]}) — gewinnt gegen agents.yaml `automatik_weckt`
    # (Issue #65). Gepflegt über /api/automatik/{name}/weckt.
    "automatik_weckt": {},
    # Freigaben der Automatik über das Dashboard (Issue #56, app/freigaben.py):
    # {name: {an, timeout, immer: [Muster], nie: [Muster]}}. Gepflegt über
    # /api/freigaben (Dialog im Agenten-Panel).
    "freigaben": {},
    # Tagesbericht je Agent (Issue #63, app/tagesbericht.py) — Default AUS.
    # {an, push, zeit, tage, woechentlich, nur_wenn_etwas, ohne, pause_bis}
    "tagesbericht": {},
    # Hinweis auf liegende Tasks im Handbetrieb (Issue #59, app/liegezeit.py):
    # {an, schwelle_min, still_min, von, bis, tage, ohne, agents, pause_bis}.
    # Fehlende Felder = Standard aus liegezeit.STANDARD.
    "liegezeit": {},
    # Hinweis „niemand liest" (Issue #77, app/gesundheit.py): {an, stunden,
    # ohne, pause_bis} — Default AUS, dann nur Anzeige in der Übersicht.
    "niemand_liest": {},
    # Ampel der Claude-Sitzungen je Maschine (Issue #82, app/gesundheit.py):
    # {gelb_kontext, gelb_h, rot_kontext, rot_h, push} — Push Default AUS.
    "sitzung_ampel": {},
    # Push für Erinnerungen an den Menschen (Issue #70, app/erinnerungen.py):
    # {an, ohne: [Agenten], pause_bis}. Default AN; das Banner bleibt immer.
    "erinnerung_push": {},
    # Einmal-Lauf (Issue #59): Automatik nur für die liegenden Tasks an —
    # der Manager schaltet sie wieder aus, sobald nichts mehr zu tun ist.
    "automatik_einmal": {},
    # Zustellung der Automatik (Issue #67, app/zustellung.py): {agent: {sitzung:
    # bool, push: bool}} — Tasks in die laufende Terminal-Sitzung tippen.
    "zustellung": {},
    # Geheimnisse (Issue #64): je Agent zusätzlich als ~/.agent-dashboard/env
    # (0600) für interaktive Sitzungen ablegen? {name: true}. Die Werte selbst
    # liegen verschlüsselt in keys/geheimnisse.json, nie hier.
    "geheimnisse_env_datei": {},
    # Verbrauchszähler (Paket St.3): Tokens je Agent im rollierenden
    # 5-h-Fenster, ab denen der Zähler sich färbt und der Planer GEPLANTE
    # Tasks des Agenten pausiert. 0 = aus. Eine selbst gewählte Bremse —
    # die echten Abo-Limits sind headless nicht abfragbar.
    "verbrauch_schwelle_5h": 0,
    # Austausch-Ordner je Maschine (app/austausch.py): {name: {ordner, pfad}}.
    # Wer hier steht, empfängt Dateien anderer Maschinen unter
    # <ordner>/von-<absender>/. Gepflegt über /api/austausch (Datei-Panel 📥),
    # nicht das Settings-Formular — wie die Automatik-Schalter.
    "austausch": {},
    # Container-Fenster (Issue #49, app/container.py): {name: {docker, proxmox}}.
    # Gepflegt über /api/container/{name}/schalter (Verbindungen-Dialog).
    "container": {},
    # Leitstand (Issue #80 B, app/leitstand.py): {maschine, workdir, port,
    # post}. Gepflegt über /api/leitstand (prüft die Maschine und schaltet
    # die Freigaben des Orchestrators ein), nicht über das Settings-Formular.
    "leitstand": {},
    # Status der Projekt-Terminals (27.12.2026, app/projektstatus.py): Push,
    # wenn Claude auf den Menschen wartet oder nach langer Arbeit fertig ist.
    # {push: bool} — Default AN.
    "projektstatus": {},
    # Schnellbefehle (⚡ in der Tastenleiste, 27.12.2026): [{text, senden}].
    # Leer = Vorgabe aus dem Frontend (schnellbefehle.js).
    "schnellbefehle": [],
    # Meldungen in Runden (27.12.2026, app/runden.py): {runde_min, ruhe_von, ruhe_bis}
    "meldungen": {},
}

# Editierbare Felder (Whitelist) — verhindert, dass das UI beliebige Keys setzt.
ALLOWED_KEYS = set(DEFAULT_SETTINGS)


def load_settings() -> dict[str, Any]:
    settings = dict(DEFAULT_SETTINGS)
    if SETTINGS_PATH.exists():
        try:
            settings.update(json.loads(SETTINGS_PATH.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError):
            pass
    return settings


def save_settings(patch: dict[str, Any]) -> dict[str, Any]:
    settings = load_settings()
    for key, value in patch.items():
        if key in ALLOWED_KEYS:
            settings[key] = value
    DATA_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    # Atomar schreiben wie die Mailbox: hier stehen auch die Automatik-Schalter
    # und der Not-Aus. Ein Crash mitten im Schreiben hinterließe kaputtes JSON,
    # load_settings fiele still auf die Defaults zurück — der Not-Aus wäre weg.
    _atomic_write_text(
        SETTINGS_PATH, json.dumps(settings, ensure_ascii=False, indent=2)
    )
    return settings


# --- Externe Fenster (nginx-Proxy /ext/) ----------------------------------
# Der Proxy erlaubt nginx-seitig JEDE private IPv4. Was er ausliefert, läuft
# unter der Origin des Dashboards und könnte dessen API mit dem Session-Cookie
# bedienen — deshalb prüft /api/auth/verify zusätzlich gegen diese Liste.
_EXT_ZIEL_RE = re.compile(r"^(\d{1,3}(?:\.\d{1,3}){3}):(\d{1,5})(?:/|$)")


def erlaubte_ext_ziele(settings: dict[str, Any] | None = None) -> set[str]:
    """`ip:port` aller eingetragenen externen Fenster (ohne volle https-URLs)."""
    ziele: set[str] = set()
    for fenster in (settings or load_settings()).get("external_windows") or []:
        roh = str((fenster or {}).get("url") or "").strip()
        if not roh or roh.lower().startswith("https://"):
            continue  # volle https-URLs landen direkt im iframe, nicht über /ext/
        m = _EXT_ZIEL_RE.match(re.sub(r"^http://", "", roh, flags=re.IGNORECASE))
        if m:
            ziele.add(f"{m.group(1)}:{m.group(2)}")
    return ziele


def ist_erlaubtes_ext_ziel(ziel: str | None) -> bool:
    """Darf der /ext/-Proxy dieses `ip:port` ansprechen?

    `ziel` kommt als Header X-Ext-Ziel aus den nginx-Captures — also aus der
    NORMALISIERTEN URI und damit aus genau dem Wert, den proxy_pass benutzt.
    Die URI selbst zu zerlegen wäre falsch: nginx normalisiert `..`-Segmente
    vor dem Location-Matching, `$request_uri` kann also ein anderes (erlaubtes)
    Ziel vortäuschen als das, was am Ende wirklich angesprochen wird.
    """
    if not ziel or not _EXT_ZIEL_RE.match(ziel):
        return False
    return ziel in erlaubte_ext_ziele()


class ConfigFehler(ValueError):
    """Konfigurationsdatei lässt sich nicht sicher fortschreiben."""


def _yaml_agents(path: Path, streng: bool = False) -> list[dict[str, Any]]:
    """Agenten-Liste einer YAML-Datei. Lesend tolerant: kaputt → [] (N6:
    auch eine Liste statt eines Mappings oder Einträge, die keine Mappings
    sind — sonst 500 in allen Verbindungs-Routen). `streng` zum Schreiben
    (Bug-Hunt M22): eine kaputte Datei wirft, statt beim Speichern als leer
    zu gelten und alle anderen Verbindungen zu überschreiben."""
    if not path.exists():
        return []
    try:
        import yaml  # PyYAML; nur hier importiert, damit fehlend nicht alles bricht

        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception as exc:
        if streng:
            raise ConfigFehler(f"{path.name} nicht lesbar ({exc}) — bitte zuerst "
                               "von Hand reparieren") from exc
        return []
    liste = data.get("agents") if isinstance(data, dict) else None
    kaputt = (not isinstance(data, dict)
              or not isinstance(liste, (list, type(None)))
              or any(not isinstance(a, dict) for a in liste or []))
    if kaputt and streng:
        # Auch `agents: "text"` und Einträge ohne Mapping: beim Speichern
        # gingen sie sonst still verloren (Bug-Hunt 14.12., Nachtrag zu M22)
        raise ConfigFehler(f"{path.name}: unerwarteter Aufbau (erwartet: agents: "
                           "[Liste von Einträgen]) — bitte zuerst von Hand reparieren")
    if not isinstance(liste, list):
        return []
    return [a for a in liste if isinstance(a, dict)]


# --- Agenten-Einstellungen aus dem Dashboard (Issue #73) --------------------
# Eine eigene, maschinell gepflegte Datei, die ÜBER agents.yaml gelegt wird —
# die handgepflegte Datei mit ihren Kommentaren fasst das Dashboard nie an.
# Prüfung, Verlauf und Zurückrollen wohnen in app/agent_einstellungen.py;
# hier steht nur das Lesen und Überlagern, damit JEDER Leser von
# load_agents_full() (Automatik, MCP-Kanäle, Tunnel) dieselbe Sicht hat.
AGENTS_EINSTELLUNGEN = DATA_CONFIG_DIR / "agents_einstellungen.json"
# Nur diese Felder darf die Überlagerung setzen. Verbindungsdaten (host, user,
# key_file, Ports, token …) gehören NICHT dazu — sonst ließe sich über den
# Dialog umlenken, wohin ein Agent verbunden wird.
OVERLAY_FELDER = frozenset({
    "description", "workdir", "konto",
    "model", "fallback_model", "model_nachlauf", "modelle_erlaubt",
    "effort", "effort_nachlauf", "effort_erlaubt",
    "profil_auf_maschine",
    "permission_mode", "allowed_tools", "disallowed_tools", "tools",
    "subagenten", "subagenten_modell",
    "automatik_timeout", "automatik_leerlauf", "project_fallback",
    "resume", "resume_max_pause", "resume_max_kontext",
    "resume_kalt_minuten", "resume_kompakt_ab",
    "max_kosten_tag", "max_kosten_lauf", "max_kosten_lauf_modus",
    "verbrauchsmeldung",
    "frisch", "frisch_kontext", "frisch_alter_h", "frisch_vorgang_ab", "frisch_ruhe_min",
})


def lade_agenten_overlay() -> dict[str, dict[str, Any]]:
    """{agent: {feld: wert}} aus der Überlagerungsdatei; kaputt/fehlend = {}."""
    try:
        daten = json.loads(AGENTS_EINSTELLUNGEN.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return {}
    agenten = daten.get("agents") if isinstance(daten, dict) else None
    if not isinstance(agenten, dict):
        return {}
    return {str(name): {f: w for f, w in felder.items() if f in OVERLAY_FELDER}
            for name, felder in agenten.items() if isinstance(felder, dict)}


def load_agents_full(mit_overlay: bool = True) -> list[dict[str, Any]]:
    """Alle Agenten OHNE Gast-Verbindungen (25.12.2026, app/benutzer.py):
    eine Gast-Verbindung ist kein Agent — kein MCP-Kanal, kein Tunnel, keine
    Automatik, keine Gesundheit, kein Empfänger für send_task. Wer sie
    braucht (SSH/SFTP, Verbindungsliste), nimmt load_agents_mit_gaesten."""
    return [a for a in load_agents_mit_gaesten(mit_overlay) if not a.get("gast")]


def load_agents_mit_gaesten(mit_overlay: bool = True) -> list[dict[str, Any]]:
    """Alle Agenten (agents.yaml + agents_ui.yaml) inkl. Verbindungsdaten.

    Nur serverseitig verwenden — enthält key_file-Pfade. agents.yaml gewinnt
    bei Namenskonflikten. Jeder Eintrag bekommt `source`: "yaml" | "ui".

    Darüber liegen die Einstellungen aus dem Dashboard (Issue #73): ein dort
    gesetztes Feld steht am Agenten selbst und wird aus `connection` entfernt
    — viele Leser sehen erst am Agenten und dann in der connection nach, ein
    dort stehender yaml-Wert schlüge sonst wieder durch, sobald das Dashboard
    das Feld bewusst LEERT (None). `overlay` nennt die überlagerten Felder;
    `mit_overlay=False` liefert den reinen Dateistand.
    """
    agents = []
    names = set()
    for source, path in (("yaml", AGENTS_YAML), ("ui", AGENTS_UI_YAML)):
        for a in _yaml_agents(path):
            if a.get("name") and a["name"] not in names:
                names.add(a["name"])
                agents.append({**a, "source": source})
    if not mit_overlay:
        return agents
    overlay = lade_agenten_overlay()
    for a in agents:
        felder = overlay.get(a["name"])
        if not felder:
            continue
        conn = dict(a.get("connection") or {})
        for feld, wert in felder.items():
            conn.pop(feld, None)
            a[feld] = wert
        a["connection"] = conn
        a["overlay"] = sorted(felder)
    return agents


def agent_connection(name: str) -> dict[str, Any] | None:
    """Vollständige Verbindungsdaten (inkl. Key-Datei) für einen Agenten —
    auch für Gast-Verbindungen (Terminal + SFTP brauchen sie)."""
    for a in load_agents_full():
        if a.get("name") == name:
            return a.get("connection", {}) or {}
    for a in load_agents_mit_gaesten():
        if a.get("name") == name and a.get("gast"):
            return a.get("connection", {}) or {}
    return None


def load_connections() -> list[dict[str, Any]]:
    """SSH-Verbindungen fürs Frontend — ohne Credentials. Gast-Verbindungen
    stehen mit `gast: true` dabei (der Admin richtet dort das Konto ein)."""
    out = []
    for agent in load_agents_mit_gaesten():
        conn = agent.get("connection", {}) or {}
        out.append(
            {
                "name": agent.get("name"),
                "description": agent.get("description"),
                "host": conn.get("host"),
                "port": conn.get("port", 22),
                "user": conn.get("user"),
                "mode": agent.get("mode"),
                "source": agent.get("source", "yaml"),
                # ssh | token — der Verbindungen-Dialog zeigt Token-Maschinen
                # ohne Host/Benutzer (Issue #79)
                "typ": conn.get("type"),
                "gast": bool(agent.get("gast")),
            }
        )
    return out


def add_ui_connection(
    name: str, host: str, port: int, user: str, key_file: str, description: str = "",
    hostkey_bestaetigen: bool = False, gast: bool = False,
) -> None:
    """Verbindung in agents_ui.yaml eintragen (maschinenverwaltete Datei).

    `hostkey_bestaetigen` (Issue #79): der Host-Key wird nicht beim ersten
    Kontakt still gemerkt, sondern erst nach der Bestätigung im Assistenten."""
    import yaml

    agents = _yaml_agents(AGENTS_UI_YAML, streng=True)
    verbindung = {
        "type": "ssh",
        "host": host,
        "port": port,
        "user": user,
        "auth": "key",
        "key_file": key_file,
    }
    if hostkey_bestaetigen:
        verbindung["hostkey"] = "bestaetigen"
    agents.append(
        {
            "name": name,
            "description": description or f"über das Dashboard angelegt",
            # role/mode wertet derzeit niemand aus (Review N) — sie bleiben
            # als informative Felder im YAML (Vorwärtskompatibilität).
            "role": "worker",
            "mode": "mailbox",
            "connection": verbindung,
            # Gast-Verbindung (25.12.2026): nur Terminal/SFTP, kein Agent
            **({"gast": True} if gast else {}),
        }
    )
    DATA_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(
        AGENTS_UI_YAML,
        "# Vom Dashboard verwaltete Verbindungen — NICHT von Hand editieren,\n"
        "# handgepflegte Einträge gehören in agents.yaml.\n"
        + yaml.safe_dump({"agents": agents}, allow_unicode=True, sort_keys=False),
    )


def add_ui_token_connection(name: str, token_file: str, description: str = "") -> None:
    """Token-Maschine in agents_ui.yaml eintragen (Issue #79): ein Gerät, das
    sich selbst über HTTPS meldet (Windows-Notebook, Rechner hinter NAT)."""
    import yaml

    agents = _yaml_agents(AGENTS_UI_YAML, streng=True)
    agents.append({
        "name": name,
        "description": description or "meldet sich selbst über HTTPS (über das Dashboard angelegt)",
        "role": "worker", "mode": "mailbox",
        "connection": {"type": "token", "token_file": token_file},
    })
    DATA_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(
        AGENTS_UI_YAML,
        "# Vom Dashboard verwaltete Verbindungen — NICHT von Hand editieren,\n"
        "# handgepflegte Einträge gehören in agents.yaml.\n"
        + yaml.safe_dump({"agents": agents}, allow_unicode=True, sort_keys=False),
    )


def setze_ui_mcp_port(name: str, port: int) -> bool:
    """`mcp_port` einer UI-verwalteten SSH-Verbindung ändern (Issue #79: der
    Standardport 9000 ist auf der Maschine belegt). False = keine solche
    Verbindung in agents_ui.yaml (handgepflegte bleiben tabu)."""
    import yaml

    agents = _yaml_agents(AGENTS_UI_YAML, streng=True)
    ziel = next((a for a in agents if a.get("name") == name
                 and (a.get("connection") or {}).get("type") == "ssh"), None)
    if ziel is None:
        return False
    ziel["connection"]["mcp_port"] = int(port)
    _atomic_write_text(
        AGENTS_UI_YAML,
        "# Vom Dashboard verwaltete Verbindungen — NICHT von Hand editieren,\n"
        "# handgepflegte Einträge gehören in agents.yaml.\n"
        + yaml.safe_dump({"agents": agents}, allow_unicode=True, sort_keys=False),
    )
    return True


def remove_ui_connection(name: str) -> dict[str, Any] | None:
    """UI-verwaltete Verbindung entfernen; liefert den entfernten Eintrag."""
    import yaml

    agents = _yaml_agents(AGENTS_UI_YAML, streng=True)
    removed = next((a for a in agents if a.get("name") == name), None)
    if removed is None:
        return None
    agents = [a for a in agents if a.get("name") != name]
    _atomic_write_text(
        AGENTS_UI_YAML,
        "# Vom Dashboard verwaltete Verbindungen — NICHT von Hand editieren,\n"
        "# handgepflegte Einträge gehören in agents.yaml.\n"
        + yaml.safe_dump({"agents": agents}, allow_unicode=True, sort_keys=False),
    )
    return removed
