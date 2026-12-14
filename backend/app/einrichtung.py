"""Neue Maschine per Assistent einrichten (Issue #79).

Die Einrichtung einer Maschine brauchte viele Handschritte außerhalb des
Dashboards: Schlüssel kopieren, Host-Key prüfen, MCP registrieren, Skills und
Inbox-Wache hinlegen, eine Probe — und ob am Ende alles stimmt, sah man
nirgends. Dieser Assistent geht die Schritte der Reihe nach durch:

  1 verbindung   Schlüssel + der EINE Befehl, den der Mensch auf der Maschine
                 ausführt (authorized_keys) — wie bisher
  2 hostkey      Fingerabdruck des Servers zeigen und bewusst bestätigen
  3 pruefungen   per SSH: Betriebssystem, python3, Claude Code (Version,
                 angemeldet?), tmux — was fehlt, mit dem passenden Befehl
  4 mcp          Dashboard-MCP in Claude Code registrieren, Skills hinlegen,
                 Tunnel prüfen (der Kanal im Dashboard entsteht von selbst, #73)
  5 extras       Inbox-Wache (Skript + Skill), Verbrauchsmeldung (#74) …
  6 probe        Testnachricht an die Maschine — beantwortet?

Jeder Schritt ist IDEMPOTENT und einzeln wiederholbar („Einrichtung prüfen /
reparieren"): er sieht erst nach und ändert nur, was nicht schon stimmt.
Token-Maschinen (Windows, hinter NAT) erreicht das Dashboard nicht — für sie
gibt es einen Token und die Anleitung zum Eintragen.
"""
from __future__ import annotations

import json
import os
import secrets
from datetime import datetime
from pathlib import Path
from typing import Any

from app import config, gesundheit, profil
from app.mailbox import ORCHESTRATOR, Mailbox, _lese_ordner, atomic_write_json

WACHE_REMOTE = ".agent-dashboard/inbox_wache.py"
PROBE_DATEI = ".einrichtung_probe.json"
MCP_NAME = "dashboard"


class EinrichtungFehler(Exception):
    """Klartext für den Assistenten."""


def _agent(name: str) -> dict[str, Any]:
    agent = next((a for a in config.load_agents_full() if a.get("name") == name), None)
    if agent is None:
        raise EinrichtungFehler(f"Verbindung '{name}' gibt es nicht.")
    return agent


def _repo_ordner(unter: str) -> Path | None:
    """`skills/`, `scripts/` neben dem laufenden Code (im Container /app,
    weil backend/ dort unter /app liegt) — erst danach der feste Pfad."""
    for kandidat in (Path(__file__).resolve().parents[2] / unter, Path("/app") / unter):
        if kandidat.is_dir():
            return kandidat
    return None


def _wache_skript() -> Path | None:
    for wurzel in (Path(__file__).resolve().parents[2], Path("/app")):
        pfad = wurzel / "scripts" / "inbox_wache.py"
        if pfad.is_file():
            return pfad
    return None


def setup_befehl(public_key: str) -> str:
    """Der eine Befehl, den der Mensch auf der Maschine ausführt."""
    return ("mkdir -p ~/.ssh && chmod 700 ~/.ssh && "
            f"echo '{public_key}' >> ~/.ssh/authorized_keys && "
            "chmod 600 ~/.ssh/authorized_keys")


# --- Schritt 1: Verbindung ---------------------------------------------------

def verbindung(name: str) -> dict[str, Any]:
    agent = _agent(name)
    conn = agent.get("connection") or {}
    typ = conn.get("type")
    aus: dict[str, Any] = {"name": name, "typ": typ, "quelle": agent.get("source", "yaml"),
                           "host": conn.get("host"), "port": int(conn.get("port", 22) or 22),
                           "user": conn.get("user"), "mcp_port": int(conn.get("mcp_port") or 9000)}
    if typ == "ssh":
        pub = config.KEYS_DIR / f"{name}_key.pub"
        key_file = conn.get("key_file")
        aus["schluessel"] = bool(key_file and Path(str(key_file)).exists())
        if pub.exists():
            aus["public_key"] = pub.read_text(encoding="utf-8").strip()
            aus["setup_befehl"] = setup_befehl(aus["public_key"])
        aus["ok"] = bool(aus["host"] and aus["schluessel"])
    else:
        aus["ok"] = typ == "token"
    return aus


