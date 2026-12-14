"""Bug-Hunt 22.10.2026 (Stand 268e28e), Runde 2: die mittleren und niedrigen
Funde. Je Test der Name aus dem Bericht (M2 … N7).
    cd backend && python -m tests.test_bughunt_runde2

Woanders geprüft: M10 (test_mcp_tools), N4 (test_mcp_send_file), M12/M13
(test_ssh_bridge), N2/N3 (test_suche), M8/M9 (unten, nur mit FastAPI — im
Container), Frontend M25/M26/N11 (frontend/tests/test_bughunt.mjs).
"""
from __future__ import annotations

import asyncio
import importlib
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="bughunt2-"))
_WS = _TMP / "ws"
_WS.mkdir()
os.environ["WORKSPACE_DIR"] = str(_WS)
os.environ["DATA_CONFIG_DIR"] = str(_WS / "config")
(_WS / "config").mkdir()

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from app import config, files, projekte, zeitplaene  # noqa: E402

config = importlib.reload(config)
files = importlib.reload(files)
projekte = importlib.reload(projekte)
zeitplaene = importlib.reload(zeitplaene)
from app import auth, austausch, auto_watcher, ereignisse, mailbox, mcp_token, mcp_tunnel, rollen  # noqa: E402,E501

import agent_watcher as w  # noqa: E402


def _ordner(name: str) -> Path:
    p = Path(tempfile.mkdtemp(dir=_TMP, prefix=name + "-"))
    return p


class TestWatcher(unittest.TestCase):
    def test_m2_nicht_utf8_in_der_inbox(self):
        inbox = _ordner("inbox")
        (inbox / "kaputt.json").write_bytes(b'{"kind": "task", "x": "\xff"}')
        (inbox / "gut.json").write_text(json.dumps({"kind": "task", "task_id": "t1"}))
        tasks = w.inbox_tasks(inbox)  # starb vorher mit UnicodeDecodeError
        self.assertEqual([p.name for p in tasks], ["gut.json"])
        self.assertTrue((inbox / ".failed" / "kaputt.json").exists())

    def test_m3_unlesbare_dateien_bei_den_rueckfragen(self):
        inbox = _ordner("inbox")
        claimed = inbox / "t.json"
        claimed.write_bytes(b"\xff\xfe")
        self.assertEqual(w.unbeantwortete_fragen(inbox, claimed), [])
        claimed.write_text(json.dumps({"open_questions": [{"id": "q1"}, "kaputt"]}))
        (inbox / "a.json").write_bytes(b"\xff")
        (inbox / "b.json").write_text("[]")
        self.assertEqual(w.unbeantwortete_fragen(inbox, claimed), [{"id": "q1"}])

    def test_m4_project_mit_nullbyte_und_ueberlang(self):
        basis = _ordner("basis")
        for projekt in ("a\x00b", "x" * 5000):
            ziel, fehler = w.projekt_workdir(basis, projekt)
            self.assertIsNone(ziel)
            self.assertIn("kein gültiger Pfad", fehler)

    def test_m5_kontextfenster_mit_datumsanhang(self):
        self.assertEqual(w.kontext_fenster("claude-opus-4-20250514"), w.KONTEXT_FENSTER_200K)
        self.assertEqual(w.kontext_fenster("claude-3-5-sonnet-20241022"), w.KONTEXT_FENSTER_200K)
        self.assertEqual(w.kontext_fenster("claude-sonnet-4-5-20250929"), w.KONTEXT_FENSTER_200K)
        self.assertEqual(w.kontext_fenster("claude-opus-4-6"), w.KONTEXT_FENSTER_1M)
        self.assertEqual(w.kontext_fenster("claude-opus-5-5"), w.KONTEXT_FENSTER_1M)


