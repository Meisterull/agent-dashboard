"""Ordner hochladen (Issue #84) — Stdlib + PyYAML:

    cd backend && python -m tests.test_issue_84

Abgedeckt:
  * relpfad_teile: jeder Teil einzeln geprüft — `..`, `.`, leere Teile,
    absolute Pfade, Laufwerksbuchstaben, UNC, Steuerzeichen werden
    abgewiesen; Windows-Regeln (reservierte Namen, verbotene Zeichen,
    Punkt/Leerzeichen am Ende) nur für Windows-Ziele
  * Workspace: Unterordner werden angelegt, Struktur bleibt; gesperrte
    Bereiche und Symlinks unterwegs/am Ziel werden abgewiesen; eine Datei
    an der Stelle eines Ordners ist ein Fehler
  * „Vorhandenes behalten": exklusives Anlegen, die vorhandene Datei bleibt
    unangetastet (auch nicht vom Aufräumen gelöscht); `vorhanden` liefert,
    was es schon gibt
  * Remote (SFTP-Doppel): relpath legt Unterordner an, Windows-Ziel (/C:/…)
    weist CON/aux.txt/„a:b" ab, behalten wirft SchonDa ohne zu löschen,
    `vorhanden` remote, Eingangsordner frei benannt (name, name-2)
  * Zustellen eines Ordner-Anhangs (deliver_upload): Struktur auf der
    Maschine, freier oberster Name, nie in einen vorhandenen Ordner
"""
from __future__ import annotations

import asyncio
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "backend"))

_TMP = Path(tempfile.mkdtemp(prefix="issue84-"))
os.environ["WORKSPACE_DIR"] = str(_TMP / "workspace")
os.environ["DATA_CONFIG_DIR"] = str(_TMP / "workspace" / "config")
(_TMP / "workspace").mkdir(parents=True)

from app import austausch, files, upload  # noqa: E402
from app import remote_files as rf  # noqa: E402
from app.files import FilesError, SchonDa  # noqa: E402
from app.remote_files import RemoteFilesError  # noqa: E402
from tests.sftp_doppel import SftpDoppel  # noqa: E402

WS = files.WORKSPACE


def lauf(coro):
    return asyncio.run(coro)


class _Quelle:
    def __init__(self, daten: bytes) -> None:
        self.daten = daten

    async def read(self, n: int) -> bytes:
        stueck, self.daten = self.daten[:n], self.daten[n:]
        return stueck


