"""Ordner als ZIP herunterladen (app/zipstrom.py):

    cd backend && python -m tests.test_zipstrom

Geprüft wird das fertige Archiv (mit zipfile wieder ausgepackt): Inhalt,
leere Ordner, Unterordner, gestreamt in mehreren Stücken, Symlinks nicht
verfolgt, gesperrte Bereiche an der Workspace-Wurzel draußen, unlesbare
Dateien als Zeile in _DOWNLOAD_FEHLER.txt — für Workspace und SFTP.
"""
from __future__ import annotations

import asyncio
import io
import os
import shutil
import stat
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import zipstrom  # noqa: E402
from tests.sftp_doppel import SftpDoppel  # noqa: E402


def _sammle(gen) -> tuple[bytes, int]:
    async def lauf():
        teile = [t async for t in gen]
        return b"".join(teile), len(teile)

    return asyncio.run(lauf())


def _baue(wurzel: Path) -> None:
    (wurzel / "projekt" / "src" / "tief").mkdir(parents=True)
    (wurzel / "projekt" / "leer").mkdir()
    (wurzel / "projekt" / "README.md").write_text("Hallo Ä\n", encoding="utf-8")
    (wurzel / "projekt" / ".env.beispiel").write_text("X=1\n")
    (wurzel / "projekt" / "src" / "tief" / "a.py").write_text("print(1)\n")
    # groß + schlecht komprimierbar → mehrere Stücke im Strom
    (wurzel / "projekt" / "src" / "blob.bin").write_bytes(os.urandom(2_500_000))
    (wurzel / "projekt" / "bild.png").write_bytes(b"\x89PNG" + os.urandom(1000))
    draussen = wurzel / "draussen"
    draussen.mkdir()
    (draussen / "geheim.txt").write_text("nicht mitnehmen")
    (wurzel / "projekt" / "link-datei").symlink_to(draussen / "geheim.txt")
    (wurzel / "projekt" / "link-ordner").symlink_to(draussen)