class TestMailbox(unittest.TestCase):
    def test_m6_nicht_objekt_json_legt_nichts_lahm(self):
        root = _ordner("mb")
        box = mailbox.Mailbox(root, "erp")
        box.post({"kind": "message", "sender": "chef", "text": "hallo"})
        for i, inhalt in enumerate(("[]", "null", '"s"', "42")):
            (box.inbox / f"komisch{i}.json").write_text(inhalt)
        self.assertEqual([e["text"] for e in box.read_inbox()], ["hallo"])

    def test_m7_kaputte_requeues_halten_die_pflege_nicht_an(self):
        root = _ordner("mb")
        a = mailbox.Mailbox(root, "a")
        a.processing.mkdir(parents=True, exist_ok=True)
        alt = "2026-01-01T00:00:00+00:00"
        (a.processing / "t1.json").write_text(json.dumps({
            "kind": "task", "task_id": "t1", "status": "running", "claim_von": "watcher",
            "claimed_at": alt, "zuletzt_aktiv": alt, "created_at": alt, "requeues": "abc"}))
        b = mailbox.Mailbox(root, "b")
        b.processing.mkdir(parents=True, exist_ok=True)
        (b.processing / "t2.json").write_text(json.dumps({
            "kind": "task", "task_id": "t2", "status": "running", "claim_von": "watcher",
            "claimed_at": alt, "zuletzt_aktiv": alt, "created_at": alt}))
        bericht = mailbox.pflege(root, stale_alter=60, archiv_tage=0)
        self.assertIn("a/t1", bericht["requeued"])
        self.assertIn("b/t2", bericht["requeued"], "Mailbox b blieb hinter a stehen")


class TestAustausch(unittest.TestCase):
    def test_m14_nicht_beschreibbares_ziel_ist_ein_austauschfehler(self):
        class _Sftp:
            async def exists(self, _p):
                return False

            async def open(self, _p, _m):
                raise PermissionError("Permission denied")

        with self.assertRaises(austausch.AustauschError):
            asyncio.run(austausch._oeffne_teil(_Sftp(), "/ziel", "a.txt"))


class TestAutomatikUndTunnel(unittest.TestCase):
    def test_m16_kaputter_port_macht_nur_diesen_agenten_unstartbar(self):
        key = _ordner("key") / "k"
        key.write_text("x")
        for port, mcp in (("abc", 9000), (22, "neun"), (None, 9000), (70000, 9000)):
            agent = {"name": "x", "connection": {"type": "ssh", "host": "h", "key_file": str(key),
                                                 "port": port, "mcp_port": mcp}}
            self.assertIsNone(auto_watcher._ssh_cfg(agent), (port, mcp))
        gut = {"name": "y", "connection": {"type": "ssh", "host": "h", "key_file": str(key)}}
        self.assertEqual(auto_watcher._ssh_cfg(gut)["port"], 22)

    def test_m17_tunnel_ueberspringt_kaputten_agenten(self):
        key = _ordner("key") / "k"
        key.write_text("x")
        agenten = [
            {"name": "kaputt", "connection": {"type": "ssh", "host": "h", "key_file": str(key),
                                              "port": None}},
            {"name": "gut", "connection": {"type": "ssh", "host": "h", "key_file": str(key)}},
        ]
        alt = config.load_agents_full  # mcp_tunnel holt es sich beim Aufruf
        config.load_agents_full = lambda: agenten
        try:
            erg = mcp_tunnel._load_ssh_agents()
        finally:
            config.load_agents_full = alt
        self.assertEqual(list(erg), ["gut"])


