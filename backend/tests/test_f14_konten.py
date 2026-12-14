"""Tests für F14 — Claude-Konten je Agent und Projekt (app/konten.py & Co.).

    cd backend && python -m tests.test_f14_konten

Abgedeckt: Kontenliste (Vorbelegung, Prüfung, Löschen nur ungenutzt), das
Feld `konto` in den Agenten-Einstellungen, die Startpfade (Watcher-Flags und
Vorabprüfung im Manager, Watcher-Umgebung gegen ein nachgebautes claude,
Leitstand-Zeile, Projekt-Terminal-Zeilen) und — wenn tmux da ist — Start,
Konto-Abfrage und Neustart gegen ein ECHTES tmux auf einem eigenen Server
(TMUX_TMPDIR im Temp-Ordner, die Sitzungen des Menschen bleiben unberührt).
"""
from __future__ import annotations

import asyncio
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HIER = Path(__file__).resolve()
sys.path.insert(0, str(HIER.parents[1]))
sys.path.insert(0, str(HIER.parents[2] / "scripts"))

# Läuft der Test selbst in einer Sitzung mit Zweitkonto (Alias claude2),
# erbte alles darunter dessen CLAUDE_CONFIG_DIR — hier zählt nur, was der
# Code setzt.
for _var in ("CLAUDE_CONFIG_DIR", "OTEL_RESOURCE_ATTRIBUTES"):
    os.environ.pop(_var, None)

_tmp = Path(tempfile.mkdtemp(prefix="f14-test-"))
os.environ["DATA_CONFIG_DIR"] = str(_tmp / "config")
(_tmp / "config").mkdir()

from app import config, konten, projekte  # noqa: E402
from app import agent_einstellungen as ae  # noqa: E402

AGENTEN: list[dict] = []
config.load_agents_full = lambda mit_overlay=True: [dict(a) for a in AGENTEN]


def setze_agenten(*agenten: dict) -> None:
    AGENTEN[:] = list(agenten)