# --- Schritt 2: Host-Key -----------------------------------------------------

def _gemerkter_key(muster: str):
    """Der in known_hosts für `muster` gepinnte Schlüssel (oder None)."""
    import asyncssh
    from app import ssh_connect
    if not ssh_connect.KNOWN_HOSTS.exists():
        return None
    for zeile in ssh_connect.KNOWN_HOSTS.read_text(encoding="utf-8").splitlines():
        teile = zeile.strip().split(None, 1)
        if len(teile) == 2 and not teile[0].startswith("#") and muster in teile[0].split(","):
            try:
                return asyncssh.import_public_key(teile[1])
            except Exception:  # noqa: BLE001 — kaputte Zeile: wie nicht vorhanden
                return None
    return None


async def hostkey(name: str) -> dict[str, Any]:
    """Fingerabdruck holen, OHNE ihm zu vertrauen, und mit dem gemerkten
    vergleichen: bestaetigt | neu | geaendert."""
    import asyncio

    import asyncssh
    from app import ssh_connect
    conn = _agent(name).get("connection") or {}
    if conn.get("type") != "ssh" or not conn.get("host"):
        raise EinrichtungFehler("Keine SSH-Verbindung — für Token-Maschinen gibt es keinen Host-Key.")
    host, port = conn["host"], int(conn.get("port", 22) or 22)
    try:
        key = await asyncio.wait_for(asyncssh.get_server_host_key(host, port),
                                     ssh_connect.CONNECT_TIMEOUT)
    except Exception as exc:  # noqa: BLE001
        raise EinrichtungFehler(f"{host}:{port} ist nicht erreichbar: {exc}") from exc
    if key is None:
        raise EinrichtungFehler(f"{host}:{port} hat keinen Host-Key geliefert.")
    muster = ssh_connect._host_pattern(host, port)
    gemerkt = _gemerkter_key(muster)
    finger = key.get_fingerprint()
    if gemerkt is None:
        zustand = "neu"
    elif gemerkt.get_fingerprint() == finger:
        zustand = "bestaetigt"
    else:
        zustand = "geaendert"
    return {"host": muster, "fingerabdruck": finger, "art": key.get_algorithm(),
            "zustand": zustand,
            "gemerkt": gemerkt.get_fingerprint() if gemerkt is not None else None,
            "ok": zustand == "bestaetigt",
            # so prüft der Mensch ihn auf der Maschine selbst nach
            "vergleich_befehl": "for f in /etc/ssh/ssh_host_*_key.pub; do ssh-keygen -lf \"$f\"; done"}


async def hostkey_bestaetigen(name: str, fingerabdruck: str, ersetzen: bool = False) -> dict[str, Any]:
    """Den Fingerabdruck, den der Mensch gesehen hat, merken. Hat sich der
    Schlüssel seit dem Anzeigen geändert, wird NICHT bestätigt; ein schon
    gemerkter anderer Schlüssel wird nur mit `ersetzen` überschrieben."""
    import asyncio

    import asyncssh
    from app import ssh_connect
    conn = _agent(name).get("connection") or {}
    host, port = conn.get("host"), int(conn.get("port", 22) or 22)
    try:
        key = await asyncio.wait_for(asyncssh.get_server_host_key(host, port),
                                     ssh_connect.CONNECT_TIMEOUT)
    except Exception as exc:  # noqa: BLE001
        raise EinrichtungFehler(f"{host}:{port} ist nicht erreichbar: {exc}") from exc
    if key is None or key.get_fingerprint() != fingerabdruck:
        raise EinrichtungFehler("Der Host-Key ist ein anderer als der angezeigte — bitte neu ansehen.")
    muster = ssh_connect._host_pattern(host, port)
    gemerkt = _gemerkter_key(muster)
    if gemerkt is not None and gemerkt.get_fingerprint() == fingerabdruck:
        return {"zustand": "bestaetigt", "geaendert": False, "ok": True}
    if gemerkt is not None and not ersetzen:
        raise EinrichtungFehler(
            "Für diesen Rechner ist ein ANDERER Host-Key gemerkt. Nur ersetzen, wenn der Rechner "
            "wirklich neu aufgesetzt wurde.")
    ssh_connect.KNOWN_HOSTS.parent.mkdir(parents=True, exist_ok=True)
    zeilen = (ssh_connect.KNOWN_HOSTS.read_text(encoding="utf-8").splitlines()
              if ssh_connect.KNOWN_HOSTS.exists() else [])
    bleiben = [z for z in zeilen
               if not (z.strip() and not z.startswith("#") and muster in z.split()[0].split(","))]
    bleiben.append(f"{muster} {key.export_public_key().decode().strip()}")
    config._atomic_write_text(ssh_connect.KNOWN_HOSTS, "\n".join(bleiben) + "\n")
    return {"zustand": "bestaetigt", "geaendert": True, "ok": True}