class TestEreignisse(unittest.TestCase):
    def test_m18_zeilentrenner_im_text(self):
        root = _ordner("ev")
        for zeichen in (" ", " ", "\u0085", "\x0b"):
            ereignisse.schreibe(root, "erp", "integration", f"vor{zeichen}nach")
        self.assertEqual(len(ereignisse.lies(root, "erp")["eintraege"]), 4)
        self.assertEqual(ereignisse.rotiere(root, "erp", tage=30), 0, "rotiere warf Einträge weg")
        eintraege, _ = ereignisse.lies_ab(root, "erp", 0)
        self.assertEqual(len(eintraege), 4)

    def test_m19_rotieren_und_anhaengen_sperren_dieselbe_datei(self):
        # Nachweis über die Sperre: während rotiere die Datei hält, wartet ein
        # zweiter Schreiber, statt an die gleich ersetzte alte Datei zu hängen
        import threading

        root = _ordner("ev")
        for i in range(5):
            ereignisse.schreibe(root, "erp", "integration", f"e{i}")
        p = ereignisse.pfad(root, "erp")
        echt = ereignisse._rotiere
        im_rotieren = threading.Event()

        def langsam(*a, **k):
            im_rotieren.set()
            time.sleep(0.3)
            return echt(*a, **k)

        ereignisse._rotiere = langsam
        try:
            t = threading.Thread(target=ereignisse.rotiere, args=(root, "erp", 30, 3))
            t.start()
            im_rotieren.wait(2)
            ereignisse.schreibe(root, "erp", "integration", "während der Rotation")
            t.join()
        finally:
            ereignisse._rotiere = echt
        texte = [e["text"] for e in ereignisse.lies(root, "erp")["eintraege"]]
        self.assertIn("während der Rotation", texte)
        self.assertTrue(p.exists())

    def test_m20_krumme_laufdaten_brechen_den_abschluss_nicht(self):
        root = _ordner("ev")
        ereignisse.lauf_ereignisse(root, "erp", "t1", "done", None, None,
                                   {"input_tokens": "viele"},
                                   {"kontext": "abc", "sitzung": "neu", "verweigert": ["Bash"],
                                    "subagenten": {"gestartet": "zwei"}})
        box = mailbox.Mailbox(root, "erp")
        env = box.post({"kind": "task", "sender": "chef", "instruction": "x"})
        box.claim_task(env["id"])
        box.write_response(env["id"], "fertig", lauf={"kontext": "abc", "verweigert": ["Bash"]})
        self.assertTrue((box.outbox / f"{env['id']}-response.json").exists())


class TestRollen(unittest.TestCase):
    def test_m21_bom_vor_dem_frontmatter(self):
        r = rollen._parse("﻿---\npermission_mode: plan\nallowed_tools: [Read]\n---\nPrüfer.\n")
        self.assertEqual(r["permission_mode"], "plan")
        self.assertEqual(r["allowed_tools"], ["Read"])
        self.assertEqual(r["prompt"], "Prüfer.")


class TestKonfiguration(unittest.TestCase):
    def setUp(self):
        for p in (config.AGENTS_UI_YAML, config.AGENTS_YAML, projekte.PROJEKTE_YAML,
                  zeitplaene.ZEITPLAENE_YAML):
            p.unlink(missing_ok=True)

    def test_m22_kaputte_agents_ui_wird_nicht_ueberschrieben(self):
        config.AGENTS_UI_YAML.write_text("agents: [\n  - name: alt\n kaputt", encoding="utf-8")
        vorher = config.AGENTS_UI_YAML.read_text(encoding="utf-8")
        with self.assertRaises(config.ConfigFehler):
            config.add_ui_connection("neu", "h", 22, "u", "/k")
        self.assertEqual(config.AGENTS_UI_YAML.read_text(encoding="utf-8"), vorher)

    def test_m22_unerwarteter_aufbau_wird_nicht_ueberschrieben(self):
        for inhalt in ('agents: "text"\n', "agents:\n  - name: a\n  - nur-text\n", "- a\n"):
            config.AGENTS_UI_YAML.write_text(inhalt, encoding="utf-8")
            with self.assertRaises(config.ConfigFehler, msg=inhalt):
                config.add_ui_connection("neu", "h", 22, "u", "/k")
            self.assertEqual(config.AGENTS_UI_YAML.read_text(encoding="utf-8"), inhalt)
        config.AGENTS_UI_YAML.write_text("agents:\n", encoding="utf-8")  # leer ist ok
        config.add_ui_connection("neu", "h", 22, "u", "/k")

    def test_m22_kaputte_projekte_werden_nicht_ueberschrieben(self):
        projekte.PROJEKTE_YAML.write_text("erp: [\n kaputt", encoding="utf-8")
        with self.assertRaises(projekte.ProjektFehler):
            projekte.speichere("server", [{"name": "x", "pfad": "/tmp", "befehl": "claude"}])
        self.assertIn("kaputt", projekte.PROJEKTE_YAML.read_text(encoding="utf-8"))

    def test_m22_kaputte_zeitplaene_werden_nicht_ueberschrieben(self):
        zeitplaene.ZEITPLAENE_YAML.write_text("plaene: [\n kaputt", encoding="utf-8")
        with self.assertRaises(zeitplaene.ZeitplanFehler):
            zeitplaene.speichere_plaene([])
        self.assertIn("kaputt", zeitplaene.ZEITPLAENE_YAML.read_text(encoding="utf-8"))

    def test_n6_agents_yaml_als_liste(self):
        config.AGENTS_YAML.write_text("- name: a\n- b\n", encoding="utf-8")
        self.assertEqual(config.load_agents_full(), [])
        config.AGENTS_YAML.write_text("agents:\n  - name: a\n  - nur-text\n", encoding="utf-8")
        self.assertEqual([a["name"] for a in config.load_agents_full()], ["a"])


