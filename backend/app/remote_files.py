"""SFTP-Datei-Operationen auf den Agenten-PCs (Verbindungen aus agents.yaml).

Gegenstück zu app/files.py, nur remote: Auflisten, Lesen/Schreiben (Editor),
Download-Stream und Upload laufen über dieselben SSH-Credentials wie das
Browser-Terminal (ssh_bridge._agent_connection). Pfade sind absolute Pfade
auf dem Zielrechner; Startpunkt ist das Home-Verzeichnis des SSH-Users —
eine Workspace-Beschränkung wie im Container gibt es hier bewusst nicht,
der SSH-Key definiert die Rechte.
"""
from __future__ import annotations

import asyncio
import ntpath
import posixpath
import re
import shlex
import stat
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

from app.files import (
    SUCHE_MAX_SEKUNDEN, SUCHE_MAX_TREFFER, VORHANDEN_MAX, FilesError, SchonDa, decode_text,
    encode_text, pruefe_suchbegriff, relpfad_teile,
)
from app.ssh_bridge import _agent_connection
from app.ssh_connect import connect_ssh

CONNECT_TIMEOUT = 10
MAX_READ_BYTES = 512 * 1024  # Editor-Limit; Größeres nur als Download
CHUNK = 64 * 1024
# Wie lange eine ungenutzte SSH+SFTP-Verbindung offen bleibt (M15). Jeder Klick
# im Datei-Browser baute vorher einen kompletten Handshake auf — spürbar träge.
IDLE_TIMEOUT = 60.0


class RemoteFilesError(Exception):
    """Verbindungs- oder Dateifehler — vom Router als 4xx/502 behandelt."""


class _Verbindung:
    """Gecachte SSH+SFTP-Session eines Agenten."""

    __slots__ = ("conn", "sftp", "aktiv", "zuletzt", "aufraeumer", "waechter", "tot")

    def __init__(self, conn, sftp) -> None:
        self.conn = conn
        self.sftp = sftp
        self.aktiv = 0                 # laufende Operationen
        self.zuletzt = time.monotonic()
        self.aufraeumer: asyncio.Task | None = None
        self.waechter: asyncio.Task | None = None
        self.tot = False


_cache: dict[str, _Verbindung] = {}
_cache_lock = asyncio.Lock()  # nur der Aufbau ist exklusiv, nicht die Nutzung


def _lebt(v: _Verbindung) -> bool:
    if v.tot:
        return False
    pruef = getattr(v.conn, "is_closed", None)  # nicht in jeder asyncssh-Version
    if callable(pruef):
        try:
            return not pruef()
        except Exception:  # noqa: BLE001
            return False
    return True


def _schliesse(v: _Verbindung) -> None:
    v.tot = True
    try:
        v.sftp.exit()
    except Exception:  # noqa: BLE001
        pass
    try:
        v.conn.close()
    except Exception:  # noqa: BLE001
        pass


async def _ueberwache(agent_name: str, v: _Verbindung) -> None:
    """Stirbt die Verbindung (Netzabriss, Server-Neustart), sofort aus dem
    Cache nehmen — sonst hängt der nächste Klick an einer Leiche."""
    try:
        await v.conn.wait_closed()
    except Exception:  # noqa: BLE001
        pass
    v.tot = True
    if _cache.get(agent_name) is v:
        _cache.pop(agent_name, None)