# --- Schritt 3: Prüfungen auf der Maschine -----------------------------------

def hinweise(befund: dict[str, Any]) -> list[dict[str, str]]:
    """Was fehlt — im Klartext, mit dem passenden Befehl."""
    aus = []
    if not befund.get("erreichbar"):
        return [{"was": "Die Maschine ist per SSH nicht erreichbar. Wurde der Einrichtungsbefehl aus "
                        "Schritt 1 dort ausgeführt, und ist der Host-Key bestätigt?",
                 "grund": str(befund.get("fehler") or ""),
                 "befehl": ""}]
    if not befund.get("python"):
        aus.append({"was": "python3 fehlt — die Automatik und die Inbox-Wache brauchen es.",
                    "befehl": "sudo apt install -y python3"})
    claude = befund.get("claude") or {}
    if not claude.get("pfad"):
        aus.append({"was": "Claude Code ist nicht installiert.",
                    "befehl": "curl -fsSL https://claude.ai/install.sh | bash"})
    else:
        auth = befund.get("auth")
        if auth is not None and not auth.get("angemeldet"):
            aus.append({"was": "Claude Code ist nicht angemeldet.",
                        "befehl": "claude auth login"})
    if befund.get("tmux") is False:
        aus.append({"was": "tmux fehlt — Projekt-Terminals laufen dann ohne Dauerhaftigkeit, und "
                           "die Automatik kann nichts in eine laufende Sitzung zustellen.",
                    "befehl": "sudo apt install -y tmux"})
    return aus


async def pruefungen(name: str) -> dict[str, Any]:
    conn = _agent(name).get("connection") or {}
    if conn.get("type") != "ssh":
        raise EinrichtungFehler("Diese Maschine erreicht das Dashboard nicht per SSH.")
    befund = await gesundheit.fern(name, conn.get("mcp_port") or 9000)
    gesundheit.merke(name, befund)
    fehlt = hinweise(befund)
    # tmux ist empfohlen, nicht nötig
    noetig = [h for h in fehlt if "tmux" not in h["was"]]
    return {"befund": befund, "hinweise": fehlt, "ok": bool(befund.get("erreichbar")) and not noetig}


# --- Schritt 4: MCP-Kanal + Skills -------------------------------------------

def _registrierte_url(claude_json: str | None) -> str | None:
    try:
        daten = json.loads(claude_json or "")
    except json.JSONDecodeError:
        return None
    eintrag = (daten.get("mcpServers") or {}).get(MCP_NAME) if isinstance(daten, dict) else None
    return eintrag.get("url") if isinstance(eintrag, dict) else None


async def _skills_hinlegen(sftp) -> list[str]:
    """Skills des Dashboards nach ~/.claude/skills/<name>/SKILL.md — nur was
    fehlt oder anders ist. Fremde Skills bleiben unangetastet."""
    ordner = _repo_ordner("skills")
    geschrieben = []
    for skill in sorted(ordner.iterdir()) if ordner else []:
        quelle = skill / "SKILL.md"
        if not quelle.is_file():
            continue
        text = quelle.read_text(encoding="utf-8")
        ziel = f".claude/skills/{skill.name}/SKILL.md"
        if await profil._lies(sftp, ziel) == text:
            continue
        await sftp.makedirs(f".claude/skills/{skill.name}", exist_ok=True)
        await profil._schreib(sftp, ziel, text)
        geschrieben.append(skill.name)
    return geschrieben