class TestKontenliste(unittest.TestCase):
    def setUp(self):
        konten.DATEI.unlink(missing_ok=True)
        setze_agenten()
        projekte.PROJEKTE_YAML.unlink(missing_ok=True)

    def test_vorbelegung_ohne_datei(self):
        liste = konten.lade()
        self.assertEqual([k["id"] for k in liste], ["konto1", "konto2"])
        self.assertEqual(liste[1]["verzeichnis"], "~/.claude-zweit")

    def test_neue_konten_bekommen_freie_kennung(self):
        neu = konten.speichere(konten.lade() + [
            {"name": "Firma", "verzeichnis": "~/.claude-firma", "farbe": "blau"},
            {"name": "Drei", "verzeichnis": "~/claude3", "farbe": "unsinn"}])
        self.assertEqual([k["id"] for k in neu], ["konto1", "konto2", "konto3", "konto4"])
        self.assertEqual(neu[3]["farbe"], "grau", "unbekannte Farbe → grau")
        self.assertEqual(konten.hole("konto3")["name"], "Firma")

    def test_regeln(self):
        basis = konten.lade()
        schlecht = [
            [basis[1]],                                                    # konto1 fehlt
            [{**basis[0], "verzeichnis": "~/.anders"}, basis[1]],          # konto1 umgebogen
            basis + [{"name": "X", "verzeichnis": "~/.claude"}],           # ~/.claude doppelt
            basis + [{"name": "konto 2", "verzeichnis": "~/.y"}],          # Name doppelt (Groß/klein)
            basis + [{"name": "Y", "verzeichnis": "~/.claude-zweit"}],     # Verzeichnis doppelt
        ]
        for verz in ("/etc/x", "~/a/b", "~/..", "~/.x;rm -rf ~", "~/$(id)", "~/ x", "~/", "x"):
            schlecht.append(basis + [{"name": "Z", "verzeichnis": verz}])
        for liste in schlecht:
            with self.assertRaises(konten.KontoFehler, msg=liste[-1]):
                konten.pruefe_liste(liste)
        with self.assertRaises(konten.KontoFehler):
            konten.pruefe_liste([{"id": "konto1", "name": "K", "verzeichnis": "~/.claude"}] * 11)

    def test_loeschen_nur_wenn_ungenutzt(self):
        setze_agenten({"name": "werkstatt", "konto": "konto2"})
        with self.assertRaises(konten.KontoFehler) as fehler:
            konten.speichere(konten.lade()[:1])
        self.assertIn("werkstatt", str(fehler.exception))
        setze_agenten({"name": "werkstatt"})
        projekte.speichere("werkstatt", [{"name": "bot", "pfad": "/x", "konto": "konto2"}])
        with self.assertRaises(konten.KontoFehler) as fehler:
            konten.speichere(konten.lade()[:1])
        self.assertIn("werkstatt · bot", str(fehler.exception))
        projekte.speichere("werkstatt", [])
        self.assertEqual([k["id"] for k in konten.speichere(konten.lade()[:1])], ["konto1"])

    def test_kaputte_datei_gilt_als_vorbelegung(self):
        konten.DATEI.write_text("{kaputt", encoding="utf-8")
        self.assertEqual(len(konten.lade()), 2)

    def test_shell_bausteine(self):
        eins, zwei = konten.lade()
        self.assertEqual((konten.ordner(eins), konten.env_praefix(eins), konten.pruef_shell(eins)),
                         (None, "", ""), "konto1 setzt nichts")
        self.assertEqual(konten.shell_pfad(zwei), '"$HOME/.claude-zweit"')
        self.assertEqual(konten.env_praefix(zwei), 'CLAUDE_CONFIG_DIR="$HOME/.claude-zweit" '
                         "OTEL_RESOURCE_ATTRIBUTES=dashboard.konto=konto2 ")
        self.assertIn("exit 4", konten.pruef_shell(zwei))

    def test_fuer_agent_und_projekt(self):
        setze_agenten({"name": "a"}, {"name": "b", "konto": "konto2"},
                      {"name": "c", "connection": {"konto": "konto2"}}, {"name": "d", "konto": "konto9"})
        self.assertEqual(konten.fuer_agent("a")["id"], "konto1")
        self.assertEqual(konten.fuer_agent("b")["id"], "konto2")
        self.assertEqual(konten.fuer_agent("c")["id"], "konto2", "auch aus connection (yaml)")
        self.assertEqual(konten.fuer_agent("gibtsnicht")["id"], "konto1")
        with self.assertRaises(konten.KontoFehler):
            konten.fuer_agent("d")
        self.assertEqual(konten.fuer_projekt("a", {"name": "p", "konto": "konto2"})["id"], "konto2")
        self.assertEqual(konten.fuer_projekt("b", {"name": "p"})["id"], "konto2", "wie der Agent")


class TestEinstellungsfeld(unittest.TestCase):
    def test_pruefung(self):
        konten.DATEI.unlink(missing_ok=True)
        self.assertEqual(ae.pruefe("konto", "konto2"), "konto2")
        self.assertIsNone(ae.pruefe("konto", ""))
        for schlecht in ("konto7", "~/.claude-zweit", "konto2; rm"):
            with self.assertRaises(ae.EinstellungFehler):
                ae.pruefe("konto", schlecht)
        self.assertIn("konto", config.OVERLAY_FELDER)
        self.assertEqual(ae.SCHEMA["konto"]["gruppe"], "allgemein")


class TestProjekte(unittest.TestCase):
    def setUp(self):
        konten.DATEI.unlink(missing_ok=True)

    def test_feld_bleibt_und_wird_geprueft(self):
        p = projekte.pruefe_projekt({"name": "bot", "pfad": "/x", "konto": "konto2"})
        self.assertEqual(p["konto"], "konto2")
        self.assertNotIn("konto", projekte.pruefe_projekt({"name": "bot", "pfad": "/x", "konto": ""}))
        with self.assertRaises(projekte.ProjektFehler):
            projekte.pruefe_projekt({"name": "bot", "pfad": "/x", "konto": "konto5"})

    def test_startzeile(self):
        eins, zwei = konten.lade()
        p = {"name": "bot", "pfad": "/srv/bot", "befehl": "claude --continue"}
        ohne = projekte.posix_startkommando(p)
        self.assertNotIn("dashboard_konto", ohne, "ohne Konto wie vor F14")
        mit1 = projekte.posix_startkommando(p, eins)
        self.assertIn("@dashboard_konto konto1", mit1)
        self.assertNotIn("CLAUDE_CONFIG_DIR", mit1)
        mit2 = projekte.posix_startkommando(p, zwei)
        self.assertIn(shlex.quote('export CLAUDE_CONFIG_DIR="$HOME/.claude-zweit" '
                                  'OTEL_RESOURCE_ATTRIBUTES=dashboard.konto=konto2; claude --continue'),
                      mit2, "per send-keys getippt — die Shell der Sitzung löst $HOME auf")
        self.assertLess(mit2.index('[ ! -d "$HOME/.claude-zweit" ]'), mit2.index("new-session"),
                        "fehlt der Ordner, entsteht gar keine Sitzung")
        win = projekte.windows_startkommando(p, zwei)
        self.assertTrue(win.startswith('set "CLAUDE_CONFIG_DIR=%USERPROFILE%\\.claude-zweit" && '), win)
        self.assertEqual(projekte.windows_startkommando(p, eins), 'cd /d "/srv/bot" && claude --continue')

    def test_continue_beim_neustart(self):
        self.assertEqual(projekte._mit_continue("claude"), "claude --continue")
        self.assertEqual(projekte._mit_continue("claude --model opus"), "claude --model opus")
        self.assertEqual(projekte._mit_continue("./start.sh"), "./start.sh")