async def _hole(agent_name: str) -> _Verbindung:
    """Gecachte Verbindung liefern oder neu aufbauen."""
    v = _cache.get(agent_name)
    if v is not None and _lebt(v):
        return v

    async with _cache_lock:
        v = _cache.get(agent_name)  # zweite Prüfung: jemand war schneller
        if v is not None and _lebt(v):
            return v
        if v is not None:
            _cache.pop(agent_name, None)
            _schliesse(v)

        conn_cfg = _agent_connection(agent_name) or {}
        if not conn_cfg.get("host"):
            raise RemoteFilesError(f"Keine SSH-Konfiguration für '{agent_name}'.")
        try:
            conn = await connect_ssh(conn_cfg)
        except Exception as exc:  # noqa: BLE001
            raise RemoteFilesError(f"SSH-Verbindung fehlgeschlagen: {exc}") from exc
        try:
            sftp = await conn.start_sftp_client()
        except Exception as exc:  # noqa: BLE001
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass
            raise RemoteFilesError(f"SFTP nicht verfügbar: {exc}") from exc
        v = _Verbindung(conn, sftp)
        v.waechter = asyncio.create_task(_ueberwache(agent_name, v))
        _cache[agent_name] = v
        return v


def verwerfe(agent_name: str) -> None:
    """Verbindung eines Agenten sofort schließen (Config-Wechsel, Fehler)."""
    _betriebssystem.pop(agent_name, None)
    v = _cache.pop(agent_name, None)
    if v is not None:
        if v.aufraeumer:
            v.aufraeumer.cancel()
        _schliesse(v)


async def _leerlauf(agent_name: str, v: _Verbindung) -> None:
    """Verbindung nach IDLE_TIMEOUT ohne Nutzung schließen."""
    try:
        while True:
            rest = IDLE_TIMEOUT - (time.monotonic() - v.zuletzt)
            if rest <= 0:
                break
            await asyncio.sleep(rest)
        if v.aktiv > 0:
            return
    except asyncio.CancelledError:
        return
    if _cache.get(agent_name) is v:
        _cache.pop(agent_name, None)
    _schliesse(v)


@asynccontextmanager
async def sftp_client(agent_name: str):
    """SFTP-Session für eine Verbindung aus agents.yaml (gecacht, M15)."""
    async with _nutze(agent_name) as v:
        yield v.sftp


@asynccontextmanager
async def _nutze(agent_name: str):
    """Gecachte Verbindung (SSH + SFTP) in Gebrauch nehmen — die Suche braucht
    neben SFTP auch die SSH-Verbindung selbst (find/grep auf der Maschine)."""
    v = await _hole(agent_name)
    v.aktiv += 1
    if v.aufraeumer:
        v.aufraeumer.cancel()
        v.aufraeumer = None
    try:
        yield v
    except BaseException:
        # Im Fehlerfall die Verbindung nicht weiterverwenden, wenn sie tot ist —
        # sonst hängt jeder weitere Klick an derselben Leiche.
        if not _lebt(v):
            verwerfe(agent_name)
        raise
    finally:
        v.aktiv = max(0, v.aktiv - 1)
        v.zuletzt = time.monotonic()
        if v.aktiv == 0 and not v.tot and _cache.get(agent_name) is v:
            try:
                v.aufraeumer = asyncio.create_task(_leerlauf(agent_name, v))
            except RuntimeError:  # Loop fährt gerade herunter
                pass


async def list_dir(agent_name: str, path: str = "") -> dict[str, Any]:
    """Verzeichnis auflisten (Ordner zuerst); leerer Pfad = Home-Verzeichnis."""
    async with sftp_client(agent_name) as sftp:
        base = str(await sftp.realpath(path or "."))
        try:
            names = await sftp.readdir(base)
        except Exception as exc:  # noqa: BLE001
            raise RemoteFilesError(f"nicht lesbar: {base} ({exc})") from exc
        entries = []
        for e in names:
            if e.filename in (".", ".."):
                continue
            perms = e.attrs.permissions or 0
            is_dir = stat.S_ISDIR(perms)
            entries.append(
                {
                    "name": e.filename,
                    "path": posixpath.join(base, e.filename),
                    "type": "dir" if is_dir else "file",
                    "size": None if is_dir else e.attrs.size,
                }
            )
        entries.sort(key=lambda x: (x["type"] != "dir", x["name"].lower()))
        parent = posixpath.dirname(base) if base != "/" else None
        return {"path": base, "parent": parent, "entries": entries}