async def mcp(name: str) -> dict[str, Any]:
    """Dashboard-MCP in Claude Code der Maschine registrieren (nur wenn die
    Adresse dort nicht schon stimmt), Skills hinlegen, Tunnel prüfen."""
    from app import remote_files
    conn = _agent(name).get("connection") or {}
    if conn.get("type") != "ssh":
        raise EinrichtungFehler("Diese Maschine erreicht das Dashboard nicht per SSH.")
    port = int(conn.get("mcp_port") or 9000)
    url = f"http://127.0.0.1:{port}/mcp"
    try:
        async with remote_files._nutze(name) as v:
            vorher = _registrierte_url(await profil._lies(v.sftp, ".claude.json"))
            geaendert = False
            ausgabe = ""
            if vorher != url:
                befehl = (gesundheit._FINDE
                          + 'if [ -z "$CL" ]; then echo "claude nicht gefunden"; exit 3; fi; '
                          + f'"$CL" mcp remove --scope user {MCP_NAME} >/dev/null 2>&1; '
                          + f'"$CL" mcp add --scope user --transport http {MCP_NAME} {url} 2>&1')
                ergebnis = await v.conn.run(befehl, check=False, timeout=60)
                ausgabe = (str(ergebnis.stdout or "") + str(ergebnis.stderr or "")).strip()[-600:]
                if ergebnis.exit_status != 0:
                    return {"ok": False, "url": url, "registriert": False, "ausgabe": ausgabe,
                            "hinweis": "Die Registrierung ist gescheitert — ist Claude Code installiert?"}
                geaendert = True
            skills = await _skills_hinlegen(v.sftp)
            aus, _abgebrochen, _fehler = await remote_files._fuehre_aus(
                v.conn, gesundheit.pruef_befehl(port), gesundheit.FERN_FRIST)
    except EinrichtungFehler:
        raise
    except Exception as exc:  # noqa: BLE001
        raise EinrichtungFehler(f"Maschine nicht erreichbar: {exc}") from exc
    befund = gesundheit.werte_aus(aus)
    # der frische Befund gehört auch in die Gesundheits-Übersicht (#77) —
    # dort soll die Maschine nach der Einrichtung grün stehen
    befund.update(erreichbar=True,
                  geprueft=datetime.now().astimezone().isoformat(timespec="seconds"))
    gesundheit.merke(name, befund)
    tunnel = befund.get("tunnel")
    kanal = kanal_port(name)
    antwort = {"ok": tunnel == "ok", "url": url, "port": port, "registriert": True,
               "geaendert": geaendert, "vorher": vorher, "skills": skills, "tunnel": tunnel,
               "kanal": kanal, "ausgabe": ausgabe}
    if tunnel != "ok":
        antwort["hinweis"] = (
            ("Der Kanal dieser Maschine im Dashboard entsteht gerade (dauert bis zu 20 Sekunden). "
             if kanal is None else "")
            + f"Der Tunnel auf Port {port} steht (noch) nicht. Das Dashboard baut ihn binnen etwa "
              f"einer Minute auf — gleich noch einmal prüfen. Bleibt es dabei, ist der Port auf der "
              f"Maschine vermutlich belegt: dann einen anderen MCP-Port wählen.")
    return antwort


def kanal_port(name: str) -> int | None:
    """Der an diese Maschine gebundene MCP-Port im Dashboard (mcp_scope) —
    None, solange der MCP-Dienst den Kanal noch nicht aufgemacht hat."""
    from app import mcp_scope
    try:
        return mcp_scope.read_port_map().get(name)
    except Exception:  # noqa: BLE001
        return None


def setze_mcp_port(name: str, port: int) -> dict[str, Any]:
    if not 1024 <= int(port) <= 65535:
        raise EinrichtungFehler("Port zwischen 1024 und 65535.")
    if not config.setze_ui_mcp_port(name, int(port)):
        raise EinrichtungFehler(
            "Der MCP-Port lässt sich hier nur für Verbindungen ändern, die im Dashboard angelegt "
            "wurden — bei handgepflegten in agents.yaml (connection.mcp_port).")
    return {"port": int(port)}


# --- Schritt 5: Inbox-Wache --------------------------------------------------

async def _wache_hinlegen(sftp, skript: Path) -> bool:
    """Skript nach ~/.agent-dashboard/ — nur wenn es fehlt oder anders ist.
    Rückgabe: wurde geschrieben?"""
    text = skript.read_text(encoding="utf-8")
    if await profil._lies(sftp, WACHE_REMOTE) == text:
        return False
    await sftp.makedirs(".agent-dashboard", exist_ok=True)
    await profil._schreib(sftp, WACHE_REMOTE, text)
    return True


