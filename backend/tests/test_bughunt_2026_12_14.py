"""Bug-Hunt 14.12.2026 (Backend + Scripts seit 268e28e): je Fund ein Test,
abgeleitet aus den Beweis-Tests des Laufs. Bericht in Claudes Memory
(`reference_agent_dashboard_bugreport_2026-12-14.md`).
    cd backend && python -m tests.test_bughunt_2026_12_14

Woanders: claim_task trägt effort/max_kosten + deploy_status-Absender
(test_mcp_tools), Reattach-Deckel (test_ssh_bridge), strenges agents_ui
(test_bughunt_runde2).
"""
from __future__ import annotations

import asyncio
import contextlib
import importlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from datetime import datetime
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="bughunt-1214-"))
os.environ["WORKSPACE_DIR"] = str(_TMP / "ws")
os.environ["DATA_CONFIG_DIR"] = str(_TMP / "ws" / "config")
(_TMP / "ws" / "config").mkdir(parents=True)
os.environ.pop("CLAUDE_CODE_SESSION_ID", None)

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from app import config  # noqa: E402

config = importlib.reload(config)
from app import (auto_watcher, container, gesundheit, kosten, leitstand,  # noqa: E402
                 mailbox, profil, remote_files)
from app.mailbox import CLAIM_SITZUNG, CLAIM_WATCHER, ORCHESTRATOR, Mailbox  # noqa: E402

import agent_watcher as aw  # noqa: E402
import inbox_wache as iw  # noqa: E402


def _ordner(name: str) -> Path:
    return Path(tempfile.mkdtemp(dir=_TMP, prefix=name + "-"))


class TestWatcher(unittest.TestCase):
    def test_geparkter_task_gilt_in_der_sitzung_nicht_als_offen(self):
        """Zustellung „Sitzung“: nach ask() + complete_task(done) ist der Task
        geparkt — der Watcher machte ihn an der Frist zum Fehler."""
        box = Mailbox(_ordner("mb"), "a")
        tid = box.post({"kind": "task", "sender": ORCHESTRATOR, "to": "a", "instruction": "x"})["id"]

        class Client:
            def call(self, name, args):
                if name == "claim_task":
                    env = box.claim_task(args["task_id"], erneut=args.get("erneut", False),
                                         von=CLAIM_WATCHER if args.get("watcher") else CLAIM_SITZUNG,
                                         an_sitzung=bool(args.get("sitzung") and args.get("erneut")))
                    return env if env is not None else {"error": "liegt nicht (mehr)"}
                raise KeyError(name)

        c = Client()
        c.call("claim_task", {"task_id": tid, "watcher": True})
        c.call("claim_task", {"task_id": tid, "erneut": True, "sitzung": True})
        box.link_question("q1", "Welche Farbe?")
        self.assertTrue(box.park_wenn_offene_fragen(tid, "Zwischenstand"))
        self.assertFalse(aw._task_offen(c, tid))

    def test_synthetische_nachricht_loescht_die_kosten_nicht(self):
        p = _ordner("tr") / "t.jsonl"
        p.write_text("\n".join(json.dumps(z) for z in (
            {"type": "assistant", "timestamp": "2026-12-14T10:00:00Z",
             "message": {"id": "m1", "model": "claude-opus-5",
                         "usage": {"input_tokens": 1000, "output_tokens": 100}}},
            {"type": "assistant", "timestamp": "2026-12-14T10:00:05Z",
             "message": {"id": "s", "model": "<synthetic>",
                         "usage": {"input_tokens": 0, "output_tokens": 0}}},
        )) + "\n")
        erg = aw.transkript_verbrauch(p, 0)
        self.assertIn("total_cost_usd", erg)
        self.assertEqual(erg["modell"], "claude-opus-5")

    def test_project_mit_anderer_schreibweise_bleibt_im_arbeitsverzeichnis(self):
        t = _ordner("pj")
        basis = t / "basis"
        basis.mkdir()
        (t / "anderswo").mkdir()
        os.symlink(t / "anderswo", basis / "foo")
        r = aw.projekt_aufloesen(basis, "Foo")
        self.assertIsNone(r["dir"])
        self.assertIn("verlässt", r["fehler"])

    def test_hooks_mit_kaputter_kodierung(self):
        p = _ordner("hk")
        (p / ".claude").mkdir()
        (p / ".claude" / "settings.local.json").write_bytes(b'{"x": "\xe4"}')
        self.assertFalse(aw.hooks_einrichten(p, befehl="x --sitzung-hook"))
        self.assertEqual((p / ".claude" / "settings.local.json").read_bytes(), b'{"x": "\xe4"}')