async def read_file(agent_name: str, path: str) -> dict[str, Any]:
    """Textinhalt (begrenzt) für den Editor."""
    async with sftp_client(agent_name) as sftp:
        try:
            attrs = await sftp.stat(path)
            async with sftp.open(path, "rb") as f:
                data = await f.read(MAX_READ_BYTES)
        except Exception as exc:  # noqa: BLE001
            raise RemoteFilesError(f"nicht lesbar: {path} ({exc})") from exc
        size = attrs.size or 0
        truncated = size > MAX_READ_BYTES
        try:
            text, encoding = decode_text(data, truncated)
        except FilesError as exc:
            raise RemoteFilesError(str(exc)) from exc
        return {
            "path": path,
            "content": text,
            "truncated": truncated,
            "size": size,
            "encoding": encoding,
        }


async def write_file(
    agent_name: str, path: str, content: str, encoding: str = "utf-8",
    neu: bool = False,
) -> dict[str, Any]:
    """Editor-Speichern: Datei komplett überschreiben (Kodierung der Datei erhalten).
    `neu=True`: vorhandene Datei nie anfassen (Bug-Hunt 22.10.2026, s. files.write_file)."""
    try:
        data = encode_text(content, encoding)
    except FilesError as exc:
        raise RemoteFilesError(str(exc)) from exc
    async with sftp_client(agent_name) as sftp:
        if neu:
            try:
                await sftp.lstat(path)
            except Exception:  # noqa: BLE001 — gibt es nicht: gut
                pass
            else:
                raise RemoteFilesError(f"existiert schon: {path}")
        try:
            async with sftp.open(path, "wb") as f:
                await f.write(data)
        except Exception as exc:  # noqa: BLE001
            raise RemoteFilesError(f"nicht schreibbar: {path} ({exc})") from exc
        return {"path": path, "size": len(data)}


async def stream_file(agent_name: str, path: str) -> AsyncIterator[bytes]:
    """Datei-Inhalt chunk-weise für den Download streamen."""
    async with sftp_client(agent_name) as sftp:
        try:
            async with sftp.open(path, "rb") as f:
                while True:
                    chunk = await f.read(CHUNK)
                    if not chunk:
                        break
                    yield chunk
        except Exception as exc:  # noqa: BLE001
            raise RemoteFilesError(f"Download fehlgeschlagen: {path} ({exc})") from exc


async def make_dir(agent_name: str, path: str) -> dict[str, Any]:
    """Neues Verzeichnis (inkl. Zwischenebenen) anlegen."""
    async with sftp_client(agent_name) as sftp:
        try:
            await sftp.makedirs(path)
        except Exception as exc:  # noqa: BLE001
            raise RemoteFilesError(f"mkdir fehlgeschlagen: {path} ({exc})") from exc
        return {"path": path}


async def rename(agent_name: str, path: str, new_path: str) -> dict[str, Any]:
    """Datei/Ordner umbenennen bzw. verschieben (schlägt fehl, wenn Ziel existiert)."""
    async with sftp_client(agent_name) as sftp:
        try:
            await sftp.rename(path, new_path)
        except Exception as exc:  # noqa: BLE001
            raise RemoteFilesError(f"umbenennen fehlgeschlagen: {path} ({exc})") from exc
        return {"path": new_path}


async def _rmtree(sftp, path: str) -> None:
    for e in await sftp.readdir(path):
        if e.filename in (".", ".."):
            continue
        sub = posixpath.join(path, e.filename)
        if stat.S_ISDIR(e.attrs.permissions or 0):
            await _rmtree(sftp, sub)
        else:
            await sftp.remove(sub)
    await sftp.rmdir(path)


