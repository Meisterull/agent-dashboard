"""Gast-Benutzer (25.12.2026, per /ausfragen abgenommen).

Neben dem Admin (Passwort aus .env, unverändert) kann das Dashboard GÄSTE
kennen: eigener Name + Passwort, sehen NUR ihre freigegebenen Projekte.

Warum so gebaut:
  * Ein Projekt-Terminal ist eine Shell auf der Maschine. Eine Sperre nur in
    der Oberfläche wäre ein Schild — darum gehört zu jedem Gast eine eigene
    Gast-Verbindung (`gast: true` in agents_ui.yaml) auf einen eigenen
    Linux-Benutzer (scripts/gast_einrichten.sh). Gast-Verbindungen sind für
    alles außer Terminal/SFTP unsichtbar (config.load_agents_full blendet
    sie aus): kein MCP-Kanal, kein Tunnel, keine Automatik, keine Gesundheit.
  * Serverseitig gilt „alles verboten außer“ (`erlaubt`): die Middleware lässt
    für Gäste nur eine Allowlist an Routen durch, die Routen prüfen dazu
    Verbindung, Projekt-sid und Pfad (unterhalb des Projektordners, am
    AUFGELÖSTEN Pfad auf der Maschine — `..` und Symlinks zählen nicht).
  * Passwörter nur als scrypt-Hash. Jede Änderung am Benutzer (Passwort,
    abschalten, löschen) erhöht `version` — alte Sitzungen gelten sofort
    nicht mehr.

Datei: DATA_CONFIG_DIR/benutzer.json
  {"benutzer": [{"name", "hash", "salz", "version", "an", "verbindung",
                 "projekte": [name, …]}]}
Die Projekte selbst (pfad, befehl, konto) stehen wie jedes Projekt-Terminal
in projekte.yaml unter der Gast-Verbindung.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import posixpath
import re
import secrets
import threading
from typing import Any

from app import config

DATEI = config.DATA_CONFIG_DIR / "benutzer.json"
NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
VERBOTEN = {"admin", "root"}
MIN_PASSWORT = 8
_SPERRE = threading.Lock()
_SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1, "dklen": 32}


class BenutzerFehler(Exception):
    """Klartext für den Admin."""


# --- Speichern ----------------------------------------------------------------

def lade() -> list[dict[str, Any]]:
    try:
        daten = json.loads(DATEI.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    liste = daten.get("benutzer") if isinstance(daten, dict) else None
    return [b for b in liste or [] if isinstance(b, dict) and NAME_RE.match(str(b.get("name") or ""))]


def _schreibe(liste: list[dict[str, Any]]) -> None:
    config._atomic_write_text(DATEI, json.dumps({"benutzer": liste}, ensure_ascii=False, indent=2))
    try:
        os.chmod(DATEI, 0o600)
    except OSError:
        pass


def hole(name: str) -> dict[str, Any] | None:
    return next((b for b in lade() if b["name"] == name), None)


def _hash(passwort: str, salz: bytes) -> str:
    return hashlib.scrypt(passwort.encode("utf-8"), salt=salz, **_SCRYPT).hex()


def pruefe_passwort(name: str, passwort: str) -> dict[str, Any] | None:
    """Der Benutzer bei richtigem Passwort und eingeschaltet, sonst None.
    Rechnet auch bei unbekanntem Namen einen Hash (gleiche Laufzeit)."""
    b = hole(name or "")
    salz = bytes.fromhex(b["salz"]) if b and b.get("salz") else b"x" * 16
    ist = _hash(passwort or "", salz)
    if not b or not b.get("an", True) or not b.get("hash"):
        return None
    return b if hmac.compare_digest(ist.encode(), str(b["hash"]).encode()) else None


def oeffentlich(b: dict[str, Any]) -> dict[str, Any]:
    """Für den Admin-Dialog — nie Hash oder Salz."""
    return {"name": b["name"], "an": bool(b.get("an", True)), "verbindung": b.get("verbindung") or "",
            "projekte": list(b.get("projekte") or []), "eigene": list(b.get("eigene") or []),
            "hat_passwort": bool(b.get("hash")),
            "quelle": b.get("quelle") or "", "konto": b.get("konto") or "", "linux": b.get("linux") or ""}


def setze(name: str, *, passwort: str | None = None, an: bool | None = None,
          verbindung: str | None = None, projekte: list[str] | None = None,
          neu: bool = False, **extra: str) -> dict[str, Any]:
    name = str(name or "").strip().lower()
    if not NAME_RE.match(name) or name in VERBOTEN:
        raise BenutzerFehler("Name: Kleinbuchstaben, Ziffern, _ und -, höchstens 32 Zeichen, nicht admin/root")
    with _SPERRE:
        liste = lade()
        b = next((x for x in liste if x["name"] == name), None)
        if neu and b:
            raise BenutzerFehler(f"Benutzer „{name}“ gibt es schon")
        if not neu and not b:
            raise BenutzerFehler(f"Benutzer „{name}“ gibt es nicht")
        if b is None:
            b = {"name": name, "an": True, "version": 1, "verbindung": "", "projekte": []}
            liste.append(b)
        aendert_sitzung = False
        if passwort is not None:
            if len(passwort) < MIN_PASSWORT:
                raise BenutzerFehler(f"Passwort: mindestens {MIN_PASSWORT} Zeichen")
            salz = secrets.token_bytes(16)
            b["salz"], b["hash"] = salz.hex(), _hash(passwort, salz)
            aendert_sitzung = True
        if an is not None:
            aendert_sitzung = aendert_sitzung or (bool(an) != bool(b.get("an", True)))
            b["an"] = bool(an)
        if verbindung is not None:
            v = str(verbindung).strip()
            if v and not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", v):
                raise BenutzerFehler("Verbindung: ungültiger Name")
            aendert_sitzung = aendert_sitzung or v != b.get("verbindung")
            b["verbindung"] = v
        if projekte is not None:
            if not isinstance(projekte, list) or not all(
                    isinstance(p, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", p) for p in projekte):
                raise BenutzerFehler("Projekte: Liste von Projektnamen")
            b["projekte"] = list(dict.fromkeys(projekte))
        for k, w in extra.items():          # quelle, konto, linux — nur Merker
            if k not in ("quelle", "konto", "linux") or (w and not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", str(w))):
                raise BenutzerFehler(f"{k}: ungültig")
            b[k] = str(w or "")
        if aendert_sitzung and not neu:
            b["version"] = int(b.get("version") or 1) + 1
        if neu and not b.get("hash"):
            raise BenutzerFehler("Ein neuer Benutzer braucht ein Passwort")
        _schreibe(liste)
        return oeffentlich(b)


def entferne(name: str) -> None:
    with _SPERRE:
        liste = lade()
        if not any(b["name"] == name for b in liste):
            raise BenutzerFehler(f"Benutzer „{name}“ gibt es nicht")
        _schreibe([b for b in liste if b["name"] != name])


# --- Sitzungs-Token -----------------------------------------------------------
# Admin-Token bleiben im alten Format „ts.sig“ (app/auth.py). Gast-Token:
# „g1:<name>:<version>:<ts>.<sig>“ — die Signatur deckt alles vor dem Punkt.

def token_fuer(b: dict[str, Any], ts: int, secret: bytes) -> str:
    kopf = f"g1:{b['name']}:{int(b.get('version') or 1)}:{ts}"
    return f"{kopf}.{hmac.new(secret, kopf.encode(), hashlib.sha256).hexdigest()}"


def gast_aus_token(token: str, secret: bytes, ttl: int, jetzt: float) -> dict[str, Any] | None:
    if not token.startswith("g1:") or "." not in token:
        return None
    kopf, sig = token.rsplit(".", 1)
    soll = hmac.new(secret, kopf.encode("utf-8", "surrogateescape"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig.encode("utf-8", "surrogateescape"), soll.encode()):
        return None
    try:
        _, name, version, ts = kopf.split(":")
        if int(ts) + ttl <= jetzt:
            return None
    except ValueError:
        return None
    b = hole(name)
    if not b or not b.get("an", True) or str(b.get("version") or 1) != version:
        return None
    return b


# --- Was ein Gast darf --------------------------------------------------------

_REMOTE_RE = re.compile(
    r"^/api/remote/([^/]+)/(files|suche|file|download|download-ordner|raw|mkdir|rename|upload|vorhanden|eingang|eingang-ordner)$")
# eingang/eingang-ordner (📎 am Terminal) schreiben nach ~/.agent-dashboard/
# eingang/ der VERBINDUNG — bei einer Gast-Verbindung ist das das Home des
# Gastes selbst, also ohne Pfadprüfung zulässig.
_SSH_RE = re.compile(r"^/api/ssh/([^/]+)/(buffer|session)$")
_EIGENE_RE = re.compile(r"^/api/ich/projekte(/[^/]+)?$")
# Wissensspeicher: Liste + einzelner Eintrag (die Route filtert auf die
# Projekte des Gastes, nie globale)
_WISSEN_RE = re.compile(r"^/api/wissen(?:/[0-9]{8}-[a-z0-9-]{1,40}-[0-9a-f]{4})?$")

GAST_FREI = {("GET", "/api/auth/check"), ("POST", "/api/auth/logout"), ("POST", "/api/auth/login"),
             ("GET", "/api/ich"), ("GET", "/api/ssh/sessions"), ("GET", "/api/projekte"),
             ("GET", "/api/health")}


def erlaubt(b: dict[str, Any], methode: str, pfad: str) -> bool:
    """Erste Stufe (Middleware): darf ein Gast diese Route überhaupt rufen?
    Verbindung muss seine sein; Projekt-sid und Pfad prüfen die Routen."""
    if (methode, pfad) in GAST_FREI:
        return True
    if methode == "GET" and _WISSEN_RE.match(pfad):   # Wissen: nur lesen, gefiltert
        return True
    m = _EIGENE_RE.match(pfad)
    if m:   # eigene Projekte: anlegen (POST) / aus der Liste nehmen (DELETE)
        return methode == ("DELETE" if m.group(1) else "POST")
    m = _REMOTE_RE.match(pfad) or _SSH_RE.match(pfad)
    return bool(m and b.get("verbindung") and m.group(1) == b["verbindung"])


def darf_sid(b: dict[str, Any], verbindung: str, sid: str) -> bool:
    """Terminal: nur die eigene Verbindung, nur freigegebene Projekte —
    keine freie Shell, keine Konto-Anmeldung, keine Container."""
    if verbindung != b.get("verbindung") or not sid.startswith("p:"):
        return False
    return sid[2:] in alle_projekte(b)


def alle_projekte(b: dict[str, Any]) -> list[str]:
    """Freigegebene + selbst angelegte Projekte."""
    return list(b.get("projekte") or []) + list(b.get("eigene") or [])


def projekt_wurzeln(b: dict[str, Any]) -> list[str]:
    from app import projekte
    aus = []
    for p in projekte.lade(b.get("verbindung") or ""):
        if p["name"] in alle_projekte(b):
            aus.append(posixpath.normpath(p["pfad"]))
    return aus


def unterhalb(pfad: str, wurzeln: list[str]) -> bool:
    if not pfad.startswith("/"):
        return False
    p = posixpath.normpath(pfad)
    return any(p == w or p.startswith(w.rstrip("/") + "/") for w in wurzeln)


async def pfad_ok(b: dict[str, Any], pfad: str, sftp, wurzel_ok: bool = True) -> bool:
    """Zweite Stufe für Datei-Routen: der Pfad muss — nach dem Auflösen auf
    der Maschine (Symlinks!) — unterhalb eines freigegebenen Projektordners
    liegen. Für noch nicht vorhandene Ziele (mkdir, neue Datei, Upload)
    zählt der nächste vorhandene Vorfahre plus der Rest. `wurzel_ok=False`
    (löschen, umbenennen): der Projektordner selbst ist tabu."""
    wurzeln = projekt_wurzeln(b)
    if not pfad or not unterhalb(pfad, wurzeln):
        return False
    if not wurzel_ok and posixpath.normpath(pfad) in wurzeln:
        return False
    rest: list[str] = []
    aktuell = posixpath.normpath(pfad)
    while True:
        try:
            echt = str(await sftp.realpath(aktuell))
            break
        except Exception:  # noqa: BLE001 — gibt es (noch) nicht: eine Ebene höher
            if aktuell in ("/", ""):
                return False
            try:   # da, aber nicht auflösbar = Link ins Leere: nie dahinter schreiben
                await sftp.lstat(aktuell)
                return False
            except Exception:  # noqa: BLE001
                pass
            rest.insert(0, posixpath.basename(aktuell))
            aktuell = posixpath.dirname(aktuell)
    echte_wurzeln = []
    for w in wurzeln:
        try:
            echte_wurzeln.append(str(await sftp.realpath(w)))
        except Exception:  # noqa: BLE001
            continue
    ziel = posixpath.join(echt, *rest) if rest else echt
    if not wurzel_ok and ziel in echte_wurzeln:
        return False
    return unterhalb(ziel, echte_wurzeln)


# --- Gast-Verbindung + Projekte ------------------------------------------------

def gast_verbindung_name(name: str) -> str:
    return f"gast-{name}"[:32]


def gast_pfad(b: dict[str, Any], pfad: str) -> str:
    """Wo der Gast einen freigegebenen Ordner sieht: /home/<linux>/<ordnername>
    (Bind-Mount aus scripts/gast_einrichten.sh — mit Durchgangsrecht auf das
    Home des Admins könnte er jeden für „andere“ lesbaren Ordner dort öffnen)."""
    return posixpath.join("/home", b.get("linux") or b["name"],
                          posixpath.basename(posixpath.normpath(pfad)))


def _quell_projekte(b: dict[str, Any]) -> list[dict[str, str]]:
    from app import projekte
    quelle = {p["name"]: p for p in projekte.lade(b.get("quelle") or "")}
    aus, ziele = [], {}
    for name in b.get("projekte") or []:
        p = quelle.get(name)
        if p is None:
            raise BenutzerFehler(f"Projekt „{name}“ gibt es auf „{b.get('quelle')}“ nicht")
        if not p["pfad"].startswith("/"):
            raise BenutzerFehler(f"Projekt „{name}“: Pfad muss absolut sein ({p['pfad']})")
        ziel = gast_pfad(b, p["pfad"])
        if ziel in ziele and ziele[ziel] != p["pfad"]:
            raise BenutzerFehler(f"„{name}“ und „{ziele[ziel]}“ hätten beim Gast denselben Ordner {ziel}")
        ziele[ziel] = p["pfad"]
        aus.append(p)
    return aus


def projekte_spiegeln(b: dict[str, Any]) -> list[dict[str, str]]:
    """Die freigegebenen Projekte der Quell-Maschine als Projekt-Terminals der
    Gast-Verbindung eintragen (Startbefehl wie bei dir, Pfad im Home des
    Gastes, Konto des Gastes). Rückgabe: die eingetragenen Projekte."""
    from app import projekte
    liste = []
    for p in _quell_projekte(b):
        eintrag = {"name": p["name"], "pfad": gast_pfad(b, p["pfad"]), "befehl": p.get("befehl") or ""}
        if b.get("konto"):
            eintrag["konto"] = b["konto"]
        liste.append(eintrag)
    vergeben = {p["name"].lower() for p in liste}
    for name in b.get("eigene") or []:
        if name.lower() in vergeben:   # freigegebenes Projekt gleichen Namens gewinnt
            continue
        eintrag = {"name": name, "pfad": eigener_pfad(b, name), "befehl": EIGENER_BEFEHL}
        if b.get("konto"):
            eintrag["konto"] = b["konto"]
        liste.append(eintrag)
    if b.get("verbindung"):
        projekte.speichere(b["verbindung"], liste)
    return liste


def einrichte_befehl(b: dict[str, Any], public_key: str) -> str:
    """Die EINE Zeile, die der Admin auf der Quell-Maschine mit sudo ausführt
    (das Skript legt das Dashboard vorher nach ~/.agent-dashboard/)."""
    import shlex

    from app import konten
    konto = konten.hole(b.get("konto") or "") if b.get("konto") else None
    ordner = (konten.ordner(konto) if konto else None) or "-"
    try:
        pfade = [p["pfad"] for p in _quell_projekte(b)]
    except BenutzerFehler:
        return ""
    teile = [b.get("linux") or b["name"], ordner, public_key, *pfade]
    return "sudo bash ~/.agent-dashboard/gast_einrichten.sh " + " ".join(shlex.quote(t) for t in teile)


# --- Eigene Projekte des Gastes (25.12.2026) -------------------------------------
# Der Gast legt sie selbst an („+ Projekt“): Ordner /home/<linux>/<name>,
# angelegt über SEINE Verbindung — Linux begrenzt ihn ohnehin auf sein Home.
# Entfernen nimmt das Projekt nur aus der Liste; der Ordner bleibt.

EIGENER_BEFEHL = "claude"   # neu angelegt: es gibt noch keine Sitzung zum Fortsetzen
MAX_EIGENE = 20


def eigener_pfad(b: dict[str, Any], name: str) -> str:
    return posixpath.join("/home", b.get("linux") or b["name"], name)


def pruefe_eigenes(b: dict[str, Any], name: str) -> str:
    """Name eines neuen eigenen Projekts prüfen (ohne anzulegen)."""
    name = str(name or "").strip()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,31}", name):
        raise BenutzerFehler("Projektname: Buchstaben, Ziffern, _ und -, höchstens 32 Zeichen")
    if len(b.get("eigene") or []) >= MAX_EIGENE:
        raise BenutzerFehler(f"höchstens {MAX_EIGENE} eigene Projekte")
    belegt = {n.lower() for n in alle_projekte(b)}
    # Ordnernamen der freigegebenen Projekte (Bind-Mounts im Home des Gastes)
    try:
        belegt |= {posixpath.basename(gast_pfad(b, p["pfad"])).lower() for p in _quell_projekte(b)}
    except BenutzerFehler:
        pass
    if name.lower() in belegt:
        raise BenutzerFehler(f"„{name}“ gibt es schon")
    return name


def eigenes_merken(name: str, projekt: str, weg: bool = False) -> dict[str, Any]:
    with _SPERRE:
        liste = lade()
        b = next((x for x in liste if x["name"] == name), None)
        if b is None:
            raise BenutzerFehler(f"Benutzer „{name}“ gibt es nicht")
        eigene = list(b.get("eigene") or [])
        if weg:
            if projekt not in eigene:
                raise BenutzerFehler(f"„{projekt}“ ist kein eigenes Projekt")
            eigene.remove(projekt)
        elif projekt not in eigene:
            eigene.append(projekt)
        b["eigene"] = eigene
        _schreibe(liste)
    projekte_spiegeln(b)
    return b
