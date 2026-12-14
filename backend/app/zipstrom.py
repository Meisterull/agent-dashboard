"""Ordner als ZIP herunterladen — gestreamt, ohne Zwischendatei.

Das Datei-Panel konnte nur einzelne Dateien herunterladen. Ein Ordner wird
hier beim Lesen zu einem ZIP gepackt und Stück für Stück an den Browser
geschickt: kein Platz im Container, kein Warten auf das ganze Archiv, auch
für Ordner im Gigabyte-Bereich. `zipfile` schreibt dafür in einen nicht
spulbaren Puffer (Datenbeschreiber nach jeder Datei, ZIP64 immer an).

Zwei Quellen, ein Packer:
  - Workspace (`workspace_eintraege`) über os.walk, nach `files._safe` —
    die gesperrten Bereiche (keys/, ssl/, chat.db …) bleiben draußen;
  - entfernte Maschine (`sftp_eintraege`) über SFTP readdir.
Symlinks werden in beiden Fällen NICHT verfolgt und nicht eingepackt: ein
Link im Projektordner könnte sonst aus ihm heraus (Home, /etc) zeigen.

Was sich nicht lesen ließ, steht am Ende in `_DOWNLOAD_FEHLER.txt` im
Archiv — ein Abbruch mitten im Strom ließe sich dem Browser sonst nicht
mehr mitteilen (der Status 200 ist da längst raus).

Gepackt wird im Thread (`asyncio.to_thread`): deflate auf einem Megabyte
blockierte sonst den Event-Loop (Terminals, SSE) für spürbare Zeit. Schon
komprimierte Formate werden nur gespeichert.
"""
from __future__ import annotations

import asyncio
import io
import os
import posixpath
import stat
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterator, Callable

# Ab dieser Puffergröße geht ein Stück an den Browser.
STUECK = 256 * 1024
LESE_STUECK = 1024 * 1024
FEHLER_DATEI = "_DOWNLOAD_FEHLER.txt"

# Schon komprimiert: deflate bringt nichts und kostet nur Zeit.
GESPEICHERT = {
    ".zip", ".gz", ".tgz", ".bz2", ".xz", ".zst", ".7z", ".rar", ".jar", ".whl",
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".avif",
    ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac",
    ".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi",
    ".pdf", ".docx", ".xlsx", ".pptx", ".odt", ".ods", ".apk", ".deb",
}


@dataclass
class Eintrag:
    """Ein Element des Ordners. `name` ist relativ, mit / getrennt."""

    name: str
    ordner: bool
    mtime: float = 0.0
    # liefert die Bytes der Datei; None bei Ordnern
    lese: Callable[[], AsyncIterator[bytes]] | None = None


class _Puffer(io.RawIOBase):
    """Nicht spulbares Ziel für zipfile; sammelt, bis wir abholen."""

    def __init__(self) -> None:
        self._daten = bytearray()

    def writable(self) -> bool:
        return True

    def write(self, b) -> int:
        self._daten += b
        return len(b)

    def __len__(self) -> int:
        return len(self._daten)

    def nimm(self) -> bytes:
        d = bytes(self._daten)
        self._daten.clear()
        return d


def zip_name(pfad: str) -> str:
    """Dateiname des Archivs: Ordnername + .zip (Wurzel → workspace.zip)."""
    name = posixpath.basename(str(pfad).replace("\\", "/").rstrip("/")) or "workspace"
    return f"{name}.zip"


def _zeit(mtime: float) -> tuple[int, int, int, int, int, int]:
    t = time.localtime(mtime) if mtime else time.localtime()
    if t.tm_year < 1980:  # ZIP kennt nichts davor
        return (1980, 1, 1, 0, 0, 0)
    return t[:6]


def _info(e: Eintrag) -> zipfile.ZipInfo:
    zi = zipfile.ZipInfo(e.name + ("/" if e.ordner else ""), date_time=_zeit(e.mtime))
    if e.ordner:
        zi.external_attr = (0o40755 << 16) | 0x10
        zi.compress_type = zipfile.ZIP_STORED
    else:
        zi.external_attr = 0o100644 << 16
        endung = posixpath.splitext(e.name)[1].lower()
        zi.compress_type = zipfile.ZIP_STORED if endung in GESPEICHERT else zipfile.ZIP_DEFLATED
    return zi