@unittest.skipUnless(shutil.which("tmux"), "tmux fehlt")
class TestEchtesTmux(unittest.TestCase):
    """Start, Konto-Abfrage und Neustart gegen ein echtes tmux. Statt claude
    läuft `cat` — sichtbar wird, was die Shell der Sitzung bekam."""

    def setUp(self):
        konten.DATEI.unlink(missing_ok=True)
        self.home = Path(tempfile.mkdtemp(prefix="f14-home-"))
        (self.home / "projekt").mkdir()
        self.env = {**os.environ, "HOME": str(self.home), "TMUX_TMPDIR": str(self.home),
                    "SHELL": "/bin/sh", "PS1": "$ "}
        self.env.pop("TMUX", None)
        self.p = {"name": "f14probe", "pfad": str(self.home / "projekt"),
                  "befehl": "echo dir=$CLAUDE_CONFIG_DIR attr=$OTEL_RESOURCE_ATTRIBUTES"}

    def tearDown(self):
        self.sh("tmux kill-server 2>/dev/null; true")
        shutil.rmtree(self.home, ignore_errors=True)

    def sh(self, zeile: str) -> subprocess.CompletedProcess:
        return subprocess.run(["sh", "-c", zeile], env=self.env, capture_output=True, text=True,
                              timeout=20)

    def bildschirm(self) -> str:
        for _ in range(40):
            aus = self.sh("tmux capture-pane -p -t f14probe").stdout
            if "dir=" in aus:
                return aus
            time.sleep(0.1)
        return aus

    def anlegen(self, konto) -> subprocess.CompletedProcess:
        # die Startzeile ohne das abschließende attach (kein Terminal im Test)
        zeile = projekte.posix_startkommando(self.p, konto)
        zeile = zeile.replace("exec tmux attach-session -d -t f14probe; ", "")
        return self.sh(zeile)

    def test_fehlender_ordner_legt_keine_sitzung_an(self):
        zwei = konten.hole("konto2")
        r = self.anlegen(zwei)
        self.assertEqual(r.returncode, 4)
        self.assertIn("nicht eingerichtet", r.stderr)
        self.assertIn("@@keine", self.sh(projekte.konto_kommando(self.p)).stdout)

    def test_start_abfrage_neustart(self):
        eins, zwei = konten.lade()
        (self.home / ".claude-zweit").mkdir()
        self.assertEqual(self.anlegen(eins).returncode, 0)
        self.assertIn("@@ist=konto1", self.sh(projekte.konto_kommando(self.p)).stdout)
        self.assertIn("dir= attr=", self.bildschirm())
        r = self.sh(projekte.neustart_kommando(self.p, zwei))
        self.assertIn("@@neu", r.stdout, r.stderr)
        self.assertIn("@@ist=konto2", self.sh(projekte.konto_kommando(self.p)).stdout)
        bild = self.bildschirm()
        self.assertIn(f"dir={self.home}/.claude-zweit attr=dashboard.konto=konto2", bild)
        # zurück auf Konto 1: frische Shell, die alte Zuweisung ist weg
        self.sh(projekte.neustart_kommando(self.p, eins))
        self.assertIn("@@ist=konto1", self.sh(projekte.konto_kommando(self.p)).stdout)
        self.assertIn("dir= attr=", self.bildschirm())

    def test_vor_f14_angelegt_hat_keine_marke(self):
        self.sh(f"tmux new-session -d -s f14probe -c {shlex.quote(self.p['pfad'])}")
        self.assertIn("@@ist=\n", self.sh(projekte.konto_kommando(self.p)).stdout)

    def test_neustart_ohne_sitzung(self):
        self.assertIn("@@keine", self.sh(projekte.neustart_kommando(self.p, None)).stdout)