async def delete(agent_name: str, path: str) -> dict[str, Any]:
    """Datei oder Ordner (rekursiv) löschen."""
    async with sftp_client(agent_name) as sftp:
        try:
            # lstat statt stat (N13): einem Symlink aufs Verzeichnis würde
            # _rmtree sonst folgen und dessen Inhalt löschen — der Link selbst
            # bliebe stehen. Symlinks werden nur entfernt, nie verfolgt.
            attrs = await sftp.lstat(path)
            perms = attrs.permissions or 0
            if stat.S_ISDIR(perms):
                await _rmtree(sftp, path)
            else:
                await sftp.remove(path)
        except RemoteFilesError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise RemoteFilesError(f"löschen fehlgeschlagen: {path} ({exc})") from exc
        return {"deleted": path}


EINGANG_ORDNER = ".agent-dashboard/eingang"


async def eingang_upload(agent_name: str, filename: str, src) -> dict[str, Any]:
    """Upload aus dem Terminal (Issue #53): Datei in den Eingangsordner der
    Maschine (~/.agent-dashboard/eingang/<Datum>/) legen und den ABSOLUTEN
    Pfad zurückgeben — er wird in die Terminal-Eingabe eingefügt, der Agent
    sieht die Datei sofort und legt sie selbst an die richtige Stelle.
    Nie überschreiben (-2, -3 …), geschrieben über eine Teil-Datei."""
    from datetime import date

    from app import austausch  # Namensregeln + Teil-Datei wie beim Austausch

    try:
        name = austausch.sicherer_name(filename)
    except austausch.AustauschError:
        name = "upload"
    written = 0
    async with sftp_client(agent_name) as sftp:
        try:
            ordner = posixpath.join(EINGANG_ORDNER, date.today().isoformat())
            await sftp.makedirs(ordner, exist_ok=True)
            ordner = str(await sftp.realpath(ordner))
            datei, teil, ziel = await austausch._oeffne_teil(sftp, ordner, name)
        except Exception as exc:  # noqa: BLE001
            raise RemoteFilesError(f"Eingangsordner nicht nutzbar: {exc}") from exc
        try:
            try:
                while True:
                    chunk = await src.read(CHUNK)
                    if not chunk:
                        break
                    await datei.write(chunk)
                    written += len(chunk)
            finally:
                await datei.close()
            await sftp.rename(teil, ziel)
        except BaseException as exc:  # noqa: BLE001
            try:
                await sftp.remove(teil)
            except Exception:  # noqa: BLE001
                pass
            if not isinstance(exc, Exception):
                raise
            raise RemoteFilesError(f"Upload fehlgeschlagen: {name} ({exc})") from exc
    return {"path": austausch.anzeige_pfad(ziel), "size": written, "name": posixpath.basename(ziel)}


def _ist_windows_pfad(pfad: str) -> bool:
    """OpenSSH für Windows adressiert Laufwerke über SFTP als /C:/… — das
    reicht, um ein Windows-Ziel zu erkennen, ohne einen Befehl abzusetzen."""
    return bool(_WIN_SFTP.match(pfad.rstrip("/") + "/"))


async def _relpfad_ziel(sftp, directory: str, relpath: str) -> str:
    """Ordner-Upload (#84): relativen Pfad prüfen (Windows-Regeln auf
    Windows-Zielen), Unterordner anlegen, Zielpfad der Datei liefern."""
    basis = str(await sftp.realpath(directory or "."))
    try:
        teile = relpfad_teile(relpath, windows=_ist_windows_pfad(basis))
    except FilesError as exc:
        raise RemoteFilesError(str(exc)) from exc
    ordner = posixpath.join(basis, *teile[:-1])
    if len(teile) > 1:
        try:
            await sftp.makedirs(ordner, exist_ok=True)
        except Exception as exc:  # noqa: BLE001
            raise RemoteFilesError(f"Ordner nicht anlegbar: {ordner} ({exc})") from exc
    return posixpath.join(ordner, teile[-1])


