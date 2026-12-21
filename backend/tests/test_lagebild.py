"""Tests für das Lagebild (scripts/lagebild.py + app/lagebild.py).

    cd backend && python -m tests.test_lagebild

Das Skript läuft gegen ein nachgebautes `claude` (LAGEBILD_CLAUDE), das jede
Anfrage mitschreibt und je nach Text antwortet — so lässt sich prüfen, WAS
das Modell zu sehen bekommt (Spoiler-Sperre), mit welchem Konto es läuft
und dass ein Doc nie überschrieben wird, bevor es abgeholt ist.
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HIER = Path(__file__).resolve()
sys.path.insert(0, str(HIER.parents[1]))
for _var in ("CLAUDE_CONFIG_DIR", "LAGEBILD_WURZEL", "LAGEBILD_CLAUDE"):
    os.environ.pop(_var, None)

_tmp = Path(tempfile.mkdtemp(prefix="lagebild-test-"))
os.environ["DATA_CONFIG_DIR"] = str(_tmp / "config")
(_tmp / "config").mkdir()
HOME = _tmp / "home"
HOME.mkdir()
os.environ["HOME"] = str(HOME)
WURZEL = HOME / "lagebild"
os.environ["LAGEBILD_WURZEL"] = str(WURZEL)
LOG = _tmp / "claude-log.jsonl"
MODUS = _tmp / "claude-modus.json"
FAKE = _tmp / "claude"
FAKE.write_text(f"""#!{sys.executable}
import json, os, sys
text = sys.stdin.read()
argv = sys.argv[1:]
modus = json.load(open({str(MODUS)!r})) if os.path.exists({str(MODUS)!r}) else {{}}
with open({str(LOG)!r}, "a") as f:
    f.write(json.dumps({{"argv": argv, "ccd": os.environ.get("CLAUDE_CONFIG_DIR"), "text": text}}) + "\\n")
def antwort(r):
    print(json.dumps({{"result": r, "total_cost_usd": 0.001, "is_error": False}}))
    sys.exit(0)
if "Lies mit dem Claude-Docs-Werkzeug" in text:
    if modus.get("abholen") == "kaputt":
        antwort('{{"gelesen": false, "fehler": "nicht gefunden"}}')
    antwort(json.dumps({{"gelesen": True, "neu": modus.get("neu", [])}}))
if "Ersetze mit dem Claude-Docs-Werkzeug" in text:
    antwort('{{"ok": true}}')
if "NEUES Doc" in text:
    antwort('{{"ok": true, "link": "https://claude.ai/artifact/ABCdef1234567890"}}')
if modus.get("form") == "kaputt":
    antwort("Hier ist die Seite ohne Format.")