async def inbox_wache(name: str) -> dict[str, Any]:
    """Skript der Inbox-Wache nach ~/.agent-dashboard/ legen (der Skill kommt
    mit den Skills aus Schritt 4 bzw. wird hier nachgezogen)."""
    from app import remote_files
    skript = _wache_skript()
    if skript is None:
        raise EinrichtungFehler("scripts/inbox_wache.py fehlt im Dashboard.")
    conn = _agent(name).get("connection") or {}
    if conn.get("type") != "ssh":
        raise EinrichtungFehler("Diese Maschine erreicht das Dashboard nicht per SSH — das Skript "
                                "dort von Hand ablegen (scripts/inbox_wache.py aus dem Repo).")
    try:
        async with remote_files.sftp_client(name) as sftp:
            geaendert = await _wache_hinlegen(sftp, skript)
            skills = await _skills_hinlegen(sftp)
    except Exception as exc:  # noqa: BLE001
        raise EinrichtungFehler(f"Maschine nicht erreichbar: {exc}") from exc
    return {"ok": True, "geaendert": geaendert, "skills": skills, "pfad": f"~/{WACHE_REMOTE}",
            "start": "In einer Claude-Code-Sitzung auf der Maschine sagen: „Starte die Inbox-Wache“."}


# --- Schritt 5b: Claude-Konten (F14) ---------------------------------------
#
# Je weiteres Konto ein Verzeichnis unter HOME, wie der Alias claude2 auf dem
# Server: Gedächtnis, Skills, Plugins und Einstellungen VERLINKT auf ~/.claude
# (bewusst geteilt, Entscheidung 14.12.2026), eigene Anmeldung und eigene
# .claude.json (dort der dashboard-MCP-Eintrag). Angemeldet wird von Hand im
# Terminal (`claude auth login`) — das Dashboard öffnet es nur.

KONTO_LINKS = ("projects", "skills", "plugins", "settings.json", "settings.local.json")


def _konto_stand_zeile(konto: dict[str, Any]) -> str:
    """Shell-Schnipsel: Zustand EINES Kontos als @@-Zeilen, nur lesend. Von
    `auth status` geht nur angemeldet ja/nein + Abo-Art zurück, nie Mail
    oder Organisation (wie #77)."""
    from app import konten
    d = konten.shell_pfad(konto)
    links = " ".join(KONTO_LINKS)
    return (
        f'D={d}; echo "@@k={konto["id"]}"; '
        'if [ -d "$D" ]; then echo "@@ordner=1"; else echo "@@ordner=0"; fi; '
        f'for n in {links}; do '
        'if [ -L "$D/$n" ]; then if [ "$(readlink "$D/$n")" = "$HOME/.claude/$n" ]; then s=link; '
        'else s=fremd; fi; elif [ -e "$D/$n" ]; then s=eigen; elif [ -e "$HOME/.claude/$n" ]; '
        'then s=fehlt; else s=nichts; fi; echo "@@l=$n:$s"; done; '
        r'if [ -n "$CL" ] && [ -d "$D" ]; then A="$(CLAUDE_CONFIG_DIR="$D" "$CL" auth status --json '
        r'2>/dev/null | tr -d "\n\r")"; '
        r'''case "$A" in *'"loggedIn":true'*|*'"loggedIn": true'*) echo "@@angemeldet=1";; '''
        r'*) echo "@@angemeldet=0";; esac; '
        r'''echo "@@abo=$(printf "%s" "$A" | sed -n 's/.*"subscriptionType": *"\([A-Za-z_-]*\)".*/\1/p')"; '''
        r'fi; '
        r'''if grep -q '"dashboard"' "$D/.claude.json" 2>/dev/null; then echo "@@kmcp=1"; '''
        r'else echo "@@kmcp=0"; fi; '
    )