class TestAutomatik(unittest.TestCase):
    def setUp(self):
        konten.DATEI.unlink(missing_ok=True)

    def test_cfg_flags_und_vorabpruefung(self):
        from app import auto_watcher as aw
        zwei = aw._konto_cfg({"name": "a", "konto": "konto2"})
        self.assertEqual(zwei["ordner"], ".claude-zweit")
        self.assertEqual(aw._konto_flags({"konto": zwei}), " --konto konto2 --konto-ordner .claude-zweit")
        eins = aw._konto_cfg({"name": "a"})
        self.assertIsNone(eins["ordner"])
        self.assertEqual(aw._konto_flags({"konto": eins}), "", "konto1: keine Flags, wie vor F14")
        self.assertIn("fehler", aw._konto_cfg({"name": "a", "konto": "konto8"}))

        class Sftp:
            def __init__(self, da):
                self.da = da

            async def isdir(self, pfad):
                return pfad in self.da

        lauf = asyncio.run
        self.assertIsNone(lauf(aw._konto_fehlt(Sftp(set()), {"konto": eins})))
        self.assertIsNone(lauf(aw._konto_fehlt(Sftp({".claude-zweit"}), {"konto": zwei})))
        self.assertIn("nicht eingerichtet", lauf(aw._konto_fehlt(Sftp(set()), {"konto": zwei})))
        self.assertIn("unbekannt", lauf(aw._konto_fehlt(Sftp(set()),
                                                       {"konto": {"fehler": "Konto 'x' ist unbekannt"}})))

    def test_signatur_aendert_sich(self):
        from app import auto_watcher as aw
        a = aw._cfg_signatur({"konto": aw._konto_cfg({"name": "a"})})
        b = aw._cfg_signatur({"konto": aw._konto_cfg({"name": "a", "konto": "konto2"})})
        self.assertNotEqual(a, b, "Umstellen startet den Watcher sanft neu (#73-Weg)")


FAKE = r"""#!/usr/bin/env python3
import json, os, sys
if "--help" in sys.argv:
    print("--effort <x>"); sys.exit(0)
sys.stdin.read()
ev = lambda o: print(json.dumps(o), flush=True)
ev({"type": "system", "subtype": "init", "session_id": "11111111-2222-3333-4444-555555555555",
    "model": "claude-haiku-5-5"})
ev({"type": "result", "is_error": False, "total_cost_usd": 0.01, "usage": {"input_tokens": 3},
    "session_id": "11111111-2222-3333-4444-555555555555",
    "result": json.dumps({"dir": os.environ.get("CLAUDE_CONFIG_DIR"),
                          "attr": os.environ.get("OTEL_RESOURCE_ATTRIBUTES")})})
"""


class TestWatcher(unittest.TestCase):
    def test_einstellung_eng(self):
        import agent_watcher as w
        self.assertIsNone(w.konto_einstellung(None, None))
        self.assertIsNone(w.konto_einstellung("konto2", "../x"))
        self.assertIsNone(w.konto_einstellung("konto2", "a/b"))
        self.assertIsNone(w.konto_einstellung("root", ".claude-zweit"))
        k = w.konto_einstellung("konto2", ".claude-zweit")
        self.assertEqual(k["dir"], os.path.join(os.path.expanduser("~"), ".claude-zweit"))

    def test_lauf_bekommt_das_konto(self):
        import agent_watcher as w
        ordner = Path(tempfile.mkdtemp(prefix="f14-claude-"))
        claude = ordner / "claude"
        claude.write_text(FAKE, encoding="utf-8")
        claude.chmod(0o755)
        try:
            w.LAUF_EINST["konto"] = {"id": "konto2", "dir": "/home/x/.claude-zweit"}
            verbrauch: dict = {}
            ergebnis, _log, rc = w.run_claude(str(claude), "tu was", ordner, False,
                                              verbrauch_out=verbrauch)
            self.assertEqual(rc, 0, _log)
            self.assertEqual(json.loads(ergebnis), {"dir": "/home/x/.claude-zweit",
                                                    "attr": "dashboard.konto=konto2"})
            self.assertEqual(verbrauch.get("konto"), "konto2", "Response trägt das Konto")
            w.LAUF_EINST.pop("konto")
            verbrauch = {}
            ergebnis, _log, rc = w.run_claude(str(claude), "tu was", ordner, False,
                                              verbrauch_out=verbrauch)
            self.assertIsNone(json.loads(ergebnis)["dir"], "ohne Konto: nichts gesetzt")
            self.assertNotIn("konto", verbrauch)
        finally:
            w.LAUF_EINST.pop("konto", None)
            shutil.rmtree(ordner, ignore_errors=True)


