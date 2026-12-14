"""Agenten-Übersicht „Gesundheit" (Issue #77).

Wer kümmert sich um welches Postfach, und läuft dort alles? Das war nicht
sichtbar: eine Maschine ohne Automatik und ohne Inbox-Wache sammelte wochenlang
Post, ein Watcher-Task hing elf Tage in Arbeit (#69), und ob Claude Code auf
einer Maschine aktuell und angemeldet ist, erfuhr man nur per SSH von Hand.

Je Agent eine Zeile, jede Spalte mit Ampel:

  erreichbar   kurzer SSH-Connect (derselbe Weg wie Datei-Panel und Terminal)
  claude       `claude --version` — gesucht wie `finde_claude` im Watcher,
               verglichen mit der neuesten Version, die das Dashboard kennt
  angemeldet   `claude auth status --json` (nur lesend, mit 2.1.337 geprüft);
               übernommen werden NUR loggedIn/authMethod/subscriptionType/
               loginExpiresAt — keine Mail-Adresse, kein Organisationsname
  mcp          steht der Tunnel (Port auf der Maschine offen), ist der
               Dashboard-MCP in Claude Code registriert
  liest        Automatik (IST-Zustand) / Sitzung (MCP-Aktivität < 5 min) / niemand
  aktivitaet   letzte MCP-Aktivität des Kanals (`.aktiv`)
  post         Inbox je Art + Alter des ältesten Eintrags; `.processing` mit
               Alter und Bearbeiter

Die Fern-Abfrage läuft NUR beim Öffnen der Übersicht und auf Knopfdruck
(kein Dauer-Poll, vgl. #41); ihr letzter Stand liegt in config/gesundheit.json.
Der Postfach-Teil ist lokal und immer frisch.

Hinweis „niemand liest" (Default AUS): offene Post und seit X Stunden liest
niemand → höchstens ein Hinweis je Agent und Tag.

Sitzungen (Issue #82): die Claude-Sitzungen der Maschine, die in den letzten
24 h geschrieben haben — Kontext, Alter, Kompaktierungen, Subagenten. Gelesen
von scripts/inbox_wache.py (`--sitzungen`), das per SSH auf stdin kommt; die
Maschine braucht dafür nur python3. Ampel nach settings.json `sitzung_ampel`;
Push („Sitzung groß") optional, Default aus. Der Knopf „Frische Sitzung"
startet auf der Maschine den Helfer aus #81 (`--frisch --ansage --sofort`).
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from app import config, ereignisse
from app.mailbox import (AGENT_NAME_RE, CLAIM_WATCHER, Mailbox, _lese_ordner,
                         alle_mailboxen, atomic_write_json, zu_frueh)

CACHE = config.DATA_CONFIG_DIR / "gesundheit.json"
_CACHE_LOCK = threading.Lock()  # merke() im Loop, merke_sitzungen() im Thread
SITZUNG_MIN = float(os.environ.get("GESUNDHEIT_SITZUNG_MIN", "5"))
FERN_FRIST = float(os.environ.get("GESUNDHEIT_FERN_FRIST", "25"))
UPDATE_FRIST = 300.0
# ab hier ist „in Arbeit ohne Lebenszeichen" auffällig (wie im Panel, #69)
STILL_AUFFAELLIG_MIN = {"watcher": 30, "sitzung": 24 * 60}
POST_ALT_MIN = 24 * 60

HINWEIS_STANDARD: dict[str, Any] = {"an": False, "stunden": 4, "ohne": [], "pause_bis": {}}

# Issue #82: Ampel der Claude-Sitzungen (Kontext in Tokens, Alter in Stunden)
AMPEL_STANDARD: dict[str, Any] = {"gelb_kontext": 300_000, "gelb_h": 24,
                                  "rot_kontext": 600_000, "rot_h": 72, "push": False}
SITZUNG_FRIST = float(os.environ.get("GESUNDHEIT_SITZUNG_FRIST", "40"))
SITZUNG_MAX = 20                # so viele Sitzungen je Maschine werden gezeigt
WACHE_REMOTE = ".agent-dashboard/inbox_wache.py"


def wache_skript() -> Path | None:
    for wurzel in (Path(__file__).resolve().parents[2], Path("/app")):
        pfad = wurzel / "scripts" / "inbox_wache.py"
        if pfad.is_file():
            return pfad
    return None

# Claude-Binary finden wie `finde_claude` im Watcher: die nicht-interaktive
# SSH-Shell hat ~/.local/bin meist nicht im PATH.
_FINDE = ('CL=""; for c in "$(command -v claude 2>/dev/null)" "$HOME/.local/bin/claude" '
          '"$HOME/.npm-global/bin/claude" "$HOME/bin/claude" /usr/local/bin/claude '
          '/opt/homebrew/bin/claude; do if [ -n "$c" ] && [ -x "$c" ]; then CL="$c"; break; fi; done; ')


def pruef_befehl(mcp_port: int | None) -> str:
    """EINE Shell-Zeile, die alles Nötige liest und nichts ändert. Jede
    Antwort steht in einer eigenen Zeile `@@name=wert`."""
    tunnel = ""
    if mcp_port:
        tunnel = (f'if command -v bash >/dev/null 2>&1; then '
                  f'if bash -c "exec 3<>/dev/tcp/127.0.0.1/{int(mcp_port)}" 2>/dev/null; '
                  f'then echo "@@tunnel=ok"; else echo "@@tunnel=zu"; fi; fi; ')
    return (_FINDE
            + 'echo "@@os=$(uname -s 2>/dev/null)"; echo "@@claude=$CL"; '
            + 'if [ -n "$CL" ]; then echo "@@version=$("$CL" --version 2>/dev/null | head -1)"; '
            + 'echo "@@auth=$("$CL" auth status --json 2>/dev/null | tr -d "\\n\\r")"; fi; '
            + tunnel
            + 'if grep -q "\\"dashboard\\"" "$HOME/.claude.json" 2>/dev/null; then echo "@@mcp=ja"; '
            + 'else echo "@@mcp=nein"; fi; '
            + 'if command -v tmux >/dev/null 2>&1; then echo "@@tmux=ja"; else echo "@@tmux=nein"; fi; '
            # python3 braucht die Maschine für Automatik und Inbox-Wache (Issue #79)
            + 'echo "@@python=$(python3 --version 2>&1 | head -1)"; '
            # weitere Claude-Konten (F14): Ordner, Links, MCP-Eintrag, angemeldet
            + _konten_teil())


def _konten_teil() -> str:
    """Lesender Teil je weiterem Claude-Konto (F14) — leer, wenn es nur
    Konto 1 gibt. Spät importiert: einrichtung importiert gesundheit."""
    try:
        from app import einrichtung, konten
        return "".join(einrichtung._konto_stand_zeile(k) for k in konten.lade() if konten.ordner(k))
    except Exception:  # noqa: BLE001 — die Prüfung darf daran nie scheitern
        return ""


def werte_aus(ausgabe: str) -> dict[str, Any]:
    """Die `@@name=wert`-Zeilen der Prüfung auswerten. Von der Anmeldung
    bleiben nur die vier unverfänglichen Felder — nie Mail oder Organisation."""
    roh = {}
    for zeile in ausgabe.splitlines():
        m = re.match(r"@@([a-z]+)=(.*)$", zeile.strip())
        if m:
            roh[m.group(1)] = m.group(2).strip()
    aus: dict[str, Any] = {"os": roh.get("os") or None,
                           "tmux": {"ja": True, "nein": False}.get(roh.get("tmux")),
                           "mcp_registriert": {"ja": True, "nein": False}.get(roh.get("mcp")),
                           "tunnel": roh.get("tunnel") or None}
    aus["python"] = versions_text(roh.get("python")) if "Python" in (roh.get("python") or "") else None
    aus["claude"] = {"pfad": roh.get("claude") or None,
                     "version": versions_text(roh.get("version"))}
    auth = None
    if roh.get("auth"):
        try:
            d = json.loads(roh["auth"])
            if isinstance(d, dict):
                auth = {"angemeldet": bool(d.get("loggedIn")),
                        "art": str(d.get("authMethod") or "")[:40] or None,
                        "abo": str(d.get("subscriptionType") or "")[:40] or None,
                        "gilt_bis": str(d.get("loginExpiresAt") or "")[:40] or None}
        except json.JSONDecodeError:
            auth = None
    aus["auth"] = auth
    # F14: je weiterem Konto „eingerichtet" (Ordner + Links + MCP) und angemeldet
    from app import einrichtung
    aus["konten"] = {
        kid: {"eingerichtet": bool(k.get("ordner")) and k.get("mcp_eintrag") is True
              and "fehlt" not in k.get("links", {}).values(),
              "angemeldet": k.get("login") is True}
        for kid, k in einrichtung.werte_konten(ausgabe).items()}
    return aus


def versions_text(roh: Any) -> str | None:
    """„2.1.337 (Claude Code)" → „2.1.337"."""
    m = re.search(r"\d+(?:\.\d+){1,3}", str(roh or ""))
    return m.group(0) if m else None


def _version_tupel(v: str | None) -> tuple[int, ...]:
    return tuple(int(t) for t in v.split(".")) if v else ()


# --- lokal: Postfach und wer es liest ---------------------------------------

def _alter_min(env: dict[str, Any], pfad: Path, felder: tuple[str, ...], jetzt: float) -> int:
    for feld in felder:
        try:
            return int((jetzt - datetime.fromisoformat(str(env[feld])).astimezone().timestamp()) // 60)
        except (KeyError, ValueError, TypeError):
            continue
    try:
        return int((jetzt - pfad.stat().st_mtime) // 60)
    except OSError:
        return 0


def postfach(root: str | os.PathLike, name: str, jetzt: float | None = None) -> dict[str, Any]:
    """Offene Post einer Mailbox: je Art gezählt, Alter des Ältesten, und was
    beansprucht „in Arbeit" liegt (mit Bearbeiter und Stille)."""
    jetzt = time.time() if jetzt is None else jetzt
    basis = Path(root) / name / "inbox"
    arten: dict[str, int] = {}
    aeltestes = None
    for pfad, env in (_lese_ordner(basis) if basis.is_dir() else []):
        art = str(env.get("kind", "task"))
        if art == "task" and zu_frueh(env, jetzt):
            continue   # geplant — liegt mit Absicht
        arten[art] = arten.get(art, 0) + 1
        alter = max(0, _alter_min(env, pfad, ("created_at",), jetzt))
        aeltestes = alter if aeltestes is None else max(aeltestes, alter)
    in_arbeit = []
    for pfad, env in (_lese_ordner(basis / ".processing") if basis.is_dir() else []):
        if env.get("kind", "task") != "task":
            continue
        von = "watcher" if env.get("claim_von") == CLAIM_WATCHER else "sitzung"
        in_arbeit.append({
            "id": env.get("id") or env.get("task_id") or pfad.stem, "von": von,
            "wartet_auf_antwort": env.get("status") == "needs_confirm",
            "minuten": max(0, _alter_min(env, pfad, ("zuletzt_aktiv", "claimed_at"), jetzt))})
    return {"arten": arten, "offen": sum(arten.values()),
            "aeltestes_min": aeltestes, "in_arbeit": in_arbeit}