def werte_konten(aus: str) -> dict[str, dict[str, Any]]:
    """@@-Zeilen aus _konto_stand_zeile → {konto: {ordner, links, login, abo}}."""
    ergebnis: dict[str, dict[str, Any]] = {}
    akt: dict[str, Any] | None = None
    for zeile in aus.splitlines():
        if not zeile.startswith("@@") or "=" not in zeile:
            continue
        schluessel, _, wert = zeile[2:].partition("=")
        wert = wert.strip()
        if schluessel == "k":
            akt = ergebnis.setdefault(wert, {"ordner": False, "links": {}, "login": None, "abo": ""})
        elif akt is None:
            continue
        elif schluessel == "ordner":
            akt["ordner"] = wert == "1"
        elif schluessel == "l" and ":" in wert:
            name, _, zustand = wert.partition(":")
            if name in KONTO_LINKS:
                akt["links"][name] = zustand
        elif schluessel == "angemeldet":
            akt["login"] = wert == "1"
        elif schluessel == "abo":
            akt["abo"] = wert[:20]
        elif schluessel == "kmcp":
            akt["mcp_eintrag"] = wert == "1"
    return ergebnis


def _mcp_url(name: str) -> str:
    conn = _agent(name).get("connection") or {}
    return f"http://127.0.0.1:{int(conn.get('mcp_port') or 9000)}/mcp"


def _konto_bewerten(konto: dict[str, Any], roh: dict[str, Any], mcp_url_ist: str | None,
                    mcp_url_soll: str) -> dict[str, Any]:
    fehlt = [n for n, z in roh.get("links", {}).items() if z == "fehlt"]
    fremd = [n for n, z in roh.get("links", {}).items() if z in ("fremd", "eigen")]
    bereit = bool(roh.get("ordner")) and not fehlt and mcp_url_ist == mcp_url_soll \
        and roh.get("login") is True
    return {"konto": {k: konto[k] for k in ("id", "name", "verzeichnis", "farbe")},
            "ordner": bool(roh.get("ordner")), "links": roh.get("links", {}),
            "links_fehlen": fehlt, "eigene": fremd,
            "mcp": mcp_url_ist == mcp_url_soll, "mcp_url": mcp_url_ist,
            "login": roh.get("login"), "abo": roh.get("abo") or "", "bereit": bereit}


async def konten_stand(name: str) -> dict[str, Any]:
    """Zustand aller weiteren Konten auf der Maschine — nur lesend."""
    from app import konten, remote_files
    conn = _agent(name).get("connection") or {}
    if conn.get("type") != "ssh":
        raise EinrichtungFehler("Konten richtet das Dashboard nur auf SSH-Maschinen ein.")
    weitere = [k for k in konten.lade() if konten.ordner(k)]
    if not weitere:
        return {"konten": [], "soll_url": _mcp_url(name)}
    zeile = gesundheit._FINDE + "".join(_konto_stand_zeile(k) for k in weitere)
    try:
        async with remote_files._nutze(name) as v:
            aus, _ab, _err = await remote_files._fuehre_aus(v.conn, zeile, 40)
            roh = werte_konten(aus)
            urls = {k["id"]: _registrierte_url(await profil._lies(
                v.sftp, f"{konten.ordner(k)}/.claude.json")) for k in weitere}
    except Exception as exc:  # noqa: BLE001
        raise EinrichtungFehler(f"Maschine nicht erreichbar: {exc}") from exc
    soll = _mcp_url(name)
    return {"konten": [_konto_bewerten(k, roh.get(k["id"], {}), urls.get(k["id"]), soll)
                       for k in weitere],
            "soll_url": soll}