class TestLeitstand(unittest.TestCase):
    def test_zeile(self):
        konten.DATEI.unlink(missing_ok=True)
        from app import leitstand
        e = {"maschine": "werkstatt", "workdir": "/srv/leit", "port": 9099}
        setze_agenten({"name": "werkstatt"})
        eins = leitstand.befehl(e, "abcdef0123456789")
        self.assertNotIn("CLAUDE_CONFIG_DIR", eins)
        setze_agenten({"name": "werkstatt", "konto": "konto2"})
        zwei = leitstand.befehl(e, "abcdef0123456789")
        self.assertIn('export CLAUDE_CONFIG_DIR="$HOME/.claude-zweit" '
                      "OTEL_RESOURCE_ATTRIBUTES=dashboard.konto=konto2; ", zwei)
        self.assertLess(zwei.index('[ ! -d "$HOME/.claude-zweit" ]'), zwei.index('exec "$CL"'))
        self.assertEqual(subprocess.run(["sh", "-n", "-c", zwei]).returncode, 0, "gültige sh-Zeile")
        setze_agenten({"name": "werkstatt", "konto": "konto9"})
        with self.assertRaises(leitstand.LeitstandFehler):
            leitstand.befehl(e, "abcdef0123456789")


class TestVerbrauch(unittest.TestCase):
    def test_outbox_je_konto(self):
        from datetime import datetime
        from app import verbrauch
        jetzt = datetime.now().astimezone()
        r = lambda konto, n: {"responded_at": jetzt.isoformat(),
                              "verbrauch": {"input_tokens": n, "total_cost_usd": n / 100,
                                            **({"konto": konto} if konto else {})}}
        agg = verbrauch.aggregiere([r(None, 10), r("konto2", 20), r("konto2", 30)], jetzt=jetzt)
        je = {k["konto"]: k for k in agg["konten"]}
        self.assertEqual(je["konto1"]["tokens"], 10, "ohne Angabe = Konto 1")
        self.assertEqual((je["konto2"]["tasks"], je["konto2"]["tokens"]), (2, 50))
        self.assertEqual(agg["heute"]["tokens"], 60, "Gesamtsumme unverändert")

    def test_sitzungsmeldung_je_konto(self):
        """Form wie mit Claude Code 2.1.347 gemessen (14.12.2026): das Konto aus
        OTEL_RESOURCE_ATTRIBUTES steht in den Resource-Attributen UND am Punkt."""
        from datetime import datetime
        from app import telemetrie as tm
        root = Path(tempfile.mkdtemp(prefix="f14-mb-"))
        setze_agenten({"name": "werkstatt"})
        jetzt = datetime.now().astimezone()
        ns = int(jetzt.timestamp() * 1e9)

        def meldung(sid, kosten, konto, nur_ressource=False):
            attr = lambda k, v: {"key": k, "value": {"stringValue": v}}
            punkt = [attr("session.id", sid), attr("model", "claude-haiku-5-5"),
                     attr("user.email", "geheim@example.org")]
            if konto and not nur_ressource:
                punkt.append(attr("dashboard.konto", konto))
            ressource = [attr("service.name", "claude-code")] + (
                [attr("dashboard.konto", konto)] if konto else [])
            return {"resourceMetrics": [{"resource": {"attributes": ressource}, "scopeMetrics": [{
                "metrics": [{"name": "claude_code.cost.usage", "sum": {
                    "aggregationTemporality": 1,
                    "dataPoints": [{"asDouble": kosten, "timeUnixNano": ns, "attributes": punkt}]}}]}]}]}

        tm.nimm_an(root, "werkstatt", meldung("s1", 0.5, None), jetzt)
        tm.nimm_an(root, "werkstatt", meldung("s2", 0.25, "konto2"), jetzt)
        tm.nimm_an(root, "werkstatt", meldung("s3", 0.125, "konto2", nur_ressource=True), jetzt)
        tm.nimm_an(root, "werkstatt", meldung("s4", 1.0, "konto2; rm -rf"), jetzt)
        ueb = tm.uebersicht(root, "werkstatt", jetzt)
        self.assertEqual({k["konto"]: k["kosten"] for k in ueb["konten"]},
                         {"konto1": 1.5, "konto2": 0.375}, "Unsinn zählt als Konto 1")
        roh = (root / "werkstatt" / tm.DATEI).read_text(encoding="utf-8")
        self.assertNotIn("geheim@example.org", roh, "Persönliches wird nie gespeichert")
        shutil.rmtree(root, ignore_errors=True)