class TestInboxWache(unittest.TestCase):
    @staticmethod
    def _transkript(*eintraege) -> Path:
        p = _ordner("iw") / "abcdef01-0000-0000-0000-000000000000.jsonl"
        p.write_text("\n".join(json.dumps(x) for x in eintraege) + "\n")
        return p

    def test_esc_und_lokaler_befehl_lassen_die_sitzung_frei(self):
        def u(c, ts):
            return {"type": "user", "userType": "external", "timestamp": ts,
                    "message": {"role": "user", "content": c}}

        def a(sr, ts):
            return {"type": "assistant", "timestamp": ts,
                    "message": {"model": "claude-x", "stop_reason": sr, "usage": {"input_tokens": 10},
                                "content": [{"type": "text", "text": "ok"}]}}

        esc = self._transkript(u("mach was", "2026-12-14T10:00:00Z"), a(None, "2026-12-14T10:00:05Z"),
                               u([{"type": "text", "text": "[Request interrupted by user]"}],
                                 "2026-12-14T10:00:06Z"))
        self.assertTrue(iw.sitzung_lesen(esc)["frei"])
        lokal = self._transkript(u("hallo", "2026-12-14T10:00:00Z"), a("end_turn", "2026-12-14T10:00:05Z"),
                                 u("<command-name>/model</command-name>", "2026-12-14T10:01:00Z"),
                                 u("<local-command-stdout>Set model</local-command-stdout>",
                                   "2026-12-14T10:01:01Z"))
        self.assertTrue(iw.sitzung_lesen(lokal)["frei"])

    def test_geplanter_task_weckt_nicht_und_kommt_spaeter(self):
        class Client:
            url = "http://x/mcp"
            session_id = None

            def __init__(self, post):
                self.post = post

            def connect(self):
                pass

            def call(self, tool, args=None):
                return self.post if tool == "inbox" else {}

        task = {"id": "t-geplant", "kind": "task", "sender": "orchestrator",
                "instruction": "später", "nicht_vor": "2099-01-01T08:00:00"}
        gemeldet = _ordner("iw") / "gemeldet.json"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            iw.wache(Client([task]), 1, 0, False, gemeldet, einmal=True, frisch_aus=True)
        self.assertNotIn("NEUE POST", out.getvalue())
        self.assertNotIn("t-geplant", iw.lade_gemeldet(gemeldet))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            iw.wache(Client([dict(task, nicht_vor="2000-01-01T08:00:00")]), 1, 0, False,
                     gemeldet, einmal=True, frisch_aus=True)
        self.assertIn("NEUE POST", out.getvalue())

    def test_frische_sitzung_erfindet_kein_projekt(self):
        aufrufe = []

        class Client:
            def __init__(self, url):
                pass

            def connect(self):
                pass

            def call(self, name, args):
                aufrufe.append((name, args))
                return {}

        def helfer(sitzung, pane, grund, ruhe, ansage, wache_neu, melden):
            melden("ausgeloest", grund, 123)
            return {"ok": True}

        alt = (iw.McpClient, iw.frisch_helfer, sys.argv, os.getcwd())
        iw.McpClient, iw.frisch_helfer = Client, helfer
        try:
            os.chdir(_ordner("home"))
            sys.argv = ["inbox_wache.py", "--mcp-url", "http://127.0.0.1:1/mcp", "--frisch",
                        "--sitzung", "abc", "--ansage", "--ruhe-min", "0", "--grund", "Knopf"]
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(iw.main(), 0)
        finally:
            iw.McpClient, iw.frisch_helfer, sys.argv = alt[:3]
            os.chdir(alt[3])
        status = [a for n, a in aufrufe if n == "session_status"]
        self.assertTrue(status)
        self.assertNotIn("project", status[0])

    def test_abgerissene_antwort_wird_ueberbrueckt(self):
        import http.server
        import socketserver

        class Kaputt(http.server.BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                self.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n0123456789")
                self.close_connection = True

            def log_message(self, *a):
                pass

        srv = socketserver.TCPServer(("127.0.0.1", 0), Kaputt)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            client = iw.McpClient(f"http://127.0.0.1:{srv.server_address[1]}/mcp")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                rc = iw.wache(client, 1, 0, False, _ordner("iw") / "g.json", einmal=True,
                              frisch_aus=True)
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertIsInstance(rc, int)  # früher: http.client.IncompleteRead, Wache tot


class TestServer(unittest.TestCase):
    def test_tageslimit_wirkt_sofort(self):
        root = _ordner("ko")
        for a in ("w", ORCHESTRATOR):
            (root / a / "inbox").mkdir(parents=True)

        def antwort(tid, usd):
            ob = root / "w" / "outbox"
            ob.mkdir(parents=True, exist_ok=True)
            (ob / f"{tid}-response.json").write_text(json.dumps({
                "task_id": tid, "responded_at": datetime.now().astimezone().isoformat(),
                "verbrauch": {"total_cost_usd": usd}}))

        antwort("t1", 1.0)
        self.assertFalse(kosten.pruefe(root, "w", max_tag=5)["gesperrt"])
        antwort("t2", 5.0)  # 6 $
        aus = kosten.pruefe(root, "w", max_tag=10)
        self.assertEqual(aus["grenze"], 10.0)
        self.assertFalse(aus["gesperrt"])
        self.assertTrue(kosten.pruefe(root, "w", max_tag=5)["gesperrt"])

    @unittest.skipUnless(importlib.util.find_spec("fastapi"), "FastAPI fehlt (läuft im Container)")
    def test_tunnel_auf_dem_standard_port_wird_geprueft(self):
        """SSH-Agent ohne eigenen mcp_port: der Tunnel lauscht auf 9000 — die
        Aufrufer gaben None weiter, die Probe fiel weg, die Ampel blieb gelb."""
        import main

        (config.AGENTS_YAML).write_text(
            "agents:\n  - name: box\n    connection:\n      type: ssh\n"
            "      host: 10.0.0.5\n      user: u\n      key_file: /nix\n", encoding="utf-8")
        gesehen = []

        @contextlib.asynccontextmanager
        async def nutze(_name):
            yield types.SimpleNamespace(conn=None)

        async def fuehre_aus(_conn, befehl, _frist):
            gesehen.append(befehl)
            return "@@os=Linux\n", False, None

        async def keine(_name):
            return {}

        alt = (remote_files._nutze, remote_files._fuehre_aus, gesundheit.sitzungen_fern)
        remote_files._nutze, remote_files._fuehre_aus = nutze, fuehre_aus
        gesundheit.sitzungen_fern = keine
        try:
            asyncio.run(main.gesundheit_uebersicht(frisch=True))
        finally:
            remote_files._nutze, remote_files._fuehre_aus, gesundheit.sitzungen_fern = alt
            config.AGENTS_YAML.unlink()
        self.assertTrue(any("/dev/tcp/127.0.0.1/9000" in b for b in gesehen), gesehen)

    def test_gesundheit_verliert_keine_gleichzeitigen_eintraege(self):
        for runde in range(50):
            gesundheit.CACHE.unlink(missing_ok=True)
            b = threading.Barrier(2)

            def eins(r=runde):
                b.wait()
                gesundheit.merke_sitzungen("alpha", {"liste": [r]})

            def zwei(r=runde):
                b.wait()
                gesundheit.merke("beta", {"erreichbar": True, "runde": r})

            t = [threading.Thread(target=eins), threading.Thread(target=zwei)]
            for x in t:
                x.start()
            for x in t:
                x.join()
            daten = gesundheit._lade_cache()
            self.assertIn("alpha", daten)
            self.assertIn("beta", daten)

    def test_leitstand_meldet_alte_post_nicht_neu(self):
        root = _ordner("ls")
        mb = Mailbox(root, ORCHESTRATOR)
        for i in range(2010):
            mb.post({"id": f"m{i:05d}", "kind": "message", "sender": "a", "to": ORCHESTRATOR,
                     "text": "x"})
        self.assertEqual(leitstand.neue_post(root), [])
        zweite = leitstand.neue_post(root)
        self.assertEqual(zweite, [])
        leitstand.zugestellt(root, zweite)
        self.assertEqual(leitstand.neue_post(root), [])

    def test_monatsarchiv_ueberlebt_ein_abgebrochenes_anhaengen(self):
        mb = Mailbox(_ordner("ar"), "worker")
        alt = time.time() - 40 * 86400

        def eintrag(name):
            mb.outbox.mkdir(parents=True, exist_ok=True)
            p = mb.outbox / f"{name}-response.json"
            p.write_text(json.dumps({"task_id": name, "result": "x" * 2000, "responded_at": name}))
            os.utime(p, (alt, alt))

        eintrag("a")
        mb.aufraeumen(30)
        datei = next(mb.monatsarchiv.glob("*.jsonl.gz"))
        vorher = datei.stat().st_size
        eintrag("b")
        mb.aufraeumen(30)
        with open(datei, "r+b") as f:  # Prozess starb mitten im Anhängen von b
            f.truncate(vorher + (datei.stat().st_size - vorher) // 2)
        eintrag("c")
        mb.aufraeumen(30)
        self.assertEqual(sorted(r["task_id"] for r in mb.archiv_lesen("outbox")), ["a", "c"])

    def test_frisch_schwellen_gehoeren_zur_signatur(self):
        key = _ordner("key") / "k"
        key.write_text("x")

        def agent(kontext):
            return {"name": "a", "frisch_kontext": kontext,
                    "connection": {"type": "ssh", "host": "h", "user": "u", "key_file": str(key)}}

        self.assertNotEqual(auto_watcher._cfg_signatur(auto_watcher._ssh_cfg(agent(300000))),
                            auto_watcher._cfg_signatur(auto_watcher._ssh_cfg(agent(50000))))
        self.assertIsNotNone(profil)

    def test_remote_suche_abgeschnitten_im_zeichen(self):
        # Ausgabe endet mitten in einem UTF-8-Zeichen → nicht alles als cp1252 lesen
        self.assertEqual(
            remote_files.decode_text(b"/home/x/B\xc3\xbccher\n/a\xc3", truncated=True)[0],
            "/home/x/Bücher\n/a")


class TestContainer(unittest.TestCase):
    def setUp(self):
        self.alt = (container.schalter, container._ausfuehren)
        container.schalter = lambda v=None: {"docker": True, "proxmox": False}

    def tearDown(self):
        container.schalter, container._ausfuehren = self.alt

    def test_cp1252_datei_gilt_nicht_als_gekuerzt(self):
        inhalt = b"\xe4" * 300_000  # Umlaute in cp1252: 1 Byte je Zeichen

        async def fake(_v, _befehl, _frist):
            return 0, inhalt, b""

        container._ausfuehren = fake
        r = asyncio.run(container.lesen("srv", "docker", "box", "/x.txt"))
        self.assertFalse(r["gekuerzt"])

    def test_symlink_auf_einen_ordner_zeigt_den_inhalt(self):
        t = _ordner("ct")
        (t / "usr" / "bin").mkdir(parents=True)
        for n in ("a", "b"):
            (t / "usr" / "bin" / n).write_text(n)
        os.symlink("usr/bin", t / "bin")

        async def fake(_v, befehl, _frist):
            p = subprocess.run(["sh", "-c", befehl.removeprefix("docker exec box ")],
                               capture_output=True)
            return p.returncode, p.stdout, p.stderr

        container._ausfuehren = fake
        r = asyncio.run(container.dateien("srv", "docker", "box", str(t / "bin")))
        self.assertEqual(sorted(e["name"] for e in r["eintraege"]), ["a", "b"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