async def upload_file(agent_name: str, directory: str, filename: str, src,
                      relpath: str | None = None, vorhanden: str = "ersetzen") -> dict[str, Any]:
    """Upload in ein Zielverzeichnis; `src` ist ein async Reader (UploadFile).
    `relpath` = Ordner-Upload (#84, Unterordner werden angelegt);
    `vorhanden="behalten"` legt exklusiv an und wirft SchonDa."""
    # Nur Basename verwenden — kein Pfad-Schmuggel über den Dateinamen. Auf
    # Windows-Zielen trennt auch "\" (N12), deshalb beide Konventionen.
    safe_name = ntpath.basename(posixpath.basename(filename or ""))
    if safe_name in ("", ".", ".."):
        safe_name = "upload"
    modus = "xb" if vorhanden == "behalten" else "wb"
    written = 0
    async with sftp_client(agent_name) as sftp:
        dest = (await _relpfad_ziel(sftp, directory, relpath) if relpath
                else posixpath.join(directory, safe_name))
        geoeffnet = False
        try:
            async with sftp.open(dest, modus) as f:
                geoeffnet = True
                while True:
                    chunk = await src.read(CHUNK)
                    if not chunk:
                        break
                    await f.write(chunk)
                    written += len(chunk)
        except BaseException as exc:  # noqa: BLE001
            if not geoeffnet:
                # Nichts angelegt — eine VORHANDENE Datei (exklusiv
                # gescheitert) darf das Aufräumen nicht treffen.
                if modus == "xb" and isinstance(exc, Exception) and await _existiert(sftp, dest):
                    raise SchonDa(dest) from exc
                if not isinstance(exc, Exception):
                    raise
                raise RemoteFilesError(f"Upload fehlgeschlagen: {dest} ({exc})") from exc
            # Abgebrochen (Grenze, Verbindung weg, Abbrechen im Browser, #48):
            # kein Bruchstück unter dem Zielnamen liegen lassen — eine halbe
            # 2-GB-Datei sieht im Listing aus wie eine fertige.
            try:
                await sftp.remove(dest)
            except Exception:  # noqa: BLE001
                pass
            if not isinstance(exc, Exception):
                raise
            raise RemoteFilesError(f"Upload fehlgeschlagen: {dest} ({exc})") from exc
    return {"path": dest, "size": written}


async def _existiert(sftp, pfad: str) -> bool:
    try:
        await sftp.lstat(pfad)
        return True
    except Exception:  # noqa: BLE001
        return False


async def vorhanden(agent_name: str, directory: str, namen: list[str]) -> list[str]:
    """Welche relativen Pfade unter `directory` schon existieren (#84)."""
    async with sftp_client(agent_name) as sftp:
        try:
            basis = str(await sftp.realpath(directory or "."))
        except Exception as exc:  # noqa: BLE001
            raise RemoteFilesError(f"Ordner nicht lesbar: {directory} ({exc})") from exc
        windows = _ist_windows_pfad(basis)
        tor = asyncio.Semaphore(16)

        async def pruefe(name: str) -> str | None:
            try:
                teile = relpfad_teile(name, windows=windows)
            except FilesError:
                return None
            async with tor:
                return name if await _existiert(sftp, posixpath.join(basis, *teile)) else None

        treffer = await asyncio.gather(*(pruefe(n) for n in namen[:VORHANDEN_MAX]))
    return [n for n in treffer if n]