class RelpfadTests(unittest.TestCase):
    def test_gueltig(self):
        self.assertEqual(files.relpfad_teile("projekt/sub/datei.txt"), ["projekt", "sub", "datei.txt"])
        self.assertEqual(files.relpfad_teile("projekt\\sub\\d.txt"), ["projekt", "sub", "d.txt"])
        self.assertEqual(files.relpfad_teile("CON/aux.txt"), ["CON", "aux.txt"])  # posix: erlaubt

    def test_abgewiesen(self):
        for boese in ("../x", "a/../../etc/passwd", "a/./b", "a//b", "/etc/passwd", "\\\\server\\x",
                      "C:/Windows/x", "c:x", "a/b\x00c", "a/\nb", "", "   ", "a/" + "x" * 256):
            with self.subTest(boese=boese), self.assertRaises(FilesError):
                files.relpfad_teile(boese)

    def test_tiefe(self):
        with self.assertRaises(FilesError):
            files.relpfad_teile("/".join(["d"] * (files.RELPFAD_MAX_TIEFE + 1)))

    def test_windows_regeln(self):
        for boese in ("CON/x.txt", "a/aux.txt", "a/b:c.txt", "a/b?.txt", "ordner./x", "ordner /x",
                      "a/LPT1", "a/com9.log", "a/x|y"):
            with self.subTest(boese=boese), self.assertRaises(FilesError):
                files.relpfad_teile(boese, windows=True)
        self.assertEqual(files.relpfad_teile("Projekt/Konsole.txt", windows=True),
                         ["Projekt", "Konsole.txt"])


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        for p in WS.iterdir():
            if p.is_dir() and not p.is_symlink():
                shutil.rmtree(p)
            else:
                p.unlink()

    def schreibe(self, relpath, daten=b"x", rel_dir="ziel", vorhanden="ersetzen"):
        return lauf(upload.schreibe_lokal(rel_dir, "egal", _Quelle(daten), relpath, vorhanden))

    def test_struktur_bleibt(self):
        for rel, inhalt in (("projekt/a.txt", b"A"), ("projekt/sub/b.txt", b"B"),
                            ("projekt/sub/tief/c.bin", b"C" * 1000)):
            erg = self.schreibe(rel, inhalt)
            self.assertEqual(erg["path"], f"ziel/{rel}")
        self.assertEqual((WS / "ziel/projekt/sub/tief/c.bin").read_bytes(), b"C" * 1000)
        self.assertEqual((WS / "ziel/projekt/a.txt").read_bytes(), b"A")

    def test_traversal_serverseitig_abgewiesen(self):
        for boese in ("../ausbruch.txt", "a/../../ausbruch.txt", "/etc/x", "C:/x"):
            with self.subTest(boese=boese), self.assertRaises(FilesError):
                self.schreibe(boese)
        self.assertFalse((WS / "ausbruch.txt").exists())
        self.assertFalse((WS.parent / "ausbruch.txt").exists())

    def test_gesperrter_bereich(self):
        with self.assertRaises(FilesError):
            self.schreibe("keys/boese", rel_dir="")
        with self.assertRaises(FilesError):
            self.schreibe("chat.db", rel_dir="")

    def test_symlink_unterwegs_und_am_ziel(self):
        draussen = _TMP / "draussen"
        draussen.mkdir(exist_ok=True)
        (WS / "ziel").mkdir()
        (WS / "ziel" / "link").symlink_to(draussen)
        with self.assertRaises(FilesError):
            self.schreibe("link/x.txt")
        self.assertFalse((draussen / "x.txt").exists())
        (WS / "ziel" / "datei-link").symlink_to(draussen / "y.txt")
        with self.assertRaises(FilesError):
            self.schreibe("datei-link")
        self.assertFalse((draussen / "y.txt").exists())

    def test_datei_statt_ordner(self):
        self.schreibe("projekt", b"ich bin eine Datei")
        with self.assertRaises(FilesError):
            self.schreibe("projekt/x.txt")

    def test_behalten_laesst_vorhandenes_stehen(self):
        self.schreibe("p/a.txt", b"alt")
        with self.assertRaises(SchonDa):
            self.schreibe("p/a.txt", b"neu", vorhanden="behalten")
        self.assertEqual((WS / "ziel/p/a.txt").read_bytes(), b"alt")
        self.schreibe("p/b.txt", b"frisch", vorhanden="behalten")
        self.assertEqual((WS / "ziel/p/b.txt").read_bytes(), b"frisch")
        self.schreibe("p/a.txt", b"ersetzt")  # Vorgabe bleibt: ersetzen
        self.assertEqual((WS / "ziel/p/a.txt").read_bytes(), b"ersetzt")

    def test_vorhanden_unbekannter_modus(self):
        with self.assertRaises(FilesError):
            upload.pruefe_vorhanden("loeschen")

    def test_vorhanden_liste(self):
        self.schreibe("p/a.txt")
        self.assertEqual(files.vorhanden("ziel", ["p", "p/a.txt", "p/b.txt", "../ziel", "q"]),
                         ["p", "p/a.txt"])

    def test_vorhanden_verraet_nichts_von_draussen(self):
        draussen = _TMP / "draussen2"
        (draussen / "geheim").mkdir(parents=True, exist_ok=True)
        (WS / "ziel").mkdir()
        (WS / "ziel" / "link").symlink_to(draussen)
        self.assertEqual(files.vorhanden("ziel", ["link", "link/geheim", "link/nix"]), ["link"])

    def test_ohne_relpath_wie_bisher(self):
        erg = lauf(upload.schreibe_lokal("ziel", "../../b.txt", _Quelle(b"x")))
        self.assertEqual(erg["path"], "ziel/b.txt")