if "# Vorhaben:" in text:
    antwort('''KURZ: Vorhaben kurz. Zweiter Satz.
## Ziel
Z.
## Wer wartet auf wen
W.
## Engpass
E.
## Das Wichtigste als Nächstes
N.
## Stand der Projekte
S.
```json
{{"abhaengigkeiten": [{{"von": "alpha", "braucht_von": "beta", "was": "Logo"}}]}}
```''')
antwort('''KURZ: Kurz über das Projekt. Zweiter Satz.
## Worum es geht
A.
## Stand
B.
## Offen
C.
## Entscheidungen
D.
## Braucht von / liefert an
E (vermutet).
## Nächster Schritt
F.
```json
{{"abhaengigkeiten": [{{"von": "alpha", "braucht_von": "beta", "was": "Logo"}}, {{"von": "alpha", "braucht_von": "gibtsnicht", "was": "x"}}]}}
```''')
""")
FAKE.chmod(0o755)
os.environ["LAGEBILD_CLAUDE"] = str(FAKE)

_spec = importlib.util.spec_from_file_location("lagebild_skript", HIER.parents[2] / "scripts" / "lagebild.py")
LB = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(LB)

from app import config, konten, projekte  # noqa: E402
from app import lagebild  # noqa: E402

GEHEIM = "TAETER-IST-DER-GAERTNER"
import shutil as _shutil  # noqa: E402
HAT_GIT = bool(_shutil.which("git"))   # im Container nicht — das Skript läuft ja auf der Maschine


def projekt(name: str, mit_git: bool = True) -> Path:
    p = _tmp / "projekte" / name
    p.mkdir(parents=True, exist_ok=True)
    (p / "folgen").mkdir(exist_ok=True)
    # nur schreiben, was fehlt: ein Neuschreiben änderte den Zeitstempel und
    # damit (über eine Sekundengrenze) den Fingerabdruck
    for datei, inhalt in (("CLAUDE.md", f"# {name}\nHarte Regel: keine Spoiler.\n"),
                          ("TODO.md", "- Symbolbild\n"), ("loesung.md", f"Lösung: {GEHEIM}\n"),
                          ("folgen/f1.md", GEHEIM)):
        if not (p / datei).exists():
            (p / datei).write_text(inhalt)
    if mit_git and HAT_GIT and not (p / ".git").exists():
        subprocess.run(["git", "init", "-q", str(p)], check=True)
        subprocess.run(["git", "-C", str(p), "-c", "user.name=t", "-c", "user.email=t@t",
                        "commit", "-q", "--allow-empty", "-m", "Erster Stand"], check=True)
    return p


def auftrag(**mehr) -> dict:
    a = {"modell": "haiku", "konto_ordner": ".claude-zweit",
         "konten_ordner": [".claude", ".claude-zweit"],
         "konten": {"konto1": {"name": "Firma", "ordner": None}},
         "projekte": [{"name": "alpha", "pfad": str(projekt("alpha")), "unterwegs": "konto1",
                       "sperre": ["loesung.md"]},
                      {"name": "beta", "pfad": str(projekt("beta")), "unterwegs": "", "sperre": ["loes*.md"]}],
         "vorhaben": [], "abhaengigkeiten": [], "gestrichen": [], "erledigt_unterwegs": []}
    a.update(mehr)
    return a


def anfragen() -> list[dict]:
    if not LOG.exists():
        return []
    return [json.loads(z) for z in LOG.read_text().splitlines()]


def lauf(a: dict) -> dict:
    WURZEL.mkdir(exist_ok=True)
    (WURZEL / ".auftrag.json").write_text(json.dumps(a))
    return LB.Lauf(a).los()


class Basis(unittest.TestCase):
    def setUp(self):
        import shutil
        shutil.rmtree(WURZEL, ignore_errors=True)
        shutil.rmtree(_tmp / "projekte", ignore_errors=True)
        LOG.unlink(missing_ok=True)
        MODUS.unlink(missing_ok=True)

    def modus(self, **m):
        MODUS.write_text(json.dumps(m))


class TestAntwortLesen(unittest.TestCase):
    def test_gute_antwort(self):
        text = ("KURZ: Eins. Zwei.\n" + "\n".join(f"## {a}\nx" for a in LB.PROJEKT_ABSCHNITTE)
                + '\n```json\n{"abhaengigkeiten": [{"von": "a", "braucht_von": "b", "was": "c"}]}\n```')
        r = LB.lies_antwort(text, LB.PROJEKT_ABSCHNITTE)
        self.assertEqual(r["kurz"], "Eins. Zwei.")
        self.assertEqual(r["abhaengigkeiten"], [{"von": "a", "braucht_von": "b", "was": "c"}])
        self.assertNotIn("```", r["rumpf"])

    def test_fehlender_abschnitt(self):
        text = "KURZ: x\n## Worum es geht\nx\n## Stand\nx"
        with self.assertRaises(LB.Formfehler):
            LB.lies_antwort(text, LB.PROJEKT_ABSCHNITTE)

    def test_ohne_kurz(self):
        with self.assertRaises(LB.Formfehler):
            LB.lies_antwort("## Ziel\nx", LB.VORHABEN_ABSCHNITTE)

    def test_json_antwort_mit_vorrede(self):
        self.assertEqual(LB.lies_json_antwort('Erledigt: {"ok": true}'), {"ok": True})
        with self.assertRaises(LB.Formfehler):
            LB.lies_json_antwort("nichts")


class TestMaterial(Basis):
    def test_sperre_und_unterordner_sieht_das_modell_nie(self):
        lauf(auftrag())
        texte = "\n".join(r["text"] for r in anfragen())
        self.assertIn("Harte Regel: keine Spoiler", texte)
        if HAT_GIT:
            self.assertIn("Erster Stand", texte)           # Git-Log
        self.assertNotIn(GEHEIM, texte)

    def test_gedaechtnis_der_sitzungen(self):
        p = projekt("alpha")
        mem = HOME / ".claude-zweit" / "projects" / LB.sitzungs_slug(str(p)) / "memory"
        mem.mkdir(parents=True, exist_ok=True)
        (mem / "projekt_x.md").write_text("Entscheidung: Logo in Blau.")
        (mem / "MEMORY.md").write_text("INDEX-ZEILE")
        try:
            m = LB.material(auftrag()["projekte"][0], auftrag(), "", [])
        finally:
            import shutil
            shutil.rmtree(HOME / ".claude-zweit", ignore_errors=True)
        self.assertIn("Logo in Blau", m)
        self.assertNotIn("INDEX-ZEILE", m)

    def test_lauf_ohne_werkzeuge_und_konto(self):
        lauf(auftrag())
        r = anfragen()[0]
        self.assertIn("--tools", r["argv"])
        self.assertEqual(r["argv"][r["argv"].index("--tools") + 1], "")
        self.assertIn("--strict-mcp-config", r["argv"])
        self.assertEqual(r["ccd"], str(HOME / ".claude-zweit"))

    def test_konto1_setzt_kein_config_dir(self):
        os.environ["CLAUDE_CONFIG_DIR"] = "/geerbt"
        try:
            lauf(auftrag(konto_ordner=None))
        finally:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        self.assertTrue(all(r["ccd"] is None for r in anfragen()))


class TestLauf(Basis):
    def test_nur_geaenderte_projekte(self):
        s1 = lauf(auftrag())
        self.assertEqual(sorted(s1["erneuert"]), ["alpha", "beta"])
        n = len(anfragen())
        s2 = lauf(auftrag())
        self.assertEqual(s2["erneuert"], [])
        self.assertEqual(sorted(s2["unveraendert"]), ["alpha", "beta"])
        # nur der Doc-Abgleich spricht noch mit claude (Abholen), keine Seite
        self.assertTrue(all("Claude-Docs" in r["text"] for r in anfragen()[n:]))
        a = auftrag()
        (_tmp / "projekte" / "beta" / "TODO.md").write_text("- neu\n")
        s3 = lauf(a)
        self.assertEqual(s3["erneuert"], ["beta"])

    def test_seite_und_uebersicht(self):
        lauf(auftrag())
        seite = (WURZEL / "alpha.md").read_text()
        self.assertTrue(seite.startswith("# alpha\n_Stand: "))
        self.assertIn("Kurz: Kurz über das Projekt.", seite)
        self.assertIn("## Nächster Schritt", seite)
        ue = (WURZEL / "uebersicht.md").read_text()
        self.assertIn("**alpha**: Kurz über das Projekt.", ue)
        self.assertEqual((WURZEL / ".git").exists(), HAT_GIT)

    def test_kaputte_antwort_laesst_alte_seite_stehen(self):
        lauf(auftrag())
        alt = (WURZEL / "alpha.md").read_text()
        self.modus(form="kaputt")
        s = lauf(auftrag(erzwingen=True))
        self.assertTrue(s["fehler"])
        neu = (WURZEL / "alpha.md").read_text()
        self.assertIn("Kurz: Kurz über das Projekt.", neu)
        self.assertIn("letzter Lauf gescheitert", neu)
        self.assertEqual(alt.split("\n", 2)[2], neu.split("\n", 2)[2])

    def test_vorschlaege_nur_bekannte_und_nicht_gestrichene(self):
        lauf(auftrag())
        v = json.loads((WURZEL / ".vorschlaege.json").read_text())
        self.assertEqual([(x["von"], x["braucht_von"]) for x in v], [("alpha", "beta")])
        import shutil
        shutil.rmtree(WURZEL)
        lauf(auftrag(gestrichen=[LB.dep_schluessel("alpha", "beta", "Logo")]))
        self.assertEqual(json.loads((WURZEL / ".vorschlaege.json").read_text()), [])

    def test_vorhaben_seite(self):
        a = auftrag(vorhaben=[{"name": "Test Vorhaben", "ziel": "Store", "mitglieder": ["alpha", "beta"],
                               "unterwegs": ""}])
        s = lauf(a)
        self.assertIn("Vorhaben Test Vorhaben", s["erneuert"])
        self.assertIn("## Engpass", (WURZEL / "vorhaben" / "test-vorhaben.md").read_text())
        n = len(anfragen())
        lauf(a)
        self.assertFalse(any("# Vorhaben:" in r["text"] for r in anfragen()[n:]))

    def test_nur_ein_projekt(self):
        lauf(auftrag())
        n = len(anfragen())
        s = lauf(auftrag(nur=["beta"]))
        self.assertEqual(s["erneuert"], ["beta"])
        self.assertTrue(any("# Projekt: beta" in r["text"] for r in anfragen()[n:]))


class TestUnterwegs(Basis):
    def test_erstes_doc_wird_angelegt(self):
        lauf(auftrag())
        st = json.loads((WURZEL / ".stand.json").read_text())
        self.assertEqual(st["docs"]["konto1"]["id"], "ABCdef1234567890")
        md = (WURZEL / ".docs" / "konto1.md").read_text()
        self.assertIn("## Von unterwegs", md)
        self.assertIn("alpha", md)
        self.assertNotIn("# beta", md)                     # nicht freigeschaltet
        self.assertNotIn("konto2", st["docs"])

    def test_abholen_vor_schreiben_und_zuordnen(self):
        lauf(auftrag())
        self.modus(neu=[{"text": "Nachtmodus einbauen", "projekt": "alpha"},
                        {"text": "Ganz neue Idee", "projekt": None},
                        {"text": "Falsch zugeordnet", "projekt": "gibtsnicht"}])
        s = lauf(auftrag())
        self.assertEqual(len(s["neu_unterwegs"]), 3)
        texte = [r["text"] for r in anfragen()]
        i_ab = max(i for i, t in enumerate(texte) if "Lies mit dem Claude-Docs" in t)
        i_schreib = max(i for i, t in enumerate(texte) if "Ersetze mit dem Claude-Docs" in t)
        self.assertLess(i_ab, i_schreib)
        self.assertIn("Nachtmodus einbauen", (WURZEL / "alpha.md").read_text())
        self.assertIn("Ganz neue Idee", (WURZEL / "eingang.md").read_text())
        self.assertIn("Falsch zugeordnet", (WURZEL / "eingang.md").read_text())
        # derselbe Fund noch einmal → nicht doppelt
        s2 = lauf(auftrag())
        self.assertEqual(s2["neu_unterwegs"], [])
        self.assertEqual(len((WURZEL / "unterwegs.jsonl").read_text().splitlines()), 3)

    def test_erledigt_verschwindet_von_der_seite(self):
        lauf(auftrag())
        self.modus(neu=[{"text": "Nachtmodus einbauen", "projekt": "alpha"}])
        s = lauf(auftrag())
        eid = s["neu_unterwegs"][0]["id"]
        self.modus()
        lauf(auftrag(erledigt_unterwegs=[eid]))
        self.assertNotIn("Nachtmodus", (WURZEL / "alpha.md").read_text())

    def test_kein_ueberschreiben_wenn_abholen_scheitert(self):
        lauf(auftrag())
        a = auftrag()
        (_tmp / "projekte" / "alpha" / "TODO.md").write_text("- anders\n")
        self.modus(abholen="kaputt")
        n = len(anfragen())
        s = lauf(a)
        self.assertTrue(any("abholen" in f["wo"] for f in s["fehler"]))
        self.assertFalse(any("Ersetze mit dem Claude-Docs" in r["text"] for r in anfragen()[n:]))

    def test_docs_lauf_mit_connector_ohne_strict(self):
        lauf(auftrag())
        docs = [r for r in anfragen() if "Claude-Docs" in r["text"]]
        self.assertTrue(docs)
        for r in docs:
            self.assertNotIn("--strict-mcp-config", r["argv"])
            self.assertIn("mcp__claude_ai_Claude_Docs", r["argv"])
            self.assertIsNone(r["ccd"])                    # konto1


class TestDashboard(unittest.TestCase):
    def setUp(self):
        lagebild.DATEI.unlink(missing_ok=True)
        lagebild.ZUSTAND.unlink(missing_ok=True)
        konten.DATEI.unlink(missing_ok=True)
        projekte.speichere("server", [{"name": "alpha", "pfad": "/p/alpha"},
                                      {"name": "beta", "pfad": "/p/beta"}])

    def test_vorgaben(self):
        cfg = lagebild.lade()
        self.assertFalse(cfg["an"])
        self.assertEqual(cfg["verbindung"], "server")
        self.assertEqual((cfg["uhrzeit"], cfg["modell"], cfg["konto"]), ("03:00", "haiku", "konto1"))

    def test_pruefung(self):
        for falsch in ({"uhrzeit": "25:00"}, {"modell": "opus"}, {"konto": "konto9"},
                       {"projekte": {"alpha": {"sperre": ["../x"]}}},
                       {"projekte": {"alpha": {"unterwegs": "konto9"}}},
                       {"vorhaben": [{"name": "A"}, {"name": "a"}]},
                       {"vorhaben": [{"name": "A", "mitglieder": ["x y"]}]}):
            with self.assertRaises(lagebild.LagebildFehler, msg=str(falsch)):
                lagebild.speichere(falsch)

    def test_speichern_und_auftrag(self):
        lagebild.speichere({"an": True, "konto": "konto2",
                            "projekte": {"alpha": {"unterwegs": "konto1", "sperre": "folgen/*.yaml, loesung.md"}},
                            "vorhaben": [{"name": "Vorhaben", "mitglieder": ["alpha", "weg"], "unterwegs": "konto1"}]})
        cfg = lagebild.lade()
        self.assertEqual(cfg["projekte"]["alpha"]["sperre"], ["folgen/*.yaml", "loesung.md"])
        a = lagebild.auftrag(cfg)
        self.assertEqual(a["konto_ordner"], ".claude-zweit")
        self.assertEqual(a["konten"]["konto1"]["ordner"], None)
        self.assertEqual(a["konten_ordner"], [".claude", ".claude-zweit"])
        self.assertEqual([p["name"] for p in a["projekte"]], ["alpha", "beta"])
        self.assertEqual(a["projekte"][0]["unterwegs"], "konto1")
        self.assertEqual(a["vorhaben"][0]["mitglieder"], ["alpha"])   # „weg“ ist kein Projekt
        with self.assertRaises(lagebild.LagebildFehler):
            lagebild.auftrag(cfg, nur=["gibtsnicht"])

    def test_fehlende_teile_bleiben_unveraendert(self):
        lagebild.speichere({"projekte": {"alpha": {"unterwegs": "konto1"}},
                            "vorhaben": [{"name": "V", "mitglieder": ["alpha"]}]})
        lagebild.speichere({"an": True})
        cfg = lagebild.lade()
        self.assertEqual(cfg["projekte"]["alpha"]["unterwegs"], "konto1")
        self.assertEqual(cfg["vorhaben"][0]["name"], "V")

    def test_abhaengigkeiten(self):
        lagebild.abhaengigkeit("bestaetigen", {"von": "alpha", "braucht_von": "beta", "was": "Logo"})
        lagebild.abhaengigkeit("bestaetigen", {"von": "alpha", "braucht_von": "beta", "was": " logo "})
        deps = lagebild.lade()["abhaengigkeiten"]
        self.assertEqual(len(deps), 1)
        lagebild.abhaengigkeit("status", {"id": deps[0]["id"], "status": "erledigt"})
        self.assertEqual(lagebild.lade()["abhaengigkeiten"][0]["status"], "erledigt")
        lagebild.abhaengigkeit("streichen", {"von": "beta", "braucht_von": "alpha", "was": "Text"})
        self.assertEqual(lagebild.lade()["gestrichen"], [LB.dep_schluessel("beta", "alpha", "Text")])
        lagebild.abhaengigkeit("entfernen", {"id": deps[0]["id"]})
        self.assertEqual(lagebild.lade()["abhaengigkeiten"], [])
        with self.assertRaises(lagebild.LagebildFehler):
            lagebild.abhaengigkeit("gibtsnicht", {})

    def test_gleiche_regeln_wie_das_skript(self):
        for t in ("Mein Vorhaben", "Über Größe", "  ", "a/b"):
            self.assertEqual(lagebild._slug(t), LB.slug(t))
        self.assertEqual(lagebild.schluessel_von("A", "B", " x  Y"), LB.dep_schluessel("A", "B", " x  Y"))

    def test_aufbereiten(self):
        lagebild.abhaengigkeit("bestaetigen", {"von": "alpha", "braucht_von": "beta", "was": "Logo"})
        lagebild.abhaengigkeit("streichen", {"von": "beta", "braucht_von": "alpha", "was": "Text"})
        lagebild.unterwegs_erledigt("aaaaaaaaaaaa")
        cfg = lagebild.lade()
        roh = "\n".join(json.dumps(e) for e in (
            {"id": "aaaaaaaaaaaa", "zeit": "2026-12-21T08:00:00", "text": "erledigt", "projekt": "alpha"},
            {"id": "bbbbbbbbbbbb", "zeit": "2026-12-21T08:00:00", "text": "offen", "projekt": None})) + "\nkaputt"
        st = lagebild.aufbereiten(cfg, {"laeuft": False}, {
            "projekte": {"alpha": {"kurz": "K", "roh": {"zeit": "2026-12-21T03:00:00"}}},
            "docs": {"konto1": {"id": "ABCdef1234567890"}}},
            [{"von": "alpha", "braucht_von": "beta", "was": "logo"},
             {"von": "beta", "braucht_von": "alpha", "was": "Text"},
             {"von": "beta", "braucht_von": "alpha", "was": "Bild", "quelle": "beta"}], roh)
        self.assertEqual([e["text"] for e in st["unterwegs"]], ["offen"])
        self.assertEqual(st["vorschlaege"], [{"von": "beta", "braucht_von": "alpha", "was": "Bild", "quelle": "beta"}])
        self.assertEqual(st["projekte"][0]["kurz"], "K")
        self.assertEqual(st["docs"]["konto1"]["link"], "https://claude.ai/artifact/ABCdef1234567890")

    def test_laeuft_nur_wenn_frisch(self):
        jetzt = time.strftime("%Y-%m-%dT%H:%M:%S")
        alt = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 3 * 3600))
        self.assertTrue(lagebild._laeuft({"laeuft": True, "start": jetzt}))
        self.assertFalse(lagebild._laeuft({"laeuft": True, "start": alt}))
        self.assertFalse(lagebild._laeuft({"laeuft": False, "start": jetzt}))

    def test_faellig(self):
        cfg = {**lagebild.lade(), "an": True}
        t = time.strptime("2026-12-21 03:05", "%Y-%m-%d %H:%M")
        self.assertTrue(lagebild.faellig(cfg, {}, t))
        self.assertFalse(lagebild.faellig(cfg, {"planer_tag": "2026-12-21"}, t))
        self.assertFalse(lagebild.faellig(cfg, {}, time.strptime("2026-12-21 02:59", "%Y-%m-%d %H:%M")))
        self.assertFalse(lagebild.faellig({**cfg, "an": False}, {}, t))

    def test_runde_startet_einmal_und_meldet_neues_einmal(self):
        from app.mailbox import ORCHESTRATOR, Mailbox
        mb = _tmp / "mailboxes"
        mb.mkdir(exist_ok=True)
        lagebild.speichere({"an": True})
        gestartet = []
        unterwegs = [{"id": "cccccccccccc", "text": "Idee", "projekt": "alpha"}]
        laeuft = [True]

        async def starte(*a, **k):
            gestartet.append(1)
            lagebild._zustand_setzen(laeuft=True)

        async def stand():
            return {"lauf": {"laeuft": laeuft[0], "fehler": []}, "unterwegs": unterwegs}
        alt = (lagebild.starte, lagebild.stand)
        lagebild.starte, lagebild.stand = starte, stand
        try:
            t = time.strptime("2026-12-21 03:05", "%Y-%m-%d %H:%M")
            self.assertEqual(asyncio.run(lagebild.runde(mb, t)), "gestartet")
            self.assertEqual(asyncio.run(lagebild.runde(mb, t)), "laeuft")
            laeuft[0] = False
            self.assertEqual(asyncio.run(lagebild.runde(mb, t)), "ausgewertet:1")
            self.assertEqual(asyncio.run(lagebild.runde(mb, t)), "nichts")
        finally:
            lagebild.starte, lagebild.stand = alt
        self.assertEqual(len(gestartet), 1)
        post = [e for e in Mailbox(mb, ORCHESTRATOR).read_inbox() if e.get("sender") == "lagebild"]
        self.assertEqual(len(post), 1)
        self.assertIn("alpha: Idee", post[0]["text"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