async def eingang_ordner(agent_name: str, name: str) -> dict[str, Any]:
    """Ordner aus dem Terminal (#84): einen FREIEN Ordner im Eingang der
    Maschine (~/.agent-dashboard/eingang/<Datum>/<name>[-2 …]) exklusiv
    anlegen. Die Dateien folgen über upload_file mit relpath; der Pfad des
    Ordners kommt einmal in die Terminal-Eingabe."""
    from datetime import date

    from app import austausch

    try:
        sauber = austausch.sicherer_name(name)
    except austausch.AustauschError:
        sauber = "ordner"
    async with sftp_client(agent_name) as sftp:
        try:
            ordner = posixpath.join(EINGANG_ORDNER, date.today().isoformat())
            await sftp.makedirs(ordner, exist_ok=True)
            ordner = str(await sftp.realpath(ordner))
        except Exception as exc:  # noqa: BLE001
            raise RemoteFilesError(f"Eingangsordner nicht nutzbar: {exc}") from exc
        for nummer in range(1, 1000):
            kandidat = sauber if nummer == 1 else f"{sauber}-{nummer}"
            ziel = posixpath.join(ordner, kandidat)
            try:
                await sftp.mkdir(ziel)  # scheitert, wenn es ihn gibt — das ist der Anspruch
            except Exception as exc:  # noqa: BLE001
                if await _existiert(sftp, ziel):
                    continue
                raise RemoteFilesError(f"Ordner nicht anlegbar: {ziel} ({exc})") from exc
            return {"path": ziel, "anzeige": austausch.anzeige_pfad(ziel), "name": kandidat}
    raise RemoteFilesError(f"kein freier Ordnername für {sauber!r}")


# --- Suche auf der Maschine (Issue #45) ---------------------------------------
# SFTP kennt kein find — aber das Dashboard hat ohnehin die SSH-Verbindung je
# Maschine. Der Suchbegriff wird NIE in eine Shell-Zeile interpoliert, ohne
# vorher durch pruefe_suchbegriff (keine Steuerzeichen) UND shlex.quote zu
# gehen; auf Windows-Zielen (cmd.exe, kein shlex) zusätzlich eine enge
# Zeichen-Whitelist. Deckel: Treffer (head) + Zeit (Prozess wird beendet).
_betriebssystem: dict[str, str] = {}   # agent -> "posix" | "windows"
_AUSGELASSEN_REMOTE = (".git", "node_modules", "__pycache__")
_WINDOWS_ERLAUBT = re.compile(r"^[\w .,;=+@#~()\[\]{}äöüÄÖÜß-]+$")
_WINDOWS_PFAD_VERBOTEN = re.compile(r'["&|<>^%!\r\n]')
_WIN_SFTP = re.compile(r"^/([A-Za-z]):/")


async def _fuehre_aus(conn, befehl: str, frist: float) -> tuple[str, bool, str]:
    """Befehl auf der Maschine ausführen; (stdout, abgebrochen, stderr). Nach
    `frist` Sekunden wird der Prozess beendet und das bis dahin Gelesene
    geliefert. Bricht der Aufrufer ab (Browser weg), stirbt der Prozess mit."""
    proc = await conn.create_process(befehl, encoding=None)
    roh, fehler, abgebrochen = bytearray(), bytearray(), False

    async def _sammle(strom, ziel: bytearray) -> None:
        # Stückweise anhängen (Bug-Hunt 22.10.2026): mit EINEM read() bis EOF
        # ging beim Zeitdeckel alles schon Gelesene verloren — die Suche
        # meldete „0 Treffer" statt der bis dahin gefundenen.
        while True:
            try:
                stueck = await strom.read(65536)
            except TypeError:          # Strom ohne Größenargument (Tests/alte asyncssh)
                stueck = await strom.read()
            if not stueck:
                return
            ziel += stueck

    async def lese() -> None:
        await asyncio.gather(_sammle(proc.stdout, roh), _sammle(proc.stderr, fehler))

    try:
        try:
            await asyncio.wait_for(lese(), frist)
        except asyncio.TimeoutError:
            abgebrochen = True
    finally:
        for schritt in (proc.kill, proc.close):
            try:
                schritt()
            except Exception:  # noqa: BLE001
                pass

    def als_text(b) -> str:
        if isinstance(b, str):
            return b
        try:
            # abgeschnitten (Frist): halbes Zeichen am Ende verwerfen statt
            # die GANZE Ausgabe als cp1252 zu lesen (Bug-Hunt 14.12.)
            return decode_text(b, truncated=abgebrochen)[0]
        except FilesError:
            return b.decode("utf-8", "replace")
    return als_text(bytes(roh)), abgebrochen, als_text(bytes(fehler))