class TestWorkspace(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        _baue(self.tmp)

    def tearDown(self) -> None:
        for p in self.tmp.rglob("*"):
            if not p.is_symlink():
                p.chmod(0o700 if p.is_dir() else 0o600)
        shutil.rmtree(self.tmp)

    def _zip(self, base: Path, gesperrt=None, wurzel=None):
        daten, stuecke = _sammle(zipstrom.zip_strom(
            zipstrom.workspace_eintraege(base, gesperrt, wurzel)))
        return zipfile.ZipFile(io.BytesIO(daten)), stuecke

    def test_inhalt_ordner_und_strom(self):
        zf, stuecke = self._zip(self.tmp / "projekt")
        namen = set(zf.namelist())
        self.assertIn("README.md", namen)
        self.assertIn(".env.beispiel", namen)
        self.assertIn("src/tief/a.py", namen)
        self.assertIn("leer/", namen, "leere Ordner überleben")
        self.assertEqual(zf.read("README.md").decode(), "Hallo Ä\n")
        self.assertEqual(zf.read("src/blob.bin"), (self.tmp / "projekt/src/blob.bin").read_bytes())
        self.assertIsNone(zf.testzip())
        self.assertGreater(stuecke, 2, "gestreamt, nicht am Stück")
        self.assertEqual(zf.getinfo("bild.png").compress_type, zipfile.ZIP_STORED)
        self.assertEqual(zf.getinfo("src/tief/a.py").compress_type, zipfile.ZIP_DEFLATED)

    def test_symlinks_nicht_verfolgt(self):
        zf, _ = self._zip(self.tmp / "projekt")
        for n in zf.namelist():
            self.assertFalse(n.startswith("link-"), n)
            self.assertNotIn(b"nicht mitnehmen", zf.read(n) if not n.endswith("/") else b"")

    def test_gesperrt_an_der_wurzel(self):
        (self.tmp / "keys").mkdir()
        (self.tmp / "keys" / "id_ed25519").write_text("KEY")
        (self.tmp / "chat.db").write_text("DB")
        # gleicher Name tiefer drin ist NICHT gesperrt (wie files._safe)
        (self.tmp / "projekt" / "keys").mkdir()
        (self.tmp / "projekt" / "keys" / "ok.txt").write_text("ok")
        zf, _ = self._zip(self.tmp, {"keys", "chat.db"}, self.tmp)
        namen = zf.namelist()
        self.assertFalse(any(n.startswith("keys") for n in namen), namen)
        self.assertNotIn("chat.db", namen)
        self.assertIn("projekt/keys/ok.txt", namen)

    @unittest.skipIf(os.geteuid() == 0, "root liest alles")
    def test_unlesbare_datei_in_fehlerliste(self):
        p = self.tmp / "projekt" / "src" / "tief" / "a.py"
        p.chmod(0)
        zf, _ = self._zip(self.tmp / "projekt")
        self.assertNotIn("src/tief/a.py", zf.namelist())
        self.assertIn("src/tief/a.py", zf.read(zipstrom.FEHLER_DATEI).decode())
        self.assertIsNone(zf.testzip())

    def test_ohne_fehler_keine_fehlerdatei(self):
        zf, _ = self._zip(self.tmp / "projekt")
        self.assertNotIn(zipstrom.FEHLER_DATEI, zf.namelist())

    def test_name(self):
        self.assertEqual(zipstrom.zip_name("a/b/projekt"), "projekt.zip")
        self.assertEqual(zipstrom.zip_name("/home/x/projekt/"), "projekt.zip")
        self.assertEqual(zipstrom.zip_name(""), "workspace.zip")
        self.assertEqual(zipstrom.zip_name("/C:/Users/x/Daten"), "Daten.zip")


class _SftpMitReaddir(SftpDoppel):
    async def readdir(self, pfad):
        ort = self._lokal(pfad)
        aus = []
        for name in [".", ".."] + os.listdir(ort):
            st = (ort / name).lstat()
            aus.append(SimpleNamespace(filename=name, attrs=SimpleNamespace(
                permissions=st.st_mode, size=st.st_size, mtime=int(st.st_mtime))))
        return aus


class TestSftp(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.sftp = _SftpMitReaddir(self.tmp)
        _baue(self.tmp / "home")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp)

    def _zip(self):
        daten, _ = _sammle(zipstrom.zip_strom(zipstrom.sftp_eintraege(self.sftp, "/home/projekt")))
        return zipfile.ZipFile(io.BytesIO(daten))

    def test_inhalt_ohne_links(self):
        zf = self._zip()
        namen = set(zf.namelist())
        self.assertTrue({"README.md", "src/tief/a.py", "leer/", "src/", "src/tief/"} <= namen, namen)
        self.assertFalse(any(n.startswith("link-") for n in namen), namen)
        self.assertEqual(zf.read("src/blob.bin"), (self.tmp / "home/projekt/src/blob.bin").read_bytes())
        self.assertIsNone(zf.testzip())

    def test_abbruch_mitten_in_datei(self):
        # bei blob.bin scheitert der zweite Leseblock („Leitung weg")
        alt = zipstrom.LESE_STUECK
        zipstrom.LESE_STUECK = 300_000
        self.addCleanup(setattr, zipstrom, "LESE_STUECK", alt)
        roh_open = self.sftp.open

        def open_(pfad, modus="rb"):
            self.sftp.lese_stoerung = str(pfad).endswith("blob.bin")
            return roh_open(pfad, modus)

        self.sftp.open = open_
        zf = self._zip()
        fehler = zf.read(zipstrom.FEHLER_DATEI).decode()
        self.assertIn("src/blob.bin: unvollständig", fehler)
        self.assertEqual(fehler.count(": "), 1, fehler)
        self.assertEqual(zf.read("README.md").decode(), "Hallo Ä\n", "der Rest kommt trotzdem")
        self.assertIsNone(zf.testzip())

    def test_unlesbarer_unterordner(self):
        alt = self.sftp.readdir

        async def readdir(pfad):
            if str(pfad).endswith("/tief"):
                raise OSError("Permission denied")
            return await alt(pfad)

        self.sftp.readdir = readdir
        zf = self._zip()
        self.assertIn("src/tief/", zf.read(zipstrom.FEHLER_DATEI).decode())
        self.assertIn("README.md", zf.namelist())


if __name__ == "__main__":
    unittest.main(verbosity=2)
