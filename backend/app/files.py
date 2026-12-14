"""Pfad-sichere Datei-Operationen innerhalb des Workspace.

Jeder Zugriff wird gegen WORKSPACE_DIR gehärtet (kein Path-Traversal). Dient
dem Dateibaum-Panel (/api/files) und dem Lesen erzeugter Projektdateien.
"""
from __future__ import annotations

import codecs
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any

WORKSPACE = Path(os.environ.get("WORKSPACE_DIR", "/workspace")).resolve()
MAX_READ_BYTES = 256 * 1024  # erzeugte Dateien sind klein; großes nicht ins UI

# Kodierungen, die der Editor lesen UND beim Speichern erhalten kann.
# cp1252 deckt Dateien von Windows-Agenten-PCs ab (Umlaute in .py/.json/.ini).
TEXT_ENCODINGS = ("utf-8", "utf-8-sig", "utf-16", "cp1252")


# Was im Workspace liegt, aber nichts im Datei-Panel zu suchen hat: die
# privaten SSH-Keys der Agenten-PCs, die Server-Zertifikate und die Chat-DB.
# Ohne diese Sperre zeigt ein Klick im Browser Key-Material an — und jede
# Lücke, die Requests unter der Dashboard-Origin erlaubt, kann es abziehen.
GESPERRT = {"keys", "ssl", "chat.db", "chat.db-wal", "chat.db-shm",
            # Zwischenspeicher des Dateiaustauschs (#57): meta.json trägt die
            # Zugriffsschlüssel der Abhol-URLs
            "austausch-speicher"}


class FilesError(Exception):
    """Ungültiger Pfad oder nicht lesbar — vom Router als 400/404 behandelt."""


def decode_text(data: bytes, truncated: bool = False) -> tuple[str, str]:
    """Bytes tolerant als Text dekodieren; nur echte Binärdaten ablehnen.

    Reihenfolge: UTF-16 (nur mit BOM), UTF-8 (mit/ohne BOM), cp1252.
    Bei angeschnittenen Dateien (truncated) darf die letzte Mehrbyte-Sequenz
    am Schnitt unvollständig sein — der Incremental-Decoder mit final=False
    schluckt genau das, ohne echte Fehler durchzuwinken.
    """
    final = not truncated
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return codecs.getincrementaldecoder("utf-16")().decode(data, final), "utf-16"
        except UnicodeDecodeError as exc:
            raise FilesError("Binärdatei — nutze Download") from exc
    if b"\x00" in data:
        raise FilesError("Binärdatei — nutze Download")
    enc = "utf-8-sig" if data[:3] == b"\xef\xbb\xbf" else "utf-8"
    try:
        return codecs.getincrementaldecoder("utf-8-sig")().decode(data, final), enc
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp1252"), "cp1252"
    except UnicodeDecodeError as exc:
        raise FilesError("Binärdatei — nutze Download") from exc


def encode_text(content: str, encoding: str) -> bytes:
    """Editor-Inhalt in der ursprünglichen Kodierung der Datei zurückschreiben."""
    if encoding not in TEXT_ENCODINGS:
        encoding = "utf-8"
    try:
        return content.encode(encoding)
    except UnicodeEncodeError as exc:
        raise FilesError(
            f"Inhalt enthält Zeichen, die {encoding} nicht darstellen kann"
        ) from exc


def _safe(relpath: str) -> Path:
    rel = (relpath or "").lstrip("/")
    p = (WORKSPACE / rel).resolve()
    if not (p == WORKSPACE or WORKSPACE in p.parents):
        raise FilesError(f"Pfad verlässt den Workspace: {relpath}")
    if p != WORKSPACE and p.relative_to(WORKSPACE).parts[0] in GESPERRT:
        raise FilesError(f"gesperrter Bereich: {relpath}")
    return p