async def konto_einrichten(name: str, konto_id: str) -> dict[str, Any]:
    """Ordner anlegen (0700), fehlende Links auf ~/.claude setzen (vorhandene
    Dateien/Ordner bleiben unangetastet und werden gemeldet), dashboard-MCP mit
    CLAUDE_CONFIG_DIR registrieren — idempotent. Die Anmeldung macht der
    Mensch im Terminal (`login_befehl`)."""
    import shlex

    from app import konten, remote_files
    konto = konten.hole(konto_id)
    if konto is None:
        raise EinrichtungFehler(f"Konto {konto_id!r} gibt es nicht (Einstellungen → Konten).")
    if not konten.ordner(konto):
        raise EinrichtungFehler("Konto 1 ist Claude Codes ~/.claude — da gibt es nichts einzurichten.")
    conn = _agent(name).get("connection") or {}
    if conn.get("type") != "ssh":
        raise EinrichtungFehler("Konten richtet das Dashboard nur auf SSH-Maschinen ein.")
    d = konten.shell_pfad(konto)
    url = _mcp_url(name)
    links = " ".join(KONTO_LINKS)
    anlegen = (
        f'D={d}; mkdir -p "$D" && chmod 700 "$D" || exit 5; '
        f'for n in {links}; do if [ ! -e "$D/$n" ] && [ ! -L "$D/$n" ] && [ -e "$HOME/.claude/$n" ]; '
        'then ln -s "$HOME/.claude/$n" "$D/$n" && echo "@@neu=$n"; fi; done; echo "@@fertig"'
    )
    mcp_zeile = (
        gesundheit._FINDE
        + 'if [ -z "$CL" ]; then echo "claude nicht gefunden"; exit 3; fi; '
        + f'D={d}; export CLAUDE_CONFIG_DIR="$D"; '
        + f'"$CL" mcp remove --scope user {MCP_NAME} >/dev/null 2>&1; '
        + f'"$CL" mcp add --scope user --transport http {MCP_NAME} {shlex.quote(url)} 2>&1'
    )
    neu_verlinkt: list[str] = []
    mcp_geaendert = False
    try:
        async with remote_files._nutze(name) as v:
            aus, _ab, err = await remote_files._fuehre_aus(v.conn, anlegen, 30)
            if "@@fertig" not in aus:
                raise EinrichtungFehler(f"Ordner {konto['verzeichnis']} ließ sich nicht anlegen: "
                                        f"{(err or aus).strip()[:300]}")
            neu_verlinkt = [z[6:].strip() for z in aus.splitlines() if z.startswith("@@neu=")]
            vorher = _registrierte_url(await profil._lies(
                v.sftp, f"{konten.ordner(konto)}/.claude.json"))
            if vorher != url:
                ergebnis = await v.conn.run(mcp_zeile, check=False, timeout=60)
                if ergebnis.exit_status != 0:
                    raise EinrichtungFehler(
                        "MCP-Registrierung gescheitert: "
                        + (str(ergebnis.stdout or "") + str(ergebnis.stderr or "")).strip()[-300:])
                mcp_geaendert = True
    except EinrichtungFehler:
        raise
    except Exception as exc:  # noqa: BLE001
        raise EinrichtungFehler(f"Maschine nicht erreichbar: {exc}") from exc
    stand = await konten_stand(name)
    eintrag = next((k for k in stand["konten"] if k["konto"]["id"] == konto["id"]), None)
    return {"ok": True, "neu_verlinkt": neu_verlinkt, "mcp_geaendert": mcp_geaendert,
            "stand": eintrag, "login_sid": f"{LOGIN_SID}{konto['id']}"}


LOGIN_SID = "k:"


def login_befehl(sid: str) -> str:
    """Terminal-Kommando für die Anmeldung eines Kontos (sid "k:<konto>"):
    `claude auth login` mit dem Verzeichnis des Kontos, danach bleibt eine
    Shell stehen. Wirft EinrichtungFehler bei unbekannter Kennung."""
    from app import konten
    konto = konten.hole(sid[len(LOGIN_SID):])
    if konto is None or not konten.ordner(konto):
        raise EinrichtungFehler("Unbekanntes Konto für die Anmeldung.")
    d = konten.shell_pfad(konto)
    hinweis = f"[Anmeldung für {konto['name']} ({konto['verzeichnis']}) — danach im Assistenten prüfen]"
    import shlex
    return (gesundheit._FINDE
            + f"printf '%s\\n\\n' {shlex.quote(hinweis)}; "
            + 'if [ -z "$CL" ]; then echo "claude nicht gefunden"; else '
            + f'if [ ! -d {d} ]; then echo "Ordner fehlt — erst im Assistenten einrichten"; else '
            + f'CLAUDE_CONFIG_DIR={d} "$CL" auth login; fi; fi; '
            + 'echo; exec "${SHELL:-sh}" -l')


# --- Schritt 6: Probe --------------------------------------------------------

def probe_starten(root: str | os.PathLike, name: str) -> dict[str, Any]:
    _agent(name)
    code = secrets.token_hex(3)
    box = Mailbox(root, name)
    env = box.post({
        "kind": "message", "sender": ORCHESTRATOR, "to": name, "weckt": False,
        "text": (f"Einrichtungs-Probe des Dashboards (Kennung {code}). Bitte antworte mit "
                 f"send_message(to=\"orchestrator\", text=\"Probe {code} angekommen\") und markiere "
                 f"diese Nachricht danach mit mark_read als gelesen."),
        "einrichtung_probe": code})
    stand = {"code": code, "id": env.get("id"),
             "gestartet": datetime.now().astimezone().isoformat(timespec="seconds")}
    atomic_write_json(box.base / PROBE_DATEI, stand)
    return {**stand, **probe_stand(root, name)}