async def zip_strom(eintraege: AsyncIterator[Eintrag]) -> AsyncIterator[bytes]:
    """Packt die Einträge in ein ZIP und liefert es stückweise."""
    puf = _Puffer()
    fehler: list[str] = []
    zf = zipfile.ZipFile(puf, "w", allowZip64=True)
    try:
        async for e in eintraege:
            if e.ordner:
                zf.writestr(_info(e), b"")
            else:
                assert e.lese is not None
                quelle = e.lese()
                # Erstes Stück VOR dem Eintrag holen: was sich gar nicht öffnen
                # lässt, bekommt keinen leeren Eintrag, nur eine Fehlerzeile.
                try:
                    erstes = await quelle.__anext__()
                except StopAsyncIteration:
                    erstes = b""
                except Exception as exc:  # noqa: BLE001
                    fehler.append(f"{e.name}: nicht lesbar ({exc})")
                    continue
                schreiber = zf.open(_info(e), "w", force_zip64=True)
                try:
                    await asyncio.to_thread(schreiber.write, erstes)
                    async for teil in quelle:
                        await asyncio.to_thread(schreiber.write, teil)
                        if len(puf) >= STUECK:
                            yield puf.nimm()
                except Exception as exc:  # noqa: BLE001
                    fehler.append(f"{e.name}: unvollständig ({exc})")
                finally:
                    await asyncio.to_thread(schreiber.close)
            if len(puf) >= STUECK:
                yield puf.nimm()
        if fehler:
            zf.writestr(
                FEHLER_DATEI,
                "Diese Dateien fehlen im Archiv oder sind unvollständig:\n\n"
                + "\n".join(fehler) + "\n",
            )
    finally:
        zf.close()
    if len(puf):
        yield puf.nimm()


# ---------------------------------------------------------------- Workspace

async def _lies_lokal(p: Path) -> AsyncIterator[bytes]:
    f = await asyncio.to_thread(open, p, "rb")
    try:
        while True:
            teil = await asyncio.to_thread(f.read, LESE_STUECK)
            if not teil:
                return
            yield teil
    finally:
        f.close()


async def workspace_eintraege(base: Path, gesperrt: set[str] | None = None,
                              wurzel: Path | None = None) -> AsyncIterator[Eintrag]:
    """Alles unter `base` (schon per files._safe geprüft). Liegt `base` an der
    Workspace-Wurzel, bleiben die gesperrten Namen draußen."""

    def sammle() -> list[tuple[str, bool, float, Path]]:
        liste: list[tuple[str, bool, float, Path]] = []
        for ordner, dirs, files in os.walk(base, followlinks=False):
            o = Path(ordner)
            if wurzel is not None and o == wurzel and gesperrt:
                dirs[:] = [d for d in dirs if d not in gesperrt]
                files = [f for f in files if f not in gesperrt]
            # Ordner-Links stehen in dirs, os.walk betritt sie nicht —
            # einpacken auch nicht
            dirs[:] = sorted(d for d in dirs if not (o / d).is_symlink())
            for d in dirs:
                p = o / d
                liste.append((p.relative_to(base).as_posix(), True, p.lstat().st_mtime, p))
            for f in sorted(files):
                p = o / f
                st = p.lstat()
                if not stat.S_ISREG(st.st_mode):  # Links, Sockets, FIFOs
                    continue
                liste.append((p.relative_to(base).as_posix(), False, st.st_mtime, p))
        return liste

    for name, ordner, mtime, p in await asyncio.to_thread(sammle):
        yield Eintrag(name, ordner, mtime, None if ordner else (lambda p=p: _lies_lokal(p)))


# ---------------------------------------------------------------- SFTP

async def _lies_sftp(sftp, pfad: str) -> AsyncIterator[bytes]:
    async with sftp.open(pfad, "rb") as f:
        while True:
            teil = await f.read(LESE_STUECK)
            if not teil:
                return
            yield teil


async def sftp_eintraege(sftp, base: str) -> AsyncIterator[Eintrag]:
    """Alles unter `base` auf der Maschine, Tiefe zuerst. readdir liefert die
    Attribute des Eintrags selbst (lstat) — Links erkennt man daran."""

    async def gehe(pfad: str, rel: str):
        try:
            namen = await sftp.readdir(pfad)
        except Exception as exc:  # noqa: BLE001
            # unlesbarer Unterordner: als Eintrag ohne Inhalt, der Packer
            # vermerkt ihn über eine Lesefunktion, die sofort scheitert
            async def kaputt(exc=exc):
                raise OSError(f"Ordner nicht lesbar: {exc}")
                yield b""  # pragma: no cover

            yield Eintrag(rel + "/" if rel else "(Ordner)", False, 0, kaputt)
            return
        namen = sorted((n for n in namen if n.filename not in (".", "..")),
                       key=lambda n: n.filename)
        for n in namen:
            modus = n.attrs.permissions or 0
            unter = posixpath.join(pfad, n.filename)
            name = f"{rel}/{n.filename}" if rel else n.filename
            mtime = getattr(n.attrs, "mtime", None) or 0
            if stat.S_ISDIR(modus):
                yield Eintrag(name, True, mtime)
                async for e in gehe(unter, name):
                    yield e
            elif stat.S_ISREG(modus):
                yield Eintrag(name, False, mtime, lambda unter=unter: _lies_sftp(sftp, unter))
            # Links, Geräte, Sockets: nicht verfolgt, nicht eingepackt

    async for e in gehe(base, ""):
        yield e