def list_dir(relpath: str = "") -> dict[str, Any]:
    """Ein Verzeichnis auflisten (Ordner zuerst, alphabetisch)."""
    base = _safe(relpath)
    if not base.exists():
        raise FilesError(f"nicht gefunden: {relpath}")
    if not base.is_dir():
        raise FilesError(f"kein Verzeichnis: {relpath}")
    entries = []
    for child in sorted(base.iterdir(), key=lambda c: (c.is_file(), c.name.lower())):
        if child.name.startswith("."):
            continue
        if base == WORKSPACE and child.name in GESPERRT:
            continue
        is_dir = child.is_dir()
        try:
            groesse = None if is_dir else child.stat().st_size
        except OSError:  # Bug-Hunt N1: toter Link ließ das ganze Listing 500 werfen
            groesse = None
        entries.append(
            {
                "name": child.name,
                "path": str(child.relative_to(WORKSPACE)),
                "type": "dir" if is_dir else "file",
                "size": groesse,
            }
        )
    rel = str(base.relative_to(WORKSPACE)) if base != WORKSPACE else ""
    return {"path": rel, "entries": entries}


def read_file(relpath: str) -> dict[str, Any]:
    """Textinhalt einer Datei (begrenzt) zurückgeben."""
    p = _safe(relpath)
    if not p.is_file():
        raise FilesError(f"keine Datei: {relpath}")
    size = p.stat().st_size
    truncated = size > MAX_READ_BYTES
    data = p.read_bytes()[:MAX_READ_BYTES]
    text, encoding = decode_text(data, truncated)
    return {
        "path": relpath,
        "content": text,
        "truncated": truncated,
        "size": size,
        "encoding": encoding,
    }


def write_file(relpath: str, content: str, encoding: str = "utf-8",
               neu: bool = False) -> dict[str, Any]:
    """Editor-Speichern: Datei komplett überschreiben (Kodierung der Datei erhalten).

    `neu=True` (Datei-Panel „Neue Datei"): vorhandene Dateien werden NICHT
    angefasst — Bug-Hunt 22.10.2026: ein vorhandener Name wurde sonst
    kommentarlos auf 0 Byte gekürzt."""
    p = _safe(relpath)
    if p.is_dir():
        raise FilesError(f"ist ein Verzeichnis: {relpath}")
    if neu and (p.exists() or p.is_symlink()):
        raise FilesError(f"existiert schon: {relpath}")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(encode_text(content, encoding))
    return {"path": relpath, "size": p.stat().st_size}


def file_path(relpath: str) -> Path:
    """Geprüfter absoluter Pfad einer existierenden Datei (für Downloads)."""
    p = _safe(relpath)
    if not p.is_file():
        raise FilesError(f"keine Datei: {relpath}")
    return p


def make_dir(relpath: str) -> dict[str, Any]:
    """Neues Verzeichnis (inkl. Zwischenebenen) anlegen."""
    p = _safe(relpath)
    if p.exists():
        raise FilesError(f"existiert schon: {relpath}")
    p.mkdir(parents=True)
    return {"path": str(p.relative_to(WORKSPACE))}


def _eintrag(relpath: str) -> Path:
    """Der angeklickte Eintrag selbst, NICHT sein Symlink-Ziel (Bug-Hunt
    22.10.2026): `_safe` löst auf, und delete/rename trafen dadurch den
    echten Ordner hinter einem Link. Der Elternordner muss im Workspace
    liegen (und nicht gesperrt sein); der Link darf zeigen, wohin er will."""
    rel = (relpath or "").lstrip("/")
    roh = WORKSPACE / rel
    if roh.is_symlink():
        _safe(str(Path(rel).parent))
        return roh
    return _safe(relpath)