class TestDateien(unittest.TestCase):
    def setUp(self):
        self.draussen = _ordner("draussen")
        (self.draussen / "geheim.txt").write_text("PRIVATE KEY abc")
        self.ordner = Path(tempfile.mkdtemp(dir=_WS, prefix="projekt-"))
        self.rel = self.ordner.name

    def test_m23_inhaltssuche_folgt_keinem_link(self):
        (self.ordner / "link.txt").symlink_to(self.draussen / "geheim.txt")
        (self.ordner / "echt.txt").write_text("PRIVATE KEY im Projekt")
        erg = files.suche(self.rel, "PRIVATE KEY", inhalt=True)
        self.assertEqual([t["name"] for t in erg["treffer"]], ["echt.txt"])

    def test_m24_upload_schreibt_nicht_durch_einen_link(self):
        (self.ordner / "ziel.txt").symlink_to(self.draussen / "geheim.txt")
        with self.assertRaises(files.FilesError):
            files.upload_ziel(self.rel, "ziel.txt")

    def test_n1_toter_link_im_listing(self):
        (self.ordner / "tot").symlink_to(self.draussen / "gibtsnicht")
        (self.ordner / "a.txt").write_text("a")
        namen = {e["name"]: e["size"] for e in files.list_dir(self.rel)["entries"]}
        self.assertEqual(namen, {"a.txt": 1, "tot": None})


class TestAnmeldung(unittest.TestCase):
    def test_m28_deckel_fuer_fehlversuche(self):
        mcp_token._FEHLVERSUCHE.clear()
        for i in range(2000):
            mcp_token._gesperrt(f"name{i}")
        self.assertEqual(len(mcp_token._FEHLVERSUCHE), 0)

    def test_n7_nicht_ascii_cookie(self):
        self.assertFalse(auth.check_token("123.ä€"))


try:
    import fastapi  # noqa: F401
    _MIT_FASTAPI = True
except ImportError:
    _MIT_FASTAPI = False


@unittest.skipUnless(_MIT_FASTAPI, "FastAPI fehlt (läuft im Container)")
class TestApi(unittest.TestCase):
    def test_m8_read_jsons_ueberspringt_nicht_objekte(self):
        import main

        ordner = _ordner("api")
        (ordner / "a.json").write_text("[]")
        (ordner / "b.json").write_text('{"kind": "task"}')
        self.assertEqual(main._read_jsons(ordner), [{"kind": "task"}])

    def test_m9_fehler_vor_dem_turn_beendet_den_strom(self):
        import main

        async def lauf():
            alt = main.chat_store.load

            def kaputt(_sid):
                raise RuntimeError("database is locked")

            main.chat_store.load = kaputt
            alt_art, alt_cfg = main._chat_art, main._chat_cfg

            async def art(_b):
                return "orchestrator"

            async def cfg(*_a):
                return {"provider": "ollama"}, "", ""

            main._chat_art, main._chat_cfg = art, cfg
            try:
                antwort = await main.chat_stream(main.ChatIn(message="hi"))
                teile = []

                async def lies():
                    async for t in antwort.body_iterator:
                        teile.append(t)

                await asyncio.wait_for(lies(), timeout=5)
                return "".join(t if isinstance(t, str) else t.decode() for t in teile)
            finally:
                main.chat_store.load = alt
                main._chat_art, main._chat_cfg = alt_art, alt_cfg

        text = asyncio.run(lauf())
        self.assertIn('"type": "error"', text)
        self.assertIn("database is locked", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