# Erkennt in EINEM Aufruf das System und ob find `-printf` kann (GNU). BSD-find
# (macOS) und BusyBox (Alpine) können es nicht. Bug-Hunt N2: bisher wurde das
# an der Fehlermeldung von find erkannt — die verschluckte aber `2>/dev/null`.
SYSTEM_PROBE = "uname -s; find . -maxdepth 0 -printf '%y' 2>/dev/null"


async def _system(agent_name: str, conn) -> str:
    """Einmal je Verbindung: "posix" (GNU-find), "posix-ohne-printf" oder
    "windows" (uname antwortet nicht)."""
    bekannt = _betriebssystem.get(agent_name)
    if bekannt:
        return bekannt
    try:
        text, _, _ = await _fuehre_aus(conn, SYSTEM_PROBE, 10)
        zeilen = text.split()
        if not zeilen:
            art = "windows"
        else:
            art = "posix" if zeilen[-1] == "d" else "posix-ohne-printf"
    except Exception:  # noqa: BLE001
        art = "windows"
    _betriebssystem[agent_name] = art
    return art


def _posix_befehl(base: str, q: str, inhalt: bool, limit: int) -> str:
    prune = " -o ".join(f"-name {shlex.quote(n)}" for n in _AUSGELASSEN_REMOTE)
    if inhalt:
        excl = " ".join(f"--exclude-dir={shlex.quote(n)}" for n in _AUSGELASSEN_REMOTE)
        # --null: Dateiname endet mit \0 statt „:" — Pfade mit Doppelpunkt
        # gingen sonst verloren (Bug-Hunt N3); GNU und BSD grep kennen es
        return (f"grep -rIn -i -m 1 --null {excl} -e {shlex.quote(q)} {shlex.quote(base)} "
                f"2>/dev/null | head -n {limit + 1}")
    muster = shlex.quote("*" + q + "*")
    return (f"find {shlex.quote(base)} \\( {prune} \\) -prune -o -iname {muster} "
            f"-printf '%y\\t%s\\t%p\\n' 2>/dev/null | head -n {limit + 1}")


def _posix_befehl_ohne_printf(base: str, q: str, limit: int) -> str:
    """BSD-find (macOS) kennt kein -printf: Pfade allein, Typ kommt per SFTP."""
    prune = " -o ".join(f"-name {shlex.quote(n)}" for n in _AUSGELASSEN_REMOTE)
    muster = shlex.quote("*" + q + "*")
    return (f"find {shlex.quote(base)} \\( {prune} \\) -prune -o -iname {muster} "
            f"-print 2>/dev/null | head -n {limit + 1}")


def _windows_pfad(sftp_pfad: str) -> str:
    """`/C:/Users/x` (SFTP-Form von OpenSSH für Windows) → `C:\\Users\\x`."""
    m = _WIN_SFTP.match(sftp_pfad)
    if m:
        return (m.group(1) + ":\\" + sftp_pfad[len(m.group(0)):]).replace("/", "\\")
    return sftp_pfad.replace("/", "\\")


def _sftp_pfad_von_windows(pfad: str) -> str:
    """`C:\\Users\\x` → `/C:/Users/x` — so bleibt das Panel bei EINER Pfadform."""
    p = pfad.strip().replace("\\", "/")
    if re.match(r"^[A-Za-z]:/", p):
        return "/" + p
    return p


