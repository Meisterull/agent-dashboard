"""Globale Skills (27.12.2026, Stufe B): einmal im Dashboard pflegen, auf
jeder SSH-Maschine gültig.

Bibliothek: ``DATA_CONFIG_DIR/skills/<name>/`` (SKILL.md, beliebige weitere
Dateien, optional ``CLAUDE-md-block.md``). Die Skills des Repos (``skills/``
neben dem Code) stehen schreibgeschützt mit in der Liste.

Verteilen (``abgleich_maschine``): nach ``~/.claude/skills/<name>/`` jeder
Maschine (gleiche host/port/user = eine Maschine, Gäste nie). Was das
Dashboard dort hingelegt hat, steht in ``~/.claude/skills/.dashboard.json``
({name: {hash, dateien}}); nur das wird aktualisiert oder entfernt. Ein
FREMDER Skill gleichen Namens wird nie überschrieben (→ Konflikt) — außer
seine SKILL.md ist schon identisch (dann übernimmt das Dashboard ihn).

CLAUDE.md-Block: alle ``CLAUDE-md-block.md`` zusammen zwischen
``<!-- dashboard:anfang -->`` und ``<!-- dashboard:ende -->`` in
``~/.claude/CLAUDE.md`` und in die CLAUDE.md jedes weiteren Konto-Ordners
(die Konten verlinken skills/, aber NICHT CLAUDE.md). Der Rest der Datei
bleibt Zeichen für Zeichen.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import os
import re
import shutil
import time
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from app import config

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
BLOCK_DATEI = "CLAUDE-md-block.md"
MANIFEST = ".claude/skills/.dashboard.json"
ANFANG = "<!-- dashboard:anfang -->"
ENDE = "<!-- dashboard:ende -->"
MAX_SKILL = 5 * 1024 * 1024        # Bytes je Skill (alle Dateien)
MAX_DATEIEN = 200
TAKT = float(os.environ.get("SKILLS_ABGLEICH_S", "600"))


class SkillFehler(ValueError):
    pass


def wurzel() -> Path:
    return config.DATA_CONFIG_DIR / "skills"


def _repo_wurzel() -> Path | None:
    from app import einrichtung
    return einrichtung._repo_ordner("skills")


# --- Prüfungen ----------------------------------------------------------------

def pruefe_name(name: str) -> str:
    name = str(name or "").strip()
    if not NAME_RE.match(name):
        raise SkillFehler("Name nur aus Kleinbuchstaben, Ziffern und Bindestrich (höchstens 64 Zeichen).")
    return name


def kopf(text: str) -> dict[str, str]:
    """Frontmatter einer SKILL.md (nur einfache `schlüssel: wert`-Zeilen)."""
    zeilen = (text or "").lstrip("﻿").splitlines()
    if not zeilen or zeilen[0].strip() != "---":
        return {}
    aus: dict[str, str] = {}
    for z in zeilen[1:]:
        if z.strip() == "---":
            return aus
        m = re.match(r"^([A-Za-z_-]+)\s*:\s*(.*)$", z)
        if m:
            aus[m.group(1).lower()] = m.group(2).strip().strip('"').strip("'")
    return {}  # nicht geschlossen


def pruefe_skill_md(text: str, name: str) -> None:
    k = kopf(text)
    if not k:
        raise SkillFehler("SKILL.md braucht oben einen Kopf zwischen zwei Zeilen „---“ (name, description).")
    if k.get("name") != name:
        raise SkillFehler(f"Im Kopf der SKILL.md muss „name: {name}“ stehen (Ordnername).")
    if not k.get("description"):
        raise SkillFehler("Im Kopf der SKILL.md fehlt „description:“ — daran erkennt Claude, wann der Skill passt.")


def pruefe_relpfad(rel: str) -> str:
    """Relativer Pfad innerhalb eines Skills — kein Ausbruch, keine versteckten
    Steuerdateien, keine Laufwerke/Backslashes (Zip-Slip, Windows)."""
    rel = str(rel or "").strip()
    if not rel or "\\" in rel or "\x00" in rel or rel.startswith("/") or re.match(r"^[A-Za-z]:", rel):
        raise SkillFehler(f"ungültiger Dateipfad: {rel!r}")
    teile = PurePosixPath(rel).parts
    if any(t in ("", ".", "..") for t in teile) or len(teile) > 8:
        raise SkillFehler(f"ungültiger Dateipfad: {rel!r}")
    if any(t.startswith(".") for t in teile):
        raise SkillFehler(f"Versteckte Dateien gehören nicht in einen Skill: {rel!r}")
    return "/".join(teile)


def _ordner(name: str, schreibbar: bool = True) -> Path:
    name = pruefe_name(name)
    p = wurzel() / name
    if p.exists() or schreibbar:
        return p
    r = _repo_wurzel()
    if r and (r / name / "SKILL.md").is_file():
        return r / name
    return p


def _ist_repo(name: str) -> bool:
    r = _repo_wurzel()
    return bool(r and (r / name / "SKILL.md").is_file() and not (wurzel() / name).exists())


def _pfad(name: str, rel: str) -> Path:
    basis = _ordner(name, schreibbar=False).resolve()
    p = (basis / pruefe_relpfad(rel)).resolve()
    if basis not in p.parents:
        raise SkillFehler(f"ungültiger Dateipfad: {rel!r}")
    return p


# --- Bibliothek lesen ---------------------------------------------------------

def dateien(name: str) -> dict[str, bytes]:
    """Alle Dateien eines Skills {relpfad: inhalt} (Symlinks bleiben draußen)."""
    basis = _ordner(name, schreibbar=False)
    if not (basis / "SKILL.md").is_file():
        raise SkillFehler(f"Skill „{name}“ gibt es nicht.")
    aus: dict[str, bytes] = {}
    for p in sorted(basis.rglob("*")):
        if p.is_symlink() or not p.is_file():
            continue
        rel = p.relative_to(basis).as_posix()
        if any(t.startswith(".") for t in rel.split("/")):
            continue  # versteckt: .teil-Reste, .git, .DS_Store
        aus[rel] = p.read_bytes()
    return aus


def stand_hash(datei_map: dict[str, bytes]) -> str:
    h = hashlib.sha256()
    for rel in sorted(datei_map):
        h.update(rel.encode() + b"\0" + hashlib.sha256(datei_map[rel]).digest())
    return h.hexdigest()[:16]


def _eintrag(name: str, quelle: str) -> dict[str, Any] | None:
    try:
        d = dateien(name)
    except SkillFehler:
        return None
    k = kopf(d.get("SKILL.md", b"").decode("utf-8", "replace"))
    return {
        "name": name, "description": k.get("description", ""), "quelle": quelle,
        "dateien": sorted(d), "block": BLOCK_DATEI in d,
        "groesse": sum(len(v) for v in d.values()), "hash": stand_hash(d),
    }


def liste() -> list[dict[str, Any]]:
    """Bibliothek + Repo-Skills (schreibgeschützt). Gleichnamig gewinnt die Bibliothek."""
    aus: dict[str, dict[str, Any]] = {}
    r = _repo_wurzel()
    if r and r.is_dir():
        for p in sorted(r.iterdir()):
            if (p / "SKILL.md").is_file() and NAME_RE.match(p.name):
                e = _eintrag(p.name, "dashboard")
                if e:
                    aus[p.name] = e
    w = wurzel()
    if w.is_dir():
        for p in sorted(w.iterdir()):
            if p.is_dir() and not p.is_symlink() and NAME_RE.match(p.name) and (p / "SKILL.md").is_file():
                e = _eintrag(p.name, "bibliothek")
                if e:
                    aus[p.name] = e
    return [aus[k] for k in sorted(aus)]


def lies_datei(name: str, rel: str) -> str:
    p = _pfad(name, rel)
    if not p.is_file() or p.is_symlink():
        raise SkillFehler(f"Datei „{rel}“ gibt es nicht.")
    return p.read_bytes().decode("utf-8", "replace")


# --- Bibliothek ändern --------------------------------------------------------

def _nur_bibliothek(name: str) -> Path:
    if _ist_repo(name):
        raise SkillFehler(f"„{name}“ gehört zum Dashboard (Repo) und ist hier schreibgeschützt.")
    return wurzel() / pruefe_name(name)


def _schreib_atomar(p: Path, inhalt: bytes) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.teil")
    with open(tmp, "wb") as f:
        f.write(inhalt)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, p)


def _groesse_ok(basis: Path, rel: str, neu: int) -> None:
    rest = sum(q.stat().st_size for q in basis.rglob("*")
               if q.is_file() and q.relative_to(basis).as_posix() != rel) if basis.is_dir() else 0
    anzahl = sum(1 for q in basis.rglob("*") if q.is_file()) if basis.is_dir() else 0
    if rest + neu > MAX_SKILL:
        raise SkillFehler(f"Ein Skill darf höchstens {MAX_SKILL // 1024 // 1024} MB groß sein.")
    if anzahl >= MAX_DATEIEN and not (basis / rel).exists():
        raise SkillFehler(f"Ein Skill darf höchstens {MAX_DATEIEN} Dateien haben.")


def neu(name: str, beschreibung: str) -> dict[str, Any]:
    basis = _nur_bibliothek(name)
    name = basis.name
    if basis.exists() or _ist_repo(name):
        raise SkillFehler(f"Skill „{name}“ gibt es schon.")
    beschreibung = " ".join(str(beschreibung or "").split())
    if not beschreibung:
        raise SkillFehler("Bitte beschreiben, wann Claude den Skill benutzen soll.")
    text = f"---\nname: {name}\ndescription: {beschreibung}\n---\n\n# {name}\n\n"
    _schreib_atomar(basis / "SKILL.md", text.encode())
    return _eintrag(name, "bibliothek") or {}


def schreibe_datei(name: str, rel: str, text: str) -> dict[str, Any]:
    basis = _nur_bibliothek(name)
    if not (basis / "SKILL.md").is_file():
        raise SkillFehler(f"Skill „{name}“ gibt es nicht.")
    rel = pruefe_relpfad(rel)
    if rel == "SKILL.md":
        pruefe_skill_md(text, basis.name)
    inhalt = text.encode("utf-8")
    _groesse_ok(basis, rel, len(inhalt))
    p = _pfad(basis.name, rel)
    _schreib_atomar(p, inhalt)
    return _eintrag(basis.name, "bibliothek") or {}


def loesche_datei(name: str, rel: str) -> dict[str, Any]:
    basis = _nur_bibliothek(name)
    rel = pruefe_relpfad(rel)
    if rel == "SKILL.md":
        raise SkillFehler("SKILL.md lässt sich nicht einzeln löschen — dafür den ganzen Skill löschen.")
    p = _pfad(basis.name, rel)
    if p.is_symlink() or p.is_file():
        p.unlink()
    # leer gewordene Unterordner mitnehmen
    q = p.parent
    while q != basis and q.is_dir() and not any(q.iterdir()):
        q.rmdir()
        q = q.parent
    return _eintrag(basis.name, "bibliothek") or {}


def loesche(name: str) -> None:
    basis = _nur_bibliothek(name)
    if not basis.exists():
        raise SkillFehler(f"Skill „{name}“ gibt es nicht.")
    shutil.rmtree(basis)


# --- ZIP ----------------------------------------------------------------------

def _aus_dateien(name: str, d: dict[str, bytes], ersetzen: bool) -> dict[str, Any]:
    name = pruefe_name(name)
    if "SKILL.md" not in d:
        raise SkillFehler(f"„{name}“: SKILL.md fehlt.")
    pruefe_skill_md(d["SKILL.md"].decode("utf-8", "replace"), name)
    if sum(len(v) for v in d.values()) > MAX_SKILL:
        raise SkillFehler(f"„{name}“ ist größer als {MAX_SKILL // 1024 // 1024} MB.")
    if len(d) > MAX_DATEIEN:
        raise SkillFehler(f"„{name}“ hat mehr als {MAX_DATEIEN} Dateien.")
    rels = {pruefe_relpfad(r): v for r, v in d.items()}
    if _ist_repo(name):
        raise SkillFehler(f"„{name}“ gehört zum Dashboard (Repo).")
    basis = wurzel() / name
    if basis.exists() and not ersetzen:
        raise SkillFehler(f"Skill „{name}“ gibt es schon.")
    neu_ordner = wurzel() / f".{name}.neu"
    if neu_ordner.exists():
        shutil.rmtree(neu_ordner)
    for rel, inhalt in rels.items():
        _schreib_atomar(neu_ordner / rel, inhalt)
    if basis.exists():
        shutil.rmtree(basis)
    os.replace(neu_ordner, basis)
    return _eintrag(name, "bibliothek") or {}


def import_zip(roh: bytes, ersetzen: bool = False) -> list[dict[str, Any]]:
    """ZIP mit einem oder mehreren Skill-Ordnern (`<name>/SKILL.md`) oder mit
    SKILL.md ganz oben (Name dann aus dem Kopf)."""
    if len(roh) > MAX_SKILL * 4:
        raise SkillFehler("Die ZIP-Datei ist zu groß.")
    try:
        z = zipfile.ZipFile(io.BytesIO(roh))
    except zipfile.BadZipFile as exc:
        raise SkillFehler("Das ist keine ZIP-Datei.") from exc
    gesamt = 0
    roh_dateien: dict[str, bytes] = {}
    for info in z.infolist():
        if info.is_dir():
            continue
        n = info.filename.replace("\\", "/")
        if n.startswith("__MACOSX/") or any(t.startswith(".") for t in n.split("/")):
            continue  # Mac-Beifang, .git, .DS_Store
        pruefe_relpfad(n)
        gesamt += info.file_size
        if gesamt > MAX_SKILL * 4 or len(roh_dateien) > MAX_DATEIEN * 4:
            raise SkillFehler("Die ZIP-Datei ist entpackt zu groß.")
        roh_dateien[n] = z.read(info)
    if not roh_dateien:
        raise SkillFehler("Die ZIP-Datei ist leer.")
    gruppen: dict[str, dict[str, bytes]] = {}
    if "SKILL.md" in roh_dateien:
        name = kopf(roh_dateien["SKILL.md"].decode("utf-8", "replace")).get("name", "")
        gruppen[pruefe_name(name)] = roh_dateien
    else:
        for n, v in roh_dateien.items():
            oben, _, rest = n.partition("/")
            if rest:
                gruppen.setdefault(oben, {})[rest] = v
        gruppen = {k: v for k, v in gruppen.items() if "SKILL.md" in v}
        if not gruppen:
            raise SkillFehler("In der ZIP-Datei ist keine SKILL.md.")
    # erst alles prüfen, dann schreiben
    for name, d in gruppen.items():
        pruefe_name(name)
        pruefe_skill_md(d["SKILL.md"].decode("utf-8", "replace"), name)
        if (wurzel() / name).exists() and not ersetzen:
            raise SkillFehler(f"Skill „{name}“ gibt es schon — „ersetzen“ wählen, um ihn zu überschreiben.")
    return [_aus_dateien(name, d, ersetzen) for name, d in sorted(gruppen.items())]


def export_zip(namen: list[str] | None = None) -> bytes:
    """ZIP mit je einem Ordner `<name>/` — die Form, die claude.ai und Claude
    Desktop unter „Skill hochladen“ annehmen."""
    namen = namen if namen is not None else [e["name"] for e in liste()]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in namen:
            for rel, inhalt in dateien(name).items():
                z.writestr(f"{name}/{rel}", inhalt)
    return buf.getvalue()


# --- CLAUDE.md-Block ----------------------------------------------------------

def block_text() -> str:
    """Alle Blöcke der Skills zusammen (leer = kein Block)."""
    teile = []
    for e in liste():
        if e["block"]:
            t = dateien(e["name"])[BLOCK_DATEI].decode("utf-8", "replace").strip()
            if t:
                teile.append(t)
    if not teile:
        return ""
    return (f"{ANFANG}\n<!-- Vom agent-dashboard gepflegt (Einstellungen → Skills). "
            f"Änderungen hier gehen beim nächsten Abgleich verloren. -->\n\n"
            + "\n\n".join(teile) + f"\n\n{ENDE}")


def setze_block(alt: str | None, block: str) -> str:
    """CLAUDE.md mit neuem Block. Steht schon einer drin, wird GENAU er
    ersetzt (bzw. entfernt, wenn `block` leer ist); sonst hinten angehängt."""
    alt = alt or ""
    a = alt.find(ANFANG)
    e = alt.find(ENDE, a + 1) if a >= 0 else -1
    if a >= 0 and e >= 0:
        vor, nach = alt[:a], alt[e + len(ENDE):]
        if block:
            return vor + block + nach
        # Block weg: die Leerzeile davor und den Zeilenumbruch danach mitnehmen
        vor = vor[:-1] if vor.endswith("\n\n") else vor
        nach = nach[1:] if nach.startswith("\n") else nach
        return vor + nach
    if not block:
        return alt
    if not alt:
        return block + "\n"
    trenner = "" if alt.endswith("\n\n") else ("\n" if alt.endswith("\n") else "\n\n")
    return alt + trenner + block + "\n"


# --- Maschinen ----------------------------------------------------------------

def maschinen() -> list[dict[str, Any]]:
    """Je Maschine (host, port, user) ein Eintrag: {name, namen}. Nur SSH,
    keine Gäste (load_agents_full blendet sie aus)."""
    gruppen: dict[tuple, dict[str, Any]] = {}
    for a in config.load_agents_full():
        c = a.get("connection") or {}
        if c.get("type") != "ssh" or not c.get("host"):
            continue
        k = (c.get("host"), int(c.get("port", 22) or 22), c.get("user"))
        g = gruppen.setdefault(k, {"name": a["name"], "namen": []})
        g["namen"].append(a["name"])
    return list(gruppen.values())


stand: dict[str, dict[str, Any]] = {}     # maschine → letztes Ergebnis
_anstoss: asyncio.Event | None = None


async def _lies_bytes(sftp, pfad: str) -> bytes | None:
    if not await sftp.exists(pfad):
        return None
    async with sftp.open(pfad, "rb") as f:
        roh = await f.read(MAX_SKILL + 1)
    return roh if isinstance(roh, bytes) else str(roh).encode()


async def _schreib_bytes(sftp, pfad: str, inhalt: bytes) -> None:
    from app import profil
    tmp = pfad.rsplit("/", 1)
    tmp = f"{tmp[0]}/.{tmp[1]}.teil" if len(tmp) == 2 else f".{pfad}.teil"
    async with sftp.open(tmp, "wb") as f:
        await f.write(inhalt)
    await profil._ersetze(sftp, tmp, pfad)


async def _loesche_skill_dort(sftp, name: str, eintrag: dict[str, Any]) -> None:
    basis = f".claude/skills/{name}"
    for rel in sorted(eintrag.get("dateien") or [], key=lambda r: -r.count("/")):
        try:
            pruefe_relpfad(rel)
            await sftp.remove(f"{basis}/{rel}")
        except Exception:  # noqa: BLE001 — schon weg / fremd
            pass
    # leere Ordner von unten nach oben (nur unsere; ein fremder Inhalt bleibt)
    ordner = sorted({"/".join(r.split("/")[:i]) for r in eintrag.get("dateien") or []
                     for i in range(1, r.count("/") + 1)}, key=lambda o: -o.count("/"))
    for o in [*ordner, ""]:
        try:
            await sftp.rmdir(f"{basis}/{o}".rstrip("/"))
        except Exception:  # noqa: BLE001 — nicht leer: bleibt
            pass


async def abgleich_sftp(sftp, posix: bool = True, konto_ordner: list[str] | None = None) -> dict[str, Any]:
    """Kern des Abgleichs auf EINER Maschine (testbar mit SFTP-Doppel)."""
    ergebnis: dict[str, Any] = {"geschrieben": [], "entfernt": [], "konflikte": [], "block": [], "fehler": []}
    roh = await _lies_bytes(sftp, MANIFEST)
    try:
        manifest = json.loads(roh.decode()) if roh else {}
        if not isinstance(manifest, dict):
            manifest = {}
    except (ValueError, UnicodeDecodeError):
        manifest = {}
    soll = {e["name"]: e for e in liste()}
    await sftp.makedirs(".claude/skills", exist_ok=True)
    for name, e in soll.items():
        alt = manifest.get(name) if isinstance(manifest.get(name), dict) else None
        basis = f".claude/skills/{name}"
        if alt and alt.get("hash") == e["hash"] and await sftp.exists(f"{basis}/SKILL.md"):
            continue
        d = dateien(name)
        if not alt and await sftp.exists(basis):
            dort = await _lies_bytes(sftp, f"{basis}/SKILL.md")
            if dort != d["SKILL.md"]:
                ergebnis["konflikte"].append(name)
                continue
        try:
            await sftp.makedirs(basis, exist_ok=True)
            for rel, inhalt in d.items():
                if "/" in rel:
                    await sftp.makedirs(f"{basis}/{rel.rsplit('/', 1)[0]}", exist_ok=True)
                await _schreib_bytes(sftp, f"{basis}/{rel}", inhalt)
                if posix and rel.startswith("scripts/"):
                    try:
                        await sftp.chmod(f"{basis}/{rel}", 0o755)
                    except Exception:  # noqa: BLE001
                        pass
            weg = [r for r in (alt or {}).get("dateien") or [] if r not in d]
            if weg:
                await _loesche_skill_dort(sftp, name, {"dateien": weg})
                await sftp.makedirs(basis, exist_ok=True)
            manifest[name] = {"hash": e["hash"], "dateien": sorted(d)}
            ergebnis["geschrieben"].append(name)
        except Exception as exc:  # noqa: BLE001
            ergebnis["fehler"].append(f"{name}: {exc}")
    for name in [n for n in list(manifest) if n not in soll]:
        eintrag = manifest.pop(name)
        if isinstance(eintrag, dict) and NAME_RE.match(name):
            await _loesche_skill_dort(sftp, name, eintrag)
            ergebnis["entfernt"].append(name)
    await _schreib_bytes(sftp, MANIFEST, json.dumps(manifest, indent=1, sort_keys=True).encode())
    block = block_text()
    for ziel in [".claude/CLAUDE.md", *[f"{o}/CLAUDE.md" for o in konto_ordner or []]]:
        try:
            alt_text = await _lies_bytes(sftp, ziel)
            alt_s = alt_text.decode("utf-8", "replace") if alt_text is not None else None
            neu_s = setze_block(alt_s, block)
            if neu_s != (alt_s or ""):
                await _schreib_bytes(sftp, ziel, neu_s.encode("utf-8"))
                ergebnis["block"].append(ziel)
        except Exception as exc:  # noqa: BLE001
            ergebnis["fehler"].append(f"{ziel}: {exc}")
    return ergebnis


async def abgleich_maschine(name: str) -> dict[str, Any]:
    from app import konten, remote_files
    t0 = time.time()
    try:
        async with remote_files._nutze(name) as v:
            system = await remote_files._system(name, v.conn)
            ordner = []
            for k in konten.lade():
                o = konten.ordner(k)
                if o and await v.sftp.exists(o):
                    ordner.append(o)
            erg = await abgleich_sftp(v.sftp, posix=system != "windows", konto_ordner=ordner)
        erg["ok"] = not erg["fehler"] and not erg["konflikte"]
    except Exception as exc:  # noqa: BLE001
        erg = {"ok": False, "fehler": [f"nicht erreichbar: {exc}"], "geschrieben": [], "entfernt": [],
               "konflikte": [], "block": []}
    erg["zeit"] = t0
    stand[name] = erg
    if erg["geschrieben"] or erg["entfernt"] or erg["block"]:
        print(f"[skills] {name}: geschrieben {erg['geschrieben']} entfernt {erg['entfernt']} "
              f"Block {erg['block']}", flush=True)
    return erg


async def abgleich_alle() -> dict[str, dict[str, Any]]:
    ms = maschinen()
    ergebnisse = await asyncio.gather(*(abgleich_maschine(m["name"]) for m in ms))
    return {m["name"]: e for m, e in zip(ms, ergebnisse)}


def anstossen() -> None:
    if _anstoss is not None:
        _anstoss.set()


async def schleife() -> None:
    global _anstoss
    _anstoss = asyncio.Event()
    await asyncio.sleep(20)
    while True:
        try:
            await abgleich_alle()
        except Exception as exc:  # noqa: BLE001 — die Schleife darf nie sterben
            print(f"[skills] Fehler: {exc}", flush=True)
        try:
            await asyncio.wait_for(_anstoss.wait(), TAKT)
        except asyncio.TimeoutError:
            pass
        _anstoss.clear()


# --- Von einer Maschine übernehmen, in ein Projekt kopieren -------------------

async def _dir_namen(sftp, pfad: str) -> list[str]:
    try:
        return [n for n in await sftp.listdir(pfad) if n not in (".", "..")]
    except Exception:  # noqa: BLE001
        return []


async def fremde(name: str) -> list[dict[str, str]]:
    """Skills auf der Maschine, die weder in der Bibliothek stehen noch vom
    Dashboard dort hingelegt wurden."""
    from app import remote_files
    bekannt = {e["name"] for e in liste()}
    aus = []
    async with remote_files._nutze(name) as v:
        roh = await _lies_bytes(v.sftp, MANIFEST)
        try:
            manifest = json.loads(roh.decode()) if roh else {}
        except (ValueError, UnicodeDecodeError):
            manifest = {}
        for n in sorted(await _dir_namen(v.sftp, ".claude/skills")):
            if n in bekannt or n in manifest or not NAME_RE.match(n):
                continue
            md = await _lies_bytes(v.sftp, f".claude/skills/{n}/SKILL.md")
            if md is None:
                continue
            aus.append({"name": n, "description": kopf(md.decode("utf-8", "replace")).get("description", "")})
    return aus


async def _sammle(sftp, basis: str, rel: str = "", d: dict[str, bytes] | None = None) -> dict[str, bytes]:
    d = {} if d is None else d
    for n in await _dir_namen(sftp, f"{basis}/{rel}".rstrip("/")):
        r = f"{rel}/{n}".lstrip("/")
        p = f"{basis}/{r}"
        if await sftp.islink(p):
            continue
        if await sftp.isdir(p):
            if r.count("/") < 8:
                await _sammle(sftp, basis, r, d)
            continue
        inhalt = await _lies_bytes(sftp, p)
        if inhalt is not None:
            d[r] = inhalt
        if len(d) > MAX_DATEIEN or sum(len(x) for x in d.values()) > MAX_SKILL:
            raise SkillFehler(f"„{basis.rsplit('/', 1)[-1]}“ ist zu groß für die Bibliothek.")
    return d


async def uebernehmen(name: str, namen: list[str]) -> list[dict[str, Any]]:
    from app import remote_files
    erg = []
    async with remote_files._nutze(name) as v:
        for n in namen:
            n = pruefe_name(n)
            d = await _sammle(v.sftp, f".claude/skills/{n}")
            erg.append(_aus_dateien(n, d, ersetzen=False))
    anstossen()
    return erg


async def in_projekt(verbindung: str, projekt: str, name: str) -> dict[str, Any]:
    """Skill nach `<projekt>/.claude/skills/<name>/` legen — nie überschreiben."""
    from app import projekte, remote_files
    p = next((x for x in projekte.lade(verbindung) if x["name"] == projekt), None)
    if not p:
        raise SkillFehler(f"Projekt „{projekt}“ gibt es auf {verbindung} nicht.")
    d = dateien(name)
    async with remote_files._nutze(verbindung) as v:
        wurzel_dort = str(await v.sftp.realpath(p["pfad"]))
        ziel = f"{wurzel_dort.rstrip('/')}/.claude/skills/{name}"
        if await v.sftp.exists(ziel):
            raise SkillFehler(f"Im Projekt liegt schon ein Skill „{name}“ — er bleibt unangetastet.")
        await v.sftp.makedirs(ziel, exist_ok=True)
        for rel, inhalt in d.items():
            if "/" in rel:
                await v.sftp.makedirs(f"{ziel}/{rel.rsplit('/', 1)[0]}", exist_ok=True)
            await _schreib_bytes(v.sftp, f"{ziel}/{rel}", inhalt)
    return {"ziel": ziel, "dateien": sorted(d)}