def rename(relpath: str, new_relpath: str) -> dict[str, Any]:
    """Datei/Ordner umbenennen bzw. verschieben (beides workspace-intern)."""
    src = _eintrag(relpath)
    dst = _safe(new_relpath)
    if not (src.exists() or src.is_symlink()):
        raise FilesError(f"nicht gefunden: {relpath}")
    if dst.exists() or dst.is_symlink():
        raise FilesError(f"Ziel existiert schon: {new_relpath}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    src.rename(dst)
    return {"path": str(dst.relative_to(WORKSPACE))}


def delete(relpath: str) -> dict[str, Any]:
    """Datei oder Ordner (rekursiv) löschen; ein Symlink wird nur ausgehängt."""
    p = _eintrag(relpath)
    if p == WORKSPACE:
        raise FilesError("Workspace-Wurzel kann nicht gelöscht werden")
    if p.is_symlink():
        p.unlink()
    elif p.is_dir():
        shutil.rmtree(p)
    elif p.exists():
        p.unlink()
    else:
        raise FilesError(f"nicht gefunden: {relpath}")
    return {"deleted": relpath}


# --- Ordner-Upload (Issue #84) -------------------------------------------------
# Ein Ordner kommt als Folge einzelner Datei-Uploads, jede mit ihrem Pfad
# relativ zum Zielordner (`relpath=projekt/sub/datei.txt`). Jeder Teil wird
# EINZELN geprüft — kein „..", nichts Absolutes, keine Laufwerksbuchstaben,
# keine Steuerzeichen — und erst dann unterhalb des Ziels angelegt. Für
# Windows-Ziele kommen die reservierten Namen und verbotenen Zeichen dazu:
# abgewiesen, nicht still umbenannt (sonst stimmt die Struktur nicht mehr).
RELPFAD_MAX_TIEFE = 32
_STEUERZEICHEN_PFAD = re.compile(r"[\x00-\x1f\x7f]")
_WINDOWS_VERBOTEN = re.compile(r'[<>:"|?*]')
_WINDOWS_RESERVIERT = re.compile(r"^(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])(\..*)?$", re.I)
_LAUFWERK = re.compile(r"^[A-Za-z]:")


class SchonDa(FilesError):
    """Ziel existiert, und der Upload soll Vorhandenes behalten (#84)."""


def relpfad_teile(relpath: str, windows: bool = False) -> list[str]:
    """Relativen Upload-Pfad in geprüfte Teile zerlegen (Trenner / und \\)."""
    roh = str(relpath or "")
    if not roh.strip():
        raise FilesError("relativer Pfad fehlt")
    if roh.startswith(("/", "\\")) or _LAUFWERK.match(roh):
        raise FilesError(f"absoluter Pfad nicht erlaubt: {relpath}")
    if _STEUERZEICHEN_PFAD.search(roh):
        raise FilesError(f"Steuerzeichen im Pfad: {relpath!r}")
    teile = re.split(r"[/\\]", roh)
    if len(teile) > RELPFAD_MAX_TIEFE:
        raise FilesError(f"Pfad zu tief verschachtelt (höchstens {RELPFAD_MAX_TIEFE} Ebenen): {relpath}")
    for teil in teile:
        if teil in ("", ".", ".."):
            raise FilesError(f"ungültiger Pfadteil {teil!r} in {relpath}")
        if len(teil.encode("utf-8")) > 255:
            raise FilesError(f"Name zu lang: {teil[:40]}…")
        if windows and (_WINDOWS_VERBOTEN.search(teil) or _WINDOWS_RESERVIERT.match(teil)
                        or teil != teil.rstrip(" .")):
            raise FilesError(f"auf Windows nicht erlaubter Name: {teil}")
    return teile


def _unterordner(base: Path, teile: list[str]) -> Path:
    """Unterordner Schritt für Schritt anlegen. Ein Symlink unterwegs wird
    nicht verfolgt (er könnte aus dem Workspace führen) — erst prüfen, dann
    anlegen, nie umgekehrt."""
    aktuell = base
    for teil in teile:
        aktuell = aktuell / teil
        if aktuell.is_symlink():
            raise FilesError(f"Symlink im Zielpfad: {aktuell.relative_to(WORKSPACE)}")
        try:
            aktuell.mkdir(exist_ok=True)
        except FileExistsError as exc:
            raise FilesError(f"kein Ordner, sondern eine Datei: {aktuell.relative_to(WORKSPACE)}") from exc
    return aktuell


def upload_ziel(rel_dir: str, filename: str, relpath: str | None = None) -> Path:
    """Zielpfad eines Uploads in einem Workspace-Verzeichnis; der Dateiname
    wird auf den Basename gekürzt. Getrennt von save_upload, damit der
    gestreamte Upload (app/upload.py, #48) dieselben Prüfungen durchläuft.
    Mit `relpath` (Ordner-Upload, #84) entscheidet der relative Pfad über
    Unterordner und Namen; die Unterordner werden angelegt."""
    base = _safe(rel_dir)
    if not base.exists():
        # Zielordner anlegen (Bug-Hunt 22.10.2026): der Chat lädt nach
        # uploads/chat/<Datum>, und den Tagesordner legte niemand an —
        # Anhänge scheiterten immer mit „kein Verzeichnis".
        base.mkdir(parents=True, exist_ok=True)
    if not base.is_dir():
        raise FilesError(f"kein Verzeichnis: {rel_dir}")
    if relpath:
        teile = relpfad_teile(relpath)
        if base == WORKSPACE and teile[0] in GESPERRT:
            raise FilesError(f"gesperrter Bereich: {teile[0]}")
        ordner = _safe(str(_unterordner(base, teile[:-1]).relative_to(WORKSPACE)))
        dest = ordner / teile[-1]
        if dest.is_symlink():
            raise FilesError(f"Symlink am Ziel: {dest.relative_to(WORKSPACE)}")
        return dest
    # Review N: Path.name schützt nur vor "/" — Windows-Clients schicken
    # Backslash-Pfade, und "." / ".." wären sonst gültige Zielnamen.
    safe_name = Path(filename or "upload").name.replace("\\", "_").strip()
    if not safe_name or safe_name in {".", ".."}:
        safe_name = "upload"
    dest = base / safe_name
    if dest.is_symlink():
        # Bug-Hunt M24: geschrieben wurde DURCH den Link — auch nach außerhalb
        raise FilesError(f"Symlink am Ziel: {dest.relative_to(WORKSPACE)}")
    if dest.relative_to(WORKSPACE).parts[0] in GESPERRT:
        # Review N: ein Upload in die Workspace-Wurzel konnte chat.db
        # oder keys/ überschreiben — _safe prüfte nur das Zielverzeichnis.
        raise FilesError(f"gesperrter Bereich: {safe_name}")
    return dest


def vorhanden(rel_dir: str, namen: list[str]) -> list[str]:
    """Welche der relativen Pfade unter `rel_dir` schon existieren (#84) — für
    die Rückfrage vor einem Ordner-Upload und für „Vorhandenes behalten".
    Ungültige Pfade gelten als nicht vorhanden (der Upload weist sie ab)."""
    base = _safe(rel_dir)
    da = []
    for name in namen[:VORHANDEN_MAX]:
        try:
            teile = relpfad_teile(name)
        except FilesError:
            continue
        p = base.joinpath(*teile)
        if p.is_symlink():
            da.append(name)  # belegt — aber nie dahinter nachsehen
            continue
        try:
            # über einen Symlink unterwegs nicht verraten, was draußen liegt
            p = _safe(str(p.relative_to(WORKSPACE)))
        except FilesError:
            continue
        if p.exists():
            da.append(name)
    return da


VORHANDEN_MAX = 20000


def save_upload(rel_dir: str, filename: str, data: bytes) -> dict[str, Any]:
    """Upload aus dem Speicher (kleine Inhalte); große laufen über app/upload.py."""
    dest = upload_ziel(rel_dir, filename)
    dest.write_bytes(data)
    return {"path": str(dest.relative_to(WORKSPACE)), "size": len(data)}


# --- Suche (Issue #45) -------------------------------------------------------
# Das Datei-Panel konnte nur Ebene für Ebene blättern — wer den Ort einer
# Datei nicht kennt, klickte sich am Handy durch. Die Suche ist READ-ONLY,
# bleibt unterhalb des angegebenen Pfads (über _safe) und hat Treffer- und
# Zeitdeckel, damit ein großer Workspace den Tab nicht festhält.
SUCHE_MAX_TREFFER = 500
SUCHE_MAX_SEKUNDEN = 20.0
SUCHE_MAX_INHALT_BYTES = 5 * 1024 * 1024  # größere Dateien werden nicht durchsucht
SUCHE_MAX_Q = 200
SUCHE_AUSGELASSEN = {"node_modules", "__pycache__"}  # neben allem, was mit "." beginnt
_UNGUELTIG_IN_Q = re.compile(r"[\x00-\x1f\x7f]")


def pruefe_suchbegriff(q: str) -> str:
    """Suchbegriff normalisieren: nicht leer, nicht zu lang, keine
    Steuerzeichen (die Remote-Suche gibt ihn an eine Shell weiter — zusätzlich
    zu shlex.quote soll hier schon nichts Krummes durchkommen)."""
    q = (q or "").strip()
    if not q:
        raise FilesError("Suchbegriff fehlt")
    if len(q) > SUCHE_MAX_Q:
        raise FilesError(f"Suchbegriff zu lang (max. {SUCHE_MAX_Q} Zeichen)")
    if _UNGUELTIG_IN_Q.search(q):
        raise FilesError("Suchbegriff enthält Steuerzeichen")
    return q


def erste_treffer_zeile(data: bytes, q: str, truncated: bool = False) -> tuple[int, str] | None:
    """(Zeilennummer, Zeile) des ersten Vorkommens von q (ohne Groß/Klein)
    in Textdaten; None bei Binärdaten oder ohne Treffer."""
    try:
        text, _ = decode_text(data, truncated)
    except FilesError:
        return None
    nadel = q.lower()
    for nr, zeile in enumerate(text.splitlines(), 1):
        if nadel in zeile.lower():
            return nr, zeile.strip()[:200]
    return None


def suche(relpath: str, q: str, inhalt: bool = False,
          limit: int = SUCHE_MAX_TREFFER, frist: float = SUCHE_MAX_SEKUNDEN) -> dict[str, Any]:
    """Rekursiv ab `relpath` nach Namen (Teilstring, ohne Groß/Klein) oder —
    mit `inhalt` — nach Textinhalt suchen. Ergebnis: Treffer mit Pfad relativ
    zum Workspace, bei Inhaltstreffern die erste passende Zeile."""
    q = pruefe_suchbegriff(q)
    base = _safe(relpath)
    if not base.is_dir():
        raise FilesError(f"kein Verzeichnis: {relpath}")
    nadel = q.lower()
    treffer: list[dict[str, Any]] = []
    gekuerzt = False
    start = time.monotonic()
    for wurzel, dirs, dateien in os.walk(base):
        wurzel_p = Path(wurzel)
        # Ausgelassenes aus dem Abstieg nehmen (in-place, so wirkt es bei os.walk)
        dirs[:] = sorted(
            d for d in dirs
            if not d.startswith(".") and d not in SUCHE_AUSGELASSEN
            and not (wurzel_p == WORKSPACE and d in GESPERRT)
        )
        kandidaten = ([(d, True) for d in dirs] if not inhalt else []) + \
                     [(f, False) for f in sorted(dateien) if not f.startswith(".")]
        for name, ist_dir in kandidaten:
            if time.monotonic() - start > frist or len(treffer) >= limit:
                gekuerzt = True
                break
            if not ist_dir and wurzel_p == WORKSPACE and name in GESPERRT:
                continue
            p = wurzel_p / name
            eintrag: dict[str, Any] = {
                "name": name,
                "path": str(p.relative_to(WORKSPACE)),
                "type": "dir" if ist_dir else "file",
                "size": None,
            }
            if inhalt:
                # Bug-Hunt M23: einem Link folgte read_bytes aus dem Workspace
                # hinaus (bzw. nach keys/) — mit wiederholten Suchbegriffen ließ
                # sich so z. B. ein privater Schlüssel zeilenweise auslesen
                if p.is_symlink():
                    continue
                try:
                    st = p.stat()
                except OSError:
                    continue
                if not p.is_file() or st.st_size > SUCHE_MAX_INHALT_BYTES:
                    continue
                try:
                    fund = erste_treffer_zeile(p.read_bytes(), q)
                except OSError:
                    continue
                if fund is None:
                    continue
                eintrag["size"] = st.st_size
                eintrag["zeile"], eintrag["text"] = fund
            else:
                if nadel not in name.lower():
                    continue
                if not ist_dir:
                    try:
                        eintrag["size"] = p.stat().st_size
                    except OSError:
                        pass
            treffer.append(eintrag)
        if gekuerzt:
            break
    rel = str(base.relative_to(WORKSPACE)) if base != WORKSPACE else ""
    return {"path": rel, "q": q, "inhalt": bool(inhalt), "treffer": treffer,
            "gekuerzt": gekuerzt, "dauer": round(time.monotonic() - start, 3)}
