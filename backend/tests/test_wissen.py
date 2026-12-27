"""Wissensspeicher (app/wissen.py, 27.12.2026).

Geheimnis-Filter (trifft Schlüssel/Passwörter, nicht harmlose Sätze),
Dateiformat (Kopf + Text, Rundreise), Sichtbarkeit (Firma ↔ Privat nie über
Kreuz, global je Bereich, Gäste nur ihre Projekte und nie global), Suche
(Wörter, Bedeutung über ein Embedding-Doppel, leere Frage = neueste,
Veraltet-Filter), Doppelt-Warnung mit und ohne Ollama, Veraltet nach
6 Monaten + Bestätigen, Pflege (Agenten-Einträge gehen über runden.melde,
eigene nicht, Startwert meldet nichts), Spiegel nach ~/wissen gegen ein
SFTP-Doppel, Lagebild-Anbindung („Merk dir: …“ aus dem Eingang, Abschnitt
je Bereich), die MCP-Tools (Projekt der eigenen Maschine, Bereich, Doppelt,
Geheimnis) und der Vorschlags-Lauf mit einem claude-Doppel (Bereich und
Konto je Gedächtnis-Ordner).

    cd backend && python -m tests.test_wissen
"""
from __future__ import annotations

import asyncio
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

WS = Path(tempfile.mkdtemp(prefix="wissen-test-"))
(WS / "config").mkdir()
os.environ["WORKSPACE_DIR"] = str(WS)
os.environ["DATA_CONFIG_DIR"] = str(WS / "config")
os.environ["WISSEN_WURZEL"] = str(WS / "wissen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from app import wissen  # noqa: E402

WOERTER = ["sftp", "windows", "chmod", "backup", "uhr", "server", "kunde", "pdf", "rechnung",
           "ollama", "modell", "drucker", "erika", "kurz"]


def embed_doppel(texte):
    """Wort-Vektor über ein kleines Vokabular — „Bedeutung“ zum Testen."""
    aus = []
    for t in texte:
        t = t.lower()
        v = [1.0 if w in t else 0.0 for w in WOERTER] + [0.01]
        aus.append(v)
    return aus


def leeren():
    for p in (WS / "wissen").glob("*") if (WS / "wissen").exists() else []:
        p.unlink()
    for n in ("wissen.json", "wissen_gemeldet.json", "wissen_vorschlaege_erledigt.json"):
        (WS / "config" / n).unlink(missing_ok=True)


class Grund(unittest.TestCase):
    def setUp(self):
        leeren()
        wissen._embed = embed_doppel  # type: ignore[assignment]

    def test_geheimnis_filter(self):
        for t in ("token: ghp_" + "a" * 36, "sk-ant-api03-" + "x" * 30, "Passwort = Sommer2026!",
                  "-----BEGIN OPENSSH PRIVATE KEY-----", "https://ich:geheim123@host/x",
                  "AKIAABCDEFGHIJKLMNOP", "123456789:AA" + "b" * 33):
            self.assertIsNotNone(wissen.geheimnis(t), t)
        for t in ("Das Passwort liegt in secrets/db.env", "Commit a58df05e1c2b3a4d5e6f7a8b9c0d1e2f3a4b5c6d",
                  "Backup läuft um 3 Uhr", "token: <aus der .env>", "passwort: ${DB_PASS}"):
            self.assertIsNone(wissen.geheimnis(t), t)
        with self.assertRaises(wissen.WissenFehler) as k:
            wissen.neu("DB", "password: hunter2hunter2")
        self.assertIn("secrets/", str(k.exception))

    def test_format_rundreise(self):
        e = wissen.neu("Windows-SFTP kann kein chmod", "Rechte setzt man dort per icacls.\n\nZweiter Absatz.",
                       projekt="server/fallakte", schlagworte="windows, sftp", art="fakt")["eintrag"]
        roh = (WS / "wissen" / f"{e['id']}.md").read_text()
        self.assertTrue(roh.startswith("---\n{"))
        self.assertIn("# Windows-SFTP kann kein chmod", roh)
        h = wissen.hole(e["id"])
        self.assertEqual(h["text"], "Rechte setzt man dort per icacls.\n\nZweiter Absatz.")
        self.assertEqual(h["schlagworte"], ["windows", "sftp"])
        self.assertEqual(h["bereich"], "privat")
        with self.assertRaises(wissen.WissenFehler):
            wissen.hole("../../etc/passwd")
        with self.assertRaises(wissen.WissenFehler):
            wissen.neu("x", "y", art="meinung")
        with self.assertRaises(wissen.WissenFehler):
            wissen.neu("x", "y", projekt="../boese")

    def test_sichtbarkeit(self):
        wissen.speichere_einstellung({"bereiche": {"server/erp": "firma"}})
        f = wissen.neu("Kunde will PDF", "Rechnung als PDF", projekt="server/erp")["eintrag"]
        g = wissen.neu("Drucker im Büro", "Drucker steht im Flur", bereich="firma")["eintrag"]
        p = wissen.neu("Ollama-Modell", "kimi über ollama", projekt="server/zeitalter")["eintrag"]
        w = wissen.neu("Erika mag es kurz", "kurze Antworten", projekt="werkstatt/fotobuch")["eintrag"]
        self.assertEqual(f["bereich"], "firma")
        firma = {e["id"] for e in wissen.suche("", wissen.sicht_fuer_projekt("server/erp"), 50)}
        privat = {e["id"] for e in wissen.suche("", wissen.sicht_fuer_projekt("server/zeitalter"), 50)}
        self.assertEqual(firma, {f["id"], g["id"]})
        self.assertEqual(privat, {p["id"], w["id"]})
        gast = {"name": "b", "verbindung": "gast-b", "quelle": "werkstatt", "projekte": ["fotobuch"],
                "eigene": []}
        self.assertEqual({e["id"] for e in wissen.suche("", wissen.sicht_fuer_gast(gast), 50)}, {w["id"]})
        self.assertEqual(len(wissen.suche("", None, 50)), 4)
        with self.assertRaises(wissen.WissenFehler):   # fremder Bereich = gibt es nicht
            wissen.bestaetige(f["id"], wissen.sicht_fuer_projekt("server/zeitalter"))
        # Bereich folgt dem Projekt: umstellen und verschieben
        wissen.speichere_einstellung({"bereiche": {"server/erp": "firma", "server/zeitalter": "firma"}})
        self.assertEqual(wissen.hole(p["id"])["bereich"], "firma")
        self.assertEqual(wissen.hole(g["id"])["bereich"], "firma")      # global bleibt, wie er ist
        self.assertEqual(wissen.aendere(w["id"], projekt="server/erp")["bereich"], "firma")
        self.assertEqual(wissen.aendere(w["id"], projekt="", bereich="privat")["bereich"], "privat")

    def test_suche(self):
        a = wissen.neu("Windows-SFTP kann kein chmod", "Rechte per icacls setzen")["eintrag"]
        b = wissen.neu("Backup um 3 Uhr", "Der Server sichert nachts")["eintrag"]
        r = wissen.suche("chmod auf windows", None)
        self.assertEqual(r[0]["id"], a["id"])
        self.assertNotIn(b["id"], [x["id"] for x in r])
        wissen._embed = lambda t: None    # ohne Ollama: Wortsuche bleibt
        self.assertEqual(wissen.suche("icacls", None)[0]["id"], a["id"])
        self.assertEqual(wissen.suche("", None)[0]["id"], b["id"])   # neueste zuerst (gleiche Sekunde: id)

    def test_doppelt_warnung(self):
        a = wissen.neu("Windows-SFTP kann kein chmod", "Rechte per icacls")["eintrag"]
        r = wissen.neu("chmod geht nicht über SFTP auf Windows", "icacls benutzen", trotzdem=False)
        self.assertFalse(r["angelegt"])
        self.assertEqual(r["aehnlich"][0]["id"], a["id"])
        self.assertTrue(wissen.neu("chmod geht nicht über SFTP auf Windows", "x", trotzdem=True)["angelegt"])
        self.assertTrue(wissen.neu("Rechnung als PDF", "Kunde", trotzdem=False)["angelegt"])
        wissen._embed = lambda t: None
        r = wissen.neu("Windows SFTP kann kein chmod!", "y", trotzdem=False)
        self.assertFalse(r["angelegt"])     # fast gleicher Titel

    def test_veraltet_und_bestaetigen(self):
        e = wissen.neu("Alt", "Text")["eintrag"]
        e["bestaetigt"] = "2025-01-01T00:00:00"
        wissen._schreibe(e)
        self.assertTrue(wissen.veraltet(wissen.hole(e["id"])))
        self.assertEqual([x["id"] for x in wissen.suche("", None, filter_="veraltet")], [e["id"]])
        wissen.bestaetige(e["id"])
        self.assertFalse(wissen.veraltet(wissen.hole(e["id"])))
        with self.assertRaises(wissen.WissenFehler):
            wissen.aendere(e["id"], text="token: " + "Z" * 30)


class Pflege(unittest.TestCase):
    def setUp(self):
        leeren()
        wissen._embed = embed_doppel  # type: ignore[assignment]

    def test_meldet_nur_neue_von_agenten(self):
        from app import lagebild, runden
        gemeldet = []

        async def melde(m, jetzt=None):
            gemeldet.append(m)
            return False
        runden.melde = melde  # type: ignore[assignment]
        lagebild.lade = lambda: {"verbindung": ""}  # type: ignore[assignment]
        alt = wissen.neu("Vorher da", "x", quelle="server/a")["eintrag"]
        asyncio.run(wissen.pflege())          # Startwert: alles Vorhandene gilt als gemeldet
        self.assertEqual(gemeldet, [])
        wissen.neu("Vom Agenten", "y", quelle="server/fallakte")
        wissen.neu("Von mir", "z", quelle="mensch")
        w = wissen.neu("Widerspruch", "anders", quelle="server/b", widerspricht=alt["id"])["eintrag"]
        asyncio.run(wissen.pflege())
        titel = [m["titel"] for m in gemeldet]
        self.assertIn("🧠 Vom Agenten", titel)
        self.assertTrue(any("Widerspruch" in t and "Vorher da" in t for t in titel), titel)
        self.assertEqual(len(gemeldet), 2)
        self.assertEqual({m["art"] for m in gemeldet}, {"wissen"})
        self.assertTrue(any(m["url"].endswith(w["id"]) and m["tag"] == f"wissen-{w['id']}" for m in gemeldet))
        asyncio.run(wissen.pflege())
        self.assertEqual(len(gemeldet), 2)    # nicht doppelt

    def test_spiegel(self):
        from app import remote_files
        fs: dict[str, bytes] = {"wissen/alt.md": b"weg"}
        befehle = []

        class Datei:
            def __init__(self, pfad, modus):
                self.pfad, self.modus = pfad, modus

            async def __aenter__(self):
                if "r" in self.modus and self.pfad not in fs:
                    raise FileNotFoundError(self.pfad)
                return self

            async def __aexit__(self, *a):
                return False

            async def read(self):
                return fs[self.pfad]

            async def write(self, d):
                fs[self.pfad] = d

        class Sftp:
            def open(self, p, m):
                return Datei(p, m)

            async def mkdir(self, p):
                raise OSError("da")

            async def listdir(self, p):
                return [k.split("/", 1)[1] for k in fs if k.startswith(p + "/")]

            async def posix_rename(self, a, b):
                fs[b] = fs.pop(a)

            async def remove(self, p):
                del fs[p]

        class Conn:
            async def run(self, cmd, **kw):
                befehle.append(cmd)

        class V:
            sftp, conn = Sftp(), Conn()

        class Nutze:
            async def __aenter__(self):
                return V()

            async def __aexit__(self, *a):
                return False
        remote_files._nutze = lambda name: Nutze()  # type: ignore[assignment]
        wissen._spiegel_stand["hash"] = None
        e = wissen.neu("Spiegel", "Text")["eintrag"]
        asyncio.run(wissen.spiegeln("server"))
        self.assertIn(f"wissen/{e['id']}.md", fs)
        self.assertIn("wissen/README.md", fs)
        self.assertNotIn("wissen/alt.md", fs)
        self.assertIn("git add -A", befehle[0])
        asyncio.run(wissen.spiegeln("server"))
        self.assertEqual(len(befehle), 1)     # unverändert → kein zweiter Abgleich

    def test_lagebild_anbindung(self):
        from app import konten, lagebild
        konten.lade = lambda: [{"id": "konto1", "name": "Firma", "verzeichnis": "~/.claude"},  # type: ignore
                               {"id": "konto2", "name": "Privat", "verzeichnis": "~/.claude-zweit"}]
        konten.hole = lambda k: next((x for x in konten.lade() if x["id"] == k), None)  # type: ignore
        rest = lagebild._wissen_von_unterwegs([
            {"id": "1", "konto": "konto1", "text": "Merk dir: Kunde X will Rechnungen als PDF. Immer.",
             "projekt": "erp"},
            {"id": "2", "konto": "konto2", "text": "Idee: neue App bauen", "projekt": None},
            {"id": "3", "konto": "konto2", "text": "merk dir – Erika mag es kurz", "projekt": None},
        ], "server")
        self.assertEqual([e["id"] for e in rest], ["2"])
        es = {e["titel"]: e for e in wissen.alle()}
        self.assertEqual(es["Kunde X will Rechnungen als PDF"]["bereich"], "firma")
        self.assertEqual(es["Kunde X will Rechnungen als PDF"]["projekt"], "server/erp")
        self.assertEqual(es["Erika mag es kurz"]["bereich"], "privat")
        ab = lagebild._wissen_abschnitte()
        self.assertIn("Rechnungen", ab["konto1"])
        self.assertNotIn("Erika", ab["konto1"])
        self.assertIn("Erika", ab["konto2"])
        wissen.speichere_einstellung({"unterwegs": False})
        self.assertEqual(lagebild._wissen_abschnitte(), {})


def test_mcp_tools() -> None:
    from tests.test_mcp_tools import _mcp_server_laden, _tools
    ws = Path(tempfile.mkdtemp(prefix="wissen-mcp-"))
    (ws / "config").mkdir()
    (ws / "mailboxes" / "server").mkdir(parents=True)
    os.environ["WISSEN_WURZEL"] = str(ws / "wissen")
    ms = _mcp_server_laden(ws)
    from app import projekte, wissen as w2
    w2._embed = embed_doppel  # type: ignore[assignment]
    projekte.speichere("server", [{"name": "fallakte", "pfad": "/h/fallakte"},
                                  {"name": "erp", "pfad": "/h/erp"}])
    w2.speichere_einstellung({"bereiche": {"server/erp": "firma"}})
    t = _tools(ms, identity="server")
    r = t["wissen_merken"](titel="Windows-SFTP kann kein chmod", text="icacls", project="fallakte")
    assert r.get("angelegt") is True, r
    e = w2.hole(r["id"])
    assert e["projekt"] == "server/fallakte" and e["quelle"] == "server/fallakte", e
    r2 = t["wissen_merken"](titel="chmod über SFTP auf Windows", text="geht nicht", project="fallakte")
    assert r2["angelegt"] is False and r2["aehnlich"], r2
    r3 = t["wissen_merken"](titel="Für alle", text="Backup um 3 Uhr", project="fallakte", fuer_alle=True)
    assert w2.hole(r3["id"])["projekt"] == "", r3
    assert "error" in t["wissen_merken"](titel="x", text="token: " + "Q" * 30, project="fallakte")
    assert "kennt server nicht" in t["wissen_merken"](titel="x", text="y", project="gibtsnicht")["error"]
    # Firmen-Projekt sieht die privaten Einträge nicht
    assert t["wissen_suchen"](frage="chmod windows", project="erp")["anzahl"] == 0
    treffer = t["wissen_suchen"](frage="chmod windows", project="fallakte")["treffer"]
    assert treffer and treffer[0]["id"] == r["id"], treffer
    assert t["wissen_bestaetigen"](id=r["id"], project="fallakte")["ok"]
    assert "error" in t["wissen_bestaetigen"](id=r["id"], project="erp")
    k = t["wissen_korrigieren"](id=r["id"], text="icacls /grant", project="fallakte")
    assert k["ok"] and w2.hole(r["id"])["text"] == "icacls /grant", k
    print("OK  test_mcp_tools")


def test_vorschlag_lauf() -> None:
    import wissen_vorschlaege as wv
    home = Path(tempfile.mkdtemp(prefix="wissen-home-"))
    for ordner, slug, datei in ((".claude", "-h-erp", "kunde.md"), (".claude", "-h-sonst", "a.md"),
                                (".claude-zweit", "-h-fallakte", "b.md")):
        d = home / ordner / "projects" / slug / "memory"
        d.mkdir(parents=True)
        (d / datei).write_text(f"Gedächtnis {slug}")
        (d / "MEMORY.md").write_text("Index")
    stub = home / "claude-stub"
    stub.write_text("#!/usr/bin/env python3\nimport json,os,sys\ntext=sys.stdin.read()\n"
                    "open(os.environ['PROTOKOLL'],'a').write(json.dumps({'dir':os.environ.get('CLAUDE_CONFIG_DIR',''),'text':text})+'\\n')\n"
                    "print(json.dumps({'result': json.dumps({'vorschlaege':[{'titel':'T '+text.split()[1],'text':'x','art':'fakt','fuer_alle':False}]}),'total_cost_usd':0.01}))\n")
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    os.environ.update(HOME=str(home), WISSEN_CLAUDE=str(stub), PROTOKOLL=str(home / "prot.jsonl"))
    wv.WURZEL = home / ".agent-dashboard" / "wissen"
    wv.WURZEL.mkdir(parents=True)
    st = wv.lauf({"modell": "haiku",
                  "konten": {"konto1": {"name": "Firma", "ordner": ".claude"},
                             "konto2": {"name": "Privat", "ordner": ".claude-zweit"}},
                  "projekte": [{"schluessel": "server/erp", "pfad": "/h/erp", "bereich": "firma"},
                               {"schluessel": "server/fallakte", "pfad": "/h/fallakte", "bereich": "privat"}],
                  "konto_fuer": {"privat": "konto2", "firma": "konto1"}, "firma_konten": ["konto1"]})
    assert st["fertig"] == 3 and not st["fehler"], st
    vs = {v["herkunft"]: v for v in json.loads((wv.WURZEL / ".vorschlaege.json").read_text())}
    assert vs["erp"]["bereich"] == "firma" and vs["erp"]["projekt"] == "server/erp", vs
    assert vs["-h-sonst"]["bereich"] == "firma", vs          # liegt im Firmenkonto, kein Projekt
    assert vs["fallakte"]["bereich"] == "privat", vs
    prot = [json.loads(z) for z in (home / "prot.jsonl").read_text().splitlines()]
    nach = {p["text"].split("\n")[0]: p["dir"] for p in prot}
    assert nach["Projekt: erp"] == "", nach                  # Firma = konto1 OHNE CLAUDE_CONFIG_DIR
    assert nach["Projekt: fallakte"].endswith(".claude-zweit"), nach
    assert all("Index" not in p["text"] for p in prot)       # MEMORY.md nicht
    print("OK  test_vorschlag_lauf")


if __name__ == "__main__":
    prog = unittest.main(exit=False, verbosity=1)
    ok = prog.result.wasSuccessful()
    test_vorschlag_lauf()
    test_mcp_tools()
    sys.exit(0 if ok else 1)