def probe_stand(root: str | os.PathLike, name: str, laufend: set[str] | None = None) -> dict[str, Any]:
    """beantwortet (Antwort mit der Kennung liegt beim Orchestrator) | gelesen
    (die Probe wurde aus dem Postfach genommen) | wartet | keine."""
    box = Mailbox(root, name)
    try:
        stand = json.loads((box.base / PROBE_DATEI).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"zustand": "keine", "ok": False}
    code = str(stand.get("code") or "")
    orch = Path(root) / ORCHESTRATOR / "inbox"
    for ordner in (orch, orch / ".archive"):
        for _p, env in (_lese_ordner(ordner) if ordner.is_dir() else []):
            if env.get("sender") == name and code and code in str(env.get("text") or ""):
                return {"zustand": "beantwortet", "ok": True, "code": code,
                        "gestartet": stand.get("gestartet")}
    liegt = (box.inbox / f"{stand.get('id')}.json").exists()
    aus = {"zustand": "wartet" if liegt else "gelesen", "ok": not liegt, "code": code,
           "gestartet": stand.get("gestartet")}
    if liegt:
        liest = gesundheit.wer_liest(root, name, laufend or set())["wer"]
        aus["liest"] = liest
        if liest == "niemand":
            aus["hinweis"] = ("Auf der Maschine liest gerade niemand das Postfach. Dort in einer "
                              "Claude-Code-Sitzung „rufe inbox auf“ sagen oder die Inbox-Wache starten.")
    return aus


# --- Token-Maschinen ---------------------------------------------------------

def token_maschine(name: str, basis_url: str, description: str = "") -> dict[str, Any]:
    """Eine Maschine anlegen, die sich selbst über HTTPS meldet. Der Token
    wird EINMAL zurückgegeben; im Dashboard liegt er nur in keys/ (0600)."""
    if not config.re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", name or ""):
        raise EinrichtungFehler("Name: nur Buchstaben/Zahlen/_/-, max. 32 Zeichen")
    if any(a.get("name") == name for a in config.load_agents_full()):
        raise EinrichtungFehler(f"Verbindung '{name}' existiert schon")
    token = secrets.token_urlsafe(32)
    config.KEYS_DIR.mkdir(parents=True, exist_ok=True)
    datei = config.KEYS_DIR / f"{name}_token"
    datei.write_text(token + "\n", encoding="utf-8")
    datei.chmod(0o600)
    config.add_ui_token_connection(name, str(datei), description)
    return {"name": name, **token_anleitung(name, basis_url, token)}


def token_anleitung(name: str, basis_url: str, token: str = "<Token dieser Maschine>") -> dict[str, Any]:
    url = f"{basis_url.rstrip('/')}/mcp/{name}"
    return {"url": url, "token": token,
            "claude_code": (f'claude mcp add --scope user --transport http {MCP_NAME} {url} '
                            f'--header "Authorization: Bearer {token}"'),
            "hinweis": ("Auf der Maschine ausführen (Claude Code) bzw. in Claude Desktop als MCP-Server "
                        "mit dieser Adresse und der Kopfzeile „Authorization: Bearer <Token>“ eintragen. "
                        "Der Kanal im Dashboard ist nach etwa 20 Sekunden bereit. Der Token wird nur "
                        "jetzt angezeigt.")}


# --- Überblick ---------------------------------------------------------------

def ueberblick(root: str | os.PathLike, name: str, laufend: set[str] | None = None) -> dict[str, Any]:
    """Was sich OHNE Zugriff auf die Maschine sagen lässt — der Assistent
    zeigt es sofort, die Fern-Schritte laufen auf Knopfdruck."""
    v = verbindung(name)
    cache = gesundheit._lade_cache().get(name) if v["typ"] == "ssh" else None
    v["kanal"] = kanal_port(name)
    return {"verbindung": v, "letzter_befund": cache,
            "hinweise": hinweise(cache) if cache else [],
            "probe": probe_stand(root, name, laufend),
            "liest": gesundheit.wer_liest(root, name, laufend or set()),
            "wache_im_dashboard": _wache_skript() is not None}