def _parse_treffer(text: str, base: str, inhalt: bool, limit: int) -> tuple[list[dict], bool]:
    zeilen = [z for z in text.splitlines() if z.strip()]
    gekuerzt = len(zeilen) > limit
    treffer: list[dict[str, Any]] = []
    for z in zeilen[:limit]:
        if inhalt:
            if "\0" in z:  # grep --null: pfad\0zeile:text
                pfad, _, hinten = z.partition("\0")
                nr_text, _, rest = hinten.partition(":")
            else:  # ältere Form ohne --null
                pfad, nr_text, rest = (z.split(":", 2) + ["", ""])[:3]
            if not nr_text.isdigit():
                continue
            nr = int(nr_text)
            treffer.append({"name": posixpath.basename(pfad), "path": pfad, "type": "file",
                            "size": None, "zeile": nr, "text": rest.strip()[:200]})
        else:
            teile = z.split("\t", 2)
            if len(teile) == 3:
                typ, groesse, pfad = teile
                ist_dir = typ == "d"
                treffer.append({"name": posixpath.basename(pfad), "path": pfad,
                                "type": "dir" if ist_dir else "file",
                                "size": None if ist_dir else int(groesse or 0)})
            else:
                treffer.append({"name": posixpath.basename(z), "path": z,
                                "type": None, "size": None})
    # den Startpunkt selbst nicht als Treffer führen
    treffer = [t for t in treffer if t["path"] != base]
    return treffer, gekuerzt


async def suche(agent_name: str, path: str, q: str, inhalt: bool = False,
                limit: int = SUCHE_MAX_TREFFER, frist: float = SUCHE_MAX_SEKUNDEN) -> dict[str, Any]:
    """Rekursive Suche ab `path` (leer = Home) auf der Maschine: nach Namen
    (find) oder mit `inhalt` nach Text (grep, erste Trefferzeile je Datei)."""
    q = pruefe_suchbegriff(q)
    start = time.monotonic()
    async with _nutze(agent_name) as v:
        base = str(await v.sftp.realpath(path or "."))
        system = await _system(agent_name, v.conn)
        if system == "windows":
            if inhalt:
                raise RemoteFilesError("Inhaltssuche ist auf Windows-Maschinen nicht verfügbar")
            if not _WINDOWS_ERLAUBT.match(q):
                raise RemoteFilesError("Suchbegriff enthält auf Windows unzulässige Zeichen")
            wurzel = _windows_pfad(base)
            if _WINDOWS_PFAD_VERBOTEN.search(wurzel):
                raise RemoteFilesError("Pfad enthält unzulässige Zeichen")
            treffer: list[dict[str, Any]] = []
            gekuerzt = False
            for schalter, typ in (("/ad", "dir"), ("/a-d", "file")):
                text, abgebrochen, _ = await _fuehre_aus(
                    v.conn, f'dir /s /b {schalter} "{wurzel}\\*{q}*"', frist)
                zeilen = [z for z in text.splitlines() if z.strip()]
                gekuerzt = gekuerzt or abgebrochen or len(zeilen) > limit
                for z in zeilen[:limit]:
                    p = _sftp_pfad_von_windows(z)
                    treffer.append({"name": posixpath.basename(p), "path": p,
                                    "type": typ, "size": None})
            treffer = treffer[:limit]
        else:
            if inhalt or system == "posix":
                text, abgebrochen, _ = await _fuehre_aus(
                    v.conn, _posix_befehl(base, q, inhalt, limit), frist)
                treffer, gekuerzt = _parse_treffer(text, base, inhalt, limit)
            else:
                # kein GNU-find (macOS/BSD, BusyBox) → ohne -printf, Typ per SFTP
                text, abgebrochen, _ = await _fuehre_aus(
                    v.conn, _posix_befehl_ohne_printf(base, q, limit), frist)
                treffer, gekuerzt = _parse_treffer(text, base, False, limit)
                for t in treffer:
                    try:
                        attrs = await v.sftp.stat(t["path"])
                        ist_dir = stat.S_ISDIR(attrs.permissions or 0)
                        t["type"] = "dir" if ist_dir else "file"
                        t["size"] = None if ist_dir else attrs.size
                    except Exception:  # noqa: BLE001
                        t["type"] = "file"
            gekuerzt = gekuerzt or abgebrochen
    for t in treffer:
        if t.get("type") is None:
            t["type"] = "file"
    return {"path": base, "q": q, "inhalt": bool(inhalt), "treffer": treffer,
            "gekuerzt": gekuerzt, "dauer": round(time.monotonic() - start, 3)}