# Nachgebautes claude für die Einrichtung — Verhalten wie mit 2.1.347 gemessen
# (14.12.2026): `mcp add --scope user` schreibt nach $CLAUDE_CONFIG_DIR/.claude.json,
# `auth status --json` meldet loggedIn (hier: Datei „angemeldet" im Konto-Ordner).
FAKE_EINRICHTUNG = r"""#!/usr/bin/env python3
import json, os, sys
d = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
a = sys.argv[1:]
if a[:2] == ["auth", "status"]:
    print(json.dumps({"loggedIn": os.path.exists(os.path.join(d, "angemeldet")),
                      "email": "geheim@example.org", "subscriptionType": "max"}, indent=2))
elif a[:2] == ["mcp", "remove"]:
    sys.exit(1)
elif a[:2] == ["mcp", "add"]:
    pfad = os.path.join(d, ".claude.json")
    daten = json.load(open(pfad)) if os.path.exists(pfad) else {}
    daten.setdefault("mcpServers", {})[a[-2]] = {"type": "http", "url": a[-1]}
    json.dump(daten, open(pfad, "w"))
    print("Added HTTP MCP server")
elif a[:2] == ["auth", "login"]:
    print("LOGIN in", d)
"""


class _LokaleVerbindung:
    """Führt die Shell-Zeilen des Assistenten lokal aus (HOME = Wegwerf-Ordner)
    — Ersatz für remote_files._nutze, wie im Muster von test_leitstand."""

    def __init__(self, env):
        self.env = env

    async def run(self, befehl, check=False, timeout=None):
        from types import SimpleNamespace
        r = subprocess.run(["sh", "-c", befehl], env=self.env, capture_output=True, text=True,
                           timeout=timeout)
        return SimpleNamespace(exit_status=r.returncode, stdout=r.stdout, stderr=r.stderr)


