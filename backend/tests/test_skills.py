"""Globale Skills (app/skills.py, 27.12.2026, Stufe B).

Bibliothek (Name/Kopf/Pfade prüfen, anlegen, ändern, löschen, Repo-Skills
schreibgeschützt), ZIP (Import einzeln/mehrere/oben, Zip-Slip, versteckte
Dateien, ersetzen; Export in der Form für claude.ai), CLAUDE.md-Block (in
vorhandene/leere/fehlende Datei, Rest bleibt Zeichen für Zeichen, Entfernen)
und der Abgleich mit einer Maschine gegen ein SFTP-Doppel: Manifest, fremder
Skill bleibt (Konflikt), identischer wird übernommen, Aktualisieren entfernt
alte Dateien, Löschen nimmt nur eigene Dateien mit, Konto-Ordner bekommen den
Block, Skripte werden ausführbar.

    cd backend && python -m tests.test_skills
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from typing import Mapping

TMP = tempfile.mkdtemp(prefix="skills-test-")
os.environ["DATA_CONFIG_DIR"] = TMP
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import skills  # noqa: E402

REPO = Path(tempfile.mkdtemp(prefix="skills-repo-"))
skills._repo_wurzel = lambda: REPO  # type: ignore[assignment]


def md(name: str, beschreibung: str = "Wann es passt.") -> str:
    return f"---\nname: {name}\ndescription: {beschreibung}\n---\n\n# {name}\n"


def zip_aus(dateien: Mapping[str, str | bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, v in dateien.items():
            z.writestr(n, v)
    return buf.getvalue()


class FakeDatei:
    def __init__(self, fs, pfad, modus):
        self.fs, self.pfad, self.modus = fs, pfad, modus

    async def __aenter__(self):
        if "r" in self.modus and self.pfad not in self.fs.dateien:
            raise FileNotFoundError(self.pfad)
        return self

    async def __aexit__(self, *a):
        return False

    async def read(self, n=-1):
        return self.fs.dateien[self.pfad]

    async def write(self, daten):
        self.fs.eltern_da(self.pfad)
        self.fs.dateien[self.pfad] = bytes(daten)


class FakeSftp:
    """Minimaler SFTP-Client: Pfade relativ zum Home, Ordner explizit."""

    def __init__(self):
        self.dateien: dict[str, bytes] = {}
        self.ordner: set[str] = {""}
        self.rechte: dict[str, int] = {}

    def eltern_da(self, pfad):
        eltern = pfad.rsplit("/", 1)[0] if "/" in pfad else ""
        if eltern not in self.ordner:
            raise FileNotFoundError(eltern)

    async def exists(self, p):
        return p in self.dateien or p in self.ordner

    def open(self, p, modus):
        return FakeDatei(self, p, modus)

    async def makedirs(self, p, exist_ok=False):
        teile = p.split("/")
        for i in range(1, len(teile) + 1):
            self.ordner.add("/".join(teile[:i]))

    async def remove(self, p):
        del self.dateien[p]

    async def rmdir(self, p):
        if any(k.startswith(p + "/") for k in [*self.dateien, *self.ordner]):
            raise OSError("nicht leer")
        self.ordner.discard(p)

    async def chmod(self, p, m):
        self.rechte[p] = m

    async def posix_rename(self, a, b):
        self.dateien[b] = self.dateien.pop(a)

    async def listdir(self, p):
        tiefe = p.count("/") + 1
        namen = {k.split("/")[tiefe] for k in [*self.dateien, *self.ordner]
                 if k.startswith(p + "/") and k.count("/") >= tiefe}
        return [".", "..", *sorted(namen)]

    async def isdir(self, p):
        return p in self.ordner

    async def islink(self, p):
        return False


def lauf(coro):
    return asyncio.run(coro)


class Basis(unittest.TestCase):
    def setUp(self):
        import shutil
        for p in (skills.wurzel(), REPO):
            if p.exists():
                shutil.rmtree(p)
        REPO.mkdir(parents=True)


class TestBibliothek(Basis):
    def test_name_und_kopf(self):
        for gut in ("a", "rueckfragen-buendeln", "x1-2"):
            self.assertEqual(skills.pruefe_name(gut), gut)
        for schlecht in ("", "A", "-a", "a_b", "a/b", "..", "a" * 65):
            with self.assertRaises(skills.SkillFehler):
                skills.pruefe_name(schlecht)
        self.assertEqual(skills.kopf(md("x", "Eins")), {"name": "x", "description": "Eins"})
        self.assertEqual(skills.kopf("# ohne Kopf"), {})
        self.assertEqual(skills.kopf("---\nname: x\n"), {})  # nicht geschlossen
        with self.assertRaises(skills.SkillFehler):
            skills.pruefe_skill_md(md("y"), "x")  # Name passt nicht zum Ordner
        with self.assertRaises(skills.SkillFehler):
            skills.pruefe_skill_md("---\nname: x\n---\n", "x")  # description fehlt

    def test_relpfad(self):
        self.assertEqual(skills.pruefe_relpfad("scripts/pruefe.py"), "scripts/pruefe.py")
        for schlecht in ("../x", "/etc/passwd", "a/../../b", "C:/x", "a\\b", ".git/config", "a/.versteckt", ""):
            with self.assertRaises(skills.SkillFehler, msg=schlecht):
                skills.pruefe_relpfad(schlecht)

    def test_anlegen_aendern_loeschen(self):
        e = skills.neu("probe", "Zum Testen.")
        self.assertEqual(e["dateien"], ["SKILL.md"])
        with self.assertRaises(skills.SkillFehler):
            skills.neu("probe", "nochmal")
        skills.schreibe_datei("probe", "scripts/los.sh", "echo hi\n")
        skills.schreibe_datei("probe", skills.BLOCK_DATEI, "## Regel\n")
        e = [x for x in skills.liste() if x["name"] == "probe"][0]
        self.assertEqual(e["dateien"], [skills.BLOCK_DATEI, "SKILL.md", "scripts/los.sh"])
        self.assertTrue(e["block"])
        with self.assertRaises(skills.SkillFehler):
            skills.schreibe_datei("probe", "SKILL.md", "kaputt")  # ohne Kopf
        with self.assertRaises(skills.SkillFehler):
            skills.loesche_datei("probe", "SKILL.md")
        skills.loesche_datei("probe", "scripts/los.sh")
        self.assertFalse((skills.wurzel() / "probe" / "scripts").exists())  # leerer Ordner mit weg
        skills.loesche("probe")
        self.assertEqual([x["name"] for x in skills.liste()], [])

    def test_groesse(self):
        skills.neu("gross", "x")
        with self.assertRaises(skills.SkillFehler):
            skills.schreibe_datei("gross", "a.txt", "x" * (skills.MAX_SKILL + 1))

    def test_repo_skill_schreibgeschuetzt(self):
        (REPO / "dateiaustausch").mkdir()
        (REPO / "dateiaustausch" / "SKILL.md").write_text(md("dateiaustausch"))
        e = skills.liste()
        self.assertEqual([(x["name"], x["quelle"]) for x in e], [("dateiaustausch", "dashboard")])
        with self.assertRaises(skills.SkillFehler):
            skills.schreibe_datei("dateiaustausch", "SKILL.md", md("dateiaustausch", "neu"))
        with self.assertRaises(skills.SkillFehler):
            skills.loesche("dateiaustausch")
        self.assertIn("SKILL.md", skills.dateien("dateiaustausch"))


class TestZip(Basis):
    def test_import_ordner_und_export(self):
        roh = zip_aus({"rueckfragen/SKILL.md": md("rueckfragen"), "rueckfragen/LIESMICH.md": "x",
                       "rueckfragen/.DS_Store": "y", "__MACOSX/rueckfragen/._SKILL.md": "z"})
        e = skills.import_zip(roh)
        self.assertEqual(e[0]["dateien"], ["LIESMICH.md", "SKILL.md"])
        with self.assertRaises(skills.SkillFehler):
            skills.import_zip(roh)  # gibt es schon
        skills.import_zip(roh, ersetzen=True)
        z = zipfile.ZipFile(io.BytesIO(skills.export_zip(["rueckfragen"])))
        self.assertEqual(sorted(z.namelist()), ["rueckfragen/LIESMICH.md", "rueckfragen/SKILL.md"])

    def test_import_oben_und_mehrere(self):
        e = skills.import_zip(zip_aus({"SKILL.md": md("oben"), "x.txt": "1"}))
        self.assertEqual(e[0]["name"], "oben")
        e = skills.import_zip(zip_aus({"a/SKILL.md": md("a"), "b/SKILL.md": md("b"), "c/LIES.md": "ohne SKILL.md"}))
        self.assertEqual([x["name"] for x in e], ["a", "b"])

    def test_zip_slip_und_kaputt(self):
        for boese in ({"../boese/SKILL.md": md("boese")}, {"/abs/SKILL.md": md("abs")},
                      {"x/SKILL.md": md("y")}, {"leer.txt": "1"}):
            with self.assertRaises(skills.SkillFehler, msg=str(boese)):
                skills.import_zip(zip_aus(boese))
        with self.assertRaises(skills.SkillFehler):
            skills.import_zip(b"keine zip")
        self.assertFalse((Path(TMP).parent / "boese").exists())
        self.assertEqual(skills.liste(), [])

    def test_fehler_schreibt_nichts_halb(self):
        # zweiter Skill ungültig → auch der erste wird nicht angelegt
        with self.assertRaises(skills.SkillFehler):
            skills.import_zip(zip_aus({"a/SKILL.md": md("a"), "b/SKILL.md": "kaputt"}))
        self.assertEqual(skills.liste(), [])


class TestBlock(Basis):
    BLOCK = f"{skills.ANFANG}\nREGEL\n{skills.ENDE}"

    def test_einfuegen_ersetzen_entfernen(self):
        self.assertEqual(skills.setze_block(None, self.BLOCK), self.BLOCK + "\n")
        alt = "# Meine Regeln\n\n- eins\n"
        neu = skills.setze_block(alt, self.BLOCK)
        self.assertTrue(neu.startswith(alt))
        self.assertEqual(neu, alt + "\n" + self.BLOCK + "\n")
        neu2 = skills.setze_block(neu, f"{skills.ANFANG}\nANDERS\n{skills.ENDE}")
        self.assertIn("ANDERS", neu2)
        self.assertNotIn("REGEL", neu2)
        self.assertTrue(neu2.startswith(alt))
        self.assertEqual(skills.setze_block(neu, ""), alt)  # Block wieder weg
        self.assertEqual(skills.setze_block(alt, ""), alt)  # nichts zu tun
        # Block in der Mitte: davor und danach bleiben
        mitte = "A\n\n" + self.BLOCK + "\n\nB\n"
        self.assertEqual(skills.setze_block(mitte, self.BLOCK + "X"), "A\n\n" + self.BLOCK + "X\n\nB\n")

    def test_block_text_aus_skills(self):
        self.assertEqual(skills.block_text(), "")
        skills.neu("b", "x")
        skills.schreibe_datei("b", skills.BLOCK_DATEI, "## B-Regel\n")
        skills.neu("a", "x")
        skills.schreibe_datei("a", skills.BLOCK_DATEI, "## A-Regel\n")
        t = skills.block_text()
        self.assertTrue(t.startswith(skills.ANFANG) and t.endswith(skills.ENDE))
        self.assertLess(t.index("A-Regel"), t.index("B-Regel"))


class TestAbgleich(Basis):
    def test_verteilen_aktualisieren_loeschen(self):
        fs = FakeSftp()
        fs.dateien[".claude/CLAUDE.md"] = b"# eigene Regeln\n"
        fs.ordner |= {".claude", ".claude-firma"}
        skills.neu("probe", "x")
        skills.schreibe_datei("probe", "scripts/los.sh", "echo\n")
        skills.schreibe_datei("probe", skills.BLOCK_DATEI, "## Probe-Regel\n")
        e = lauf(skills.abgleich_sftp(fs, konto_ordner=[".claude-firma"]))
        self.assertEqual(e["geschrieben"], ["probe"])
        self.assertEqual(fs.dateien[".claude/skills/probe/scripts/los.sh"], b"echo\n")
        self.assertEqual(fs.rechte[".claude/skills/probe/scripts/los.sh"], 0o755)
        m = json.loads(fs.dateien[skills.MANIFEST])
        self.assertEqual(m["probe"]["dateien"], [skills.BLOCK_DATEI, "SKILL.md", "scripts/los.sh"])
        claude = fs.dateien[".claude/CLAUDE.md"].decode()
        self.assertTrue(claude.startswith("# eigene Regeln\n"))
        self.assertIn("Probe-Regel", claude)
        self.assertIn("Probe-Regel", fs.dateien[".claude-firma/CLAUDE.md"].decode())
        self.assertEqual(set(e["block"]), {".claude/CLAUDE.md", ".claude-firma/CLAUDE.md"})
        # zweiter Lauf: nichts zu tun
        e = lauf(skills.abgleich_sftp(fs, konto_ordner=[".claude-firma"]))
        self.assertEqual((e["geschrieben"], e["block"]), ([], []))
        # Datei weg im Skill → auf der Maschine auch weg
        skills.loesche_datei("probe", "scripts/los.sh")
        e = lauf(skills.abgleich_sftp(fs))
        self.assertEqual(e["geschrieben"], ["probe"])
        self.assertNotIn(".claude/skills/probe/scripts/los.sh", fs.dateien)
        # fremde Datei im Ordner überlebt das Löschen des Skills
        fs.dateien[".claude/skills/probe/notiz.txt"] = b"von Hand"
        skills.loesche("probe")
        e = lauf(skills.abgleich_sftp(fs, konto_ordner=[".claude-firma"]))
        self.assertEqual(e["entfernt"], ["probe"])
        self.assertNotIn(".claude/skills/probe/SKILL.md", fs.dateien)
        self.assertIn(".claude/skills/probe/notiz.txt", fs.dateien)
        self.assertEqual(fs.dateien[".claude/CLAUDE.md"].decode(), "# eigene Regeln\n")
        self.assertNotIn("probe", json.loads(fs.dateien[skills.MANIFEST]))

    def test_fremder_skill_bleibt(self):
        fs = FakeSftp()
        fs.ordner |= {".claude", ".claude/skills", ".claude/skills/eigen"}
        fs.dateien[".claude/skills/eigen/SKILL.md"] = md("eigen", "von Hand").encode()
        skills.neu("eigen", "aus der Bibliothek")
        e = lauf(skills.abgleich_sftp(fs))
        self.assertEqual(e["konflikte"], ["eigen"])
        self.assertIn(b"von Hand", fs.dateien[".claude/skills/eigen/SKILL.md"])
        self.assertNotIn("eigen", json.loads(fs.dateien[skills.MANIFEST]))
        # ist die SKILL.md dort identisch, übernimmt das Dashboard ihn
        fs.dateien[".claude/skills/eigen/SKILL.md"] = skills.dateien("eigen")["SKILL.md"]
        e = lauf(skills.abgleich_sftp(fs))
        self.assertEqual((e["konflikte"], e["geschrieben"]), ([], ["eigen"]))

    def test_windows_ohne_chmod_und_kaputtes_manifest(self):
        fs = FakeSftp()
        fs.ordner |= {".claude", ".claude/skills"}
        fs.dateien[skills.MANIFEST] = b"{kaputt"
        skills.neu("w", "x")
        skills.schreibe_datei("w", "scripts/a.ps1", "x")
        e = lauf(skills.abgleich_sftp(fs, posix=False))
        self.assertEqual(e["geschrieben"], ["w"])
        self.assertEqual(fs.rechte, {})
        self.assertNotIn(".claude/CLAUDE.md", fs.dateien)  # kein Block → keine Datei

    def test_fremde_liste(self):
        fs = FakeSftp()
        fs.ordner |= {".claude", ".claude/skills", ".claude/skills/bug-hunt", ".claude/skills/kaputt"}
        fs.dateien[".claude/skills/bug-hunt/SKILL.md"] = md("bug-hunt", "Fehlerjagd").encode()

        class V:
            sftp = fs

        class Ctx:
            async def __aenter__(self):
                return V

            async def __aexit__(self, *a):
                return False

        from app import remote_files
        alt = remote_files._nutze
        remote_files._nutze = lambda name: Ctx()  # type: ignore[assignment]
        try:
            self.assertEqual(lauf(skills.fremde("server")), [{"name": "bug-hunt", "description": "Fehlerjagd"}])
            e = lauf(skills.uebernehmen("server", ["bug-hunt"]))
            self.assertEqual(e[0]["name"], "bug-hunt")
            self.assertEqual(lauf(skills.fremde("server")), [])
        finally:
            remote_files._nutze = alt


if __name__ == "__main__":
    unittest.main(verbosity=2)