def wer_liest(root: str | os.PathLike, name: str, laufend: set[str]) -> dict[str, Any]:
    """automatik (es läuft wirklich ein Watcher) | sitzung (MCP-Aktivität des
    Kanals in den letzten Minuten — auch die Inbox-Wache zählt) | niemand."""
    try:
        seit = Mailbox(root, name).sekunden_seit_lebenszeichen()
    except (ValueError, OSError):
        seit = None
    aktiv_min = None if seit is None else int(seit // 60)
    if name in laufend:
        wer = "automatik"
    elif seit is not None and seit <= SITZUNG_MIN * 60:
        wer = "sitzung"
    else:
        wer = "niemand"
    return {"wer": wer, "aktiv_min": aktiv_min}


# --- fern: per SSH auf der Maschine nachsehen -------------------------------

async def fern(name: str, mcp_port: int | None) -> dict[str, Any]:
    """Die Maschine fragen — nur lesend. Fehler werden zum Befund, nie zur
    Ausnahme: die Übersicht soll auch zeigen, WAS nicht geht."""
    from app import remote_files
    stempel = datetime.now().astimezone().isoformat(timespec="seconds")
    try:
        async with remote_files._nutze(name) as v:
            aus, abgebrochen, _fehler = await remote_files._fuehre_aus(
                v.conn, pruef_befehl(mcp_port), FERN_FRIST)
    except Exception as exc:  # noqa: BLE001 — Verbindung weg, Schlüssel, Host-Key …
        return {"erreichbar": False, "fehler": str(exc)[:300], "geprueft": stempel}
    befund = werte_aus(aus)
    befund.update(erreichbar=True, geprueft=stempel)
    if abgebrochen:
        befund["fehler"] = f"Prüfung nach {FERN_FRIST:.0f} s abgebrochen"
    if not befund.get("os") and "@@" not in aus:
        befund["fehler"] = "keine POSIX-Shell (z. B. Windows) — Einzelheiten nicht prüfbar"
    return befund


async def claude_update(name: str) -> dict[str, Any]:
    """`claude update` auf der Maschine — nur auf Knopfdruck."""
    from app import remote_files
    befehl = _FINDE + 'if [ -z "$CL" ]; then echo "claude nicht gefunden"; exit 3; fi; "$CL" update 2>&1'
    try:
        async with remote_files._nutze(name) as v:
            ergebnis = await v.conn.run(befehl, check=False, timeout=UPDATE_FRIST)
    except asyncio.TimeoutError:
        return {"ok": False, "ausgabe": f"nach {UPDATE_FRIST:.0f} s abgebrochen"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "ausgabe": f"Maschine nicht erreichbar: {exc}"[:500]}
    text = str(ergebnis.stdout or "") + str(ergebnis.stderr or "")
    return {"ok": ergebnis.exit_status == 0, "ausgabe": text.strip()[-4000:]}


_SITZUNG_FELDER = ("id", "projekt", "start", "alter_h", "geaendert", "still_min", "groesse_mb",
                   "kontext", "modell", "kompaktierungen", "subagenten", "frei")
_SID_RE = re.compile(r"[0-9a-fA-F-]{8,64}")


def sitzungen_auswerten(ausgabe: str) -> list[dict[str, Any]]:
    """JSON aus `inbox_wache.py --sitzungen` → nur die bekannten Felder (der
    Zeitpunkt der letzten Menschen-Eingabe bleibt auf der Maschine)."""
    try:
        roh = json.loads(ausgabe.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise ValueError("Antwort der Maschine nicht lesbar") from None
    liste = roh.get("sitzungen") if isinstance(roh, dict) else None
    if not isinstance(liste, list):
        raise ValueError("Antwort der Maschine nicht lesbar")
    aus = []
    for s in liste[:SITZUNG_MAX]:
        if isinstance(s, dict) and _SID_RE.fullmatch(str(s.get("id") or "")):
            aus.append({f: s.get(f) for f in _SITZUNG_FELDER})
    return aus


async def sitzungen_fern(name: str) -> dict[str, Any]:
    """Claude-Sitzungen der Maschine lesen (Issue #82) — das Skript kommt auf
    stdin, es muss dort nicht installiert sein."""
    from app import remote_files
    stempel = datetime.now().astimezone().isoformat(timespec="seconds")
    skript = wache_skript()
    if skript is None:
        return {"fehler": "scripts/inbox_wache.py fehlt im Dashboard", "geprueft": stempel}
    try:
        async with remote_files._nutze(name) as v:
            erg = await v.conn.run("python3 - --sitzungen --stunden 24", check=False,
                                   input=skript.read_text(encoding="utf-8"),
                                   timeout=SITZUNG_FRIST)
    except asyncio.TimeoutError:
        return {"fehler": f"nach {SITZUNG_FRIST:.0f} s abgebrochen", "geprueft": stempel}
    except Exception as exc:  # noqa: BLE001
        return {"fehler": f"Maschine nicht erreichbar: {exc}"[:300], "geprueft": stempel}
    if erg.exit_status != 0:
        text = str(erg.stderr or erg.stdout or "").strip()
        return {"fehler": ("python3 fehlt auf der Maschine" if erg.exit_status == 127
                           else f"Sitzungen nicht lesbar: {text[-200:]}"), "geprueft": stempel}
    try:
        return {"liste": sitzungen_auswerten(str(erg.stdout or "")), "geprueft": stempel}
    except ValueError as exc:
        return {"fehler": str(exc), "geprueft": stempel}


def ampel_einstellung(settings: dict[str, Any] | None) -> dict[str, Any]:
    roh = (settings or {}).get("sitzung_ampel")
    aus = dict(AMPEL_STANDARD)
    if isinstance(roh, dict):
        aus.update({k: v for k, v in roh.items() if k in AMPEL_STANDARD and v is not None})
    return aus


def sitzung_ampel(s: dict[str, Any], einst: dict[str, Any]) -> str:
    k = int(s.get("kontext") or 0)
    h = float(s.get("alter_h") or 0)
    if k >= float(einst["rot_kontext"]) or h >= float(einst["rot_h"]):
        return "rot"
    if k >= float(einst["gelb_kontext"]) or h >= float(einst["gelb_h"]):
        return "gelb"
    return "gruen"


def merke_sitzungen(name: str, stand: dict[str, Any]) -> None:
    """Nur den Sitzungs-Teil des gemerkten Befunds ersetzen."""
    with _CACHE_LOCK:
        daten = _lade_cache()
        eintrag = dict(daten.get(name) or {})
        eintrag["sitzungen"] = stand
        daten[name] = eintrag
        try:
            config.DATA_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            atomic_write_json(CACHE, daten)
        except OSError:
            pass


async def frisch_starten(name: str, sitzung: str) -> dict[str, Any]:
    """Knopf „Frische Sitzung" (Issue #82 → #81): Helfer auf der Maschine
    abgelöst starten. Vorher prüfen, ob es das tmux-Fenster gibt — sonst
    sagt der Knopf gleich, warum es nicht geht."""
    from app import einrichtung, remote_files
    if not _SID_RE.fullmatch(sitzung or ""):
        return {"ok": False, "grund": "ungültige Sitzungs-ID"}
    try:
        await einrichtung.inbox_wache(name)        # aktuelles Skript hinlegen
    except einrichtung.EinrichtungFehler as exc:
        return {"ok": False, "grund": str(exc)}
    basis = f'python3 "$HOME/{WACHE_REMOTE}" --frisch --sitzung {sitzung}'
    try:
        async with remote_files._nutze(name) as v:
            pruef = await v.conn.run(basis + " --pruefen", check=False, timeout=20)
            try:
                befund = json.loads(str(pruef.stdout or "").strip().splitlines()[-1])
            except (ValueError, IndexError):
                return {"ok": False, "grund": "Prüfung auf der Maschine gescheitert: "
                        + str(pruef.stderr or pruef.stdout or "")[-200:]}
            if not befund.get("ok"):
                return {"ok": False, "grund": befund.get("grund") or "geht nicht"}
            await v.conn.run(
                f'nohup setsid {basis} --ansage --ruhe-min 0 --grund "auf Wunsch aus dem '
                f'Dashboard" >/dev/null 2>&1 < /dev/null &', check=False, timeout=20)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "grund": f"Maschine nicht erreichbar: {exc}"[:300]}
    return {"ok": True, "grund": "Helfer gestartet — sobald die Sitzung frei ist, sichert sie "
            "ihren Stand, dann folgt /clear."}


def sitzung_hinweise(root: str | os.PathLike, name: str, stand: dict[str, Any],
                     settings: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Push „Sitzung groß" (Default aus): je Sitzung höchstens einmal je
    Stufe (gelb/rot) ein Ereignis der Schwere warnung."""
    einst = ampel_einstellung(settings)
    if not einst.get("push") or not (Path(root) / name).is_dir():
        return []
    box = Mailbox(root, name)
    marke = box.base / ".sitzung_gross.json"
    aus = []
    with box._lock():
        try:
            gemeldet = json.loads(marke.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            gemeldet = {}
        if not isinstance(gemeldet, dict):
            gemeldet = {}
        for s in stand.get("liste") or []:
            stufe = sitzung_ampel(s, einst)
            if stufe == "gruen" or gemeldet.get(s["id"]) in (stufe, "rot"):
                continue
            gemeldet[s["id"]] = stufe
            aus.append(s | {"stufe": stufe})
        if aus:
            gemeldet = dict(list(gemeldet.items())[-200:])
            try:
                atomic_write_json(marke, gemeldet)
            except OSError:
                pass
    geschrieben = []
    for s in aus:
        geschrieben.append(ereignisse.schreibe(
            root, name, "sitzung_gross",
            f"Claude-Sitzung {s['id'][:8]} groß: Kontext {int(s.get('kontext') or 0) // 1000}k, "
            f"{float(s.get('alter_h') or 0):.0f} h alt, {s.get('kompaktierungen') or 0} Kompaktierungen",
            schwere="warnung", sitzung=s["id"], kontext=s.get("kontext"), stufe=s["stufe"]))
    return geschrieben


# --- Stand der letzten Fern-Abfrage -----------------------------------------

def _lade_cache() -> dict[str, Any]:
    try:
        daten = json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return {}
    return daten if isinstance(daten, dict) else {}


def merke(name: str, befund: dict[str, Any]) -> None:
    with _CACHE_LOCK:
        daten = _lade_cache()
        daten[name] = befund
        try:
            config.DATA_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            atomic_write_json(CACHE, daten)
        except OSError:
            pass


# --- Ampeln und Zeilen ------------------------------------------------------

def _ampeln(zeile: dict[str, Any], neueste: str | None,
            einst: dict[str, Any] | None = None) -> dict[str, str]:
    f = zeile.get("fern") or {}
    ssh = zeile["typ"] == "ssh"
    a: dict[str, str] = {}
    a["erreichbar"] = ("grau" if not ssh or not f else "gruen" if f.get("erreichbar") else "rot")
    version = (f.get("claude") or {}).get("version")
    if not ssh or not f.get("erreichbar"):
        a["claude"] = a["angemeldet"] = "grau"
    else:
        a["claude"] = ("rot" if not (f.get("claude") or {}).get("pfad") else
                       "grau" if not version else
                       "gruen" if _version_tupel(version) >= _version_tupel(neueste) else "gelb")
        auth = f.get("auth")
        if not auth:
            a["angemeldet"] = "grau"
        elif not auth["angemeldet"]:
            a["angemeldet"] = "rot"
        else:
            a["angemeldet"] = "gruen"
            try:
                bis = datetime.fromisoformat(str(auth["gilt_bis"]).replace("Z", "+00:00"))
                if bis - datetime.now(bis.tzinfo) < timedelta(days=3):
                    a["angemeldet"] = "gelb"
            except (ValueError, TypeError):
                pass
    if zeile["typ"] == "token":
        a["mcp"] = "gruen" if zeile.get("mcp_port") else "rot"
    elif not ssh or not f.get("erreichbar"):
        a["mcp"] = "grau"
    else:
        a["mcp"] = ("rot" if f.get("tunnel") == "zu" else
                    "gelb" if f.get("mcp_registriert") is False or not f.get("tunnel") else "gruen")
    post = zeile["post"]
    liest = zeile["liest"]["wer"]
    a["liest"] = "gruen" if liest != "niemand" else ("rot" if post["offen"] else "gelb")
    a["aktivitaet"] = "grau"
    haengt = any(not t["wartet_auf_antwort"]
                 and t["minuten"] >= STILL_AUFFAELLIG_MIN.get(t["von"], POST_ALT_MIN)
                 for t in post["in_arbeit"])
    a["post"] = ("rot" if haengt or (post["aeltestes_min"] or 0) >= POST_ALT_MIN else
                 "gelb" if post["offen"] or post["in_arbeit"] else "gruen")
    # Issue #82: die größte bzw. älteste Sitzung bestimmt die Farbe
    liste = ((f.get("sitzungen") or {}).get("liste") or []) if ssh else []
    stufen = [sitzung_ampel(s, einst or AMPEL_STANDARD) for s in liste]
    a["sitzung"] = ("grau" if not stufen else "rot" if "rot" in stufen else
                    "gelb" if "gelb" in stufen else "gruen")
    return a


def zeilen(root: str | os.PathLike, laufend: set[str],
           port_map: dict[str, int] | None = None) -> list[dict[str, Any]]:
    """Eine Zeile je Agent: konfigurierte Agenten und reine Postfächer (z. B.
    orchestrator). Fern-Befunde kommen aus dem letzten Stand."""
    port_map = port_map or {}
    cache = _lade_cache()
    agenten = {a["name"]: a for a in config.load_agents_full() if a.get("name")}
    namen = list(agenten) + [b.agent for b in alle_mailboxen(root) if b.agent not in agenten]
    aus = []
    for name in namen:
        if not AGENT_NAME_RE.fullmatch(name):
            continue
        agent = agenten.get(name)
        conn = (agent or {}).get("connection") or {}
        typ = conn.get("type") if agent else "postfach"
        zeile = {"agent": name, "typ": typ or "postfach",
                 "mcp_port": port_map.get(name),
                 "remote_port": conn.get("mcp_port") if typ == "ssh" else None,
                 "post": postfach(root, name), "liest": wer_liest(root, name, laufend),
                 "fern": cache.get(name) if typ == "ssh" else None}
        aus.append(zeile)
    versionen = [((z.get("fern") or {}).get("claude") or {}).get("version") for z in aus]
    neueste = max((v for v in versionen if v), key=_version_tupel, default=None)
    einst = ampel_einstellung(config.load_settings())
    for z in aus:
        z["ampel"] = _ampeln(z, neueste, einst)
        for s in (((z.get("fern") or {}).get("sitzungen") or {}).get("liste") or []):
            s["ampel"] = sitzung_ampel(s, einst)
    return aus


async def pruefe_fern(namen: list[str], port_fuer: dict[str, int | None]) -> None:
    """Die genannten SSH-Maschinen nebeneinander abfragen und merken."""
    async def eine(name: str) -> None:
        befund, sitz = await asyncio.gather(fern(name, port_fuer.get(name)), sitzungen_fern(name))
        if befund.get("erreichbar"):
            befund["sitzungen"] = sitz
        merke(name, befund)
    await asyncio.gather(*(eine(n) for n in namen), return_exceptions=True)


# --- Hinweis „niemand liest" ------------------------------------------------

def hinweis_einstellung(settings: dict[str, Any] | None) -> dict[str, Any]:
    roh = (settings or {}).get("niemand_liest")
    aus = dict(HINWEIS_STANDARD)
    if isinstance(roh, dict):
        aus.update({k: v for k, v in roh.items() if k in HINWEIS_STANDARD and v is not None})
    return aus


def pruefe_hinweis(root: str | os.PathLike, name: str, settings: dict[str, Any] | None,
                   laufend: set[str], jetzt: datetime | None = None) -> dict[str, Any] | None:
    """Offene Post, und seit `stunden` liest niemand → EIN Ereignis `niemand`
    je Agent und Tag (sonst None). Default aus."""
    einst = hinweis_einstellung(settings)
    jetzt = jetzt or datetime.now().astimezone()
    if not einst.get("an") or name in (einst.get("ohne") or []):
        return None
    for schluessel in (name, "*"):
        try:
            bis = (einst.get("pause_bis") or {}).get(schluessel)
            if bis and datetime.fromisoformat(str(bis)).astimezone() > jetzt:
                return None
        except ValueError:
            continue
    if not (Path(root) / name / "inbox").is_dir():
        return None
    liest = wer_liest(root, name, laufend)
    if liest["wer"] != "niemand":
        return None
    post = postfach(root, name, jetzt.timestamp())
    grenze = max(1.0, float(einst.get("stunden") or 4)) * 60
    still = liest["aktiv_min"]
    if not post["offen"] or (post["aeltestes_min"] or 0) < grenze \
            or (still is not None and still < grenze):
        return None
    box = Mailbox(root, name)
    marke = box.base / ".niemand.json"
    heute = jetzt.date().isoformat()
    with box._lock():
        try:
            if json.loads(marke.read_text(encoding="utf-8")).get("tag") == heute:
                return None
        except (OSError, json.JSONDecodeError, AttributeError):
            pass
        try:
            atomic_write_json(marke, {"tag": heute})
        except OSError:
            pass
    arten = ", ".join(f"{n}× {art}" for art, n in sorted(post["arten"].items()))
    tage = (post["aeltestes_min"] or 0) // 1440
    alt = f"{tage} Tage" if tage >= 2 else f"{(post['aeltestes_min'] or 0) // 60} h"
    return ereignisse.schreibe(
        root, name, "niemand",
        f"{post['offen']} offene Einträge ({arten}), der älteste seit {alt} — "
        f"das Postfach liest gerade niemand",
        schwere="warnung", offen=post["offen"], aeltestes_min=post["aeltestes_min"])