class TestEinrichtung(unittest.TestCase):
    def setUp(self):
        konten.DATEI.unlink(missing_ok=True)
        self.home = Path(tempfile.mkdtemp(prefix="f14-einr-"))
        bin_ = self.home / "bin"
        bin_.mkdir()
        (bin_ / "claude").write_text(FAKE_EINRICHTUNG, encoding="utf-8")
        (bin_ / "claude").chmod(0o755)
        (self.home / ".claude" / "projects").mkdir(parents=True)
        (self.home / ".claude" / "skills").mkdir()
        (self.home / ".claude" / "settings.json").write_text("{}", encoding="utf-8")
        self.env = {"HOME": str(self.home), "PATH": f"{bin_}:/usr/bin:/bin"}
        setze_agenten({"name": "werkstatt", "connection": {"type": "ssh", "mcp_port": 9123}})
        self._umleiten()

    def tearDown(self):
        from app import remote_files, profil
        remote_files._nutze, remote_files._fuehre_aus, profil._lies = self._alt
        shutil.rmtree(self.home, ignore_errors=True)

    def _umleiten(self):
        from contextlib import asynccontextmanager
        from types import SimpleNamespace
        from app import remote_files, profil
        self._alt = (remote_files._nutze, remote_files._fuehre_aus, profil._lies)
        verbindung = _LokaleVerbindung(self.env)
        home = self.home

        @asynccontextmanager
        async def nutze(_name):
            yield SimpleNamespace(conn=verbindung, sftp=None)

        async def fuehre_aus(conn, befehl, frist):
            r = await conn.run(befehl, timeout=frist)
            return r.stdout, False, r.stderr

        async def lies(_sftp, pfad):
            p = home / pfad
            return p.read_text(encoding="utf-8") if p.exists() else None

        remote_files._nutze, remote_files._fuehre_aus, profil._lies = nutze, fuehre_aus, lies

    def test_stand_einrichten_anmelden(self):
        from app import einrichtung
        lauf = asyncio.run
        vorher = lauf(einrichtung.konten_stand("werkstatt"))["konten"][0]
        self.assertEqual((vorher["ordner"], vorher["mcp"], vorher["bereit"]), (False, False, False))
        # ein eigener Ordner im Weg: wird gemeldet, nie ersetzt
        zweit = self.home / ".claude-zweit"
        (zweit / "skills").mkdir(parents=True)
        e = lauf(einrichtung.konto_einrichten("werkstatt", "konto2"))
        self.assertEqual(sorted(e["neu_verlinkt"]), ["projects", "settings.json"],
                         "plugins/settings.local.json gibt es in ~/.claude nicht → kein toter Link")
        self.assertTrue(e["mcp_geaendert"])
        self.assertEqual(os.readlink(zweit / "projects"), str(self.home / ".claude" / "projects"))
        self.assertFalse((zweit / "skills").is_symlink())
        self.assertEqual(oct(zweit.stat().st_mode & 0o777), "0o700")
        st = e["stand"]
        self.assertTrue(st["ordner"] and st["mcp"] and not st["links_fehlen"], st)
        self.assertEqual(st["eigene"], ["skills"])
        self.assertIs(st["login"], False)
        self.assertFalse(st["bereit"], "ohne Anmeldung nicht bereit")
        self.assertEqual(e["login_sid"], "k:konto2")
        self.assertEqual(json.loads((zweit / ".claude.json").read_text())["mcpServers"]["dashboard"]["url"],
                         "http://127.0.0.1:9123/mcp")
        self.assertFalse((self.home / ".claude.json").exists(), "Konto 1 bleibt unberührt")
        # zweites Mal: nichts zu tun (idempotent)
        e2 = lauf(einrichtung.konto_einrichten("werkstatt", "konto2"))
        self.assertEqual((e2["neu_verlinkt"], e2["mcp_geaendert"]), ([], False))
        # „angemeldet" → bereit; Mail/Organisation verlassen die Maschine nicht
        (zweit / "angemeldet").write_text("", encoding="utf-8")
        st = lauf(einrichtung.konten_stand("werkstatt"))["konten"][0]
        self.assertTrue(st["bereit"], st)
        self.assertEqual(st["abo"], "max")
        self.assertNotIn("geheim", json.dumps(st))
        # Gesundheit (#77) liest dieselben Zeilen mit
        from app import gesundheit
        aus = subprocess.run(["sh", "-c", gesundheit.pruef_befehl(None)], env=self.env,
                             capture_output=True, text=True).stdout
        self.assertEqual(gesundheit.werte_aus(aus)["konten"],
                         {"konto2": {"eingerichtet": True, "angemeldet": True}})
        self.assertNotIn("geheim", json.dumps(gesundheit.werte_aus(aus)))

    def test_login_terminal(self):
        from app import einrichtung
        (self.home / ".claude-zweit").mkdir()
        zeile = einrichtung.login_befehl("k:konto2").replace('exec "${SHELL:-sh}" -l', "true")
        aus = subprocess.run(["sh", "-c", zeile], env=self.env, capture_output=True, text=True).stdout
        self.assertIn(f"LOGIN in {self.home}/.claude-zweit", aus)
        for schlecht in ("k:konto1", "k:konto9", "k:../x"):
            with self.assertRaises(einrichtung.EinrichtungFehler):
                einrichtung.login_befehl(schlecht)

    def test_unbekannt_und_konto1(self):
        from app import einrichtung
        for kennung in ("konto9", "konto1"):
            with self.assertRaises(einrichtung.EinrichtungFehler):
                asyncio.run(einrichtung.konto_einrichten("werkstatt", kennung))


if __name__ == "__main__":
    unittest.main(verbosity=2)