class RemoteTests(unittest.TestCase):
    def setUp(self):
        self.platte = SftpDoppel(_TMP / "platten" / self.id())
        platte = self.platte

        @asynccontextmanager
        async def sftp_client(_name):
            yield platte

        self._alt = rf.sftp_client
        rf.sftp_client = sftp_client

    def tearDown(self):
        rf.sftp_client = self._alt

    def lese(self, pfad):
        return self.platte._lokal(pfad).read_bytes()

    def test_relpath_legt_unterordner_an(self):
        erg = lauf(rf.upload_file("m", "/home/u", "egal", _Quelle(b"B"), "projekt/sub/b.txt"))
        self.assertEqual(erg["path"], "/home/u/projekt/sub/b.txt")
        self.assertEqual(self.lese("/home/u/projekt/sub/b.txt"), b"B")

    def test_traversal_remote_abgewiesen(self):
        with self.assertRaises(RemoteFilesError):
            lauf(rf.upload_file("m", "/home/u", "x", _Quelle(b"x"), "../../etc/passwd"))

    def test_windows_ziel(self):
        self.platte._lokal("/C:/Users/u").mkdir(parents=True)
        for boese in ("CON/x.txt", "p/aux.txt", "p/a:b.txt", "p/ende."):
            with self.subTest(boese=boese), self.assertRaises(RemoteFilesError):
                lauf(rf.upload_file("m", "/C:/Users/u", "x", _Quelle(b"x"), boese))
        erg = lauf(rf.upload_file("m", "/C:/Users/u", "x", _Quelle(b"W"), "Projekt/Unter/d.txt"))
        self.assertEqual(erg["path"], "/C:/Users/u/Projekt/Unter/d.txt")
        # dieselben Namen sind auf einem POSIX-Ziel erlaubt
        lauf(rf.upload_file("m", "/home/u", "x", _Quelle(b"P"), "p/a:b.txt"))

    def test_behalten_remote(self):
        lauf(rf.upload_file("m", "/home/u", "x", _Quelle(b"alt"), "p/a.txt"))
        with self.assertRaises(SchonDa):
            lauf(rf.upload_file("m", "/home/u", "x", _Quelle(b"neu"), "p/a.txt", "behalten"))
        self.assertEqual(self.lese("/home/u/p/a.txt"), b"alt")

    def test_vorhanden_remote(self):
        lauf(rf.upload_file("m", "/home/u", "x", _Quelle(b"a"), "p/a.txt"))
        self.assertEqual(lauf(rf.vorhanden("m", "/home/u", ["p", "p/a.txt", "p/z.txt", "../p"])),
                         ["p", "p/a.txt"])

    def test_eingang_ordner_frei_benannt(self):
        eins = lauf(rf.eingang_ordner("m", "Projekt"))
        zwei = lauf(rf.eingang_ordner("m", "Projekt"))
        self.assertEqual(eins["name"], "Projekt")
        self.assertEqual(zwei["name"], "Projekt-2")
        self.assertIn("/.agent-dashboard/eingang/", eins["path"])
        lauf(rf.upload_file("m", zwei["path"], "x", _Quelle(b"i"), "sub/d.txt", "behalten"))
        self.assertEqual(self.lese(zwei["path"] + "/sub/d.txt"), b"i")
        drei = lauf(rf.eingang_ordner("m", "../../boese"))
        self.assertEqual(drei["name"], "boese")


class ZustellTests(unittest.TestCase):
    def setUp(self):
        cfg = Path(os.environ["DATA_CONFIG_DIR"])
        cfg.mkdir(parents=True, exist_ok=True)
        (cfg / "agents.yaml").write_text(
            "agents:\n"
            "  - name: erp\n"
            "    connection: {type: ssh, host: 192.168.1.10, user: u, key_file: /nix}\n"
            "  - name: notebook\n"
            "    connection: {type: token}\n", encoding="utf-8")
        self.platte = SftpDoppel(_TMP / "zustell" / self.id())
        platte = self.platte

        @asynccontextmanager
        async def verbinde(_name):
            yield platte

        self.verbinde = verbinde
        self.quelle = _TMP / "anhang" / self.id() / "Projekt"
        (self.quelle / "sub").mkdir(parents=True)
        (self.quelle / "a.txt").write_bytes(b"A")
        (self.quelle / "sub" / "b.txt").write_bytes(b"B")

    def stelle(self, **kw):
        return lauf(austausch.stelle_ordner_zu(
            self.quelle, "erp", "ablage", verbinde=self.verbinde,
            mailbox_root=_TMP / "mb", **kw))

    def test_struktur_und_freier_name(self):
        erg = self.stelle()
        self.assertEqual(erg["ordner"], "/home/ablage/Projekt")
        self.assertEqual(len(erg["zugestellt"]), 2)
        self.assertEqual(self.platte._lokal("/home/ablage/Projekt/sub/b.txt").read_bytes(), b"B")
        zwei = self.stelle()
        self.assertEqual(zwei["ordner"], "/home/ablage/Projekt-2")
        self.assertEqual(self.platte._lokal("/home/ablage/Projekt/a.txt").read_bytes(), b"A")

    def test_symlink_im_ordner_wird_nicht_verfolgt(self):
        geheim = _TMP / "geheim.txt"
        geheim.write_bytes(b"geheim")
        (self.quelle / "link.txt").symlink_to(geheim)
        erg = self.stelle()
        self.assertEqual(sorted(z["name"] for z in erg["zugestellt"]), ["a.txt", "b.txt"])

    def test_token_maschine_abgelehnt(self):
        with self.assertRaises(austausch.AustauschError):
            lauf(austausch.stelle_ordner_zu(self.quelle, "notebook", verbinde=self.verbinde))


if __name__ == "__main__":
    unittest.main(verbosity=2)
